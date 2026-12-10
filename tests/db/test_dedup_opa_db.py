"""OP-A dedup integrity + V3fix regression tests (JI-PROMPT-2026-12-08-01).

Covers PERF-2026-12-08-02 (deferred canonical trigger abort on
same-transaction canonical flips), PERF-2026-12-08-03 (cross-cluster
steal without union), V3fix decision equivalence against a
brute-force reference on randomized/adversarial fixtures, and
touched-job filtering invalidations. Disposable PostgreSQL only.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.db.enums import (
    EmploymentType,
    JobStatus,
    PlatformClass,
    RemoteStatus,
    TenantStatus,
    TransportClass,
)
from jobindex.db.ingestion import DEDUP_VERSION, _assign_dedup, ingest_listing
from jobindex.db.models import Job, JobCluster, JobOccurrence, Platform, Source
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy
from jobindex.dedup import is_duplicate
from jobindex.normalize import NormalizedPosting

pytestmark = pytest.mark.db

PLATFORM = "fakeats"
register_platform_policy(
    PLATFORM,
    SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"}),
    ),
)

NOW = datetime(2026, 12, 8, tzinfo=UTC)


@pytest.fixture(autouse=True)
async def _cleanup_committed(db_session_commit):
    """db_session_commit persists; wipe dedup tables after each test."""
    yield
    await db_session_commit.rollback()
    await db_session_commit.execute(
        text(
            "TRUNCATE job_enrichment, job_occurrence, change_event, "
            "job, job_cluster, fetch_run, source CASCADE"
        )
    )
    await db_session_commit.commit()


def _posting(external_id: str, title: str, company: str = "Acme Inc") -> RawPosting:
    return RawPosting(
        external_id=external_id,
        title=title,
        source_url=f"https://jobs.fakeats.example/acme/jobs/{external_id}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{external_id}/apply",),
        description_html="<p>Build things</p>",
        location_raw="Austin, TX, US",
        salary_raw=None,
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw=company,
        employment_type_raw="Full-time",
        remote_raw=None,
        raw={"id": external_id},
    )


class FakeConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, postings: list[RawPosting]):
        self.postings = postings

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        return ListingPage(postings=tuple(self.postings), is_last=True)

    async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
        return posting_


async def make_source(session, tenant_key: str | None = None) -> Source:
    tenant_key = tenant_key or f"acme-{uuid4().hex[:8]}"
    if await session.get(Platform, PLATFORM) is None:
        session.add(
            Platform(
                key=PLATFORM, display_name="Fake ATS", family="ats",
                platform_class=PlatformClass.C1, wave="S3",
                transport=TransportClass.API_JSON, auth_kind="none",
                coverage_state="outstanding", coverage_reason="test", notes="test",
            )
        )
        await session.flush()
    source = Source(
        platform_key=PLATFORM, tenant_key=tenant_key, display_name="Acme Inc",
        entry_url=f"https://jobs.fakeats.example/{tenant_key}",
        transport_class=TransportClass.API_JSON, connector=PLATFORM,
        tenant_status=TenantStatus.VALIDATED, enabled=True,
    )
    session.add(source)
    await session.flush()
    return source


def _job(
    source: Source,
    external_id: str,
    title: str,
    *,
    job_id: UUID | None = None,
    first_seen: datetime = NOW,
    city: str | None = "Austin",
    country: str | None = "US",
    remote: RemoteStatus = RemoteStatus.UNKNOWN,
    employment: EmploymentType = EmploymentType.FULL_TIME,
) -> Job:
    return Job(
        id=job_id or uuid4(),
        origin_source_id=source.id,
        origin_external_id=external_id,
        title=title,
        company="Acme Inc",
        company_normalized="acme",
        city_raw=city,
        region_raw="TX",
        country_code=country,
        location_raw="Austin, TX, US",
        remote_status=remote,
        employment_type=employment,
        status=JobStatus.OPEN,
        first_seen_at=first_seen,
        last_checked_at=first_seen,
        description_hash=b"\x01" * 32,
        content_hash=b"\x02" * 32,
    )


async def _seed_job(session, source: Source, job: Job) -> Job:
    session.add(job)
    session.add(
        JobOccurrence(
            id=uuid4(), job=job, source_id=source.id,
            external_id=job.origin_external_id,
            source_url=f"https://jobs.fakeats.example/acme/jobs/{job.origin_external_id}",
            apply_urls=[], is_live=True, last_seen_at=NOW,
            title_as_posted=job.title, location_as_posted=job.location_raw,
        )
    )
    await session.flush()
    return job


async def _canonical_violations(session) -> int:
    return int(
        await session.scalar(
            text(
                """
                SELECT count(*) FROM job_cluster c
                WHERE NOT EXISTS (SELECT 1 FROM job j
                                  WHERE j.id = c.canonical_job_id
                                    AND j.cluster_id = c.id AND j.is_canonical)
                """
            )
        )
    )


# ---------------------------------------------------------------------------
# PERF-2026-12-08-02: canonical flip in one transaction must commit
# ---------------------------------------------------------------------------


async def test_canonical_flip_same_transaction_commits(db_session_commit):
    source = await make_source(db_session_commit)
    # Fixed ids: the later-merged job has the smaller id string, so
    # choose_canonical flips ownership mid-transaction (equal
    # first_seen_at + equal description richness).
    big = await _seed_job(
        db_session_commit, source,
        _job(source, "big", "Senior Software Engineer",
             job_id=UUID("ffffffff-0000-0000-0000-000000000001")),
    )
    mate = await _seed_job(
        db_session_commit, source,
        _job(source, "mate", "Senior Software Engineer",
             job_id=UUID("eeeeeeee-0000-0000-0000-000000000002")),
    )
    await _assign_dedup(db_session_commit, [big])
    await db_session_commit.commit()
    cluster_id = big.cluster_id
    assert cluster_id is not None

    small = await _seed_job(
        db_session_commit, source,
        _job(source, "small", "Senior Software Engineer",
             job_id=UUID("00000000-0000-0000-0000-000000000003")),
    )
    await _assign_dedup(db_session_commit, [small])
    # Pre-fix this commit aborted: the deferred trigger evaluated the
    # INSERT event's stale canonical_job_id after the flip to `small`.
    await db_session_commit.commit()

    cluster = await db_session_commit.get(JobCluster, cluster_id)
    assert cluster is not None
    assert cluster.canonical_job_id == small.id
    assert small.is_canonical is True
    assert big.is_canonical is False and mate.is_canonical is False
    assert await _canonical_violations(db_session_commit) == 0


async def test_canonical_constraint_still_enforced(db_session_commit):
    source = await make_source(db_session_commit)
    a = await _seed_job(db_session_commit, source, _job(source, "a", "Engineer"))
    b = await _seed_job(db_session_commit, source, _job(source, "b", "Engineer"))
    await _assign_dedup(db_session_commit, [a])
    await db_session_commit.commit()
    cluster = await db_session_commit.get(JobCluster, a.cluster_id)
    assert cluster is not None
    # Point canonical at the non-canonical member: deferred trigger
    # must abort (canonical_job_id must name the is_canonical member).
    non_canonical = b if a.is_canonical else a
    cluster.canonical_job_id = non_canonical.id
    with pytest.raises(DBAPIError):
        await db_session_commit.commit()
    await db_session_commit.rollback()
    assert await _canonical_violations(db_session_commit) == 0


async def test_membership_move_without_transfer_aborts(db_session_commit):
    source = await make_source(db_session_commit)
    a = await _seed_job(db_session_commit, source, _job(source, "a", "Engineer"))
    await _seed_job(db_session_commit, source, _job(source, "b", "Engineer"))
    await _assign_dedup(db_session_commit, [a])
    await db_session_commit.commit()
    canonical = a if a.is_canonical else None
    if canonical is None:
        canonical = await db_session_commit.scalar(
            select(Job).where(Job.cluster_id == a.cluster_id, Job.is_canonical)
        )
    assert canonical is not None
    canonical.cluster_id = None
    canonical.is_canonical = False
    with pytest.raises(DBAPIError):
        await db_session_commit.commit()
    await db_session_commit.rollback()


# ---------------------------------------------------------------------------
# PERF-2026-12-08-03: cross-cluster match unions, never steals
# ---------------------------------------------------------------------------


async def test_cross_cluster_match_unions(db_session_commit):
    source = await make_source(db_session_commit)
    a1 = await _seed_job(db_session_commit, source, _job(source, "a1", "Data Engineer"))
    a2 = await _seed_job(db_session_commit, source, _job(source, "a2", "Data Engineer"))
    b1 = await _seed_job(db_session_commit, source, _job(source, "b1", "Platform Engineer"))
    b2 = await _seed_job(db_session_commit, source, _job(source, "b2", "Platform Engineer"))
    await _assign_dedup(db_session_commit, [a1, b1])
    await db_session_commit.commit()
    cluster_a, cluster_b = a1.cluster_id, b1.cluster_id
    assert cluster_a is not None and cluster_b is not None and cluster_a != cluster_b

    # a2's title changes so it now matches cluster B (the steal case).
    a2.title = "Platform Engineer"
    await db_session_commit.flush()
    await _assign_dedup(db_session_commit, [a2])
    await db_session_commit.commit()

    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 1  # unioned; loser deleted, none orphaned
    survivor = clusters[0]
    members = list(
        await db_session_commit.scalars(
            select(Job).where(Job.cluster_id == survivor.id)
        )
    )
    assert {m.id for m in members} == {a1.id, a2.id, b1.id, b2.id}
    canonicals = [m for m in members if m.is_canonical]
    assert len(canonicals) == 1
    assert survivor.canonical_job_id == canonicals[0].id
    for m in members:
        if m.id != canonicals[0].id:
            assert m.merged_into_job_id == canonicals[0].id
    assert await _canonical_violations(db_session_commit) == 0


# ---------------------------------------------------------------------------
# PERF-2026-12-08-02 residual: union completeness (transitive pull-in)
# ---------------------------------------------------------------------------


async def test_untouched_identical_job_pulled_into_cluster(db_session_commit):
    """First-match-wins left identical job A unclustered (D harness)."""
    from datetime import timedelta

    source = await make_source(db_session_commit)
    c = await _seed_job(
        db_session_commit, source,
        _job(source, "C", "Senior Software Engineer", first_seen=NOW),
    )
    b = await _seed_job(
        db_session_commit, source,
        _job(source, "B", "Senior Software Engineer",
             first_seen=NOW + timedelta(days=1)),
    )
    a = await _seed_job(
        db_session_commit, source,
        _job(source, "A", "Senior Software Engineer",
             first_seen=NOW + timedelta(days=2)),
    )
    await db_session_commit.commit()

    # Touch only B: A and C are both duplicates of B, so all three
    # must land in one cluster with exactly one canonical (C).
    await _assign_dedup(db_session_commit, [b])
    await db_session_commit.commit()

    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 1
    for job in (a, b, c):
        await db_session_commit.refresh(job)
        assert job.cluster_id == clusters[0].id
    assert c.is_canonical is True
    assert a.is_canonical is False and b.is_canonical is False
    assert clusters[0].canonical_job_id == c.id
    assert await _canonical_violations(db_session_commit) == 0


async def test_transitive_chain_completeness(db_session_commit):
    """A-B-C-D chain: only adjacent pairs reach 0.85; all four union."""
    source = await make_source(db_session_commit)
    words = ["north", "south", "east", "west", "river",
             "mountain", "ocean", "forest", "desert", "island"]
    jobs = []
    for size in (7, 8, 9, 10):  # Jaccard 7/8, 8/9, 9/10 adjacent; else < 0.85
        jobs.append(await _seed_job(
            db_session_commit, source,
            _job(source, f"chain{size}", " ".join(words[:size])),
        ))
    await db_session_commit.commit()

    await _assign_dedup(db_session_commit, [jobs[1]])  # touch the 8-token job
    await db_session_commit.commit()

    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 1
    for job in jobs:
        await db_session_commit.refresh(job)
        assert job.cluster_id == clusters[0].id
    assert sum(1 for j in jobs if j.is_canonical) == 1
    assert await _canonical_violations(db_session_commit) == 0


async def test_subthreshold_pair_stays_unclustered(db_session_commit):
    """PERF-03 organic disposition: 0.80 < 0.85 never clusters."""
    source = await make_source(db_session_commit)
    a = await _seed_job(
        db_session_commit, source,
        _job(source, "sub1", "Senior Software Engineer Backend"),
    )
    b = await _seed_job(
        db_session_commit, source,
        _job(source, "sub2", "Senior Software Engineer Backend Platform"),
    )
    await db_session_commit.commit()

    await _assign_dedup(db_session_commit, [a, b])
    await db_session_commit.commit()

    await db_session_commit.refresh(a)
    await db_session_commit.refresh(b)
    assert a.cluster_id is None and b.cluster_id is None
    assert list(await db_session_commit.scalars(select(JobCluster))) == []


async def test_rollback_leaves_no_partial_cluster(db_session_commit):
    source = await make_source(db_session_commit)
    a = await _seed_job(db_session_commit, source, _job(source, "a", "Engineer"))
    await _seed_job(db_session_commit, source, _job(source, "b", "Engineer"))
    await db_session_commit.commit()
    await _assign_dedup(db_session_commit, [a])
    await db_session_commit.rollback()
    await db_session_commit.refresh(a)
    assert a.cluster_id is None
    assert await _canonical_violations(db_session_commit) == 0


# ---------------------------------------------------------------------------
# V3fix equivalence vs brute-force reference (randomized + adversarial)
# ---------------------------------------------------------------------------


def _reference_partition(jobs: list[Job]) -> dict[UUID, frozenset[UUID]]:
    """Brute-force reference: conflict-free partition (C-3 amendment).

    All-pairs duplicate edges (no index, no early exit) feed
    `partition_conflict_free` directly, so the DB path's V3fix
    signature index must reproduce exactly this partition:
    duplicate-connected groups with no known hard-attribute
    conflict; sub-threshold pairs never link.
    """
    from jobindex.dedup import partition_conflict_free, title_tokens

    live = [j for j in jobs if j.status is not JobStatus.CLOSED]
    norm = {
        j.id: NormalizedPosting(
            title=j.title, company=j.company,
            company_normalized=j.company_normalized, city_raw=j.city_raw,
            region_raw=j.region_raw, country_code=j.country_code,
            location_raw=j.location_raw, remote_status=j.remote_status,
            employment_type=j.employment_type, salary_min=j.salary_min,
            salary_max=j.salary_max, salary_currency=j.salary_currency,
            salary_period=j.salary_period,
            salary_is_estimated=j.salary_is_estimated, posted_at=j.posted_at,
            description_text="",
        )
        for j in live
    }

    def sig(j: Job) -> tuple:
        n = norm[j.id]
        return (
            n.company_normalized,
            title_tokens(j.title),
            n.country_code or None,
            n.employment_type,
            n.city_raw.casefold() if n.city_raw else None,
            n.remote_status,
        )

    sig_ids: dict[tuple, int] = {}
    sig_of = [sig_ids.setdefault(sig(j), len(sig_ids)) for j in live]
    sig_neighbours: dict[int, frozenset[int]] = {}
    reps: dict[int, Job] = {}
    for j, s in zip(live, sig_of, strict=True):
        reps.setdefault(s, j)
    for s, rep in reps.items():
        sig_neighbours[s] = frozenset(
            t for t, other in reps.items() if is_duplicate(norm[rep.id], norm[other.id])
        )
    order_keys = [(j.first_seen_at.isoformat(), str(j.id)) for j in live]
    groups = partition_conflict_free(
        [norm[j.id] for j in live], sig_of, sig_neighbours, order_keys
    )
    result: dict[UUID, frozenset[UUID]] = {j.id: frozenset({j.id}) for j in jobs}
    for group in groups:
        members = frozenset(live[i].id for i in group)
        for i in group:
            result[live[i].id] = members
    return result


_ADVERSARIAL_TITLES = [
    "Senior Software Engineer", "Software Engineer Senior", "Sr. Software Engineer",
    "Senior Software Engineer II", "Senior Software Engineer III",
    "Staff Software Engineer", "Software Engineer", "Engineer",
    "Sénior Softwäre Engineer", "SENIOR SOFTWARE ENGINEER",
    "Senior Software Engineer (Remote)", "Senior Software Engineer - Platform",
    "Data Engineer", "Data  Engineer", "Data-Engineer",
    "Machine Learning Engineer", "ML Engineer", "Engineer, Machine Learning",
    "Product Manager", "Senior Product Manager", "Product Manager II",
    "a", "the", "", "!!!", "123 456", "Engineer 123", "Engineer 456",
    "Backend Engineer Python Django FastAPI PostgreSQL Redis",
    "Backend Engineer Python Django FastAPI PostgreSQL",
    "Backend Engineer Python Django FastAPI",
    "Backend Engineer Python Django",
    "Backend Engineer Python",
]


async def test_v3fix_matches_reference_on_adversarial_board(db_session_commit):
    source = await make_source(db_session_commit)
    rng = random.Random(20261208)  # noqa: S311 - deterministic test fixture RNG
    jobs: list[Job] = []
    for i, title in enumerate(_ADVERSARIAL_TITLES):
        jobs.append(await _seed_job(
            db_session_commit, source,
            _job(source, f"adv{i}", title,
                 city=rng.choice(["Austin", "Denver", None]),
                 country=rng.choice(["US", "CA", None]),
                 remote=rng.choice(list(RemoteStatus)),
                 employment=rng.choice(list(EmploymentType))),
        ))
    for i in range(60):
        title = " ".join(rng.sample(
            ["senior", "staff", "backend", "frontend", "data", "ml", "platform",
             "engineer", "manager", "python", "java", "go", "cloud", "security"],
            rng.randint(1, 5),
        )).title()
        jobs.append(await _seed_job(
            db_session_commit, source, _job(source, f"rnd{i}", title)
        ))
    await db_session_commit.commit()
    expected = _reference_partition(jobs)

    await _assign_dedup(db_session_commit, list(jobs))
    await db_session_commit.commit()

    for job in jobs:
        await db_session_commit.refresh(job)
    actual: dict[UUID, frozenset[UUID]] = {}
    for job in jobs:
        if job.cluster_id is None:
            actual[job.id] = frozenset({job.id})
        else:
            actual[job.id] = frozenset(
                j.id for j in jobs if j.cluster_id == job.cluster_id
            )
    assert actual == expected
    assert await _canonical_violations(db_session_commit) == 0


# ---------------------------------------------------------------------------
# Touched-job filtering invalidations (through real ingestion)
# ---------------------------------------------------------------------------


async def test_identical_refresh_touches_nothing_and_commits(db_session_commit):
    source = await make_source(db_session_commit)
    board = [_posting(str(i), f"Engineer {i}") for i in range(5)]
    board += [_posting("dup1", "Senior Software Engineer"),
              _posting("dup2", "Senior Software Engineer")]
    result = await ingest_listing(
        db_session_commit, source=source, connector=FakeConnector(board)
    )
    assert result.jobs_new == 7
    clusters_before = {
        c.id: c.canonical_job_id
        for c in await db_session_commit.scalars(select(JobCluster))
    }
    assert len(clusters_before) == 1

    result = await ingest_listing(
        db_session_commit, source=source, connector=FakeConnector(board)
    )
    assert result.jobs_unchanged == 7
    clusters_after = {
        c.id: c.canonical_job_id
        for c in await db_session_commit.scalars(select(JobCluster))
    }
    assert clusters_after == clusters_before
    assert await _canonical_violations(db_session_commit) == 0


async def test_title_change_and_reopen_reevaluate(db_session_commit):
    source = await make_source(db_session_commit)
    board = [_posting("1", "Data Engineer"), _posting("2", "Platform Engineer")]
    await ingest_listing(db_session_commit, source=source, connector=FakeConnector(board))
    jobs = {
        j.origin_external_id: j
        for j in await db_session_commit.scalars(
            select(Job).where(Job.origin_source_id == source.id)
        )
    }
    assert jobs["1"].cluster_id is None

    # Title change: job 1 now duplicates job 2.
    board2 = [_posting("1", "Platform Engineer"), _posting("2", "Platform Engineer")]
    await ingest_listing(db_session_commit, source=source, connector=FakeConnector(board2))
    await db_session_commit.refresh(jobs["1"])
    assert jobs["1"].cluster_id is not None

    # Reopening: mark job 2 stale, re-ingest identical board; dedup
    # state must remain consistent (reopen counts as touched).
    jobs["2"].status = JobStatus.STALE
    from datetime import timedelta

    jobs["2"].stale_since_at = NOW - timedelta(hours=1)
    await db_session_commit.commit()
    await ingest_listing(db_session_commit, source=source, connector=FakeConnector(board2))
    await db_session_commit.refresh(jobs["2"])
    assert jobs["2"].status is JobStatus.OPEN
    assert await _canonical_violations(db_session_commit) == 0


async def test_stale_dedup_version_reevaluates(db_session_commit):
    source = await make_source(db_session_commit)
    board = [_posting("1", "Data Engineer"), _posting("2", "Data Engineer")]
    await ingest_listing(db_session_commit, source=source, connector=FakeConnector(board))
    cluster = await db_session_commit.scalar(select(JobCluster))
    assert cluster is not None
    cluster.dedup_version = "phase-h-v0-obsolete"
    await db_session_commit.commit()
    await ingest_listing(db_session_commit, source=source, connector=FakeConnector(board))
    await db_session_commit.refresh(cluster)
    assert cluster.dedup_version == DEDUP_VERSION


async def test_cross_source_duplicates_cluster(db_session_commit):
    source_a = await make_source(db_session_commit)
    source_b = await make_source(db_session_commit)
    await ingest_listing(
        db_session_commit, source=source_a,
        connector=FakeConnector([_posting("1", "Senior Software Engineer")]),
    )
    await ingest_listing(
        db_session_commit, source=source_b,
        connector=FakeConnector([_posting("9", "Senior Software Engineer")]),
    )
    jobs = list(await db_session_commit.scalars(select(Job)))
    assert len(jobs) == 2
    assert jobs[0].cluster_id is not None
    assert jobs[0].cluster_id == jobs[1].cluster_id
    assert await _canonical_violations(db_session_commit) == 0


async def test_concurrent_ingestion_no_deadlock_invariants_hold(db_engine):
    """Two workers ingest overlapping boards concurrently (OP-A A)."""
    import asyncio

    from sqlalchemy.ext.asyncio import async_sessionmaker

    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    async with sessions() as setup:
        source_a = await make_source(setup)
        source_b = await make_source(setup)
        await setup.commit()
        a_id, b_id = source_a.id, source_b.id

    board_a = [_posting(f"a{i}", "Senior Software Engineer") for i in range(6)]
    board_a += [_posting(f"a{i}x", f"Engineer {i}") for i in range(6)]
    board_b = [_posting(f"b{i}", "Senior Software Engineer") for i in range(6)]
    board_b += [_posting(f"b{i}x", f"Engineer {i}") for i in range(6)]

    async def run(source_id, board):
        async with sessions() as session:
            source = await session.get(Source, source_id)
            result = await ingest_listing(
                session, source=source, connector=FakeConnector(board)
            )
            await session.commit()
            return result

    results = await asyncio.gather(run(a_id, board_a), run(b_id, board_b))
    assert all(r.jobs_new == 12 for r in results)
    async with sessions() as check:
        assert await _canonical_violations(check) == 0
        jobs = list(await check.scalars(select(Job)))
        assert len(jobs) == 24
        clustered = [j for j in jobs if j.cluster_id is not None]
        assert clustered  # cross-source duplicates clustered under concurrency
        clusters = list(await check.scalars(select(JobCluster)))
        for c in clusters:
            members = [j for j in jobs if j.cluster_id == c.id]
            assert sum(1 for m in members if m.is_canonical) == 1
