"""Database integration tests for the four public search API endpoints.

Requires live PostgreSQL via ``JOBINDEX_DATABASE_URL`` and
``JOBINDEX_SEARCH_DATABASE_URL``. Collected but skipped when no database is
available. Never run against the live staging database; use a disposable
PostgreSQL 16 and 17.

These tests exercise the FastAPI HTTP routes against the real search
repository, validating end-to-end contract behavior including visibility,
pagination, cursor handling, and error responses.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from json import dumps as _json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.api.app import create_local_search_app
from jobindex.db.enums import (
    EmploymentType as DBEmploymentType,
)
from jobindex.db.enums import (
    JobStatus,
    SourceHealth,
    TenantStatus,
    TransportClass,
)
from jobindex.db.enums import (
    RemoteStatus as DBRemoteStatus,
)
from jobindex.db.enums import (
    SalaryPeriod as DBSalaryPeriod,
)
from jobindex.db.models import Job, JobOccurrence, Platform, Source
from jobindex.db.search_session import create_test_search_session_factory
from jobindex.db.url_security import SOURCE_URL_POLICIES, SourceUrlPolicy

pytestmark = pytest.mark.db

GREENHOUSE_URL_POLICY = SourceUrlPolicy(
    approved_hosts=frozenset({"boards.greenhouse.io"}),
    board_hosts=frozenset({"boards.greenhouse.io"}),
    application_path_prefixes=frozenset({"/acme/jobs/"}),
    require_https=True,
    allow_userinfo=False,
)

_VALID_URL = "https://boards.greenhouse.io/acme/jobs/123"
_INVALID_URL = "https://boards.greenhouse.io/acme/company"


@pytest.fixture(autouse=True)
def local_search(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBINDEX_SEARCH_LIMITER_MODE", "local")
    monkeypatch.setitem(SOURCE_URL_POLICIES, "greenhouse-acme", GREENHOUSE_URL_POLICY)


@pytest.fixture
async def search_session() -> AsyncSession:
    from jobindex.settings import get_search_settings

    settings = get_search_settings()
    try:
        settings.require_search_database_url()
    except ValueError:
        pytest.skip("JOBINDEX_SEARCH_DATABASE_URL not configured")

    from jobindex.db.search_session import (
        create_test_search_engine,
    )

    engine = create_test_search_engine()
    factory = create_test_search_session_factory(engine)
    async with factory() as session:
        yield session
    await engine.dispose()


async def _seed_visible_job(
    session: AsyncSession,
    *,
    job_id,
    source_id,
    title="Senior Software Engineer",
    company="Acme Corp",
    company_normalized="acme corp",
    city="Berlin",
    region="Berlin",
    country_code="DE",
    location_raw="Berlin, Germany",
    remote=DBRemoteStatus.HYBRID,
    employment=DBEmploymentType.FULL_TIME,
    salary_min=Decimal("70000.00"),
    salary_max=Decimal("90000.00"),
    salary_currency="EUR",
    salary_period=DBSalaryPeriod.YEAR,
    is_estimated=False,
    posted_at=None,
    status=JobStatus.OPEN,
    is_canonical=True,
    origin_external_id: str | None = None,
    content_hash: bytes | None = None,
):
    if posted_at is None:
        posted_at = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    if origin_external_id is None:
        origin_external_id = f"ext-{job_id}"
    if content_hash is None:
        content_hash = sha256(
            _json({"job_id": str(job_id), "source_id": str(source_id)}).encode()
        ).digest()
    session.add(
        Job(
            id=job_id,
            origin_source_id=source_id,
            origin_external_id=origin_external_id,
            title=title,
            company=company,
            company_normalized=company_normalized,
            city_raw=city,
            region_raw=region,
            country_code=country_code,
            location_raw=location_raw,
            remote_status=remote,
            employment_type=employment,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=salary_currency,
            salary_period=salary_period,
            salary_is_estimated=is_estimated,
            posted_at=posted_at,
            status=status,
            is_canonical=is_canonical,
            content_hash=content_hash,
        )
    )
    await session.flush()


async def _seed_live_occurrence(
    session: AsyncSession,
    *,
    occurrence_id,
    job_id,
    source_id,
    source_url="https://boards.greenhouse.io/acme/jobs/123",
    apply_urls=None,
    external_id: str | None = None,
    is_live=True,
):
    if apply_urls is None:
        apply_urls = ["https://boards.greenhouse.io/acme/jobs/123"]
    if external_id is None:
        external_id = f"ext-{occurrence_id}"
    session.add(
        JobOccurrence(
            id=occurrence_id,
            job_id=job_id,
            source_id=source_id,
            external_id=external_id,
            source_url=source_url,
            apply_urls=apply_urls,
            title_as_posted="Sr. Software Engineer",
            location_as_posted="Berlin, Germany",
            first_seen_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
            last_seen_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
            is_live=is_live,
        )
    )


async def _seed_source(
    session: AsyncSession,
    *,
    source_id,
    platform_key="greenhouse",
    tenant_key="acme",
    display_name: str | None = None,
    approved=True,
):
    if display_name is None:
        display_name = platform_key.capitalize()
    await session.execute(
        text(
            """
            INSERT INTO platform (
                key, display_name, family, class, wave, transport,
                auth_kind, coverage_state, coverage_reason, notes
            )
            VALUES (
                :key, :display_name, 'ats', 'C1', 'S3', 'api_json',
                'none', 'outstanding', 'test', 'test'
            )
            ON CONFLICT (key) DO NOTHING
            """
        ),
        {"key": platform_key, "display_name": display_name},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key=tenant_key,
            display_name="Acme Corp",
            entry_url="https://boards.greenhouse.io/acme",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
            health=SourceHealth.HEALTHY,
        )
    )
    await session.flush()


async def _record_approval(
    session: AsyncSession,
    decision: str = "approve",
    *,
    platform_key: str = "greenhouse",
    tenant_key: str = "acme",
) -> None:
    """Record a real publication decision (record-authoritative wiring).

    Routes load the effective policy from the database view per
    request; tests approve by recording decisions, never by
    overriding a policy dependency.
    """
    from jobindex.db.publication_recording import record_publication_decision

    await record_publication_decision(
        session,
        platform_key=platform_key,
        tenant_key=tenant_key,
        decision=decision,
        decided_by="test",
        evidence_ref="test",
        rationale="test",
    )
    await session.commit()


async def _cleanup_source(
    session: AsyncSession, source_id, *, platform_key: str = "greenhouse"
) -> None:
    from jobindex.platforms import load_platform_rows

    await session.execute(
        delete(JobOccurrence).where(JobOccurrence.source_id == source_id)
    )
    await session.execute(delete(Job).where(Job.origin_source_id == source_id))
    await session.execute(delete(Source).where(Source.id == source_id))
    seeded_keys = {row.key for row in load_platform_rows()}
    if platform_key not in seeded_keys:
        await session.execute(delete(Platform).where(Platform.key == platform_key))
    await session.commit()


# ---------------------------------------------------------------------------
# GET /v1/jobs via HTTP
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_http_jobs_empty_response(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
):
    """HTTP GET /v1/jobs with no matches returns 200 with empty array."""
    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    await _record_approval(db_session_commit)

    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"
        def require_search_database_url(self) -> str:
            # Never default to the protected `jobindex` database
            # (ON-2026-12-07-02); conftest setdefaults the env var to a
            # disposable name and operators export the real disposable DSN.
            import os

            return os.environ.get(
                "JOBINDEX_SEARCH_DATABASE_URL",
                "postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55432/jobindex_test_disposable",
            )

    app.dependency_overrides[get_search_settings] = lambda: _Settings()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/v1/jobs?q=nonexistentblahxyz")
        assert resp.status_code == 200
        data = resp.json()
        assert data["jobs"] == []
        assert data["next_cursor"] is None
        assert data["page_size"] == 20
        assert data["total_returned"] == 0
        assert "X-RateLimit-Limit" in resp.headers
    finally:
        await _record_approval(db_session_commit, "revoke")
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_http_jobs_nonempty_response(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
):
    """HTTP GET /v1/jobs returns matching jobs with full attribution."""
    source_id = uuid4()
    job_id = uuid4()
    occurrence_id = uuid4()

    await _seed_source(db_session_commit, source_id=source_id)
    await _seed_visible_job(
        db_session_commit, job_id=job_id, source_id=source_id,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=occurrence_id,
        job_id=job_id,
        source_id=source_id,
        apply_urls=[_VALID_URL],
    )
    await db_session_commit.commit()

    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    await _record_approval(db_session_commit)

    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"

    app.dependency_overrides[get_search_settings] = lambda: _Settings()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/v1/jobs")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["jobs"]) == 1
        job = data["jobs"][0]
        assert job["id"] == str(job_id)
        assert job["title"] == "Senior Software Engineer"
        assert job["company"] == "Acme Corp"
        assert job["status"] == "open"
        assert job["apply_url"] == _VALID_URL
        assert len(job["source_attribution"]) == 1
        attr = job["source_attribution"][0]
        assert attr["source_key"] == "greenhouse-acme"
        assert attr["is_active"] is True
        assert attr["apply_url"] == _VALID_URL
        assert attr["apply_urls"] == [_VALID_URL]
    finally:
        await _record_approval(db_session_commit, "revoke")
        app.dependency_overrides.clear()
        await _cleanup_source(db_session_commit, source_id)


@pytest.mark.asyncio
async def test_http_jobs_salary_precision(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
):
    """HTTP response serializes salary as lossless decimal strings."""
    source_id = uuid4()
    job_id = uuid4()
    occurrence_id = uuid4()

    await _seed_source(db_session_commit, source_id=source_id)
    await _seed_visible_job(
        db_session_commit,
        job_id=job_id,
        source_id=source_id,
        salary_min=Decimal("70000.50"),
        salary_max=Decimal("90000.50"),
        salary_currency="EUR",
        salary_period=DBSalaryPeriod.YEAR,
        is_estimated=False,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=occurrence_id,
        job_id=job_id,
        source_id=source_id,
        apply_urls=[_VALID_URL],
    )
    await db_session_commit.commit()

    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    await _record_approval(db_session_commit)

    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"

    app.dependency_overrides[get_search_settings] = lambda: _Settings()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get(
                "/v1/jobs?salary_min=60000.00&salary_currency=EUR&salary_period=year"
            )
        assert resp.status_code == 200
        data = resp.json()
        job = data["jobs"][0]
        assert job["salary"]["min"] == "70000.50"
        assert job["salary"]["max"] == "90000.50"
        assert job["salary"]["currency"] == "EUR"
        assert job["salary"]["period"] == "year"
        assert job["salary"]["is_estimated"] is False
    finally:
        await _record_approval(db_session_commit, "revoke")
        app.dependency_overrides.clear()
        await _cleanup_source(db_session_commit, source_id)


@pytest.mark.asyncio
async def test_http_jobs_publication_deny_by_default(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
):
    """HTTP GET /v1/jobs with no approved sources returns empty (deny by default)."""
    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    await _record_approval(db_session_commit, "revoke")

    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"

    app.dependency_overrides[get_search_settings] = lambda: _Settings()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/v1/jobs")
        assert resp.status_code == 200
        data = resp.json()
        assert data["jobs"] == []
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# GET /v1/jobs/{id} via HTTP
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_http_job_detail_malformed_uuid_400(
    search_session: AsyncSession,
):
    """HTTP GET /v1/jobs/{id} with malformed UUID returns 400."""
    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"

    app.dependency_overrides[get_search_settings] = lambda: _Settings()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/v1/jobs/not-a-uuid")
        assert resp.status_code == 400
        data = resp.json()
        assert data["error"] == "bad_request"
        assert "request_id" in data
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_http_job_detail_not_found_404(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
):
    """HTTP GET /v1/jobs/{id} for unavailable job returns 404."""
    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    await _record_approval(db_session_commit)

    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"

    app.dependency_overrides[get_search_settings] = lambda: _Settings()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get(
                f"/v1/jobs/{UUID('550e8400-e29b-41d4-a716-446655440000')}"
            )
        assert resp.status_code == 404
        data = resp.json()
        assert data["error"] == "not_found"
        assert "request_id" in data
    finally:
        await _record_approval(db_session_commit, "revoke")
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_http_job_detail_full_response(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
):
    """HTTP GET /v1/jobs/{id} returns full JobDetail with occurrences."""
    source_id = uuid4()
    job_id = uuid4()
    live_occ_id = uuid4()
    hist_occ_id = uuid4()

    await _seed_source(db_session_commit, source_id=source_id)
    await _seed_visible_job(
        db_session_commit, job_id=job_id, source_id=source_id,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=live_occ_id,
        job_id=job_id,
        source_id=source_id,
        apply_urls=[_VALID_URL],
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=hist_occ_id,
        job_id=job_id,
        source_id=source_id,
        is_live=False,
        apply_urls=[_VALID_URL],
    )
    await db_session_commit.commit()

    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    await _record_approval(db_session_commit)

    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"

    app.dependency_overrides[get_search_settings] = lambda: _Settings()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get(f"/v1/jobs/{job_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == str(job_id)
        assert data["status"] == "open"
        assert data["apply_url"] == _VALID_URL

        # source_attribution: one active attribution
        assert len(data["source_attribution"]) == 1
        attr = data["source_attribution"][0]
        assert attr["is_active"] is True
        assert attr["apply_url"] == _VALID_URL
        assert attr["apply_urls"] == [_VALID_URL]

        # occurrences: live + historical
        assert len(data["occurrences"]) == 2
        live = next(o for o in data["occurrences"] if o["is_active"])
        historical = next(o for o in data["occurrences"] if not o["is_active"])
        assert live["apply_url"] == _VALID_URL
        assert live["apply_urls"] == [_VALID_URL]
        assert historical["apply_url"] is None
        assert historical["apply_urls"] == []
    finally:
        await _record_approval(db_session_commit, "revoke")
        app.dependency_overrides.clear()
        await _cleanup_source(db_session_commit, source_id)


# ---------------------------------------------------------------------------
# GET /v1/sources via HTTP
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_http_sources_empty_response(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
):
    """HTTP GET /v1/sources with no approved sources returns empty."""
    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    await _record_approval(db_session_commit, "revoke")

    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"

    app.dependency_overrides[get_search_settings] = lambda: _Settings()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/v1/sources")
        assert resp.status_code == 200
        data = resp.json()
        assert data["sources"] == []
        assert data["next_cursor"] is None
        assert data["page_size"] == 20
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# GET /v1/coverage via HTTP
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_http_coverage_response(
    search_session: AsyncSession,
):
    """HTTP GET /v1/coverage returns contractual coverage fields."""
    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"

    app.dependency_overrides[get_search_settings] = lambda: _Settings()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/v1/coverage")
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
        assert "live_verified_tenants" in data
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# HTTP error schemas
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_http_error_schema_request_id(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
):
    """All HTTP error responses include request_id."""
    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    await _record_approval(db_session_commit)

    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"

    app.dependency_overrides[get_search_settings] = lambda: _Settings()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/v1/jobs?limit=999")
        assert resp.status_code == 422
        data = resp.json()
        assert set(data.keys()) == {"error", "message", "request_id"}
        assert data["error"] == "unprocessable"
        UUID(data["request_id"])
    finally:
        await _record_approval(db_session_commit, "revoke")
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Existing operational endpoints compatibility
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_http_healthz_still_works(
    search_session: AsyncSession,
):
    """Existing /healthz endpoint is unaffected by search routes."""
    app = create_local_search_app()
    from httpx import ASGITransport, AsyncClient

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/healthz")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"
    finally:
        app.dependency_overrides.clear()
