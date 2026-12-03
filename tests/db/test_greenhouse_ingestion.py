"""Real PostgreSQL transactions with a local HTTPX transport; no upstream requests."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, event, func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from jobindex.connectors.base import ListingPage
from jobindex.connectors.context import ConnectorConfig, ConnectorContext
from jobindex.connectors.greenhouse import GreenhouseConnector, discover_board
from jobindex.db.enums import TenantStatus
from jobindex.db.greenhouse import register_board
from jobindex.db.greenhouse_ingestion import ingest_greenhouse
from jobindex.db.models import ChangeEvent, FetchRun, Job, JobOccurrence, Source

pytestmark = pytest.mark.db
FIXTURE = Path(__file__).parents[1] / "fixtures" / "greenhouse" / "atlas.json"


def jobs():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["jobs"]


async def board(session):
    tenant = discover_board("https://boards.greenhouse.io/" + uuid4().hex)
    source_id = await register_board(session, tenant.entry_url)
    source = await session.get(Source, source_id)
    source.enabled, source.tenant_status = True, TenantStatus.VALIDATED
    await session.flush()
    return source_id, tenant


async def ingest(
    session,
    identity,
    rows=None,
    *,
    status=200,
    partial=False,
):
    source_id, tenant = identity
    rows = jobs() if rows is None else rows
    config = ConnectorConfig("greenhouse", tenant, str(source_id), max_retries=1)
    context = ConnectorContext(config)
    response = httpx.Response(
        status,
        json={
            "jobs": rows,
            "meta": {"total": len({r["id"] for r in rows if isinstance(r, dict) and "id" in r})},
        },
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response)) as client:
        with patch.object(context, "_client", client):
            connector = GreenhouseConnector(context)
            if partial:
                page = await connector.list_page(tenant)
                with patch.object(
                    connector, "list_page", AsyncMock(return_value=ListingPage(page.postings))
                ):
                    return await ingest_greenhouse(
                        session,
                        source_id,
                        connector,
                        allow_caller_transaction=True,
                    )
            run = await ingest_greenhouse(
                session,
                source_id,
                connector,
                allow_caller_transaction=True,
            )
            await session.commit()
            return run


async def test_http_callback_runs_without_active_session_transaction(db_session_commit):
    identity = await board(db_session_commit)
    await db_session_commit.commit()
    source_id, tenant = identity
    config = ConnectorConfig("greenhouse", tenant, str(source_id), max_retries=1)
    context = ConnectorContext(config)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"jobs": []}))
    ) as client:
        with patch.object(context, "_client", client):
            connector = GreenhouseConnector(context)

            async def no_transaction_callback(_tenant):
                assert db_session_commit.in_transaction() is False
                return ListingPage(postings=())

            with patch.object(connector, "list_page", no_transaction_callback):
                run = await ingest_greenhouse(db_session_commit, source_id, connector)
                assert run.finished_at is not None
                await db_session_commit.commit()

    await db_session_commit.execute(delete(FetchRun).where(FetchRun.source_id == source_id))
    await db_session_commit.execute(delete(Source).where(Source.id == source_id))
    await db_session_commit.commit()


async def test_insert_repeat_changes_and_provenance(db_session):
    identity = await board(db_session)
    rows = jobs()
    run = await ingest(db_session, identity, [*rows, rows[0]])
    assert (run.jobs_found, run.jobs_new, run.jobs_updated, run.jobs_rejected) == (2, 2, 0, 0)
    occurrences = list(
        await db_session.scalars(
            select(JobOccurrence)
            .where(JobOccurrence.source_id == identity[0])
            .order_by(JobOccurrence.external_id)
        )
    )
    assert len(occurrences) == 2
    first = occurrences[0]
    assert first.external_id == "10"
    assert first.apply_urls == [rows[0]["absolute_url"]]
    assert all(o.fetch_run_id == run.id for o in occurrences)
    initial_id = first.job_id
    repeat = await ingest(db_session, identity, rows)
    assert (repeat.jobs_found, repeat.jobs_new, repeat.jobs_updated, repeat.jobs_unchanged) == (
        2,
        0,
        0,
        2,
    )
    assert first.fetch_run_id == repeat.id
    rows[0].update(title="Senior engineer", content="Build robots", location={"name": "Delhi"})
    changed = await ingest(db_session, identity, rows)
    assert (changed.jobs_new, changed.jobs_updated, changed.jobs_unchanged) == (0, 1, 1)
    changes = list(
        await db_session.scalars(select(ChangeEvent).where(ChangeEvent.fetch_run_id == changed.id))
    )
    # description_html changes now tracked via description_hash
    assert {e.field for e in changes} == {"title", "location_raw", "description_hash"}
    assert all(e.job_id == initial_id and e.occurrence_id == first.id for e in changes)
    assert not await db_session.scalar(
        select(ChangeEvent.id).where(ChangeEvent.fetch_run_id == repeat.id)
    )
    assert (
        await db_session.scalar(
            select(func.count()).select_from(Job).where(Job.origin_source_id == identity[0])
        )
        == 2
    )
    await db_session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.mark.parametrize("case", ["conflict", "partial", "blocked", "empty", "invalid_time"])
async def test_unsafe_listing_preserves_jobs_and_degrades_health(db_session, case):
    identity = await board(db_session)
    good = await ingest(db_session, identity)
    rows = jobs()[:1]
    if case == "conflict":
        rows.append({**rows[0], "title": "conflict"})
    if case == "empty":
        rows.clear()
    if case == "invalid_time":
        rows[0]["first_published"] = "yesterday"
    bad = await ingest(
        db_session,
        identity,
        rows,
        partial=case == "partial",
        status=403 if case == "blocked" else 200,
    )
    assert not bad.listing_complete and bad.outcome in {"failure", "partial"}
    assert bad.jobs_rejected == int(case in {"conflict", "invalid_time"})
    assert (bad.jobs_new, bad.jobs_updated, bad.jobs_stale, bad.jobs_closed) == (0, 0, 0, 0)
    assert list(
        await db_session.scalars(
            select(JobOccurrence.fetch_run_id).where(
                JobOccurrence.source_id == identity[0], JobOccurrence.is_live
            )
        )
    ) == [good.id, good.id]
    source = await db_session.get(Source, identity[0])
    assert source.health == "degraded" and source.consecutive_failures == 1
    assert source.last_success_at == good.finished_at


async def test_absence_requires_confirmation_and_reappearance_reopens(db_session):
    identity = await board(db_session)
    await ingest(db_session, identity)
    remaining = jobs()[:1]
    first = await ingest(db_session, identity, remaining)
    assert (first.jobs_stale, first.jobs_closed) == (1, 0)
    job = (
        await db_session.scalars(
            select(Job).where(Job.origin_source_id == identity[0], Job.origin_external_id == "11")
        )
    ).one()
    assert job.status == "stale"
    assert (await ingest(db_session, identity, remaining)).jobs_closed == 0
    job.stale_since_at = datetime.now(UTC) - timedelta(hours=73)
    await db_session.flush()
    assert (await ingest(db_session, identity, remaining, partial=True)).jobs_closed == 0
    confirmed = await ingest(db_session, identity, remaining)
    assert confirmed.jobs_closed == 1 and job.status == "closed"
    assert job.closure_evidence_kind == "absent_from_full_listing"
    reopen = await ingest(db_session, identity)
    assert reopen.jobs_updated == 1 and job.status == "open" and job.closure_evidence_at is None
    await db_session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def test_tenants_and_queue_ownership(db_session):
    a, b = await board(db_session), await board(db_session)
    await ingest(db_session, a)
    await ingest(db_session, b)
    await ingest(db_session, a, jobs()[:1])
    unrelated = list(await db_session.scalars(select(Job).where(Job.origin_source_id == b[0])))
    assert len(unrelated) == 2 and all(j.status == "open" for j in unrelated)
    await db_session.execute(
        text("UPDATE source SET claimed_task_token = :token WHERE id = :id"),
        {"token": uuid4(), "id": a[0]},
    )
    with pytest.raises(ValueError, match="unavailable"):
        await ingest(db_session, a)
    with pytest.raises(ValueError, match="does not own"):
        await ingest(db_session, (b[0], a[1]))


async def test_exception_after_job_flush_rolls_back_whole_attempt(db_session):
    identity = await board(db_session)

    def abort(*_):
        raise RuntimeError("injected audit failure")

    event.listen(ChangeEvent, "before_insert", abort)
    try:
        with pytest.raises(RuntimeError, match="injected audit failure"):
            await ingest(db_session, identity)
    finally:
        event.remove(ChangeEvent, "before_insert", abort)
    for model, column in [
        (Job, Job.origin_source_id),
        (FetchRun, FetchRun.source_id),
        (JobOccurrence, JobOccurrence.source_id),
    ]:
        assert not await db_session.scalar(select(model.id).where(column == identity[0]))
    assert (await db_session.get(Source, identity[0])).last_attempt_at is None
    assert (await ingest(db_session, identity)).jobs_new == 2


async def test_concurrent_source_owner_excludes_second_connection(db_engine):
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    async with sessions() as setup:
        identity = await board(setup)
        await setup.commit()
    source_id, tenant = identity
    try:
        async with sessions() as first, sessions() as second:
            # First ingests and holds the source claim (transaction left open).
            config = ConnectorConfig("greenhouse", tenant, str(source_id), max_retries=1)
            context = ConnectorContext(config)
            response = httpx.Response(
                200,
                json={"jobs": jobs(), "meta": {"total": len(jobs())}},
            )
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(lambda _: response)
            ) as client:
                with patch.object(context, "_client", client):
                    connector = GreenhouseConnector(context)
                    run = await ingest_greenhouse(
                        first, source_id, connector, allow_caller_transaction=True
                    )
                    assert run.jobs_new == 2
                    # While first holds the claim, second is excluded.
                    with pytest.raises(ValueError, match="unavailable"):
                        await ingest(second, identity)
            # first rolls back, releasing the claim.
            await first.rollback()
            assert (await ingest(second, identity)).jobs_new == 2
            await second.rollback()
    finally:
        async with sessions() as cleanup:
            await cleanup.execute(delete(ChangeEvent).where(ChangeEvent.fetch_run_id.in_(
                select(FetchRun.id).where(FetchRun.source_id == identity[0])
            )))
            await cleanup.execute(delete(FetchRun).where(FetchRun.source_id == identity[0]))
            await cleanup.execute(
                delete(JobOccurrence).where(JobOccurrence.source_id == identity[0])
            )
            await cleanup.execute(delete(Job).where(Job.origin_source_id == identity[0]))
            await cleanup.execute(delete(Source).where(Source.id == identity[0]))
            await cleanup.commit()


async def test_disabled_source_cannot_initiate_http(db_session):
    """A disabled source (enabled=False) cannot initiate external HTTP."""
    source_id, tenant = await board(db_session)
    # Disable the source
    source = await db_session.get(Source, source_id)
    source.enabled = False
    await db_session.commit()

    config = ConnectorConfig("greenhouse", tenant, str(source_id), max_retries=1)
    context = ConnectorContext(config)
    response = httpx.Response(
        200, json={"jobs": jobs(), "meta": {"total": len(jobs())}}
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: response)
    ) as client:
        with patch.object(context, "_client", client):
            connector = GreenhouseConnector(context)
            with pytest.raises(ValueError, match="unavailable"):
                await ingest_greenhouse(
                    db_session, source_id, connector, allow_caller_transaction=True
                )
    await db_session.rollback()


async def test_unvalidated_source_cannot_initiate_http(db_session):
    """A CANDIDATE status source (unvalidated) cannot initiate external HTTP."""
    source_id, tenant = await board(db_session)
    # Keep source enabled but set to CANDIDATE (unvalidated)
    source = await db_session.get(Source, source_id)
    source.enabled = True
    source.tenant_status = TenantStatus.CANDIDATE
    await db_session.commit()

    config = ConnectorConfig("greenhouse", tenant, str(source_id), max_retries=1)
    context = ConnectorContext(config)
    response = httpx.Response(
        200, json={"jobs": jobs(), "meta": {"total": len(jobs())}}
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: response)
    ) as client:
        with patch.object(context, "_client", client):
            connector = GreenhouseConnector(context)
            with pytest.raises(ValueError, match="unavailable"):
                await ingest_greenhouse(
                    db_session, source_id, connector, allow_caller_transaction=True
                )
    await db_session.rollback()


async def test_disabled_and_candidate_source_cannot_initiate_http(db_session):
    """A disabled AND CANDIDATE source cannot initiate external HTTP."""
    source_id, tenant = await board(db_session)
    source = await db_session.get(Source, source_id)
    source.enabled = False
    source.tenant_status = TenantStatus.CANDIDATE
    await db_session.commit()

    config = ConnectorConfig("greenhouse", tenant, str(source_id), max_retries=1)
    context = ConnectorContext(config)
    response = httpx.Response(
        200, json={"jobs": jobs(), "meta": {"total": len(jobs())}}
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: response)
    ) as client:
        with patch.object(context, "_client", client):
            connector = GreenhouseConnector(context)
            with pytest.raises(ValueError, match="unavailable"):
                await ingest_greenhouse(
                    db_session, source_id, connector, allow_caller_transaction=True
                )
    await db_session.rollback()


async def test_live_occurrence_on_another_source_protects_origin_job(db_session):
    origin, mirror = await board(db_session), await board(db_session)
    await ingest(db_session, origin)
    job = (
        await db_session.scalars(
            select(Job).where(Job.origin_source_id == origin[0], Job.origin_external_id == "11")
        )
    ).one()
    mirror_post = JobOccurrence(
        job_id=job.id,
        source_id=mirror[0],
        external_id="mirror-11",
        source_url=mirror[1].entry_url,
        title_as_posted=job.title,
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    db_session.add(mirror_post)
    await db_session.flush()
    run = await ingest(db_session, origin, jobs()[:1])
    assert (run.jobs_stale, run.jobs_closed, job.status, mirror_post.is_live) == (
        0,
        0,
        "open",
        True,
    )
