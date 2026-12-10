"""Gate 5 R1-R5 provisioning unit tests (JI-PROMPT-2026-12-08-01).

Pure provisioning derivation: no database. Route classification,
route-aware caps, the 9-member self-hosted set, and the pending
conditional-cap encodings from D DEP_C_16 declarations.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from jobindex.cloud.ratelimit import (
    ROUTE_API,
    ROUTE_PUBLIC,
    SELF_HOSTED_PLATFORMS,
    PgRateLimiter,
    _avail,
    _eligible,
    domain_keys_for,
    platform_caps,
    platform_domain_key,
    route_of,
)

JAZZ_FEED = "https://app.jazz.co/feeds/acme.xml"
JAZZ_BOARD = "https://acme.applytojob.com/apply/abc/engineer"
JAZZ_API = "https://api.resumatorapi.com/v1/jobs"
JV_PUBLIC = "https://jobs.jobvite.com/acme/jobs"
JV_API = "https://api.jobvite.com/api/v2/job"


def _limiter(platform_key: str) -> PgRateLimiter:
    return PgRateLimiter(
        None,  # factory unused: provisioning derivation only
        source_id=str(uuid.uuid4()),
        platform_key=platform_key,
    )


def _by_key(limiter: PgRateLimiter, url: str) -> dict:
    return {c.key: c for c in limiter._configs_for(url)}


# -- R2: JazzHR route split ---------------------------------------------------


def test_jazzhr_route_classification() -> None:
    assert route_of("jazzhr", JAZZ_API) == ROUTE_API
    assert route_of("jazzhr", JAZZ_FEED) == ROUTE_PUBLIC
    assert route_of("jazzhr", JAZZ_BOARD) == ROUTE_PUBLIC
    # Unknown hosts fail closed to public; trailing dots canonicalize.
    assert route_of("jazzhr", "https://api.resumatorapi.com./v1/jobs") == ROUTE_API
    assert route_of("jazzhr", "https://evil.example.com/v1/jobs") == ROUTE_PUBLIC


def test_jazzhr_public_route_never_gets_api_caps() -> None:
    for url in (JAZZ_FEED, JAZZ_BOARD):
        configs = _by_key(_limiter("jazzhr"), url)
        platform = configs["platform:jazzhr"]
        assert platform.rate_rps == 0.5  # undocumented-route default
        assert "platform:jazzhr:api" not in configs
        host = next(c for k, c in configs.items() if k.startswith("host:"))
        assert host.rate_rps == 0.5
        source = next(c for k, c in configs.items() if k.startswith("source:"))
        assert source.poll_interval_s == 86400.0  # feed daily-poll semantics


def test_jazzhr_api_route_gets_keyed_caps_only() -> None:
    configs = _by_key(_limiter("jazzhr"), JAZZ_API)
    assert configs["platform:jazzhr:api"].rate_rps == 4.0
    assert configs["host:api.resumatorapi.com"].rate_rps == 4.0
    assert "platform:jazzhr" not in configs
    source = next(c for k, c in configs.items() if k.startswith("source:"))
    assert source.poll_interval_s is None  # feed poll floor is public-route


# -- R3: Jobvite quota scope --------------------------------------------------


def test_jobvite_quota_scoped_to_api_route() -> None:
    public = _by_key(_limiter("jobvite"), JV_PUBLIC)
    assert all(c.daily_quota is None for c in public.values())
    assert public["platform:jobvite"].rate_rps == 0.5
    api = _by_key(_limiter("jobvite"), JV_API)
    assert api["platform:jobvite:api"].daily_quota == 500
    assert "platform:jobvite" not in api


# -- R4: self-hosted set ------------------------------------------------------


def test_self_hosted_set_is_d_nine() -> None:
    assert SELF_HOSTED_PLATFORMS == frozenset({
        "wpjobmanager", "ejobsitesoftwarecom", "jobkit",
        "exenzo", "jobboardhq", "nodex", "artha", "jobmount", "talenetic",
    })


def test_self_hosted_derive_source_and_host_only() -> None:
    for platform in sorted(SELF_HOSTED_PLATFORMS):
        keys = domain_keys_for(
            source_id="s1", platform_key=platform,
            url="https://boards.example.com/jobs",
        )
        assert keys == ["host:boards.example.com", "source:s1"], platform


def test_talenetic_crawl_delay_floor_survives_self_hosted() -> None:
    configs = _by_key(_limiter("talenetic"), "https://boards.example.com/jobs")
    host = configs["host:boards.example.com"]
    assert host.crawl_delay_s == 10.0
    assert host.effective_spacing_s == 10.0
    assert host.effective_rate_rps == 0.1


# -- Pending encodings --------------------------------------------------------


def test_pending_conditional_caps_encoded() -> None:
    assert platform_caps("icims") == {"daily_quota": 10000}
    assert platform_caps("taleo") == {"daily_quota": 25000}
    assert platform_caps("sapsuccessfactors") == {"rate_rps": 25.0 / 60.0}
    assert platform_caps("freshteam") == {"rate_rps": 10.0 / 60.0}
    teamtailor = _by_key(_limiter("teamtailor"), "https://acme.teamtailor.com/jobs")
    source = next(c for k, c in teamtailor.items() if k.startswith("source:"))
    assert source.poll_interval_s == 28800.0  # <=3 polls/day


def test_trakstar_encoding_stands() -> None:  # R1: no change
    assert platform_caps("trakstar") == {"rate_rps": 100.0 / 300.0}


def _simulate_dispatches(rate: float, burst: int, count: int) -> list[datetime]:
    """Admission-time simulation through the real eligibility math."""
    t0 = datetime(2026, 12, 9, tzinfo=UTC)
    row = {
        "rate_rps": rate, "burst": burst, "tokens": float(burst),
        "updated_at": t0, "next_slot_at": None, "last_dispatch_at": None,
        "min_spacing_s": None, "poll_interval_s": None,
        "cooldown_until": None, "daily_quota": None,
        "quota_day": None, "quota_used": 0,
    }
    out: list[datetime] = []
    now = t0
    for _ in range(count):
        t = _eligible(now, row)
        row["tokens"] = _avail(t, row["tokens"], row["updated_at"], rate, burst) - 1.0
        row["updated_at"] = t
        row["next_slot_at"] = t
        out.append(t)
        now = t
    return out


def _max_in_rolling_minute(times: list[datetime]) -> int:
    worst = 0
    for i, t in enumerate(times):
        n = sum(1 for u in times if t - timedelta(seconds=60) < u <= t)
        worst = max(worst, n)
        assert i >= 0
    return worst


def test_per_minute_caps_never_exceed_rolling_minute() -> None:
    sap = _simulate_dispatches(25.0 / 60.0, 1, 80)
    assert _max_in_rolling_minute(sap) <= 25
    fresh = _simulate_dispatches(10.0 / 60.0, 1, 40)
    assert _max_in_rolling_minute(fresh) <= 10


def test_poll_floor_binds_poll_initiation_only() -> None:
    """B60: the poll floor applies only to poll-initiation
    admissions and anchors on last_poll_at, never next_slot_at."""
    now = datetime(2026, 12, 9, tzinfo=UTC)
    row = {
        "rate_rps": 0.5, "burst": 1, "tokens": 1.0, "updated_at": now,
        # next_slot_at is re-stamped by every admission; a recent
        # one must not defer a plain request.
        "next_slot_at": now - timedelta(seconds=5),
        "last_dispatch_at": None, "min_spacing_s": None,
        "poll_interval_s": 900.0,
        "last_poll_at": now - timedelta(seconds=100),
        "cooldown_until": None, "daily_quota": None,
        "quota_day": None, "quota_used": 0,
    }
    # Pagination/detail request: poll floor ignored.
    assert _eligible(now, row) == now
    assert _eligible(now, row, apply_poll=False) == now
    # Poll initiation: floor = last_poll_at + interval.
    assert _eligible(now, row, apply_poll=True) == now + timedelta(seconds=800)
    # Never polled: no floor even for a poll initiation.
    fresh = {**row, "last_poll_at": None}
    assert _eligible(now, fresh, apply_poll=True) == now


def test_platform_domain_key_route_distinct() -> None:
    assert platform_domain_key("jazzhr") == "platform:jazzhr"
    assert platform_domain_key("jazzhr", ROUTE_API) == "platform:jazzhr:api"
    keys = domain_keys_for(source_id="s1", platform_key="jazzhr", url=JAZZ_API)
    assert "platform:jazzhr:api" in keys and "platform:jazzhr" not in keys
