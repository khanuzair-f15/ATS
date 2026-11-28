"""Offline HTTP contract tests for the four public search API endpoints.

Tests use FastAPI's ASGI transport with mocked search repository dependencies.
No database or network is required. Validates request/response shapes against
docs/openapi.yaml, error schemas, rate limiting, and Retry-After headers.

Positive controls are included so exclusion tests cannot pass merely because
every job is invisible (deny-by-default policy with no approved sources).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from jobindex.api.app import create_local_search_app
from jobindex.api.rate_limit import DEFAULT_LIMITER, InMemoryRateLimiter, get_rate_limiter
from jobindex.db.publication_policy import PublicationPolicy
from jobindex.db.search import OccurrenceRow

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def local_search(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBINDEX_SEARCH_LIMITER_MODE", "local")


@pytest.fixture
def app() -> FastAPI:
    return create_local_search_app()


@pytest.fixture
async def async_client(app: FastAPI):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


@pytest.fixture
def mock_session():
    """Mock async search session."""
    from unittest.mock import AsyncMock

    session = AsyncMock()
    return session


@pytest.fixture
def approved_policy():
    return PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"}))


@pytest.fixture
def sample_job_row():
    from types import SimpleNamespace

    return SimpleNamespace(
        id=UUID("550e8400-e29b-41d4-a716-446655440000"),
        title="Senior Software Engineer",
        company="Acme Corp",
        company_normalized="acme corp",
        city_raw="Berlin",
        region_raw="Berlin",
        country_code="DE",
        location_raw="Berlin, Germany",
        remote_status="hybrid",
        employment_type="full_time",
        salary_min=Decimal("70000.00"),
        salary_max=Decimal("90000.00"),
        salary_currency="EUR",
        salary_period="year",
        salary_is_estimated=False,
        posted_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
        first_seen_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
        sort_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
        origin_source_id=uuid4(),
        is_canonical=True,
        status="open",
    )


@pytest.fixture
def sample_occurrence_row():
    from types import SimpleNamespace

    return SimpleNamespace(
        id=uuid4(),
        job_id=UUID("550e8400-e29b-41d4-a716-446655440000"),
        source_id=uuid4(),
        source_key="greenhouse-acme",
        platform_key="greenhouse",
        platform_display_name="Greenhouse",
        employer_display_name="Acme Corp",
        source_url="https://boards.greenhouse.io/acme/jobs/123",
        apply_url="https://boards.greenhouse.io/acme/jobs/123",
        apply_urls=["https://boards.greenhouse.io/acme/jobs/123"],
        title_as_posted="Sr. Software Engineer (Berlin)",
        location_as_posted="Berlin, Germany",
        first_seen_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
        last_seen_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
        is_live=True,
        url_valid=True,
    )


# ---------------------------------------------------------------------------
# Helper: override dependencies
# ---------------------------------------------------------------------------


def _override_search_session(app: FastAPI, session: Any) -> None:
    from jobindex.api.search_routes import _get_search_session

    async def _override() -> Any:
        yield session

    app.dependency_overrides[_get_search_session] = _override


def _override_policy(app: FastAPI, policy: PublicationPolicy) -> None:
    from jobindex.api.search_routes import default_policy

    app.dependency_overrides[default_policy] = lambda: policy


def _override_cursor_secret(app: FastAPI, secret: str = "test-secret") -> None:  # noqa: S107 - test-only secret
    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return secret

    app.dependency_overrides[get_search_settings] = lambda: _Settings()


def _clear_overrides(app: FastAPI) -> None:
    app.dependency_overrides.clear()
    DEFAULT_LIMITER.reset("search:anonymous")
    DEFAULT_LIMITER.reset("search:testclient")


# ---------------------------------------------------------------------------
# GET /v1/jobs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_jobs_empty_response(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """A valid query with no matches returns HTTP 200 with empty jobs array."""
    _override_search_session(app, mock_session)
    _override_policy(app, PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})))
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")


    async def mock_search(*args, **kwargs):
        from jobindex.db.search import SearchResult

        return SearchResult(jobs=[], next_cursor_payload=None, total_returned=0)

    monkeypatch.setattr(
        "jobindex.api.search_routes.search_canonical_jobs", mock_search
    )
    monkeypatch.setattr(
        "jobindex.api.search_routes.get_occurrences_for_jobs",
        lambda *a, **k: {},
    )

    try:
        resp = await async_client.get("/v1/jobs")
        assert resp.status_code == 200
        data = resp.json()
        assert data["jobs"] == []
        assert data["next_cursor"] is None
        assert data["page_size"] == 20
        assert data["total_returned"] == 0
        # Rate limit headers
        assert "X-RateLimit-Limit" in resp.headers
        assert "X-RateLimit-Remaining" in resp.headers
        assert "X-RateLimit-Reset" in resp.headers
    finally:
        _clear_overrides(app)


@pytest.mark.asyncio
async def test_jobs_nonempty_response(
    app: FastAPI,
    async_client: AsyncClient,
    mock_session: Any,
    sample_job_row: Any,
    sample_occurrence_row: Any,
    monkeypatch: pytest.MonkeyPatch,
):
    """A valid query with matches returns a populated JobPage."""
    _override_search_session(app, mock_session)
    _override_policy(app, PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})))
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")


    async def mock_search(*args, **kwargs):
        from jobindex.db.search import JobRow, SearchResult

        job_row = JobRow(
            id=sample_job_row.id,
            title=sample_job_row.title,
            company=sample_job_row.company,
            company_normalized=sample_job_row.company_normalized,
            city_raw=sample_job_row.city_raw,
            region_raw=sample_job_row.region_raw,
            country_code=sample_job_row.country_code,
            location_raw=sample_job_row.location_raw,
            remote_status=sample_job_row.remote_status,
            employment_type=sample_job_row.employment_type,
            salary_min=sample_job_row.salary_min,
            salary_max=sample_job_row.salary_max,
            salary_currency=sample_job_row.salary_currency,
            salary_period=sample_job_row.salary_period,
            salary_is_estimated=sample_job_row.salary_is_estimated,
            posted_at=sample_job_row.posted_at,
            first_seen_at=sample_job_row.first_seen_at,
            sort_at=sample_job_row.sort_at,
            origin_source_id=sample_job_row.origin_source_id,
            is_canonical=sample_job_row.is_canonical,
            status=sample_job_row.status,
        )
        return SearchResult(jobs=[job_row], next_cursor_payload=None, total_returned=1)

    async def mock_occurrences(*args, **kwargs):

        occ = OccurrenceRow(
            id=sample_occurrence_row.id,
            job_id=sample_occurrence_row.job_id,
            source_id=sample_occurrence_row.source_id,
            source_key=sample_occurrence_row.source_key,
            platform_key=sample_occurrence_row.platform_key,
            platform_display_name=sample_occurrence_row.platform_display_name,
            employer_display_name=sample_occurrence_row.employer_display_name,
            source_url=sample_occurrence_row.source_url,
            apply_url=sample_occurrence_row.apply_url,
            apply_urls=sample_occurrence_row.apply_urls,
            title_as_posted=sample_occurrence_row.title_as_posted,
            location_as_posted=sample_occurrence_row.location_as_posted,
            first_seen_at=sample_occurrence_row.first_seen_at,
            last_seen_at=sample_occurrence_row.last_seen_at,
            is_live=sample_occurrence_row.is_live,
            url_valid=True,
        )
        return {sample_occurrence_row.job_id: [occ]}

    monkeypatch.setattr(
        "jobindex.api.search_routes.search_canonical_jobs", mock_search
    )
    monkeypatch.setattr(
        "jobindex.api.search_routes.get_occurrences_for_jobs", mock_occurrences
    )

    try:
        resp = await async_client.get("/v1/jobs")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["jobs"]) == 1
        job = data["jobs"][0]
        assert job["id"] == str(sample_job_row.id)
        assert job["title"] == "Senior Software Engineer"
        assert job["company"] == "Acme Corp"
        assert job["status"] == "open"
        assert job["apply_url"] == "https://boards.greenhouse.io/acme/jobs/123"
        assert len(job["source_attribution"]) == 1
        attr = job["source_attribution"][0]
        assert attr["source_key"] == "greenhouse-acme"
        assert attr["is_active"] is True
        assert attr["apply_url"] == "https://boards.greenhouse.io/acme/jobs/123"
        assert attr["apply_urls"] == ["https://boards.greenhouse.io/acme/jobs/123"]
    finally:
        _clear_overrides(app)


@pytest.mark.asyncio
async def test_jobs_invalid_limit_rejected(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """Limit above 50 is rejected with 422, not silently clamped."""
    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    try:
        resp = await async_client.get("/v1/jobs?limit=51")
        assert resp.status_code == 422
        data = resp.json()
        assert data["error"] == "unprocessable"
        assert "request_id" in data
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_unknown_parameter_rejected(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """Unknown query parameters are rejected with 422."""
    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    try:
        resp = await async_client.get("/v1/jobs?unknown_param=foo")
        assert resp.status_code == 422
        data = resp.json()
        assert data["error"] == "unprocessable"
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_repeated_parameter_rejected(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """Repeated scalar parameters are rejected with 422."""
    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    try:
        resp = await async_client.get("/v1/jobs?q=foo&q=bar")
        assert resp.status_code == 422
        data = resp.json()
        assert data["error"] == "unprocessable"
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_salary_min_requires_currency_and_period(
    app: FastAPI, async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    """salary_min without salary_currency and salary_period is 422."""
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    try:
        resp = await async_client.get("/v1/jobs?salary_min=60000.00")
        assert resp.status_code == 422
        data = resp.json()
        assert data["error"] == "unprocessable"
    finally:
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_salary_precision_lossless(
    app: FastAPI,
    async_client: AsyncClient,
    mock_session: Any,
    sample_occurrence_row: Any,
    monkeypatch: pytest.MonkeyPatch,
):
    """Salary is serialized as a lossless decimal string."""
    _override_search_session(app, mock_session)
    _override_policy(app, PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})))
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")

    from jobindex.db.search import JobRow, SearchResult

    async def mock_search(*args, **kwargs):
        return SearchResult(
            jobs=[
                JobRow(
                    id=sample_occurrence_row.job_id,
                    title="Engineer",
                    company="Acme",
                    company_normalized="acme",
                    city_raw=None,
                    region_raw=None,
                    country_code=None,
                    location_raw=None,
                    remote_status="unknown",
                    employment_type="unknown",
                    salary_min=Decimal("70000.50"),
                    salary_max=Decimal("90000.50"),
                    salary_currency="EUR",
                    salary_period="year",
                    salary_is_estimated=False,
                    posted_at=None,
                    first_seen_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
                    sort_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
                    origin_source_id=uuid4(),
                    is_canonical=True,
                    status="open",
                )
            ],
            next_cursor_payload=None,
            total_returned=1,
        )

    async def mock_occurrences(*args, **kwargs):
        return {sample_occurrence_row.job_id: [sample_occurrence_row]}

    monkeypatch.setattr(
        "jobindex.api.search_routes.search_canonical_jobs", mock_search
    )
    monkeypatch.setattr(
        "jobindex.api.search_routes.get_occurrences_for_jobs", mock_occurrences
    )

    try:
        resp = await async_client.get(
            "/v1/jobs?salary_min=60000.00&salary_currency=EUR&salary_period=year"
        )
        assert resp.status_code == 200
        data = resp.json()
        job = data["jobs"][0]
        assert job["salary"]["min"] == "70000.50"
        assert job["salary"]["currency"] == "EUR"
        assert job["salary"]["period"] == "year"
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_malformed_cursor_400(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """A tampered cursor returns 400 Bad Request."""
    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    try:
        resp = await async_client.get("/v1/jobs?cursor=tampered-cursor")
        assert resp.status_code == 400
        data = resp.json()
        assert data["error"] == "bad_request"
        assert "request_id" in data
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_cursor_domain_isolation(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """A source cursor issued for /v1/sources is rejected on /v1/jobs."""
    from jobindex.api.search_cursor import DOMAIN_SOURCES, encode_cursor

    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    source_cursor = encode_cursor(
        secret="test-secret",
        domain=DOMAIN_SOURCES,
        filters={},
        sort="newest",
        sort_keys=["greenhouse-acme"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="",
    )
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    try:
        resp = await async_client.get(f"/v1/jobs?cursor={source_cursor}")
        assert resp.status_code == 400
        data = resp.json()
        assert data["error"] == "bad_request"
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


# ---------------------------------------------------------------------------
# GET /v1/jobs/{id}
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_job_detail_malformed_uuid_400(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """A malformed UUID path parameter returns 400 Bad Request."""
    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    try:
        resp = await async_client.get("/v1/jobs/not-a-uuid")
        assert resp.status_code == 400
        data = resp.json()
        assert data["error"] == "bad_request"
        assert "request_id" in data
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_job_detail_not_found_404(
    app: FastAPI,
    async_client: AsyncClient,
    mock_session: Any,
    monkeypatch: pytest.MonkeyPatch,
):
    """An unavailable job returns 404."""
    _override_search_session(app, mock_session)
    _override_policy(app, PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})))
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")


    async def mock_get_job(*args, **kwargs):
        return None

    monkeypatch.setattr("jobindex.api.search_routes.get_canonical_job", mock_get_job)

    try:
        resp = await async_client.get(
            f"/v1/jobs/{UUID('550e8400-e29b-41d4-a716-446655440000')}"
        )
        assert resp.status_code == 404
        data = resp.json()
        assert data["error"] == "not_found"
        assert "request_id" in data
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


# ---------------------------------------------------------------------------
# GET /v1/sources
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sources_empty_response(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """Deny-by-default returns empty sources list."""
    _override_search_session(app, mock_session)
    _override_policy(app, PublicationPolicy())
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")


    async def mock_list(*args, **kwargs):
        return [], False

    monkeypatch.setattr("jobindex.api.search_routes.list_approved_sources", mock_list)

    try:
        resp = await async_client.get("/v1/sources")
        assert resp.status_code == 200
        data = resp.json()
        assert data["sources"] == []
        assert data["next_cursor"] is None
        assert data["page_size"] == 20
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_sources_rejects_job_cursor(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """A job cursor issued for /v1/jobs is rejected on /v1/sources."""
    from jobindex.api.search_cursor import DOMAIN_JOBS, encode_cursor

    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    job_cursor = encode_cursor(
        secret="test-secret",
        domain=DOMAIN_JOBS,
        filters={"q": "engineer"},
        sort="newest",
        sort_keys=["2026-11-27T09:30:00Z", "550e8400-e29b-41d4-a716-446655440000"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="",
    )
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    try:
        resp = await async_client.get(f"/v1/sources?cursor={job_cursor}")
        assert resp.status_code == 400
        data = resp.json()
        assert data["error"] == "bad_request"
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


# ---------------------------------------------------------------------------
# GET /v1/coverage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_coverage_response(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """Coverage report has required contractual fields and deny-by-default state."""
    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")

    try:
        resp = await async_client.get("/v1/coverage")
        assert resp.status_code == 200
        data = resp.json()
        assert data["allowlist_state"] == "deny_by_default"
        assert data["required_ats_platforms"] == 58
        assert data["required_job_boards"] == 20
        assert data["required_total_platforms"] == 78
        assert "generated_at" in data
        assert "evidence_timestamp" in data
        assert "platforms_covered" in data
        assert "implemented_platforms" in data
        assert "tested_platforms" in data
        assert "live_verified_platforms" in data
        assert data["implemented_platforms"] == data["tested_platforms"] == 1
        assert data["live_verified_platforms"] == 1
        assert data["live_verified_tenants"] == 2
        assert data["platforms_covered"] == 0
        assert data["evidence_timestamp"].startswith("2026-11-28")
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rate_limit_headers_present(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """Every search response includes X-RateLimit-* headers."""
    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    try:
        resp = await async_client.get("/v1/coverage")
        assert resp.status_code == 200
        assert resp.headers["X-RateLimit-Limit"] == "60"
        assert "X-RateLimit-Remaining" in resp.headers
        assert "X-RateLimit-Reset" in resp.headers
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_rate_limit_429_with_retry_after(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """Rate limit exceeded returns 429 with Retry-After."""
    # Use a limiter with limit=1 to quickly exceed
    limiter = InMemoryRateLimiter(limit=1, window_seconds=60)

    def _override_rate_limit():
        return limiter

    app.dependency_overrides[
        get_rate_limiter
    ] = _override_rate_limit
    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")

    # Exhaust the limit
    await async_client.get("/v1/coverage")
    resp = await async_client.get("/v1/coverage")
    assert resp.status_code == 429
    data = resp.json()
    assert data["error"] == "too_many_requests"
    assert "Retry-After" in resp.headers
    assert "request_id" in data

    app.dependency_overrides.clear()
    monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


# ---------------------------------------------------------------------------
# Error schema validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_error_schema_has_request_id(
    app: FastAPI, async_client: AsyncClient, mock_session: Any, monkeypatch: pytest.MonkeyPatch
):
    """All error responses include a request_id."""
    _override_search_session(app, mock_session)
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    try:
        resp = await async_client.get("/v1/jobs?limit=999")
        assert resp.status_code == 422
        data = resp.json()
        assert set(data.keys()) == {"error", "message", "request_id"}
        assert data["error"] == "unprocessable"
        UUID(data["request_id"])
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


# ---------------------------------------------------------------------------
# Search DB unavailable (503)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_db_unavailable_503(
    app: FastAPI, async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    """Missing search DB config returns 503 Service Unavailable."""
    # Don't set JOBINDEX_SEARCH_DATABASE_URL -> search path fails closed
    monkeypatch.delenv("JOBINDEX_SEARCH_DATABASE_URL", raising=False)
    try:
        resp = await async_client.get("/v1/jobs")
        assert resp.status_code == 503
        data = resp.json()
        assert data["error"] == "service_unavailable"
        assert "request_id" in data
    finally:
        _clear_overrides(app)


# ---------------------------------------------------------------------------
# Existing operational endpoints still work
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_healthz_still_works(app: FastAPI, async_client: AsyncClient):
    """Existing /healthz endpoint is unaffected by search routes."""
    resp = await async_client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.parametrize("deployed", [None, "production", "preview"])
async def test_search_limiter_fails_closed(app, async_client, monkeypatch, deployed):
    if deployed:
        monkeypatch.setenv("VERCEL_ENV", deployed)
    else:
        monkeypatch.delenv("JOBINDEX_SEARCH_LIMITER_MODE")
    for path in ("/v1/jobs", f"/v1/jobs/{uuid4()}", "/v1/sources", "/v1/coverage"):
        resp = await async_client.get(path)
        assert resp.status_code == 503
        assert UUID(resp.json()["request_id"])
        assert int(resp.headers["Retry-After"]) > 0
    assert (await async_client.get("/healthz")).status_code == 200


@pytest.mark.parametrize("known", [True, False])
async def test_detail_partial_fields_and_history(
    app, async_client, mock_session, monkeypatch, sample_job_row, sample_occurrence_row, known,
):
    from copy import copy
    from unittest.mock import AsyncMock

    _override_search_session(app, mock_session)
    sample_job_row.salary_min = None
    sample_job_row.salary_max = Decimal("9999999999.99") if known else None
    sample_job_row.salary_currency = "USD" if known else None
    sample_job_row.region_raw = None
    history = copy(sample_occurrence_row)
    history.is_live = False
    monkeypatch.setattr("jobindex.api.search_routes.get_canonical_job",
                        AsyncMock(return_value=sample_job_row))
    occurrences = {sample_job_row.id: [history, sample_occurrence_row]}
    monkeypatch.setattr("jobindex.api.search_routes.get_occurrences_for_jobs",
                        AsyncMock(return_value=occurrences))
    response = await async_client.get(f"/v1/jobs/{sample_job_row.id}")
    assert response.status_code == 200
    data = response.json()
    assert data["salary"] == ({"min": None, "max": "9999999999.99", "currency": "USD",
                               "period": "year", "is_estimated": False} if known else None)
    assert "region" not in data["location"]
    assert data["occurrences"][0]["apply_url"] is None
    assert data["occurrences"][0]["apply_urls"] == []
    assert data["apply_url"] == sample_occurrence_row.apply_url


def test_public_source_key_segment_encoding():
    from jobindex.db.search import source_key_for

    assert len({source_key_for("a-b", "c"), source_key_for("a", "b-c"),
                source_key_for("a%2Db", "c")}) == 3

async def test_directory_published_source(app, async_client, mock_session, monkeypatch):
    from unittest.mock import AsyncMock

    from jobindex.db.search import SourceRow

    _override_search_session(app, mock_session)
    board = "https://boards.greenhouse.io/acme"
    link = board + "/jobs/123"
    source = SourceRow("greenhouse-acme", "greenhouse", "Greenhouse", None, board, link)
    monkeypatch.setattr("jobindex.api.search_routes.list_approved_sources",
                        AsyncMock(return_value=([source], False)))
    response = await async_client.get("/v1/sources")
    assert response.status_code == 200
    row, = response.json()["sources"]
    assert row["original_source_url"] == board
    assert row["primary_apply_url"] == link
    assert "live_occurrence_count" not in row


async def test_operational_routes_without_search_config(app, async_client, monkeypatch):
    from jobindex.api.app import get_db_probe
    from jobindex.settings import get_search_settings

    monkeypatch.delenv("JOBINDEX_SEARCH_DATABASE_URL", raising=False)
    monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "local-test-only")
    get_search_settings.cache_clear()
    async def probe():
        return None
    app.dependency_overrides[get_db_probe] = lambda: probe
    try:
        assert (await async_client.get("/readyz")).json()["status"] == "ready"
        for method, path in (("POST", "/api/extract"), ("GET", "/api/monitoring/summary"),
                             ("GET", "/api/monitoring/platforms"),
                             ("GET", "/api/monitoring/sources"),
                             ("GET", "/api/diagnostics/runtime")):
            denial = await async_client.request(method, path)
            assert denial.status_code == 401
            assert set(denial.json()) == {"detail"}
        invalid = await async_client.post("/api/maintenance/strategy/bad/preview",
                                          headers={"Authorization": "Bearer local-test-only"})
        assert invalid.status_code == 422
        assert isinstance(invalid.json()["detail"], list)
        assert (await async_client.get("/v1/coverage")).status_code == 503
    finally:
        get_search_settings.cache_clear()


async def test_internal_search_error_has_safe_contract(
    app, async_client, mock_session, monkeypatch,
):
    from unittest.mock import AsyncMock

    _override_search_session(app, mock_session)
    monkeypatch.setattr("jobindex.api.search_routes.published_platform_count",
                        AsyncMock(side_effect=RuntimeError("private sentinel")))
    response = await async_client.get("/v1/coverage")
    assert response.status_code == 500
    assert response.json()["error"] == "server_error"
    assert UUID(response.json()["request_id"])
    assert "private sentinel" not in response.text


async def test_deployment_entrypoint_rejects_local_opt_in(monkeypatch):
    from jobindex.api.app import app as hosted_app

    # Also test projects with system environment variable exposure disabled.
    for key in ("VERCEL", "VERCEL_ENV", "VERCEL_URL", "VERCEL_TARGET_ENV", "NODE_ENV"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("JOBINDEX_SEARCH_LIMITER_MODE", "local")
    async with AsyncClient(transport=ASGITransport(app=hosted_app), base_url="http://test") as c:
        for path in ("/v1/jobs", f"/v1/jobs/{uuid4()}", "/v1/sources", "/v1/coverage"):
            response = await c.get(path)
            assert response.status_code == 503
            assert response.json()["message"] == "Shared search rate limiter unavailable."
        assert (await c.get("/healthz")).status_code == 200
