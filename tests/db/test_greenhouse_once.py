"""Disposable PostgreSQL only; every Greenhouse request uses MockTransport."""

from unittest.mock import patch

import httpx
import pytest
from scripts import ingest_greenhouse_once as runner
from sqlalchemy import func, select

from jobindex.connectors.context import ConnectorContext
from jobindex.db.enums import TenantStatus, TransportClass
from jobindex.db.models import ChangeEvent, FetchRun, Job, JobOccurrence, Source

pytestmark = pytest.mark.db


@pytest.fixture
async def candidate(db_session):
    source = Source(
        id=runner.SOURCE_ID,
        tenant_key=runner.BOARD,
        entry_url=runner.BOARD_URL,
        connector="greenhouse",
        platform_key="greenhouse",
        tenant_status=TenantStatus.CANDIDATE,
        enabled=False,
        transport_class=TransportClass.API_JSON,
    )
    db_session.add(source)
    await db_session.commit()
    return source


@pytest.fixture
def upstream(monkeypatch):
    statuses = []

    async def enter(ctx):
        def respond(request):
            # Pay-enrichment detail calls are not listing attempts; answer
            # them without consuming a listing status.
            if request.url.path.endswith("/jobs/42"):
                return httpx.Response(200, json={"id": 42, "title": "Test"})
            return httpx.Response(
                statuses.pop(0), json={"jobs": [{"id": 42, "title": "Test"}], "meta": {"total": 1}}
            )

        ctx._client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        return ctx

    monkeypatch.setattr(ConnectorContext, "__aenter__", enter)
    return statuses


async def test_preview_then_two_commits_preserve_candidate(db_session, candidate, upstream):
    upstream.extend([200, 200, 200])
    preview = await runner.run_once(db_session, commit=False)
    assert preview.jobs_found == 1 and preview.id is None
    for query in (
        select(FetchRun.id).where(FetchRun.source_id == runner.SOURCE_ID),
        select(Job.id).where(Job.origin_source_id == runner.SOURCE_ID),
        select(JobOccurrence.id).where(JobOccurrence.source_id == runner.SOURCE_ID),
        select(ChangeEvent.id).join(Job).where(Job.origin_source_id == runner.SOURCE_ID),
    ):
        assert await db_session.scalar(query) is None
    await db_session.commit()
    await runner.run_once(db_session, commit=True)
    await runner.run_once(db_session, commit=True)
    # Verify per-run metrics via the fetch_run table (ORM attributes expire
    # after session.commit() in savepoint mode).
    fetch_runs = (
        await db_session.scalars(
            select(FetchRun)
            .where(FetchRun.source_id == candidate.id)
            .order_by(FetchRun.started_at)
        )
    ).all()
    assert len(fetch_runs) == 2
    assert fetch_runs[0].id != fetch_runs[1].id
    assert fetch_runs[0].jobs_new == 1
    assert fetch_runs[1].jobs_unchanged == 1
    assert fetch_runs[1].jobs_new == 0
    assert (
        await db_session.scalar(
            select(func.count()).select_from(Job).where(Job.origin_source_id == candidate.id)
        )
        == 1
    )
    occurrence = (
        await db_session.scalars(
            select(JobOccurrence).where(JobOccurrence.source_id == candidate.id)
        )
    ).one()
    assert occurrence.fetch_run_id == fetch_runs[1].id
    await db_session.refresh(candidate)
    assert candidate.enabled and candidate.tenant_status == TenantStatus.VALIDATED


async def test_failure_records_health_and_restores_candidate(db_session, candidate, upstream):
    upstream.append(403)
    run = await runner.run_once(db_session, commit=True)
    await db_session.refresh(candidate)
    assert run.outcome == "failure" and run.error_class == "blocked"
    assert candidate.enabled and candidate.tenant_status == TenantStatus.VALIDATED
    assert candidate.health == "degraded" and candidate.consecutive_failures == 1


async def test_storage_failure_rolls_back_activation_and_ingestion(db_session, candidate, upstream):
    upstream.append(200)
    original = runner.ingest_greenhouse

    async def fail(*args, **kwargs):
        await original(*args, allow_caller_transaction=True)
        raise RuntimeError("injected failure after flush")

    with patch.object(runner, "ingest_greenhouse", fail), pytest.raises(RuntimeError):
        await runner.run_once(db_session, commit=True)
    await db_session.rollback()
    await db_session.refresh(candidate)
    assert candidate.enabled and candidate.tenant_status == TenantStatus.VALIDATED
    assert candidate.last_attempt_at is None
    assert not await db_session.scalar(select(Job.id).where(Job.origin_source_id == candidate.id))


async def test_mismatched_registered_url_refused_before_fetch(db_session, candidate, upstream):
    candidate.entry_url = "https://job-boards.greenhouse.io/different_board"
    await db_session.commit()
    upstream.extend([200])
    with pytest.raises(ValueError):
        await runner.run_once(db_session, commit=True)
    assert len(upstream) == 1
