"""DB tests for Gate A scheduler enqueue (Track E Phase 3, S-1 scheduler half).

enqueue_due_gated layers the storage policy over due-source selection:
normal/throttle/restrict/pause shapes, closure-confirming priority in
the pause shape, tier deferral with next_due_at stretch, and onboarding
pause reporting. Real-commit fixtures; the budget singleton is
snapshotted/restored and queue rows for test sources are cleaned up.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.db import Job, Source
from jobindex.db.enums import JobStatus, RefreshTier, TenantStatus, TransportClass
from jobindex.scheduler import enqueue_due, enqueue_due_gated

pytestmark = pytest.mark.db
MIB = 1024 * 1024
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _seed_source(
    session: AsyncSession,
    *,
    tier: RefreshTier = RefreshTier.WARM,
    validated: bool = True,
    due: bool = True,
) -> tuple[UUID, str]:
    platform_key = f"sched_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'Scheduler Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key=f"t-{uuid4().hex[:8]}",
            display_name="Scheduler Test Tenant",
            entry_url="https://sched.example.com/careers",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED if validated else TenantStatus.CANDIDATE,
            refresh_tier=tier,
            enabled=True,
            next_due_at=NOW - timedelta(hours=1) if due else NOW + timedelta(days=1),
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
    factory: async_sessionmaker[AsyncSession], *, measured_bytes: int, stale: bool = False
) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE storage_budget_state SET measured_db_bytes = :m, "
                "measured_at = :at, reserved_bytes = 0, "
                "relation_bytes = '{}'::jsonb, drift_bytes = 0, drift_at = NULL, "
                "updated_at = now() WHERE id = 1"
            ),
            {
                "m": measured_bytes,
                "at": NOW - timedelta(seconds=1000) if stale else NOW,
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
            for stmt in (
                "DELETE FROM serverless_task_queue WHERE source_id = :sid",
                "DELETE FROM storage_admission_reservation WHERE source_id = :sid",
                "DELETE FROM job_tombstone WHERE origin_source_id = :sid",
                "DELETE FROM change_event WHERE job_id IN "
                "(SELECT id FROM job WHERE origin_source_id = :sid)",
                "DELETE FROM job_occurrence WHERE source_id = :sid",
                "DELETE FROM fetch_run WHERE source_id = :sid",
                "UPDATE job SET merged_into_job_id = NULL, cluster_id = NULL "
                "WHERE origin_source_id = :sid",
                "DELETE FROM job_cluster WHERE canonical_job_id IN "
                "(SELECT id FROM job WHERE origin_source_id = :sid)",
                "DELETE FROM job WHERE origin_source_id = :sid",
                "DELETE FROM source WHERE id = :sid",
            ):
                await session.execute(text(stmt), {"sid": source_id, "key": platform_key})
            try:
                async with session.begin_nested():
                    await session.execute(
                        text("DELETE FROM platform WHERE key = :key"), {"key": platform_key}
                    )
            except DBAPIError:
                pass
        await session.execute(
            text(
                "UPDATE storage_budget_state SET epoch = :epoch, "
                "measured_db_bytes = :m, measured_at = :at, "
                "relation_bytes = CAST(:rb AS jsonb), reserved_bytes = :r, "
                "drift_bytes = :d, drift_at = :da, updated_at = now() WHERE id = 1"
            ),
            {
                "epoch": snap["epoch"],
                "m": snap["measured_db_bytes"],
                "at": snap["measured_at"],
                "rb": json.dumps(snap["relation_bytes"] or {}),
                "r": snap["reserved_bytes"],
                "d": snap["drift_bytes"],
                "da": snap["drift_at"],
            },
        )
        await session.commit()


async def _next_due(factory: async_sessionmaker[AsyncSession], source_id: UUID) -> datetime:
    async with factory() as session:
        return (
            await session.execute(
                text("SELECT next_due_at FROM source WHERE id = :sid"), {"sid": source_id}
            )
        ).scalar_one()


async def test_gated_normal_band_enqueues_all_tiers(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session, tier=RefreshTier.DORMANT))
            sources.append(await _seed_source(session, tier=RefreshTier.HOT))
        await _set_budget(factory, measured_bytes=100 * MIB)
        async with factory() as session:
            report = await enqueue_due_gated(session, now=NOW)
            await session.commit()
        assert report["band"] == "normal"
        # Subset assertions: the shared disposable DB may hold due
        # sources from sibling suites; ours must enqueue, none deferred.
        assert {str(s) for s, _ in sources} <= set(report["enqueued_source_ids"])
        deferred_ids = {d["source_id"] for d in report["deferred_sources"]}
        assert not ({str(s) for s, _ in sources} & deferred_ids)
        assert report["accounting_stale"] is False
        # Enqueued sources are never stretched.
        for source_id, _ in sources:
            assert await _next_due(factory, source_id) == NOW - timedelta(hours=1)
    finally:
        await _cleanup(factory, snap, sources)


async def test_gated_throttle_defers_cool_tiers(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session, tier=RefreshTier.HOT))
            sources.append(await _seed_source(session, tier=RefreshTier.COOL))
            sources.append(await _seed_source(session, tier=RefreshTier.DORMANT))
        await _set_budget(factory, measured_bytes=330 * MIB)
        async with factory() as session:
            report = await enqueue_due_gated(session, now=NOW)
            await session.commit()
        assert report["band"] == "throttle"
        assert str(sources[0][0]) in report["enqueued_source_ids"]
        assert str(sources[1][0]) not in report["enqueued_source_ids"]
        assert str(sources[2][0]) not in report["enqueued_source_ids"]
        deferred = {d["source_id"]: d for d in report["deferred_sources"]}
        assert deferred[str(sources[1][0])]["reason"] == "tier_deferred"
        assert deferred[str(sources[2][0])]["reason"] == "tier_deferred"
        # Stretch = max(now, next_due_at) + one tier interval (cool 24h).
        assert await _next_due(factory, sources[1][0]) == NOW + timedelta(hours=24)
        assert await _next_due(factory, sources[2][0]) == NOW + timedelta(hours=72)
    finally:
        await _cleanup(factory, snap, sources)


async def test_gated_pause_prioritizes_closure_confirming(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            # Cool source with a stale job: closure-confirming.
            sources.append(await _seed_source(session, tier=RefreshTier.COOL))
            sources.append(await _seed_source(session, tier=RefreshTier.HOT))
            sources.append(await _seed_source(session, tier=RefreshTier.WARM))
            stale = Job(
                id=uuid4(),
                origin_source_id=sources[0][0],
                origin_external_id="stale-1",
                title="Stale Role",
                company="Sched Co",
                company_normalized="sched co",
                content_hash=b"\x01" * 32,
                status=JobStatus.STALE,
                stale_since_at=NOW - timedelta(days=5),
            )
            session.add(stale)
            await session.commit()
        await _set_budget(factory, measured_bytes=370 * MIB)
        async with factory() as session:
            report = await enqueue_due_gated(session, now=NOW)
            await session.commit()
        assert report["band"] == "pause"
        assert report["policy"]["closure_priority"] is True
        enqueued = report["enqueued_source_ids"]
        assert enqueued[0] == str(sources[0][0])  # closure-confirming first
        assert str(sources[1][0]) in enqueued  # hot still enqueues
        deferred = {d["source_id"]: d for d in report["deferred_sources"]}
        assert deferred[str(sources[2][0])]["reason"] == "closure_priority_deferred"
    finally:
        await _cleanup(factory, snap, sources)


async def test_gated_stale_accounting_and_onboarding_pause(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session, tier=RefreshTier.HOT))
            sources.append(await _seed_source(session, tier=RefreshTier.HOT, validated=False))
        await _set_budget(factory, measured_bytes=100 * MIB, stale=True)
        async with factory() as session:
            report = await enqueue_due_gated(session, now=NOW)
            await session.commit()
        assert report["accounting_stale"] is True
        assert report["band"] == "pause"  # stale accounting fails closed to pause shape
        assert report["onboarding_paused"] is True
        deferred = {d["source_id"]: d for d in report["deferred_sources"]}
        assert deferred[str(sources[1][0])]["reason"] == "onboarding_paused"
        # Unvalidated sources are reported, never stretched or enqueued.
        assert await _next_due(factory, sources[1][0]) == NOW - timedelta(hours=1)
        assert str(sources[1][0]) not in report["enqueued_source_ids"]
    finally:
        await _cleanup(factory, snap, sources)


async def test_enqueue_due_ungated_contract_preserved(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session, tier=RefreshTier.DORMANT))
        await _set_budget(factory, measured_bytes=370 * MIB)
        async with factory() as session:
            inserted = await enqueue_due(session, now=NOW)
            await session.commit()
        assert str(sources[0][0]) in [t["source_id"] for t in inserted]
    finally:
        await _cleanup(factory, snap, sources)
