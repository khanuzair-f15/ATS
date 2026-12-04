"""S4-D search performance benchmark runner.

Executes the 17 required search workloads against a locally running benchmark API
server at concurrency levels 1 and 8. For every workload and concurrency:

- 20 warm-up requests (discarded)
- 100+ measured requests
- p50, p95, p99, min, max, mean latency (ms)
- throughput (req/s), error count, timeout count
- HTTP status and response correctness validation

Latency is end-to-end HTTP measured client-side (connection acquisition +
serialization included) using real httpx requests to a local uvicorn server.

Results are written to ``benchmark-results.json`` and ``benchmark-results.csv``.

Usage::

    JOBINDEX_SEARCH_DATABASE_URL=... \
    JOBINDEX_SEARCH_CURSOR_SECRET=... \
    python -m scripts.benchmark.run_benchmark \
        --base-url http://127.0.0.1:8000 \
        --out-dir benchmark_out

The benchmark app is started separately (see ``scripts/benchmark/README.md`` and
the CI workflow ``.github/workflows/s4-search-benchmark.yml``).

Rate-limit configuration: the benchmark app installs an explicitly configured,
benchmark-only in-memory limiter in the server process and exposes a localhost
reset endpoint. The runner resets that server-side bucket before warm-up and
measurement phases; resetting a client-process object would not affect uvicorn.
The production fail-closed boundary is not disabled.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import sys
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from statistics import mean
from typing import Any
from uuid import uuid4

import httpx

from scripts.benchmark.config import (
    APPROVED_BENCHMARK_SOURCES,
    native_postgres_dsn,
    redact_secrets,
)

try:
    import asyncpg  # type: ignore
except Exception:  # pragma: no cover - asyncpg is a project dependency
    asyncpg = None  # type: ignore

# ---------------------------------------------------------------------------
# Concurrency and request-count protocol (Measurement protocol, section 5).
# ---------------------------------------------------------------------------

SMOKE_TEST = os.environ.get("JOBINDEX_BENCHMARK_SMOKE_TEST", "").lower() in (
    "1", "true", "yes", "on",
)
# Smoke checks functionality, not the full-scale p95 target: enough requests to
# invoke every validator at both concurrency levels, with shallow pagination.
def protocol_counts(*, smoke: bool) -> tuple[int, int]:
    return (1, 3) if smoke else (20, 100)


WARMUP_REQUESTS, MEASURED_REQUESTS = protocol_counts(smoke=SMOKE_TEST)
SMOKE_PAGINATION_DEPTH = 2
CONCURRENCY_LEVELS = (1, 8)
REQUEST_TIMEOUT_S = 30.0
# Public search routes are mounted under this prefix; benchmark-only reset is not.
API_PREFIX = "/v1"

# Primary acceptance target: p95 search latency below 300 ms.
P95_TARGET_MS = 300.0

# A rare keyword expected to match almost nothing (workload 17: zero results).
ZERO_RESULT_QUERY = "zzzxxxyyynonexistentjobquery"


@dataclass
class LatencySample:
    ms: float
    status: int
    ok: bool
    error: str | None = None
    body: dict[str, Any] | None = None


@dataclass
class WorkloadResult:
    name: str
    concurrency: int
    warmup: int
    measured: int
    samples: list[LatencySample] = field(default_factory=list)
    validations_run: int = 0
    validation_failures: int = 0
    pages_fetched: int = 0
    depth_reached: int = 0
    continuation_pages: int = 0
    continuation_reached: bool | None = None
    duplicate_identity_count: int = 0
    excluded_url_hits: int = 0
    # Wall-clock duration of the measured phase; the denominator for throughput.
    elapsed_ms: float = 0.0
    # Actual maximum simultaneous in-flight requests observed (Q27).
    max_in_flight: int = 0

    @property
    def errors(self) -> int:
        return sum(1 for s in self.samples if not s.ok or s.status >= 400)

    @property
    def timeouts(self) -> int:
        return sum(1 for s in self.samples if s.error == "timeout")

    @property
    def latencies_ms(self) -> list[float]:
        return [s.ms for s in self.samples]

    @property
    def p50(self) -> float | None:
        return _percentile(self.latencies_ms, 50) if self.samples else None

    @property
    def p95(self) -> float | None:
        return _percentile(self.latencies_ms, 95) if self.samples else None

    @property
    def p99(self) -> float | None:
        return _percentile(self.latencies_ms, 99) if self.samples else None

    @property
    def min_ms(self) -> float | None:
        return min(self.latencies_ms) if self.samples else None

    @property
    def max_ms(self) -> float | None:
        return max(self.latencies_ms) if self.samples else None

    @property
    def mean_ms(self) -> float | None:
        return mean(self.latencies_ms) if self.samples else None

    @property
    def throughput_rps(self) -> float | None:
        """Requests per second over measured wall-clock time.

        Dividing by the sum of per-request latencies overstates throughput when
        requests overlap (concurrency 8); wall-clock elapsed time is the correct
        denominator for a concurrent workload.
        """
        if not self.samples or self.elapsed_ms <= 0:
            return None
        return len(self.samples) / (self.elapsed_ms / 1000.0)

    @property
    def p95_meets_target(self) -> bool | None:
        if self.p95 is None:
            return None
        return self.p95 < P95_TARGET_MS

    @property
    def acceptance_eligible(self) -> bool:
        """True only for full-protocol runs (never smoke, >=100 measured).

        Smoke percentiles are functional evidence only; they must never
        be read as acceptance measurements (Q27, Q26-R04). The row must
        also have actually reached its nominal concurrency: a paginated
        walk recorded at concurrency 8 but running one request in flight
        is not a concurrency-8 measurement and must never count toward
        acceptance (Q27-R11).
        """
        return (
            not SMOKE_TEST
            and self.measured >= 100
            and len(self.samples) >= 100
            and self.max_in_flight >= self.concurrency
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "workload": self.name,
            "concurrency": self.concurrency,
            "warmup_requests": self.warmup,
            "measured_requests": self.measured,
            "p50_ms": self.p50,
            "p95_ms": self.p95,
            "p99_ms": self.p99,
            "min_ms": self.min_ms,
            "max_ms": self.max_ms,
            "mean_ms": self.mean_ms,
            "throughput_rps": self.throughput_rps,
            "error_count": self.errors,
            "timeout_count": self.timeouts,
            "p95_below_300ms": self.p95_meets_target,
            "acceptance_eligible": self.acceptance_eligible,
            "max_in_flight": self.max_in_flight,
            "samples_ms": [round(s.ms, 3) for s in self.samples],
            "sample_statuses": [s.status for s in self.samples],
            "sample_errors": [s.error for s in self.samples],
            "validator_invoked": self.validations_run > 0,
            "validations_run": self.validations_run,
            "validation_failures": self.validation_failures,
            "pages_fetched": self.pages_fetched,
            "depth_reached": self.depth_reached,
            "continuation_pages": self.continuation_pages,
            "continuation_reached": self.continuation_reached,
            "duplicate_identity_count": self.duplicate_identity_count,
            "excluded_url_hits": self.excluded_url_hits,
            "elapsed_ms": round(self.elapsed_ms, 3),
        }


def _percentile(values: list[float], p: float) -> float | None:
    """Inclusive linear-interpolation percentile (Q27, Q26-R04).

    The result always lies within the observed sample range. The
    previous implementation used ``statistics.quantiles`` with its
    default exclusive method, which extrapolates beyond the sample
    maximum for small samples (e.g. p95 of [100, 200, 300] read 380).
    """
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    k = (len(ordered) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return ordered[int(k)]
    d0 = ordered[f] * (c - k)
    d1 = ordered[c] * (k - f)
    return d0 + d1


# ---------------------------------------------------------------------------
# Workload definitions (section 4).
# ---------------------------------------------------------------------------

# Common filter parameter sets reused across workloads.
COMPANY_ACME = "acme corp"
LOCATION_BERLIN = "Berlin"
REMOTE_HYBRID = "hybrid"
EMPLOYMENT_FULL_TIME = "full_time"
SALARY_MIN = "70000.00"
SALARY_CURRENCY = "USD"
SALARY_PERIOD = "year"

# A broad keyword that should match many jobs.
BROAD_QUERY = "engineer"
# A selective / rare keyword.
SELECTIVE_QUERY = "Niche Role 001"


def api_path(path: str) -> str:
    """Return the public API path, adding the router prefix exactly once."""
    if path == API_PREFIX or path.startswith(f"{API_PREFIX}/"):
        return path
    return f"{API_PREFIX}{path}"


def build_url(base: str, path: str, params: dict[str, Any]) -> str:
    from urllib.parse import urlencode

    query = urlencode({k: v for k, v in params.items() if v is not None})
    return f"{base}{api_path(path)}?{query}"


async def fetch_once(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    reset_rate_limit: bool = False,
    capture_body: bool = False,
) -> LatencySample:
    """Perform one HTTP request, timing it end-to-end.

    The rate limiter is configured with benchmark-only capacity (see
    ``benchmark_app.py``) sufficient for the full measurement protocol, so
    throttling is not expected. A client-process reset would not affect the
    separate uvicorn server process; server-side reset is performed explicitly
    via ``reset_server_rate_limiter`` before each measurement phase instead.
    """
    start = time.perf_counter()
    try:
        resp = await client.request(method, url, timeout=REQUEST_TIMEOUT_S)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        body: dict[str, Any] | None = None
        if capture_body and resp.status_code == 200:
            parsed = resp.json()
            if isinstance(parsed, dict):
                body = parsed
        return LatencySample(
            ms=elapsed_ms,
            status=resp.status_code,
            ok=resp.status_code < 400,
            body=body,
        )
    except httpx.TimeoutException:
        return LatencySample(
            ms=(time.perf_counter() - start) * 1000.0,
            status=0,
            ok=False,
            error="timeout",
        )
    except httpx.RequestError as exc:
        return LatencySample(
            ms=(time.perf_counter() - start) * 1000.0,
            status=0,
            ok=False,
            error=type(exc).__name__,
        )


async def reset_server_rate_limiter(client: httpx.AsyncClient, base_url: str) -> None:
    """Reset the rate-limit bucket in the *server* process.

    Hits the benchmark-only ``POST /__benchmark/reset-rate-limiter`` endpoint,
    which runs inside uvicorn and resets the actual in-process limiter used to
    enforce requests. Resetting an object in this client process would have no
    effect on the separate server process.
    """
    try:
        await client.post(f"{base_url}/__benchmark/reset-rate-limiter", timeout=REQUEST_TIMEOUT_S)
    except httpx.RequestError:
        # Endpoint unavailable (non-benchmark app); proceed without reset.
        pass


async def run_concurrent(
    client: httpx.AsyncClient,
    make_url: Callable[[int], str],
    concurrency: int,
    total: int,
    reset_rate_limit: bool = True,
    capture_body: bool = False,
) -> tuple[list[LatencySample], int]:
    """Run ``total`` requests with at most ``concurrency`` in flight.

    Returns (samples, max_in_flight): the actual peak number of
    simultaneous requests, which can be below the configured
    concurrency when total < concurrency or requests finish unevenly.
    """
    semaphore = asyncio.Semaphore(concurrency)
    results: list[LatencySample] = [LatencySample(0, 0, False, "not_run")] * total
    in_flight = 0
    max_in_flight = 0

    async def bounded(i: int) -> None:
        nonlocal in_flight, max_in_flight
        async with semaphore:
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            try:
                url = make_url(i)
                results[i] = await fetch_once(
                    client, "GET", url, reset_rate_limit, capture_body
                )
            finally:
                in_flight -= 1

    await asyncio.gather(*(bounded(i) for i in range(total)))
    return results, max_in_flight


# ---------------------------------------------------------------------------
# Per-workload request builders and correctness validators.
# ---------------------------------------------------------------------------


@dataclass
class WorkloadSpec:
    name: str
    build_params: Callable[[int], dict[str, Any]]
    validate: Callable[[dict[str, Any]], bool] | None = None
    endpoint: str = "/jobs"
    is_paginated: bool = False
    pagination_depth: int = 10
    is_detail: bool = False


def _jobs(page: dict[str, Any]) -> list[dict[str, Any]]:
    jobs = page.get("jobs")
    return jobs if isinstance(jobs, list) else []


def _job_text(job: dict[str, Any]) -> str:
    """Public projection of the approved keyword-search fields."""
    location = job.get("location") if isinstance(job.get("location"), dict) else {}
    parts = [
        job.get("title"),
        job.get("company"),
        job.get("company_normalized"),
        location.get("city"),
        location.get("region"),
        location.get("country_code"),
        location.get("raw"),
    ]
    return " ".join(str(part) for part in parts if part is not None).lower()


def _location_text(job: dict[str, Any]) -> str:
    location = job.get("location") if isinstance(job.get("location"), dict) else {}
    parts = [
        location.get("city"),
        location.get("region"),
        location.get("country_code"),
        location.get("raw"),
    ]
    return " ".join(str(part) for part in parts if part is not None).lower()


def _salary_matches(job: dict[str, Any]) -> bool:
    salary = job.get("salary")
    if not isinstance(salary, dict) or salary.get("is_estimated") is True:
        return False
    if salary.get("currency") != SALARY_CURRENCY or salary.get("period") != SALARY_PERIOD:
        return False
    minimum = salary.get("min")
    if not isinstance(minimum, str):
        return False
    try:
        return Decimal(minimum) >= Decimal(SALARY_MIN)
    except Exception:
        return False


def _attributions(job: dict[str, Any]) -> list[dict[str, Any]]:
    values = job.get("source_attribution")
    return [v for v in values if isinstance(v, dict)] if isinstance(values, list) else []


def _validate_keyword_page(page: dict[str, Any], keyword: str) -> bool:
    """Every returned job must match every query term in its public fields.

    Keyword search is full-text AND over the approved fields (title, company,
    location), so terms may be satisfied by different fields of the same job.
    The previous contiguous-substring assertion rejected correct results such as
    title "Niche Role 077" in location "Township 001" for the query
    "Niche Role 001" — a cross-field false negative, not a search defect.
    """
    jobs = _jobs(page)
    tokens = keyword.lower().split()
    return bool(jobs) and all(
        all(token in _job_text(job) for token in tokens) for job in jobs
    )


def _validate_unfiltered_page(page: dict[str, Any]) -> bool:
    jobs = _jobs(page)
    return bool(jobs) and all(job.get("status") == "open" and job.get("id") for job in jobs)


def _validate_company_page(page: dict[str, Any], company: str) -> bool:
    jobs = _jobs(page)
    return bool(jobs) and all(job.get("company_normalized") == company for job in jobs)


def _validate_location_page(page: dict[str, Any]) -> bool:
    jobs = _jobs(page)
    needle = LOCATION_BERLIN.lower()
    return bool(jobs) and all(needle in _location_text(job) for job in jobs)


def _validate_remote_employment_page(page: dict[str, Any]) -> bool:
    jobs = _jobs(page)
    return bool(jobs) and all(
        job.get("remote_status") == REMOTE_HYBRID
        and job.get("employment_type") == EMPLOYMENT_FULL_TIME
        for job in jobs
    )


def _validate_salary_page(page: dict[str, Any]) -> bool:
    jobs = _jobs(page)
    return bool(jobs) and all(_salary_matches(job) for job in jobs)


def _validate_combined_page(page: dict[str, Any]) -> bool:
    jobs = _jobs(page)
    return bool(jobs) and all(
        BROAD_QUERY.lower() in _job_text(job)
        and LOCATION_BERLIN.lower() in _location_text(job)
        and job.get("remote_status") == REMOTE_HYBRID
        and job.get("employment_type") == EMPLOYMENT_FULL_TIME
        and _salary_matches(job)
        for job in jobs
    )


# 1. Unfiltered newest jobs
WL_UNFILTERED_NEWEST = WorkloadSpec(
    "1_unfiltered_newest_jobs",
    lambda i: {"sort": "newest", "limit": "20"},
    validate=_validate_unfiltered_page,
)

# 2. Broad keyword search
WL_BROAD_KEYWORD = WorkloadSpec(
    "2_broad_keyword_search",
    lambda i: {"q": BROAD_QUERY, "sort": "newest", "limit": "20"},
    validate=lambda page: _validate_keyword_page(page, BROAD_QUERY),
)

# 3. Selective keyword search
WL_SELECTIVE_KEYWORD = WorkloadSpec(
    "3_selective_keyword_search",
    lambda i: {"q": SELECTIVE_QUERY, "sort": "newest", "limit": "20"},
    validate=lambda page: _validate_keyword_page(page, SELECTIVE_QUERY),
)

# 4. Relevance ordering. The public projection intentionally omits the DB rank,
# so validation checks non-empty recall over approved fields; ordering evidence
# is the keyset/cursor round-trip exercised by the pagination workloads.
WL_RELEVANCE = WorkloadSpec(
    "4_relevance_ordering",
    lambda i: {"q": BROAD_QUERY, "sort": "relevance", "limit": "20"},
    validate=lambda page: _validate_keyword_page(page, BROAD_QUERY),
)

# 5. Exact company search
WL_EXACT_COMPANY = WorkloadSpec(
    "5_exact_company_search",
    lambda i: {"company": COMPANY_ACME, "sort": "newest", "limit": "20"},
    validate=lambda page: _validate_company_page(page, COMPANY_ACME.lower()),
)

# 6. Trigram company fallback.
#
# Queries a misspelled company value ("acme cor") that has no exact eligible
# match in the dataset but trigram-matches the known company "Acme Corp"
# (normalized "acme corp", similarity ~0.75 >= COMPANY_TRIGRAM_FLOOR = 0.6).
# The route resolves exact first (empty), then falls back to trigram similarity.
# Exact and fuzzy results are never mixed, and the unrelated company
# "Globex Corporation" must not match. This genuinely exercises the internal
# exact->trigram fallback over the public HTTP API: no public company_mode
# parameter is introduced; the mode is resolved internally and carried in the
# signed cursor.
TRIGRAM_COMPANY_QUERY = "acme cor"
TRIGRAM_COMPANY_MATCH = "acme corp"  # normalized "Acme Corp"
UNRELATED_COMPANY = "globex corporation"

WL_TRIGRAM_COMPANY = WorkloadSpec(
    "6_trigram_company_fallback",
    lambda i: {"company": TRIGRAM_COMPANY_QUERY, "sort": "newest", "limit": "20"},
    validate=lambda page: (
        len(_jobs(page)) > 0
        and all(
            job.get("company_normalized") == TRIGRAM_COMPANY_MATCH
            for job in _jobs(page)
        )
        # Exact match on the misspelled value must not be returned.
        and not any(
            job.get("company_normalized") == TRIGRAM_COMPANY_QUERY
            for job in _jobs(page)
        )
        # The unrelated company must not match.
        and not any(
            job.get("company_normalized") == UNRELATED_COMPANY
            for job in _jobs(page)
        )
    ),
)

# 7. Location filtering
WL_LOCATION = WorkloadSpec(
    "7_location_filtering",
    lambda i: {"location": LOCATION_BERLIN, "sort": "newest", "limit": "20"},
    validate=_validate_location_page,
)

# 8. Platform filtering
WL_PLATFORM = WorkloadSpec(
    "8_platform_filtering",
    lambda i: {"platform": "greenhouse", "sort": "newest", "limit": "20"},
    validate=lambda page: (
        len(_jobs(page)) > 0
        and all(
            any(
                attr.get("platform_key") == "greenhouse" and attr.get("apply_url")
                for attr in _attributions(job)
            )
            for job in _jobs(page)
        )
    ),
)

# 9. Remote and employment-type filtering
WL_REMOTE_EMPLOYMENT = WorkloadSpec(
    "9_remote_employment_type_filtering",
    lambda i: {"remote": REMOTE_HYBRID, "employment_type": EMPLOYMENT_FULL_TIME,
               "sort": "newest", "limit": "20"},
    validate=_validate_remote_employment_page,
)

# 10. Salary filtering
WL_SALARY = WorkloadSpec(
    "10_salary_filtering",
    lambda i: {
        "salary_min": SALARY_MIN,
        "salary_currency": SALARY_CURRENCY,
        "salary_period": SALARY_PERIOD,
        "sort": "newest",
        "limit": "20",
    },
    validate=_validate_salary_page,
)

# 11. Combined filters
WL_COMBINED = WorkloadSpec(
    "11_combined_filters",
    lambda i: {
        "q": BROAD_QUERY,
        "location": LOCATION_BERLIN,
        "remote": REMOTE_HYBRID,
        "employment_type": EMPLOYMENT_FULL_TIME,
        "salary_min": SALARY_MIN,
        "salary_currency": SALARY_CURRENCY,
        "salary_period": SALARY_PERIOD,
        "sort": "newest",
        "limit": "20",
    },
    validate=_validate_combined_page,
)

# 12. Deep keyset pagination (page through to depth ~50). Page-level checks run
# here; continuation, depth and duplicate checks run in run_paginated_workload.
WL_DEEP_PAGINATION = WorkloadSpec(
    "12_deep_keyset_pagination",
    lambda i: {"sort": "newest", "limit": "20"},
    is_paginated=True,
    pagination_depth=50,
    validate=_validate_unfiltered_page,
)

# 13. Pagination across rejected URL candidates. The deterministic unsafe-URL
# control is the newest candidate and must never appear; every returned job must
# carry the approved HTTPS application URL shape.
UNSAFE_URL_CONTROL_COMPANY = "invalid url corp"
SAFE_APPLY_URL_PREFIXES = tuple(
    f"https://{source.apply_host}{source.apply_path_prefix}"
    for source in APPROVED_BENCHMARK_SOURCES
)


def _safe_apply_url(url: Any) -> bool:
    return isinstance(url, str) and any(
        url.startswith(prefix) for prefix in SAFE_APPLY_URL_PREFIXES
    )


def _excluded_url_job(job: dict[str, Any]) -> bool:
    """True when a returned job violates the rejected-URL workload contract."""
    return (
        job.get("company_normalized") == UNSAFE_URL_CONTROL_COMPANY
        or not _safe_apply_url(job.get("apply_url"))
    )


def _validate_rejected_url_page(page: dict[str, Any]) -> bool:
    jobs = _jobs(page)
    return bool(jobs) and not any(_excluded_url_job(job) for job in jobs)


WL_REJECTED_URL_PAGINATION = WorkloadSpec(
    "13_pagination_across_rejected_url_candidates",
    lambda i: {"sort": "newest", "limit": "20"},
    is_paginated=True,
    pagination_depth=10,
    validate=_validate_rejected_url_page,
)

# 14. Job detail with multiple source occurrences
WL_JOB_DETAIL = WorkloadSpec(
    "14_job_detail_multiple_source_occurrences",
    lambda i: {},
    is_detail=True,
    validate=lambda detail: (
        detail.get("id") is not None
        and len(detail.get("occurrences", [])) >= 2
        and len({occ.get("source_key") for occ in detail.get("occurrences", [])}) >= 2
        and all(occ.get("apply_url") for occ in detail.get("occurrences", []))
    ),
)

# 15. Approved source-directory pagination. The dataset seeds six approved
# greenhouse sources, so limit=2 yields three pages.
WL_SOURCE_DIRECTORY = WorkloadSpec(
    "15_approved_source_directory_pagination",
    lambda i: {"platform": "greenhouse", "limit": "2"},
    endpoint="/sources",
    is_paginated=True,
    pagination_depth=3,
    validate=lambda page: (
        len(page.get("sources", [])) > 0
        and all(
            source.get("platform_key") == "greenhouse"
            and source.get("key")
            and source.get("publication_status") == "approved"
            for source in page.get("sources", [])
        )
    ),
)

# 16. Coverage endpoint
WL_COVERAGE = WorkloadSpec(
    "16_coverage_endpoint",
    lambda i: {},
    endpoint="/coverage",
    validate=lambda cov: (
        cov.get("allowlist_state") == "deny_by_default"
        and cov.get("platforms_covered", 0) > 0
        and cov.get("required_total_platforms", 0) > 0
        and cov.get("generated_at") is not None
        and cov.get("evidence_timestamp") is not None
        and all(
            isinstance(cov.get(key), int) and cov[key] >= 0
            for key in (
                "platforms_covered", "required_ats_platforms", "required_job_boards",
                "required_total_platforms", "implemented_platforms", "tested_platforms",
                "live_verified_platforms", "live_verified_tenants",
            )
        )
    ),
)

# 17. Valid search with zero matching results
WL_ZERO_RESULTS = WorkloadSpec(
    "17_valid_search_zero_matching_results",
    lambda i: {"q": ZERO_RESULT_QUERY, "sort": "newest", "limit": "20"},
    validate=lambda page: page.get("jobs") == [] and page.get("total_returned") == 0,
)

ALL_WORKLOADS: list[WorkloadSpec] = [
    WL_UNFILTERED_NEWEST,
    WL_BROAD_KEYWORD,
    WL_SELECTIVE_KEYWORD,
    WL_RELEVANCE,
    WL_EXACT_COMPANY,
    WL_TRIGRAM_COMPANY,
    WL_LOCATION,
    WL_PLATFORM,
    WL_REMOTE_EMPLOYMENT,
    WL_SALARY,
    WL_COMBINED,
    WL_DEEP_PAGINATION,
    WL_REJECTED_URL_PAGINATION,
    WL_JOB_DETAIL,
    WL_SOURCE_DIRECTORY,
    WL_COVERAGE,
    WL_ZERO_RESULTS,
]


# ---------------------------------------------------------------------------
# Benchmark harness.
# ---------------------------------------------------------------------------

@dataclass
class BenchmarkContext:
    base_url: str
    client: httpx.AsyncClient
    discovered_job_id: str | None = None  # for workload 14


def _apply_validator(
    result: WorkloadResult, spec: WorkloadSpec, body: dict[str, Any] | None
) -> bool:
    """Run one validator against a captured response body, failing closed."""
    if spec.validate is None:
        result.validation_failures += 1
        return False
    result.validations_run += 1
    try:
        passed = spec.validate(body or {})
    except Exception:
        passed = False
    if not passed:
        result.validation_failures += 1
    return passed


def _next_cursor(body: dict[str, Any] | None) -> str | None:
    value = (body or {}).get("next_cursor")
    return value if isinstance(value, str) and value else None


def _page_identities(body: dict[str, Any] | None, endpoint: str) -> list[str]:
    key = "sources" if endpoint == "/sources" else "jobs"
    values = (body or {}).get(key)
    if not isinstance(values, list):
        return []
    identity_key = "key" if key == "sources" else "id"
    return [
        str(item[identity_key])
        for item in values
        if isinstance(item, dict) and item.get(identity_key) is not None
    ]


async def discover_benchmark_job_id(ctx: BenchmarkContext) -> str | None:
    """Find a publicly visible job with at least two source occurrences.

    The job-detail validator requires multiple source keys AND all occurrences
    to have apply_urls, so discovery must verify the detail endpoint, not just
    the list endpoint's source_attribution (which only requires one valid
    occurrence per source).
    """
    async def _job_has_valid_occurrences(job_id: str) -> bool:
        """Verify the job detail endpoint has >=2 occurrences with apply_urls."""
        try:
            url = build_url(ctx.base_url, f"/jobs/{job_id}", {})
            resp = await ctx.client.get(url, timeout=REQUEST_TIMEOUT_S)
            if resp.status_code != 200:
                return False
            detail = resp.json()
            occurrences = detail.get("occurrences", [])
            if len(occurrences) < 2:
                return False
            source_keys = {occ.get("source_key") for occ in occurrences}
            if len(source_keys) < 2:
                return False
            if not all(occ.get("apply_url") for occ in occurrences):
                return False
            return True
        except Exception:
            return False

    query_options: tuple[dict[str, Any], ...] = (
        {"sort": "newest", "limit": "20"},
        {"q": "Benchmark Multi Source Control", "sort": "newest", "limit": "20"},
    )
    for base_params in query_options:
        cursor: str | None = None
        for _ in range(5):
            params = dict(base_params)
            if cursor:
                params["cursor"] = cursor
            try:
                url = build_url(ctx.base_url, "/jobs", params)
                resp = await ctx.client.get(url, timeout=REQUEST_TIMEOUT_S)
                if resp.status_code != 200:
                    break
                body = resp.json()
                jobs = body.get("jobs", [])
                for job in jobs:
                    if not isinstance(job, dict) or not job.get("id"):
                        continue
                    attributions = job.get("source_attribution", [])
                    source_keys = {
                        str(attr.get("source_key"))
                        for attr in attributions
                        if isinstance(attr, dict) and attr.get("source_key")
                    }
                    if len(source_keys) >= 2:
                        if await _job_has_valid_occurrences(str(job["id"])):
                            return str(job["id"])
                cursor = _next_cursor(body)
            except Exception:
                break
            if not cursor:
                break
    return None


async def run_workload(
    ctx: BenchmarkContext,
    spec: WorkloadSpec,
    concurrency: int,
) -> WorkloadResult:
    result = WorkloadResult(
        name=spec.name,
        concurrency=concurrency,
        warmup=WARMUP_REQUESTS,
        measured=MEASURED_REQUESTS,
    )

    endpoint = spec.endpoint

    def make_url(iteration: int) -> str:
        params = dict(spec.build_params(iteration))
        if spec.is_detail and ctx.discovered_job_id:
            path = f"/jobs/{ctx.discovered_job_id}"
        else:
            path = endpoint
        return build_url(ctx.base_url, path, params)

    # Reset the server-process rate-limit bucket before warming up so the
    # measurement phase starts from a clean quota (benchmark-only behaviour).
    await reset_server_rate_limiter(ctx.client, ctx.base_url)

    # Warm-up (discarded).
    await run_concurrent(
        ctx.client, make_url, concurrency, WARMUP_REQUESTS, reset_rate_limit=True
    )

    # Measured requests. Bodies are captured from the timed responses so the
    # validator observes exactly what was measured instead of an unmeasured
    # extra request.
    await reset_server_rate_limiter(ctx.client, ctx.base_url)
    started = time.perf_counter()
    samples, max_in_flight = await run_concurrent(
        ctx.client,
        make_url,
        concurrency,
        MEASURED_REQUESTS,
        reset_rate_limit=True,
        capture_body=True,
    )
    result.elapsed_ms = (time.perf_counter() - started) * 1000.0
    result.samples = samples
    result.max_in_flight = max_in_flight

    bodies = [sample.body for sample in samples if sample.ok and sample.body is not None]
    if not bodies:
        result.validation_failures += 1
    for body in bodies:
        _apply_validator(result, spec, body)

    return result


async def run_paginated_workload(
    ctx: BenchmarkContext,
    spec: WorkloadSpec,
    concurrency: int,
    depth: int,
) -> WorkloadResult:
    """Run keyset pagination to a given depth, timing each page fetch.

    Each measured request is one page fetch. Warm-up walks the first `depth`
    pages once; measured repeats the walk. Validation runs on the captured body
    of every timed page, and continuation, depth, duplicate-identity and
    rejected-URL evidence is recorded on the result.
    """
    result = WorkloadResult(
        name=spec.name,
        concurrency=concurrency,
        warmup=WARMUP_REQUESTS,
        measured=MEASURED_REQUESTS,
    )
    endpoint = spec.endpoint

    async def fetch_page(cursor: str | None, iteration: int) -> LatencySample:
        params = dict(spec.build_params(iteration))
        if cursor:
            params["cursor"] = cursor
        url = build_url(ctx.base_url, endpoint, params)
        return await fetch_once(
            ctx.client, "GET", url, reset_rate_limit=True, capture_body=True
        )

    async def walk(iterations: int, *, measured: bool) -> tuple[list[LatencySample], int]:
        samples: list[LatencySample] = []
        max_pages = 0
        for iteration in range(iterations):
            cursor: str | None = None
            seen_identities: set[str] = set()
            pages = 0
            for _page_idx in range(depth):
                sample = await fetch_page(cursor, iteration)
                if measured:
                    samples.append(sample)
                pages += 1
                if not sample.ok or sample.status >= 400:
                    break
                body = sample.body
                if measured:
                    _apply_validator(result, spec, body)
                    for identity in _page_identities(body, endpoint):
                        if identity in seen_identities:
                            result.duplicate_identity_count += 1
                            result.validation_failures += 1
                        seen_identities.add(identity)
                    if spec.name == WL_REJECTED_URL_PAGINATION.name:
                        for job in _jobs(body or {}):
                            if _excluded_url_job(job):
                                result.excluded_url_hits += 1
                                result.validation_failures += 1
                next_cursor = _next_cursor(body)
                if next_cursor:
                    if measured:
                        result.continuation_pages += 1
                    cursor = next_cursor
                else:
                    break
            max_pages = max(max_pages, pages)
        return samples, max_pages

    # Reset the server-process rate-limit bucket before warming up so the
    # measurement phase starts from a clean quota (benchmark-only behaviour).
    await reset_server_rate_limiter(ctx.client, ctx.base_url)
    await walk(1, measured=False)

    await reset_server_rate_limiter(ctx.client, ctx.base_url)
    started = time.perf_counter()
    samples, max_pages = await walk(MEASURED_REQUESTS, measured=True)
    result.elapsed_ms = (time.perf_counter() - started) * 1000.0
    result.samples = samples
    # Pagination walks fetch pages sequentially (cursor dependency), so
    # the actual in-flight count is 1 even in concurrency-8 rows.
    result.max_in_flight = 1
    result.pages_fetched = len(samples)
    result.depth_reached = max_pages
    result.continuation_reached = max_pages >= depth
    if max_pages < depth:
        result.validation_failures += 1
    if result.continuation_pages == 0:
        result.validation_failures += 1

    return result


async def run_all(base_url: str) -> dict[str, Any]:
    connector = httpx.AsyncHTTPTransport(retries=0)
    async with httpx.AsyncClient(transport=connector, base_url=base_url) as client:
        ctx = BenchmarkContext(base_url=base_url, client=client)

        # Discover a job id for the detail workload.
        ctx.discovered_job_id = await discover_benchmark_job_id(ctx)
        if not ctx.discovered_job_id:
            print("WARNING: no publicly eligible job discovered; job-detail workload "
                  "will be reported as not run.", file=sys.stderr, flush=True)

        missing_validators = [spec.name for spec in ALL_WORKLOADS if spec.validate is None]
        if missing_validators:
            raise RuntimeError(
                "workloads without correctness validators: " + ", ".join(missing_validators)
            )

        all_results: list[WorkloadResult] = []

        for spec in ALL_WORKLOADS:
            if spec.is_detail and not ctx.discovered_job_id:
                # Fail closed instead of silently skipping a declared validator.
                print(
                    f"FAIL {spec.name}: no multi-source benchmark job discovered",
                    file=sys.stderr,
                )
                for concurrency in CONCURRENCY_LEVELS:
                    failed = WorkloadResult(
                        name=spec.name,
                        concurrency=concurrency,
                        warmup=WARMUP_REQUESTS,
                        measured=MEASURED_REQUESTS,
                    )
                    failed.validation_failures = 1
                    failed.samples.append(
                        LatencySample(0, 0, False, "multi_source_discovery_failed")
                    )
                    all_results.append(failed)
                continue

            if spec.is_paginated:
                depth = spec.pagination_depth
                if SMOKE_TEST:
                    depth = min(depth, SMOKE_PAGINATION_DEPTH)
                for concurrency in CONCURRENCY_LEVELS:
                    print(f"RUN {spec.name} concurrency={concurrency} depth={depth}")
                    result = await run_paginated_workload(
                        ctx, spec, concurrency, depth
                    )
                    all_results.append(result)
            else:
                for concurrency in CONCURRENCY_LEVELS:
                    print(f"RUN {spec.name} concurrency={concurrency}")
                    result = await run_workload(ctx, spec, concurrency)
                    all_results.append(result)

    result_rows = [r.to_dict() for r in all_results]
    invoked_workloads = sorted(
        {row["workload"] for row in result_rows if row["validator_invoked"]}
    )
    return {
        "benchmark_id": str(uuid4()),
        "run_at": datetime.now(UTC).isoformat(),
        "base_url": base_url,
        "smoke_test": SMOKE_TEST,
        "measurement_kind": (
            "smoke_functional" if SMOKE_TEST else "acceptance_protocol"
        ),
        "run_label": os.environ.get("JOBINDEX_BENCHMARK_RUN_LABEL", "unlabeled"),
        "timing_scope": "http_end_to_end",
        "percentile_method": "inclusive_linear_interpolation",
        "warmup_requests": WARMUP_REQUESTS,
        "measured_requests": MEASURED_REQUESTS,
        "concurrency_levels": list(CONCURRENCY_LEVELS),
        "p95_target_ms": P95_TARGET_MS,
        "workloads_declared": len(ALL_WORKLOADS),
        "validators_declared": sum(spec.validate is not None for spec in ALL_WORKLOADS),
        "workloads_with_validator_invoked": invoked_workloads,
        "validator_invocation_count": sum(row["validations_run"] for row in result_rows),
        "results": result_rows,
    }


def write_json(report: dict[str, Any], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)


def write_csv(report: dict[str, Any], path: str) -> None:
    fieldnames = [
        "workload", "concurrency", "warmup_requests", "measured_requests",
        "p50_ms", "p95_ms", "p99_ms", "min_ms", "max_ms", "mean_ms",
        "throughput_rps", "error_count", "timeout_count", "p95_below_300ms",
        "validator_invoked", "validations_run", "validation_failures",
        "pages_fetched", "depth_reached", "continuation_pages",
        "continuation_reached", "duplicate_identity_count", "excluded_url_hits",
        "elapsed_ms", "acceptance_eligible", "max_in_flight",
    ]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in report["results"]:
            # CSV carries aggregates only; raw samples live in the JSON.
            writer.writerow({k: row.get(k) for k in fieldnames})


def print_summary(report: dict[str, Any]) -> None:
    print("\n=== S4-D Benchmark Summary ===")
    print(f"Run at: {report['run_at']}")
    print(f"Base URL: {report['base_url']}")
    print(f"p95 target: {report['p95_target_ms']} ms")
    print(f"Warm-up: {report['warmup_requests']}, Measured: {report['measured_requests']}")
    print(f"Concurrency levels: {report['concurrency_levels']}")
    print(
        f"Validators: {report.get('validators_declared')} declared, "
        f"{len(report.get('workloads_with_validator_invoked', []))} invoked, "
        f"{report.get('validator_invocation_count')} responses checked"
    )
    print()
    all_pass = True
    for r in report["results"]:
        performance_ok = SMOKE_TEST or r["p95_below_300ms"] is True
        # A full-protocol row that never reached its nominal concurrency
        # (e.g. a serial paginated walk labelled conc=8) is not an
        # acceptance measurement, however fast it was (Q27-R11).
        eligible_ok = SMOKE_TEST or r.get("acceptance_eligible") is True
        passed = (
            performance_ok
            and eligible_ok
            and r["error_count"] == 0
            and r["validation_failures"] == 0
            and r["validator_invoked"] is True
        )
        status = "PASS" if passed else "FAIL"
        if not passed:
            all_pass = False
        print(
            f"  [{status}] {r['workload']} conc={r['concurrency']} "
            f"p95={r['p95_ms']} ms p50={r['p50_ms']} ms "
            f"errors={r['error_count']} timeouts={r['timeout_count']} "
            f"validations={r['validations_run']} validation_failures="
            f"{r['validation_failures']} throughput={r['throughput_rps']} req/s"
        )
    print()
    label = "ALL SMOKE FUNCTIONALITY CHECKS MET" if SMOKE_TEST else "ALL ACCEPTANCE CHECKS MET"
    print(label + ":", all_pass)


async def collect_database_profile(out_dir: str) -> dict[str, Any]:
    """Best-effort database profile under restricted search credentials.

    Collects EXPLAIN (ANALYZE, BUFFERS) plans for representative workloads, plus
    table/index sizes and PostgreSQL settings. Never fails the benchmark: any
    database error is captured as a diagnostic entry. Results are pending live
    PostgreSQL execution (no local PostgreSQL 16 / Docker on this machine).
    """
    profile: dict[str, Any] = {
        "collected": False,
        "database_url": None,
        "error": None,
        "server_version": None,
        "table_sizes": {},
        "index_sizes": {},
        "settings": {},
        "explain_plans": [],
    }
    if asyncpg is None:
        profile["error"] = "asyncpg not importable"
        return profile
    db_url = os.environ.get("JOBINDEX_SEARCH_DATABASE_URL")
    if not db_url:
        profile["error"] = "JOBINDEX_SEARCH_DATABASE_URL not set"
        return profile
    # Record the full connection target but never credentials or key=value secrets.
    profile["database_url"] = redact_secrets(db_url)

    conn = None
    try:
        conn = await asyncio.wait_for(
            asyncpg.connect(native_postgres_dsn(db_url)), timeout=15.0
        )
        profile["collected"] = True
        profile["server_version"] = await conn.fetchval("SHOW server_version")

        tables = ["job", "job_occurrence", "job_cluster", "source", "platform"]
        for table in tables:
            try:
                size = await conn.fetchval(
                    "SELECT pg_total_relation_size($1::regclass)", table
                )
                profile["table_sizes"][table] = int(size)
            except Exception as exc:
                profile["table_sizes"][table] = redact_secrets(
                    f"{type(exc).__name__}: {exc}"
                )
        try:
            rows = await conn.fetch(
                """
                SELECT indexname, pg_relation_size(indexname::regclass) AS size
                FROM pg_indexes WHERE schemaname = 'public'
                ORDER BY tablename, indexname
                """
            )
            profile["index_sizes"] = {r["indexname"]: int(r["size"]) for r in rows}
        except Exception as exc:
            profile["index_sizes"] = {
                "error": redact_secrets(f"{type(exc).__name__}: {exc}")
            }
        for setting in ("shared_buffers", "work_mem", "max_connections",
                        "random_page_cost", "effective_cache_size"):
            try:
                profile["settings"][setting] = await conn.fetchval(f"SHOW {setting}")
            except Exception:  # noqa: S110
                pass

        # Representative EXPLAIN (ANALYZE, BUFFERS) under search credentials.
        explain_queries = [
            ("unfiltered_newest",
             "EXPLAIN (ANALYZE, BUFFERS) SELECT id, title, company, company_normalized, sort_at "
             "FROM job WHERE status = 'open' AND is_canonical = true "
             "ORDER BY sort_at DESC, id DESC LIMIT 20",
             ()),
            ("company_filter",
             "EXPLAIN (ANALYZE, BUFFERS) SELECT j.id, j.title, j.company FROM job j "
             "WHERE j.status = 'open' AND j.is_canonical = true AND j.company_normalized = $1 "
             "ORDER BY j.sort_at DESC, j.id DESC LIMIT 20",
             ("acme corp",)),
            ("salary_floor",
             "EXPLAIN (ANALYZE, BUFFERS) SELECT id, title, company, salary_min, "
             "salary_currency, salary_period FROM job WHERE status = 'open' "
             "AND is_canonical = true AND salary_min IS NOT NULL "
             "AND salary_is_estimated = false AND salary_currency = $1 "
             "AND salary_period = $2 AND salary_min >= $3 "
             "ORDER BY sort_at DESC, id DESC LIMIT 20",
             ("USD", "year", "70000.00")),
        ]
        for name, sql, args in explain_queries:
            try:
                rows = await conn.fetch(sql, *args)
                plan_text = "\n".join(str(r[0]) for r in rows) if rows else ""
                profile["explain_plans"].append({"workload": name, "plan": plan_text})
            except Exception as exc:
                profile["explain_plans"].append(
                    {
                        "workload": name,
                        "plan": redact_secrets(f"ERROR: {type(exc).__name__}: {exc}"),
                    }
                )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        profile["error"] = redact_secrets(f"{type(exc).__name__}: {exc}")
    finally:
        if conn is not None:
            try:
                await conn.close()
            except Exception:  # noqa: S110
                pass

    # Persist query plans as a human-readable artifact (off the event loop to
    # avoid blocking file I/O inside async code).
    plan_path = os.path.join(out_dir, "query-plans.txt")
    plan_lines: list[str] = []
    plan_lines.append(
        "S4-D Query Plans (EXPLAIN ANALYZE BUFFERS, restricted search credentials)"
    )
    plan_lines.append("=" * 70)
    plan_lines.append("")
    plan_lines.append(f"collected={profile['collected']}")
    if profile.get("error"):
        plan_lines.append(f"error={profile['error']}")
    plan_lines.append(f"server_version={profile.get('server_version')}")
    plan_lines.append("")
    plan_lines.append("Table sizes (pg_total_relation_size, bytes):")
    for table, size in profile.get("table_sizes", {}).items():
        plan_lines.append(f"  {table}: {size}")
    plan_lines.append("")
    plan_lines.append("Index sizes (pg_relation_size, bytes):")
    for index, size in profile.get("index_sizes", {}).items():
        plan_lines.append(f"  {index}: {size}")
    plan_lines.append("")
    plan_lines.append("PostgreSQL settings:")
    for key, value in profile.get("settings", {}).items():
        plan_lines.append(f"  {key}: {value}")
    plan_lines.append("")
    plan_lines.append("EXPLAIN plans:")
    for plan in profile.get("explain_plans", []):
        plan_lines.append(f"\n--- {plan['workload']} ---\n{plan['plan']}")
    plan_content = "\n".join(plan_lines)

    def _write_plan(path: str, content: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)

    try:
        await asyncio.to_thread(_write_plan, plan_path, plan_content)
    except Exception:  # noqa: S110
        pass
    return profile


def write_human_report(
    report: dict[str, Any], profile: dict[str, Any], out_dir: str
) -> None:
    """Write a human-readable benchmark report (benchmark-report.md)."""
    lines: list[str] = []
    lines.append("# S4-D Search Performance Benchmark Report")
    lines.append("")
    lines.append(f"Run at: {report.get('run_at')}")
    lines.append(f"Status: {report.get('status', 'unknown')}")
    if report.get("error"):
        error = report["error"]
        lines.append(f"- failure type: {error.get('type')}")
        lines.append(f"- failure message: {error.get('message')}")
    lines.append(f"Base URL: {report.get('base_url')}")
    lines.append(f"p95 target: {report.get('p95_target_ms')} ms")
    lines.append(
        f"Warm-up: {report.get('warmup_requests')}, "
        f"Measured: {report.get('measured_requests')}"
    )
    lines.append(f"Concurrency levels: {report.get('concurrency_levels')}")
    lines.append("")
    lines.append("## Results")
    lines.append("")
    lines.append(
        "| workload | concurrency | p50_ms | p95_ms | p99_ms | errors | timeouts | "
        "p95<300ms | validations_run | validation_failures | pages_fetched | "
        "depth_reached | duplicate_identity_count | excluded_url_hits |"
    )
    lines.append(
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"
    )
    for r in report.get("results", []):
        lines.append(
            f"| {r['workload']} | {r['concurrency']} | {r['p50_ms']} | {r['p95_ms']} | "
            f"{r['p99_ms']} | {r['error_count']} | {r['timeout_count']} | "
            f"{r['p95_below_300ms']} | {r['validations_run']} | "
            f"{r['validation_failures']} | {r['pages_fetched']} | "
            f"{r['depth_reached']} | {r['duplicate_identity_count']} | "
            f"{r['excluded_url_hits']} |"
        )
    lines.append("")
    lines.append(
        f"- Validator coverage: {report.get('validators_declared')} declared, "
        f"{len(report.get('workloads_with_validator_invoked', []))} invoked, "
        f"{report.get('validator_invocation_count')} responses checked"
    )
    lines.append("## Database profile")
    lines.append(f"- collected: {profile.get('collected')}")
    lines.append(f"- database: {profile.get('database_url')}")
    lines.append(f"- server_version: {profile.get('server_version')}")
    lines.append(f"- table_sizes: {profile.get('table_sizes')}")
    lines.append(f"- index_sizes: {profile.get('index_sizes')}")
    lines.append(f"- settings: {profile.get('settings')}")
    if profile.get("error"):
        lines.append(f"- error: {profile['error']}")
    lines.append("")
    lines.append("## Notes")
    lines.append(
        "- Actual benchmark execution is pending CI (no local PostgreSQL 16 / "
        "Docker on this Windows development machine)."
    )
    lines.append(
        "- Workload 6 (trigram company fallback) queries a misspelled company value "
        "(\"acme cor\") with no exact eligible match; the route resolves exact first "
        "(empty) then falls back to trigram similarity over the public HTTP API. "
        "Exact and fuzzy results are never matched together."
    )
    lines.append(
        "- Rate limiting is benchmark-only (server-side high-capacity limiter); "
        "production fail-closed behaviour is preserved."
    )
    lines.append(
        "- Keyset pagination is inherently sequential per cursor walk: the "
        "reported concurrency applies across repeated walks, not within one "
        "walk. `throughput_rps` uses measured wall-clock elapsed time, so it "
        "does not overstate throughput when requests overlap."
    )
    if report.get("smoke_test"):
        lines.append(
            "- Smoke mode verifies functionality with scaled request counts and "
            "pagination depth; it does not assert the full-scale p95 target."
        )
    path = os.path.join(out_dir, "benchmark-report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


async def _amain() -> int:
    parser = argparse.ArgumentParser(description="S4-D search performance benchmark")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000",
                        help="Benchmark API base URL")
    parser.add_argument("--out-dir", default="benchmark_out",
                        help="Output directory for JSON/CSV results")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    json_path = os.path.join(args.out_dir, "benchmark-results.json")
    csv_path = os.path.join(args.out_dir, "benchmark-results.csv")

    # Fail open on artifacts, closed on acceptance: even an aborted measurement
    # must leave a machine-readable partial report for CI diagnosis/upload.
    try:
        report = await run_all(args.base_url)
    except Exception as exc:
        error = {
            "type": type(exc).__name__,
            "message": redact_secrets(str(exc)),
            "traceback": redact_secrets(traceback.format_exc()),
        }
        report = {
            "benchmark_id": str(uuid4()),
            "run_at": datetime.now(UTC).isoformat(),
            "base_url": args.base_url,
            "smoke_test": SMOKE_TEST,
            "status": "partial",
            "error": error,
            "results": [],
            "workloads_declared": len(ALL_WORKLOADS),
            "workloads_with_validator_invoked": [],
        }
        profile = {"collected": False, "error": "benchmark did not complete"}
        write_json(report, json_path)
        write_csv(report, csv_path)
        write_human_report(report, profile, args.out_dir)
        print(
            f"FAIL: benchmark stopped before completion: {error['type']}",
            file=sys.stderr,
        )
        print(f"Partial results written to {json_path} and {csv_path}", file=sys.stderr)
        return 1
    report["status"] = "smoke_complete" if SMOKE_TEST else "complete"

    # Best-effort database profile under restricted search credentials (EXPLAIN
    # plans, table/index sizes, PostgreSQL settings). Skips gracefully without a
    # live database; results are pending CI PostgreSQL execution.
    profile = await collect_database_profile(args.out_dir)
    report["database_profile"] = profile

    write_json(report, json_path)
    write_csv(report, csv_path)
    write_human_report(report, profile, args.out_dir)

    print_summary(report)
    print(f"\nResults written to {json_path} and {csv_path}")

    # Fail closed: full runs enforce the p95 target; smoke runs enforce only
    # correctness/functional checks because they use scaled-down traffic.
    any_fail = any(
        (r["p95_below_300ms"] is False and not SMOKE_TEST)
        or (not SMOKE_TEST and r.get("acceptance_eligible") is not True)
        or r["error_count"] > 0
        or r["validation_failures"] > 0
        or r["validator_invoked"] is False
        for r in report["results"]
    )
    return 1 if any_fail else 0


def main() -> int:
    return asyncio.run(_amain())


if __name__ == "__main__":
    sys.exit(main())
