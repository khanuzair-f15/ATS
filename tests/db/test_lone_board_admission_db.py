"""DB tests for E-R08 storage-aware lone-board admission (Option (a)).

Real-commit fixtures: lone-board reserve/revalidate/release are
separate transactions serialized on the budget singleton, so
savepoint isolation cannot exercise them. Resident corpus sizes
are seeded through storage_budget_state.measured_db_bytes (the
S-1 size cache is the authoritative resident input by design);
board classes 25k/40k/60k/100k use the B37 charge formula.
Run serially (the singleton is shared state by design).
"""

from __future__ import annotations

import asyncio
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
    AdmissionConfig,
    AdmissionContext,
    LoneDeferralReason,
    release_lone_board,
    reserve_lone_board,
    revalidate_lone_board,
    staging_projected_peak_bytes,
    storage_footprint_snapshot,
)

pytestmark = pytest.mark.db

MIB = 1024 * 1024
NOW = datetime(2026, 12, 9, 22, 30, tzinfo=UTC)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def _context(
    factory: async_sessionmaker[AsyncSession],
    *,
    worker_id: str = "w1",
    claim_token: str | None = None,
) -> AdmissionContext:
    return AdmissionContext(
        session_factory=factory,
        worker_id=worker_id,
        claim_token=claim_token or f"tok-{worker_id}",
        config=AdmissionConfig(),
        approved_source_ids=[],
    )


async def _seed_source(session: AsyncSession) -> tuple[UUID, str]:
    platform_key = f"lone_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'Lone Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key="lone_tenant",
            display_name="Lone Test Tenant",
            entry_url="https://lone.example.com/careers",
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
    reserved_bytes: int = 0,
) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE storage_budget_state SET epoch = 1, "
                "measured_db_bytes = :measured, measured_at = :at, "
                "reserved_bytes = :reserved, relation_bytes = '{}'::jsonb, "
                "drift_bytes = 0, drift_at = NULL, updated_at = now() WHERE id = 1"
            ),
            {"measured": measured_bytes, "at": measured_at, "reserved": reserved_bytes},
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


async def test_lone_board_matrix_resident_sizes(db_engine: AsyncEngine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        classes = (25_000, 40_000, 60_000, 100_000)
        # Small resident (100 MiB): every class admits; 40k+ are
        # lone exceptions above the 30 MiB envelope.
        await _set_budget(factory, measured_bytes=100 * MIB, measured_at=NOW)
        for postings in classes:
            result = await reserve_lone_board(
                ctx, source_id=source_id, candidate_postings=postings, now=NOW
            )
            assert result.decision.admitted, (postings, result.decision)
            assert result.decision.lone_exception is (postings > 30_570)
            assert result.charged_bytes == staging_projected_peak_bytes(postings)
            assert await release_lone_board(
                ctx, reservation_id=result.reservation_id, now=NOW
            )
        assert await _reserved_counter(factory) == 0
        # Medium (250 MiB): 100k exceeds usable headroom even
        # cleared -> oversized_blocked with the supported boundary.
        await _set_budget(factory, measured_bytes=250 * MIB, measured_at=NOW)
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=100_000, now=NOW
        )
        assert not result.decision.admitted
        assert result.decision.reason is LoneDeferralReason.OVERSIZED_BLOCKED
        assert result.decision.supported_max_postings == (90 * MIB) // 1029
        assert result.reservation_id is None
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=60_000, now=NOW
        )
        assert result.decision.admitted
        assert await release_lone_board(
            ctx, reservation_id=result.reservation_id, now=NOW
        )
        # Near capacity (320 MiB) and E-cap corpus (362.4 MiB):
        # nothing admits through the lone path, including where
        # 400 MiB hard headroom alone would fit the board.
        for resident in (320 * MIB, int(362.4 * MIB)):
            await _set_budget(factory, measured_bytes=resident, measured_at=NOW)
            result = await reserve_lone_board(
                ctx, source_id=source_id, candidate_postings=25_000, now=NOW
            )
            assert not result.decision.admitted
            assert result.decision.reason is LoneDeferralReason.OVERSIZED_BLOCKED
        assert await _reserved_counter(factory) == 0
    finally:
        await _cleanup(factory, snap, sources)


async def test_lone_board_concurrent_workers_cannot_double_reserve(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _set_budget(factory, measured_bytes=250 * MIB, measured_at=NOW)
        ctx1 = _context(factory, worker_id="w1", claim_token="tok-1")
        ctx2 = _context(factory, worker_id="w2", claim_token="tok-2")
        # Two 60k boards (58.9 MiB each) race for 90 MiB headroom:
        # exactly one reserves; the other defers storage_headroom
        # (it fits once the winner clears -- retryable, not blocked).
        r1, r2 = await asyncio.gather(
            reserve_lone_board(ctx1, source_id=source_id, candidate_postings=60_000, now=NOW),
            reserve_lone_board(ctx2, source_id=source_id, candidate_postings=60_000, now=NOW),
        )
        admitted = [r for r in (r1, r2) if r.decision.admitted]
        deferred = [r for r in (r1, r2) if not r.decision.admitted]
        assert len(admitted) == 1 and len(deferred) == 1
        assert deferred[0].decision.reason is LoneDeferralReason.STORAGE_HEADROOM
        assert await _reserved_counter(factory) == staging_projected_peak_bytes(60_000)
        # Eventual progress: after the winner releases, the
        # deferred board admits on retry.
        winner_ctx = ctx1 if r1.decision.admitted else ctx2
        loser_ctx = ctx2 if r1.decision.admitted else ctx1
        assert await release_lone_board(
            winner_ctx, reservation_id=admitted[0].reservation_id, now=NOW
        )
        retry = await reserve_lone_board(
            loser_ctx, source_id=source_id, candidate_postings=60_000, now=NOW
        )
        assert retry.decision.admitted
        assert await release_lone_board(
            loser_ctx, reservation_id=retry.reservation_id, now=NOW
        )
    finally:
        await _cleanup(factory, snap, sources)


async def test_lone_board_fail_closed_stale_drift_and_snapshot(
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
        # Snapshot interface (B48): resident + outstanding +
        # measured_at read back from the S-1 singleton.
        await _set_budget(factory, measured_bytes=100 * MIB, measured_at=NOW)
        async with factory() as session:
            snapshot = await storage_footprint_snapshot(session, now=NOW)
        assert snapshot is not None
        assert snapshot.resident_bytes == 100 * MIB
        assert snapshot.outstanding_reservation_bytes == 0
        assert snapshot.measured_at == NOW
        assert snapshot.reliable
        # 121 s old: lone path fails closed (general 900 s bound
        # would still be fresh).
        await _set_budget(
            factory, measured_bytes=100 * MIB,
            measured_at=NOW - timedelta(seconds=121),
        )
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert not result.decision.admitted
        assert result.decision.reason is LoneDeferralReason.ACCOUNTING_STALE
        # Counter drift >1 MiB: fail closed.
        await _set_budget(
            factory, measured_bytes=100 * MIB, measured_at=NOW,
            reserved_bytes=2 * MIB,
        )
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert not result.decision.admitted
        assert result.decision.reason is LoneDeferralReason.ACCOUNTING_STALE
        assert await _reserved_counter(factory) == 2 * MIB  # untouched
    finally:
        await _cleanup(factory, snap, sources)


async def test_lone_board_growth_revalidation_and_release(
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
        await _set_budget(factory, measured_bytes=250 * MIB, measured_at=NOW)
        # Declared 25k admits; growth to 60k re-charges within
        # headroom (own charge + remaining headroom).
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert result.decision.admitted
        rid = result.reservation_id
        grown = await revalidate_lone_board(
            ctx, reservation_id=rid,
            new_peak_bytes=staging_projected_peak_bytes(60_000), now=NOW,
        )
        assert grown.decision.admitted
        assert grown.charged_bytes == staging_projected_peak_bytes(60_000)
        assert await _reserved_counter(factory) == grown.charged_bytes
        # Growth to 100k exceeds usable headroom even cleared:
        # deferred oversized_blocked, existing charge retained.
        blocked = await revalidate_lone_board(
            ctx, reservation_id=rid,
            new_peak_bytes=staging_projected_peak_bytes(100_000), now=NOW,
        )
        assert not blocked.decision.admitted
        assert blocked.decision.reason is LoneDeferralReason.OVERSIZED_BLOCKED
        assert blocked.charged_bytes == staging_projected_peak_bytes(60_000)
        assert await _reserved_counter(factory) == grown.charged_bytes
        # Release is fenced and exactly-once; counter returns to 0.
        assert await release_lone_board(ctx, reservation_id=rid, now=NOW)
        assert await _reserved_counter(factory) == 0
        assert await release_lone_board(ctx, reservation_id=rid, now=NOW)
        # Crash boundedness: an abandoned reservation expires and
        # its headroom is reclaimable by the next reserve's sweep.
        crashed = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=60_000,
            ttl_s=300, now=NOW,
        )
        assert crashed.decision.admitted
        later = NOW + timedelta(seconds=400)
        await _set_budget(
            factory, measured_bytes=250 * MIB, measured_at=later,
            reserved_bytes=crashed.charged_bytes,
        )
        reclaimed = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=60_000, now=later
        )
        assert reclaimed.decision.admitted
        assert await _reserved_counter(factory) == reclaimed.charged_bytes
        assert await release_lone_board(
            ctx, reservation_id=reclaimed.reservation_id, now=later
        )
    finally:
        await _cleanup(factory, snap, sources)
