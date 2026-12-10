"""SUSET GUC mirror verification under a non-superuser app role (B73, §60).

``deadlock_timeout`` is a SUSET GUC: only superusers may SET it. The
canonical retention paths previously issued ``SET LOCAL
deadlock_timeout``; under a hosted-faithful non-superuser role every
such call raised 42501 and crashed admission/eviction. The fix removes
those SETs and classifies 40P01 (deadlock_detected) with lock/statement
timeouts, so a contention cycle fails closed as a deferral with the
transaction already rolled back (no partial charge).

These tests run the E-owned paths through a separate engine logged in
as a NOSUPERUSER BYPASSRLS role (Supabase ``postgres``-role semantics:
not superuser, RLS-bypassing, granted table access).
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from jobindex.db import Source
from jobindex.db.enums import TenantStatus, TransportClass
from jobindex.db.retention import (
    AdmissionConfig,
    AdmissionContext,
    _is_timeout,
    evict_closed_jobs,
    prune_closed_job_occurrences,
    reconcile_storage_budget,
    refresh_lone_footprint,
    release_lone_board,
    release_storage_operation,
    reserve_lone_board,
    reserve_storage_operation,
    revalidate_lone_board,
    staging_projected_peak_bytes,
    storage_footprint_snapshot,
)
from jobindex.settings import get_settings

pytestmark = pytest.mark.db

MIB = 1024 * 1024
NOW = datetime(2026, 12, 10, 5, 0, tzinfo=UTC)
ROLE = "e_app_s60"
ROLE_PW = "s60-disposable-role-pw"


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _ensure_role(engine: AsyncEngine) -> AsyncEngine:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles "  # noqa: S608 - test-only constant role
                f"WHERE rolname = '{ROLE}') THEN "
                f"CREATE ROLE {ROLE} LOGIN NOSUPERUSER BYPASSRLS "
                f"PASSWORD '{ROLE_PW}'; END IF; END $$"
            )
        )
        await conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {ROLE}"))
        await conn.execute(text(f"GRANT ALL ON ALL TABLES IN SCHEMA public TO {ROLE}"))
        await conn.execute(text(f"GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO {ROLE}"))
    url = get_settings().database_url
    # postgresql+asyncpg://user:pass@host:port/db -> swap credentials
    scheme, rest = url.split("://", 1)
    hostpart = rest.split("@", 1)[1]
    role_url = f"{scheme}://{ROLE}:{ROLE_PW}@{hostpart}"
    return create_async_engine(role_url, pool_pre_ping=False)


async def _seed_source(session: AsyncSession) -> tuple[UUID, str]:
    platform_key = f"s60_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, "
            "transport, auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'S60 Platform', 'ats', 'C1', 'S3', 'api_json', "
            "'none', 'outstanding', 'test', 'test') ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key="s60_tenant",
            display_name="S60 Tenant",
            entry_url="https://s60.example.com/careers",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
            refresh_tier="warm",
        )
    )
    await session.commit()
    return source_id, platform_key


async def _snapshot_budget(factory: async_sessionmaker[AsyncSession]) -> dict:
    async with factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT epoch, measured_db_bytes, measured_at, relation_bytes, "
                    "reserved_bytes, drift_bytes, drift_at FROM storage_budget_state "
                    "WHERE id = 1"
                )
            )
        ).one()
        return dict(row._mapping)


async def _set_budget(factory: async_sessionmaker[AsyncSession], *, measured_bytes: int) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE storage_budget_state SET epoch = 1, "
                "measured_db_bytes = :measured, measured_at = :at, "
                "reserved_bytes = 0, "
                "relation_bytes = '{\"_staging_bytes_at_measurement\": 0}'::jsonb, "
                "drift_bytes = 0, drift_at = NULL, updated_at = now() WHERE id = 1"
            ),
            {"measured": measured_bytes, "at": NOW},
        )
        await session.commit()


async def _restore(factory: async_sessionmaker[AsyncSession], snap: dict) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE storage_budget_state SET epoch = :epoch, "
                "measured_db_bytes = :measured, measured_at = :at, "
                "relation_bytes = CAST(:rb AS jsonb), reserved_bytes = :reserved, "
                "drift_bytes = :drift, drift_at = :drift_at, updated_at = now() "
                "WHERE id = 1"
            ),
            {
                "epoch": snap["epoch"],
                "measured": snap["measured_db_bytes"],
                "at": snap["measured_at"],
                "rb": json.dumps(snap["relation_bytes"] or {}),
                "reserved": snap["reserved_bytes"],
                "drift": snap["drift_bytes"],
                "drift_at": snap["drift_at"],
            },
        )
        await session.commit()


async def _reserved_counter(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        row = (
            await session.execute(
                text("SELECT reserved_bytes FROM storage_budget_state WHERE id = 1")
            )
        ).one()
        return int(row.reserved_bytes)


async def test_role_is_nonsuperuser_and_suset_blocked(db_engine: AsyncEngine) -> None:
    role_engine = await _ensure_role(db_engine)
    try:
        async with role_engine.connect() as conn:
            is_super = (
                await conn.execute(
                    text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
                )
            ).scalar_one()
            assert is_super is False
            with pytest.raises(DBAPIError) as excinfo:
                await conn.execute(text("SET LOCAL deadlock_timeout = 5000"))
            assert "42501" in str(excinfo.value) or "permission denied" in str(excinfo.value)
    finally:
        await role_engine.dispose()


async def test_e_paths_execute_as_nonsuperuser(db_engine: AsyncEngine) -> None:
    role_engine = await _ensure_role(db_engine)
    su_factory = _factory(db_engine)
    role_factory = _factory(role_engine)
    snap = await _snapshot_budget(su_factory)
    source_id: UUID | None = None
    platform_key = ""
    try:
        async with su_factory() as session:
            source_id, platform_key = await _seed_source(session)
        await _set_budget(su_factory, measured_bytes=100 * MIB)
        ctx = AdmissionContext(
            session_factory=role_factory,
            worker_id="s60",
            claim_token="s60-token",
            config=AdmissionConfig(),
            approved_source_ids=[],
        )
        # Lone reserve / revalidate / release as non-superuser.
        lone = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=40_000, now=NOW
        )
        assert lone.decision.admitted, lone.decision
        assert lone.reservation_id is not None
        reval = await revalidate_lone_board(
            ctx,
            reservation_id=lone.reservation_id,
            new_peak_bytes=staging_projected_peak_bytes(60_000),
            now=NOW,
        )
        assert reval.decision.admitted, reval.decision
        released = await release_lone_board(ctx, reservation_id=lone.reservation_id)
        assert released is True
        # Storage-operation reserve / release.
        op = await reserve_storage_operation(ctx, kind="backfill", bytes=5 * MIB, now=NOW)
        assert op.admitted, op
        assert op.reservation_id is not None
        assert await release_storage_operation(ctx, reservation_id=op.reservation_id, now=NOW)
        # Snapshot, refresh, reconcile.
        async with role_factory() as session:
            snapshot = await storage_footprint_snapshot(session, now=NOW)
        assert snapshot is not None
        refreshed = await refresh_lone_footprint(ctx, now=NOW)
        assert refreshed is not None
        result = await reconcile_storage_budget(role_factory, now=NOW)
        assert result is not None
        # Eviction + prune on empty corpus complete without permission errors.
        report = await evict_closed_jobs(role_factory)
        assert report is not None
        prune_report = await prune_closed_job_occurrences(role_factory)
        assert prune_report is not None
    finally:
        if source_id is not None:
            async with su_factory() as session:
                await session.execute(
                    text("DELETE FROM storage_admission_reservation WHERE source_id = :sid"),
                    {"sid": source_id},
                )
                await session.execute(
                    text("DELETE FROM source WHERE id = :sid"), {"sid": source_id}
                )
                await session.execute(
                    text("DELETE FROM platform WHERE key = :key"),
                    {"key": platform_key},
                )
                await session.commit()
        await _restore(su_factory, snap)
        await role_engine.dispose()


async def test_deadlock_classified_and_contention_defers_clean(
    db_engine: AsyncEngine,
) -> None:
    role_engine = await _ensure_role(db_engine)
    su_factory = _factory(db_engine)
    role_factory = _factory(role_engine)
    snap = await _snapshot_budget(su_factory)
    source_id: UUID | None = None
    platform_key = ""
    try:
        async with su_factory() as session:
            source_id, platform_key = await _seed_source(session)
        await _set_budget(su_factory, measured_bytes=100 * MIB)
        ctx = AdmissionContext(
            session_factory=role_factory,
            worker_id="s60",
            claim_token="s60-token",
            config=AdmissionConfig(),
            approved_source_ids=[],
        )
        # Genuine 40P01 from inverted lock order (harness only): tx A holds
        # budget row, tx B holds retention_state row, each then wants the
        # other's row. PostgreSQL aborts one with deadlock_detected.
        async with role_factory() as a, role_factory() as b:
            await a.execute(text("SELECT id FROM storage_budget_state WHERE id = 1 FOR UPDATE"))
            await b.execute(
                text("SELECT task_kind FROM retention_state ORDER BY task_kind LIMIT 1 FOR UPDATE")
            )

            async def a_wants_b() -> None:
                await a.execute(
                    text(
                        "SELECT task_kind FROM retention_state "
                        "ORDER BY task_kind LIMIT 1 FOR UPDATE"
                    )
                )

            async def b_wants_a() -> None:
                await b.execute(text("SELECT id FROM storage_budget_state WHERE id = 1 FOR UPDATE"))

            results = await asyncio.gather(a_wants_b(), b_wants_a(), return_exceptions=True)
            errors = [r for r in results if isinstance(r, DBAPIError)]
            assert len(errors) == 1, results
            assert _is_timeout(errors[0]) is True
            await a.rollback()
            await b.rollback()
        # Product-path contention: budget lock held externally; reserve must
        # defer (fail closed), not crash, and charge nothing.
        before = await _reserved_counter(su_factory)
        async with su_factory() as holder:
            await holder.execute(
                text("SELECT id FROM storage_budget_state WHERE id = 1 FOR UPDATE")
            )
            result = await reserve_lone_board(
                ctx, source_id=source_id, candidate_postings=40_000, now=NOW
            )
            await holder.rollback()
        assert result.decision.admitted is False
        assert result.reservation_id is None
        assert await _reserved_counter(su_factory) == before
        async with su_factory() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM storage_admission_reservation WHERE source_id = :sid"
                    ),
                    {"sid": source_id},
                )
            ).scalar_one()
        assert int(rows) == 0
    finally:
        if source_id is not None:
            async with su_factory() as session:
                await session.execute(
                    text("DELETE FROM storage_admission_reservation WHERE source_id = :sid"),
                    {"sid": source_id},
                )
                await session.execute(
                    text("DELETE FROM source WHERE id = :sid"), {"sid": source_id}
                )
                await session.execute(
                    text("DELETE FROM platform WHERE key = :key"),
                    {"key": platform_key},
                )
                await session.commit()
        await _restore(su_factory, snap)
        await role_engine.dispose()
