"""Database test fixtures for @pytest.mark.db tests."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, or_, text
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from jobindex.db import (
    ChangeEvent,
    FetchRun,
    Job,
    JobCluster,
    JobOccurrence,
    Platform,
    Source,
)
from jobindex.db.enums import (
    CoverageState,
    PlatformClass,
    TenantStatus,
    TransportClass,
)
from jobindex.settings import get_settings

# Set required env vars for search settings so mock in root conftest doesn't fail
# These are needed for the search_session fixture to work.
# Default to a disposable database name, never the protected `jobindex`
# database (ON-2026-12-07-02); `_assert_safe_test_dsn` also guards this DSN.
os.environ.setdefault("JOBINDEX_SEARCH_DATABASE_URL", "postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55432/jobindex_test_disposable")
os.environ.setdefault("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")


@pytest.fixture(autouse=True)
async def _dispose_global_search_engine() -> AsyncGenerator[None, None]:
    """Dispose the module-global search engine after every test.

    ``search_session.get_search_engine()`` caches one engine per process.
    With function-scoped event loops (asyncio_default_fixture_loop_scope),
    an engine created under one test's loop fails with "Event loop is
    closed" when reused by the next test, making results depend on file
    execution order. Disposing in teardown (same loop) forces a fresh
    engine per test.
    """
    yield
    from jobindex.db.search_session import dispose_search_engine

    await dispose_search_engine()


@pytest.fixture(scope="session")
def postgres_available() -> bool:
    """Check if PostgreSQL is available at the configured endpoint (session-scoped, runs once)."""
    import socket

    from sqlalchemy.engine import make_url

    url = make_url(get_settings().database_url)
    try:
        with socket.create_connection((url.host or "localhost", url.port or 5432), timeout=0.5):
            return True
    except (TimeoutError, ConnectionRefusedError, OSError):
        return False


def _assert_safe_test_dsn(database_url: str) -> None:
    """Reject any test database target that is not an explicitly disposable local DB.

    Tests may write rows (the committed-records fixtures rely on that), so the
    target must be loopback AND must not be a protected name. Hosted or
    non-loopback DSNs abort the test before an engine is created.
    """
    from sqlalchemy.engine import make_url

    url = make_url(database_url)
    host = (url.host or "").lower()
    database = (url.database or "").lower()
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise RuntimeError(
            f"Refusing to run DB tests against non-loopback host {host!r}"
        )
    protected = {
        "jobindex",                      # protected main database
        "jobindex_benchmark_disposable",  # benchmark reference (0018 triggers)
        "q26_deployment_125k",           # Q26 125K deployment evidence (Track E Phase 0)
        "postgres", "template0", "template1",
    }
    # Track D2 experiment databases (trackd2_*) are preserved evidence, never targets.
    if database in protected or database.startswith("trackd2_"):
        raise RuntimeError(
            f"Refusing to run DB tests against protected database {database!r}; "
            "point JOBINDEX_DATABASE_URL at a disposable test database"
        )


@pytest.fixture(scope="function")
async def db_engine(
    request: pytest.FixtureRequest, postgres_available: bool
) -> AsyncGenerator[AsyncEngine, None]:
    """Create a new async engine for each test function.

    Only runs for tests marked with @pytest.mark.db.
    Fails hard if PostgreSQL is expected (CI) but unreachable.

    Real-commit teardown may use a second connection for independent cleanup.
    """
    import asyncio
    import os

    # Only run for tests marked with @pytest.mark.db
    if not request.node.get_closest_marker("db"):
        pytest.skip("Test not marked with @pytest.mark.db")
        return

    if not postgres_available:
        # PostgreSQL is not available (port closed or unreachable).
        # In CI this is a configuration error; locally we skip.
        if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
            pytest.fail("PostgreSQL is not available at the configured endpoint (expected in CI).")
        else:
            pytest.skip("PostgreSQL not running at the configured endpoint")
        return

    settings = get_settings()
    _assert_safe_test_dsn(settings.database_url)
    # Guard the search DSN too (ON-2026-12-07-02): search-path tests read
    # through search_reader, so an unguarded default could silently read
    # the protected database. Same loopback + protected-name rules.
    from jobindex.settings import get_search_settings

    search_url = get_search_settings().search_database_url
    if search_url:
        _assert_safe_test_dsn(search_url)
    engine = create_async_engine(
        settings.database_url,
        pool_pre_ping=False,
        pool_size=2,  # See docstring: two concurrent connections needed per test
        max_overflow=0,
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    # Verify database is reachable before yielding
    try:
        async with asyncio.timeout(5):
            async with engine.connect() as conn:
                from sqlalchemy import text
                await conn.execute(text("SELECT 1"))
    except Exception as e:
        pytest.fail(f"Database not reachable after port check: {e}")
        return
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture(scope="function")
async def db_session(db_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Create a session for normal tests using savepoint-based isolation.
    
    Uses join_transaction_mode="create_savepoint" to join an outer transaction.
    The outer transaction is always rolled back, providing test isolation.
    Session commits release the savepoint but do not commit the outer transaction.
    """
    async_session = async_sessionmaker(
        db_engine,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    
    async with db_engine.connect() as conn:
        # Begin outer transaction that will be rolled back
        outer_trans = await conn.begin()
        try:
            session = async_session(bind=conn)
            try:
                yield session
            finally:
                await session.close()
        finally:
            # Always rollback the outer transaction for isolation
            await outer_trans.rollback()


@pytest.fixture(scope="function")
async def db_session_commit(db_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Use a real database transaction so deferred triggers run at commit.

    Uses a genuine transaction (not savepoint isolation): ``session.commit()``
    persistently commits data to the database, making it visible to independent
    connections such as the read-only ``search_session``. Test fixtures are
    responsible for cleaning up their own committed data in ``finally`` blocks,
    which keeps the durable database snapshot stable across runs.
    """
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    async with sessions() as session:
        try:
            yield session
        finally:
            await session.close()

@dataclass(frozen=True)
class CommittedRecords:
    """The primary keys reserved for one real-commit test."""

    source_id: UUID = field(default_factory=uuid4)
    job_id: UUID = field(default_factory=uuid4)
    cluster_id: UUID = field(default_factory=uuid4)
    occurrence_id: UUID = field(default_factory=uuid4)


async def _ensure_platform(
    session: AsyncSession,
    *,
    platform_key: str,
    display_name: str | None = None,
) -> None:
    """Insert a platform row idempotently so multiple sources can share one platform.

    ``platform.key`` is the primary key, so a test that creates several sources on the
    same platform must not re-insert the platform row. ``ON CONFLICT DO NOTHING`` makes
    this safe to call repeatedly within one test transaction.
    """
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
        {
            "key": platform_key,
            "display_name": display_name or f"{platform_key} Display",
        },
    )


@pytest.fixture
async def committed_records(
    db_session_commit: AsyncSession,
    db_engine: AsyncEngine,
) -> AsyncGenerator[CommittedRecords, None]:
    records = CommittedRecords()
    platform_key = f"commit_test_{records.source_id.hex}"
    platform = Platform(
        key=platform_key,
        display_name="Commit Test Platform",
        family="ats",
        platform_class=PlatformClass.C1,
        wave="S3",
        transport=TransportClass.API_JSON,
        auth_kind="none",
        coverage_state=CoverageState.OUTSTANDING,
        coverage_reason="test",
        notes="test",
    )
    source = Source(
        id=records.source_id,
        platform_key=platform_key,
        tenant_key="commit_test_tenant",
        display_name="Commit Test Tenant",
        entry_url="https://commit.example.com/careers",
        transport_class=TransportClass.API_JSON,
        connector=platform_key,
        tenant_status=TenantStatus.VALIDATED,
    )
    db_session_commit.add(platform)
    await db_session_commit.flush()
    db_session_commit.add(source)
    await db_session_commit.flush()
    try:
        await db_session_commit.commit()
        yield records
    finally:
        await db_session_commit.rollback()
        async with db_engine.begin() as conn:
            # FK dependency order: children before parents. Remove every record
            # owned by this fixture (reserved source_id/job_id/cluster_id), not
            # just the single seed row, so tests that seed additional jobs,
            # occurrences, change events or fetch runs cannot leave rows that
            # block source deletion (job_origin_source_id_fkey). This runs in
            # `finally` so it executes after failed assertions and errors.
            await conn.execute(
                delete(ChangeEvent).where(
                    or_(
                        ChangeEvent.job_id == records.job_id,
                        ChangeEvent.occurrence_id == records.occurrence_id,
                    )
                )
            )
            await conn.execute(
                delete(JobOccurrence).where(
                    JobOccurrence.source_id == records.source_id
                )
            )
            await conn.execute(
                delete(FetchRun).where(FetchRun.source_id == records.source_id)
            )
            # Break the circular job <-> job_cluster reference:
            #   job.cluster_id -> job_cluster.id
            #   job_cluster.canonical_job_id -> job.id
            # Null the job's cluster link first so both sides can be deleted.
            await conn.execute(
                sa_update(Job)
                .where(Job.origin_source_id == records.source_id)
                .values(cluster_id=None)
            )
            await conn.execute(
                delete(JobCluster).where(JobCluster.id == records.cluster_id)
            )
            await conn.execute(
                delete(Job).where(Job.origin_source_id == records.source_id)
            )
            await conn.execute(
                delete(Source).where(
                    Source.id == records.source_id,
                    Source.platform_key == platform_key,
                )
            )
            await conn.execute(delete(Platform).where(Platform.key == platform_key))
