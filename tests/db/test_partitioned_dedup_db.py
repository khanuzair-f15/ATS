"""B36 partitioned-dedup prototype + oversized-pool blocking tests.

Covers: liveness-bound arithmetic reconciliation (N≈18,253 touched
/ 18,289 zero-touched, correcting B30's 19,318), structural
oversized-pool blocking record + bounded retry cadence + retained
payload accounting + closure protection, partitioned candidate
generation exactness vs the production V3fix path (identical
components and canonicals), partitioned progress on a 25,000 pool
where the default path blocks, and NULL-prefix (unbackfilled)
exactness. Disposable PostgreSQL only.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from jobindex.connectors.base import RawPosting
from jobindex.db.enums import (
    EmploymentType,
    JobStatus,
    PlatformClass,
    RemoteStatus,
    TenantStatus,
    TransportClass,
)
from jobindex.db.ingestion import _assign_dedup
from jobindex.db.models import (
    FetchRun,
    IngestGeneration,
    IngestStagedPosting,
    Job,
    JobOccurrence,
    Platform,
    Source,
)
from jobindex.db.staged import (
    _blocked_backoff_s,
    _structural_block_reason,
    choose_segment_size,
    create_generation,
    generation_status,
    persist_next_segment,
    reserve_s,
    stage_postings,
)
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy
from jobindex.dedup import prefix_tokens, title_tokens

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
COMPANY = "Acme Inc"
COMPANY_NORM = "acme"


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


async def _source_run(session, tenant: str) -> tuple[Source, FetchRun]:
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
    source = Source(
        platform_key=PLATFORM, tenant_key=tenant,
        display_name=COMPANY, entry_url=f"https://jobs.fakeats.example/{tenant}",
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


async def _bulk_jobs(
    session,
    source: Source,
    specs: list[dict],
    *,
    backfill_prefix: bool = True,
    offset: int = 0,
) -> list:
    """Insert Job+Occurrence rows directly; returns job ids in order."""
    job_rows = []
    occ_rows = []
    ids = []
    for i, spec in enumerate(specs, start=offset):
        jid = uuid4()
        ids.append(jid)
        title = spec["title"]
        job_rows.append(
            {
                "id": jid,
                "origin_source_id": spec.get("source_id", source.id),
                "origin_external_id": spec.get("external_id", f"pool-{i}"),
                "title": title,
                "company": COMPANY,
                "company_normalized": COMPANY_NORM,
                "content_hash": f"h{i}".encode(),
                "city_raw": spec.get("city"),
                "country_code": spec.get("country"),
                "remote_status": spec.get("remote", RemoteStatus.UNKNOWN),
                "employment_type": spec.get("employment", EmploymentType.FULL_TIME),
                "status": JobStatus.OPEN,
                "first_seen_at": NOW + timedelta(seconds=i),
                "dedup_prefix": list(prefix_tokens(title)) if backfill_prefix else None,
                "dedup_token_count": len(title_tokens(title)) if backfill_prefix else None,
            }
        )
        occ_rows.append(
            {
                "id": uuid4(),
                "job_id": jid,
                "source_id": spec.get("source_id", source.id),
                "external_id": spec.get("external_id", f"pool-{i}"),
                "title_as_posted": title,
                "source_url": f"https://jobs.fakeats.example/acme/jobs/pool-{i}",
                "is_live": True,
                "last_seen_at": NOW,
            }
        )
    # Small batches: the conftest engine caps commands at 30 s and
    # bulk executemany under VM contention can exceed it at 5,000.
    for start in range(0, len(job_rows), 1000):
        await session.execute(insert(Job), job_rows[start : start + 1000])
        await session.execute(insert(JobOccurrence), occ_rows[start : start + 1000])
    await session.flush()
    return ids


async def _bulk_jobs_chunked(factory, source, specs, *, chunk=1000):
    """Load a large pool with one commit per chunk.

    A single-transaction 18k-25k pool fires 37k-50k deferred
    constraint triggers inside one COMMIT command, which the
    conftest engine caps at 30 s (S1 R3 commit timeouts; stale
    statistics after TRUNCATE+autoanalyze can flip guard lookups
    to a status_sort scan, ~12x per guard). Chunked commits bound
    each COMMIT to ~chunk rows; the final state is identical
    (same specs, same index-derived fields via offset).
    """
    ids = []
    for start in range(0, len(specs), chunk):
        async with factory() as s:
            async with s.begin():
                ids += await _bulk_jobs(
                    s, source, specs[start : start + chunk], offset=start
                )
    return ids


def _posting(i: int, title: str) -> RawPosting:
    return RawPosting(
        external_id=f"new-{i}",
        title=title,
        source_url=f"https://jobs.fakeats.example/acme/jobs/new-{i}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/new-{i}/apply",),
        description_html="<p>Build things</p>",
        location_raw="Austin, TX, US",
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw=COMPANY,
        employment_type_raw="Full-time",
        raw={"id": i},
    )


# ---------------------------------------------------------------------------
# Liveness-bound arithmetic (pure)
# ---------------------------------------------------------------------------


def test_liveness_bound_arithmetic() -> None:
    # Uzair simplified form: 1.25 x (1 + 0.00047N) = 12 -> N ~= 18,298.
    assert abs(1.25 * (1 + 0.00047 * 18298) - 12.0) < 0.01
    # Implementation-exact bounds (reserve_s at S=1):
    # touched (T=1, density 0): feasible through N=18,252.
    assert reserve_s(18252, 1, 1, 0.0) <= 12.0 < reserve_s(18253, 1, 1, 0.0)
    # zero-touched (T=0): feasible through N=18,288.
    assert reserve_s(18288, 1, 0, 0.0) <= 12.0 < reserve_s(18289, 1, 0, 0.0)
    # Realistic remaining deadline 14 s (budget 11): bound 16,552.
    assert reserve_s(16552, 1, 1, 0.0) <= 11.0 < reserve_s(16553, 1, 1, 0.0)
    # B30's 19,318 implies a 12.6 s ceiling, not 12.0 (arithmetic error).
    assert abs(1.25 * (1 + 0.00047 * 19318) - 12.6) < 0.01
    # choose_segment_size agrees at the boundary.
    assert choose_segment_size(18252, touched_estimate=None, remaining_s=15.0) == 1
    assert choose_segment_size(18253, touched_estimate=None, remaining_s=15.0) is None
    assert choose_segment_size(18256, touched_estimate=0, remaining_s=15.0) == 4
    assert choose_segment_size(18000, touched_estimate=None, remaining_s=15.0) == 6
    # Structural classification.
    assert _structural_block_reason(18253, 0.0, touched_estimate=1) == "oversized_pool_reserve"
    assert _structural_block_reason(18256, 0.0, touched_estimate=0) is None
    assert _structural_block_reason(31215, 0.0, touched_estimate=1) == "oversized_pool_memory"
    assert _structural_block_reason(10000, 0.0, touched_estimate=1) is None
    # Deadline-only infeasibility is not structural.
    assert choose_segment_size(10000, touched_estimate=10, remaining_s=4.0) is None
    assert _structural_block_reason(10000, 0.0, touched_estimate=10) is None
    # Backoff is bounded and monotone.
    assert _blocked_backoff_s(1) == 300.0
    assert _blocked_backoff_s(2) == 600.0
    assert _blocked_backoff_s(50) == 3600.0


# ---------------------------------------------------------------------------
# Oversized-pool blocking behaviour
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_oversized_pool_blocking(db_session_commit) -> None:
    session = db_session_commit
    source, run = await _source_run(session, "t-block")
    await session.commit()
    factory = _factory(session)
    # Pool beyond the touched liveness bound (18,253).
    specs = [{"title": f"Role {i} Specialist"} for i in range(18400)]
    await _bulk_jobs_chunked(factory, source, specs)
    # Stage a generation with new postings (touched > 0).
    async with factory() as s:
        async with s.begin():
            gen = await create_generation(s, source=source, run=run, claim_token=None)
            gen_id = gen.id
            await stage_postings(
                s, generation=gen,
                postings=[_posting(i, f"Fresh Role {i}") for i in range(5)],
                source=source, next_cursor=None, pagination_complete=True,
                total_expected=5,
            )
    result = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=None, deadline=None
    )
    assert result.state == "blocked"
    assert result.n_pool >= 18400
    assert result.retained_staged == 5
    assert result.retained_bytes > 0
    async with factory() as s:
        status = await generation_status(s, gen_id)
        assert status is not None
        assert status["blocked"] is True
        assert status["blocked_reason"] == "oversized_pool_reserve"
        assert status["blocked_attempts"] == 1
        assert status["coverage_limited"] is True
        assert status["retained_staged"] == 5
        assert status["next_retry_at"] is not None
        # Closure protection: pool jobs remain open, none closed.
        closed = await s.scalar(
            select(Job.id).where(Job.status == JobStatus.CLOSED).limit(1)
        )
        assert closed is None
    # Bounded cadence: immediate retry returns blocked without
    # re-running admission (attempts unchanged).
    again = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=None, deadline=None
    )
    assert again.state == "blocked"
    async with factory() as s:
        gen = await s.get(IngestGeneration, gen_id)
        assert gen is not None and gen.blocked_attempts == 1
        # Expire the retry window: admission re-runs and re-blocks
        # with incremented attempts and longer backoff.
        gen.next_retry_at = datetime.now(UTC) - timedelta(seconds=1)
        await s.commit()
    third = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=None, deadline=None
    )
    assert third.state == "blocked"
    async with factory() as s:
        gen = await s.get(IngestGeneration, gen_id)
        assert gen is not None and gen.blocked_attempts == 2
        # Supersession releases retained staged payloads (B30 cleanup).
        run2 = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW, worker_id="t2")
        s.add(run2)
        await s.flush()
        await create_generation(s, source=source, run=run2, claim_token=None)
        await s.commit()
        remaining = await s.scalar(
            select(IngestStagedPosting.external_id)
            .where(IngestStagedPosting.generation_id == gen_id)
            .limit(1)
        )
        assert remaining is None


# ---------------------------------------------------------------------------
# Partitioned exactness vs production
# ---------------------------------------------------------------------------


def _spec_pool() -> list[dict]:
    specs: list[dict] = []
    # Exact duplicates across sources/cities (same country).
    for _ in range(30):
        specs.append({"title": "Senior Software Engineer", "country": "US", "city": "Austin"})
        specs.append({"title": "Senior Software Engineer", "country": "US", "city": "Austin"})
    # Token chain: 7/8/9/10-token variants (transitive bridges).
    base = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf"]
    for extra in range(4):
        specs.append({"title": " ".join(base + ["hotel", "india", "juliet"][:extra]),
                      "country": "US"})
    # Hard negatives: identical title, conflicting country.
    specs.append({"title": "Data Analyst", "country": "US"})
    specs.append({"title": "Data Analyst", "country": "DE"})
    specs.append({"title": "Data Analyst", "country": None})
    # City conflict (non-remote) blocks; remote pair merges.
    specs.append({"title": "Product Manager", "country": "US", "city": "Austin",
                  "remote": RemoteStatus.ONSITE})
    specs.append({"title": "Product Manager", "country": "US", "city": "Denver",
                  "remote": RemoteStatus.ONSITE})
    specs.append({"title": "Support Lead", "country": "US", "city": "Austin",
                  "remote": RemoteStatus.REMOTE})
    specs.append({"title": "Support Lead", "country": "US", "city": "Denver",
                  "remote": RemoteStatus.REMOTE})
    # Diverse fillers with selective prefixes.
    roles = ["Designer", "Recruiter", "Accountant", "Lawyer", "Nurse",
             "Teacher", "Writer", "Analyst", "Architect", "Scientist"]
    for i in range(200):
        specs.append({"title": f"{roles[i % 10]} Specialist {i}", "country": "US"})
    return specs


async def _components(session) -> dict:
    rows = (
        await session.execute(
            select(Job.id, Job.cluster_id, Job.is_canonical).where(
                Job.company_normalized == COMPANY_NORM
            )
        )
    ).all()
    by_cluster: dict = {}
    canonical: dict = {}
    singletons = {}
    for r in rows:
        if r.cluster_id is None:
            singletons[r.id] = (frozenset({r.id}), r.id)
        else:
            by_cluster.setdefault(r.cluster_id, set()).add(r.id)
            if r.is_canonical:
                canonical[r.cluster_id] = r.id
    out = dict(singletons)
    for cid, members in by_cluster.items():
        frozen = frozenset(members)
        for m in members:
            out[m] = (frozen, canonical.get(cid))
    return out


async def _reset_clusters(session) -> None:
    await session.execute(
        update(Job).values(cluster_id=None, is_canonical=True, merged_into_job_id=None)
    )
    await session.execute(text("DELETE FROM job_cluster"))
    await session.commit()


@pytest.mark.asyncio
async def test_partitioned_matches_production(db_session_commit) -> None:
    session = db_session_commit
    source, _run = await _source_run(session, "t-exact")
    source2, _run2 = await _source_run(session, "t-exact2")
    await session.commit()
    factory = _factory(session)
    specs = _spec_pool()
    # Cross-source: second half originates from source2.
    for idx, spec in enumerate(specs):
        if idx % 2 == 1:
            spec["source_id"] = source2.id
    async with factory() as s:
        async with s.begin():
            ids = await _bulk_jobs(s, source, specs)
    touched_ids = ids[:80]  # duplicates, chain, hard negatives, bridges
    async with factory() as s:
        async with s.begin():
            touched = list(
                (await s.scalars(select(Job).where(Job.id.in_(touched_ids)))).all()
            )
            await _assign_dedup(s, touched)
        production = await _components(s)
    async with factory() as s:
        await _reset_clusters(s)
    async with factory() as s:
        async with s.begin():
            touched = list(
                (await s.scalars(select(Job).where(Job.id.in_(touched_ids)))).all()
            )
            await _assign_dedup(s, touched, partitioned=True)
        partitioned = await _components(s)
    assert partitioned == production
    # Sanity: duplicates clustered. B35 conflict-freedom (C-3
    # amendment): the unknown-country analyst (ids[66]) attaches to
    # exactly one of the US (ids[64]) / DE (ids[65]) sides; the two
    # known-conflicting sides never merge.
    assert ids[65] not in production[ids[64]][0]
    bridge_group = production[ids[66]][0]
    assert bridge_group in (frozenset({ids[64], ids[66]}), frozenset({ids[65], ids[66]}))
    assert ids[1] in production[ids[0]][0]
    # City-conflict onsite pair stays split; remote pair merges.
    assert ids[68] not in production[ids[67]][0]
    assert ids[70] in production[ids[69]][0]


@pytest.mark.asyncio
async def test_partitioned_null_prefix_exactness(db_session_commit) -> None:
    session = db_session_commit
    source, _run = await _source_run(session, "t-null")
    await session.commit()
    factory = _factory(session)
    specs = [
        {"title": "Senior Software Engineer", "country": "US"},
        {"title": "Senior Software Engineer", "country": "US"},
        {"title": "Senior Software Engineer", "country": "DE"},
        {"title": "Unique Role Alpha", "country": "US"},
    ]
    async with factory() as s:
        async with s.begin():
            ids = await _bulk_jobs(s, source, specs, backfill_prefix=False)
    async with factory() as s:
        async with s.begin():
            touched = list(
                (await s.scalars(select(Job).where(Job.id.in_(ids[:1])))).all()
            )
            await _assign_dedup(s, touched, partitioned=True)
        comps = await _components(s)
    assert ids[1] in comps[ids[0]][0]
    assert ids[2] not in comps[ids[0]][0]


# ---------------------------------------------------------------------------
# Partitioned progress on an oversized pool
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_partitioned_progresses_oversized_pool(db_session_commit) -> None:
    session = db_session_commit
    source, run = await _source_run(session, "t-big")
    pool_source, _pool_run = await _source_run(session, "t-big-pool")
    await session.commit()
    factory = _factory(session)
    # 25,000 cross-source pool (same company, other source) with
    # diverse prefixes (selective partitions). Pool jobs belong to
    # pool_source so finalization closure evaluation over `source`
    # sees only the staged listing (no 25k absent-job stale sweep).
    roles = ["Engineer", "Designer", "Analyst", "Manager", "Scientist",
             "Architect", "Recruiter", "Writer", "Lawyer", "Nurse",
             "Teacher", "Accountant", "Consultant", "Operator", "Planner"]
    specs = [
        {"title": f"{roles[i % 15]} Specialist {i % 977} Track {i}", "country": "US",
         "source_id": pool_source.id}
        for i in range(25000)
    ]
    await _bulk_jobs_chunked(factory, source, specs)
    # Default path blocks on this pool.
    async with factory() as s:
        async with s.begin():
            gen = await create_generation(s, source=source, run=run, claim_token=None)
            gen_id = gen.id
            await stage_postings(
                s, generation=gen,
                postings=[_posting(i, specs[i]["title"]) for i in range(20)],
                source=source, next_cursor=None, pagination_complete=True,
                total_expected=20,
            )
    blocked = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=None, deadline=None
    )
    assert blocked.state == "blocked"
    # Partitioned path progresses: expire retry window, persist with flag.
    async with factory() as s:
        gen = await s.get(IngestGeneration, gen_id)
        assert gen is not None
        gen.next_retry_at = datetime.now(UTC) - timedelta(seconds=1)
        await s.commit()
    result = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=None, deadline=None,
        partitioned_dedup=True,
    )
    assert result.state in ("persisted", "finalized")
    assert result.n_pool >= 25000
    assert result.n_eff < result.n_pool
    assert result.duration_s < 15.0
    async with factory() as s:
        status = await generation_status(s, gen_id)
        assert status is not None and status["blocked"] is False
