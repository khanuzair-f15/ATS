"""DB tests for S-1 admission accounting (Track E Phase 3, T-S1-01..10).

Real-commit fixtures throughout: admission is reserve -> persist ->
true-up -> delta across separate transactions, so savepoint isolation
cannot exercise it. The storage_budget_state singleton is snapshotted
before each test and restored in cleanup; reservations/tombstones for
test sources are deleted in FK order. Run this file serially (the
singleton is shared state by design).
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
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
    DeferredReason,
    apply_reservation_delta,
    estimate_admission_bytes,
    finalize_admission,
    reconcile_storage_budget,
    release_reservation,
    reserve_admission,
    true_up_reservation,
)
from jobindex.settings import get_settings

pytestmark = pytest.mark.db

MIB = 1024 * 1024
MARGINAL = estimate_admission_bytes(
    new_jobs=1, new_occurrences=1, deferred=0, accepted_count=1, config=AdmissionConfig()
)
DEFERRED_MARGINAL = estimate_admission_bytes(
    new_jobs=0, new_occurrences=0, deferred=1, accepted_count=1, config=AdmissionConfig()
)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _seed_source(session: AsyncSession, *, tier: str = "warm") -> tuple[UUID, str]:
    platform_key = f"adm_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'Admission Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key="admission_tenant",
            display_name="Admission Test Tenant",
            entry_url="https://admission.example.com/careers",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
            refresh_tier=tier,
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
    epoch: int = 1,
) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE storage_budget_state SET epoch = :epoch, "
                "measured_db_bytes = :measured, measured_at = :at, "
                "reserved_bytes = :reserved, relation_bytes = '{}'::jsonb, "
                "drift_bytes = 0, drift_at = NULL, updated_at = now() WHERE id = 1"
            ),
            {
                "epoch": epoch,
                "measured": measured_bytes,
                "at": measured_at,
                "reserved": reserved_bytes,
            },
        )
        await session.commit()


async def _restore_budget(factory: async_sessionmaker[AsyncSession], snap: dict) -> None:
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


async def _cleanup(
    factory: async_sessionmaker[AsyncSession],
    snap: dict,
    sources: list[tuple[UUID, str]],
) -> None:
    async with factory() as session:
        for source_id, platform_key in sources:
            for stmt in (
                "DELETE FROM storage_admission_reservation WHERE source_id = :sid",
                "DELETE FROM job_tombstone WHERE origin_source_id = :sid",
                "DELETE FROM change_event WHERE job_id IN "
                "(SELECT id FROM job WHERE origin_source_id = :sid)",
                "DELETE FROM job_occurrence WHERE source_id = :sid",
                "DELETE FROM fetch_run WHERE source_id = :sid",
                "UPDATE job j SET merged_into_job_id = NULL, cluster_id = NULL "
                "FROM job o WHERE j.merged_into_job_id = o.id "
                "AND o.origin_source_id = :sid",
                "UPDATE job j SET cluster_id = NULL FROM job_cluster c "
                "JOIN job o ON o.id = c.canonical_job_id "
                "WHERE j.cluster_id = c.id AND o.origin_source_id = :sid",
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
                "UPDATE retention_state SET run_id = NULL, claim_token = NULL, "
                "lease_until = NULL, cursor_at = NULL, cursor_id = NULL, "
                "batch_size = 50, pause_ms = 250, consecutive_clean = 0, "
                "ewma_ms_per_row = NULL, batch_seq = 0, run_started_at = NULL "
                "WHERE task_kind IN ('p1_evict', 'tombstone_shed')"
            )
        )
        await session.execute(
            text(
                "DELETE FROM retention_batch_log "
                "WHERE task_kind IN ('p1_evict', 'tombstone_shed')"
            )
        )
        await session.commit()
    await _restore_budget(factory, snap)
    async with factory() as session:
        row = (
            await session.execute(
                text("SELECT reserved_bytes FROM storage_budget_state WHERE id = 1")
            )
        ).one()
        assert int(row.reserved_bytes) == int(snap["reserved_bytes"])


def _context(
    factory: async_sessionmaker[AsyncSession],
    *,
    config: AdmissionConfig | None = None,
    worker_id: str = "w1",
    claim_token: str | None = None,
) -> AdmissionContext:
    return AdmissionContext(
        session_factory=factory,
        worker_id=worker_id,
        claim_token=claim_token,
        config=config or AdmissionConfig(source_quota_bytes_override=10**12),
        approved_source_ids=[],
    )


async def _budget_row(factory: async_sessionmaker[AsyncSession]) -> dict:
    async with factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT epoch, measured_db_bytes, reserved_bytes, measured_at "
                    "FROM storage_budget_state WHERE id = 1"
                )
            )
        ).one()
        return dict(row._mapping)


async def _reservation_row(factory: async_sessionmaker[AsyncSession], rid: int) -> dict:
    async with factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT state, est_bytes, actual_bytes, delta_applied_at, epoch "
                    "FROM storage_admission_reservation WHERE id = :rid"
                ),
                {"rid": rid},
            )
        ).one()
        return dict(row._mapping)


async def test_t_s1_01_concurrent_admission_race(db_engine) -> None:
    """8 workers, headroom fits exactly 3: admitted == 3, rest deferred.

    The Gate A ceiling binds admitted job bytes; deferred tombstone
    charges are budget-visible in reserved_bytes on top of it (S-2
    sub-budget bounds tombstone growth; T-S2-03).
    """
    engine = create_async_engine(
        get_settings().database_url, pool_size=10, max_overflow=0, pool_pre_ping=False
    )
    factory = _factory(engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        cfg = AdmissionConfig(source_quota_bytes_override=10**12)
        now = datetime.now(UTC)
        await _set_budget(
            factory, measured_bytes=cfg.usable_bytes - 3 * MARGINAL, measured_at=now
        )
        async with factory() as session:
            deadlocks_before = int(
                (
                    await session.execute(
                        text(
                            "SELECT deadlocks FROM pg_stat_database "
                            "WHERE datname = current_database()"
                        )
                    )
                ).scalar_one()
            )

        async def worker(i: int):
            ctx = _context(factory, config=cfg, worker_id=f"w{i}")
            return await reserve_admission(
                ctx, source_id=source_id, fetch_run_id=None, external_ids=[f"ext-{i}"]
            )

        plans = await asyncio.gather(*(worker(i) for i in range(8)))
        admitted = [p for p in plans if p.est_new_jobs == 1]
        deferred = [p for p in plans if p.est_new_jobs == 0]
        assert len(admitted) == 3
        assert len(deferred) == 5
        for plan in deferred:
            (decision,) = plan.decisions.values()
            assert decision.reason is DeferredReason.GLOBAL_BUDGET
        budget = await _budget_row(factory)
        admitted_bytes = sum(p.est_bytes for p in admitted)
        assert int(budget["measured_db_bytes"]) + admitted_bytes <= cfg.usable_bytes
        # Deferred charges are charged to the ledger (budget-visible).
        assert int(budget["reserved_bytes"]) == admitted_bytes + 5 * DEFERRED_MARGINAL
        async with factory() as session:
            deadlocks_after = int(
                (
                    await session.execute(
                        text(
                            "SELECT deadlocks FROM pg_stat_database "
                            "WHERE datname = current_database()"
                        )
                    )
                ).scalar_one()
            )
        assert deadlocks_after == deadlocks_before
    finally:
        await _cleanup(factory, snap, sources)
        await engine.dispose()


async def test_t_s1_02_reservation_expiry_sweep(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        now = datetime.now(UTC)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=now)
        cfg = AdmissionConfig(source_quota_bytes_override=10**12, reservation_ttl_s=60)
        ctx = _context(factory, config=cfg)
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["a"], now=now
        )
        assert plan.reservation_id is not None and plan.est_new_jobs == 1
        budget = await _budget_row(factory)
        assert int(budget["reserved_bytes"]) == plan.est_bytes
        # Worker dies before persist; after TTL the next reserve sweeps.
        later = now + timedelta(seconds=120)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=later,
                          reserved_bytes=plan.est_bytes)
        plan2 = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["b"], now=later
        )
        assert plan2.est_new_jobs == 1
        row = await _reservation_row(factory, plan.reservation_id)
        assert row["state"] == "expired"
        budget = await _budget_row(factory)
        assert int(budget["reserved_bytes"]) == plan2.est_bytes
    finally:
        await _cleanup(factory, snap, sources)


async def test_t_s1_05_true_up_exactly_once(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        now = datetime.now(UTC)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=now)
        ctx = _context(factory, claim_token="tok-1")
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["a", "b"]
        )
        assert plan.est_new_jobs == 2
        async with factory() as session:
            assert await true_up_reservation(
                session, plan, actual_new_jobs=1, actual_new_occurrences=1,
                actual_deferred=1, accepted_count=2,
            )
            # Second true-up matches zero rows (fenced state transition).
            assert not await true_up_reservation(
                session, plan, actual_new_jobs=1, actual_new_occurrences=1,
                actual_deferred=1, accepted_count=2,
            )
            await session.commit()
        assert await apply_reservation_delta(ctx, plan)
        budget = await _budget_row(factory)
        expected_actual = estimate_admission_bytes(
            new_jobs=1, new_occurrences=1, deferred=1, accepted_count=2,
            config=plan.config,
        )
        assert int(budget["reserved_bytes"]) == expected_actual
        # Double delta application is a no-op.
        assert await apply_reservation_delta(ctx, plan)
        budget = await _budget_row(factory)
        assert int(budget["reserved_bytes"]) == expected_actual
        # Wrong claim token cannot true up a fresh reservation.
        plan2 = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["c"]
        )
        async with factory() as session:
            plan2.claim_token = "wrong-token"
            assert not await true_up_reservation(
                session, plan2, actual_new_jobs=1, actual_new_occurrences=1,
                actual_deferred=0, accepted_count=1,
            )
            await session.rollback()
        plan2.claim_token = "tok-1"
        assert await release_reservation(ctx, plan2)
    finally:
        await _cleanup(factory, snap, sources)


async def test_t_s1_06_same_source_serialization(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        now = datetime.now(UTC)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=now)
        cfg = AdmissionConfig(
            source_quota_bytes_override=MARGINAL + DEFERRED_MARGINAL
        )
        ctx = _context(factory, config=cfg)
        first = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["a"]
        )
        assert first.est_new_jobs == 1
        second = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["b"]
        )
        # Second decision observes the first reservation in both
        # global accounted bytes and source in-flight accounting.
        assert second.source_inflight_bytes == first.est_bytes
        assert second.accounted_before_bytes == 10 * MIB + first.est_bytes
        assert second.est_new_jobs == 0
        assert second.decisions["b"].reason is DeferredReason.SOURCE_QUOTA
    finally:
        await _cleanup(factory, snap, sources)


async def test_t_s1_07_persist_rollback_releases(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        now = datetime.now(UTC)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=now)
        ctx = _context(factory)
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["a"]
        )
        assert plan.est_new_jobs == 1
        # Persist transaction aborts after reserve: caller releases.
        assert await finalize_admission(ctx, plan, committed=False)
        row = await _reservation_row(factory, plan.reservation_id)
        assert row["state"] == "released"
        budget = await _budget_row(factory)
        assert int(budget["reserved_bytes"]) == 0
        async with factory() as session:
            jobs = int(
                (
                    await session.execute(
                        text("SELECT count(*) FROM job WHERE origin_source_id = :sid"),
                        {"sid": source_id},
                    )
                ).scalar_one()
            )
        assert jobs == 0
    finally:
        await _cleanup(factory, snap, sources)


async def test_t_s1_08_quota_vs_budget_binding(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        now = datetime.now(UTC)
        # Case 1: source quota binds first.
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=now)
        cfg = AdmissionConfig(source_quota_bytes_override=DEFERRED_MARGINAL)
        plan = await reserve_admission(
            _context(factory, config=cfg),
            source_id=source_id, fetch_run_id=None, external_ids=["a"],
        )
        assert plan.decisions["a"].reason is DeferredReason.SOURCE_QUOTA
        assert plan.source_count_ms >= 0  # per-source count cost recorded
        assert await release_reservation(_context(factory, config=cfg), plan)
        # Case 2: global ceiling binds first.
        cfg2 = AdmissionConfig(source_quota_bytes_override=10**12)
        await _set_budget(
            factory,
            measured_bytes=cfg2.usable_bytes - DEFERRED_MARGINAL,
            measured_at=now,
        )
        plan2 = await reserve_admission(
            _context(factory, config=cfg2),
            source_id=source_id, fetch_run_id=None, external_ids=["b"],
        )
        assert plan2.decisions["b"].reason is DeferredReason.GLOBAL_BUDGET
    finally:
        await _cleanup(factory, snap, sources)


async def test_counter_corruption_fails_closed_then_self_heals(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        now = datetime.now(UTC)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=now)
        ctx = _context(factory)
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["a"]
        )
        assert plan.est_new_jobs == 1
        # Corrupt the counter by +5 MiB: next admission fails closed.
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE storage_budget_state "
                    "SET reserved_bytes = reserved_bytes + :d WHERE id = 1"
                ),
                {"d": 5 * MIB},
            )
            await session.commit()
        plan2 = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["b"]
        )
        assert plan2.accounting_stale is True
        assert plan2.decisions["b"].reason is DeferredReason.ACCOUNTING_STALE
        # Reconciliation self-heals the counter to the ledger sum.
        result = await reconcile_storage_budget(factory, now=now)
        assert result.counter_disagreement_bytes == 5 * MIB
        budget = await _budget_row(factory)
        assert int(budget["reserved_bytes"]) == result.reserved_after_bytes
        plan3 = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["c"], now=now
        )
        assert plan3.accounting_stale is False
        assert plan3.est_new_jobs == 1
    finally:
        await _cleanup(factory, snap, sources)


async def test_e_r01_retained_uses_conservative_basis(db_engine) -> None:
    """E-R01: source-retained estimate uses the conservative basis.

    Seeds 100 retained jobs+occurrences, then sets a source quota
    that the pre-Phase-4 raw retained sum (100*2026 + 100*771 =
    279,700 B) would fit one more marginal into, but the
    conservative retained estimate (safety factor over job + skill
    planning + occurrence + change event) does not. Admission must
    defer on source quota and report the conservative retained
    figure, which itself covers the measured 4,857.856 B/posting
    slope for the retained stock.
    """
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        run_id = uuid4()
        async with factory() as session:
            await session.execute(
                text(
                    "INSERT INTO fetch_run (id, source_id, started_at, worker_id, "
                    "listing_complete) VALUES (:id, :sid, now(), 'e-r01', true)"
                ),
                {"id": run_id, "sid": source_id},
            )
            await session.execute(
                text(
                    "INSERT INTO job (id, origin_source_id, origin_external_id, title, "
                    "company, company_normalized, city_raw, region_raw, country_code, "
                    "location_raw, content_hash, description_hash, status) "
                    "SELECT gen_random_uuid(), :sid, 'r-' || g, 'Role ' || g, "
                    "'Company ' || g, 'company ' || g, 'Austin', 'TX', 'US', "
                    "'Austin, TX, US', decode(md5(g::text) || md5((g+7)::text), 'hex'), "
                    "decode(md5((g+13)::text) || md5((g+17)::text), 'hex'), 'open' "
                    "FROM generate_series(1, 100) AS g"
                ),
                {"sid": source_id},
            )
            await session.execute(
                text(
                    "INSERT INTO job_occurrence (id, job_id, source_id, external_id, "
                    "source_url, apply_urls, title_as_posted, location_as_posted, "
                    "fetch_run_id, last_seen_at, is_live) "
                    "SELECT gen_random_uuid(), j.id, :sid, j.origin_external_id, "
                    "'https://admission.example.com/jobs/' || j.origin_external_id, "
                    "ARRAY['https://admission.example.com/jobs/' || j.origin_external_id], "
                    "j.title, 'Austin, TX, US', :run, now(), true FROM job j "
                    "WHERE j.origin_source_id = :sid"
                ),
                {"sid": source_id, "run": run_id},
            )
            await session.commit()
        now = datetime.now(UTC)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=now)
        raw_retained_old_basis = 100 * 2026 + 100 * 771
        cfg = AdmissionConfig(
            source_quota_bytes_override=raw_retained_old_basis + MARGINAL
        )
        plan = await reserve_admission(
            _context(factory, config=cfg),
            source_id=source_id, fetch_run_id=None, external_ids=["new-1"],
        )
        # ceil((100*(2026+194+416) + 100*771) * 1.55) = 528,085
        # (194 = Gate 5 frozen skill charge, 2026-12-11, file 56).
        assert plan.source_retained_est_bytes == 528_085
        assert plan.source_retained_est_bytes >= 100 * 4857.856
        assert plan.est_new_jobs == 0
        assert plan.decisions["new-1"].reason is DeferredReason.SOURCE_QUOTA
    finally:
        await _cleanup(factory, snap, sources)


async def test_e_r01_concurrent_reservations_cover_measured_slope(db_engine) -> None:
    """E-R01: concurrent batch reservations cover the measured slope.

    Six concurrent workers each reserve a 10-posting batch on one
    source. Every reservation (and its true-up actual) must cover
    10 x 4,927.488 B (Phase 3 batch-1 measured slope, disposable
    PG16) and the ledger sum must equal the budget counter.
    """
    engine = create_async_engine(
        get_settings().database_url, pool_size=10, max_overflow=0, pool_pre_ping=False
    )
    factory = _factory(engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        now = datetime.now(UTC)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=now)
        cfg = AdmissionConfig(source_quota_bytes_override=10**12)
        batch_est = estimate_admission_bytes(
            new_jobs=10, new_occurrences=10, deferred=0, accepted_count=10, config=cfg
        )
        assert batch_est >= 10 * 4927.488

        async def worker(i: int):
            ctx = _context(factory, config=cfg, worker_id=f"e-r01-w{i}")
            plan = await reserve_admission(
                ctx, source_id=source_id, fetch_run_id=None,
                external_ids=[f"w{i}-p{j}" for j in range(10)],
            )
            async with factory() as session:
                ok = await true_up_reservation(
                    session, plan, actual_new_jobs=10, actual_new_occurrences=10,
                    actual_deferred=0, accepted_count=10,
                )
                await session.commit()
            assert ok
            assert await finalize_admission(ctx, plan, committed=True)
            return plan

        plans = await asyncio.gather(*(worker(i) for i in range(6)))
        for plan in plans:
            assert plan.est_new_jobs == 10
            assert plan.est_bytes == batch_est
            assert plan.actual_bytes == batch_est
            assert plan.actual_bytes >= 10 * 4927.488
        budget = await _budget_row(factory)
        assert int(budget["reserved_bytes"]) == 6 * batch_est
        assert int(budget["reserved_bytes"]) >= 60 * 4927.488
    finally:
        await _cleanup(factory, snap, sources)
        await engine.dispose()


async def test_t_s1_10_concurrent_admission_and_reconcile_no_deadlock(db_engine) -> None:
    """Bounded Phase 3 slice of T-S1-10 (combined gate is Phase 4)."""
    engine = create_async_engine(
        get_settings().database_url, pool_size=10, max_overflow=0, pool_pre_ping=False
    )
    factory = _factory(engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
            sources.append(await _seed_source(session))
        now = datetime.now(UTC)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=now)
        async with factory() as session:
            deadlocks_before = int(
                (
                    await session.execute(
                        text(
                            "SELECT deadlocks FROM pg_stat_database "
                            "WHERE datname = current_database()"
                        )
                    )
                ).scalar_one()
            )

        async def admit(i: int):
            ctx = _context(factory, worker_id=f"w{i}")
            sid = sources[i % 2][0]
            plan = await reserve_admission(
                ctx, source_id=sid, fetch_run_id=None, external_ids=[f"e{i}"]
            )
            async with factory() as session:
                ok = await true_up_reservation(
                    session, plan, actual_new_jobs=plan.est_new_jobs,
                    actual_new_occurrences=plan.est_new_occurrences,
                    actual_deferred=plan.est_deferred, accepted_count=1,
                )
                await session.commit()
            assert ok
            assert await finalize_admission(ctx, plan, committed=True)

        async def reconcile_loop():
            for _ in range(3):
                await reconcile_storage_budget(factory)

        await asyncio.gather(
            *(admit(i) for i in range(6)), reconcile_loop()
        )
        async with factory() as session:
            deadlocks_after = int(
                (
                    await session.execute(
                        text(
                            "SELECT deadlocks FROM pg_stat_database "
                            "WHERE datname = current_database()"
                        )
                    )
                ).scalar_one()
            )
        assert deadlocks_after == deadlocks_before
    finally:
        await _cleanup(factory, snap, sources)
        await engine.dispose()
