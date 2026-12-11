"""Database test fixtures for @pytest.mark.db tests."""


from __future__ import annotations

# Disposable local databases are not hosted production: the SEC-03
# verify-full assertion must not fire for local test DSNs.
import os as _os

_os.environ.setdefault("JOBINDEX_ENVIRONMENT", "development")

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
os.environ.setdefault("JOBINDEX_SEARCH_DATABASE_URL", "postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55436/jobindex_test_disposable")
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


@pytest.fixture(autouse=True)
async def _isolate_storage_singletons(
    request: pytest.FixtureRequest, postgres_available: bool
) -> AsyncGenerator[None, None]:
    """Restore S-1/S-3 singleton state around every DB test.

    Production worker paths reconcile the storage budget as a side
    effect (``run_storage_maintenance`` cadence inside
    ``run_real_dispatch``, ``ensure_fresh_accounting``), bumping
    ``storage_budget_state.epoch`` and recording drift. Tests driving
    those paths snapshot nothing, so the mutation leaked across tests
    sharing one database: once the seed ``measured_at`` aged past the
    300 s reconcile cadence, the first worker-path test reset the
    epoch and every later seed-state assertion failed depending on
    execution order and wall-clock timing (Decision-4 Task 2). The
    per-file snapshot/restore helpers only cover tests that call
    reconciliation directly. This fixture snapshots the budget
    singleton and ``retention_state`` rows before each DB test,
    deletes admission reservations created during it, and restores
    the snapshot afterwards, so every test starts from the state the
    previous one started from.
    """
    if not request.node.get_closest_marker("db") or not postgres_available:
        yield
        return
    import json

    from sqlalchemy import bindparam

    settings = get_settings()
    _assert_safe_test_dsn(settings.database_url)
    engine = create_async_engine(
        settings.database_url,
        # Pre-ping: some suites terminate stray backends
        # (pg_terminate_backend in test resets), which kills this
        # fixture's pooled connection; validate at checkout so
        # teardown reconnects instead of erroring.
        pool_pre_ping=True,
        pool_size=1,
        max_overflow=0,
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    try:
        async with engine.connect() as conn:
            present = (
                await conn.execute(
                    text("SELECT to_regclass('public.storage_budget_state')")
                )
            ).scalar_one()
            if present is None:
                yield
                return
            budget = (
                await conn.execute(
                    text(
                        "SELECT epoch, measured_db_bytes, measured_at, "
                        "relation_bytes, reserved_bytes, drift_bytes, drift_at, "
                        "updated_at, "
                        "extract(epoch FROM clock_timestamp() - measured_at) "
                        "AS measured_age_s "
                        "FROM storage_budget_state WHERE id = 1"
                    )
                )
            ).mappings().first()
            retention = (
                await conn.execute(
                    text(
                        "SELECT task_kind, run_id, claim_token, claimed_at, "
                        "lease_until, cursor_at, cursor_id, batch_size, "
                        "ewma_ms_per_row, pause_ms, consecutive_clean, batch_seq, "
                        "horizon_approved_days, horizon_unapproved_days, "
                        "run_started_at, updated_at FROM retention_state"
                    )
                )
            ).mappings().all()
            reservation_ids = set(
                (
                    await conn.execute(
                        text("SELECT id FROM storage_admission_reservation")
                    )
                ).scalars().all()
            )
            platform_keys = set(
                (await conn.execute(text("SELECT key FROM platform"))).scalars().all()
            )
            publication_record_ids = set(
                (
                    await conn.execute(
                        text("SELECT id FROM publication_approval_record")
                    )
                ).scalars().all()
            )
        yield
        async with engine.begin() as conn:
            # Remove publication records committed during the test.
            # The table is append-only (trigger
            # publication_approval_record_no_update_delete), so test
            # cleanups cannot delete their records and committed rows
            # leaked across tests and across S1's two passes on one
            # database, failing its before/after snapshot diff
            # (CI-2026-12-12-01 F2). The fixture runs as the owner,
            # so it may disable the trigger inside this transaction,
            # delete only records created during the test, and
            # re-enable it; production paths never do this.
            await conn.execute(
                text(
                    "ALTER TABLE publication_approval_record "
                    "DISABLE TRIGGER publication_approval_record_no_update_delete"
                )
            )
            try:
                if publication_record_ids:
                    await conn.execute(
                        text(
                            "DELETE FROM publication_approval_record "
                            "WHERE id NOT IN :ids"
                        ).bindparams(bindparam("ids", expanding=True)),
                        {"ids": list(publication_record_ids)},
                    )
                else:
                    await conn.execute(
                        text("DELETE FROM publication_approval_record")
                    )
            finally:
                await conn.execute(
                    text(
                        "ALTER TABLE publication_approval_record "
                        "ENABLE TRIGGER publication_approval_record_no_update_delete"
                    )
                )
            # Remove test-owned platforms created during the test.
            # Several suites seed sources on throwaway platforms
            # (fakeats, cq_*, recon_*) and their cleanups delete the
            # sources but not always the platform; leftovers break the
            # 78-row registry assertions and the benchmark generator's
            # registry guard on later runs (Decision-4 Task 2).
            # Platforms pinned by append-only publication records or
            # still referenced by a source are left untouched: tests
            # that record publication decisions must seed on registry
            # platforms instead.
            await conn.execute(
                text(
                    "DELETE FROM platform p WHERE p.key NOT IN :keys "
                    "AND NOT EXISTS (SELECT 1 FROM source s "
                    "WHERE s.platform_key = p.key) "
                    "AND NOT EXISTS (SELECT 1 FROM publication_approval_record r "
                    "WHERE r.platform_key = p.key)"
                ).bindparams(bindparam("keys", expanding=True)),
                {"keys": list(platform_keys)},
            )
            if reservation_ids:
                await conn.execute(
                    text(
                        "DELETE FROM storage_admission_reservation "
                        "WHERE id NOT IN :ids"
                    ).bindparams(bindparam("ids", expanding=True)),
                    {"ids": list(reservation_ids)},
                )
            else:
                await conn.execute(
                    text("DELETE FROM storage_admission_reservation")
                )
            if budget is not None:
                await conn.execute(
                    text(
                        "UPDATE storage_budget_state SET epoch = :epoch, "
                        "measured_db_bytes = :measured_db_bytes, "
                        # Restore the snapshot's freshness, not its
                        # absolute stamp: a long suite must not age
                        # the singleton past the 900 s accounting
                        # bound between tests (candidate 776-test
                        # suite runs >30 min).
                        "measured_at = clock_timestamp() "
                        "- make_interval(secs => :measured_age_s), "
                        "relation_bytes = CAST(:relation_bytes AS jsonb), "
                        "reserved_bytes = :reserved_bytes, "
                        "drift_bytes = :drift_bytes, drift_at = :drift_at, "
                        "updated_at = :updated_at WHERE id = 1"
                    ),
                    {
                        **{
                            k: v
                            for k, v in dict(budget).items()
                            if k != "measured_at"
                        },
                        "relation_bytes": json.dumps(budget["relation_bytes"] or {}),
                    },
                )
            snapshot_kinds = [row["task_kind"] for row in retention]
            for row in retention:
                await conn.execute(
                    text(
                        "UPDATE retention_state SET run_id = :run_id, "
                        "claim_token = :claim_token, claimed_at = :claimed_at, "
                        "lease_until = :lease_until, cursor_at = :cursor_at, "
                        "cursor_id = :cursor_id, batch_size = :batch_size, "
                        "ewma_ms_per_row = :ewma_ms_per_row, "
                        "pause_ms = :pause_ms, "
                        "consecutive_clean = :consecutive_clean, "
                        "batch_seq = :batch_seq, "
                        "horizon_approved_days = :horizon_approved_days, "
                        "horizon_unapproved_days = :horizon_unapproved_days, "
                        "run_started_at = :run_started_at, "
                        "updated_at = :updated_at WHERE task_kind = :task_kind"
                    ),
                    dict(row),
                )
            if snapshot_kinds:
                await conn.execute(
                    text(
                        "DELETE FROM retention_state "
                        "WHERE task_kind NOT IN :kinds"
                    ).bindparams(bindparam("kinds", expanding=True)),
                    {"kinds": snapshot_kinds},
                )
    finally:
        await engine.dispose()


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

# E S-1 tables are owned canonically by Track E migration
# 0025_storage_retention (B58 de-duplication: the B chain no longer
# creates them). Suites that exercise storage admission seed the
# E-shaped tables from E's DDL verbatim in test setup instead.
_E_S1_DDL = (
    """
    CREATE TABLE IF NOT EXISTS public.storage_budget_state (
        id smallint NOT NULL,
        epoch bigint NOT NULL DEFAULT 1,
        measured_db_bytes bigint NOT NULL,
        measured_at timestamptz NOT NULL,
        relation_bytes jsonb NOT NULL DEFAULT '{}'::jsonb,
        reserved_bytes bigint NOT NULL DEFAULT 0,
        drift_bytes bigint NOT NULL DEFAULT 0,
        drift_at timestamptz,
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT pk_storage_budget_state PRIMARY KEY (id),
        CONSTRAINT ck_storage_budget_state_singleton CHECK (id = 1),
        CONSTRAINT ck_storage_budget_state_epoch_positive CHECK (epoch >= 1),
        CONSTRAINT ck_storage_budget_state_measured_nonnegative
            CHECK (measured_db_bytes >= 0),
        CONSTRAINT ck_storage_budget_state_reserved_nonnegative
            CHECK (reserved_bytes >= 0)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.storage_admission_reservation (
        id bigint GENERATED ALWAYS AS IDENTITY,
        source_id uuid NOT NULL,
        fetch_run_id uuid,
        worker_id text NOT NULL,
        claim_token text,
        state text NOT NULL,
        epoch bigint NOT NULL,
        est_new_jobs integer NOT NULL,
        est_new_occurrences integer NOT NULL,
        est_deferred integer NOT NULL DEFAULT 0,
        est_bytes bigint NOT NULL,
        actual_new_jobs integer,
        actual_new_occurrences integer,
        actual_bytes bigint,
        created_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL,
        committed_at timestamptz,
        delta_applied_at timestamptz,
        released_at timestamptz,
        CONSTRAINT pk_storage_admission_reservation PRIMARY KEY (id),
        CONSTRAINT fk_storage_admission_reservation_source_id
            FOREIGN KEY (source_id) REFERENCES public.source (id)
            ON DELETE RESTRICT,
        CONSTRAINT fk_storage_admission_reservation_fetch_run_id
            FOREIGN KEY (fetch_run_id) REFERENCES public.fetch_run (id)
            ON DELETE SET NULL,
        CONSTRAINT ck_storage_admission_reservation_state_known
            CHECK (state IN ('active', 'committed', 'released', 'expired',
                             'reconciled')),
        CONSTRAINT ck_storage_admission_reservation_epoch_positive
            CHECK (epoch >= 1),
        CONSTRAINT ck_storage_admission_reservation_est_new_jobs_nonnegative
            CHECK (est_new_jobs >= 0),
        CONSTRAINT ck_storage_admission_reservation_est_new_occurrences_nonneg
            CHECK (est_new_occurrences >= 0),
        CONSTRAINT ck_storage_admission_reservation_est_deferred_nonnegative
            CHECK (est_deferred >= 0),
        CONSTRAINT ck_storage_admission_reservation_est_bytes_nonnegative
            CHECK (est_bytes >= 0),
        CONSTRAINT ck_storage_admission_reservation_actual_new_jobs_nonnegative
            CHECK (actual_new_jobs >= 0),
        CONSTRAINT ck_storage_admission_reservation_actual_new_occurrences_nonneg
            CHECK (actual_new_occurrences >= 0),
        CONSTRAINT ck_storage_admission_reservation_actual_bytes_nonnegative
            CHECK (actual_bytes >= 0),
        CONSTRAINT ck_storage_admission_reservation_expiry_after_creation
            CHECK (expires_at > created_at),
        CONSTRAINT ck_storage_admission_reservation_committed_pair
            CHECK ((state IN ('committed', 'reconciled'))
                   = (committed_at IS NOT NULL)),
        CONSTRAINT ck_storage_admission_reservation_released_pair
            CHECK ((state IN ('released', 'expired'))
                   = (released_at IS NOT NULL)),
        CONSTRAINT ck_storage_admission_reservation_committed_requires_actual
            CHECK (state NOT IN ('committed', 'reconciled')
                   OR actual_bytes IS NOT NULL),
        CONSTRAINT ck_storage_admission_reservation_delta_requires_committed
            CHECK (delta_applied_at IS NULL
                   OR state IN ('committed', 'reconciled'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS reservation_active_expiry "
    "ON public.storage_admission_reservation (expires_at) "
    "WHERE state = 'active'",
    "CREATE INDEX IF NOT EXISTS reservation_source_state "
    "ON public.storage_admission_reservation (source_id, state)",
    "CREATE INDEX IF NOT EXISTS reservation_epoch_state "
    "ON public.storage_admission_reservation (epoch, state)",
    # E 0025 seed parity: epoch 1 measured at setup time.
    "INSERT INTO public.storage_budget_state "
    "(id, epoch, measured_db_bytes, measured_at) "
    "VALUES (1, 1, pg_database_size(current_database()), clock_timestamp()) "
    "ON CONFLICT (id) DO NOTHING",
)


@pytest.fixture(scope="function")
async def e_s1_tables(postgres_available: bool) -> None:
    """Create E's S-1 tables from E 0025 DDL (test setup only).

    The B migration chain no longer creates these tables (E 0025
    is canonical and lands first at integration), so B-only
    disposable runs seed them here. Idempotent: a database where
    E 0025 already ran is untouched.
    """
    if not postgres_available:
        return
    settings = get_settings()
    _assert_safe_test_dsn(settings.database_url)
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.begin() as conn:
            for statement in _E_S1_DDL:
                await conn.execute(text(statement))
    finally:
        await engine.dispose()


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
