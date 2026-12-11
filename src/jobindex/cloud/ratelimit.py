"""PostgreSQL-backed distributed rate limiter (JI-PROMPT-2026-12-08-01 Gate 2).

Gate 1B Option 1A: per-request reservations with atomic multi-domain
admission (M24). Replaces the process-local limiter's role in the
extraction path: pacing state lives in PostgreSQL, so it persists
across worker/invocation boundaries (M14) and is shared by every
worker (PERF-2026-12-07-06). Slot leasing is NOT implemented; it
remains a fallback requiring evidence and separate selection.

Admission mathematics (token-bucket form, per domain i):
  avail_i(t) = min(burst_i, tokens_i + rate_i * (t - updated_at_i))
  eligible_i = earliest t with avail_i(t) >= 1, raised to each floor:
    strict spacing: next_slot_at_i + min_spacing_i and
                    last_dispatch_at_i + min_spacing_i
    polling floor:  last_poll_at_i + poll_interval_i — applies ONLY
                    to poll-initiation admissions (B60): a poll cap
                    governs how often a listing poll may START, not
                    the pagination/detail requests of a run already
                    under way. Non-poll admissions ignore the floor
                    and never stamp last_poll_at.
    cooldown:       cooldown_until_i
    daily quota:    next UTC midnight when today's quota is exhausted
  T = max_i eligible_i  (the mutually eligible dispatch time)
  T past the deadline -> reject, update nothing (M15).
  Else, in one short transaction: tokens_i := avail_i(T) - 1,
  updated_at_i := T, next_slot_at_i := T, daily quota consumed,
  fairness counters bumped, reservation row inserted.

Concurrency: domain coordination uses transaction-scoped advisory
locks (``pg_advisory_xact_lock`` on ``hashtextextended(domain_key)``)
acquired in fixed ``domain_key`` order by every domain-mutating path
(admission, revalidation, finish, cooldown, provisioning) — WAL
optimization C1 (Decision 1, 2026-12-08): advisory locks write no
WAL, replacing per-row ``SELECT ... FOR UPDATE`` lock records.
Advisory locks sit at the ``rate_domain`` position of the merged
Track B/E lock order (storage_budget_state → retention_state →
rate_domain key-order → rate_reservation → job → ...); see
:func:`lock_domains`. Transactions are short and never span a
network wait (lock-short-transactions): the caller sleeps until T
with no connection held, then revalidates at dispatch time (M16).
Unlocked pre-checks (C4/C5) only decide whether to enter the locked
path; they never authorize admission — locked revalidation under
advisory locks remains authoritative for every admission and
rejection.

Dispatch-time revalidation (M16/M28) is a separate claim from
admission correctness: the reservation must still be live, its
fencing token must match, the owning task claim must still be
current (M19 stale-worker fencing), no domain may be in cooldown,
strict-spacing domains must also respect spacing from the last
*actual* dispatch, and concurrency caps must have a free slot.
A reservation that cannot dispatch within its grace window
(``min(50 ms, 0.2 / max_rate)``) expires and the caller re-reserves;
the wasted slot only ever slows the aggregate rate. No guaranteed
maximum race window is claimed from measurements (M28): admission
correctness, observed dispatch pacing, and residual races are
reported separately at Gate 2B.

Fairness: admission is gated by a waiter queue. A source may admit
only when it heads the queue for every domain it touches; queue
order is round-robin (fewest admissions on that domain first), then
enqueue time, with aging promotion for waiters older than
``AGING_WINDOW_S``. Per-source claim exclusion (M5) is unchanged and
still enforced by the task queue.

Fail-closed: any database error propagates; callers must not
dispatch. Hosted behaviour is not measured by this module's tests
(M29); all Gate 2/2B evidence is disposable local PostgreSQL.
"""

from __future__ import annotations

import asyncio
import math
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from urllib.parse import urlparse

from sqlalchemy import text
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jobindex.connectors.context import DeadlineExceeded

__all__ = [
    "ROUTE_API",
    "ROUTE_PUBLIC",
    "SELF_HOSTED_PLATFORMS",
    "DomainConfig",
    "LimiterStats",
    "PgRateLimiter",
    "RateLimitRejected",
    "StaleWorker",
    "domain_keys_for",
    "grace_s",
    "host_of",
    "lock_domains",
    "platform_caps",
    "platform_domain_key",
    "route_of",
]

EPS = 1e-9
AGING_WINDOW_S = 30.0
WAITER_POLL_S = 0.02
# C10: revalidation retry sleep floor (was 5 ms). A 300 ms
# concurrency/spacing block costs ~5 revalidation txns instead of ~9;
# dispatch latency grows by at most the floor in the retry path.
REVALIDATE_RETRY_SLEEP_S = 0.05
RESERVATION_RETENTION_S = 600.0
WAITER_RETENTION_S = 300.0
# PERF-2026-12-10-01: a dispatched reservation whose worker never
# finishes (crash between dispatch and _finish) leaks its inflight
# slot. Dispatches are bounded by the 15 s task budget; 120 s is a
# generous multiple. Stale dispatched reservations expire and their
# slots return (prune + the cap-blocked revalidation path).
DISPATCH_TTL_S = 120.0
DEFAULT_RATE_RPS = 0.5
# Retry-After quarantine (Uzair Decision 3, 2026-12-10;
# PERF-2026-12-10-15): a shared domain must never resume before a
# valid upstream Retry-After expires. The former 86,400 s sanity
# cap silently truncated valid longer values. A valid value beyond
# the threshold now persists in full as a fail-closed quarantine
# (cooldown_until = now + value, quarantine_reason recorded);
# values beyond 30 days additionally flag operator review. The
# quarantine duration is the upstream value itself — no arbitrary
# truncation — and nothing releases it before expiry.
RETRY_AFTER_QUARANTINE_THRESHOLD_S = 86400.0
QUARANTINE_REVIEW_THRESHOLD_S = 30 * 86400.0
QUARANTINE_REASON_RETRY_AFTER = "retry_after_exceeds_sanity_cap"
# Bounded cooldown for absent/malformed Retry-After values:
# malformed input never quarantines and never locks a domain.
MALFORMED_RETRY_AFTER_COOLDOWN_S = 1.0


def classify_retry_after(
    retry_after_s: float | None,
) -> tuple[float, str | None, bool]:
    """Classify a parsed Retry-After into (cooldown_s, reason, review).

    ``retry_after_s`` is the output of
    ``parse_retry_after`` (delta-seconds or HTTP-date already
    converted to seconds). Valid positive values persist in full:
    beyond the quarantine threshold they quarantine the domain
    (reason set), beyond 30 days they also flag operator review.
    Absent, non-positive or non-finite values are malformed input:
    they map to the bounded default cooldown and never quarantine.
    """
    if retry_after_s is None or not math.isfinite(retry_after_s) or retry_after_s <= 0:
        return MALFORMED_RETRY_AFTER_COOLDOWN_S, None, False
    if retry_after_s > RETRY_AFTER_QUARANTINE_THRESHOLD_S:
        return (
            retry_after_s,
            QUARANTINE_REASON_RETRY_AFTER,
            retry_after_s > QUARANTINE_REVIEW_THRESHOLD_S,
        )
    return retry_after_s, None, False


class RateLimitRejected(Exception):
    """Admission cannot fit before the deadline; nothing was consumed."""

    def __init__(self, earliest: datetime) -> None:
        super().__init__(f"rate-limit admission exceeds deadline; earliest {earliest}")
        self.earliest = earliest


class StaleWorker(Exception):
    """The task claim fencing check failed; this worker must not dispatch."""

    stale_worker = True  # retry policies must never retry a fenced worker


@dataclass(frozen=True)
class DomainConfig:
    """One quota domain's constraint set (distinct semantics, M17)."""

    key: str
    kind: str  # source | host | platform | shared
    rate_rps: float = DEFAULT_RATE_RPS
    burst: int = 1
    max_concurrency: int | None = None
    daily_quota: int | None = None
    min_spacing_s: float | None = None
    poll_interval_s: float | None = None
    crawl_delay_s: float | None = None

    @property
    def effective_spacing_s(self) -> float | None:
        """Spacing floor incl. robots Crawl-delay (D7 gap G3).

        Crawl-delay is binding on the public route: it floors the
        minimum spacing and caps the sustained rate at 1/delay.
        """
        floors = [
            v for v in (self.min_spacing_s, self.crawl_delay_s) if v is not None
        ]
        return max(floors) if floors else None

    @property
    def effective_rate_rps(self) -> float:
        if self.crawl_delay_s:
            return min(self.rate_rps, 1.0 / float(self.crawl_delay_s))
        return self.rate_rps


# Documented caps from the Gate 1B domain table
# (gate1b/quota_domain_evidence.md). Undocumented platforms use the
# initial 0.5 rps platform+host default pending U-03 vendor evidence;
# the default is an operating default, not permanent policy, and no
# PostgreSQL benchmark justifies raising an upstream quota.
#
# Route awareness (Gate 5 R2/R3 dispositions, 2026-12-09): caps that
# govern an authenticated API route live in _PLATFORM_ROUTE_CAPS and
# apply ONLY to requests whose actual host is that platform's API
# host (route_of). The public route never inherits an API ceiling:
# route classification derives from the request URL's host, never
# from a caller assertion, so a public request cannot be admitted
# under an API domain. Unknown hosts are public (fail-closed: the
# stricter default governs).
ROUTE_PUBLIC = "public"
ROUTE_API = "api"

# Authenticated API hosts per platform (official docs, verified
# 2026-12-09): JazzHR keyed API https://api.resumatorapi.com/v1/
# (help.jazzhr.com API Overview); Jobvite Job Feed API
# https://api.jobvite.com/api/v2/job (official Job Feed API
# guidelines, careers.jobvite.com).
_ROUTE_API_HOSTS: dict[str, frozenset[str]] = {
    "jazzhr": frozenset({"api.resumatorapi.com"}),
    "jobvite": frozenset({"api.jobvite.com"}),
}

_PLATFORM_CAPS: dict[str, dict[str, Any]] = {
    # Crawl-delay 10 (robots, verified) — binding on the public route.
    "csod": {"rate_rps": 0.1, "min_spacing_s": 10.0, "crawl_delay_s": 10.0},
    "leverco": {"rate_rps": 1.0, "min_spacing_s": 1.0},
    "smartrecruiters": {"rate_rps": 10.0, "max_concurrency": 8},
    # 100 requests / 5 min per egress IP (B4 research; jsapi
    # applicability unverified — cap conservatively until confirmed).
    # Gate 5 R1: encoding stands; D adds the connector declaration.
    "trakstar": {"rate_rps": 100.0 / 300.0},
    # Conditional caps from D DEP_C_16 declarations (Gate 5 §4):
    "icims": {"daily_quota": 10000},  # 10,000/day conditional (D-declared)
    "taleo": {"daily_quota": 25000},  # 25,000/day conditional (D-declared)
    # 25/min sustained: rate 25/60 rps burst 1 never admits more than
    # 25 dispatches in any rolling minute (token bucket, burst 1:
    # dispatches are spaced >= 2.4 s apart sustained).
    "sapsuccessfactors": {"rate_rps": 25.0 / 60.0},
    # Trial-plan 10/min (plan-dependent; Trial encoded conservatively
    # pending plan evidence): rate 10/60 rps burst 1, same rolling-
    # minute argument. D's connector uses the public HTML route,
    # whose limit is unpublished; the Trial ceiling only tightens.
    "freshteam": {"rate_rps": 10.0 / 60.0},
    # Boards declaring Crawl-delay 10 (B4 research): floor pending the
    # per-board robots read at activation, which may only tighten.
    "jobiqo": {"crawl_delay_s": 10.0},
    "talenetic": {"crawl_delay_s": 10.0},
}

# Authenticated-API-route caps (Gate 5 R2/R3): scoped to the API
# route domain only; the public route keeps the 0.5 rps default +
# robots floors. Encoding never loosens a public-route constraint.
_PLATFORM_ROUTE_CAPS: dict[tuple[str, str], dict[str, Any]] = {
    # 240 calls/min keyed API (official, zero headroom, scope
    # unstated). Public feed/board routes: 0.5 rps default +
    # source daily-poll (below) — the 4.0 encoding must never
    # govern them (B7 finding).
    ("jazzhr", ROUTE_API): {"rate_rps": 4.0},
    # 500 calls/day Job Feed API (paid add-on, key + secret,
    # per-customer). The public jobs.jobvite.com route has no
    # published numeric limit and stays on the 0.5 rps default;
    # per-board crawl-delay may only tighten (G3 mechanism).
    ("jobvite", ROUTE_API): {"daily_quota": 500},
}

# Self-hosted board engines (Gate 1B selection; D7 gap G1; Gate 5
# R4 extension to D's declared 9): source + host domains only — a
# platform domain would serialize unrelated boards against each
# other. JobKit is a board engine with per-board canonical hosts,
# treated as self-hosted. The six Wave 3 engines (exenzo,
# jobboardhq, nodex, artha, jobmount, talenetic) declare
# source+host-only in their DEP_C_16 rate_domain entries ("self-
# hosted board engine; no platform aggregate"). Platform caps still
# apply to the host domain (e.g. talenetic crawl_delay floor).
SELF_HOSTED_PLATFORMS = frozenset({
    "wpjobmanager", "ejobsitesoftwarecom", "jobkit",
    "exenzo", "jobboardhq", "nodex", "artha", "jobmount", "talenetic",
})

# Shared operator/IP cores (Gate 1B; D7 gap G2): provisioned by
# default so the shared domain cannot silently vanish; an explicit
# source.config["shared_domain_key"] overrides.
SHARED_CORE_KEYS: dict[str, str] = {
    "applicantpro": "applicantpro-isolvedhire-core",
    "isolvedhire": "applicantpro-isolvedhire-core",
    "comeet": "comeet-operator",
}
# Source-domain caps are public-route semantics (poll cadences of
# the public extraction routes). An API-route source does not
# inherit a public feed poll floor (Gate 5 R2); API-route source
# caps, if ever needed, belong in _SOURCE_ROUTE_CAPS.
_SOURCE_CAPS: dict[str, dict[str, Any]] = {
    "jazzhr": {"poll_interval_s": 86400.0},  # feed once/day/account
    "personio": {"poll_interval_s": 900.0},  # <=1 poll/15min/board
    "hirebridge": {"poll_interval_s": 86400.0},  # <=1/day, inferred (U-03)
    # <=3 polls/day (D MAX_POLLS_PER_DAY = 3): poll floor 86,400/3.
    "teamtailor": {"poll_interval_s": 28800.0},
}
_SOURCE_ROUTE_CAPS: dict[tuple[str, str], dict[str, Any]] = {}


def route_of(platform_key: str, url: str) -> str:
    """Route class of a request, from its actual host (Gate 5 R2/R3).

    ``ROUTE_API`` iff the URL's host is the platform's documented
    authenticated API host; every other host — including unknown
    ones — is ``ROUTE_PUBLIC``. Classification never trusts a caller
    assertion, so public traffic cannot claim API-route caps.
    """
    return ROUTE_API if host_of(url) in _ROUTE_API_HOSTS.get(platform_key, ()) else ROUTE_PUBLIC


def platform_domain_key(platform_key: str, route: str = ROUTE_PUBLIC) -> str:
    """Platform domain key; the API route gets its own domain so API
    admissions can never consume (or be paced by) public-route state,
    and vice versa."""
    if route == ROUTE_PUBLIC:
        return f"platform:{platform_key}"
    return f"platform:{platform_key}:{route}"


def platform_caps(platform_key: str, route: str = ROUTE_PUBLIC) -> dict[str, Any]:
    if route != ROUTE_PUBLIC:
        return dict(_PLATFORM_ROUTE_CAPS.get((platform_key, route), {}))
    return dict(_PLATFORM_CAPS.get(platform_key, {}))


def host_of(url: str) -> str:
    """Actual request host for attribution (lowercase hostname[:port]).

    Trailing-dot FQDNs canonicalize to the bare host (D7 gap G4) so
    ``host.`` and ``host`` cannot split into two domains.
    """
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise ValueError(f"URL has no host: {url!r}")
    port = parsed.port
    default = 443 if parsed.scheme == "https" else 80
    return host if port is None or port == default else f"{host}:{port}"


def domain_keys_for(
    *,
    source_id: str,
    platform_key: str,
    url: str,
    shared_key: str | None = None,
) -> list[str]:
    """Domain keys a request derives (mirrors _configs_for).

    Self-hosted platforms derive source + host only (G1/R4); the
    platform key is route-distinct (R2/R3).
    """
    keys = [f"source:{source_id}", f"host:{host_of(url)}"]
    if platform_key not in SELF_HOSTED_PLATFORMS:
        keys.append(platform_domain_key(platform_key, route_of(platform_key, url)))
    shared = shared_key or SHARED_CORE_KEYS.get(platform_key)
    if shared:
        keys.append(f"shared:{shared}")
    return sorted(set(keys))


def grace_s(max_rate_rps: float) -> float:
    """Dispatch grace: min(50 ms, 0.2 / max_rate) (Gate 1B selection)."""
    if max_rate_rps <= 0:
        return 0.05
    return min(0.05, 0.2 / max_rate_rps)


@dataclass
class LimiterStats:
    """Gate 2B accounting: every attempt, not only successful dispatches."""

    admission_attempts: int = 0
    admissions: int = 0
    rejections: int = 0
    readmits: int = 0
    fairness_waits: int = 0
    poll_prechecks: int = 0
    revalidation_txns: int = 0
    cooldowns_set: int = 0
    quarantines_set: int = 0
    dispatches: int = 0
    stale_fences: int = 0
    transactions: int = 0


@dataclass
class _Permit:
    reservation_id: uuid.UUID
    fencing_token: uuid.UUID
    dispatch_at: datetime
    expires_at: datetime
    domain_keys: list[str]
    stats: LimiterStats = field(default_factory=LimiterStats)
    dispatch_mark: datetime | None = None
    send_margin_s: float = 0.0
    # DB-derived seconds until dispatch_at when revalidation found
    # the wake early (PERF-2026-12-10-02); a duration, so app/DB
    # clock skew cannot distort it.
    retry_after_s: float | None = None


def strict_send_margin_s(max_min_spacing_s: float | None) -> float:
    """Dispatch-only send margin for strict minimum-spacing domains.

    Gate 2B spacing evidence (gate2b-spacing/REPORT.md): reservation
    marks are spaced >= nominal, but receive gap = mark gap +
    mark-to-send lag differential, shrinking gaps by up to 66 ms
    locally (worst 0.9336 s at 1.0 s nominal). Holding the send until
    mark + margin makes the differential negligible when the margin
    exceeds it; >=100 ms for 1 s domains per the experiment. Sized
    from local measurements; hosted re-measurement required before
    strict-spacing acceptance (M28: no guaranteed maximum race window
    is claimed from measurements alone).
    """
    if max_min_spacing_s is None:
        return 0.0
    return min(0.25, max(0.1, 0.1 * float(max_min_spacing_s)))


def _config_matches(row: dict[str, Any], c: DomainConfig) -> bool:
    """True when the stored config equals ``c``'s effective config (C6)."""
    def opt_eq(a: Any, b: Any) -> bool:
        if a is None or b is None:
            return a is None and b is None
        return float(a) == float(b)

    return (
        row["kind"] == c.kind
        and float(row["rate_rps"]) == c.effective_rate_rps
        and int(row["burst"]) == c.burst
        and opt_eq(row["max_concurrency"], c.max_concurrency)
        and opt_eq(row["daily_quota"], c.daily_quota)
        and opt_eq(row["min_spacing_s"], c.effective_spacing_s)
        and opt_eq(row["poll_interval_s"], c.poll_interval_s)
    )


def _avail(t: datetime, tokens: float, updated_at: datetime, rate: float, burst: int) -> float:
    return min(float(burst), tokens + rate * (t - updated_at).total_seconds())


def _eligible(
    now: datetime, row: dict[str, Any], *, apply_poll: bool = False
) -> datetime:
    rate = float(row["rate_rps"])
    burst = int(row["burst"])
    avail = _avail(now, float(row["tokens"]), row["updated_at"], rate, burst)
    t = now if avail >= 1.0 - EPS else now + timedelta(seconds=(1.0 - avail) / rate)
    spacing = row["min_spacing_s"]
    if spacing is not None:
        for anchor in (row["next_slot_at"], row["last_dispatch_at"]):
            # '-infinity' anchors come back naive from asyncpg; skip them.
            if anchor is not None and anchor.year > 1000:
                t = max(t, anchor + timedelta(seconds=float(spacing)))
    # B60: the poll floor binds poll-initiation admissions only,
    # anchored on the last poll stamp — never on next_slot_at,
    # which every admission re-stamps (that made the poll cap an
    # inter-request spacing blocking pagination/detail fetches).
    poll = row["poll_interval_s"]
    if apply_poll and poll is not None:
        anchor = row.get("last_poll_at")
        if anchor is not None and anchor.year > 1000:
            t = max(t, anchor + timedelta(seconds=float(poll)))
    if row["cooldown_until"] is not None:
        t = max(t, row["cooldown_until"])
    quota = row["daily_quota"]
    if (
        quota is not None
        and row["quota_day"] == now.date()
        and int(row["quota_used"]) >= int(quota)
    ):
        t = max(t, datetime(now.year, now.month, now.day, tzinfo=UTC) + timedelta(days=1))
    return t


_READ_DOMAINS_SQL = text(
    """
    SELECT domain_key, kind, rate_rps, burst, max_concurrency, daily_quota,
           min_spacing_s, poll_interval_s, tokens, updated_at, next_slot_at,
           last_dispatch_at, last_poll_at, cooldown_until, generation,
           quota_day, quota_used, inflight
    FROM rate_domain
    WHERE domain_key = ANY(CAST(:keys AS text[]))
    ORDER BY domain_key
    """
)
# Back-compat alias (evidence harnesses import the old name).
_LOCK_DOMAINS_SQL = _READ_DOMAINS_SQL


async def lock_domains(session: AsyncSession, keys: list[str]) -> None:
    """Take transaction-scoped advisory locks for ``keys`` (C1).

    Locks are acquired in sorted key order and held to transaction
    end; they write no WAL. This is the ``rate_domain`` position of
    the merged Track B/E lock order: a caller that also locks
    storage tables must hold ``storage_budget_state`` /
    ``retention_state`` locks first, call this, and only then lock
    ``rate_reservation`` / ``job`` rows. Every domain-mutating path
    in this module calls this before writing; row UPDATEs afterwards
    are serialized by these locks, so no lock cycle can form.
    """
    for key in sorted(set(keys)):
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": key},
        )


_UPSERT_DOMAIN_SQL = text(
    """
    INSERT INTO rate_domain (
        domain_key, kind, rate_rps, burst, max_concurrency, daily_quota,
        min_spacing_s, poll_interval_s, tokens, updated_at
    ) VALUES (
        :key, :kind, :rate, :burst, :conc, :quota, :spacing, :poll,
        :tokens, clock_timestamp()
    )
    ON CONFLICT (domain_key) DO UPDATE SET
        rate_rps = EXCLUDED.rate_rps, burst = EXCLUDED.burst,
        max_concurrency = EXCLUDED.max_concurrency,
        daily_quota = EXCLUDED.daily_quota,
        min_spacing_s = EXCLUDED.min_spacing_s,
        poll_interval_s = EXCLUDED.poll_interval_s,
        generation = rate_domain.generation + 1
    """
)

_UPDATE_DOMAIN_SQL = text(
    """
    UPDATE rate_domain
    SET tokens = :tokens, updated_at = :t, next_slot_at = :t,
        quota_day = :qday, quota_used = :qused,
        last_poll_at = CASE WHEN :stamp_poll THEN :t ELSE last_poll_at END
    WHERE domain_key = :key
    """
)

_UPDATE_DOMAIN_WITH_COUNTER_SQL = text(
    """
    UPDATE rate_domain
    SET tokens = :tokens, updated_at = :t, next_slot_at = :t,
        quota_day = :qday, quota_used = :qused,
        admissions_total = admissions_total + 1, last_admitted_at = :now,
        last_poll_at = CASE WHEN :stamp_poll THEN :t ELSE last_poll_at END
    WHERE domain_key = :key
    """
)

_READ_DOMAIN_CONFIG_SQL = text(
    """
    SELECT domain_key, kind, rate_rps, burst, max_concurrency,
           daily_quota, min_spacing_s, poll_interval_s
    FROM rate_domain
    WHERE domain_key = ANY(CAST(:keys AS text[]))
    """
)

_HEAD_CHECK_SQL = text(
    """
    SELECT w.id, w.source_id, w.domain_keys, w.enqueued_at,
           COALESCE(d.admissions_total, 0) AS admissions
    FROM rate_waiter w
    LEFT JOIN rate_domain d ON d.domain_key = 'source:' || w.source_id::text
    WHERE :domain_key = ANY(w.domain_keys)
    ORDER BY (w.enqueued_at <= clock_timestamp() - make_interval(secs => :aging)) DESC,
             COALESCE(d.admissions_total, 0) ASC, w.enqueued_at ASC, w.id ASC
    LIMIT 1
    """
)


class PgRateLimiter:
    """Distributed limiter bound to one source/platform identity.

    One instance per task (worker-built). ``session_factory`` must
    yield independent short transactions; the limiter never holds a
    session across a sleep.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        source_id: str,
        platform_key: str,
        source_rate_rps: float = DEFAULT_RATE_RPS,
        source_max_concurrency: int = 1,
        shared_key: str | None = None,
        task_id: int | None = None,
        claim_token: str | None = None,
        stats: LimiterStats | None = None,
    ) -> None:
        self._factory = session_factory
        self.source_id = source_id
        self.platform_key = platform_key
        self.source_rate_rps = max(0.1, source_rate_rps)
        self.source_max_concurrency = max(1, source_max_concurrency)
        # G2: shared-core platforms provision their shared domain by
        # default; explicit shared_key (source onboarding) overrides.
        self.shared_key = shared_key or SHARED_CORE_KEYS.get(platform_key)
        self.task_id = task_id
        self.claim_token = claim_token
        self.stats = stats or LimiterStats()
        self._ensured: set[str] = set()
        # B60: poll-initiation token. The worker marks a fresh
        # listing run; the next acquire() consumes the mark and is
        # admitted as the poll initiation (poll floor applied +
        # last_poll_at stamped). Every other acquire — pagination,
        # detail, enrichment, staged continuations — is a plain
        # request governed by rate/burst/spacing/quota/cooldown.
        self._poll_pending = False

    def mark_poll_initiation(self) -> None:
        """Mark the next acquire() as a listing-poll initiation.

        Called once per fresh extraction run (never for staged
        continuations or enrichment detail fetches). Per-source
        claim exclusion (M5) ensures one run per source at a time,
        so the instance-local token cannot double-stamp a poll.
        """
        self._poll_pending = True

    # -- domain provisioning -------------------------------------------------

    def _configs_for(self, url: str) -> list[DomainConfig]:
        # Route derives from the actual host (R2/R3): API caps and
        # the route-distinct platform domain apply only on the
        # platform's authenticated API host.
        route = route_of(self.platform_key, url)
        caps = platform_caps(self.platform_key, route)
        if route == ROUTE_PUBLIC:
            source_caps = dict(_SOURCE_CAPS.get(self.platform_key, {}))
        else:
            source_caps = dict(_SOURCE_ROUTE_CAPS.get((self.platform_key, route), {}))
        configs = [
            DomainConfig(
                key=f"source:{self.source_id}", kind="source",
                rate_rps=self.source_rate_rps,
                max_concurrency=self.source_max_concurrency,
                **{k: v for k, v in source_caps.items()},
            ),
            DomainConfig(key=f"host:{host_of(url)}", kind="host", **caps),
        ]
        # G1/R4: self-hosted board engines get source + host only; a
        # platform domain would serialize unrelated boards.
        if self.platform_key not in SELF_HOSTED_PLATFORMS:
            configs.append(
                DomainConfig(
                    key=platform_domain_key(self.platform_key, route),
                    kind="platform", **caps,
                )
            )
        if self.shared_key:
            configs.append(DomainConfig(key=f"shared:{self.shared_key}", kind="shared", **caps))
        return configs

    async def ensure_domains(self, configs: list[DomainConfig]) -> None:
        """Provision domains, writing only on change (C6).

        Steady state is a read-only compare under advisory locks
        (zero WAL); a missing or changed config upserts in the same
        transaction and bumps ``generation``. Advisory locks (C1)
        serialize provisioning against admission and concurrent
        config writers, so concurrent updates are preserved.
        """
        missing = sorted(
            (c for c in configs if c.key not in self._ensured), key=lambda c: c.key
        )
        if not missing:
            return
        async with self._factory() as session:
            async with session.begin():
                await lock_domains(session, [c.key for c in missing])
                existing = {
                    r["domain_key"]: dict(r)
                    for r in (
                        await session.execute(
                            _READ_DOMAIN_CONFIG_SQL,
                            {"keys": [c.key for c in missing]},
                        )
                    ).mappings()
                }
                for c in missing:
                    row = existing.get(c.key)
                    if row is not None and _config_matches(row, c):
                        continue
                    await session.execute(
                        _UPSERT_DOMAIN_SQL,
                        {
                            "key": c.key, "kind": c.kind, "rate": c.effective_rate_rps,
                            "burst": c.burst, "conc": c.max_concurrency,
                            "quota": c.daily_quota, "spacing": c.effective_spacing_s,
                            "poll": c.poll_interval_s, "tokens": float(c.burst),
                        },
                    )
        self.stats.transactions += 1
        self._ensured.update(c.key for c in missing)

    # -- admission -----------------------------------------------------------

    async def _precheck(
        self, keys: list[str], waiter_id: uuid.UUID, remaining_s: float,
        *, apply_poll: bool = False,
    ) -> str:
        """Unlocked advisory snapshot (C4/C5): 'locked' or 'wait'.

        Read-only and WAL-free. Never authorizes admission or
        rejection: 'locked' only means the locked path is worth
        entering (head, rejectable, or waiter missing); the locked
        path re-reads under advisory locks and decides.
        """
        self.stats.poll_prechecks += 1
        async with self._factory() as session:
            rows = [
                dict(r)
                for r in (
                    await session.execute(_READ_DOMAINS_SQL, {"keys": keys})
                ).mappings()
            ]
            if len(rows) != len(keys):
                return "locked"  # locked path raises the missing-domain error
            mine = (
                await session.execute(
                    text("SELECT 1 FROM rate_waiter WHERE id = :id"),
                    {"id": waiter_id},
                )
            ).first()
            if mine is None:
                return "locked"  # first attempt or waiter pruned: re-insert locked
            now = (
                await session.execute(text("SELECT clock_timestamp()"))
            ).scalar_one()
            earliest = max(_eligible(now, r, apply_poll=apply_poll) for r in rows)
            if (earliest - now).total_seconds() > remaining_s:
                return "locked"  # locked path confirms the rejection
            for key in keys:
                head = (
                    await session.execute(
                        _HEAD_CHECK_SQL, {"domain_key": key, "aging": AGING_WINDOW_S}
                    )
                ).mappings().first()
                if head is None or head["id"] != waiter_id:
                    return "wait"
            return "locked"

    async def _admit_once(
        self, keys: list[str], waiter_id: uuid.UUID, remaining_s: float,
        *, waiter_queued: bool = False, apply_poll: bool = False,
    ) -> _Permit | None:
        """One locked admission attempt. None = not fairness head.

        Authoritative for both admission and rejection. The deadline
        check runs before any write, so a confirmed rejection writes
        nothing beyond removing an already-queued waiter (C5); the
        waiter row is inserted inside this transaction (C3) and
        persists across polls via ON CONFLICT DO NOTHING. The
        transaction is committed explicitly on every exit path so
        cleanup writes are never rolled back by a raise.
        """
        self.stats.admission_attempts += 1
        async with self._factory() as session:
            await lock_domains(session, keys)
            rows = [
                dict(r)
                for r in (
                    await session.execute(_READ_DOMAINS_SQL, {"keys": keys})
                ).mappings()
            ]
            if len(rows) != len(keys):
                await session.rollback()
                raise RuntimeError(f"missing rate domains: {keys}")
            now = (
                await session.execute(text("SELECT clock_timestamp()"))
            ).scalar_one()
            dispatch_at = max(_eligible(now, r, apply_poll=apply_poll) for r in rows)
            if (dispatch_at - now).total_seconds() > remaining_s:
                if waiter_queued:
                    await session.execute(
                        text("DELETE FROM rate_waiter WHERE id = :id"), {"id": waiter_id}
                    )
                await session.commit()
                self.stats.transactions += 1
                self.stats.rejections += 1
                raise RateLimitRejected(dispatch_at)
            await session.execute(
                text(
                    "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                    "VALUES (:id, CAST(:source AS uuid), CAST(:keys AS text[])) "
                    "ON CONFLICT (id) DO NOTHING"
                ),
                {"id": waiter_id, "source": self.source_id, "keys": keys},
            )
            for key in keys:
                head = (
                    await session.execute(
                        _HEAD_CHECK_SQL, {"domain_key": key, "aging": AGING_WINDOW_S}
                    )
                ).mappings().first()
                if head is None or head["id"] != waiter_id:
                    await session.commit()
                    self.stats.transactions += 1
                    self.stats.fairness_waits += 1
                    return None
            source_key = f"source:{self.source_id}"
            for r in rows:
                new_tokens = (
                    _avail(dispatch_at, float(r["tokens"]), r["updated_at"],
                           float(r["rate_rps"]), int(r["burst"])) - 1.0
                )
                quota_used = int(r["quota_used"])
                quota_day = r["quota_day"]
                if r["daily_quota"] is not None:
                    if quota_day != now.date():
                        quota_day, quota_used = now.date(), 1
                    else:
                        quota_used += 1
                # C2: fairness counter folds into the source row's
                # loop UPDATE (one fewer heap update per admission).
                update_sql = (
                    _UPDATE_DOMAIN_WITH_COUNTER_SQL
                    if r["domain_key"] == source_key else _UPDATE_DOMAIN_SQL
                )
                await session.execute(
                    update_sql,
                    {"tokens": new_tokens, "t": dispatch_at, "key": r["domain_key"],
                     "qday": quota_day, "qused": quota_used, "now": now,
                     # B60: only a poll-initiation admission stamps
                     # the poll anchor, and only on poll-capped domains.
                     "stamp_poll": bool(apply_poll and r["poll_interval_s"] is not None)},
                )
            max_rate = max(float(r["rate_rps"]) for r in rows)
            reservation_id = uuid.uuid4()
            fencing_token = uuid.uuid4()
            expires_at = dispatch_at + timedelta(seconds=grace_s(max_rate))
            await session.execute(
                text(
                    """
                    INSERT INTO rate_reservation (
                        id, source_id, task_id, claim_token, fencing_token,
                        domain_keys, dispatch_at, expires_at, state
                    ) VALUES (
                        :id, CAST(:source AS uuid), :task, CAST(:claim AS uuid),
                        :fence, CAST(:keys AS text[]), :t, :exp, 'reserved'
                    )
                    """
                ),
                {
                    "id": reservation_id, "source": self.source_id,
                    "task": self.task_id, "claim": self.claim_token,
                    "fence": fencing_token, "keys": keys,
                    "t": dispatch_at, "exp": expires_at,
                },
            )
            await session.execute(
                text("DELETE FROM rate_waiter WHERE id = :id"), {"id": waiter_id}
            )
            await session.commit()
        self.stats.transactions += 1
        self.stats.admissions += 1
        if self.stats.admissions % 64 == 0:
            await self.prune()
        return _Permit(reservation_id, fencing_token, dispatch_at, expires_at, keys, self.stats)

    async def _admit(
        self, keys: list[str], deadline: float | None, *, apply_poll: bool = False
    ) -> _Permit:
        waiter_id = uuid.uuid4()
        waiter_queued = False
        try:
            while True:
                remaining = (
                    float("inf") if deadline is None else deadline - time.monotonic()
                )
                if remaining <= 0:
                    raise DeadlineExceeded("rate-limit admission exceeds deadline")
                if waiter_queued:
                    # C4: poll unlocked; enter the locked path only
                    # when head, rejectable, or the waiter vanished.
                    if await self._precheck(
                        keys, waiter_id, remaining, apply_poll=apply_poll
                    ) == "wait":
                        await asyncio.sleep(WAITER_POLL_S)
                        continue
                try:
                    permit = await self._admit_once(
                        keys, waiter_id, remaining, waiter_queued=waiter_queued,
                        apply_poll=apply_poll,
                    )
                except RateLimitRejected:
                    waiter_queued = False  # deleted inside the locked txn
                    raise
                waiter_queued = True
                if permit is not None:
                    return permit
                await asyncio.sleep(WAITER_POLL_S)
        except BaseException:
            if waiter_queued:
                async with self._factory() as session:
                    await session.execute(
                        text("DELETE FROM rate_waiter WHERE id = :id"), {"id": waiter_id}
                    )
                    await session.commit()
            raise

    # -- dispatch revalidation ------------------------------------------------

    async def _revalidate(self, permit: _Permit) -> str:
        """'dispatch' now, 'retry' shortly (spacing/concurrency), or
        'expired' (re-reserve)."""
        self.stats.revalidation_txns += 1
        async with self._factory() as session:
            async with session.begin():
                # Global lock order (Gate C merged order, Track E joint
                # review 2026-12-08): storage_budget_state →
                # retention_state → rate_domain (key order) →
                # rate_reservation → job → job_cluster →
                # job_occurrence → change_event → job_tombstone →
                # storage_admission_reservation. This module locks only
                # rate_domain rows first (key order), then
                # the reservation row — every limiter transaction follows
                # it, so no lock cycle can form.
                await lock_domains(session, permit.domain_keys)
                rows = [
                    dict(r)
                    for r in (
                        await session.execute(
                            _READ_DOMAINS_SQL, {"keys": permit.domain_keys}
                        )
                    ).mappings()
                ]
                res = (
                    await session.execute(
                        text(
                            "SELECT state, fencing_token, expires_at FROM rate_reservation "
                            "WHERE id = :id FOR UPDATE"
                        ),
                        {"id": permit.reservation_id},
                    )
                ).mappings().first()
                if (
                    res is None
                    or res["state"] != "reserved"
                    or res["fencing_token"] != permit.fencing_token
                ):
                    return "expired"
                now = (
                    await session.execute(text("SELECT clock_timestamp()"))
                ).scalar_one()
                if now < permit.dispatch_at:
                    # PERF-2026-12-10-02: the caller's sleep runs on
                    # the app clock; under app/DB skew it can wake
                    # before the slot. Never dispatch early — the
                    # slot time is DB-authoritative. The caller
                    # sleeps the DB-derived remainder (not the fixed
                    # retry floor, which can overshoot the grace
                    # window and force expiry churn).
                    permit.retry_after_s = (
                        permit.dispatch_at - now
                    ).total_seconds()
                    return "retry"
                if now > res["expires_at"]:
                    # Past grace: dispatching late is still ordered (and
                    # therefore safe) iff no later slot on a shared
                    # domain has come due; crossing that slot would
                    # bunch dispatches, so only then expire. Without
                    # this, wake lateness above grace livelocks under
                    # load (every dispatch expires, none progresses).
                    next_slot = (
                        await session.execute(
                            text(
                                """
                                SELECT min(dispatch_at) FROM rate_reservation
                                WHERE state IN ('reserved', 'dispatched', 'completed')
                                  AND id <> :id
                                  AND dispatch_at > :t
                                  AND domain_keys && CAST(:keys AS text[])
                                """
                            ),
                            {"id": permit.reservation_id, "t": permit.dispatch_at,
                             "keys": permit.domain_keys},
                        )
                    ).scalar_one()
                    if next_slot is not None and now >= next_slot:
                        await session.execute(
                            text("UPDATE rate_reservation SET state = 'expired' WHERE id = :id"),
                            {"id": permit.reservation_id},
                        )
                        return "expired"
                if self.task_id is not None and self.claim_token is not None:
                    claim = (
                        await session.execute(
                            text(
                                "SELECT state, claim_token FROM serverless_task_queue "
                                "WHERE id = :id"
                            ),
                            {"id": self.task_id},
                        )
                    ).mappings().first()
                    if (
                        claim is None
                        or claim["state"] != "running"
                        or str(claim["claim_token"]) != str(self.claim_token)
                    ):
                        await session.execute(
                            text(
                                "UPDATE rate_reservation SET state = 'cancelled' WHERE id = :id"
                            ),
                            {"id": permit.reservation_id},
                        )
                        self.stats.stale_fences += 1
                        raise StaleWorker("task claim no longer current")
                if any(
                    r["max_concurrency"] is not None
                    and int(r["inflight"]) >= int(r["max_concurrency"])
                    for r in rows
                ):
                    # PERF-2026-12-10-01: reclaim slots leaked by
                    # workers that crashed after dispatch, then
                    # re-read so every check below sees fresh rows.
                    if await self._expire_stale_dispatched(
                        session, permit.domain_keys, now
                    ):
                        rows = [
                            dict(r2)
                            for r2 in (
                                await session.execute(
                                    _READ_DOMAINS_SQL,
                                    {"keys": permit.domain_keys},
                                )
                            ).mappings()
                        ]
                for r in rows:
                    if r["cooldown_until"] is not None and r["cooldown_until"] > now:
                        await session.execute(
                            text(
                                "UPDATE rate_reservation SET state = 'expired' WHERE id = :id"
                            ),
                            {"id": permit.reservation_id},
                        )
                        return "expired"
                    spacing = r["min_spacing_s"]
                    if (
                        spacing is not None
                        and r["last_dispatch_at"] is not None
                        and now < r["last_dispatch_at"] + timedelta(seconds=float(spacing))
                    ):
                        return "retry"  # caller sleeps briefly, then re-checks
                    cap = r["max_concurrency"]
                    if cap is not None and int(r["inflight"]) >= int(cap):
                        return "retry"
                await session.execute(
                    text(
                        "UPDATE rate_reservation SET state = 'dispatched', "
                        "dispatched_at = clock_timestamp() WHERE id = :id"
                    ),
                    {"id": permit.reservation_id},
                )
                await session.execute(
                    text(
                        "UPDATE rate_domain SET inflight = inflight + 1, "
                        "last_dispatch_at = clock_timestamp() "
                        "WHERE domain_key = ANY(CAST(:keys AS text[]))"
                    ),
                    {"keys": permit.domain_keys},
                )
                # Record the dispatch mark so acquire() can enforce the
                # strict-spacing send margin (Gate 2B spacing evidence:
                # receive gap = mark gap + mark-to-send lag differential;
                # a dispatch-only margin absorbs the differential).
                # Margin derives from the DB rows (authoritative), not
                # the caller's configs.
                permit.dispatch_mark = (
                    await session.execute(text("SELECT clock_timestamp()"))
                ).scalar_one()
                permit.send_margin_s = strict_send_margin_s(
                    max(
                        (float(r["min_spacing_s"]) for r in rows if r["min_spacing_s"]),
                        default=None,
                    )
                )
        self.stats.transactions += 1
        self.stats.dispatches += 1
        return "dispatch"

    async def _expire_stale_dispatched(
        self, session: AsyncSession, keys: list[str] | None, now: datetime
    ) -> int:
        """Expire dispatched reservations older than DISPATCH_TTL_S
        and return their inflight slots (PERF-2026-12-10-01).

        Caller holds the domain advisory locks (lock order:
        domains → reservation). A worker that is merely slow past
        the TTL loses its slot accounting only: its _finish floors
        inflight at 0 and its reservation update no-ops.
        """
        expired = (
            await session.execute(
                text(
                    """
                    UPDATE rate_reservation SET state = 'expired'
                    WHERE state = 'dispatched'
                      AND dispatched_at < :cutoff
                      AND (CAST(:keys AS text[]) IS NULL
                           OR domain_keys && CAST(:keys AS text[]))
                    RETURNING domain_keys
                    """
                ),
                {
                    "cutoff": now - timedelta(seconds=DISPATCH_TTL_S),
                    "keys": keys,
                },
            )
        ).mappings().all()
        if not expired:
            return 0
        decrements: dict[str, int] = {}
        for row in expired:
            for key in row["domain_keys"]:
                decrements[key] = decrements.get(key, 0) + 1
        for key, n in decrements.items():
            await session.execute(
                text(
                    "UPDATE rate_domain "
                    "SET inflight = GREATEST(inflight - :n, 0) "
                    "WHERE domain_key = :key"
                ),
                {"n": n, "key": key},
            )
        return len(expired)

    async def _abort_dispatch(self, permit: _Permit) -> None:
        """Undo a dispatch mark whose send must not happen (a
        cooldown landed during the margin hold): release the
        inflight slot and expire the reservation."""
        async with self._factory() as session:
            async with session.begin():
                await lock_domains(session, permit.domain_keys)
                updated = await session.execute(
                    text(
                        "UPDATE rate_reservation SET state = 'expired' "
                        "WHERE id = :id AND state = 'dispatched'"
                    ),
                    {"id": permit.reservation_id},
                )
                if (cast("CursorResult[Any]", updated).rowcount or 0) == 1:
                    await session.execute(
                        text(
                            "UPDATE rate_domain "
                            "SET inflight = GREATEST(inflight - 1, 0) "
                            "WHERE domain_key = ANY(CAST(:keys AS text[]))"
                        ),
                        {"keys": permit.domain_keys},
                    )
        self.stats.transactions += 1

    async def _cooldown_active(self, permit: _Permit) -> bool:
        async with self._factory() as session:
            row = (
                await session.execute(
                    text(
                        "SELECT bool_or(cooldown_until > clock_timestamp()) "
                        "FROM rate_domain "
                        "WHERE domain_key = ANY(CAST(:keys AS text[]))"
                    ),
                    {"keys": permit.domain_keys},
                )
            ).scalar_one()
        self.stats.transactions += 1
        return bool(row)

    async def _finish(self, permit: _Permit, *, dispatched: bool) -> None:
        async with self._factory() as session:
            async with session.begin():
                # Global lock order: domains (key order) before reservation.
                await lock_domains(session, permit.domain_keys)
                if dispatched:
                    # Post-send anchoring (Gate 2B spacing): re-stamp
                    # last_dispatch_at at send completion so the next
                    # worker's spacing floor anchors on the actual
                    # send, not the pre-send mark. Combined with the
                    # dispatch-only margin (covers the in-flight
                    # window), observed gaps stay >= nominal whenever
                    # the predecessor has finished.
                    await session.execute(
                        text(
                            "UPDATE rate_domain SET inflight = GREATEST(inflight - 1, 0), "
                            "last_dispatch_at = clock_timestamp() "
                            "WHERE domain_key = ANY(CAST(:keys AS text[]))"
                        ),
                        {"keys": permit.domain_keys},
                    )
                    await session.execute(
                        text(
                            "UPDATE rate_reservation SET state = 'completed' "
                            "WHERE id = :id AND state = 'dispatched'"
                        ),
                        {"id": permit.reservation_id},
                    )
                else:
                    await session.execute(
                        text(
                            "UPDATE rate_reservation SET state = 'cancelled' "
                            "WHERE id = :id AND state = 'reserved'"
                        ),
                        {"id": permit.reservation_id},
                    )
        self.stats.transactions += 1

    # -- public API ------------------------------------------------------------

    @asynccontextmanager
    async def acquire(
        self, url: str, deadline: float | None = None
    ) -> AsyncIterator[_Permit]:
        """Admit, wait connection-free, revalidate, dispatch, release.

        Mirrors the legacy limiter's contract: raises DeadlineExceeded
        (consuming nothing) when admission cannot fit, and
        StaleWorker when the task claim fence fails (M19).
        """
        configs = self._configs_for(url)
        await self.ensure_domains(configs)
        keys = sorted(c.key for c in configs)
        # B60: consume the poll-initiation mark once; readmits of
        # this same acquire keep poll semantics (the stamp lands on
        # the admission that actually dispatches).
        apply_poll = self._poll_pending
        self._poll_pending = False
        readmits = 0
        while True:
            try:
                permit = await self._admit(keys, deadline, apply_poll=apply_poll)
            except RateLimitRejected as exc:
                raise DeadlineExceeded(str(exc)) from exc
            wait = (permit.dispatch_at - datetime.now(UTC)).total_seconds()
            if wait > 0:
                if deadline is not None and time.monotonic() + wait > deadline:
                    await self._finish(permit, dispatched=False)
                    raise DeadlineExceeded("rate-limit wait exceeds deadline")
                await asyncio.sleep(wait)  # no connection held (M18)
            dispatched = False
            # Deadline pre-check uses the margin cap (0.25 s) when the
            # configs indicate a strict-spacing domain; the exact
            # margin derives from DB rows at revalidation time.
            margin_cap_s = (
                0.25
                if any(c.min_spacing_s for c in configs)
                else 0.0
            )
            try:
                while True:
                    # Do not stamp a dispatch mark whose margin wait
                    # would cross the deadline; re-reserve instead.
                    if (
                        deadline is not None
                        and time.monotonic() + margin_cap_s > deadline
                    ):
                        break
                    verdict = await self._revalidate(permit)
                    if verdict == "dispatch":
                        dispatched = True
                        break
                    if verdict == "expired":
                        break
                    # Spacing/concurrency not yet satisfiable: brief
                    # connection-free pause, bounded by the deadline.
                    if deadline is not None and time.monotonic() >= deadline:
                        break
                    pause = REVALIDATE_RETRY_SLEEP_S
                    if permit.retry_after_s is not None:
                        pause = min(pause, max(0.001, permit.retry_after_s))
                        permit.retry_after_s = None
                    await asyncio.sleep(pause)
                if not dispatched:
                    await self._finish(permit, dispatched=False)
                    readmits += 1
                    self.stats.readmits += 1
                    if deadline is not None and time.monotonic() >= deadline:
                        raise DeadlineExceeded("rate-limit re-reserve exceeds deadline")
                    continue
                if permit.send_margin_s > 0 and permit.dispatch_mark is not None:
                    # Hold the send until mark + margin (connection-free)
                    # so mark-to-send lag differentials cannot shrink
                    # the observed gap below nominal spacing.
                    hold = (
                        permit.dispatch_mark
                        + timedelta(seconds=permit.send_margin_s)
                        - datetime.now(UTC)
                    ).total_seconds()
                    if hold > 0:
                        await asyncio.sleep(hold)
                    # PERF-2026-12-10-03: a 429 cooldown may have
                    # landed during the hold (another worker's
                    # response). The send must not proceed inside
                    # it: abort the dispatch and re-reserve.
                    if await self._cooldown_active(permit):
                        await self._abort_dispatch(permit)
                        dispatched = False
                        readmits += 1
                        self.stats.readmits += 1
                        if deadline is not None and time.monotonic() >= deadline:
                            raise DeadlineExceeded(
                                "rate-limit cooldown exceeds deadline"
                            )
                        continue
                yield permit
                return
            finally:
                await self._finish(permit, dispatched=dispatched)

    async def note_rate_limited(
        self, url: str, retry_after_s: float | None
    ) -> float:
        """Propagate a 429 as a shared cooldown on host+platform (+shared).

        Decision 3 composition (supersedes the G5 300 s cap): the
        full Retry-After is persisted on every applicable domain, so
        no worker sharing the domain can dispatch before it elapses;
        the value is also returned as the caller's run deferral.

        PERF-2026-12-10-15 (Uzair Decision 3, 2026-12-10): valid
        values beyond the 86,400 s threshold are NOT truncated.
        They persist in full as a fail-closed quarantine
        (quarantine_reason recorded; >30 days also flags operator
        review) and release only at expiry. Malformed values
        (absent, non-positive, non-finite) take the bounded
        default cooldown and never quarantine. A later shorter
        cooldown never shortens an active quarantine: the
        quarantine fields follow whichever expiry wins the
        GREATEST, exactly like cooldown_until itself.
        """
        seconds, qreason, qreview = classify_retry_after(retry_after_s)
        keys = [f"host:{host_of(url)}"]
        if self.platform_key not in SELF_HOSTED_PLATFORMS:
            # Route-distinct (R2/R3): a public-route 429 cools the
            # public platform domain, an API-route 429 the API one.
            keys.append(platform_domain_key(self.platform_key, route_of(self.platform_key, url)))
        if self.shared_key:
            keys.append(f"shared:{self.shared_key}")
        async with self._factory() as session:
            async with session.begin():
                await lock_domains(session, keys)
                await session.execute(
                text(
                    """
                    WITH cand AS (
                        SELECT clock_timestamp()
                               + make_interval(secs => :secs) AS until
                    )
                    UPDATE rate_domain d
                    SET cooldown_until = GREATEST(
                            COALESCE(d.cooldown_until, '-infinity'::timestamptz),
                            cand.until),
                        quarantine_reason = CASE
                            WHEN cand.until
                                 >= COALESCE(d.cooldown_until, '-infinity'::timestamptz)
                            THEN CAST(:qreason AS text)
                            ELSE d.quarantine_reason END,
                        quarantine_review_required = CASE
                            WHEN cand.until
                                 >= COALESCE(d.cooldown_until, '-infinity'::timestamptz)
                            THEN :qreview
                            ELSE d.quarantine_review_required END,
                        generation = d.generation + 1
                    FROM cand
                    WHERE d.domain_key = ANY(CAST(:keys AS text[]))
                    """
                ),
                {"secs": seconds, "keys": keys,
                 "qreason": qreason, "qreview": qreview},
                )
        self.stats.transactions += 1
        self.stats.cooldowns_set += 1
        if qreason is not None:
            self.stats.quarantines_set += 1
        return seconds

    async def snapshot(self, url: str) -> tuple[float, float, float]:
        """(available_tokens, rate, burst) for the URL's host domain."""
        await self.ensure_domains(self._configs_for(url))
        key = f"host:{host_of(url)}"
        async with self._factory() as session:
            row = (
                await session.execute(
                    text(
                        "SELECT tokens, updated_at, rate_rps, burst, "
                        "clock_timestamp() AS now FROM rate_domain WHERE domain_key = :key"
                    ),
                    {"key": key},
                )
            ).mappings().first()
        self.stats.transactions += 1
        if row is None:  # pragma: no cover - ensured above
            return 1.0, DEFAULT_RATE_RPS, 1.0
        avail = _avail(row["now"], float(row["tokens"]), row["updated_at"],
                       float(row["rate_rps"]), int(row["burst"]))
        return avail, float(row["rate_rps"]), float(row["burst"])

    async def domain_status(self, url: str) -> list[dict[str, Any]]:
        """Operator-visible cooldown/quarantine state for the URL's domains.

        One entry per applicable domain (host, platform route,
        shared), computed against the database clock. ``quarantined``
        is effective state: a recorded quarantine whose expiry has
        passed reports False (admission already honours
        ``cooldown_until`` directly; prune clears the stale fields).
        """
        await self.ensure_domains(self._configs_for(url))
        keys = sorted(c.key for c in self._configs_for(url))
        async with self._factory() as session:
            rows = [
                dict(r)
                for r in (
                    await session.execute(
                        text(
                            """
                            SELECT domain_key, cooldown_until,
                                   quarantine_reason,
                                   quarantine_review_required,
                                   clock_timestamp() AS now
                            FROM rate_domain
                            WHERE domain_key = ANY(CAST(:keys AS text[]))
                            ORDER BY domain_key
                            """
                        ),
                        {"keys": keys},
                    )
                ).mappings()
            ]
        self.stats.transactions += 1
        status = []
        for r in rows:
            until = r["cooldown_until"]
            remaining = (
                max(0.0, (until - r["now"]).total_seconds())
                if until is not None else 0.0
            )
            status.append({
                "domain_key": r["domain_key"],
                "cooldown_until": until,
                "cooldown_remaining_s": remaining,
                "quarantined": r["quarantine_reason"] is not None and remaining > 0,
                "quarantine_reason": r["quarantine_reason"],
                "quarantine_review_required": bool(r["quarantine_review_required"]),
            })
        return status

    async def prune(self) -> dict[str, int]:
        """Expire stale reservations and delete aged history (storage bound)."""
        async with self._factory() as session:
            async with session.begin():
                now = (
                    await session.execute(text("SELECT clock_timestamp()"))
                ).scalar_one()
                # PERF-2026-12-10-01: return slots leaked by crashed
                # dispatched workers (global sweep).
                stale_dispatched = await self._expire_stale_dispatched(
                    session, None, now
                )
                expired = await session.execute(
                    text(
                        "UPDATE rate_reservation SET state = 'expired' "
                        "WHERE state = 'reserved' AND expires_at < clock_timestamp()"
                    )
                )
                deleted = await session.execute(
                    text(
                        "DELETE FROM rate_reservation "
                        "WHERE state IN ('completed', 'expired', 'cancelled') "
                        "AND created_at < clock_timestamp() - make_interval(secs => :ret)"
                    ),
                    {"ret": RESERVATION_RETENTION_S},
                )
                waiters = await session.execute(
                    text(
                        "DELETE FROM rate_waiter "
                        "WHERE enqueued_at < clock_timestamp() - make_interval(secs => :ret)"
                    ),
                    {"ret": WAITER_RETENTION_S},
                )
                # PERF-2026-12-10-15: clear quarantine bookkeeping
                # only after expiry (never an early release;
                # admission honours cooldown_until directly).
                quarantines_cleared = await session.execute(
                    text(
                        "UPDATE rate_domain "
                        "SET quarantine_reason = NULL, "
                        "    quarantine_review_required = false "
                        "WHERE quarantine_reason IS NOT NULL "
                        "AND cooldown_until <= clock_timestamp()"
                    )
                )
        self.stats.transactions += 1
        return {
            "expired": cast("CursorResult[Any]", expired).rowcount or 0,
            "stale_dispatched_expired": stale_dispatched,
            "deleted": cast("CursorResult[Any]", deleted).rowcount or 0,
            "waiters_deleted": cast("CursorResult[Any]", waiters).rowcount or 0,
            "quarantines_cleared": (
                cast("CursorResult[Any]", quarantines_cleared).rowcount or 0
            ),
        }
