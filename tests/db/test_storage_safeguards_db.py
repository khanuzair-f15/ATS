"""DB tests for section 57 integration safeguards.

Three properties, all through real budget-lock transactions on
the shared singleton (run serially):

1. On-demand lone-footprint refreshes cannot indefinitely
   postpone full reconciliation: the full-reconcile clock is
   separate, refreshes never advance it, and admission fails
   closed at its bound until a full reconciliation stamps it.
2. Active reservations (admission, lone-board, storage-
   operation) stay conservatively accounted across epoch
   resets -- carried exactly once, never lost or double-counted;
   crash-expired reservations return their bytes exactly once.
3. Prefix-index backfill, staging and REINDEX maintenance draw
   on one accounted figure: individually affordable operations
   defer when their combination would exceed the budget.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.db import Source
from jobindex.db.enums import TenantStatus, TransportClass
from jobindex.db.retention import (
    MAINTENANCE_WORKSPACE_BYTES,
    AdmissionConfig,
    AdmissionContext,
    LoneDeferralReason,
    prefix_backfill_transient_bytes,
    reconcile_storage_budget,
    refresh_lone_footprint,
    release_lone_board,
    release_storage_operation,
    reserve_lone_board,
    reserve_storage_operation,
    storage_footprint_snapshot,
)

pytestmark = pytest.mark.db

MIB = 1024 * 1024
NOW = datetime(2026, 12, 10, 2, 30, tzinfo=UTC)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def _context(factory: async_sessionmaker[AsyncSession]) -> AdmissionContext:
    return AdmissionContext(
        session_factory=factory,
        worker_id="w-safeguards",
        claim_token="tok-safeguards",
        config=AdmissionConfig(),
        approved_source_ids=[],
    )


async def _seed_source(session: AsyncSession) -> tuple[UUID, str]:
    platform_key = f"safeguards_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'Safeguards Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key="safeguards_tenant",
            display_name="Safeguards Test Tenant",
            entry_url="https://safeguards.example.com/careers",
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


async def _set_budget(
    factory: async_sessionmaker[AsyncSession],
    *,
    measured_bytes: int,
    measured_at: datetime,
    reconcile_at: datetime | None,
    reserved_bytes: int = 0,
) -> None:
    relation_bytes: dict = {"_staging_bytes_at_measurement": 0}
    if reconcile_at is not None:
        relation_bytes["_full_reconcile"] = {
            "at": reconcile_at.isoformat(),
            "epoch": 1,
        }
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE storage_budget_state SET epoch = 1, "
                "measured_db_bytes = :measured, measured_at = :at, "
                "reserved_bytes = :reserved, "
                "relation_bytes = CAST(:rb AS jsonb), "
                "drift_bytes = 0, drift_at = NULL, updated_at = now() WHERE id = 1"
            ),
            {
                "measured": measured_bytes,
                "at": measured_at,
                "reserved": reserved_bytes,
                "rb": json.dumps(relation_bytes),
            },
        )
        await session.commit()


async def _cleanup(
    factory: async_sessionmaker[AsyncSession],
    snap: dict,
    sources: list[tuple[UUID, str]],
) -> None:
    async with factory() as session:
        for source_id, platform_key in sources:
            await session.execute(
                text("DELETE FROM storage_admission_reservation WHERE source_id = :sid"),
                {"sid": source_id},
            )
            await session.execute(
                text("DELETE FROM source WHERE id = :sid"), {"sid": source_id}
            )
            try:
                async with session.begin_nested():
                    await session.execute(
                        text("DELETE FROM platform WHERE key = :key"),
                        {"key": platform_key},
                    )
            except DBAPIError:
                pass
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


async def test_refresh_cannot_postpone_full_reconciliation(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        stale_at = NOW - timedelta(seconds=7200)
        await _set_budget(
            factory, measured_bytes=100 * MIB, measured_at=stale_at,
            reconcile_at=stale_at,
        )
        # Refresh genuinely re-measures and freshens the lone
        # clock, but the full-reconcile clock keeps its age.
        refreshed = await refresh_lone_footprint(ctx, now=NOW)
        assert refreshed is not None
        assert not refreshed.stale_for_lone(NOW, ctx.config)
        assert refreshed.full_reconcile_age_s == 7200
        assert refreshed.full_reconcile_stale(ctx.config)
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert not result.decision.admitted
        assert result.decision.reason is LoneDeferralReason.ACCOUNTING_STALE
        # Repeated refreshes do not move the reconcile clock.
        later = NOW + timedelta(seconds=600)
        refreshed = await refresh_lone_footprint(ctx, now=later)
        assert refreshed is not None
        assert refreshed.full_reconcile_age_s == 7800
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=later
        )
        assert not result.decision.admitted
        assert result.decision.reason is LoneDeferralReason.ACCOUNTING_STALE
        # A full reconciliation stamps the clock; admission resumes.
        await reconcile_storage_budget(factory, config=ctx.config, now=later)
        async with factory() as session:
            snapshot = await storage_footprint_snapshot(
                session, config=ctx.config, now=later
            )
        assert snapshot is not None
        assert snapshot.full_reconcile_age_s == 0
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=later
        )
        assert result.decision.admitted
        assert await release_lone_board(
            ctx, reservation_id=result.reservation_id, now=later
        )
    finally:
        await _cleanup(factory, snap, sources)


async def test_reservations_conserved_across_epoch_resets(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        await _set_budget(
            factory, measured_bytes=100 * MIB, measured_at=NOW, reconcile_at=NOW
        )
        lone = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert lone.decision.admitted
        op = await reserve_storage_operation(
            ctx, kind="prefix_backfill", bytes=10 * MIB, now=NOW
        )
        assert op.admitted and op.reservation_id is not None
        charged = lone.charged_bytes + 10 * MIB
        assert await _reserved_counter(factory) == charged
        # Epoch reset via refresh (genuine re-measure at +121 s):
        # both charges carried exactly once, drift exact.
        t1 = NOW + timedelta(seconds=121)
        refreshed = await refresh_lone_footprint(ctx, now=t1)
        assert refreshed is not None
        assert refreshed.outstanding_reservation_bytes == charged
        assert refreshed.counter_drift_bytes == 0
        assert await _reserved_counter(factory) == charged
        # Epoch reset via full reconciliation: same conservation.
        await reconcile_storage_budget(factory, config=ctx.config, now=t1)
        async with factory() as session:
            snapshot = await storage_footprint_snapshot(
                session, config=ctx.config, now=t1
            )
        assert snapshot is not None
        assert snapshot.outstanding_reservation_bytes == charged
        assert snapshot.counter_drift_bytes == 0
        # Crash-reclaimed: past the 300 s reservation TTL the
        # lone charge sweeps exactly once; the op charge (3600 s
        # TTL) remains.
        t2 = NOW + timedelta(seconds=301)
        refreshed = await refresh_lone_footprint(ctx, now=t2)
        assert refreshed is not None
        assert refreshed.outstanding_reservation_bytes == 10 * MIB
        assert await _reserved_counter(factory) == 10 * MIB
        # Releasing the swept reservation is an exactly-once
        # no-op for the counter (release returns True for
        # already-inactive rows by contract; bytes return once).
        assert await release_lone_board(
            ctx, reservation_id=lone.reservation_id, now=t2
        )
        assert await _reserved_counter(factory) == 10 * MIB
        assert await release_storage_operation(
            ctx, reservation_id=op.reservation_id, now=t2
        )
        assert await _reserved_counter(factory) == 0
    finally:
        await _cleanup(factory, snap, sources)


async def test_combined_operations_cannot_jointly_exceed_budget(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        await _set_budget(
            factory, measured_bytes=300 * MIB, measured_at=NOW, reconcile_at=NOW
        )
        backfill_bytes = prefix_backfill_transient_bytes(54_741)
        backfill = await reserve_storage_operation(
            ctx, kind="prefix_backfill", bytes=backfill_bytes, now=NOW
        )
        assert backfill.admitted
        # Staging a 25k board is individually affordable at
        # 300 MiB resident, but combined with the backfill
        # transient it exceeds usable headroom -> deferral.
        lone = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert not lone.decision.admitted
        assert lone.decision.reason is LoneDeferralReason.STORAGE_HEADROOM
        # Maintenance workspace borrows against the hard budget:
        # 300 + backfill + W stays inside 400 MiB -> admitted.
        maintenance = await reserve_storage_operation(
            ctx, kind="reindex_maintenance",
            bytes=MAINTENANCE_WORKSPACE_BYTES, now=NOW,
        )
        assert maintenance.admitted
        # A second backfill now exceeds even the combined usable
        # figure and defers with no charge.
        second = await reserve_storage_operation(
            ctx, kind="prefix_backfill", bytes=backfill_bytes, now=NOW
        )
        assert not second.admitted
        assert second.reason == "storage_headroom"
        assert await _reserved_counter(factory) == (
            backfill_bytes + MAINTENANCE_WORKSPACE_BYTES
        )
        # Releasing the backfill restores staging headroom.
        assert backfill.reservation_id is not None
        assert await release_storage_operation(
            ctx, reservation_id=backfill.reservation_id, now=NOW
        )
        lone = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert lone.decision.admitted
        assert await release_lone_board(
            ctx, reservation_id=lone.reservation_id, now=NOW
        )
        assert maintenance.reservation_id is not None
        assert await release_storage_operation(
            ctx, reservation_id=maintenance.reservation_id, now=NOW
        )
        assert await _reserved_counter(factory) == 0
    finally:
        await _cleanup(factory, snap, sources)


async def test_operation_expiry_returns_bytes_exactly_once(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        ctx = _context(factory)
        await _set_budget(
            factory, measured_bytes=100 * MIB, measured_at=NOW, reconcile_at=NOW
        )
        first = await reserve_storage_operation(
            ctx, kind="prefix_backfill", bytes=5 * MIB, ttl_s=60, now=NOW
        )
        assert first.admitted and first.reservation_id is not None
        assert await _reserved_counter(factory) == 5 * MIB
        # Worker dies; past TTL the next operation sweeps the
        # expired charge exactly once.
        t1 = NOW + timedelta(seconds=61)
        second = await reserve_storage_operation(
            ctx, kind="prefix_backfill", bytes=7 * MIB, now=t1
        )
        assert second.admitted
        assert await _reserved_counter(factory) == 7 * MIB
        # Releasing the swept id is a fenced no-op.
        assert not await release_storage_operation(
            ctx, reservation_id=first.reservation_id, now=t1
        )
        assert await _reserved_counter(factory) == 7 * MIB
        assert second.reservation_id is not None
        assert await release_storage_operation(
            ctx, reservation_id=second.reservation_id, now=t1
        )
        assert not await release_storage_operation(
            ctx, reservation_id=second.reservation_id, now=t1
        )
        assert await _reserved_counter(factory) == 0
    finally:
        await _cleanup(factory, snap, sources)
