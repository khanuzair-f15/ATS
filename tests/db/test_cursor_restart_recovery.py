"""Restart-recovery + closure-gate integration for cursor-walk connectors.

JI-PROMPT-2026-12-10-02 (Track D resume): proves on disposable PostgreSQL
that a segmented (deadline/max-pages stopped) iCIMS run closes nothing,
that resuming from the persisted cursor converges to the complete set,
and that only a subsequent complete run closes a genuinely removed job.
"""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select

from jobindex.connectors.context import ConnectorConfig, ConnectorContext, RateLimitConfig
from jobindex.connectors.icims import IcimsConnector
from jobindex.connectors.icims import discover_board as icims_discover
from jobindex.db.enums import CoverageState, FetchOutcome, JobStatus, PlatformClass, TenantStatus
from jobindex.db.ingestion import ingest_listing
from jobindex.db.models import Job, Platform, Source

pytestmark = pytest.mark.db

PAGES = {0: [1, 2], 1: [3, 4], 2: [5]}
ALL_IDS = [1, 2, 3, 4, 5]


def _page(page: int, total_pages: int, ids: list[int]) -> bytes:
    cards = "".join(
        f'<li class="iCIMS_JobCardItem"><a href="/jobs/{i}/job-{i}/job">Job {i}</a>'
        f"<dl><dt>Location</dt><dd>City</dd></dl></li>"
        for i in ids
    )
    return (
        f"<html><body><div>Page {page + 1} of {total_pages}</div><ul>{cards}</ul></body></html>"
    ).encode()


def _detail(job_id: int) -> bytes:
    return (
        '<html><body><script type="application/ld+json">'
        '{"@type":"JobPosting","title":"Job ' + str(job_id) + '",'
        '"description":"<p>Synthetic iCIMS description ' + str(job_id) + '.</p>",'
        '"datePosted":"2026-12-01T00:00:00Z",'
        '"hiringOrganization":{"@type":"Organization","name":"Benchco"}}'
        "</script></body></html>"
    ).encode()


def _handler(pages: dict[int, list[int]], sitemap_ids: list[int]):
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/sitemap.xml"):
            urls = "".join(
                f"<url><loc>https://careers-benchco.icims.com/jobs/{i}/job-{i}/job</loc></url>"
                for i in sitemap_ids
            )
            return httpx.Response(200, content=f"<urlset>{urls}</urlset>".encode())
        if "/jobs/search" not in url and "/jobs/" in url and url.endswith("in_iframe=1"):
            job_id = int(url.split("/jobs/")[1].split("/")[0])
            return httpx.Response(200, content=_detail(job_id))
        page = int(request.url.params.get("pr", "0"))
        return httpx.Response(200, content=_page(page, len(pages), pages.get(page, [])))

    return handle


def _connector(monkeypatch, tenant, handler, source_id: str):
    context = ConnectorContext(
        ConnectorConfig(
            "icims",
            tenant,
            source_id,
            max_attempts=1,
            rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
            retry_base_wait=0,
            retry_max_wait=0,
            retry_jitter=0,
        )
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    monkeypatch.setattr(context, "_client", client)
    monkeypatch.setattr(
        "jobindex.connectors.context.resolve_public_ips",
        lambda host_, port: _ips(),
    )
    return IcimsConnector(context), client


async def _ips() -> list[str]:
    return ["93.184.216.34"]


async def _make_source(session, tenant) -> Source:
    if await session.get(Platform, "icims") is None:
        session.add(
            Platform(
                key="icims",
                display_name="icims",
                family="ats",
                platform_class=PlatformClass.C1,
                wave="S3",
                transport="board_api",
                auth_kind="none",
                coverage_state=CoverageState.IMPLEMENTED,
                coverage_reason="test",
                notes="test",
            )
        )
        await session.flush()
    source = Source(
        platform_key="icims",
        tenant_key=tenant.tenant_key,
        display_name=tenant.tenant_key,
        entry_url=tenant.entry_url,
        transport_class="board_api",
        connector="icims",
        tenant_status=TenantStatus.VALIDATED,
        enabled=True,
    )
    session.add(source)
    await session.flush()
    return source


async def _jobs(session, source) -> list[Job]:
    return list(await session.scalars(select(Job).where(Job.origin_source_id == source.id)))


async def test_icims_segmented_run_closes_nothing_then_resume_converges(db_session, monkeypatch):
    tenant = icims_discover("https://careers-benchco.icims.com")
    source = await _make_source(db_session, tenant)

    # 1. Complete run persists all five jobs.
    connector, client = _connector(monkeypatch, tenant, _handler(PAGES, ALL_IDS), str(source.id))
    async with client:
        full = await ingest_listing(db_session, source=source, connector=connector, tenant=tenant)
    assert full.outcome is FetchOutcome.SUCCESS
    assert full.listing_complete is True
    assert full.jobs_new == 5

    # 2. Segmented run stopped after one page: incomplete, closes nothing.
    connector, client = _connector(monkeypatch, tenant, _handler(PAGES, ALL_IDS), str(source.id))
    async with client:
        segment = await ingest_listing(
            db_session, source=source, connector=connector, tenant=tenant, max_pages=1
        )
    assert segment.listing_complete is False
    assert segment.jobs_closed == 0
    assert segment.next_cursor is not None
    jobs = await _jobs(db_session, source)
    assert len(jobs) == 5
    assert all(job.status is JobStatus.OPEN for job in jobs)

    # 3. Resume from the segment cursor converges to the complete set.
    connector, client = _connector(monkeypatch, tenant, _handler(PAGES, ALL_IDS), str(source.id))
    async with client:
        resumed = await ingest_listing(
            db_session,
            source=source,
            connector=connector,
            tenant=tenant,
            start_cursor=segment.next_cursor,
            seen_external_ids=segment.seen_external_ids,
        )
    assert resumed.listing_complete is True
    assert resumed.jobs_closed == 0
    jobs = await _jobs(db_session, source)
    assert len(jobs) == 5
    assert all(job.status is JobStatus.OPEN for job in jobs)

    # 4. A complete run with job 5 genuinely removed marks it STALE
    # (C-4: first absence never closes); a second consecutive complete
    # absence closes exactly it.
    pages_without_5 = {0: [1, 2], 1: [3, 4]}
    connector, client = _connector(
        monkeypatch, tenant, _handler(pages_without_5, [1, 2, 3, 4]), str(source.id)
    )
    async with client:
        first_absent = await ingest_listing(
            db_session, source=source, connector=connector, tenant=tenant
        )
    assert first_absent.listing_complete is True
    assert first_absent.jobs_closed == 0
    assert first_absent.jobs_stale == 1

    # Closure additionally requires stale > 72h (job_closure_candidates
    # view); simulate the passage of time, then a further complete
    # absence closes exactly the removed job.
    from datetime import timedelta

    jobs = await _jobs(db_session, source)
    stale = [j for j in jobs if j.status is JobStatus.STALE]
    assert len(stale) == 1
    stale[0].stale_since_at -= timedelta(hours=73)
    await db_session.flush()

    connector, client = _connector(
        monkeypatch, tenant, _handler(pages_without_5, [1, 2, 3, 4]), str(source.id)
    )
    async with client:
        final = await ingest_listing(db_session, source=source, connector=connector, tenant=tenant)
    assert final.listing_complete is True
    assert final.jobs_closed == 1
    jobs = await _jobs(db_session, source)
    closed = [j for j in jobs if j.status is JobStatus.CLOSED]
    assert len(closed) == 1
    assert all(j.status is JobStatus.OPEN for j in jobs if j not in closed)
