"""Offline benchmark tests for S4-D.

These tests exercise pure benchmark-logic functions (workload URL building,
validators, cursor round-trips, and rate-limiter reset semantics) without a
database or network. They run under the `no_network` autouse fixture but make
no socket calls, so they are safe to run offline.
"""

from __future__ import annotations

import asyncio
import json
import random
import sys
import uuid
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from scripts.benchmark import benchmark_app as ba
from scripts.benchmark import generate_dataset as gd
from scripts.benchmark import run_benchmark as rb
from scripts.benchmark.config import (
    APPROVED_BENCHMARK_SOURCES,
    BENCHMARK_SOURCE_KEYS,
    GREENHOUSE_BENCHMARK_SOURCES,
    LEVERCO_BENCHMARK_SOURCE,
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
from sqlalchemy.ext.asyncio import AsyncEngine

from jobindex.api.app import create_app, get_db_probe
from jobindex.api.search_cursor import decode_cursor, encode_cursor
from jobindex.db import search_session
from jobindex.db.session import check_database
from jobindex.settings import get_search_settings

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

    # Discovery additionally verifies the detail endpoint (>=2 occurrences,
    # each with an apply_url) before selecting the job.
    multi_detail = FakeResponse({
        "id": "multi-source",
        "occurrences": [
            {"source_key": PRIMARY_SOURCE_KEY, "apply_url": "https://primary.example/apply"},
            {"source_key": SECONDARY_PLATFORM_SOURCE_KEY, "apply_url": "https://secondary.example/apply"},
        ],
    })

    class MultiClient:
        async def get(self, url: str, **_kwargs: object) -> FakeResponse:
            if "/jobs/multi-source" in url:
                return multi_detail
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
        # Q27-R11: fast and clean, but never actually concurrent.
        ({"concurrency": 8, "acceptance_eligible": False, "max_in_flight": 1}, 1),
    ],
    ids=["clean", "correctness_failure", "latency_failure", "serial_conc8"],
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
            "acceptance_eligible": True,
            "max_in_flight": 1,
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


def _generator_platform_keys() -> list[str]:
    keys = sorted(
        {s.platform_key for s in APPROVED_BENCHMARK_SOURCES} | set(gd.PLATFORM_WEIGHTS)
    )
    keys.extend(f"platform-{i:03d}" for i in range(len(keys), 78))
    return keys[:78]


class _FakeTransaction:
    def __init__(self) -> None:
        self.started = False
        self.committed = False
        self.rolled_back = False

    async def start(self) -> None:
        self.started = True

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True


class _FakeGeneratorConnection:
    """PostgreSQL I/O stand-in that immediately enforces the parent-job FK."""

    def __init__(self) -> None:
        self.source_rows: list[tuple[Any, ...]] = []
        self.approval_rows: list[tuple[Any, ...]] = []
        self.copies: dict[str, dict[str, Any]] = {}
        self.copy_batches: list[dict[str, Any]] = []
        self.persisted_job_ids: set[uuid.UUID] = set()
        self.job_copy_order: dict[uuid.UUID, int] = {}
        self.assignments: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID | None]] = []
        self.tx = _FakeTransaction()
        self.closed = False

    async def fetchval(self, sql: str, *args: object) -> object:
        if "SELECT count(*) FROM job" in sql:
            return 0
        if "SELECT count(*) FROM platform" in sql:
            return 78
        if "COUNT(DISTINCT j.id)" in sql:
            return self.eligible_count()
        raise AssertionError(f"unexpected fetchval: {sql}")

    async def fetch(self, sql: str, *args: object) -> list[dict[str, str]]:
        if "SELECT key FROM platform" in sql:
            return [{"key": key} for key in _generator_platform_keys()]
        raise AssertionError(f"unexpected fetch: {sql}")

    async def execute(self, sql: str, *args: object) -> None:
        if sql == "ANALYZE job, job_occurrence, source":
            # In-transaction statistics sampling before reconciliation: the
            # planner needs fresh row counts while the COPY data is still
            # uncommitted (stale statistics otherwise force a 42s BitmapAnd
            # at 50K). Must run inside the same transaction, before commit.
            assert not self.tx.committed
            return
        if sql == "ANALYZE job, job_occurrence, job_cluster, source":
            assert self.tx.committed
            return
        if "INSERT INTO source" in sql:
            self.source_rows.append(tuple(args[:5]))
            return
        if "INSERT INTO publication_approval_record" in sql:
            # M-F1 record-backed benchmark approval (platform, tenant, key).
            self.approval_rows.append(tuple(args[:3]))
            return
        if "search_reader" in sql:
            return
        raise AssertionError(f"unexpected execute: {sql}")

    async def copy_records_to_table(
        self, table: str, *, records: list[tuple[Any, ...]], columns: tuple[str, ...]
    ) -> None:
        rows = [list(row) for row in records]
        event_index = len(self.copy_batches)
        self.copy_batches.append({
            "table": table,
            "columns": tuple(columns),
            "records": rows,
            "event_index": event_index,
        })
        if table == "job":
            job_ids = [row[0] for row in rows]
            assert len(job_ids) == len(set(job_ids)), "duplicate job id in job COPY"
            assert not self.persisted_job_ids.intersection(job_ids), "job persisted twice"
            for job_id in job_ids:
                self.job_copy_order[job_id] = event_index
            self.persisted_job_ids.update(job_ids)
        elif table == "job_occurrence":
            missing = sorted({str(row[1]) for row in rows if row[1] not in self.persisted_job_ids})
            assert not missing, (
                "job_occurrence COPY references parent jobs not yet persisted: "
                + ", ".join(missing[:5])
            )
            for job_id in {row[1] for row in rows}:
                assert self.job_copy_order[job_id] < event_index, (
                    "occurrence COPY preceded its parent job COPY"
                )
        aggregated = self.copies.setdefault(table, {"columns": tuple(columns), "records": []})
        assert aggregated["columns"] == tuple(columns)
        aggregated["records"].extend(rows)

    async def executemany(
        self, sql: str, records: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID | None]]
    ) -> None:
        assert "UPDATE job SET cluster_id" in sql
        # Column indexes match the generator's COPY column tuple:
        # 22=cluster_id, 24=merged_into_job_id (0015/0016 schema).
        jobs = {row[0]: row for row in self.copies["job"]["records"]}
        for job_id, cluster_id, merged_id in records:
            self.assignments.append((job_id, cluster_id, merged_id))
            jobs[job_id][22] = cluster_id
            jobs[job_id][24] = merged_id

    def transaction(self) -> _FakeTransaction:
        return self.tx

    async def close(self) -> None:
        self.closed = True

    def eligible_count(self) -> int:
        approved_keys = {(s.platform_key, s.tenant_key) for s in APPROVED_BENCHMARK_SOURCES}
        prefixes = tuple(
            f"https://{s.apply_host}{s.apply_path_prefix}" for s in APPROVED_BENCHMARK_SOURCES
        )
        source_ids = {
            row[0] for row in self.source_rows if (row[1], row[2]) in approved_keys
        }
        jobs = {row[0]: row for row in self.copies["job"]["records"]}
        eligible = set()
        for occ in self.copies["job_occurrence"]["records"]:
            job = jobs[occ[1]]
            apply_url = str(occ[5][0]) if occ[5] else ""
            # 20=status, 23=is_canonical (0015/0016 schema column order).
            if (
                job[20] == "open"
                and job[23] is True
                and job[1] in source_ids
                and occ[9] is True
                and occ[2] in source_ids
                and any(apply_url.startswith(prefix) for prefix in prefixes)
            ):
                eligible.add(occ[1])
        return len(eligible)


def test_smoke_generation_builds_2000_valid_records_with_mocked_db_io(
    monkeypatch, tmp_path
) -> None:
    """Run the real 2,000-record generator with only PostgreSQL I/O faked."""
    approved_keys = {(s.platform_key, s.tenant_key) for s in APPROVED_BENCHMARK_SOURCES}
    prefixes = tuple(
        f"https://{s.apply_host}{s.apply_path_prefix}" for s in APPROVED_BENCHMARK_SOURCES
    )

    fake = _FakeGeneratorConnection()

    async def fake_connect(url: str) -> _FakeGeneratorConnection:
        assert url.startswith("postgresql://")
        return fake

    distribution_out = tmp_path / "dataset-distribution.json"
    monkeypatch.setenv("JOBINDEX_BENCHMARK_DATABASE", "disposable")
    monkeypatch.setenv("JOBINDEX_BENCHMARK_SMOKE_TEST", "1")
    monkeypatch.setenv("JOBINDEX_BENCHMARK_DISTRIBUTION_OUT", str(distribution_out))
    monkeypatch.setattr(gd, "ADMIN_DATABASE_URL", SQLALCHEMY_BENCHMARK_URL)
    monkeypatch.setattr(gd.asyncpg, "connect", fake_connect)

    gd.main()
    distributions = json.loads(distribution_out.read_text(encoding="utf-8"))

    def assert_columns(
        records: list[list[Any]],
        columns: tuple[str, ...],
        checks: dict[int, Callable[[Any], bool]],
    ) -> None:
        for row in records:
            assert len(row) == len(columns), f"COPY columns/values differ: {columns}"
            for index, check in checks.items():
                assert check(row[index]), f"{columns[index]} has invalid value {row[index]!r}"

    job_columns = fake.copies["job"]["columns"]
    job_records = fake.copies["job"]["records"]
    occ_columns = fake.copies["job_occurrence"]["columns"]
    occ_records = fake.copies["job_occurrence"]["records"]
    cluster_columns = fake.copies["job_cluster"]["columns"]
    cluster_records = fake.copies["job_cluster"]["records"]

    statuses = {"open", "stale", "closed"}
    remote_statuses = {"remote", "hybrid", "onsite", "unknown"}
    employment_types = {
        "full_time", "part_time", "contract", "temporary",
        "internship", "volunteer", "per_diem", "unknown",
    }
    salary_periods = {"year", "month", "week", "day", "hour", "unknown"}
    closure_kinds = {
        "http_404", "http_410", "payload_marker",
        "absent_from_full_listing", "manual",
    }
    def timestamp(value: object) -> bool:
        return isinstance(value, datetime) and value.tzinfo is not None

    assert len(job_records) == 2_000
    assert len(occ_records) > 2_000
    assert cluster_records
    assert fake.assignments
    # M-F1: every approved benchmark source gets a recorded approval.
    assert {(row[0], row[1]) for row in fake.approval_rows} == approved_keys
    assert {row[2] for row in fake.approval_rows} == BENCHMARK_SOURCE_KEYS
    assert distributions["target_job_count"] == 2_000
    assert distributions["smoke_test"] is True
    assert distributions["platforms_preserved"] == 78
    assert distributions["publicly_eligible_jobs"] > 0
    assert set(distributions["categories"]) >= {
        "titles", "companies", "countries", "remote_status", "employment_type",
        "salary", "status", "canonical", "cluster_membership",
        "occurrences_per_job", "source_attribution", "application_urls",
    }
    reconciliation = distributions["reconciliation"]
    assert reconciliation["match"] is True
    assert (
        reconciliation["generated_publicly_eligible_jobs"]
        == distributions["publicly_eligible_jobs"]
        == reconciliation["database_publicly_eligible_jobs"]
    )

    # Column checks per the 0015/0016 schema (27 columns):
    # 6=content_hash, 7=description_hash (always NULL for benchmark jobs),
    # 8=city_raw, 9=region_raw, 10=country_code, 11=location_raw,
    # 12=remote_status, 13=employment_type, 14=salary_min, 15=salary_max,
    # 16=salary_currency, 17=salary_period, 18=salary_is_estimated,
    # 19=posted_at, 20=status, 21=stale_since_at, 22=cluster_id,
    # 23=is_canonical, 24=merged_into_job_id, 25=closure_evidence_kind,
    # 26=closure_evidence_at.
    assert_columns(job_records, job_columns, {
        0: lambda v: isinstance(v, uuid.UUID),
        1: lambda v: isinstance(v, uuid.UUID),
        2: lambda v: isinstance(v, str),
        3: lambda v: isinstance(v, str),
        4: lambda v: isinstance(v, str),
        5: lambda v: isinstance(v, str),
        6: lambda v: isinstance(v, bytes),
        7: lambda v: v is None,
        8: lambda v: v is None or isinstance(v, str),
        9: lambda v: v is None or isinstance(v, str),
        10: lambda v: v is None or isinstance(v, str),
        11: lambda v: v is None or isinstance(v, str),
        12: lambda v: v in remote_statuses,
        13: lambda v: v in employment_types,
        14: lambda v: v is None or isinstance(v, Decimal),
        15: lambda v: v is None,
        16: lambda v: v is None or isinstance(v, str),
        17: lambda v: v in salary_periods,
        18: lambda v: isinstance(v, bool),
        19: timestamp,
        20: lambda v: v in statuses,
        21: lambda v: v is None or timestamp(v),
        22: lambda v: v is None or isinstance(v, uuid.UUID),
        23: lambda v: isinstance(v, bool),
        24: lambda v: v is None or isinstance(v, uuid.UUID),
        25: lambda v: v is None or v in closure_kinds,
        26: lambda v: v is None or timestamp(v),
    })
    assert_columns(occ_records, occ_columns, {
        0: lambda v: isinstance(v, uuid.UUID),
        1: lambda v: isinstance(v, uuid.UUID),
        2: lambda v: isinstance(v, uuid.UUID),
        3: lambda v: isinstance(v, str),
        4: lambda v: isinstance(v, str),
        5: lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
        6: lambda v: isinstance(v, str),
        7: lambda v: v is None or isinstance(v, str),
        8: timestamp,
        9: lambda v: isinstance(v, bool),
    })
    assert_columns(cluster_records, cluster_columns, {
        0: lambda v: isinstance(v, uuid.UUID),
        1: lambda v: isinstance(v, uuid.UUID),
        2: lambda v: isinstance(v, str),
    })

    source_ids = {row[0] for row in fake.source_rows}
    job_by_id = {row[0]: row for row in job_records}
    cluster_canonical = {row[0]: row[1] for row in cluster_records}
    assignment_by_job = {row[0]: row[1:] for row in fake.assignments}
    assert len(job_by_id) == 2_000
    assert all(row[1] in source_ids for row in job_records)
    assert all(row[1] in job_by_id and row[2] in source_ids for row in occ_records)
    assert set(cluster_canonical.values()) <= job_by_id.keys()
    assert all(job_id in job_by_id for job_id, _, _ in fake.assignments)
    assert all(cluster_id in cluster_canonical for _, cluster_id, _ in fake.assignments)

    # Column indexes per the 0015/0016 schema: 20=status, 21=stale_since_at,
    # 22=cluster_id, 23=is_canonical, 24=merged_into_job_id,
    # 25=closure_evidence_kind, 26=closure_evidence_at.
    for job in job_records:
        if job[20] == "open":
            assert job[21] is None and job[25] is None and job[26] is None
        elif job[20] == "stale":
            assert job[21] is not None and job[25] is None and job[26] is None
        else:
            assert job[25] in closure_kinds and job[26] is not None
            assert job[21] is None
        if job[23] is True:
            assert job[24] is None
        if job[24] is not None:
            assert job[22] is not None
            assert job_by_id[job[24]][23] is True
        if job[22] is not None:
            assert assignment_by_job[job[0]] == (job[22], job[24])
            assert cluster_canonical[job[22]] is not None

    for job_id, cluster_id, merged_id in fake.assignments:
        if merged_id is None:
            assert job_by_id[job_id][23] is True
            assert cluster_canonical[cluster_id] == job_id
        else:
            assert job_by_id[job_id][23] is False
            assert job_by_id[merged_id][23] is True
            assert cluster_canonical[cluster_id] == merged_id

    live_jobs = {occ[1] for occ in occ_records if occ[9] is True}
    assert {row[0] for row in job_records if row[20] == "open"} <= live_jobs

    titles = {row[3] for row in job_records}
    assert {
        "Invalid URL Control",
        "Benchmark Multi Source Control",
        "Engineer Combined Control",
        "Niche Role 001",
        "Software Engineer",
    } <= titles

    approved_source_ids = {
        row[0] for row in fake.source_rows if (row[1], row[2]) in approved_keys
    }
    for title in (
        "Benchmark Multi Source Control",
        "Engineer Combined Control",
        "Niche Role 001",
        "Software Engineer",
    ):
        control_row = next(row for row in job_records if row[3] == title)
        control_occs = [occ for occ in occ_records if occ[1] == control_row[0]]
        assert control_row[20] == "open" and control_row[23] is True
        assert control_row[1] in approved_source_ids
        assert control_row[8] == "Berlin"
        assert control_row[12] == "hybrid" and control_row[13] == "full_time"
        assert control_row[14] == Decimal("85000.00")
        assert control_row[16] == "USD" and control_row[17] == "year"
        assert any(
            occ[9] is True
            and occ[2] in approved_source_ids
            and occ[5]
            and any(str(occ[5][0]).startswith(prefix) for prefix in prefixes)
            for occ in control_occs
        )

    def source_id_for(spec: Any) -> uuid.UUID:
        return next(
            row[0]
            for row in fake.source_rows
            if (row[1], row[2]) == (spec.platform_key, spec.tenant_key)
        )

    primary_id = source_id_for(GREENHOUSE_BENCHMARK_SOURCES[0])
    lever_id = source_id_for(LEVERCO_BENCHMARK_SOURCE)
    invalid = next(row for row in job_records if row[3] == "Invalid URL Control")
    invalid_occ = next(occ for occ in occ_records if occ[1] == invalid[0])
    assert invalid_occ[9] is True
    assert not any(str(invalid_occ[5][0]).startswith(prefix) for prefix in prefixes)

    multi = next(row for row in job_records if row[3] == "Benchmark Multi Source Control")
    multi_occs = [occ for occ in occ_records if occ[1] == multi[0]]
    assert {primary_id, lever_id} <= {occ[2] for occ in multi_occs}
    assert all(
        occ[9] is True
        and occ[5]
        and any(str(occ[5][0]).startswith(prefix) for prefix in prefixes)
        for occ in multi_occs
    )

    assert fake.tx.started and fake.tx.committed and not fake.tx.rolled_back
    assert fake.closed is True


def test_generation_flushes_jobs_before_intermediate_occurrence_batches(
    monkeypatch, tmp_path
) -> None:
    """Occurrence COPY batches must never outrun their unflushed parent jobs."""
    fake = _FakeGeneratorConnection()
    distribution_out = tmp_path / "batch-boundary-distribution.json"

    monkeypatch.setenv("JOBINDEX_BENCHMARK_DATABASE", "disposable")
    monkeypatch.delenv("JOBINDEX_BENCHMARK_SMOKE_TEST", raising=False)
    monkeypatch.setenv("JOBINDEX_BENCHMARK_DISTRIBUTION_OUT", str(distribution_out))
    monkeypatch.setattr(gd, "TARGET_JOB_COUNT", 11_000)
    monkeypatch.setattr(gd, "ADMIN_DATABASE_URL", SQLALCHEMY_BENCHMARK_URL)
    monkeypatch.setattr(gd.asyncpg, "connect", _connect_to(fake))

    gd.main()
    distributions = json.loads(distribution_out.read_text(encoding="utf-8"))

    job_batches = [b for b in fake.copy_batches if b["table"] == "job"]
    occ_batches = [b for b in fake.copy_batches if b["table"] == "job_occurrence"]
    assert fake.copy_batches[0]["table"] == "job"
    assert len(job_batches) >= 2
    assert 0 < len(job_batches[0]["records"]) < 10_000, (
        "first job flush must be forced by the occurrence threshold, not the job threshold"
    )
    assert occ_batches, "expected at least one occurrence COPY batch"
    assert len(occ_batches[0]["records"]) == 10_000, (
        "an intermediate occurrence batch must reach the real BATCH threshold"
    )
    assert len(occ_batches) >= 2, "expected a subsequent occurrence batch"
    assert all(len(b["records"]) == 10_000 for b in occ_batches[:-1])
    assert 0 < len(occ_batches[-1]["records"]) < 10_000, "final partial occurrence batch"

    for batch in occ_batches:
        event_index = batch["event_index"]
        for job_id in {row[1] for row in batch["records"]}:
            assert job_id in fake.job_copy_order, "occurrence referenced an unknown job"
            assert fake.job_copy_order[job_id] < event_index, (
                "occurrence COPY was not chronologically preceded by its parent job COPY"
            )

    job_records = fake.copies["job"]["records"]
    occ_records = fake.copies["job_occurrence"]["records"]
    expected_occurrences = sum(
        int(size) * count
        for size, count in distributions["categories"]["occurrences_per_job"].items()
    )
    assert distributions["diagnostic_only"] is False
    assert distributions["copied_batches"]["job"] == len(job_batches)
    assert set(distributions["phase_seconds"]) == {
        "record_generation", "job_copy", "job_occurrence_copy", "job_cluster_copy",
        "cluster_assignment", "reconciliation", "commit_with_deferred_checks", "analyze",
    }
    assert distributions["target_job_count"] == 11_000
    assert len(job_records) == len(fake.job_copy_order) == 11_000
    assert len({row[0] for row in job_records}) == 11_000
    assert len(occ_records) == expected_occurrences
    assert len({row[0] for row in occ_records}) == expected_occurrences
    assert all(row[1] in fake.persisted_job_ids for row in occ_records)
    assert fake.tx.started and fake.tx.committed and not fake.tx.rolled_back
    assert fake.closed is True


def _connect_to(connection: _FakeGeneratorConnection) -> Callable[[str], Any]:
    async def connect(url: str) -> Any:
        assert url.startswith("postgresql://")
        return connection

    return connect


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


@pytest.mark.parametrize("db_available", [True, False])
async def test_benchmark_readiness_uses_restricted_search_probe(
    monkeypatch: pytest.MonkeyPatch, db_available: bool,
) -> None:
    monkeypatch.setenv(
        "JOBINDEX_SEARCH_DATABASE_URL", "postgresql+asyncpg://search_reader@localhost/benchmark"
    )
    monkeypatch.setenv("JOBINDEX_ENVIRONMENT", "development")
    monkeypatch.setattr(search_session, "_engine", None)
    get_search_settings.cache_clear()
    connection = AsyncMock()
    if not db_available:
        connection.execute.side_effect = ConnectionError("database unavailable")
    context = MagicMock()
    context.__aenter__.return_value = connection
    acquired_as = []

    def connect(engine: AsyncEngine) -> MagicMock:
        acquired_as.append(engine.url.username)
        return context

    monkeypatch.setattr(AsyncEngine, "connect", connect)
    try:
        async with AsyncClient(transport=ASGITransport(app=ba.app), base_url="http://test") as c:
            response = await c.get("/readyz")
        assert acquired_as == ["search_reader"]
        connection.execute.assert_awaited_once()
        assert str(connection.execute.await_args.args[0]) == "SELECT 1"
        assert response.status_code == (200 if db_available else 503), response.text
        assert response.json() == (
            {"status": "ready", "database": "ok"} if db_available
            else {"status": "not_ready", "detail": "database unavailable"}
        )
        assert get_db_probe not in create_app().dependency_overrides
        assert get_db_probe() is check_database
    finally:
        get_search_settings.cache_clear()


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

@pytest.mark.parametrize("size", ["10000", "50000"])
def test_diagnostic_load_is_separately_labelled(monkeypatch, size, capsys):
    fake = _FakeGeneratorConnection()
    monkeypatch.setenv("JOBINDEX_BENCHMARK_DATABASE", "disposable")
    monkeypatch.setenv("JOBINDEX_BENCHMARK_DIAGNOSTIC_JOBS", size)
    monkeypatch.delenv("JOBINDEX_BENCHMARK_SMOKE_TEST", raising=False)
    monkeypatch.setattr(gd, "ADMIN_DATABASE_URL", SQLALCHEMY_BENCHMARK_URL)
    monkeypatch.setattr(gd.asyncpg, "connect", _connect_to(fake))
    result = asyncio.run(gd.generate())
    assert result["diagnostic_only"] is True
    assert result["target_job_count"] == len(fake.persisted_job_ids) == int(size)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()
              if line.startswith('{"stage"')]
    assert [e["generated_jobs"] for e in events if e["stage"] == "generating"] == list(
        range(10_000, int(size) + 1, 10_000)
    )
    assert events[-1]["stage"] == "complete" and events[-1]["committed"]
    assert events[-1]["copied_rows"]["job"] == int(size)


def test_smoke_benchmark_p95_target() -> None:
    """Regression test: smoke protocol counts, p95 target evaluation, and validator coverage."""
    from scripts.benchmark.run_benchmark import (
        ALL_WORKLOADS,
        P95_TARGET_MS,
        LatencySample,
        WorkloadResult,
        protocol_counts,
    )

    warmup, measured = protocol_counts(smoke=True)
    assert warmup == 1
    assert measured == 3

    samples_pass = [LatencySample(ms=100.0, status=200, ok=True) for _ in range(100)]
    result_pass = WorkloadResult(
        name="test_workload",
        concurrency=1,
        warmup=20,
        measured=100,
        samples=samples_pass,
    )
    assert result_pass.p95 is not None
    assert result_pass.p95 < P95_TARGET_MS
    assert result_pass.p95_meets_target is True

    samples_fail = [LatencySample(ms=400.0, status=200, ok=True) for _ in range(100)]
    result_fail = WorkloadResult(
        name="test_workload",
        concurrency=1,
        warmup=20,
        measured=100,
        samples=samples_fail,
    )
    assert result_fail.p95 is not None
    assert result_fail.p95 >= P95_TARGET_MS
    assert result_fail.p95_meets_target is False

    # Verify all 17 workloads are declared.
    assert len(ALL_WORKLOADS) == 17
    # Verify all workloads have validators.
    assert all(spec.validate is not None for spec in ALL_WORKLOADS)


# ---------------------------------------------------------------------------
# Q27 (Q26-R04): percentile and measurement-record correctness
# ---------------------------------------------------------------------------


def test_percentile_stays_within_sample_range():
    from scripts.benchmark.run_benchmark import _percentile

    # The previous exclusive-quantiles implementation returned 380 for
    # this p95 (above the 300 maximum) and 15675 for the second case.
    assert _percentile([100.0, 200.0, 300.0], 95) <= 300.0
    assert _percentile([100.0, 100.0, 100.0, 9000.0], 95) <= 9000.0
    assert _percentile([100.0, 200.0], 95) <= 200.0
    assert _percentile([42.0], 95) == 42.0
    assert _percentile([], 95) is None


def test_percentile_inclusive_values():
    from scripts.benchmark.run_benchmark import _percentile

    values = [float(v) for v in range(1, 101)]  # 1..100
    assert _percentile(values, 50) == 50.5
    assert abs(_percentile(values, 95) - 95.05) < 1e-9
    assert _percentile(values, 100) == 100.0
    assert _percentile(values, 0) == 1.0


def test_percentile_monotonic_in_p():
    from scripts.benchmark.run_benchmark import _percentile

    values = [5.0, 1.0, 9.0, 3.0, 7.0]
    ps = [_percentile(values, p) for p in (0, 25, 50, 75, 95, 99, 100)]
    assert ps == sorted(ps)
    assert ps[0] == 1.0 and ps[-1] == 9.0


async def test_run_concurrent_records_actual_max_in_flight(monkeypatch):
    import asyncio as _asyncio

    from scripts.benchmark import run_benchmark as rb

    async def slow_fetch(client, method, url, reset, capture):
        await _asyncio.sleep(0.05)
        return rb.LatencySample(ms=50.0, status=200, ok=True)

    monkeypatch.setattr(rb, "fetch_once", slow_fetch)
    samples, max_in_flight = await rb.run_concurrent(
        None, lambda i: "http://x", concurrency=4, total=3
    )
    assert len(samples) == 3
    # total (3) < concurrency (4): actual peak is 3, not the configured 4.
    assert max_in_flight == 3


def test_workload_result_records_raw_samples_and_acceptance_label():
    from scripts.benchmark.run_benchmark import LatencySample, WorkloadResult

    r = WorkloadResult(name="w", concurrency=1, warmup=1, measured=3)
    r.samples = [
        LatencySample(ms=100.0, status=200, ok=True),
        LatencySample(ms=10000.0, status=503, ok=False, error="timeout"),
        LatencySample(ms=200.0, status=200, ok=True),
    ]
    d = r.to_dict()
    assert d["samples_ms"] == [100.0, 10000.0, 200.0]
    assert d["sample_errors"] == [None, "timeout", None]
    # Timeouts stay in the latency set: p95 reflects the 10 s sample.
    assert d["p95_ms"] > 9000.0
    assert d["error_count"] == 1 and d["timeout_count"] == 1
    # 3 measured samples can never be acceptance evidence.
    assert d["acceptance_eligible"] is False


def test_acceptance_eligibility_requires_actual_concurrency(monkeypatch):
    """Q27-R11: a nominal conc-8 row that ran serially is not acceptance."""
    from scripts.benchmark import run_benchmark as rb

    monkeypatch.setattr(rb, "SMOKE_TEST", False)
    r = rb.WorkloadResult(name="paginated", concurrency=8, warmup=20, measured=100)
    r.samples = [rb.LatencySample(ms=50.0, status=200, ok=True) for _ in range(100)]
    # Serial paginated walk: fast, error-free, but never concurrent.
    r.max_in_flight = 1
    assert r.acceptance_eligible is False
    assert r.to_dict()["acceptance_eligible"] is False
    # Genuine concurrency-8 measurement qualifies.
    r.max_in_flight = 8
    assert r.acceptance_eligible is True
    # Concurrency-1 rows qualify with a single in-flight request.
    r1 = rb.WorkloadResult(name="single", concurrency=1, warmup=20, measured=100)
    r1.samples = [rb.LatencySample(ms=50.0, status=200, ok=True) for _ in range(100)]
    r1.max_in_flight = 1
    assert r1.acceptance_eligible is True
