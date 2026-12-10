"""Generic ingestion engine tests (Phase H C-4) on disposable PostgreSQL.

A fake in-memory connector exercises the platform-agnostic path: full
runs, incomplete runs that must close nothing, the mass-closure guard,
legitimately empty boards (WS2 D3), per-posting rejection (WS2 D2),
detail-fetch wiring (WS2 D4), dedup occurrence preservation, resumable
pagination, and fetch_run evidence (WS2 D8).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.db.enums import (
    EmploymentType,
    FetchOutcome,
    JobStatus,
    PlatformClass,
    RemoteStatus,
    TenantStatus,
    TransportClass,
)
from jobindex.db.ingestion import ingest_listing
from jobindex.db.models import (
    ChangeEvent,
    FetchRun,
    Job,
    JobCluster,
    JobOccurrence,
    Platform,
    Source,
)
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy

pytestmark = pytest.mark.db

PLATFORM = "fakeats"
register_platform_policy(
    PLATFORM,
    SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"}),
    ),
)


def posting(
    external_id: str,
    title: str = "Senior Software Engineer",
    *,
    company: str = "Acme Inc",
    description: str = "<p>Build things</p>",
    location: str | None = "Austin, TX, US",
    salary: str | None = "$120,000 - $150,000 per year",
    remote: str | None = None,
    employment: str | None = "Full-time",
    url: str | None = None,
) -> RawPosting:
    return RawPosting(
        external_id=external_id,
        title=title,
        source_url=url or f"https://jobs.fakeats.example/acme/jobs/{external_id}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{external_id}/apply",),
        description_html=description,
        location_raw=location,
        salary_raw=salary,
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw=company,
        employment_type_raw=employment,
        remote_raw=remote,
        raw={"id": external_id},
    )


class FakeConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, pages: dict[str | None, ListingPage], *, fail_on: str | None = None):
        self.pages = pages
        self.fail_on = fail_on
        self.detail_calls = 0

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        if self.fail_on is not None and cursor == self.fail_on:
            raise RuntimeError("upstream exploded")
        return self.pages[cursor]

    async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
        self.detail_calls += 1
        from dataclasses import replace

        return replace(posting_, description_html="<p>Detailed description</p>")


async def make_source(session, tenant_key: str | None = None) -> Source:
    tenant_key = tenant_key or f"acme-{uuid4().hex[:8]}"
    existing = await session.get(Platform, PLATFORM)
    if existing is None:
        session.add(
            Platform(
                key=PLATFORM,
                display_name="Fake ATS",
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
        platform_key=PLATFORM,
        tenant_key=tenant_key,
        display_name="Acme Inc",
        entry_url=f"https://jobs.fakeats.example/{tenant_key}",
        transport_class=TransportClass.API_JSON,
        connector=PLATFORM,
        tenant_status=TenantStatus.VALIDATED,
        enabled=True,
    )
    session.add(source)
    await session.flush()
    return source


def two_page_connector() -> FakeConnector:
    return FakeConnector(
        {
            None: ListingPage(
                postings=(posting("1"), posting("2", title="Product Manager")),
                next_cursor="c2",
            ),
            "c2": ListingPage(postings=(posting("3", title="Designer"),), is_last=True),
        }
    )


async def test_full_run_persists_normalized_jobs_and_evidence(db_session):
    source = await make_source(db_session)
    result = await ingest_listing(db_session, source=source, connector=two_page_connector())
    assert result.outcome is FetchOutcome.SUCCESS
    assert result.listing_complete is True
    assert (result.jobs_found, result.jobs_new, result.jobs_rejected) == (3, 3, 0)
    assert result.pages_fetched == 2
    assert result.http_status == 200

    jobs = list(await db_session.scalars(select(Job).where(Job.origin_source_id == source.id)))
    assert len(jobs) == 3
    engineer = next(j for j in jobs if j.origin_external_id == "1")
    assert engineer.company == "Acme Inc"
    assert engineer.company_normalized == "acme"
    assert engineer.city_raw == "Austin"
    assert engineer.region_raw == "TX"
    assert engineer.country_code == "US"
    assert engineer.employment_type is EmploymentType.FULL_TIME
    assert str(engineer.salary_min) == "120000.00"
    assert str(engineer.salary_max) == "150000.00"
    assert engineer.salary_currency == "USD"
    assert engineer.status is JobStatus.OPEN
    assert engineer.description_hash is not None

    occurrences = list(
        await db_session.scalars(select(JobOccurrence).where(JobOccurrence.source_id == source.id))
    )
    assert len(occurrences) == 3 and all(o.is_live for o in occurrences)
    assert all(o.fetch_run_id == result.fetch_run_id for o in occurrences)

    run = await db_session.get(FetchRun, result.fetch_run_id)
    assert run.outcome is FetchOutcome.SUCCESS
    assert run.http_status == 200
    assert run.listing_complete is True
    assert run.duration_ms is not None and run.finished_at is not None

    events = list(
        await db_session.scalars(select(ChangeEvent).where(ChangeEvent.fetch_run_id == run.id))
    )
    assert {e.field for e in events} == {"status"}

    # Idempotent re-run: everything unchanged.
    again = await ingest_listing(db_session, source=source, connector=two_page_connector())
    assert (again.jobs_new, again.jobs_updated, again.jobs_unchanged) == (0, 0, 3)

    # Changed re-run: description + apply_urls changes record events
    # (regression: _event must receive the pending list, not the session).
    changed_connector = FakeConnector(
        {
            None: ListingPage(
                postings=(
                    replace(
                        posting("1", description="<p>Build other things</p>"),
                        apply_urls=("https://jobs.fakeats.example/acme/jobs/1/apply-v2",),
                    ),
                    posting("2", title="Product Manager"),
                ),
                next_cursor="c2",
            ),
            "c2": ListingPage(postings=(posting("3", title="Designer"),), is_last=True),
        }
    )
    changed = await ingest_listing(db_session, source=source, connector=changed_connector)
    assert (changed.jobs_new, changed.jobs_updated, changed.jobs_unchanged) == (0, 1, 2)
    changed_events = list(
        await db_session.scalars(
            select(ChangeEvent).where(ChangeEvent.fetch_run_id == changed.fetch_run_id)
        )
    )
    assert {e.field for e in changed_events} == {"description_hash", "apply_urls"}
    assert all(e.job_id == engineer.id for e in changed_events)


async def test_salary_only_change_emits_salary_events(db_session):
    """E-R11: a salary-only update on the generic path records
    salary_min/salary_max change_events, matching Greenhouse semantics
    (previously the generic path updated salary silently)."""
    source = await make_source(db_session)
    await ingest_listing(db_session, source=source, connector=two_page_connector())

    raised = FakeConnector(
        {
            None: ListingPage(
                postings=(
                    posting("1", salary="$160,000 - $200,000 per year"),
                    posting("2", title="Product Manager"),
                ),
                next_cursor="c2",
            ),
            "c2": ListingPage(postings=(posting("3", title="Designer"),), is_last=True),
        }
    )
    changed = await ingest_listing(db_session, source=source, connector=raised)
    assert (changed.jobs_new, changed.jobs_updated, changed.jobs_unchanged) == (0, 1, 2)
    events = list(
        await db_session.scalars(
            select(ChangeEvent).where(ChangeEvent.fetch_run_id == changed.fetch_run_id)
        )
    )
    assert {e.field for e in events} == {"salary_min", "salary_max"}
    by_field = {e.field: e for e in events}
    assert (by_field["salary_min"].old_value, by_field["salary_min"].new_value) == (
        "120000.00",
        "160000.00",
    )
    assert (by_field["salary_max"].old_value, by_field["salary_max"].new_value) == (
        "150000.00",
        "200000.00",
    )


async def test_incomplete_run_closes_nothing(db_session):
    source = await make_source(db_session)
    await ingest_listing(db_session, source=source, connector=two_page_connector())

    failing = FakeConnector(
        {None: ListingPage(postings=(posting("1"),), next_cursor="c2")}, fail_on="c2"
    )
    result = await ingest_listing(db_session, source=source, connector=failing)
    assert result.outcome is FetchOutcome.PARTIAL
    assert result.listing_complete is False
    assert result.jobs_closed == 0 and result.jobs_stale == 0

    jobs = list(await db_session.scalars(select(Job).where(Job.origin_source_id == source.id)))
    assert all(j.status is JobStatus.OPEN for j in jobs)
    occurrences = list(
        await db_session.scalars(select(JobOccurrence).where(JobOccurrence.source_id == source.id))
    )
    assert all(o.is_live for o in occurrences)


async def test_legitimately_empty_board_succeeds(db_session):
    source = await make_source(db_session)
    empty = FakeConnector({None: ListingPage(postings=(), is_last=True, total_expected=0)})
    result = await ingest_listing(db_session, source=source, connector=empty)
    assert result.outcome is FetchOutcome.SUCCESS
    assert result.listing_complete is True
    assert result.jobs_found == 0


async def test_per_posting_rejection_never_fails_listing(db_session):
    source = await make_source(db_session)
    page = ListingPage(
        postings=(
            posting("1"),
            posting("2", title="   "),
            posting("3", url="https://evil.example.com/jobs/3"),
            posting("1", title="Duplicate Id"),
        ),
        is_last=True,
    )
    result = await ingest_listing(db_session, source=source, connector=FakeConnector({None: page}))
    assert result.outcome is FetchOutcome.SUCCESS
    assert result.listing_complete is True
    assert (result.jobs_found, result.jobs_new, result.jobs_rejected) == (4, 1, 3)


async def test_total_mismatch_is_not_complete(db_session):
    source = await make_source(db_session)
    page = ListingPage(postings=(posting("1"),), is_last=True, total_expected=5)
    result = await ingest_listing(db_session, source=source, connector=FakeConnector({None: page}))
    assert result.listing_complete is False
    assert result.outcome is FetchOutcome.PARTIAL
    assert result.jobs_new == 1  # seen postings still persist


async def test_detail_fetch_wired_when_description_missing(db_session):
    source = await make_source(db_session)
    connector = FakeConnector(
        {None: ListingPage(postings=(posting("1", description=""),), is_last=True)}
    )
    result = await ingest_listing(db_session, source=source, connector=connector)
    assert connector.detail_calls == 1
    assert result.detail_fetches == 1
    occurrence = (
        await db_session.scalars(select(JobOccurrence).where(JobOccurrence.source_id == source.id))
    ).one()
    assert occurrence.last_verified_at is not None
    job = await db_session.get(Job, occurrence.job_id)
    assert job.description_hash is not None


async def test_resumable_pagination_checkpoint(db_session):
    source = await make_source(db_session)
    connector = two_page_connector()
    first = await ingest_listing(db_session, source=source, connector=connector, max_pages=1)
    assert first.outcome is FetchOutcome.PARTIAL
    assert first.resumable is True
    assert first.next_cursor == "c2"
    assert first.seen_external_ids == frozenset({"1", "2"})

    second = await ingest_listing(
        db_session,
        source=source,
        connector=connector,
        start_cursor=first.next_cursor,
        seen_external_ids=first.seen_external_ids,
        rejected_before=first.jobs_rejected,
    )
    assert second.outcome is FetchOutcome.SUCCESS
    assert second.listing_complete is True
    assert second.jobs_new == 1
    assert second.seen_external_ids == frozenset({"1", "2", "3"})


async def test_mass_closure_guard_defers_then_confirms(db_session):
    source = await make_source(db_session)
    many = tuple(posting(str(i), title=f"Engineer {i}") for i in range(30))
    seed = FakeConnector({None: ListingPage(postings=many, is_last=True)})
    seeded = await ingest_listing(db_session, source=source, connector=seed)
    assert seeded.jobs_new == 30

    empty = FakeConnector({None: ListingPage(postings=(), is_last=True, total_expected=0)})
    staled = await ingest_listing(db_session, source=source, connector=empty)
    assert staled.jobs_stale == 30 and staled.jobs_closed == 0

    # Age the stale markers past the 72h closure window, but keep the
    # confirming complete run older than stale_since so the guard must
    # defer: no second consecutive complete absence exists yet.
    now = datetime.now(UTC)
    await db_session.execute(
        update(Job)
        .where(Job.origin_source_id == source.id)
        .values(stale_since_at=now - timedelta(hours=100))
    )
    await db_session.execute(
        update(FetchRun)
        .where(FetchRun.source_id == source.id)
        .values(started_at=now - timedelta(hours=200))
    )
    await db_session.flush()

    deferred = await ingest_listing(db_session, source=source, connector=empty)
    assert deferred.jobs_closed == 0
    assert deferred.closures_deferred == 30

    confirmed = await ingest_listing(db_session, source=source, connector=empty)
    assert confirmed.jobs_closed == 30
    jobs = list(await db_session.scalars(select(Job).where(Job.origin_source_id == source.id)))
    assert all(j.status is JobStatus.CLOSED for j in jobs)


async def test_small_closure_under_threshold_closes(db_session):
    source = await make_source(db_session)
    seed = FakeConnector({None: ListingPage(postings=(posting("1"), posting("2")), is_last=True)})
    await ingest_listing(db_session, source=source, connector=seed)
    empty = FakeConnector({None: ListingPage(postings=(), is_last=True, total_expected=0)})
    staled = await ingest_listing(db_session, source=source, connector=empty)
    assert staled.jobs_stale == 2

    now = datetime.now(UTC)
    await db_session.execute(
        update(Job)
        .where(Job.origin_source_id == source.id)
        .values(stale_since_at=now - timedelta(hours=100))
    )
    await db_session.flush()
    closed = await ingest_listing(db_session, source=source, connector=empty)
    assert closed.jobs_closed == 2
    assert closed.closures_deferred == 0


async def test_dedup_clusters_without_deleting_occurrences(db_session):
    source_a = await make_source(db_session)
    source_b = await make_source(db_session)
    page = FakeConnector({None: ListingPage(postings=(posting("1"),), is_last=True)})
    await ingest_listing(db_session, source=source_a, connector=page)
    await ingest_listing(db_session, source=source_b, connector=page)

    jobs = list(await db_session.scalars(select(Job).order_by(Job.first_seen_at, Job.id)))
    mine = [j for j in jobs if j.origin_source_id in (source_a.id, source_b.id)]
    assert len(mine) == 2
    assert all(j.cluster_id is not None for j in mine)
    assert mine[0].cluster_id == mine[1].cluster_id
    canonical = [j for j in mine if j.is_canonical]
    merged = [j for j in mine if not j.is_canonical]
    assert len(canonical) == 1 and len(merged) == 1
    assert merged[0].merged_into_job_id == canonical[0].id

    occurrences = list(
        await db_session.scalars(
            select(JobOccurrence).where(JobOccurrence.source_id.in_([source_a.id, source_b.id]))
        )
    )
    assert len(occurrences) == 2  # dedup never deletes occurrences

    cluster = await db_session.get(JobCluster, mine[0].cluster_id)
    assert cluster is not None and cluster.canonical_job_id == canonical[0].id


async def test_dedup_never_merges_distinct_companies(db_session):
    source_a = await make_source(db_session)
    source_b = await make_source(db_session)
    await ingest_listing(
        db_session,
        source=source_a,
        connector=FakeConnector({None: ListingPage(postings=(posting("1"),), is_last=True)}),
    )
    await ingest_listing(
        db_session,
        source=source_b,
        connector=FakeConnector(
            {None: ListingPage(postings=(posting("1", company="Globex LLC"),), is_last=True)}
        ),
    )
    jobs = [
        j
        for j in await db_session.scalars(select(Job))
        if j.origin_source_id in (source_a.id, source_b.id)
    ]
    assert len(jobs) == 2
    assert all(j.cluster_id is None for j in jobs)


async def test_windowed_connector_never_completes(db_session):
    source = await make_source(db_session)
    await ingest_listing(db_session, source=source, connector=two_page_connector())

    class Windowed(FakeConnector):
        completeness = Completeness.WINDOWED

    windowed = Windowed({None: ListingPage(postings=(posting("1"),), is_last=True)})
    result = await ingest_listing(db_session, source=source, connector=windowed)
    assert result.outcome is FetchOutcome.SUCCESS
    assert result.listing_complete is False
    assert result.jobs_stale == 0 and result.jobs_closed == 0
    jobs = list(await db_session.scalars(select(Job).where(Job.origin_source_id == source.id)))
    assert all(j.status is JobStatus.OPEN for j in jobs)


async def test_remote_and_unknown_normalization_honesty(db_session):
    source = await make_source(db_session)
    page = ListingPage(
        postings=(
            posting("1", remote="Remote", salary=None),
            posting("2", title="Analyst", salary="competitive", location="Somewhere"),
        ),
        is_last=True,
    )
    await ingest_listing(db_session, source=source, connector=FakeConnector({None: page}))
    jobs = {
        j.origin_external_id: j
        for j in await db_session.scalars(select(Job).where(Job.origin_source_id == source.id))
    }
    assert jobs["1"].remote_status is RemoteStatus.REMOTE
    assert jobs["1"].salary_min is None  # no salary evidence -> honest NULL
    assert jobs["2"].salary_min is None  # "competitive" is not evidence
    assert jobs["2"].country_code is None
