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
    first = await runner.run_once(db_session, commit=True)
    second = await runner.run_once(db_session, commit=True)
    assert first.jobs_new == 1 and second.jobs_unchanged == 1 and second.jobs_new == 0
    assert first.id != second.id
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
    assert occurrence.fetch_run_id == second.id
    await db_session.refresh(candidate)
    assert not candidate.enabled and candidate.tenant_status == TenantStatus.CANDIDATE


async def test_failure_records_health_and_restores_candidate(db_session, candidate, upstream):
    upstream.append(403)
    run = await runner.run_once(db_session, commit=True)
    await db_session.refresh(candidate)
    assert run.outcome == "failure" and run.error_class == "blocked"
    assert not candidate.enabled and candidate.tenant_status == TenantStatus.CANDIDATE
    assert candidate.health == "degraded" and candidate.consecutive_failures == 1


async def test_storage_failure_rolls_back_activation_and_ingestion(db_session, candidate, upstream):
    upstream.append(200)
    original = runner.ingest_greenhouse

    async def fail(*args):
        await original(*args)
        raise RuntimeError("injected failure after flush")

    with patch.object(runner, "ingest_greenhouse", fail), pytest.raises(RuntimeError):
        await runner.run_once(db_session, commit=True)
    await db_session.refresh(candidate)
    assert not candidate.enabled and candidate.tenant_status == TenantStatus.CANDIDATE
    assert candidate.last_attempt_at is None
    assert not await db_session.scalar(
        select(FetchRun.id).where(FetchRun.source_id == candidate.id)
    )
    assert not await db_session.scalar(select(Job.id).where(Job.origin_source_id == candidate.id))


async def test_mismatched_registered_url_refused_before_fetch(db_session, candidate, upstream):
    candidate.entry_url += "/jobs/42"
    await db_session.commit()
    with pytest.raises(runner.Refused):
        await runner.run_once(db_session, commit=True)
    assert not upstream
