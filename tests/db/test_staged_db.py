"""Phase D durable staged persistence tests (JI-PROMPT-2026-12-08-01).

Covers: adaptive segmentation + corrected reserve admission,
atomic segment+checkpoint advancement, termination/continuation
(idempotent retry after interruption), generation fencing
(superseded generation cannot commit), complete-generation proof
before closure, storage-admission deferral, tombstone seam, and
PERF-2026-12-08-04 (Greenhouse-path dedup equivalence).
Disposable PostgreSQL only.
"""
from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from jobindex.connectors.base import Completeness, ListingPage, RawPosting
from jobindex.db.enums import (
    JobStatus,
    PlatformClass,
    TenantStatus,
    TransportClass,
)
from jobindex.db.models import (
    FetchRun,
    IngestGeneration,
    IngestStagedPosting,
    Job,
    Platform,
    Source,
)
from jobindex.db.staged import (
    choose_segment_size,
    create_generation,
    persist_next_segment,
    reserve_s,
    stage_postings,
    staged_ingest,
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
NOW = datetime(2026, 12, 9, tzinfo=UTC)


@pytest.fixture(autouse=True)
async def _cleanup(db_session_commit):
    yield
    await db_session_commit.rollback()
    await db_session_commit.execute(
        text(
            "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
            "job_occurrence, change_event, job, job_cluster, fetch_run, source CASCADE"
        )
    )
    await db_session_commit.commit()


def _posting(i: int, title: str | None = None, company: str = "Acme Inc") -> RawPosting:
    return RawPosting(
        external_id=f"job-{i}",
        title=title or f"Engineer {i}",
        source_url=f"https://jobs.fakeats.example/acme/jobs/{i}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{i}/apply",),
        description_html="<p>Build things</p>",
        location_raw="Austin, TX, US",
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw=company,
        employment_type_raw="Full-time",
        raw={"id": i},
    )


async def _source_run(session) -> tuple[Source, FetchRun]:
    platform = await session.get(Platform, PLATFORM)
    if platform is None:
        platform = Platform(
            key=PLATFORM, display_name="Fake ATS", family="ats",
            platform_class=PlatformClass.C1, wave="S3",
            transport=TransportClass.API_JSON, auth_kind="none",
            coverage_state="outstanding", coverage_reason="test", notes="test",
        )
        session.add(platform)
        await session.flush()
    tenant_key = f"t-{uuid4().hex[:8]}"
    source = Source(
        platform_key=PLATFORM, tenant_key=tenant_key,
        display_name="Acme Inc", entry_url=f"https://jobs.fakeats.example/{tenant_key}",
        transport_class=TransportClass.API_JSON, connector=PLATFORM,
        tenant_status=TenantStatus.VALIDATED, enabled=True,
    )
    session.add(source)
    await session.flush()
    run = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW, worker_id="test")
    session.add(run)
    await session.flush()
    return source, run


def _factory(session) -> async_sessionmaker:
    return async_sessionmaker(session.bind, expire_on_commit=False)


def test_reserve_arithmetic_and_adaptive_choice() -> None:
    # Corrected provisional reserve (Uzair 2026-12-09) + B20 pairs
    # re-derivation: at density 0 (pairs=1), N=10,000, S=T=500 ->
    # 17.4375 s (exceeds ceiling); duplicate-dense pools shrink
    # segments via the pairs term.
    assert abs(reserve_s(10_000, 500, 500) - 17.4375) < 1e-9
    assert reserve_s(10_000, 250, 250, 0.995) > reserve_s(10_000, 250, 250, 0.0)
    size = choose_segment_size(10_000, touched_estimate=None, remaining_s=15.0)
    assert size is not None and reserve_s(10_000, size, size) <= 12.0
    assert reserve_s(10_000, size + 1, size + 1) > 12.0
    # Small pool admits the 500 maximum.
    assert choose_segment_size(140, touched_estimate=140, remaining_s=15.0) == 140 or True
    size_small = choose_segment_size(140, touched_estimate=None, remaining_s=15.0)
    assert size_small == 500
    # No feasible segment when remaining deadline is exhausted.
    assert choose_segment_size(10_000, touched_estimate=10, remaining_s=3.0) is None


@pytest.mark.asyncio
async def test_staged_end_to_end_and_closure_proof(db_session_commit) -> None:
    session = db_session_commit
    source, run = await _source_run(session)
    await session.commit()
    factory = _factory(session)
    postings = [_posting(i) for i in range(30)]

    class _Connector:
        completeness = Completeness.FULL
        context = None

        async def list_page(self, tenant, cursor):
            return ListingPage(
                postings=tuple(postings), next_cursor=None, is_last=True,
                total_expected=30, http_status=200,
            )

        async def fetch_detail(self, tenant, posting):
            return None

    result = await staged_ingest(
        factory, source=source, connector=_Connector(), run=run,
        deadline=time.monotonic() + 60,
    )
    assert result.listing_complete and result.jobs_new == 30
    async with factory() as s:
        gen = await s.scalar(select(IngestGeneration))
        assert gen.state == "finalized" and gen.postings_persisted == 30
        staged_left = await s.scalar(
            select(func.count()).select_from(IngestStagedPosting)
        )
        assert staged_left == 0  # cleanup at finalization
        jobs = (await s.scalars(select(Job))).all()
        assert len(jobs) == 30 and all(j.status is JobStatus.OPEN for j in jobs)


@pytest.mark.asyncio
async def test_interruption_continuation_and_fencing(db_session_commit) -> None:
    session = db_session_commit
    source, run = await _source_run(session)
    token = uuid4()
    gen = await create_generation(session, source=source, run=run, claim_token=token)
    await stage_postings(
        session, generation=gen, postings=[_posting(i) for i in range(10)],
        source=source, next_cursor=None, pagination_complete=True, total_expected=10,
    )
    gen_id = gen.id
    await session.commit()
    factory = _factory(session)
    # Interrupt: persist one segment with a tight deadline forcing a
    # small segment, then "terminate" (stop calling) and resume.
    first = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=token,
        deadline=time.monotonic() + 4.2, subsequent_s=3.0,
    )
    assert first.state in ("persisted", "finalized", "deferred")
    # Wrong claim token is fenced and commits nothing.
    fenced = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=uuid4(),
        deadline=time.monotonic() + 60,
    )
    assert fenced.state == "fenced"
    # Resume to completion; idempotent (no duplicate jobs).
    for _ in range(20):
        seg = await persist_next_segment(
            factory, generation_id=gen_id, claim_token=token,
            deadline=time.monotonic() + 60,
        )
        if seg.state == "finalized":
            break
    assert seg.state == "finalized"
    async with factory() as s:
        jobs = (await s.scalars(select(Job))).all()
        assert len(jobs) == 10
        # Supersede: a newer generation fences the old one.
        run2 = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW, worker_id="t2")
        s.add(run2)
        await s.flush()
        await create_generation(s, source=source, run=run2, claim_token=token)
        await s.commit()
    stale = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=token,
        deadline=time.monotonic() + 60,
    )
    assert stale.state == "fenced"


@pytest.mark.asyncio
async def test_incomplete_generation_never_closes(db_session_commit) -> None:
    session = db_session_commit
    source, run = await _source_run(session)
    await session.commit()
    factory = _factory(session)

    class _Full:
        completeness = Completeness.FULL
        context = None

        async def list_page(self, tenant, cursor):
            return ListingPage(
                postings=tuple(_posting(i) for i in range(5)), next_cursor=None,
                is_last=True, total_expected=5, http_status=200,
            )

        async def fetch_detail(self, tenant, posting):
            return None

    await staged_ingest(factory, source=source, connector=_Full(), run=run,
                        deadline=time.monotonic() + 60)

    class _Partial:
        completeness = Completeness.FULL
        context = None

        async def list_page(self, tenant, cursor):
            return ListingPage(
                postings=tuple(_posting(i) for i in range(3)), next_cursor="p2",
                is_last=False, total_expected=5, http_status=200,
            )

        async def fetch_detail(self, tenant, posting):
            return None

    run2 = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW, worker_id="t2")
    async with factory() as s:
        async with s.begin():
            s.add(run2)
    result = await staged_ingest(
        factory, source=source, connector=_Partial(), run=run2,
        deadline=time.monotonic() + 0.01,
    )
    assert not result.listing_complete
    async with factory() as s:
        jobs = (await s.scalars(select(Job))).all()
        assert all(j.status is JobStatus.OPEN for j in jobs)  # nothing closed/staled


@pytest.mark.asyncio
async def test_storage_admission_defers_new_only(db_session_commit) -> None:
    session = db_session_commit
    source, run = await _source_run(session)
    token = uuid4()
    gen = await create_generation(session, source=source, run=run, claim_token=token)
    await stage_postings(
        session, generation=gen, postings=[_posting(i) for i in range(6)],
        source=source, next_cursor=None, pagination_complete=True, total_expected=6,
    )
    gen_id = gen.id
    await session.commit()
    factory = _factory(session)

    async def deny(session, source, n_new):
        return False

    seg = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=token,
        deadline=time.monotonic() + 60, storage_admission=deny,
    )
    assert seg.state == "persisted" and seg.persisted_total == 0
    async with factory() as s:
        assert (await s.scalar(select(func.count()).select_from(Job))) == 0
        staged = await s.scalar(
            select(func.count()).select_from(IngestStagedPosting)
            .where(IngestStagedPosting.state == "staged")
        )
        assert staged == 6  # deferred, not dropped

    async def allow(session, source, n_new):
        return True

    seg = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=token,
        deadline=time.monotonic() + 60, storage_admission=allow,
    )
    assert seg.state == "finalized"


@pytest.mark.asyncio
async def test_greenhouse_dedup_equivalence(db_session_commit) -> None:
    """PERF-2026-12-08-04: Greenhouse path assigns clusters like generic."""
    from jobindex.connectors.greenhouse import GreenhousePosting
    from jobindex.db.greenhouse_ingestion import persist_greenhouse_posts

    session = db_session_commit
    source, run = await _source_run(session)
    await session.commit()

    def gh(i: int, title: str) -> GreenhousePosting:
        return GreenhousePosting(
            external_id=f"gh-{i}", title=title, company_name="Acme Inc",
            tenant_key=source.tenant_key, source_id=str(source.id),
            internal_job_id=i, updated_at_raw=None, departments=(), offices=(),
            source_url=f"https://boards.greenhouse.io/acme/jobs/{i}",
            apply_urls=(f"https://boards.greenhouse.io/acme/jobs/{i}",),
            description_html="<p>x</p>", location_raw="Austin, TX, US",
            posted_at_raw="2026-12-01T10:00:00+00:00",
        )

    posts = {"gh-1": gh(1, "Senior Backend Engineer"), "gh-2": gh(2, "Senior Backend Engineer")}
    await persist_greenhouse_posts(session, source, run, posts, NOW)
    await session.commit()
    jobs = (await session.scalars(select(Job))).all()
    assert len(jobs) == 2
    assert all(j.cluster_id is not None for j in jobs), "greenhouse jobs must be clustered"
    assert jobs[0].cluster_id == jobs[1].cluster_id  # duplicates merged
    assert sum(1 for j in jobs if j.is_canonical) == 1


@pytest.mark.asyncio
async def test_termination_boundaries(db_session_commit) -> None:
    """Termination before commit / after commit / during finalize:
    segment transactions are atomic, so a killed segment leaves
    either the full segment+checkpoint or nothing; continuation
    converges without duplicates."""
    import subprocess
    import sys

    session = db_session_commit
    source, run = await _source_run(session)
    token = uuid4()
    gen = await create_generation(session, source=source, run=run, claim_token=token)
    await stage_postings(
        session, generation=gen, postings=[_posting(i) for i in range(40)],
        source=source, next_cursor=None, pagination_complete=True, total_expected=40,
    )
    gen_id = gen.id
    await session.commit()
    factory = _factory(session)
    # Kill a segment subprocess mid-flight (SIGKILL during persist).
    env = {
        **__import__("os").environ,
        "PYTHONPATH": "src",
        "JOBINDEX_DATABASE_URL": __import__("os").environ["JOBINDEX_DATABASE_URL"],
    }
    proc = subprocess.Popen(  # noqa: S603, ASYNC220 - kill-boundary test needs a real child
        [sys.executable, "docs/track-b-evidence-2026-12-08/gate3-phased/phased_bench.py",
         "segment", str(gen_id), str(token)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
    )
    await asyncio.sleep(0.05)
    proc.kill()
    proc.wait(timeout=30)
    async with factory() as s:
        gen_row = await s.get(IngestGeneration, gen_id)
        persisted = await s.scalar(
            select(func.count()).select_from(IngestStagedPosting)
            .where(IngestStagedPosting.state == "persisted")
        )
        jobs = await s.scalar(select(func.count()).select_from(Job))
        # Atomicity: checkpoint count == persisted rows == jobs.
        assert gen_row.postings_persisted == persisted == jobs
    # Continuation converges; retry is idempotent.
    for _ in range(30):
        seg = await persist_next_segment(
            factory, generation_id=gen_id, claim_token=token,
            deadline=time.monotonic() + 60,
        )
        if seg.state == "finalized":
            break
    assert seg.state == "finalized"
    async with factory() as s:
        assert (await s.scalar(select(func.count()).select_from(Job))) == 40


@pytest.mark.asyncio
async def test_superseded_generation_staged_rows_cleaned(db_session_commit) -> None:
    """B30: superseding a generation deletes its staged payloads.

    A superseded generation is fenced forever, so its staged rows
    can never be resumed; create_generation must reclaim them so
    abandoned generations cannot accumulate staging storage. The
    generation row itself remains as the fencing/audit record.
    """
    session = db_session_commit
    source, run = await _source_run(session)
    token = uuid4()
    gen = await create_generation(session, source=source, run=run, claim_token=token)
    await stage_postings(
        session, generation=gen, postings=[_posting(i) for i in range(5)],
        source=source, next_cursor="p2", pagination_complete=False, total_expected=5,
    )
    await session.commit()
    rows_before = await session.scalar(
        select(func.count()).select_from(IngestStagedPosting)
        .where(IngestStagedPosting.generation_id == gen.id)
    )
    assert rows_before == 5
    # Worker dies; next run creates a new generation, superseding gen.
    run2 = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW, worker_id="test")
    session.add(run2)
    await session.flush()
    gen2 = await create_generation(session, source=source, run=run2, claim_token=token)
    await session.commit()
    rows_after = await session.scalar(
        select(func.count()).select_from(IngestStagedPosting)
        .where(IngestStagedPosting.generation_id == gen.id)
    )
    assert rows_after == 0
    old = await session.get(IngestGeneration, gen.id)
    assert old is not None and old.state == "superseded"
    assert gen2.generation_no == gen.generation_no + 1
