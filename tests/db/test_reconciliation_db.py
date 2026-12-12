"""DB tests for S-1 reconciliation (Track E Phase 3, T-S1-04 + count cost).

Real-commit fixtures; the budget singleton is snapshotted/restored.
Drift is injected with direct inserts that bypass the admission
ledger on the disposable database, exactly as T-S1-04 prescribes.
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
    reconcile_storage_budget,
    reserve_admission,
    true_up_reservation,
)

pytestmark = pytest.mark.db
MIB = 1024 * 1024


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _seed_source(session: AsyncSession) -> tuple[UUID, str]:
    platform_key = f"recon_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'Recon Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key="recon_tenant",
            display_name="Recon Test Tenant",
            entry_url="https://recon.example.com/careers",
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
        async def _clean_source(source_id: UUID, platform_key: str) -> None:
            # Batched deletes: bulk fixtures insert 10k jobs; a single
            # DELETE statement exceeds the 30 s client command timeout
            # under shared-VM load and leaves the DB polluted. Batching
            # alone was not enough on a twice-churned DB (post-integration
            # pass B): one batch still timed out and the leftover 12k jobs
            # poisoned downstream tests. The whole per-source cleanup
            # therefore retries after rollback on timeout (every statement
            # is idempotent); it must stay ONE transaction — committing
            # per batch trips the deferred "open job with zero live
            # occurrences" trigger mid-cleanup. ANALYZE first so the
            # batch selects plan against post-injection statistics.
            await session.execute(
                text("ANALYZE job, job_occurrence, change_event, job_cluster")
            )

            async def _batched(sql: str, sid: UUID = source_id) -> None:
                while True:
                    result = await session.execute(text(sql), {"sid": sid})
                    if (result.rowcount or 0) < 250:
                        break

            await _batched(
                "DELETE FROM change_event WHERE ctid IN ("
                "SELECT ce.ctid FROM change_event ce JOIN job j ON j.id = ce.job_id "
                "WHERE j.origin_source_id = :sid LIMIT 250)"
            )
            await _batched(
                "DELETE FROM job_occurrence WHERE ctid IN ("
                "SELECT ctid FROM job_occurrence WHERE source_id = :sid LIMIT 250)"
            )
            # Every statement below is ctid-batched like the deletes
            # above: unbatched, one of these exceeded the 30 s client
            # command timeout on a twice-churned DB (post-integration
            # pass 2) and the leftover 12k injected jobs poisoned
            # downstream global-count tests. Each batch select stops
            # matching rows it already processed, so the loop makes
            # progress and terminates.
            for stmt in (
                "DELETE FROM storage_admission_reservation WHERE ctid IN ("
                "SELECT ctid FROM storage_admission_reservation "
                "WHERE source_id = :sid LIMIT 250)",
                "DELETE FROM job_tombstone WHERE ctid IN ("
                "SELECT ctid FROM job_tombstone "
                "WHERE origin_source_id = :sid LIMIT 250)",
                "DELETE FROM fetch_run WHERE ctid IN ("
                "SELECT ctid FROM fetch_run WHERE source_id = :sid LIMIT 250)",
                # Join forms (not OR/IN subqueries): the OR form seq-scans
                # job/job_cluster and times out on a populated shared DB.
                "UPDATE job j SET merged_into_job_id = NULL, cluster_id = NULL "
                "WHERE j.ctid IN (SELECT j2.ctid FROM job j2 JOIN job o "
                "ON j2.merged_into_job_id = o.id "
                "WHERE o.origin_source_id = :sid LIMIT 250)",
                "UPDATE job j SET cluster_id = NULL "
                "WHERE j.ctid IN (SELECT j2.ctid FROM job j2 "
                "JOIN job_cluster c ON j2.cluster_id = c.id "
                "JOIN job o ON o.id = c.canonical_job_id "
                "WHERE o.origin_source_id = :sid LIMIT 250)",
                "UPDATE job SET merged_into_job_id = NULL, cluster_id = NULL "
                "WHERE ctid IN (SELECT ctid FROM job "
                "WHERE origin_source_id = :sid AND (merged_into_job_id IS NOT NULL "
                "OR cluster_id IS NOT NULL) LIMIT 250)",
                "DELETE FROM job_cluster WHERE ctid IN ("
                "SELECT c.ctid FROM job_cluster c JOIN job j "
                "ON c.canonical_job_id = j.id "
                "WHERE j.origin_source_id = :sid LIMIT 250)",
            ):
                await _batched(stmt)
            await _batched(
                "DELETE FROM job WHERE ctid IN ("
                "SELECT ctid FROM job WHERE origin_source_id = :sid LIMIT 250)"
            )
            await session.execute(
                text("DELETE FROM source WHERE id = :sid"), {"sid": source_id}
            )
            try:
                async with session.begin_nested():
                    await session.execute(
                        text("DELETE FROM platform WHERE key = :key"), {"key": platform_key}
                    )
            except DBAPIError:
                pass

        for source_id, platform_key in sources:
            for attempt in range(4):
                try:
                    await _clean_source(source_id, platform_key)
                    break
                except (TimeoutError, DBAPIError):
                    await session.rollback()
                    if attempt == 3:
                        raise
                    await asyncio.sleep(1)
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


async def _db_size(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        result = await session.execute(
            text("SELECT pg_database_size(current_database())")
        )
        return int(result.scalar_one())


async def _sync_budget_to_physical(factory: async_sessionmaker[AsyncSession]) -> int:
    size = await _db_size(factory)
    async with factory() as session:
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
    return size


async def _bulk_insert_jobs(
    factory: async_sessionmaker[AsyncSession], source_id: UUID, n: int, prefix: str
) -> None:
    # Chunked commits (1000): a single-transaction 10k load fires
    # ~20k deferred liveness-guard triggers inside one COMMIT,
    # which the conftest engine caps at 30 s; stale statistics
    # (ANALYZE on near-empty tables) flip guard plans ~12x
    # (JI-PROMPT-2026-12-12-01; t_s1_08 TimeoutError in rehearsal).
    # Rows are identical: same external ids prefix+1..prefix+n,
    # one live occurrence each (occurrence insert is range-bound
    # to the chunk so earlier chunks are not duplicated).
    for lo in range(1, n + 1, 1000):
        hi = min(lo + 999, n)
        async with factory() as session:
            await session.execute(
                text(
                    "INSERT INTO job (id, origin_source_id, origin_external_id, title, "
                    "company, company_normalized, content_hash, status) "
                    "SELECT gen_random_uuid(), :sid, :prefix || g, 'Bulk Role ' || g, "
                    "'Bulk Co', 'bulk co', '\\x01'::bytea, 'open' "
                    "FROM generate_series(CAST(:lo AS int), CAST(:hi AS int)) AS g"
                ),
                {"sid": source_id, "prefix": prefix, "lo": lo, "hi": hi},
            )
            await session.execute(
                text(
                    "INSERT INTO job_occurrence (id, job_id, source_id, external_id, "
                    "source_url, apply_urls, title_as_posted, last_seen_at, is_live) "
                    "SELECT gen_random_uuid(), j.id, :sid, j.origin_external_id, "
                    "'https://recon.example.com/jobs/' || j.origin_external_id, "
                    "ARRAY[]::text[], j.title, now(), true "
                    "FROM job j JOIN generate_series(CAST(:lo AS int), CAST(:hi AS int)) AS g "
                    "ON j.origin_external_id = :prefix || g "
                    "WHERE j.origin_source_id = :sid"
                ),
                {"sid": source_id, "prefix": prefix, "lo": lo, "hi": hi},
            )
            await session.commit()


async def _relation_bytes(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        return int(
            (
                await session.execute(
                    text(
                        "SELECT pg_total_relation_size('job') "
                        "+ pg_total_relation_size('job_occurrence')"
                    )
                )
            ).scalar_one()
        )


async def test_t_s1_04_drift_detected_and_epoch_reset(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        accounted_before = await _sync_budget_to_physical(factory)
        epoch_before = int(snap["epoch"])
        relations_before = await _relation_bytes(factory)
        # Bypass the ledger: direct inserts grow the database. Insert
        # until relation growth clears the review threshold with
        # margin: on a database churned by earlier tests the first
        # batches fill free space left by deleted rows and barely
        # grow the relations, so a fixed row count cannot guarantee
        # measurable drift (Decision-4 Task 2).
        target = max(4 * MIB, int(0.04 * accounted_before))
        injected = 0
        for batch in range(40):
            await _bulk_insert_jobs(factory, source_id, 3000, f"drift{batch:02d}-")
            injected = await _relation_bytes(factory) - relations_before
            if injected > target:
                break
        assert injected > target, f"injection stalled: {injected} <= {target}"
        assert injected > 2 * MIB

        result = await reconcile_storage_budget(factory)
        assert result.epoch_after == result.epoch_before + 1
        assert result.drift_bytes > 0
        # Sign + magnitude: drift tracks the injected relation growth
        # (design tolerance ±10% estimated; page granularity widens it).
        assert abs(result.drift_bytes - injected) <= max(0.35 * injected, MIB)
        assert result.drift_level == "review"  # >2% of accounted
        assert result.artifact is not None
        assert result.artifact["trigger"] == "drift_breach"
        # D-E-37 resident basis: drift is measured against
        # resident bytes (staging excluded, charged separately).
        assert result.resident_db_bytes == (
            result.accounted_before_bytes + result.drift_bytes
        )
        assert result.reserved_after_bytes == 0
        assert accounted_before == result.accounted_before_bytes
        assert epoch_before >= 1
    finally:
        await _cleanup(factory, snap, sources)


async def test_reconcile_quiet_database_is_silent(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    try:
        await _sync_budget_to_physical(factory)
        result = await reconcile_storage_budget(factory)
        assert result.drift_level in ("silent", "warning")
        assert abs(result.drift_bytes) <= 2 * MIB
        assert result.epoch_after == result.epoch_before + 1
        assert result.reserved_after_bytes == 0
        assert result.relation_bytes["job"] > 0
    finally:
        await _cleanup(factory, snap, [])


async def test_reconcile_carries_active_and_absorbs_committed(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _sync_budget_to_physical(factory)
        ctx = AdmissionContext(
            session_factory=factory,
            worker_id="recon-test",
            config=AdmissionConfig(source_quota_bytes_override=10**12),
            approved_source_ids=[],
        )
        committed_plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["c1"]
        )
        async with factory() as session:
            assert await true_up_reservation(
                session, committed_plan, actual_new_jobs=1, actual_new_occurrences=1,
                actual_deferred=0, accepted_count=1,
            )
            await session.commit()
        active_plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["a1"]
        )
        result = await reconcile_storage_budget(factory)
        assert result.reconciled_reservations == 1
        assert result.carried_active_reservations == 1
        async with factory() as session:
            rows = {
                row.id: dict(row._mapping)
                for row in (
                    await session.execute(
                        text(
                            "SELECT id, state, epoch FROM storage_admission_reservation "
                            "WHERE source_id = :sid"
                        ),
                        {"sid": source_id},
                    )
                ).all()
            }
        assert rows[committed_plan.reservation_id]["state"] == "reconciled"
        assert rows[active_plan.reservation_id]["state"] == "active"
        assert rows[active_plan.reservation_id]["epoch"] == result.epoch_after
        # Delta for the reconciled reservation was absorbed: no-op.
        assert await apply_reservation_delta(ctx, committed_plan)
        # Carried active reservation can still true up + apply delta.
        async with factory() as session:
            assert await true_up_reservation(
                session, active_plan, actual_new_jobs=1, actual_new_occurrences=1,
                actual_deferred=0, accepted_count=1,
            )
            await session.commit()
        assert await apply_reservation_delta(ctx, active_plan)
    finally:
        await _cleanup(factory, snap, sources)


async def test_reconcile_sweeps_expired_reservations(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _sync_budget_to_physical(factory)
        now = datetime.now(UTC)
        ctx = AdmissionContext(
            session_factory=factory,
            worker_id="recon-test",
            config=AdmissionConfig(
                source_quota_bytes_override=10**12, reservation_ttl_s=60
            ),
            approved_source_ids=[],
        )
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["x"], now=now
        )
        result = await reconcile_storage_budget(factory, now=now + timedelta(seconds=120))
        assert result.expired_reservations == 1
        assert result.reserved_after_bytes == 0
        async with factory() as session:
            state = (
                await session.execute(
                    text("SELECT state FROM storage_admission_reservation WHERE id = :rid"),
                    {"rid": plan.reservation_id},
                )
            ).scalar_one()
        assert state == "expired"
    finally:
        await _cleanup(factory, snap, sources)


async def test_t_s1_08_per_source_count_cost_index_scan(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _bulk_insert_jobs(factory, source_id, 10000, "count-")
        async with factory() as session:
            await session.execute(text("ANALYZE job"))
            await session.execute(text("ANALYZE job_occurrence"))
            plan_rows = (
                await session.execute(
                    text(
                        "EXPLAIN (ANALYZE, COSTS OFF) SELECT "
                        "(SELECT count(*) FROM job WHERE origin_source_id = :sid), "
                        "(SELECT count(*) FROM job_occurrence WHERE source_id = :sid), "
                        "(SELECT count(*) FROM job_tombstone "
                        "WHERE origin_source_id = :sid "
                        "AND kind = 'quota_deferred' AND state = 'active')"
                    ),
                    {"sid": source_id},
                )
            ).scalars().all()
            await session.commit()
        plan_text = "\n".join(str(r) for r in plan_rows)
        # Execution time recorded by EXPLAIN ANALYZE stays interactive.
        exec_ms = None
        for line in plan_rows:
            text_line = str(line)
            if "Execution Time:" in text_line:
                exec_ms = float(text_line.split(":")[1].strip().split()[0])
        assert exec_ms is not None and exec_ms < 100.0, plan_text
        # The planner picks a seq scan here because this source owns
        # ~all rows (selectivity ~100%); prove the index path exists
        # and is chosen at production-like selectivity by disabling
        # seq scans for the same query.
        async with factory() as session:
            await session.execute(text("SET LOCAL enable_seqscan = off"))
            index_rows = (
                await session.execute(
                    text(
                        "EXPLAIN (COSTS OFF) SELECT "
                        "(SELECT count(*) FROM job WHERE origin_source_id = :sid), "
                        "(SELECT count(*) FROM job_occurrence WHERE source_id = :sid)"
                    ),
                    {"sid": source_id},
                )
            ).scalars().all()
            await session.rollback()
        index_text = "\n".join(str(r) for r in index_rows)
        assert "Index" in index_text, index_text
    finally:
        await _cleanup(factory, snap, sources)
