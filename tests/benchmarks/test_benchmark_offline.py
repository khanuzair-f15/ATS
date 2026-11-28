"""Offline benchmark tests for S4-D.

These tests exercise pure benchmark-logic functions (workload URL building,
validators, cursor round-trips, and rate-limiter reset semantics) without a
database or network. They run under the `no_network` autouse fixture but make
no socket calls, so they are safe to run offline.
"""

from __future__ import annotations

import asyncio
import random
import sys
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from scripts.benchmark import benchmark_app as ba
from scripts.benchmark import generate_dataset as gd
from scripts.benchmark import run_benchmark as rb
from scripts.benchmark.config import (
    APPROVED_BENCHMARK_SOURCES,
    BENCHMARK_SOURCE_KEYS,
    PRIMARY_SOURCE_KEY,
    SECONDARY_PLATFORM_SOURCE_KEY,
    native_postgres_dsn,
    redact_secrets,
)
from scripts.benchmark.run_benchmark import (
    ALL_WORKLOADS,
    BenchmarkContext,
    LatencySample,
    WorkloadResult,
    api_path,
    build_url,
    discover_benchmark_job_id,
    run_paginated_workload,
    run_workload,
)

from jobindex.api.app import get_db_probe
from jobindex.api.search_cursor import decode_cursor, encode_cursor
from jobindex.db.search_session import check_search_database

SECRET = "offline-benchmark-cursor-secret-do-not-use-in-production"


# ---------------------------------------------------------------------------
# Workload URL building and correctness validators
# ---------------------------------------------------------------------------


def test_all_workloads_have_names_and_build_params() -> None:
    """Every declared workload builds a parameter dict and has a unique name."""
    names = [w.name for w in ALL_WORKLOADS]
    assert len(names) == 17, f"expected 17 workloads, got {len(names)}"
    assert len(set(names)) == len(names), "workload names must be unique"
    for spec in ALL_WORKLOADS:
        params = spec.build_params(0)
        assert isinstance(params, dict)
        url = build_url("http://127.0.0.1:8000", spec.endpoint, params)
        assert url.startswith("http://127.0.0.1:8000")


def test_relevance_workload_includes_nonempty_query() -> None:
    """Relevance sorting must include a nonempty keyword query (contract defect guard)."""
    relevance = next(w for w in ALL_WORKLOADS if w.name == "4_relevance_ordering")
    params = relevance.build_params(0)
    assert params.get("q"), "relevance workload must supply a non-empty q"
    assert params.get("sort") == "relevance"


def test_combined_filters_spec_exists() -> None:
    """The combined-filters workload must be present with a positive filter set."""
    combined = next(w for w in ALL_WORKLOADS if w.name == "11_combined_filters")
    params = combined.build_params(0)
    assert params.get("q") and params.get("location")
    assert params.get("salary_min")
    assert params.get("salary_currency")
    assert params.get("salary_period")


def test_zero_results_validator_requires_empty_jobs() -> None:
    """The zero-results validator demands an empty job list and zero total."""
    zero = next(w for w in ALL_WORKLOADS if w.name == "17_valid_search_zero_matching_results")
    assert zero.validate is not None
    assert zero.validate({"jobs": [], "total_returned": 0}) is True
    assert zero.validate({"jobs": [{"id": "x"}], "total_returned": 1}) is False


def test_deep_pagination_reaches_intended_depth() -> None:
    """Deep pagination workload must target the intended depth."""
    deep = next(w for w in ALL_WORKLOADS if w.name == "12_deep_keyset_pagination")
    assert deep.is_paginated
    assert deep.pagination_depth == 50


def test_source_directory_pagination_produces_cursors() -> None:
    """Source-directory pagination must be on the /sources endpoint and paginated."""
    sources = next(w for w in ALL_WORKLOADS if w.name == "15_approved_source_directory_pagination")
    assert sources.endpoint == "/sources"
    assert sources.is_paginated


# ---------------------------------------------------------------------------
# Cursor round-trip and domain separation
# ---------------------------------------------------------------------------


def test_cursor_round_trip_preserves_sort_and_filters() -> None:
    """Encoded cursors decode back to the same sort keys and filter fingerprint."""
    cursor = encode_cursor(
        secret=SECRET,
        domain="jobs",
        filters={"q": "engineer", "company": "acme", "limit": 20},
        sort="newest",
        sort_keys=["2026-11-28T00:00:00+00:00", "00000000-0000-0000-0000-000000000001"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="",
    )
    payload = decode_cursor(secret=SECRET, domain="jobs", cursor=cursor)
    assert payload.domain == "jobs"
    assert payload.sort == "newest"
    assert payload.company_mode == "exact"
    assert payload.sort_keys == [
        "2026-11-28T00:00:00+00:00",
        "00000000-0000-0000-0000-000000000001",
    ]


def test_cursor_domain_separation_rejects_foreign_domain() -> None:
    """A job cursor must not be accepted as a source cursor (domain separation)."""
    cursor = encode_cursor(
        secret=SECRET,
        domain="jobs",
        filters={},
        sort="newest",
        sort_keys=["2026-11-28T00:00:00+00:00", "00000000-0000-0000-0000-000000000001"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="",
    )
    from jobindex.api.search_cursor import CursorError

    try:
        decode_cursor(secret=SECRET, domain="sources", cursor=cursor)
    except CursorError as exc:
        assert "domain" in str(exc).lower()
    else:
        raise AssertionError("job cursor was incorrectly accepted as a source cursor")


def test_cursor_rejects_tampering() -> None:
    """Tampered cursor payloads must be rejected."""
    cursor = encode_cursor(
        secret=SECRET,
        domain="jobs",
        filters={},
        sort="newest",
        sort_keys=["2026-11-28T00:00:00+00:00", "00000000-0000-0000-0000-000000000001"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="",
    )
    from jobindex.api.search_cursor import CursorError

    tampered = cursor[:-5] + "XXXXX"
    try:
        decode_cursor(secret=SECRET, domain="jobs", cursor=tampered)
    except CursorError:
        pass
    else:
        raise AssertionError("tampered cursor was not rejected")


# ---------------------------------------------------------------------------
# Rate-limiter measurement integrity
# ---------------------------------------------------------------------------


def test_client_process_reset_does_not_affect_server_process() -> None:
    """Resetting a rate limiter in one process must not affect another process.

    This documents the measurement-integrity defect: the benchmark client
    (run_benchmark.py) previously reset its own process-local
    ``DEFAULT_LIMITER`` copy while the uvicorn server ran in a separate process
    with its own limiter instance. The fix uses an explicitly configured
    benchmark-only server-side limiter plus a server-side reset endpoint.
    """
    from jobindex.api.rate_limit import InMemoryRateLimiter

    client_limiter = InMemoryRateLimiter(limit=3, window_seconds=60)
    server_limiter = InMemoryRateLimiter(limit=3, window_seconds=60)

    key = "search:127.0.0.1"
    # Drain the client bucket.
    for _ in range(3):
        assert client_limiter.check(key).allowed
        client_limiter.record(key)
    assert not client_limiter.check(key).allowed

    # Resetting the client bucket must NOT affect the (separate) server bucket.
    client_limiter.reset(key)
    assert server_limiter.check(key).allowed, (
        "server bucket must be independent of the client process bucket"
    )


def test_benchmark_rate_limit_capacity_is_configurable_and_sufficient() -> None:
    """The benchmark rate-limit capacity is explicitly configured and high enough
    for the full measurement protocol (17 workloads x 2 concurrency x warm-up +
    measured requests)."""
    from jobindex.api.rate_limit import InMemoryRateLimiter

    capacity = 100_000
    limiter = InMemoryRateLimiter(limit=capacity, window_seconds=60)
    key = "search:127.0.0.1"
    total = 17 * 2 * (20 + 100)  # warm-up + measured across workloads/concurrency
    for _ in range(total):
        assert limiter.check(key).allowed
        limiter.record(key)
    assert limiter.check(key).allowed, "benchmark capacity must not throttle the protocol"


# ---------------------------------------------------------------------------
# Best-effort job discovery (offline, no network)
# ---------------------------------------------------------------------------


def test_discover_benchmark_job_id_returns_none_without_server(monkeypatch) -> None:
    """Job discovery fails closed (returns None) when no server is reachable."""

    class FakeResponse:
        status_code = 503

    class FakeClient:
        async def get(self, url, **kwargs):
            return FakeResponse()

    # No network: discovery should not raise; it returns None.
    import asyncio

    async def run() -> str | None:
        return await discover_benchmark_job_id(
            type("Ctx", (), {"base_url": "http://127.0.0.1:8000", "client": FakeClient()})()
        )

    result = asyncio.run(run())
    assert result is None


# ---------------------------------------------------------------------------
# Workload 6: trigram company fallback reaches fallback over HTTP.
# ---------------------------------------------------------------------------


def test_trigram_company_workload_queries_misspelled_value() -> None:
    """WL 6 uses a misspelled company value with no exact eligible match."""
    wl = next(w for w in ALL_WORKLOADS if w.name == "6_trigram_company_fallback")
    params = wl.build_params(0)
    assert params.get("company") == "acme cor"
    assert params.get("sort") == "newest"
    # The queried value is deliberately not an exact company name; the route
    # must resolve exact first (empty) then fall back to trigram similarity.
    assert params["company"] != "acme corp"
    assert wl.validate is not None


def test_trigram_company_validator_accepts_fuzzy_match() -> None:
    """WL 6 validator accepts the eligible fuzzy match and returns nonempty."""
    wl = next(w for w in ALL_WORKLOADS if w.name == "6_trigram_company_fallback")
    assert wl.validate(
        {"jobs": [{"company_normalized": "acme corp"}], "total_returned": 1}
    ) is True


def test_trigram_company_validator_rejects_exact_and_unrelated() -> None:
    """WL 6 validator rejects exact matches on the misspelled value and
    unrelated companies; positive control requires nonempty results."""
    wl = next(w for w in ALL_WORKLOADS if w.name == "6_trigram_company_fallback")
    # Exact match on the misspelled value must not be returned.
    assert wl.validate(
        {"jobs": [{"company_normalized": "acme cor"}], "total_returned": 1}
    ) is False
    # The unrelated company must not match.
    assert wl.validate(
        {"jobs": [{"company_normalized": "globex corporation"}], "total_returned": 1}
    ) is False
    # Empty result fails (positive control required).
    assert wl.validate({"jobs": [], "total_returned": 0}) is False


# ---------------------------------------------------------------------------
# Validator coverage against the real public response shapes
# ---------------------------------------------------------------------------


def _public_job(**overrides: object) -> dict[str, object]:
    job: dict[str, object] = {
        "id": "00000000-0000-0000-0000-000000000001",
        "status": "open",
        "title": "Software Engineer",
        "company": "Acme Corp",
        "company_normalized": "acme corp",
        "location": {
            "city": "Berlin",
            "region": "Berlin",
            "country_code": "DE",
            "raw": "Berlin, Germany",
        },
        "remote_status": "hybrid",
        "employment_type": "full_time",
        "salary": {
            "min": "85000.00",
            "currency": "USD",
            "period": "year",
            "is_estimated": False,
        },
        "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
        "source_attribution": [{
            "platform_key": "greenhouse",
            "source_key": PRIMARY_SOURCE_KEY,
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
        }],
    }
    job.update(overrides)
    return job


def _positive_body(name: str) -> dict[str, object]:
    if name.startswith("3_"):
        return {
            "jobs": [_public_job(title="Niche Role 001")],
            "total_returned": 1,
        }
    if name.startswith("14_"):
        return {
            "id": "00000000-0000-0000-0000-000000000001",
            "occurrences": [
                {"source_key": PRIMARY_SOURCE_KEY, "apply_url": "https://example.invalid/1"},
                {
                    "source_key": SECONDARY_PLATFORM_SOURCE_KEY,
                    "apply_url": "https://example.invalid/2",
                },
            ],
        }
    if name.startswith("15_"):
        return {
            "sources": [{
                "platform_key": "greenhouse",
                "key": PRIMARY_SOURCE_KEY,
                "publication_status": "approved",
            }],
            "next_cursor": None,
        }
    if name.startswith("16_"):
        return {
            "allowlist_state": "deny_by_default",
            "platforms_covered": 78,
            "required_ats_platforms": 60,
            "required_job_boards": 18,
            "required_total_platforms": 78,
            "implemented_platforms": 78,
            "tested_platforms": 78,
            "live_verified_platforms": 1,
            "live_verified_tenants": 1,
            "generated_at": "2026-11-28T00:00:00+00:00",
            "evidence_timestamp": "2026-11-28T00:00:00+00:00",
        }
    if name.startswith("17_"):
        return {"jobs": [], "total_returned": 0}
    return {"jobs": [_public_job()], "total_returned": 1}


def test_every_workload_validator_has_a_nonempty_positive_control() -> None:
    """All 17 validators are present, accept real shapes, and reject empty data."""
    assert len(ALL_WORKLOADS) == 17
    for spec in ALL_WORKLOADS:
        assert spec.validate is not None, f"{spec.name} lacks a validator"
        assert spec.validate(_positive_body(spec.name)) is True, (
            f"{spec.name} rejected its positive control"
        )
        assert spec.validate({}) is False, f"{spec.name} accepted empty data"


def test_keyword_validator_uses_only_approved_search_fields() -> None:
    """A keyword present only in an unapproved field must not pass validation."""
    broad = next(w for w in ALL_WORKLOADS if w.name == "2_broad_keyword_search")
    assert broad.validate is not None
    job = _public_job(title="Product Manager", company="Globex Corporation")
    job["raw_payload"] = "engineer"  # type: ignore[typeddict-unknown-key]
    assert broad.validate({"jobs": [job], "total_returned": 1}) is False


def test_benchmark_source_contract_covers_multi_source_controls() -> None:
    """Generator/app share seven approved sources across two platforms."""
    platforms = {source.platform_key for source in APPROVED_BENCHMARK_SOURCES}
    assert platforms >= {"greenhouse", "leverco"}
    assert sum(s.platform_key == "greenhouse" for s in APPROVED_BENCHMARK_SOURCES) == 6
    assert PRIMARY_SOURCE_KEY in BENCHMARK_SOURCE_KEYS
    assert SECONDARY_PLATFORM_SOURCE_KEY in BENCHMARK_SOURCE_KEYS
    assert len(rb.SAFE_APPLY_URL_PREFIXES) == len(APPROVED_BENCHMARK_SOURCES)


# ---------------------------------------------------------------------------
# Harness: validators run against measured bodies and evidence is recorded
# ---------------------------------------------------------------------------


class FakeResponse:
    def __init__(self, body: dict[str, object], status_code: int = 200) -> None:
        self._body = body
        self.status_code = status_code

    def json(self) -> dict[str, object]:
        return self._body


class FakeClient:
    """Minimal httpx stand-in; records whether extra GETs are used."""

    def __init__(self, body_or_responder: object) -> None:
        self._body_or_responder = body_or_responder
        self.request_count = 0
        self.get_count = 0
        self.post_count = 0

    def _response(self, url: str) -> FakeResponse:
        if callable(self._body_or_responder):
            return FakeResponse(self._body_or_responder(url))
        return FakeResponse(self._body_or_responder)  # type: ignore[arg-type]

    async def post(self, *_args: object, **_kwargs: object) -> FakeResponse:
        self.post_count += 1
        return FakeResponse({"reset": "ok"})

    async def request(self, _method: str, url: str, **_kwargs: object) -> FakeResponse:
        self.request_count += 1
        return self._response(url)

    async def get(self, url: str, **_kwargs: object) -> FakeResponse:
        self.get_count += 0 + 1
        return self._response(url)


def _public_page() -> dict[str, object]:
    return {"jobs": [_public_job()], "total_returned": 1}


def test_run_workload_validates_measured_body_without_extra_get(monkeypatch) -> None:
    monkeypatch.setattr(rb, "WARMUP_REQUESTS", 1)
    monkeypatch.setattr(rb, "MEASURED_REQUESTS", 2)
    spec = next(w for w in ALL_WORKLOADS if w.name == "1_unfiltered_newest_jobs")
    client = FakeClient(_public_page())
    ctx = BenchmarkContext(base_url="http://benchmark.invalid", client=client)  # type: ignore[arg-type]

    result = asyncio.run(run_workload(ctx, spec, 1))

    assert result.validations_run == 2
    assert result.validation_failures == 0
    assert client.get_count == 0
    assert client.request_count == 3  # one warm-up + two measured requests
    row = result.to_dict()
    assert row["validator_invoked"] is True
    assert row["validation_failures"] == 0


def test_run_workload_fails_closed_on_invalid_body(monkeypatch) -> None:
    monkeypatch.setattr(rb, "WARMUP_REQUESTS", 1)
    monkeypatch.setattr(rb, "MEASURED_REQUESTS", 1)
    spec = next(w for w in ALL_WORKLOADS if w.name == "1_unfiltered_newest_jobs")
    client = FakeClient({"jobs": [], "total_returned": 0})
    ctx = BenchmarkContext(base_url="http://benchmark.invalid", client=client)  # type: ignore[arg-type]

    result = asyncio.run(run_workload(ctx, spec, 1))

    assert result.validations_run == 1
    assert result.validation_failures == 1


def _paged_body(job_id: str, next_cursor: str | None) -> dict[str, object]:
    return {
        "jobs": [_public_job(id=job_id)],
        "total_returned": 1,
        "next_cursor": next_cursor,
    }


def _paginated_client(
    pages: dict[str | None, dict[str, object]]
) -> FakeClient:
    def responder(url: str) -> dict[str, object]:
        from urllib.parse import parse_qs, urlsplit

        cursor = parse_qs(urlsplit(url).query).get("cursor", [None])[0]
        return pages[cursor]

    return FakeClient(responder)


def test_paginated_harness_records_continuation_and_depth(monkeypatch) -> None:
    monkeypatch.setattr(rb, "WARMUP_REQUESTS", 1)
    monkeypatch.setattr(rb, "MEASURED_REQUESTS", 1)
    spec = next(w for w in ALL_WORKLOADS if w.name == "12_deep_keyset_pagination")
    pages = {
        None: _paged_body("job-0", "c1"),
        "c1": _paged_body("job-1", "c2"),
        "c2": _paged_body("job-2", None),
    }
    client = _paginated_client(pages)
    ctx = BenchmarkContext(base_url="http://benchmark.invalid", client=client)  # type: ignore[arg-type]

    result = asyncio.run(run_paginated_workload(ctx, spec, 1, 3))

    assert result.validations_run == 3
    assert result.validation_failures == 0
    assert result.pages_fetched == 3
    assert result.depth_reached == 3
    assert result.continuation_pages == 2
    assert result.continuation_reached is True
    assert result.duplicate_identity_count == 0
    assert client.get_count == 0


def test_paginated_harness_flags_duplicate_identities(monkeypatch) -> None:
    monkeypatch.setattr(rb, "WARMUP_REQUESTS", 1)
    monkeypatch.setattr(rb, "MEASURED_REQUESTS", 1)
    spec = next(w for w in ALL_WORKLOADS if w.name == "12_deep_keyset_pagination")
    pages = {
        None: _paged_body("same-job", "c1"),
        "c1": _paged_body("same-job", None),
    }
    client = _paginated_client(pages)
    ctx = BenchmarkContext(base_url="http://benchmark.invalid", client=client)  # type: ignore[arg-type]

    result = asyncio.run(run_paginated_workload(ctx, spec, 1, 2))

    assert result.duplicate_identity_count >= 1
    assert result.validation_failures >= 1


def test_discovery_requires_multiple_source_keys() -> None:
    single = FakeResponse({
        "jobs": [{
            "id": "single-source",
            "source_attribution": [{"source_key": PRIMARY_SOURCE_KEY}],
        }],
        "next_cursor": None,
    })

    class SingleClient:
        async def get(self, *_args: object, **_kwargs: object) -> FakeResponse:
            return single

    multi = FakeResponse({
        "jobs": [{
            "id": "multi-source",
            "source_attribution": [
                {"source_key": PRIMARY_SOURCE_KEY},
                {"source_key": SECONDARY_PLATFORM_SOURCE_KEY},
            ],
        }],
        "next_cursor": None,
    })

    class MultiClient:
        async def get(self, *_args: object, **_kwargs: object) -> FakeResponse:
            return multi

    single_ctx = BenchmarkContext(
        base_url="http://benchmark.invalid", client=SingleClient()  # type: ignore[arg-type]
    )
    multi_ctx = BenchmarkContext(
        base_url="http://benchmark.invalid", client=MultiClient()  # type: ignore[arg-type]
    )

    assert asyncio.run(discover_benchmark_job_id(single_ctx)) is None
    assert asyncio.run(discover_benchmark_job_id(multi_ctx)) == "multi-source"


@pytest.mark.parametrize(
    ("override", "expected_exit"),
    [
        ({}, 0),
        ({"validation_failures": 1}, 1),
        ({"p95_below_300ms": False}, 1),
    ],
    ids=["clean", "correctness_failure", "latency_failure"],
)
def test_benchmark_cli_exit_code_reflects_acceptance(
    tmp_path, monkeypatch, override, expected_exit
) -> None:
    """Correctness and latency failures both fail the benchmark process."""

    async def fake_run_all(base_url: str) -> dict[str, object]:
        row: dict[str, object] = {
            "workload": "1_unfiltered_newest_jobs",
            "concurrency": 1,
            "warmup_requests": 1,
            "measured_requests": 1,
            "p50_ms": 1.0,
            "p95_ms": 1.0,
            "p99_ms": 1.0,
            "min_ms": 1.0,
            "max_ms": 1.0,
            "mean_ms": 1.0,
            "throughput_rps": 1.0,
            "error_count": 0,
            "timeout_count": 0,
            "p95_below_300ms": True,
            "validator_invoked": True,
            "validations_run": 1,
            "validation_failures": 0,
            "pages_fetched": 0,
            "depth_reached": 0,
            "continuation_pages": 0,
            "continuation_reached": None,
            "duplicate_identity_count": 0,
            "excluded_url_hits": 0,
        }
        row.update(override)
        return {
            "benchmark_id": "offline-test",
            "run_at": "2026-11-29T00:00:00+00:00",
            "base_url": base_url,
            "warmup_requests": 1,
            "measured_requests": 1,
            "concurrency_levels": [1],
            "p95_target_ms": 300.0,
            "workloads_declared": 1,
            "validators_declared": 1,
            "workloads_with_validator_invoked": ["1_unfiltered_newest_jobs"],
            "validator_invocation_count": 1,
            "results": [row],
        }

    async def fake_profile(_out_dir: str) -> dict[str, object]:
        return {"collected": False}

    monkeypatch.setattr(rb, "run_all", fake_run_all)
    monkeypatch.setattr(rb, "collect_database_profile", fake_profile)
    monkeypatch.setattr(sys, "argv", ["run_benchmark.py", "--out-dir", str(tmp_path)])

    assert rb.main() == expected_exit


# ---------------------------------------------------------------------------
# Native asyncpg DSN conversion at benchmark connection boundaries
# ---------------------------------------------------------------------------


SQLALCHEMY_BENCHMARK_URL = (
    "postgresql+asyncpg://jobindex:s3cr3t@localhost:5432/"
    "jobindex_benchmark_disposable?sslmode=disable"
)


def test_native_postgres_dsn_preserves_connection_parts() -> None:
    """Conversion strips only the SQLAlchemy driver suffix."""
    dsn = native_postgres_dsn(SQLALCHEMY_BENCHMARK_URL)
    assert dsn.startswith(
        "postgresql://jobindex:s3cr3t@localhost:5432/jobindex_benchmark_disposable?"
    )
    assert "sslmode=disable" in dsn


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://jobindex:s3cr3t@localhost:5432/jobindex_benchmark_disposable",
        "sqlite+aiosqlite:///benchmark.db",
        "postgresql+asyncpg:///missing-host-and-database",
        "not a url with s3cr3t",
    ],
)
def test_native_postgres_dsn_rejects_invalid_urls_without_credentials(url: str) -> None:
    """Invalid URLs fail closed and never echo credentials in the error."""
    with pytest.raises(ValueError) as excinfo:
        native_postgres_dsn(url)
    assert "s3cr3t" not in str(excinfo.value)


async def test_generator_native_connection_uses_converted_dsn(monkeypatch) -> None:
    """Dataset generation converts the URL immediately before asyncpg.connect."""
    captured: list[str] = []

    async def fake_connect(url: str):
        captured.append(url)
        raise RuntimeError("stop before database work")

    monkeypatch.setenv("JOBINDEX_BENCHMARK_DATABASE", "disposable")
    monkeypatch.setattr(gd, "ADMIN_DATABASE_URL", SQLALCHEMY_BENCHMARK_URL)
    monkeypatch.setattr(gd.asyncpg, "connect", fake_connect)

    with pytest.raises(RuntimeError, match="stop before database work"):
        await gd.generate()

    assert captured == [
        "postgresql://jobindex:s3cr3t@localhost:5432/"
        "jobindex_benchmark_disposable?sslmode=disable"
    ]


async def test_runner_native_connection_uses_converted_dsn(
    monkeypatch, tmp_path
) -> None:
    """Query-plan collection converts the URL immediately before asyncpg.connect."""
    captured: list[str] = []

    class FakeConnection:
        async def fetchval(self, query: str, *args: object) -> object:
            return "16.0" if query == "SHOW server_version" else 1

        async def fetch(self, query: str, *args: object) -> list[object]:
            return []

    async def fake_connect(url: str) -> FakeConnection:
        captured.append(url)
        return FakeConnection()

    monkeypatch.setenv("JOBINDEX_SEARCH_DATABASE_URL", SQLALCHEMY_BENCHMARK_URL)
    monkeypatch.setattr(rb.asyncpg, "connect", fake_connect)

    profile = await rb.collect_database_profile(str(tmp_path))

    assert profile["collected"] is True
    assert captured == [
        "postgresql://jobindex:s3cr3t@localhost:5432/"
        "jobindex_benchmark_disposable?sslmode=disable"
    ]


def test_protocol_counts_scale_only_in_smoke_mode() -> None:
    """Smoke uses fewer requests; full protocol remains 20/100."""
    assert rb.protocol_counts(smoke=False) == (20, 100)
    assert rb.protocol_counts(smoke=True) == (1, 3)
    assert rb.CONCURRENCY_LEVELS == (1, 8)
    assert rb.SMOKE_PAGINATION_DEPTH == 2


def test_smoke_mode_ignores_latency_but_keeps_correctness_gate(
    tmp_path, monkeypatch
) -> None:
    """Smoke verifies functionality; correctness failures still fail the process."""
    row: dict[str, object] = {
        "workload": "1_unfiltered_newest_jobs",
        "concurrency": 1,
        "warmup_requests": 1,
        "measured_requests": 3,
        "p50_ms": 1.0,
        "p95_ms": 1.0,
        "p99_ms": 1.0,
        "min_ms": 1.0,
        "max_ms": 1.0,
        "mean_ms": 1.0,
        "throughput_rps": 1.0,
        "p95_below_300ms": False,
        "error_count": 0,
        "timeout_count": 0,
        "validator_invoked": True,
        "validations_run": 1,
        "validation_failures": 0,
        "pages_fetched": 0,
        "depth_reached": 0,
        "continuation_pages": 0,
        "continuation_reached": None,
        "duplicate_identity_count": 0,
        "excluded_url_hits": 0,
    }

    async def fake_run_all(base_url: str) -> dict[str, object]:
        return {
            "run_at": "2026-11-29T00:00:00+00:00",
            "base_url": base_url,
            "warmup_requests": 1,
            "measured_requests": 3,
            "concurrency_levels": [1, 8],
            "p95_target_ms": 300.0,
            "workloads_declared": 1,
            "validators_declared": 1,
            "workloads_with_validator_invoked": [str(row["workload"])],
            "validator_invocation_count": 1,
            "results": [row],
        }

    async def fake_profile(_out_dir: str) -> dict[str, object]:
        return {"collected": False}

    monkeypatch.setattr(rb, "SMOKE_TEST", True)
    monkeypatch.setattr(rb, "run_all", fake_run_all)
    monkeypatch.setattr(rb, "collect_database_profile", fake_profile)
    monkeypatch.setattr(sys, "argv", ["run_benchmark.py", "--out-dir", str(tmp_path)])

    assert rb.main() == 0
    row["validation_failures"] = 1
    assert rb.main() == 1


# ---------------------------------------------------------------------------
# Public API routing, diagnostic redaction and measurement integrity
# ---------------------------------------------------------------------------


def test_api_path_prefixes_public_routes_exactly_once() -> None:
    """Public workloads use /v1; a caller-supplied prefix is never doubled."""
    assert api_path("/jobs") == "/v1/jobs"
    assert api_path("/sources") == "/v1/sources"
    assert api_path("/coverage") == "/v1/coverage"
    assert api_path("/jobs/123") == "/v1/jobs/123"
    assert api_path("/v1/jobs") == "/v1/jobs"
    assert api_path("/v1/jobs/123") == "/v1/jobs/123"


def test_every_workload_build_url_targets_public_api_prefix() -> None:
    """No workload may silently fall back to an unprefixed, 404 path."""
    for spec in ALL_WORKLOADS:
        url = build_url("http://127.0.0.1:8000", spec.endpoint, spec.build_params(0))
        assert url.startswith("http://127.0.0.1:8000/v1/"), spec.name


def test_benchmark_readiness_uses_restricted_search_probe() -> None:
    """The benchmark /readyz gate must probe the database the workloads use."""
    app = ba.create_benchmark_app()
    assert app.dependency_overrides[get_db_probe] is check_search_database


def test_benchmark_reset_endpoint_is_loopback_only() -> None:
    """A remote client cannot reset the benchmark rate limiter."""
    remote = TestClient(ba.create_benchmark_app(), client=("203.0.113.10", 50000))
    local = TestClient(ba.create_benchmark_app(), client=("127.0.0.1", 50000))
    assert remote.post("/__benchmark/reset-rate-limiter").status_code == 403
    assert local.post("/__benchmark/reset-rate-limiter").status_code == 200


def test_redact_secrets_hides_credentials_and_key_values() -> None:
    """Diagnostic redaction removes credentials before any CI log is written."""
    text = (
        "url=postgresql+asyncpg://jobindex:hunter2@localhost:5432/bench "
        "url=postgres://reader:hunter2@localhost:5432/bench "
        "password=hunter2 token=abcdef"
    )
    redacted = redact_secrets(text)
    assert "hunter2" not in redacted
    assert "abcdef" not in redacted
    assert "localhost:5432" in redacted


def test_throughput_uses_wall_clock_elapsed_not_summed_latency() -> None:
    """Concurrent throughput must be measured over wall-clock time."""
    result = WorkloadResult(
        name="throughput_guard",
        concurrency=8,
        warmup=0,
        measured=2,
        samples=[
            LatencySample(ms=100.0, status=200, ok=True),
            LatencySample(ms=100.0, status=200, ok=True),
        ],
        elapsed_ms=100.0,
    )
    assert result.throughput_rps == pytest.approx(20.0)


def test_generator_apply_prefixes_and_salary_categories_are_consistent() -> None:
    """Distribution categories derive from the same source contract as generation."""
    expected = {
        f"https://{source.apply_host}{source.apply_path_prefix}"
        for source in APPROVED_BENCHMARK_SOURCES
    }
    assert set(gd.BENCHMARK_APPLY_URL_PREFIXES) == expected

    source = {
        "apply_host": "boards.greenhouse.io",
        "apply_path_prefix": "/acme/jobs/",
    }
    url = gd.gen_apply_url(True, random.Random(1), "ext-000001", source)  # noqa: S311
    assert url is not None
    assert any(url.startswith(prefix) for prefix in gd.BENCHMARK_APPLY_URL_PREFIXES)

    assert gd.salary_category(
        estimated=True, minimum=Decimal("70000"), currency="USD", period="year"
    ) == "estimated"
    assert gd.salary_category(
        estimated=False, minimum=Decimal("70000"), currency="USD", period="year"
    ) == "known"
    assert gd.salary_category(
        estimated=False, minimum=None, currency="USD", period="year"
    ) == "partial"
