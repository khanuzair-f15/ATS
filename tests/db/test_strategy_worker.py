"""Disposable PostgreSQL only; the connector always uses an in-memory HTTP transport."""

from dataclasses import replace
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.api.monitoring import _fetch_source_rows, _source_summary
from jobindex.cloud import queue
from jobindex.cloud import strategy_worker as worker
from jobindex.connectors.context import ConnectorContext
from jobindex.db.enums import TenantStatus, TransportClass
from jobindex.db.models import ChangeEvent, FetchRun, Job, JobOccurrence, Source

pytestmark = pytest.mark.db


async def source(session):
    token = uuid4().hex
    row = Source(
        platform_key="greenhouse",
        connector="greenhouse",
        tenant_key=token,
        entry_url=f"https://job-boards.greenhouse.io/{token}",
        enabled=False,
        tenant_status=TenantStatus.VALIDATED,
        transport_class=TransportClass.API_JSON,
        config={"strategy_methods": ["official_api"]},
        rate_limit_rps=10,
    )
    session.add(row)
    await session.flush()
    return row.id


async def enqueue(session, sid):
    return await session.scalar(
        text("""INSERT INTO serverless_task_queue(source_id,task_kind)
        VALUES (:source,'strategy_refresh') RETURNING id"""),
        {"source": sid},
    )


@pytest.fixture
def replies(monkeypatch):
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "1")
    script = []

    async def enter(ctx):
        def respond(req):
            result = script.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        ctx._client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        return ctx

    monkeypatch.setattr(ConnectorContext, "__aenter__", enter)
    return script


def listing():
    return httpx.Response(
        200,
        json={
            "jobs": [
                {
                    "id": 23,
                    "title": "Fixture",
                    "absolute_url": "https://jobs.example.test/apply?post=23",
                }
            ],
            "meta": {"total": 1},
        },
    )


async def admit_again(session, sid):
    # Advance admission in the fixture; leave the strategy checkpoint intact.
    await session.execute(text("UPDATE platform SET strategy_next_at=NULL WHERE key='greenhouse'"))
    await session.execute(
        text(
            "UPDATE source SET backoff_until=NULL, "
            "strategy_status=strategy_status-'request_after' WHERE id=:id"
        ),
        {"id": sid},
    )
    await session.execute(
        text("UPDATE serverless_task_queue SET next_claim_at=now() WHERE source_id=:id"),
        {"id": sid},
    )
    await session.commit()


async def test_success_restart_and_idempotency(db_session, replies):
    sid = await source(db_session)
    await enqueue(db_session, sid)
    await db_session.commit()
    replies.extend([listing(), listing()])
    first = await worker.run_strategy_dispatch(db_session, "one")
    assert first["succeeded"] == 1
    await enqueue(db_session, sid)
    await admit_again(db_session, sid)
    second = await worker.run_strategy_dispatch(db_session, "two")
    assert second["succeeded"] == 1 and not replies
    runs = list(
        await db_session.scalars(
            select(FetchRun).where(FetchRun.source_id == sid).order_by(FetchRun.finished_at)
        )
    )
    assert [(r.jobs_new, r.jobs_unchanged, r.listing_complete) for r in runs] == [
        (1, 0, True),
        (0, 1, True),
    ]
    assert runs[0].id != runs[1].id
    occurrence = (
        await db_session.scalars(select(JobOccurrence).where(JobOccurrence.source_id == sid))
    ).one()
    assert occurrence.fetch_run_id == runs[1].id and occurrence.external_id == "23"
    assert occurrence.apply_urls[0] == "https://jobs.example.test/apply?post=23"
    row = await db_session.get(Source, sid)
    assert row.enabled is False and row.strategy_status["method"] == "official_api"
    assert row.strategy_checkpoint and row.strategy_status["config_version"] == 1


@pytest.mark.parametrize("status", [401, 403, 429])
async def test_source_block_vs_shared_cooldown(db_session, replies, status):
    a, b = await source(db_session), await source(db_session)
    await enqueue(db_session, a)
    await db_session.commit()
    replies.append(httpx.Response(status, headers={"Retry-After": "180"} if status == 429 else {}))
    outcome = await worker.run_strategy_dispatch(db_session, "one")
    assert outcome["failed"] == 1
    run = (await db_session.scalars(select(FetchRun).where(FetchRun.source_id == a))).one()
    assert run.http_status == status and not run.listing_complete
    assert (await db_session.get(Source, b)).health == "healthy"
    summary = _source_summary(
        next(row for row in await _fetch_source_rows(db_session) if row["id"] == a)
    )
    assert summary["strategy"]["fetch_run_id"] == str(run.id)
    assert summary["task_state"] == ("pending" if status == 429 else "failed")
    assert summary["strategy"]["health"] == ("degraded" if status == 429 else "blocked")
    assert bool(summary["platform_cooldown_until"]) == (status == 429)
    await enqueue(db_session, b)
    await admit_again(db_session, b)
    if status == 429:
        remaining = await db_session.scalar(
            text("""SELECT extract(epoch FROM
            strategy_cooldown_until-clock_timestamp()) FROM platform WHERE key='greenhouse'""")
        )
        assert remaining > 175
        await db_session.commit()
        assert (await worker.run_strategy_dispatch(db_session, "two"))["claimed"] == 0
    else:
        assert outcome["retried"] == 0
        replies.append(listing())
        assert (await worker.run_strategy_dispatch(db_session, "two"))["succeeded"] == 1


async def test_bad_listing_never_marks_old_occurrence_missing(db_session, replies):
    sid = await source(db_session)
    await enqueue(db_session, sid)
    await db_session.commit()
    replies.extend([listing(), httpx.Response(200, json={"jobs": [], "meta": {"total": 1}})])
    good = await worker.run_strategy_dispatch(db_session, "one")
    await enqueue(db_session, sid)
    await admit_again(db_session, sid)
    bad = await worker.run_strategy_dispatch(db_session, "two")
    assert bad["failed"] == 1 and bad["retried"] == 1
    occurrence = (
        await db_session.scalars(select(JobOccurrence).where(JobOccurrence.source_id == sid))
    ).one()
    assert occurrence.is_live and str(occurrence.fetch_run_id) == good["tasks"][0]["fetch_run_id"]


@pytest.mark.parametrize("recovers", [False, True])
async def test_timeouts_keep_failure_streak_and_attempt_ids(
    db_session, replies, monkeypatch, recovers
):
    caps = worker.reviewed_capabilities()
    api = worker.Method.API
    caps["greenhouse"][api] = replace(caps["greenhouse"][api], backoff=0.000001)
    monkeypatch.setattr(worker, "reviewed_capabilities", lambda: caps)
    sid = await source(db_session)
    task_id = await enqueue(db_session, sid)
    await db_session.commit()
    replies.extend(
        [httpx.ReadTimeout("fixture"), listing() if recovers else httpx.ReadTimeout("fixture")]
    )
    assert (await worker.run_strategy_dispatch(db_session, "one"))["tasks"][0][
        "reason"
    ] == "retry_due"
    await admit_again(db_session, sid)
    result = await worker.run_strategy_dispatch(db_session, "two")
    assert result["tasks"][0]["reason"] == ("complete" if recovers else "methods_exhausted")
    runs = list(
        await db_session.scalars(
            select(FetchRun).where(FetchRun.queue_id == task_id).order_by(FetchRun.attempt)
        )
    )
    assert [(r.attempt, r.outcome) for r in runs] == [
        (1, "failure"),
        (2, "success" if recovers else "failure"),
    ]
    assert (await db_session.get(Source, sid)).strategy_status["attempts"][0][
        "consecutive_failures"
    ] == (0 if recovers else 2)


async def test_revoked_approval_and_default_dispatch_do_not_fetch(db_session, replies):
    # Clean any pre-existing tasks from the queue (e.g., from benchmark data generation)
    from sqlalchemy import text
    await db_session.execute(text("DELETE FROM serverless_task_queue"))
    await db_session.commit()

    sid = await source(db_session)
    await enqueue(db_session, sid)
    await db_session.commit()
    assert await queue.claim_batch(db_session, "synthetic", 5) == []
    row = await db_session.get(Source, sid)
    row.config = {}
    await db_session.commit()
    assert (await worker.run_strategy_dispatch(db_session, "real"))["claimed"] == 0


async def test_interrupted_claim_recovery_and_stale_owner(db_session, replies):
    sid = await source(db_session)
    task_id = await enqueue(db_session, sid)
    old, old_run = await worker._reserve(db_session, "old")
    await db_session.commit()
    await db_session.execute(
        text("""UPDATE serverless_task_queue SET
         heartbeat_at=clock_timestamp()-interval '45 seconds' WHERE id=:id"""),
        {"id": task_id},
    )
    await db_session.execute(
        text("""UPDATE platform SET strategy_lease_until=clock_timestamp()-interval '1 second',
                                   strategy_next_at=NULL WHERE key='greenhouse'""")
    )
    await db_session.commit()
    with pytest.raises(worker.LostClaim):
        async with db_session.begin():
            await worker._finish(db_session, "old", old, old_run)
    replies.append(listing())
    result = await worker.run_strategy_dispatch(db_session, "new")
    assert result["abandoned"] == result["succeeded"] == 1
    with pytest.raises(worker.LostClaim):
        async with db_session.begin():
            await worker._finish(db_session, "old", old, old_run)
    assert (await db_session.get(FetchRun, UUID(old_run))).outcome == "abandoned"
    assert (await db_session.get(Source, sid)).strategy_status["fetch_run_id"] == result["tasks"][
        0
    ]["fetch_run_id"]


@pytest.mark.parametrize("interrupt", [False, True])
async def test_failure_after_job_flush_cannot_publish_inventory(
    db_session, replies, monkeypatch, interrupt
):
    sid = await source(db_session)
    await enqueue(db_session, sid)
    await db_session.commit()
    replies.append(listing())
    original = worker.persist_greenhouse_posts

    async def fail(*args, **kwargs):
        await original(*args, **kwargs)
        await args[0].flush()
        if interrupt:
            raise worker.LostClaim("interrupted")
        raise SQLAlchemyError("injected")

    monkeypatch.setattr(worker, "persist_greenhouse_posts", fail)
    if interrupt:
        with pytest.raises(worker.LostClaim):
            await worker.run_strategy_dispatch(db_session, "worker")
    else:
        assert (await worker.run_strategy_dispatch(db_session, "worker"))["tasks"][0][
            "reason"
        ] == "ingestion_failed"
    assert not await db_session.scalar(select(Job.id).where(Job.origin_source_id == sid))
    assert not await db_session.scalar(
        select(JobOccurrence.id).where(JobOccurrence.source_id == sid)
    )
    run = (await db_session.scalars(select(FetchRun).where(FetchRun.source_id == sid))).one()
    assert not run.listing_complete and run.outcome == (None if interrupt else "failure")
    assert not await db_session.scalar(
        select(ChangeEvent.id).where(ChangeEvent.fetch_run_id == run.id)
    )
    if not interrupt:
        assert (await db_session.get(Source, sid)).strategy_checkpoint is None


async def test_independent_connections_compete_for_one_platform(db_engine, replies):
    # Only fixture sources and pending tasks are committed; both competing reservations roll back.
    async with AsyncSession(db_engine) as setup:
        a, b = await source(setup), await source(setup)
        await enqueue(setup, a)
        await enqueue(setup, b)
        await setup.commit()
    try:
        async with AsyncSession(db_engine) as one, AsyncSession(db_engine) as two:
            assert await worker._reserve(one, "first") is not None
            assert await worker._reserve(two, "second") is None
            await one.rollback()
            assert await worker._reserve(two, "second") is not None
            await two.rollback()
    finally:
        async with AsyncSession(db_engine) as cleanup:
            await cleanup.execute(
                text("DELETE FROM serverless_task_queue WHERE source_id IN (:a,:b)"),
                {"a": a, "b": b},
            )
            await cleanup.execute(delete(Source).where(Source.id.in_((a, b))))
            await cleanup.commit()


async def test_committed_admission_and_completed_task_replay(db_session, replies):
    a, b = await source(db_session), await source(db_session)
    await enqueue(db_session, a)
    old, run_id = await worker._reserve(db_session, "one")
    await db_session.commit()
    await enqueue(db_session, b)
    await db_session.commit()
    assert (await worker.run_strategy_dispatch(db_session, "two"))["claimed"] == 0
    replies.append(listing())
    async with db_session.begin():
        assert (await worker._finish(db_session, "one", old, run_id))["success"]
    with pytest.raises(worker.LostClaim):
        async with db_session.begin():
            await worker._finish(db_session, "one", old, run_id)
    assert (
        await db_session.scalar(
            select(func.count()).select_from(Job).where(Job.origin_source_id == a)
        )
        == 1
    )
    assert not await db_session.scalar(select(FetchRun.id).where(FetchRun.source_id == b))


@pytest.mark.parametrize(
    "fault", ["admission", "context", "http", "manager", "finalize", "success"]
)
async def test_strategy_endpoint_failure_boundary(db_session, monkeypatch, fault):
    from jobindex.api.app import create_app
    from jobindex.db.session import get_session

    sid = await source(db_session)
    task = await enqueue(db_session, sid)
    await db_session.execute(
        text("UPDATE serverless_task_queue SET max_attempts=1 WHERE id=:id"), {"id": task}
    )
    await db_session.commit()
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "fixture")
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "1")
    app = create_app()

    async def session_override():
        yield db_session

    app.dependency_overrides[get_session] = session_override

    def fail(*args, **kwargs):
        raise RuntimeError("sensitive-fixture-detail")

    def respond(request):
        if fault == "http":
            raise httpx.ReadError("sensitive-fixture-detail")
        return listing()

    # Keep real context construction, headers, retry policy, HTTPX and cleanup.
    original = httpx.AsyncClient.__init__

    def init(client, *args, **kwargs):
        if "transport" not in kwargs:
            kwargs["transport"] = httpx.MockTransport(respond)
        return original(client, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", init)
    if fault == "admission":
        monkeypatch.setattr(worker, "_finish", fail)
    elif fault == "context":
        monkeypatch.setattr(ConnectorContext, "__aenter__", fail)
    elif fault == "manager":
        monkeypatch.setattr(worker.ExtractionStrategyManager, "run", fail)
    elif fault == "finalize":
        monkeypatch.setattr(queue, "mark_task_succeeded", fail)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://fixture"
    ) as client:
        response = await client.post(
            "/api/extract", headers={"Authorization": "Bearer fixture"}, json={"mode": "strategy"}
        )
    assert response.status_code == 200
    result = response.json()["tasks"][0]
    run = (await db_session.scalars(select(FetchRun).where(FetchRun.queue_id == task))).one()
    ok = fault == "success"
    assert result["success"] is ok and run.listing_complete is ok
    assert result["fetch_run_id"] == str(run.id) and run.attempt == 1
    assert run.finished_at and run.outcome == ("success" if ok else "failure")
    assert "sensitive-fixture-detail" not in response.text + str(run.error_detail)
    source_claim = await db_session.execute(
        text("SELECT claimed_task_token FROM source WHERE id = :sid"),
        {"sid": sid},
    )
    assert source_claim.scalar_one() is None
    assert (
        await db_session.scalar(text("SELECT strategy_token FROM platform WHERE key='greenhouse'"))
        is None
    )
    assert await db_session.scalar(
        text("SELECT state FROM serverless_task_queue WHERE id=:id"), {"id": task}
    ) == ("succeeded" if ok else "failed")
    assert await db_session.scalar(
        select(func.count(Job.id)).where(Job.origin_source_id == sid)
    ) == int(ok)


async def test_exact_recovery_with_flag_off(db_session, monkeypatch):
    sid = await source(db_session)
    tid = await enqueue(db_session, sid)
    await db_session.execute(
        text("UPDATE serverless_task_queue SET max_attempts=1 WHERE id=:id"), {"id": tid}
    )
    task, fid = await worker._reserve(db_session, "original")
    await db_session.commit()
    args = (db_session, tid, sid, task["run_id"], UUID(fid))
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "0")
    assert not (await worker.recover_attempt(*args, False))["eligible"]
    await db_session.execute(
        text(
            "UPDATE serverless_task_queue SET heartbeat_at=now()-interval '1 minute' WHERE id=:id"
        ),
        {"id": tid},
    )
    await db_session.commit()
    assert not (await worker.recover_attempt(*args[:-1], uuid4(), True))["eligible"]
    preview = await worker.recover_attempt(*args, False)
    assert preview == {"eligible": True, "recovered": 0, "attempt": 1, "disposition": "abandoned"}
    assert (await worker.recover_attempt(*args, True))["recovered"] == 1
    assert not (await worker.recover_attempt(*args, True))["eligible"]
    with pytest.raises(worker.LostClaim):
        async with db_session.begin():
            await worker._finish(db_session, "original", task, fid)
    run = await db_session.get(FetchRun, UUID(fid))
    assert run.outcome == "abandoned" and run.worker_id == "original"
    assert run.attempt == 1 and not run.listing_complete and run.jobs_closed == 0
    assert (
        await db_session.scalar(
            text("SELECT count(*) FROM serverless_execution_log WHERE task_id=:id"), {"id": tid}
        )
        == 3
    )


async def test_recovery_skips_competing_lock(db_engine):
    # Commit only owned source/task/run. Model a dead worker without changing a shared platform.
    async with AsyncSession(db_engine) as setup:
        sid = await source(setup)
        tid = await enqueue(setup, sid)
        token = uuid4()
        rid = await setup.scalar(
            text("""
            UPDATE serverless_task_queue SET state='running', attempts=1, max_attempts=1,
            claim_token=:token, claimed_by='fixture', claimed_at=now()-interval '1 minute',
            heartbeat_at=now()-interval '1 minute' WHERE id=:id RETURNING run_id
        """),
            {"id": tid, "token": token},
        )
        fid = UUID(
            await queue.create_fetch_run_started(setup, str(sid), tid, "fixture", str(token))
        )
        await setup.commit()
    try:
        async with db_engine.connect() as connection, AsyncSession(db_engine) as two:
            outer = await connection.begin()
            async with AsyncSession(
                bind=connection, join_transaction_mode="create_savepoint"
            ) as one:
                assert (await worker.recover_attempt(one, tid, sid, rid, fid, True))[
                    "recovered"
                ] == 1
                # First recovery holds the queue lock until the physical commit.
                assert (await worker.recover_attempt(two, tid, sid, rid, fid, True))[
                    "recovered"
                ] == 0
            await outer.commit()
            assert (await worker.recover_attempt(two, tid, sid, rid, fid, True))["recovered"] == 0
    finally:
        async with AsyncSession(db_engine) as cleanup:
            await cleanup.execute(
                text("DELETE FROM serverless_execution_log WHERE task_id=:id"), {"id": tid}
            )
            await cleanup.execute(delete(FetchRun).where(FetchRun.id == fid))
            await cleanup.execute(
                text("DELETE FROM serverless_task_queue WHERE id=:id AND source_id=:sid"),
                {"id": tid, "sid": sid},
            )
            await cleanup.execute(delete(Source).where(Source.id == sid))
            await cleanup.commit()


async def test_cancel_database_statement_then_reuse_session(db_engine, capsys):
    """A cancelled in-flight asyncpg query must unwind before the recorder can reuse the session."""
    import asyncio
    import json

    from sqlalchemy import event

    from jobindex import runtime_trace as diag

    entered = asyncio.Event()

    def before_execute(conn, cursor, statement, parameters, context, executemany):
        if statement == "SELECT pg_sleep(30)":
            # Cancel once the driver yields during execution (no timing threshold).
            asyncio.get_running_loop().call_soon(entered.set)

    event.listen(db_engine.sync_engine, "before_cursor_execute", before_execute)
    try:
        async with AsyncSession(db_engine) as session:

            async def query():
                with diag.invocation(8):
                    async with diag.transaction(session, "execution"):
                        await session.execute(text("CREATE TEMP TABLE cancel_probe (id int)"))
                        await session.execute(text("SELECT pg_sleep(30)"))

            running = asyncio.create_task(query())
            try:
                await asyncio.wait_for(entered.wait(), 5)
            finally:
                running.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await running
            assert not session.in_transaction()
            async with session.begin():
                assert (
                    await session.scalar(text("SELECT to_regclass('pg_temp.cancel_probe')")) is None
                )
                assert await session.scalar(text("SELECT 1")) == 1
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", before_execute)
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(
        r["stage"] == "execution.rollback" and r["outcome"] == "context_unwound" for r in records
    )


async def test_lease_expires_at_final_fence(db_session, monkeypatch, replies, capsys):
    import json

    sid = await source(db_session)
    await enqueue(db_session, sid)
    await db_session.commit()
    original = worker.persist_greenhouse_posts

    async def expire(session, *args, **kwargs):
        await original(session, *args, **kwargs)
        await session.flush()
        await session.execute(
            text("""UPDATE platform SET strategy_lease_until=clock_timestamp()
                                  WHERE key='greenhouse'""")
        )

    monkeypatch.setattr(worker, "persist_greenhouse_posts", expire)
    replies.append(listing())
    with pytest.raises(worker.LostClaim):
        await worker.run_strategy_dispatch(db_session, "test")
    assert not await db_session.scalar(select(Job.id).where(Job.origin_source_id == sid))
    run = (await db_session.scalars(select(FetchRun).where(FetchRun.source_id == sid))).one()
    assert run.finished_at is None and run.jobs_closed == 0
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(
        r["stage"] == "finish.final_fence"
        and r["outcome"] == "error"
        and r["fetch_run_id"] == str(run.id)
        for r in records
    )
