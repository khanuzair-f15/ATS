"""Scheduler enqueue + queue fencing + real-worker tests (Phase H C-5)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from tests.db.test_ingestion_generic import FakeConnector, make_source, posting

from jobindex.cloud import queue, worker
from jobindex.connectors.base import ListingPage
from jobindex.db.enums import (
    RefreshTier,
    SourceHealth,
    TenantStatus,
)
from jobindex.db.models import FetchRun, Job, Source
from jobindex.scheduler import due_sources, enqueue_due

pytestmark = pytest.mark.db


async def _due_source(session, **overrides) -> Source:
    source = await make_source(session)
    now = datetime.now(UTC)
    source.next_due_at = overrides.get("next_due_at", now - timedelta(hours=1))
    if "enabled" in overrides:
        source.enabled = overrides["enabled"]
    if "tenant_status" in overrides:
        source.tenant_status = overrides["tenant_status"]
    if "health" in overrides:
        source.health = overrides["health"]
    if "backoff_until" in overrides:
        source.backoff_until = overrides["backoff_until"]
    if "refresh_tier" in overrides:
        source.refresh_tier = overrides["refresh_tier"]
    await session.flush()
    return source


async def test_due_sources_filters_and_orders_by_tier(db_session):
    now = datetime.now(UTC)
    warm = await _due_source(db_session, refresh_tier=RefreshTier.WARM)
    hot = await _due_source(db_session, refresh_tier=RefreshTier.HOT)
    await _due_source(db_session, enabled=False)
    await _due_source(db_session, tenant_status=TenantStatus.CANDIDATE)
    await _due_source(db_session, health=SourceHealth.OPEN)
    await _due_source(db_session, next_due_at=now + timedelta(hours=5))
    await _due_source(db_session, backoff_until=now + timedelta(hours=1))

    due = await due_sources(db_session, now=now, limit=25)
    due_ids = [s.id for s in due if s.id in (warm.id, hot.id)]
    assert due_ids == [hot.id, warm.id]  # hot tier first
    assert len([s for s in due if s.platform_key == warm.platform_key]) == 2


async def test_enqueue_due_is_idempotent(db_session):
    source = await _due_source(db_session)
    first = await enqueue_due(db_session)
    mine = [t for t in first if t["source_id"] == str(source.id)]
    assert len(mine) == 1

    second = await enqueue_due(db_session)
    assert [t for t in second if t["source_id"] == str(source.id)] == []

    rows = (
        await db_session.execute(
            text("SELECT state, task_kind FROM serverless_task_queue WHERE source_id = :sid"),
            {"sid": str(source.id)},
        )
    ).all()
    assert rows == [("pending", "refresh")]


async def _claimed_task(session):
    source = await _due_source(session)
    inserted = await enqueue_due(session)
    task_id = next(t["task_id"] for t in inserted if t["source_id"] == str(source.id))
    claimed = await queue.claim_batch(session, worker_id="w1", batch_size=5)
    task = next(t for t in claimed if int(t["id"]) == task_id)
    return source, task


async def test_stale_worker_cannot_finalize_or_mark(db_session):
    source, task = await _claimed_task(db_session)
    fetch_run_id = await queue.create_fetch_run_started(
        db_session,
        source_id=str(source.id),
        queue_id=int(task["id"]),
        worker_id="w1",
        claim_token=str(task["claim_token"]),
    )
    stale_token = str(uuid4())
    assert (
        await queue.finalize_fetch_run(
            db_session,
            fetch_run_id,
            stale_token,
            outcome="success",
            worker_id="stale",
        )
        is False
    )
    assert (
        await queue.mark_task_succeeded(db_session, int(task["id"]), claim_token=stale_token)
        is False
    )
    assert (
        await queue.mark_task_failed(db_session, int(task["id"]), claim_token=stale_token) is False
    )
    assert (
        await queue.update_source_after_run(
            db_session,
            str(source.id),
            claim_token=stale_token,
            success=True,
            backoff_seconds=30,
            tier_seconds=60,
        )
        is False
    )
    # The rightful owner can still finalize, including the Phase H counters.
    assert (
        await queue.finalize_fetch_run(
            db_session,
            fetch_run_id,
            str(task["claim_token"]),
            outcome="success",
            worker_id="w1",
            jobs_found=4,
            jobs_rejected=1,
            jobs_unchanged=2,
        )
        is True
    )
    run = (await db_session.scalars(select(FetchRun).where(FetchRun.source_id == source.id))).one()
    assert (run.jobs_found, run.jobs_rejected, run.jobs_unchanged) == (4, 1, 2)
    assert (
        await queue.mark_task_succeeded(
            db_session, int(task["id"]), claim_token=str(task["claim_token"])
        )
        is True
    )


async def test_retry_task_fencing(db_session):
    _source, task = await _claimed_task(db_session)
    assert await queue.mark_task_failed(
        db_session, int(task["id"]), claim_token=str(task["claim_token"])
    )
    assert await queue.retry_task(db_session, int(task["id"]), 0, claim_token=str(uuid4())) is False
    assert (
        await queue.retry_task(db_session, int(task["id"]), 0, claim_token=str(task["claim_token"]))
        is True
    )


async def test_real_dispatch_requires_gate(db_session, monkeypatch):
    monkeypatch.delenv("JOBINDEX_REAL_EXTRACTION", raising=False)
    with pytest.raises(PermissionError):
        await worker.run_real_dispatch(db_session, "w-real")


async def test_real_dispatch_end_to_end(db_session, monkeypatch):
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "1")
    source = await _due_source(db_session)
    await enqueue_due(db_session)

    connector = FakeConnector(
        {None: ListingPage(postings=(posting("1"), posting("2")), is_last=True)}
    )
    result = await worker.run_real_dispatch(
        db_session, "w-real", connector_factory=lambda _source: connector
    )
    assert result["succeeded"] == 1
    task_result = result["tasks"][0]
    assert task_result["listing_complete"] is True
    assert task_result["jobs_found"] == 2

    jobs = list(await db_session.scalars(select(Job).where(Job.origin_source_id == source.id)))
    assert len(jobs) == 2
    run = (await db_session.scalars(select(FetchRun).where(FetchRun.source_id == source.id))).one()
    assert run.listing_complete is True and run.jobs_new == 2

    state = (
        await db_session.execute(
            text("SELECT state FROM serverless_task_queue WHERE source_id = :sid"),
            {"sid": str(source.id)},
        )
    ).scalar_one()
    assert state == "succeeded"


async def test_real_dispatch_resume_enqueues_follow_up(db_session, monkeypatch):
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "1")
    source = await _due_source(db_session)
    await enqueue_due(db_session)

    connector = FakeConnector(
        {
            None: ListingPage(postings=(posting("1"),), next_cursor="c2"),
            "c2": ListingPage(postings=(posting("2"),), is_last=True),
        }
    )
    # Zero per-task budget forces a checkpoint after the claim; the first
    # page still runs because the deadline is checked before fetching.
    result = await worker.run_real_dispatch(
        db_session,
        "w-real",
        time_budget_s=30.0,
        per_task_budget_s=0.0,
        connector_factory=lambda _source: connector,
    )
    assert result["resumed"] == 1

    rows = (
        await db_session.execute(
            text(
                "SELECT state, payload FROM serverless_task_queue "
                "WHERE source_id = :sid ORDER BY id"
            ),
            {"sid": str(source.id)},
        )
    ).all()
    assert [r[0] for r in rows] == ["succeeded", "pending"]
    payload = rows[1][1]
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload["cursor"] == "c2"
    assert payload["seen_external_ids"] == ["1"]

    # Second invocation resumes from the checkpoint and completes.
    result2 = await worker.run_real_dispatch(
        db_session, "w-real", connector_factory=lambda _source: connector
    )
    assert result2["succeeded"] == 1
    assert result2["tasks"][0]["listing_complete"] is True
    jobs = list(await db_session.scalars(select(Job).where(Job.origin_source_id == source.id)))
    assert len(jobs) == 2
