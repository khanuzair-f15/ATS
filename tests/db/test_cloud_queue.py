"""PostgreSQL integration tests for the Phase 5A serverless task queue.

These tests run against a live database (marked @pytest.mark.db) and exercise
concurrency, lease fencing, retry and crash recovery against the real
``serverless_task_queue`` table created by migration 0004. They skip cleanly
when no PostgreSQL is reachable.

Uses raw SQL for ``serverless_task_queue`` (no ORM model exists for it) and the
ORM ``source``/``platform`` models for fixtures.
"""

from __future__ import annotations

import asyncio
from json import dumps
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jobindex.cloud import queue, worker
from jobindex.cloud.queue import (
    claim_batch,
    create_fetch_run_started,
    finalize_fetch_run,
    mark_task_failed,
    mark_task_succeeded,
    reclaim_stale_tasks,
    refresh_heartbeat,
    retry_task,
    update_source_after_run,
)
from jobindex.db import Source
from jobindex.db.enums import PlatformClass, SourceHealth, TransportClass

pytestmark = pytest.mark.db

LEASE_TTL_SECONDS = 900


async def _make_source(
    session: AsyncSession,
    *,
    platform_key: str = "cq_test_platform",
    tenant_key: str = "cq_tenant",
    health: SourceHealth = SourceHealth.HEALTHY,
) -> Source:
    from jobindex.db import Platform

    session.add(
        Platform(
            key=platform_key,
            display_name="CQ Test Platform",
            family="ats",
            platform_class=PlatformClass.C1,
            wave="S3",
            transport=TransportClass.API_JSON,
            auth_kind="none",
            coverage_state="outstanding",
            coverage_reason="test",
            notes="test",
        )
    )
    await session.flush()
    source = Source(
        platform_key=platform_key,
        tenant_key=tenant_key,
        display_name="CQ Test Tenant",
        entry_url=f"https://{tenant_key}.example.com/careers",
        transport_class=TransportClass.API_JSON,
        connector=platform_key,
        tenant_status="validated",
        health=health,
    )
    session.add(source)
    await session.flush()
    return source


async def _insert_pending_task(
    session: AsyncSession, source_id, run_id: str | None = None
) -> int:
    from jobindex.cloud.queue import INSERT_PENDING_TASK_SQL

    result = await session.execute(
        INSERT_PENDING_TASK_SQL,
        {
            "source_id": str(source_id),
            "run_id": str(run_id or uuid4()),
            "payload": dumps({}),
        },
    )
    row = result.mappings().first()
    return int(row["id"])


async def _claim_retry(session: AsyncSession, task_id: int, previous_token: str) -> str:
    await mark_task_failed(session, task_id, previous_token)
    assert await retry_task(session, task_id, backoff_seconds=0)
    claimed = await claim_batch(session, worker_id="worker-b", batch_size=1)
    assert [row["id"] for row in claimed] == [task_id]
    token = str(claimed[0]["claim_token"])
    assert token != previous_token
    return token


async def test_dispatcher_returns_zero_when_no_sources_are_due(db_session) -> None:
    result = await db_session.execute(
        text("SELECT dispatch_serverless_tasks(:batch_limit)"),
        {"batch_limit": 25},
    )
    assert int(result.scalar_one()) == 0


async def test_dispatcher_inserts_one_task_per_due_source(db_session) -> None:
    sources = [
        await _make_source(
            db_session,
            platform_key=f"d_dispatch_platform_{index}",
            tenant_key=f"d_dispatch_tenant_{index}",
        )
        for index in range(3)
    ]
    await db_session.commit()

    result = await db_session.execute(
        text("SELECT dispatch_serverless_tasks(:batch_limit)"),
        {"batch_limit": 25},
    )
    inserted = int(result.scalar_one())

    queued = await db_session.execute(
        text(
            "SELECT source_id, state "
            "FROM serverless_task_queue "
            "WHERE source_id = ANY(:source_ids)"
        ),
        {"source_ids": [str(source.id) for source in sources]},
    )
    rows = queued.all()
    assert inserted == 3
    assert len(rows) == 3
    assert {row[1] for row in rows} == {"pending"}


async def test_dispatcher_does_not_add_live_duplicate(db_session) -> None:
    source = await _make_source(
        db_session,
        platform_key="d_dispatch_existing_platform",
        tenant_key="d_dispatch_existing",
    )
    await db_session.commit()
    await db_session.execute(
        text(
            "INSERT INTO serverless_task_queue "
            "(source_id, task_kind, payload, state) "
            "VALUES (:source_id, 'refresh', '{}'::jsonb, 'pending')"
        ),
        {"source_id": str(source.id)},
    )
    await db_session.commit()

    result = await db_session.execute(
        text("SELECT dispatch_serverless_tasks(:batch_limit)"),
        {"batch_limit": 25},
    )
    assert int(result.scalar_one()) == 0


async def test_overlapping_dispatchers_create_only_one_live_task(db_engine) -> None:
    # Unique platform key per run so this test never collides with committed
    # data left behind by a previous failed run of itself.
    suffix = uuid4().hex[:8]
    platform_key = f"d_dispatch_overlap_platform_{suffix}"
    tenant_key = f"d_dispatch_overlap_{suffix}"
    source_id = None
    try:
        async with AsyncSession(db_engine) as setup:
            source = await _make_source(
                setup,
                platform_key=platform_key,
                tenant_key=tenant_key,
            )
            # Capture the scalar ID before commit: the ORM object expires after
            # commit and re-reading .id raises MissingGreenlet.
            source_id = source.id
            await setup.commit()

        async def dispatch() -> int:
            async with AsyncSession(db_engine) as session:
                result = await session.execute(
                    text("SELECT dispatch_serverless_tasks(:batch_limit)"),
                    {"batch_limit": 25},
                )
                inserted = int(result.scalar_one())
                await session.commit()
                return inserted

        counts = await asyncio.gather(dispatch(), dispatch())
        assert sum(counts) == 1

        async with AsyncSession(db_engine) as verify:
            live = await verify.execute(
                text(
                    "SELECT count(*) "
                    "FROM serverless_task_queue "
                    "WHERE source_id = :source_id "
                    "AND state IN ('pending', 'running')"
                ),
                {"source_id": str(source_id)},
            )
            assert int(live.scalar_one()) == 1
    finally:
        # Guaranteed cleanup even when setup or assertions fail, so the
        # test-owned platform/source never contaminate the shared
        # 78-platform inventory.
        if source_id is not None:
            async with AsyncSession(db_engine) as cleanup:
                await cleanup.execute(
                    text("DELETE FROM serverless_task_queue WHERE source_id = :source_id"),
                    {"source_id": str(source_id)},
                )
                await cleanup.execute(
                    text("DELETE FROM source WHERE id = :source_id"),
                    {"source_id": str(source_id)},
                )
                await cleanup.execute(
                    text("DELETE FROM platform WHERE key = :platform_key"),
                    {"platform_key": platform_key},
                )
                await cleanup.commit()


async def test_concurrent_worker_claims_no_overlap(db_session) -> None:
    """Two workers claiming the same single pending task: exactly one succeeds."""
    source = await _make_source(db_session, tenant_key="cq_concurrent")
    task_id = await _insert_pending_task(db_session, source.id)
    await db_session.commit()

    claimed_a = await claim_batch(db_session, worker_id="worker-a", batch_size=5)
    claimed_b = await claim_batch(db_session, worker_id="worker-b", batch_size=5)

    ids_a = {int(t["id"]) for t in claimed_a}
    ids_b = {int(t["id"]) for t in claimed_b}
    assert task_id in ids_a ^ ids_b, (
        f"task claimed by both workers: a={ids_a} b={ids_b}"
    )
    assert len(ids_a) + len(ids_b) == 1


async def test_stale_worker_completion_is_fenced(db_session) -> None:
    """A reclaimed worker cannot complete a task it no longer owns.

    Worker-a claims the task (claim_token_a). When the task is retried, worker-b
    re-claims it (claim_token_b replaces claim_token_a). Worker-a's stale attempt
    to complete is fenced by claim_token and matches 0 rows; worker-b completes it.
    """
    source = await _make_source(db_session, tenant_key="cq_stale")
    task_id = await _insert_pending_task(db_session, source.id)
    await db_session.commit()

    claimed = await claim_batch(db_session, worker_id="worker-a", batch_size=5)
    assert len(claimed) == 1
    task = claimed[0]
    claim_token_a = str(task["claim_token"])

    claim_token_b = await _claim_retry(db_session, task_id, claim_token_a)

    # Worker-a (stale, holding the rotated-away claim_token_a) is fenced: no-op.
    await mark_task_succeeded(
        db_session,
        task_id=int(task["id"]),
        claim_token=claim_token_a,
        result={"jobs_found": 999},
    )

    # Worker-b (current claimant) completes the task successfully.
    await mark_task_succeeded(
        db_session,
        task_id=int(task["id"]),
        claim_token=claim_token_b,
        result={"jobs_found": 1},
    )

    # Confirm the task was completed by worker-b (claim_token match), not worker-a.
    result = await db_session.execute(
        text(
            "SELECT state, result FROM serverless_task_queue WHERE id = :id"
        ),
        {"id": task_id},
    )
    row = result.mappings().first()
    assert row["state"] == "succeeded"
    assert row["result"] == {"jobs_found": 1}


async def test_lease_expiry_and_reclaim(db_session) -> None:
    """An expired heartbeat is reclaimed as abandoned."""
    source = await _make_source(db_session, tenant_key="cq_lease")
    task_id = await _insert_pending_task(db_session, source.id)
    await db_session.commit()

    await claim_batch(db_session, worker_id="worker-a", batch_size=5)

    # Heartbeat far in the past -> expired lease.
    await db_session.execute(
        text(
            "UPDATE serverless_task_queue "
            "SET heartbeat_at = now() - interval '1 hour' "
            "WHERE id = :id"
        ),
        {"id": task_id},
    )
    await db_session.flush()

    reclaimed = await reclaim_stale_tasks(db_session, lease_ttl_seconds=LEASE_TTL_SECONDS)
    assert len(reclaimed) == 1
    assert reclaimed[0]["state"] == "abandoned"


async def test_retry_and_crash_recovery(db_session) -> None:
    """An expired lease abandons only the unfinished attempt."""
    source = await _make_source(db_session, tenant_key="cq_crash")
    task_id = await _insert_pending_task(db_session, source.id)
    [task] = await claim_batch(db_session, "worker-a", 1)
    run_id = await create_fetch_run_started(
        db_session, str(source.id), task_id, "worker-a", str(task["claim_token"])
    )
    await db_session.execute(
        text("UPDATE serverless_task_queue SET heartbeat_at = now() - interval '1 hour' "
             "WHERE id = :id"), {"id": task_id},
    )
    result = await worker.run_dispatch(db_session, "recovery")
    assert result["claimed"] == 0
    assert result["abandoned"] == 1
    assert await db_session.scalar(
        text("SELECT outcome FROM fetch_run WHERE id = :id"), {"id": run_id}
    ) == "abandoned"


@pytest.mark.parametrize("fail_count", [1, 2], ids=["retry-succeeds", "retry-exhausted"])
async def test_dispatch_retry_history(db_session, fail_count: int) -> None:
    source = await _make_source(db_session, tenant_key="cq_attempts")
    task_id = await queue.insert_pending_task(
        db_session, str(source.id), str(uuid4()), {"fail_count": fail_count}
    )
    params = {"id": task_id}
    await db_session.execute(
        text("UPDATE serverless_task_queue SET max_attempts = 2 WHERE id = :id"), params
    )
    first = await worker.run_dispatch(db_session, "first")
    assert (first["claimed"], first["failed"], first["retried"]) == (1, 1, 1)
    state, delayed = (await db_session.execute(
        text("SELECT state, next_claim_at > now() FROM serverless_task_queue WHERE id = :id"),
        params,
    )).one()
    assert (state, delayed) == ("pending", True)
    assert not await claim_batch(db_session, "too-early", 1)
    await db_session.execute(
        text("UPDATE serverless_task_queue SET next_claim_at = now() WHERE id = :id"), params
    )
    second = await worker.run_dispatch(db_session, "second")
    success = fail_count == 1
    assert (second["claimed"], second["succeeded"], second["retried"]) == (1, int(success), 0)
    state, attempts = (await db_session.execute(
        text("SELECT state, attempts FROM serverless_task_queue WHERE id = :id"), params
    )).one()
    assert (state, attempts) == ("succeeded" if success else "failed", 2)
    if not success:
        assert not await retry_task(db_session, task_id, backoff_seconds=0)
    assert not await claim_batch(db_session, "third", 1)
    runs = (await db_session.execute(text(
        "SELECT id, attempt, outcome, worker_id FROM fetch_run "
        "WHERE queue_id = :id ORDER BY attempt"
    ), params)).all()
    assert [tuple(r[1:]) for r in runs] == [
        (1, "failure", "first"), (2, "success" if success else "failure", "second")
    ]
    assert runs[0].id != runs[1].id
    logs = (await db_session.execute(text(
        "SELECT event, detail FROM serverless_execution_log WHERE task_id = :id ORDER BY id"
    ), params)).all()
    events = ["claimed", "failed", "retried", "claimed", "succeeded" if success else "failed"]
    if not success:
        events.append("exhausted")
    assert [r.event for r in logs] == events
    for idx, run in [(0, runs[0]), (1, runs[0]), (3, runs[1]), (4, runs[1])]:
        assert logs[idx].detail["fetch_run_id"] == str(run.id)


async def test_source_health_transitions(db_session) -> None:
    """Successful run -> healthy/reset failures; failed run -> degraded/failures++."""
    source = await _make_source(db_session, tenant_key="cq_health")
    await _insert_pending_task(db_session, source.id)
    await db_session.commit()

    claimed = await claim_batch(db_session, worker_id="worker-a", batch_size=5)
    assert len(claimed) == 1
    claim_token = str(claimed[0]["claim_token"])

    # Success path via the real update_source_after_run (fenced by claim_token).
    await queue.update_source_after_run(
        db_session,
        str(source.id),
        claim_token=claim_token,
        success=True,
        backoff_seconds=0,
        tier_seconds=12 * 3600,
    )
    await db_session.flush()

    result = await db_session.execute(
        text("SELECT health, consecutive_failures FROM source WHERE id=:id"),
        {"id": source.id},
    )
    row = result.mappings().first()
    assert row["health"] == "healthy"
    assert row["consecutive_failures"] == 0

    # A completed health update consumed the first source lease.
    await mark_task_succeeded(db_session, claimed[0]["id"], claim_token)
    await _insert_pending_task(db_session, source.id)
    [second] = await claim_batch(db_session, worker_id="worker-b", batch_size=1)
    assert str(second["claim_token"]) != claim_token
    await queue.update_source_after_run(
        db_session,
        str(source.id),
        claim_token=str(second["claim_token"]),
        success=False,
        backoff_seconds=300,
        tier_seconds=12 * 3600,
    )
    await db_session.flush()

    result = await db_session.execute(
        text("SELECT health, consecutive_failures FROM source WHERE id=:id"),
        {"id": source.id},
    )
    row = result.mappings().first()
    assert row["health"] == "degraded"
    assert row["consecutive_failures"] == 1


async def test_cross_source_isolation(db_session) -> None:
    """Claiming a task for source A does not block claiming for source B."""
    # Clear any pending tasks and sources left by previously committed tests
    # so only this test's own data is claimable (test isolation).
    await db_session.execute(text("DELETE FROM serverless_task_queue"))
    await db_session.execute(text("DELETE FROM source"))
    source_a = await _make_source(db_session, tenant_key="cq_iso_a")
    source_b = await _make_source(
        db_session, tenant_key="cq_iso_b", platform_key="cq_test_platform_b"
    )
    await _insert_pending_task(db_session, source_a.id)
    await _insert_pending_task(db_session, source_b.id)
    await db_session.commit()

    claimed_a = await claim_batch(db_session, worker_id="worker-a", batch_size=1)
    claimed_b = await claim_batch(db_session, worker_id="worker-b", batch_size=1)

    assert len(claimed_a) == 1
    assert len(claimed_b) == 1
    assert {claimed_a[0]["source_id"], claimed_b[0]["source_id"]} == {source_a.id, source_b.id}


async def test_refresh_heartbeat_keeps_lease(db_session) -> None:
    """A healthy worker can refresh its heartbeat; a reclaimed worker cannot."""
    source = await _make_source(db_session, tenant_key="cq_heartbeat")
    await _insert_pending_task(db_session, source.id)
    await db_session.commit()

    claimed = await claim_batch(db_session, worker_id="worker-a", batch_size=5)
    task = claimed[0]
    claim_token = str(task["claim_token"])

    # Worker-a refreshes -> still owns the lease.
    refreshed = await refresh_heartbeat(
        db_session, task_id=int(task["id"]), claim_token=claim_token
    )
    assert refreshed is True

    # Worker-b (different token) cannot refresh.
    refreshed_b = await refresh_heartbeat(
        db_session, task_id=int(task["id"]), claim_token=str(uuid4())
    )
    assert refreshed_b is False


async def test_stale_worker_finalize_fetch_run_is_fenced(db_session) -> None:
    """A stale worker cannot finalize a fetch_run it no longer owns.

    Worker-a claims the task (claim_token_a) and creates a fetch_run. On retry,
    worker-b re-claims it (claim_token_b replaces claim_token_a).
    Worker-a's stale attempt to finalize the fetch_run is fenced by claim_token
    and matches 0 rows; worker-b finalizes it.
    """
    source = await _make_source(db_session, tenant_key="cq_fence_fetch")
    task_id = await _insert_pending_task(db_session, source.id)
    await db_session.commit()

    claimed = await claim_batch(db_session, worker_id="worker-a", batch_size=5)
    assert len(claimed) == 1
    task = claimed[0]
    claim_token_a = str(task["claim_token"])

    old_run = await create_fetch_run_started(
        db_session, str(source.id), task_id, "worker-a", claim_token_a
    )
    claim_token_b = await _claim_retry(db_session, task_id, claim_token_a)
    with pytest.raises(RuntimeError, match="current queue lease"):
        await create_fetch_run_started(
            db_session, str(source.id), task_id, "worker-a", claim_token_a
        )
    new_run = await create_fetch_run_started(
        db_session, str(source.id), task_id, "worker-b", claim_token_b
    )
    with pytest.raises(IntegrityError, match="uq_fetch_run_queue_attempt"):
        async with db_session.begin_nested():
            await create_fetch_run_started(
                db_session, str(source.id), task_id, "worker-b", claim_token_b
            )
    for run_id, token in [(new_run, claim_token_a), (old_run, claim_token_b)]:
        await finalize_fetch_run(
            db_session, run_id, token, outcome="failure", worker_id="wrong-owner"
        )
    await finalize_fetch_run(
        db_session, new_run, claim_token_b, outcome="success", http_status=200,
        jobs_found=1, worker_id="worker-b",
    )
    runs = (await db_session.execute(
        text("SELECT id, outcome, http_status, jobs_found FROM fetch_run "
             "WHERE queue_id = :id ORDER BY attempt"), {"id": task_id}
    )).all()
    assert [(str(r.id), r.outcome, r.http_status, r.jobs_found) for r in runs] == [
        (old_run, None, None, 0), (new_run, "success", 200, 1)
    ]


async def test_stale_worker_source_update_is_fenced(db_session) -> None:
    """A stale worker cannot update source health after lease expiry.

    Worker-a claims the task for source-a (claim_token_a). On retry,
    worker-b re-claims it (claim_token_b replaces claim_token_a).
    Worker-a's stale attempt to update source health is fenced by claim_token
    and matches 0 rows; worker-b's update succeeds.
    """
    source = await _make_source(
        db_session, tenant_key="cq_fence_source", health=SourceHealth.DEGRADED
    )
    task_id = await _insert_pending_task(db_session, source.id)
    await db_session.commit()

    claimed = await claim_batch(db_session, worker_id="worker-a", batch_size=5)
    assert len(claimed) == 1
    task = claimed[0]
    claim_token_a = str(task["claim_token"])

    claim_token_b = await _claim_retry(db_session, task_id, claim_token_a)

    # Worker-a (stale, holding rotated-away claim_token_a) is fenced: no-op.
    await update_source_after_run(
        db_session,
        str(source.id),
        claim_token=claim_token_a,
        success=False,
        backoff_seconds=300,
        tier_seconds=12 * 3600,
    )
    await db_session.flush()

    row = (await db_session.execute(
        text("SELECT claimed_task_token, consecutive_failures FROM source WHERE id = :id"),
        {"id": source.id},
    )).mappings().one()
    assert str(row["claimed_task_token"]) == claim_token_b
    assert row["consecutive_failures"] == 0

    # Worker-b (current claimant) updates source health successfully.
    await update_source_after_run(
        db_session,
        str(source.id),
        claim_token=claim_token_b,
        success=True,
        backoff_seconds=0,
        tier_seconds=12 * 3600,
    )
    await db_session.flush()

    # Confirm source health was NOT corrupted by worker-a's stale update.
    result = await db_session.execute(
        text("SELECT health, consecutive_failures FROM source WHERE id = :id"),
        {"id": source.id},
    )
    row = result.mappings().first()
    assert row["health"] == "healthy"
    assert row["consecutive_failures"] == 0


async def test_reclaim_does_not_clear_newer_claim_token(db_session) -> None:
    """Cleanup of an expired queue lease preserves a different source lease."""
    source = await _make_source(db_session, tenant_key="cq_reclaim_race")
    task_id = await _insert_pending_task(db_session, source.id)
    await db_session.commit()

    # Worker-a claims the task.
    claimed = await claim_batch(db_session, worker_id="worker-a", batch_size=5)
    assert len(claimed) == 1
    task = claimed[0]
    claim_token_a = task["claim_token"]
    claim_token_b = await _claim_retry(db_session, task_id, str(claim_token_a))

    # Model delayed cleanup observing the old queue lease after ownership
    # of the source has moved on. Only pending tasks are eligible for claim.
    await db_session.execute(
        text(
            "UPDATE serverless_task_queue SET claim_token = :old_token, "
            "heartbeat_at = now() - interval '1 hour' WHERE id = :id"
        ),
        {"old_token": claim_token_a, "id": task_id},
    )

    reclaimed = await reclaim_stale_tasks(db_session, lease_ttl_seconds=LEASE_TTL_SECONDS)
    assert len(reclaimed) == 1
    assert reclaimed[0]["id"] == task_id
    assert reclaimed[0]["state"] == "abandoned"

    # source.claimed_task_token must STILL be token_b â€” reclaim must NOT clear it
    # because token_a != token_b.
    result = await db_session.execute(
        text("SELECT claimed_task_token FROM source WHERE id = :id"),
        {"id": source.id},
    )
    row = result.mappings().first()
    assert str(row["claimed_task_token"]) == claim_token_b

async def test_concurrent_claim_skips_locked_task(db_engine) -> None:
    """Hold a real claim open while an independent transaction tries the same task.

    Uses two genuinely independent connections with real commits so the contender
    can see the committed task and the claimed lock. After the holder rolls back,
    the contender can claim the task.
    """
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    task_id = None
    source_id = None
    platform_key = f"claim_skips_{uuid4().hex}"
    try:
        async with sessions() as setup:
            from jobindex.db import Source
            from jobindex.db.enums import TenantStatus, TransportClass
            await setup.execute(
                text(
                    "INSERT INTO platform (key, display_name, family, class, wave, transport, "
                    "auth_kind, coverage_state, coverage_reason, notes) "
                    "VALUES (:key, 'Claim Skips Platform', 'ats', 'C1', 'S3', 'api_json', "
                    "'none', 'outstanding', 'test', 'test') ON CONFLICT (key) DO NOTHING"
                ),
                {"key": platform_key},
            )
            src = Source(
                id=uuid4(),
                platform_key=platform_key,
                tenant_key="claim_skips_tenant",
                display_name="Claim Skips Tenant",
                entry_url="https://claimskips.example.com/careers",
                transport_class=TransportClass.API_JSON,
                connector=platform_key,
                tenant_status=TenantStatus.VALIDATED,
            )
            setup.add(src)
            await setup.commit()
            source_id = src.id

        async with sessions() as holder:
            task_id = await _insert_pending_task(holder, source_id)
            await holder.commit()
            [claimed] = await claim_batch(holder, "first", 1)
            assert claimed["id"] == task_id
            async with sessions() as contender:
                assert not await claim_batch(contender, "second", 1)
            await holder.rollback()
            async with sessions() as contender:
                [available] = await claim_batch(contender, "second", 1)
                assert available["id"] == task_id
                assert available["attempts"] == 1
                await contender.rollback()
    finally:
        if source_id is not None:
            async with sessions() as cleanup:
                await cleanup.execute(
                    text("DELETE FROM serverless_task_queue WHERE source_id = :source_id"),
                    {"source_id": str(source_id)},
                )
                await cleanup.execute(
                    text("DELETE FROM source WHERE id = :source_id"),
                    {"source_id": str(source_id)},
                )
                await cleanup.execute(
                    text("DELETE FROM platform WHERE key = :platform_key"),
                    {"platform_key": platform_key},
                )
                await cleanup.commit()


async def test_dispatch_rollback_preserves_pending_attempt(db_session, monkeypatch) -> None:
    source = await _make_source(db_session, tenant_key="cq_attempt_rollback")
    task_id = await _insert_pending_task(db_session, source.id)
    await db_session.commit()
    original_log = queue.log_event

    async def fail_after_success(*args, **kwargs):
        await original_log(*args, **kwargs)
        if kwargs["event"] == "succeeded":
            raise RuntimeError("injected log failure")

    monkeypatch.setattr(queue, "log_event", fail_after_success)
    with pytest.raises(RuntimeError, match="injected log failure"):
        await worker.run_dispatch(db_session, "worker")
    await db_session.rollback()
    state = (await db_session.execute(text(
        "SELECT state, attempts, claim_token FROM serverless_task_queue WHERE id = :id"
    ), {"id": task_id})).one()
    assert tuple(state) == ("pending", 0, None)
    for query in (
        "SELECT count(*) FROM fetch_run WHERE queue_id = :id",
        "SELECT count(*) FROM serverless_execution_log WHERE task_id = :id",
    ):
        assert await db_session.scalar(text(query), {"id": task_id}) == 0
