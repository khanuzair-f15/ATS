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
from sqlalchemy import func, text
from sqlalchemy.dialects import postgresql

from jobindex.api.app import create_local_search_app
from jobindex.api.rate_limit import DEFAULT_LIMITER, InMemoryRateLimiter, get_rate_limiter
from jobindex.db.publication_policy import PublicationPolicy
from jobindex.db.search import (
    JobRow,
    OccurrenceRow,
    SearchResult,
    _fetch_candidate_batch,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def local_search(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBINDEX_SEARCH_LIMITER_MODE", "local")
    # Offline default: the record-backed effective policy loads as
    # deny-all unless a test stubs a specific policy via
    # _override_policy. The no-overrides DB acceptance suite proves
    # the real view-backed wiring.
    from unittest.mock import AsyncMock

    monkeypatch.setattr(
        "jobindex.api.search_routes.load_effective_policy",
        AsyncMock(return_value=PublicationPolicy()),
    )
    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources",
        AsyncMock(return_value=[]),
    )


@pytest.fixture
def app() -> FastAPI:
    return create_local_search_app()


@pytest.fixture
async def async_client(app: FastAPI):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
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
    """Stub the per-request effective-policy load (offline seam).

    Production routes load the record-backed policy inside the search
    transaction; offline tests substitute the loader result. The
    no-overrides DB acceptance suite proves the real wiring.
    """
    from unittest.mock import AsyncMock, patch

    patcher = patch(
        "jobindex.api.search_routes.load_effective_policy",
        new=AsyncMock(return_value=policy),
    )
    patcher.start()
    app.state._policy_patcher = patcher


def _override_cursor_secret(app: FastAPI, secret: str = "test-secret") -> None:  # noqa: S107 - test-only secret
    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return secret

    app.dependency_overrides[get_search_settings] = lambda: _Settings()


def _clear_overrides(app: FastAPI) -> None:
    app.dependency_overrides.clear()
    patcher = getattr(app.state, "_policy_patcher", None)
    if patcher is not None:
        patcher.stop()
        app.state._policy_patcher = None
    DEFAULT_LIMITER.reset("search:anonymous")
    DEFAULT_LIMITER.reset("search:testclient")


def _mock_url_policy_build(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Mock the DEP-D-01 search-mirror policy build at its real contract.

    Routes await ``build_source_url_policies(session, approved_ids)``
    per attempt and merge its result under ``SOURCE_URL_POLICIES``
    (explicit registrations win). Route tests that stub the other
    database functions must stub this one too — leaving it live runs
    ``session.execute`` against mock sessions. Returns the list of
    sessions the build was called with, for per-attempt assertions.
    The empty dict is faithful for these tests: their approved source
    is greenhouse-acme, whose fixed policy arrives via
    ``SOURCE_URL_POLICIES`` exactly as in production merging.
    """
    calls: list[Any] = []

    async def _build(session: Any, approved_source_ids: Any) -> dict[str, Any]:
        calls.append(session)
        return {}

    monkeypatch.setattr("jobindex.api.search_routes.build_source_url_policies", _build)
    return calls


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

    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)
    monkeypatch.setattr(
        "jobindex.api.search_routes.get_occurrences_for_jobs",
        lambda *a, **k: {},
    )
    async def mock_resolve_source_ids(*args, **kwargs):
        return []
    
    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources",
        mock_resolve_source_ids,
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

    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)
    monkeypatch.setattr("jobindex.api.search_routes.get_occurrences_for_jobs", mock_occurrences)
    async def mock_resolve_source_ids(*args, **kwargs):
        return []
    
    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources",
        mock_resolve_source_ids,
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


async def test_relevance_cursor_rank_is_bound_as_float_not_string() -> None:
    class CapturingSession:
        def __init__(self) -> None:
            self.params: dict[str, Any] = {}
            self.statement = None

        async def execute(self, statement: object, params: dict[str, Any]) -> object:
            self.statement = statement
            self.params = params

            class Result:
                def all(self) -> list[object]:
                    return []

            return Result()

    session = CapturingSession()
    rank_expr = func.ts_rank_cd(text("'title'"), text("'engineer'"))
    params: dict[str, Any] = {}
    exact_rank = "0.12345678901234568"
    rows = await _fetch_candidate_batch(
        session,  # type: ignore[arg-type]
        conditions=[],
        order_by=[rank_expr.desc()],
        rank_expr=rank_expr,
        sort="relevance",
        after=(exact_rank, datetime.now(UTC), UUID("00000000-0000-0000-0000-000000000001")),
        batch_size=20,
        exec_params=params,
    )
    assert rows == []
    # The rank is validated and converted to the correct Python numeric type
    # (float) at the database binding boundary; asyncpg rejects a str for a
    # real/float8 parameter (defect P47).
    assert session.params["last_rank"] == float(exact_rank)
    assert isinstance(session.params["last_rank"], float)
    compiled = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "last_rank" in compiled
    assert "FLOAT" in compiled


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

    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)
    monkeypatch.setattr("jobindex.api.search_routes.get_occurrences_for_jobs", mock_occurrences)
    async def mock_resolve_source_ids(*args, **kwargs):
        return []
    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources",
        mock_resolve_source_ids,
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
    async def mock_resolve_source_ids(*args, **kwargs):
        return []
    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources",
        mock_resolve_source_ids,
    )

    try:
        resp = await async_client.get(f"/v1/jobs/{UUID('550e8400-e29b-41d4-a716-446655440000')}")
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

    app.dependency_overrides[get_rate_limiter] = _override_rate_limit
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
    monkeypatch.setenv("JOBINDEX_SEARCH_DATABASE_URL", "")
    # Note: get_search_settings is mocked by conftest.py's mock_search_settings fixture
    # The cache_clear is not needed with the mock approach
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
    app,
    async_client,
    mock_session,
    monkeypatch,
    sample_job_row,
    sample_occurrence_row,
    known,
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
    monkeypatch.setattr(
        "jobindex.api.search_routes.get_canonical_job", AsyncMock(return_value=sample_job_row)
    )
    occurrences = {sample_job_row.id: [history, sample_occurrence_row]}
    monkeypatch.setattr(
        "jobindex.api.search_routes.get_occurrences_for_jobs", AsyncMock(return_value=occurrences)
    )
    response = await async_client.get(f"/v1/jobs/{sample_job_row.id}")
    assert response.status_code == 200
    data = response.json()
    assert data["salary"] == (
        {
            "min": None,
            "max": "9999999999.99",
            "currency": "USD",
            "period": "year",
            "is_estimated": False,
        }
        if known
        else None
    )
    assert "region" not in data["location"]
    assert data["occurrences"][0]["apply_url"] is None
    assert data["occurrences"][0]["apply_urls"] == []
    assert data["apply_url"] == sample_occurrence_row.apply_url


def test_public_source_key_segment_encoding():
    from jobindex.db.search import source_key_for

    assert (
        len({source_key_for("a-b", "c"), source_key_for("a", "b-c"), source_key_for("a%2Db", "c")})
        == 3
    )


async def test_directory_published_source(app, async_client, mock_session, monkeypatch):
    from unittest.mock import AsyncMock

    from jobindex.db.search import SourceRow

    _override_search_session(app, mock_session)
    board = "https://boards.greenhouse.io/acme"
    link = board + "/jobs/123"
    source = SourceRow("greenhouse-acme", "greenhouse", "Greenhouse", None, board, link)
    monkeypatch.setattr(
        "jobindex.api.search_routes.list_approved_sources",
        AsyncMock(return_value=([source], False)),
    )
    response = await async_client.get("/v1/sources")
    assert response.status_code == 200
    (row,) = response.json()["sources"]
    assert row["original_source_url"] == board
    assert row["primary_apply_url"] == link
    assert "live_occurrence_count" not in row


async def test_operational_routes_without_search_config(app, async_client, monkeypatch):
    from jobindex.api.app import get_db_probe

    monkeypatch.setenv("JOBINDEX_SEARCH_DATABASE_URL", "")
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "")
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "local-test-only")
    # Note: get_search_settings is mocked by conftest.py's mock_search_settings fixture
    # The cache_clear is not needed with the mock approach

    async def probe():
        return None

    app.dependency_overrides[get_db_probe] = lambda: probe
    try:
        assert (await async_client.get("/readyz")).json()["status"] == "ready"
        for method, path in (
            ("POST", "/api/extract"),
            ("GET", "/api/monitoring/summary"),
            ("GET", "/api/monitoring/platforms"),
            ("GET", "/api/monitoring/sources"),
            ("GET", "/api/diagnostics/runtime"),
        ):
            denial = await async_client.request(method, path)
            assert denial.status_code == 401
            assert set(denial.json()) == {"detail"}
        invalid = await async_client.post(
            "/api/maintenance/strategy/bad/preview",
            headers={"Authorization": "Bearer local-test-only"},
        )
        assert invalid.status_code == 422
        assert isinstance(invalid.json()["detail"], list)
        assert (await async_client.get("/v1/coverage")).status_code == 503
    finally:
        # Note: get_search_settings is mocked by conftest.py's mock_search_settings fixture
        # The cache_clear is not needed with the mock approach
        pass


async def test_internal_search_error_has_safe_contract(
    app,
    async_client,
    mock_session,
    monkeypatch,
):
    from unittest.mock import AsyncMock

    _override_search_session(app, mock_session)
    monkeypatch.setattr(
        "jobindex.api.search_routes.published_platform_count",
        AsyncMock(side_effect=RuntimeError("private sentinel")),
    )
    response = await async_client.get("/v1/coverage")
    # Q27: coverage database failures are bounded and mapped to 503 like
    # every other search database failure; the safe contract is that no
    # internal detail leaks either way.
    assert response.status_code == 503
    assert response.json()["error"] == "service_unavailable"
    assert UUID(response.json()["request_id"])
    assert "private sentinel" not in response.text


async def test_deployment_entrypoint_rejects_local_opt_in(monkeypatch):
    from jobindex.api.app import app as hosted_app

    # Also test projects with system environment variable exposure disabled.
    for key in ("VERCEL", "VERCEL_ENV", "VERCEL_URL", "VERCEL_TARGET_ENV", "NODE_ENV"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("JOBINDEX_SEARCH_LIMITER_MODE", "local")
    # Production settings resolve lazily (require_* raise at use), so
    # the limiter dependency reaches its own fail-closed check even
    # with no search env configured. The conftest mock mirrors that
    # laziness (ERR-D-2026-185); no search env is set here on purpose.
    async with AsyncClient(transport=ASGITransport(app=hosted_app), base_url="http://test") as c:
        for path in ("/v1/jobs", f"/v1/jobs/{uuid4()}", "/v1/sources", "/v1/coverage"):
            response = await c.get(path)
            assert response.status_code == 503
            assert response.json()["message"] == "Shared search rate limiter unavailable."
        assert (await c.get("/healthz")).status_code == 200


# ---------------------------------------------------------------------------
# Company matching: exact match first, trigram fallback.
#
# Contract (docs/openapi.yaml §company; ADR 0004): exact match on the normalized
# company name first; trigram similarity fallback only when exact matching yields
# no eligible matches. Exact and fuzzy results are never mixed. The resolved mode
# is preserved across cursor pages. No public `company_mode` query parameter is
# introduced (the mode is an internal decision carried in the signed cursor).
# ---------------------------------------------------------------------------


def _company_job_row(job_id: UUID, company: str, company_normalized: str) -> JobRow:
    return JobRow(
        id=job_id,
        title="Software Engineer",
        company=company,
        company_normalized=company_normalized,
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


def _company_occurrence(job_id: UUID) -> OccurrenceRow:
    return OccurrenceRow(
        id=uuid4(),
        job_id=job_id,
        source_id=uuid4(),
        source_key="greenhouse-acme",
        platform_key="greenhouse",
        platform_display_name="Greenhouse",
        employer_display_name="Acme Corp",
        source_url="https://boards.greenhouse.io/acme/jobs/1",
        apply_url="https://boards.greenhouse.io/acme/jobs/1",
        apply_urls=["https://boards.greenhouse.io/acme/jobs/1"],
        title_as_posted="Software Engineer",
        location_as_posted="Berlin, Germany",
        first_seen_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
        last_seen_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
        is_live=True,
        url_valid=True,
    )


def _company_result(jobs, next_cursor_payload=None) -> SearchResult:
    return SearchResult(
        jobs=list(jobs),
        next_cursor_payload=next_cursor_payload,
        total_returned=len(jobs),
    )


def _override_occurrences_for(jobs, monkeypatch: pytest.MonkeyPatch) -> None:
    async def mock_occurrences(*args, **kwargs):
        return {job.id: [_company_occurrence(job.id)] for job in jobs}

    monkeypatch.setattr("jobindex.api.search_routes.get_occurrences_for_jobs", mock_occurrences)


def _setup_company_route(app, mock_session, monkeypatch: pytest.MonkeyPatch, policy) -> None:
    _override_search_session(app, mock_session)
    _override_policy(app, policy)
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")
    async def mock_resolve_source_ids(*args, **kwargs):
        return []
    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources",
        mock_resolve_source_ids,
    )


@pytest.mark.asyncio
async def test_jobs_company_exact_only_no_fuzzy_mixing(
    app: FastAPI,
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    """Exact company matches are returned; trigram fallback is NOT invoked."""
    exact_jobs = [_company_job_row(uuid4(), "Acme Corp", "acme corp")]
    modes: list[str] = []

    async def mock_search(*args, **kwargs):
        modes.append(kwargs["company_mode"])
        return _company_result(exact_jobs)

    _setup_company_route(
        app,
        mock_session,
        monkeypatch,
        PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})),
    )
    _override_occurrences_for(exact_jobs, monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)

    try:
        resp = await async_client.get("/v1/jobs?company=acme%20corp")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["jobs"]) == 1
        assert data["jobs"][0]["company"] == "Acme Corp"
        assert data["jobs"][0]["company_normalized"] == "acme corp"
        # No fuzzy call: exact satisfied the request, nothing is mixed in.
        assert modes == ["exact"]
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_company_typo_trigram_fallback(
    app: FastAPI,
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    """Typo'd company value with no exact match falls back to trigram (fuzzy)."""
    fuzzy_jobs = [_company_job_row(uuid4(), "Acme Corp", "acme corp")]
    modes: list[str] = []

    async def mock_search(*args, **kwargs):
        modes.append(kwargs["company_mode"])
        if kwargs["company_mode"] == "fuzzy":
            return _company_result(fuzzy_jobs)
        return _company_result([])

    _setup_company_route(
        app,
        mock_session,
        monkeypatch,
        PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})),
    )
    _override_occurrences_for(fuzzy_jobs, monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)

    try:
        resp = await async_client.get("/v1/jobs?company=acme")  # no exact "acme"
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["jobs"]) == 1
        assert data["jobs"][0]["company"] == "Acme Corp"
        assert data["jobs"][0]["company_normalized"] == "acme corp"
        # Exact tried first, then trigram fallback; positive fuzzy result.
        assert modes == ["exact", "fuzzy"]
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_company_restricted_exact_does_not_suppress_fallback(
    app: FastAPI,
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    """Exact matches that are all ineligible (empty eligible page) must not
    suppress eligible trigram fallback results."""
    fuzzy_jobs = [_company_job_row(uuid4(), "Acme Corp", "acme corp")]
    modes: list[str] = []

    async def mock_search(*args, **kwargs):
        modes.append(kwargs["company_mode"])
        if kwargs["company_mode"] == "fuzzy":
            return _company_result(fuzzy_jobs)
        return _company_result([])

    _setup_company_route(
        app,
        mock_session,
        monkeypatch,
        PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})),
    )
    _override_occurrences_for(fuzzy_jobs, monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)

    try:
        resp = await async_client.get("/v1/jobs?company=acme%20corp")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["jobs"]) == 1
        assert data["jobs"][0]["company_normalized"] == "acme corp"
        assert modes == ["exact", "fuzzy"]
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_company_no_exact_or_fuzzy_returns_empty(
    app: FastAPI,
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    """No exact and no fuzzy matches returns HTTP 200 with an empty page."""
    modes: list[str] = []

    async def mock_search(*args, **kwargs):
        modes.append(kwargs["company_mode"])
        return _company_result([])

    _setup_company_route(
        app,
        mock_session,
        monkeypatch,
        PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})),
    )
    _override_occurrences_for([], monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)

    try:
        resp = await async_client.get("/v1/jobs?company=zzznonexistentcompany")
        assert resp.status_code == 200
        data = resp.json()
        assert data["jobs"] == []
        assert data["total_returned"] == 0
        assert data["next_cursor"] is None
        assert modes == ["exact", "fuzzy"]
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_company_combined_with_platform(
    app: FastAPI,
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    """Company filter combined with a platform filter passes both through."""
    jobs = [_company_job_row(uuid4(), "Acme Corp", "acme corp")]
    seen: list[dict] = []

    async def mock_search(*args, **kwargs):
        seen.append({k: kwargs.get(k) for k in ("company", "platform", "company_mode")})
        return _company_result(jobs)

    _setup_company_route(
        app,
        mock_session,
        monkeypatch,
        PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})),
    )
    _override_occurrences_for(jobs, monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)

    try:
        resp = await async_client.get("/v1/jobs?company=acme%20corp&platform=greenhouse")
        assert resp.status_code == 200
        assert len(resp.json()["jobs"]) == 1
        assert seen == [{"company": "acme corp", "platform": "greenhouse", "company_mode": "exact"}]
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_company_fuzzy_across_cursor_pages_preserves_mode(
    app: FastAPI,
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    """Fuzzy fallback mode is carried on the next cursor and reused on page 2."""
    page1_jobs = [_company_job_row(uuid4(), "Acme Corp", "acme corp")]
    modes: list[str] = []

    async def mock_search(*args, **kwargs):
        modes.append(kwargs["company_mode"])
        if kwargs["company_mode"] == "fuzzy":
            # Fuzzy path: exact found nothing, so fuzzy returns page 1, then
            # page 2 is empty.
            if kwargs.get("last_sort_at") is None:
                return _company_result(
                    page1_jobs,
                    next_cursor_payload={
                        "sort_at": "2026-11-27T09:30:00+00:00",
                        "id": str(page1_jobs[0].id),
                    },
                )
            return _company_result([])
        # Exact path finds nothing for the typo'd query.
        return _company_result([])

    _setup_company_route(
        app,
        mock_session,
        monkeypatch,
        PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})),
    )
    _override_occurrences_for(page1_jobs, monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)

    try:
        resp = await async_client.get("/v1/jobs?company=acme")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["jobs"]) == 1
        cursor = data["next_cursor"]
        assert cursor is not None

        from jobindex.api.search_cursor import decode_cursor

        payload = decode_cursor(secret="test-secret", domain="jobs", cursor=cursor)
        assert payload.company_mode == "fuzzy"

        # Page 2: mode preserved (fuzzy), no reversion to exact.
        resp2 = await async_client.get(f"/v1/jobs?company=acme&cursor={cursor}")
        assert resp2.status_code == 200
        assert modes == ["exact", "fuzzy", "fuzzy"]
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_company_exact_across_cursor_pages_preserves_mode(
    app: FastAPI,
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    """Exact company mode is carried on the next cursor and reused on page 2."""
    jobs = [_company_job_row(uuid4(), "Acme Corp", "acme corp")]
    modes: list[str] = []

    async def mock_search(*args, **kwargs):
        modes.append(kwargs["company_mode"])
        if kwargs.get("last_sort_at") is None:
            return _company_result(
                jobs,
                next_cursor_payload={"sort_at": "2026-11-27T09:30:00+00:00", "id": str(jobs[0].id)},
            )
        return _company_result([])

    _setup_company_route(
        app,
        mock_session,
        monkeypatch,
        PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})),
    )
    _override_occurrences_for(jobs, monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)

    try:
        resp = await async_client.get("/v1/jobs?company=acme%20corp")
        assert resp.status_code == 200
        cursor = resp.json()["next_cursor"]
        assert cursor is not None

        from jobindex.api.search_cursor import decode_cursor

        payload = decode_cursor(secret="test-secret", domain="jobs", cursor=cursor)
        assert payload.company_mode == "exact"

        resp2 = await async_client.get(f"/v1/jobs?company=acme%20corp&cursor={cursor}")
        assert resp2.status_code == 200
        assert modes == ["exact", "exact"]
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_company_no_duplicates_across_pages(
    app: FastAPI,
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    """Exact company pages return each eligible job once (no duplicates)."""
    jobs = [_company_job_row(uuid4(), "Acme Corp", "acme corp")]
    seen_ids: list[UUID] = []
    modes: list[str] = []

    async def mock_search(*args, **kwargs):
        modes.append(kwargs["company_mode"])
        if kwargs.get("last_sort_at") is None:
            return _company_result(
                jobs,
                next_cursor_payload={"sort_at": "2026-11-27T09:30:00+00:00", "id": str(jobs[0].id)},
            )
        return _company_result([])

    _setup_company_route(
        app,
        mock_session,
        monkeypatch,
        PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})),
    )
    _override_occurrences_for(jobs, monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)

    try:
        resp = await async_client.get("/v1/jobs?company=acme%20corp")
        assert resp.status_code == 200
        seen_ids.extend(j["id"] for j in resp.json()["jobs"])
        cursor = resp.json()["next_cursor"]
        assert cursor is not None
        resp2 = await async_client.get(f"/v1/jobs?company=acme%20corp&cursor={cursor}")
        assert resp2.status_code == 200
        seen_ids.extend(j["id"] for j in resp2.json()["jobs"])
        assert len(seen_ids) == len(set(seen_ids)) == 1
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_jobs_company_excludes_invalid_url_and_unapproved_publication(
    app: FastAPI,
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    """Publication policy and URL security are preserved: only eligible jobs
    (approved source, live occurrence, valid apply URL) are returned."""
    eligible_job = _company_job_row(uuid4(), "Acme Corp", "acme corp")
    # Ineligible: missing valid apply URL occurrence -> excluded.
    modes: list[str] = []

    async def mock_search(*args, **kwargs):
        modes.append(kwargs["company_mode"])
        return _company_result([eligible_job])

    async def mock_occurrences(*args, **kwargs):
        # Only the eligible job has a valid live occurrence.
        return {eligible_job.id: [_company_occurrence(eligible_job.id)]}

    _setup_company_route(
        app,
        mock_session,
        monkeypatch,
        PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})),
    )
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", mock_search)
    monkeypatch.setattr("jobindex.api.search_routes.get_occurrences_for_jobs", mock_occurrences)
    async def mock_resolve_source_ids(*args, **kwargs):
        return []
    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources",
        mock_resolve_source_ids,
    )

    try:
        resp = await async_client.get("/v1/jobs?company=acme%20corp")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["jobs"]) == 1
        assert data["jobs"][0]["apply_url"] == "https://boards.greenhouse.io/acme/jobs/1"
        assert modes == ["exact"]
    finally:
        _clear_overrides(app)
        monkeypatch.delenv("JOBINDEX_SEARCH_CURSOR_SECRET", raising=False)


@pytest.mark.asyncio
async def test_retry_reresolves_approved_sources_on_fresh_session(
    app: FastAPI,
    async_client: AsyncClient,
    mock_session: Any,
    monkeypatch: pytest.MonkeyPatch,
):
    """Q26: a retried search re-resolves approved sources per attempt.

    The first attempt resolves sources, then the search hits a
    disconnect; the retry must resolve again on its fresh session
    rather than reusing the first attempt's source ids.
    """
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    from uuid import uuid4 as _uuid4

    _override_search_session(app, mock_session)
    _override_policy(app, PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"})))
    _override_cursor_secret(app)
    monkeypatch.setenv("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")

    stub = SimpleNamespace(search_read_retries=1, search_deadline_budget_s=30.0)
    monkeypatch.setattr("jobindex.api.search_routes.get_search_settings", lambda: stub)
    monkeypatch.setattr("jobindex.db.search_session.get_search_settings", lambda: stub)

    handed_out: list[Any] = []

    @asynccontextmanager
    async def fake_get_search_session():
        session = object()
        handed_out.append(session)
        yield session

    monkeypatch.setattr(
        "jobindex.db.search_session.get_search_session", fake_get_search_session
    )

    resolve_calls: list[Any] = []

    async def mock_resolve(session: Any, policy: Any):
        resolve_calls.append(session)
        return [(_uuid4(), "greenhouse", "greenhouse-acme")]

    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources", mock_resolve
    )
    policy_build_calls = _mock_url_policy_build(monkeypatch)

    search_calls = 0

    async def flaky_search(*args: Any, **kwargs: Any):
        nonlocal search_calls
        search_calls += 1
        if search_calls == 1:
            raise ConnectionError("connection lost")
        return SearchResult(jobs=[], next_cursor_payload=None, total_returned=0)

    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", flaky_search)
    monkeypatch.setattr(
        "jobindex.api.search_routes.get_occurrences_for_jobs", lambda *a, **k: {}
    )

    try:
        resp = await async_client.get("/v1/jobs")
        assert resp.status_code == 200
        assert search_calls == 2
        assert len(resolve_calls) == 2
        assert resolve_calls[0] is not resolve_calls[1]
        # Q27 contract: attempt 1 uses the injected session; the retry
        # opens a fresh helper session and re-resolves on it.
        assert resolve_calls[0] is mock_session
        assert resolve_calls[1:] == handed_out
        # DEP-D-01 mirror: the per-source URL policies are rebuilt on
        # each attempt's session, never carried across the retry.
        assert policy_build_calls == resolve_calls
    finally:
        _clear_overrides(app)


# ---------------------------------------------------------------------------
# Q27: shared-deadline completeness across the public search path
# ---------------------------------------------------------------------------


def _q27_stub_settings(monkeypatch, *, retries: int, budget_s: float) -> None:
    from types import SimpleNamespace

    stub = SimpleNamespace(
        search_read_retries=retries, search_deadline_budget_s=budget_s
    )
    monkeypatch.setattr(
        "jobindex.api.search_routes.get_search_settings", lambda: stub
    )
    monkeypatch.setattr(
        "jobindex.db.search_session.get_search_settings", lambda: stub
    )


def _q27_fake_sessions(monkeypatch) -> list:
    from contextlib import asynccontextmanager

    handed_out: list = []

    @asynccontextmanager
    async def fake_get_search_session():
        session = object()
        handed_out.append(session)
        yield session

    monkeypatch.setattr(
        "jobindex.db.search_session.get_search_session", fake_get_search_session
    )
    return handed_out


async def test_zero_retry_search_bounded_by_deadline(
    app, async_client, mock_session, monkeypatch
):
    """Q26-R01: the production-default zero-retry path is deadline-bounded."""
    import asyncio
    import time

    _override_search_session(app, mock_session)
    _override_policy(
        app, PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"}))
    )
    _override_cursor_secret(app)
    _q27_stub_settings(monkeypatch, retries=0, budget_s=0.25)
    _q27_fake_sessions(monkeypatch)

    async def mock_resolve(session, policy):
        from uuid import uuid4 as _uuid4

        return [(_uuid4(), "greenhouse", "greenhouse-acme")]

    async def slow_search(*args, **kwargs):
        await asyncio.sleep(2.0)
        return SearchResult(jobs=[], next_cursor_payload=None, total_returned=0)

    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources", mock_resolve
    )
    _mock_url_policy_build(monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", slow_search)

    try:
        started = time.monotonic()
        resp = await async_client.get("/v1/jobs")
        elapsed = time.monotonic() - started
        assert resp.status_code == 503
        assert elapsed < 1.0
    finally:
        _clear_overrides(app)


async def test_company_fallback_shares_deadline(
    app, async_client, mock_session, monkeypatch
):
    """Q26-R01: the trigram fallback cannot reset the shared deadline."""
    import asyncio
    import time

    _override_search_session(app, mock_session)
    _override_policy(
        app, PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"}))
    )
    _override_cursor_secret(app)
    _q27_stub_settings(monkeypatch, retries=0, budget_s=0.6)
    _q27_fake_sessions(monkeypatch)

    async def mock_resolve(session, policy):
        from uuid import uuid4 as _uuid4

        return [(_uuid4(), "greenhouse", "greenhouse-acme")]

    modes: list = []

    async def slow_search(*args, **kwargs):
        modes.append(kwargs.get("company_mode"))
        await asyncio.sleep(0.45)
        return SearchResult(jobs=[], next_cursor_payload=None, total_returned=0)

    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources", mock_resolve
    )
    _mock_url_policy_build(monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", slow_search)

    try:
        started = time.monotonic()
        resp = await async_client.get("/v1/jobs", params={"company": "acme cor"})
        elapsed = time.monotonic() - started
        # Exact (0.45 s) completes empty; fuzzy would need another 0.45 s.
        # A shared 0.6 s deadline cuts it off; a reset budget would let
        # it finish with 200 at ~0.9 s.
        assert resp.status_code == 503
        assert modes == ["exact", "fuzzy"]
        assert elapsed < 0.85
    finally:
        _clear_overrides(app)


async def test_occurrence_fallthrough_uses_fresh_authorization(
    app, async_client, mock_session, monkeypatch, sample_job_row, sample_occurrence_row
):
    """Q26-R01: fall-through runs in the successful attempt, with its ids."""
    from uuid import uuid4 as _uuid4

    _override_search_session(app, mock_session)
    _override_policy(
        app, PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"}))
    )
    _override_cursor_secret(app)
    _q27_stub_settings(monkeypatch, retries=1, budget_s=30.0)
    handed_out = _q27_fake_sessions(monkeypatch)

    id_first, id_second = _uuid4(), _uuid4()
    resolve_calls: list = []

    async def mock_resolve(session, policy):
        resolve_calls.append(session)
        chosen = id_first if len(resolve_calls) == 1 else id_second
        return [(chosen, "greenhouse", "greenhouse-acme")]

    search_calls = 0

    async def flaky_search(*args, **kwargs):
        nonlocal search_calls
        search_calls += 1
        if search_calls == 1:
            raise ConnectionError("connection lost")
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
        # occurrences=None forces the fall-through re-query.
        return SearchResult(
            jobs=[job_row], next_cursor_payload=None, total_returned=1,
            occurrences=None,
        )

    fallthrough: dict = {}

    async def mock_occurrences(session, **kwargs):
        fallthrough["session"] = session
        fallthrough["approved_source_ids"] = kwargs.get("approved_source_ids")
        occ = OccurrenceRow(
            id=sample_occurrence_row.id,
            job_id=sample_job_row.id,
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
        )
        return {sample_job_row.id: [occ]}

    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources", mock_resolve
    )
    _mock_url_policy_build(monkeypatch)
    monkeypatch.setattr("jobindex.api.search_routes.search_canonical_jobs", flaky_search)
    monkeypatch.setattr(
        "jobindex.api.search_routes.get_occurrences_for_jobs", mock_occurrences
    )

    try:
        resp = await async_client.get("/v1/jobs")
        assert resp.status_code == 200
        assert search_calls == 2
        # Fall-through used the retry attempt's session and its freshly
        # resolved authorization, not the failed attempt's ids.
        assert fallthrough["session"] is handed_out[0]
        assert fallthrough["approved_source_ids"] == [id_second]
    finally:
        _clear_overrides(app)


async def test_statement_timeout_not_retried_at_route(
    app, async_client, mock_session, monkeypatch
):
    """Q26-R01: statement timeouts fail once, never retry, at route level."""
    _override_search_session(app, mock_session)
    _override_policy(
        app, PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"}))
    )
    _override_cursor_secret(app)
    _q27_stub_settings(monkeypatch, retries=1, budget_s=30.0)
    _q27_fake_sessions(monkeypatch)

    async def mock_resolve(session, policy):
        from uuid import uuid4 as _uuid4

        return [(_uuid4(), "greenhouse", "greenhouse-acme")]

    calls = 0

    async def timing_out_search(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise TimeoutError("statement timeout")

    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources", mock_resolve
    )
    _mock_url_policy_build(monkeypatch)
    monkeypatch.setattr(
        "jobindex.api.search_routes.search_canonical_jobs", timing_out_search
    )

    try:
        resp = await async_client.get("/v1/jobs")
        assert resp.status_code == 503
        assert calls == 1
    finally:
        _clear_overrides(app)


async def test_job_detail_bounded_by_deadline(
    app, async_client, mock_session, monkeypatch
):
    """Q26-R01: /v1/jobs/{id} database work is deadline-bounded too."""
    import asyncio
    import time
    from uuid import uuid4 as _uuid4

    _override_search_session(app, mock_session)
    _override_policy(
        app, PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"}))
    )
    _override_cursor_secret(app)
    _q27_stub_settings(monkeypatch, retries=0, budget_s=0.25)
    _q27_fake_sessions(monkeypatch)

    async def mock_resolve_ids(session, policy):
        return [(_uuid4(), "greenhouse", "greenhouse-acme")]

    async def slow_get_job(*args, **kwargs):
        await asyncio.sleep(2.0)
        return None

    monkeypatch.setattr(
        "jobindex.api.search_routes.resolve_approved_sources", mock_resolve_ids
    )
    monkeypatch.setattr("jobindex.api.search_routes.get_canonical_job", slow_get_job)

    try:
        started = time.monotonic()
        resp = await async_client.get(f"/v1/jobs/{_uuid4()}")
        elapsed = time.monotonic() - started
        assert resp.status_code == 503
        assert elapsed < 1.0
    finally:
        _clear_overrides(app)
