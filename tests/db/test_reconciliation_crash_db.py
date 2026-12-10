"""G6 crash-injection tests for reservation reconciliation (Phase 4).

Each test kills the admission lifecycle at a different point —
mid-reserve, mid-persist, after persist commit but before the delta
micro-transaction, mid-finalize (task cancellation while blocked on
the budget lock), and across an epoch rollover with in-flight
reservations — then asserts the accounting invariant: zero phantom
accounted bytes and ledger sum == reserved counter after reconcile.

Crash simulation is deterministic: uncommitted-transaction rollback
for pre-commit crashes, asyncio cancellation against a held budget
lock for the finalize crash. No sleeps decide outcomes; lock-wait
polling only synchronizes the cancellation point.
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
    apply_reservation_delta,
    finalize_admission,
    reconcile_storage_budget,
    reserve_admission,
    true_up_reservation,
)

pytestmark = pytest.mark.db
MIB = 1024 * 1024

_LEDGER_SQL = text(
    """
    SELECT coalesce(sum(CASE
        WHEN state = 'active' THEN est_bytes
        WHEN delta_applied_at IS NOT NULL THEN actual_bytes
        ELSE est_bytes END), 0)
    FROM storage_admission_reservation
    WHERE epoch = :epoch AND state IN ('active', 'committed')
    """
)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def _ctx(factory: async_sessionmaker[AsyncSession], **cfg) -> AdmissionContext:
    return AdmissionContext(
        session_factory=factory,
        worker_id="g6-crash-test",
        config=AdmissionConfig(source_quota_bytes_override=10**12, **cfg),
        approved_source_ids=[],
    )


async def _seed_source(session: AsyncSession) -> tuple[UUID, str]:
    platform_key = f"g6_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'G6 Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key="g6_tenant",
            display_name="G6 Test Tenant",
            entry_url="https://g6.example.com/careers",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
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
                "DELETE FROM fetch_run WHERE source_id = :sid",
                "DELETE FROM source WHERE id = :sid",
            ):
                await session.execute(text(stmt), {"sid": source_id})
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


async def _sync_budget_to_physical(factory: async_sessionmaker[AsyncSession]) -> None:
    async with factory() as session:
        size = int(
            (
                await session.execute(text("SELECT pg_database_size(current_database())"))
            ).scalar_one()
        )
        await session.execute(
            text(
                "UPDATE storage_budget_state SET measured_db_bytes = :m, "
                "measured_at = :at, reserved_bytes = 0, "
                "relation_bytes = '{}'::jsonb, drift_bytes = 0, drift_at = NULL, "
                "updated_at = now() WHERE id = 1"
            ),
            {"m": size, "at": datetime.now(UTC)},
        )
        await session.commit()


async def _counter_and_ledger(
    factory: async_sessionmaker[AsyncSession],
) -> tuple[int, int, int]:
    """(reserved_bytes counter, ledger sum for current epoch, epoch)."""
    async with factory() as session:
        row = (
            await session.execute(
                text("SELECT epoch, reserved_bytes FROM storage_budget_state WHERE id = 1")
            )
        ).one()
        ledger = int((await session.execute(_LEDGER_SQL, {"epoch": int(row.epoch)})).scalar_one())
        return int(row.reserved_bytes), ledger, int(row.epoch)


async def _reservation(
    factory: async_sessionmaker[AsyncSession], reservation_id: int
) -> dict | None:
    async with factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT state, epoch, est_bytes, actual_bytes, delta_applied_at "
                    "FROM storage_admission_reservation WHERE id = :rid"
                ),
                {"rid": reservation_id},
            )
        ).first()
        return dict(row._mapping) if row is not None else None


async def _wait_until_blocked_or_done(
    factory: async_sessionmaker[AsyncSession], task: asyncio.Task
) -> bool:
    """Sync point: True when ``task`` is observed waiting on a Lock.

    Admission transactions carry a 2 s lock_timeout, so a blocked
    task may instead finish with a lock-timeout abort; both are
    valid mid-flight crash points and the caller asserts the same
    invariants either way. Returns False when the task finished
    before a waiter was observed.
    """
    for _ in range(200):
        if task.done():
            return False
        async with factory() as session:
            waiting = int(
                (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE wait_event_type = 'Lock' AND pid <> pg_backend_pid() "
                            "AND datname = current_database()"
                        )
                    )
                ).scalar_one()
            )
        if waiting > 0:
            return True
        await asyncio.sleep(0.02)
    return False


async def test_crash_mid_reserve_rollback_leaves_no_phantom(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _sync_budget_to_physical(factory)
        ctx = _ctx(factory)

        # Reserve inside a caller transaction, then "crash" (rollback)
        # before the outer transaction commits.
        async with factory() as outer:
            plan = await reserve_admission(
                ctx,
                source_id=source_id,
                fetch_run_id=None,
                external_ids=["crash-1"],
                session=outer,
            )
            assert plan.reservation_id is not None
            visible = (
                await outer.execute(
                    text(
                        "SELECT count(*) FROM storage_admission_reservation WHERE source_id = :sid"
                    ),
                    {"sid": source_id},
                )
            ).scalar_one()
            assert int(visible) == 1  # uncommitted, same transaction
            await outer.rollback()

        assert await _reservation(factory, plan.reservation_id) is None
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter == 0 and ledger == 0
        result = await reconcile_storage_budget(factory)
        assert result.reserved_after_bytes == 0
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter == ledger == 0
    finally:
        await _cleanup(factory, snap, sources)


async def test_crash_mid_persist_true_up_rollback(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _sync_budget_to_physical(factory)
        ctx = _ctx(factory)
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["p1"]
        )
        assert plan.reservation_id is not None and plan.est_bytes > 0

        # Persist transaction crashes after true-up, before commit.
        async with factory() as persist:
            assert await true_up_reservation(
                persist,
                plan,
                actual_new_jobs=1,
                actual_new_occurrences=1,
                actual_deferred=0,
                accepted_count=1,
            )
            await persist.rollback()

        row = await _reservation(factory, plan.reservation_id)
        assert row is not None
        assert row["state"] == "active"  # true-up rolled back with persist
        assert row["delta_applied_at"] is None
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter == ledger == plan.est_bytes

        # Caller reports the persist failure: release returns the bytes.
        assert await finalize_admission(ctx, plan, committed=False)
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter == ledger == 0
        result = await reconcile_storage_budget(factory)
        assert result.reserved_after_bytes == 0
    finally:
        await _cleanup(factory, snap, sources)


async def test_crash_after_persist_commit_before_delta(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _sync_budget_to_physical(factory)
        ctx = _ctx(factory)
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["d1"]
        )
        assert plan.reservation_id is not None
        async with factory() as persist:
            # Actuals differ from the estimate: a real delta is owed.
            assert await true_up_reservation(
                persist,
                plan,
                actual_new_jobs=3,
                actual_new_occurrences=3,
                actual_deferred=0,
                accepted_count=1,
            )
            await persist.commit()
        # Crash here: finalize/delta never ran.
        row = await _reservation(factory, plan.reservation_id)
        assert row is not None and row["state"] == "committed"
        assert row["delta_applied_at"] is None
        counter, ledger, _ = await _counter_and_ledger(factory)
        # Unapplied committed rows count at estimate on both sides.
        assert counter == ledger == plan.est_bytes

        # Reconciliation absorbs the committed row into measured size;
        # the owed delta must not become phantom accounted bytes.
        result = await reconcile_storage_budget(factory)
        assert result.reconciled_reservations == 1
        assert result.reserved_after_bytes == 0
        # D-E-37 resident basis: accounted = resident + reserved;
        # staging bytes are charged through reservations, not
        # resident, so accounted_after == measured - staging.
        assert result.accounted_after_bytes == (
            result.measured_db_bytes - result.staging_bytes
        )
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter == ledger == 0

        # Late finalize after absorption is a no-op, exactly once.
        assert await apply_reservation_delta(ctx, plan)
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter == ledger == 0
    finally:
        await _cleanup(factory, snap, sources)


async def test_finalize_cancellation_is_exactly_once(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _sync_budget_to_physical(factory)
        ctx = _ctx(factory)
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["f1"]
        )
        assert plan.reservation_id is not None
        async with factory() as persist:
            assert await true_up_reservation(
                persist,
                plan,
                actual_new_jobs=3,
                actual_new_occurrences=3,
                actual_deferred=0,
                accepted_count=1,
            )
            await persist.commit()
        actual_bytes = int(plan.actual_bytes or 0)
        assert actual_bytes > plan.est_bytes

        # Hold the budget lock so finalize blocks mid-transaction,
        # then kill it: cancellation when observed blocked, or the
        # admission lock_timeout abort — both are mid-finalize
        # crashes with identical expected invariants.
        async with factory() as holder:
            await holder.execute(
                text("SELECT id FROM storage_budget_state WHERE id = 1 FOR UPDATE")
            )
            task = asyncio.create_task(apply_reservation_delta(ctx, plan))
            blocked = await _wait_until_blocked_or_done(factory, task)
            if blocked:
                task.cancel()
            # Cancellation or the lock_timeout abort, whichever the
            # kill lands as; both roll the finalize transaction back.
            with pytest.raises((asyncio.CancelledError, DBAPIError)):
                await task
            await holder.commit()

        row = await _reservation(factory, plan.reservation_id)
        assert row is not None and row["delta_applied_at"] is None
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter == ledger == plan.est_bytes  # no partial delta

        # Retry applies the delta exactly once; a second call no-ops.
        assert await apply_reservation_delta(ctx, plan)
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter == ledger == actual_bytes
        assert await apply_reservation_delta(ctx, plan)
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter == ledger == actual_bytes
    finally:
        await _cleanup(factory, snap, sources)


async def test_epoch_rollover_with_inflight_reservations(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _sync_budget_to_physical(factory)
        now = datetime.now(UTC)
        ctx = _ctx(factory, reservation_ttl_s=3600)
        short_ctx = _ctx(factory, reservation_ttl_s=60)

        carried = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["a1"], now=now
        )
        committed = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["b1"], now=now
        )
        async with factory() as persist:
            assert await true_up_reservation(
                persist,
                committed,
                actual_new_jobs=2,
                actual_new_occurrences=2,
                actual_deferred=0,
                accepted_count=1,
            )
            await persist.commit()
        expiring = await reserve_admission(
            short_ctx, source_id=source_id, fetch_run_id=None, external_ids=["c1"], now=now
        )
        assert carried.reservation_id and committed.reservation_id and expiring.reservation_id

        # Rollover after the short-TTL reservation lapses.
        result = await reconcile_storage_budget(factory, now=now + timedelta(seconds=120))
        assert result.expired_reservations == 1
        assert result.reconciled_reservations == 1
        assert result.carried_active_reservations == 1
        assert result.reserved_after_bytes == carried.est_bytes
        counter, ledger, epoch = await _counter_and_ledger(factory)
        assert epoch == result.epoch_after
        assert counter == ledger == carried.est_bytes

        row = await _reservation(factory, carried.reservation_id)
        assert row is not None and row["state"] == "active" and row["epoch"] == epoch
        row = await _reservation(factory, committed.reservation_id)
        assert row is not None and row["state"] == "reconciled"
        row = await _reservation(factory, expiring.reservation_id)
        assert row is not None and row["state"] == "expired"

        # The carried reservation still finalizes in the new epoch.
        async with factory() as persist:
            assert await true_up_reservation(
                persist,
                carried,
                actual_new_jobs=1,
                actual_new_occurrences=1,
                actual_deferred=0,
                accepted_count=1,
            )
            await persist.commit()
        assert await apply_reservation_delta(ctx, carried)
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter == ledger == int(carried.actual_bytes or 0)
    finally:
        await _cleanup(factory, snap, sources)


async def test_reserve_during_reconcile_lands_in_new_epoch(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _sync_budget_to_physical(factory)
        ctx = _ctx(factory)

        # Reconcile inside an open outer transaction: the budget lock
        # serializes the concurrent reserve behind the epoch reset.
        async with factory() as outer:
            result = await reconcile_storage_budget(factory, session=outer)
            task = asyncio.create_task(
                reserve_admission(ctx, source_id=source_id, fetch_run_id=None, external_ids=["r1"])
            )
            await _wait_until_blocked_or_done(factory, task)
            await outer.commit()
        plan = await task
        if plan.reservation_id is None:
            # Lock-timeout fail-closed while the reconcile held the
            # budget row: no phantom bytes, and the retry after the
            # epoch reset lands in the new epoch.
            assert plan.accounting_stale is True
            counter, ledger, _ = await _counter_and_ledger(factory)
            assert counter == ledger == 0
            plan = await reserve_admission(
                ctx, source_id=source_id, fetch_run_id=None, external_ids=["r1"]
            )
        assert plan.reservation_id is not None
        assert plan.epoch == result.epoch_after
        counter, ledger, epoch = await _counter_and_ledger(factory)
        assert epoch == result.epoch_after
        assert counter == ledger == plan.est_bytes
    finally:
        await _cleanup(factory, snap, sources)


async def test_phantom_counter_injection_reconciles_to_ledger(db_engine) -> None:
    """Injected counter drift (phantom bytes) self-heals at reconcile."""
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _sync_budget_to_physical(factory)
        ctx = _ctx(factory)
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["x1"]
        )
        assert plan.reservation_id is not None

        # Phantom: counter inflated with no ledger row behind it.
        phantom = 5 * MIB
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE storage_budget_state "
                    "SET reserved_bytes = reserved_bytes + :p WHERE id = 1"
                ),
                {"p": phantom},
            )
            await session.commit()
        counter, ledger, _ = await _counter_and_ledger(factory)
        assert counter - ledger == phantom

        # Admission fails closed while counter and ledger disagree
        # beyond tolerance (1 MiB), deferring instead of trusting
        # the phantom bytes.
        blocked = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["x2"]
        )
        assert blocked.accounting_stale is True
        assert blocked.decision_for("x2", is_existing=False).admitted is False

        # The fail-closed reserve still ledger-charges its deferred
        # tombstone estimate; reconcile must preserve exactly the
        # ledger sum (both active reservations) and drop the phantom.
        _, ledger_before, _ = await _counter_and_ledger(factory)
        result = await reconcile_storage_budget(factory)
        assert result.counter_disagreement_bytes == phantom
        assert result.reserved_after_bytes == ledger_before
        counter, ledger_after, _ = await _counter_and_ledger(factory)
        assert counter == ledger_after
    finally:
        await _cleanup(factory, snap, sources)
