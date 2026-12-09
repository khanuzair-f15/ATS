"""B35 convergence verification across pre-existing cluster histories.

JI-PROMPT-2026-12-08-01, Uzair Decision 3 (2026-12-09): the locally
implemented component-level conflict-free policy (C-3 amendment) must
converge to the same final partition regardless of the cluster history
a pool arrives with — forged pre-amendment clusters containing hard
conflicts, clusters formed under first-match semantics, or partially
enriched histories — and under enrichment flips and concurrent
cross-source updates. The reference partition is computed from scratch
with `dedup.partition_conflict_free` over duplicate edges only (no
co-membership), so convergence is checked against the policy itself,
not against another run of the ingestion path. Disposable PostgreSQL
only; hosted NOT measured.
"""

from __future__ import annotations

import asyncio
import itertools
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from jobindex.db.enums import (
    EmploymentType,
    JobStatus,
    PlatformClass,
    RemoteStatus,
    TenantStatus,
    TransportClass,
)
from jobindex.db.ingestion import _assign_dedup
from jobindex.db.models import Job, JobCluster, JobOccurrence, Platform, Source
from jobindex.dedup import (
    choose_canonical,
    hard_conflict,
    is_duplicate_with_tokens,
    partition_conflict_free,
    title_tokens,
)
from jobindex.normalize import NormalizedPosting

pytestmark = pytest.mark.db

PLATFORM = "fakeats"
NOW = datetime(2026, 12, 8, tzinfo=UTC)
TITLE = "Senior Software Engineer"
TITLE2 = "Data Engineer"

FT = EmploymentType.FULL_TIME
PT = EmploymentType.PART_TIME
UNK_E = EmploymentType.UNKNOWN
UNK_R = RemoteStatus.UNKNOWN


@pytest.fixture(autouse=True)
async def _cleanup_committed(db_session_commit):
    await db_session_commit.execute(
        text(
            "TRUNCATE job_enrichment, job_occurrence, change_event, "
            "job, job_cluster, fetch_run, source CASCADE"
        )
    )
    await db_session_commit.commit()
    yield
    await db_session_commit.rollback()
    await db_session_commit.execute(
        text(
            "TRUNCATE job_enrichment, job_occurrence, change_event, "
            "job, job_cluster, fetch_run, source CASCADE"
        )
    )
    await db_session_commit.commit()


async def make_source(session) -> Source:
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
        platform_key=PLATFORM, tenant_key=f"acme-{uuid4().hex[:8]}",
        display_name="Acme Inc",
        entry_url="https://jobs.fakeats.example/acme",
        transport_class=TransportClass.API_JSON, connector=PLATFORM,
        tenant_status=TenantStatus.VALIDATED, enabled=True,
    )
    session.add(source)
    await session.flush()
    return source


# Final attribute state of the convergence corpus. Every history ends
# with exactly these attributes; only the path (cluster assignments,
# intermediate attribute values, touch order) differs.
# ext -> (title, country, city, employment, remote, first_seen offset days)
CORPUS: dict[str, tuple] = {
    "US1": (TITLE, "US", "Austin", FT, UNK_R, 0),
    "US2": (TITLE, "US", "Austin", FT, UNK_R, 1),
    "USPT": (TITLE, "US", "Austin", PT, UNK_R, 2),
    "CA1": (TITLE, "CA", "Toronto", FT, UNK_R, 3),
    "CA2": (TITLE, "CA", "Toronto", FT, UNK_R, 4),
    "BR1": (TITLE, None, None, FT, UNK_R, 5),          # US<->CA bridge
    "BR2": (TITLE, None, None, UNK_E, UNK_R, 6),       # bridge incl. employment
    "DE1": (TITLE, "DE", "Berlin", FT, UNK_R, 7),
    "BR3": (TITLE, None, "Berlin", FT, UNK_R, 8),      # DE-side bridge
    "RM1": (TITLE, "US", "Austin", FT, RemoteStatus.REMOTE, 9),
    "RM2": (TITLE, "US", "Denver", FT, RemoteStatus.REMOTE, 10),
    "DUS": (TITLE2, "US", "Austin", FT, UNK_R, 0),
    "DCA": (TITLE2, "CA", "Toronto", FT, UNK_R, 1),
    "DBR": (TITLE2, None, None, FT, UNK_R, 2),
}


def _job(source: Source, ext: str, *, overrides: dict | None = None) -> Job:
    title, country, city, employment, remote, days = CORPUS[ext]
    kw = dict(
        title=title, country_code=country, city_raw=city,
        employment_type=employment, remote_status=remote,
    )
    if overrides:
        kw.update(overrides)
    return Job(
        id=uuid4(),
        origin_source_id=source.id,
        origin_external_id=ext,
        company="Acme Inc",
        company_normalized="acme",
        region_raw=None,
        location_raw="",
        status=JobStatus.OPEN,
        first_seen_at=NOW + timedelta(days=days),
        last_checked_at=NOW + timedelta(days=days),
        description_hash=b"\x01" * 32,
        content_hash=b"\x02" * 32,
        **kw,
    )


async def _seed(session, source: Source, job: Job) -> Job:
    session.add(job)
    session.add(
        JobOccurrence(
            id=uuid4(), job=job, source_id=source.id,
            external_id=job.origin_external_id,
            source_url=f"https://jobs.fakeats.example/acme/jobs/{job.origin_external_id}",
            apply_urls=[], is_live=True, last_seen_at=NOW,
            title_as_posted=job.title, location_as_posted="",
        )
    )
    await session.flush()
    return job


def _norm(job: Job) -> NormalizedPosting:
    return NormalizedPosting(
        title=job.title, company=job.company,
        company_normalized=job.company_normalized, city_raw=job.city_raw,
        region_raw=job.region_raw, country_code=job.country_code,
        location_raw=job.location_raw, remote_status=job.remote_status,
        employment_type=job.employment_type, salary_min=job.salary_min,
        salary_max=job.salary_max, salary_currency=job.salary_currency,
        salary_period=job.salary_period,
        salary_is_estimated=job.salary_is_estimated, posted_at=job.posted_at,
        description_text="",
    )


def _reference() -> tuple[frozenset[frozenset[str]], dict[str, str]]:
    """Conflict-free partition from scratch (duplicate edges only)."""
    exts = sorted(CORPUS)
    postings = []
    for ext in exts:
        title, country, city, employment, remote, _ = CORPUS[ext]
        postings.append(
            NormalizedPosting(
                title=title, company="Acme Inc", company_normalized="acme",
                city_raw=city, region_raw=None, country_code=country,
                location_raw="", remote_status=remote,
                employment_type=employment, salary_min=None, salary_max=None,
                salary_currency=None, salary_period=None,
                salary_is_estimated=False, posted_at=None, description_text="",
            )
        )
    toks = [title_tokens(p.title) for p in postings]

    def signature(i: int) -> tuple:
        p = postings[i]
        return (
            p.company_normalized, toks[i], p.country_code or None,
            p.employment_type, p.city_raw.casefold() if p.city_raw else None,
            p.remote_status,
        )

    sig_index: dict[tuple, int] = {}
    sig_of = [sig_index.setdefault(signature(i), len(sig_index)) for i in range(len(exts))]
    neighbours: dict[int, set[int]] = {}
    for i, j in itertools.combinations(range(len(exts)), 2):
        if is_duplicate_with_tokens(postings[i], postings[j], toks[i], toks[j]):
            neighbours.setdefault(sig_of[i], set()).add(sig_of[j])
            neighbours.setdefault(sig_of[j], set()).add(sig_of[i])
    order_keys = [
        ((NOW + timedelta(days=CORPUS[e][5])).isoformat(), e) for e in exts
    ]
    groups = partition_conflict_free(
        postings, sig_of,
        {s: frozenset(v) for s, v in neighbours.items()}, order_keys,
    )
    partition = frozenset(frozenset(exts[i] for i in g) for g in groups)
    canonicals: dict[str, str] = {}
    for g in groups:
        if len(g) > 1:
            cands = [
                type("C", (), {
                    "id": exts[i], "is_live": True,
                    "first_seen_at": NOW + timedelta(days=CORPUS[exts[i]][5]),
                    "description_text": "",
                })()
                for i in g
            ]
            canonicals["|".join(sorted(exts[i] for i in g))] = exts[g[choose_canonical(cands)]]
    return partition, canonicals


async def _partition(session) -> tuple[frozenset[frozenset[str]], dict[str, str]]:
    jobs = list(
        await session.scalars(select(Job).execution_options(populate_existing=True))
    )
    by_cluster: dict[object, list[Job]] = {}
    for j in jobs:
        key = j.cluster_id if j.cluster_id is not None else ("solo", j.id)
        by_cluster.setdefault(key, []).append(j)
    groups: set[frozenset[str]] = set()
    canonicals: dict[str, str] = {}
    for cid, members in by_cluster.items():
        exts = frozenset(m.origin_external_id for m in members)
        groups.add(exts)
        for a, b in itertools.combinations(members, 2):
            assert not hard_conflict(_norm(a), _norm(b)), (
                a.origin_external_id, b.origin_external_id,
            )
        if not isinstance(cid, tuple):
            canon = [m for m in members if m.is_canonical]
            assert len(canon) == 1
            canonicals["|".join(sorted(exts))] = canon[0].origin_external_id
            for m in members:
                if m is not canon[0]:
                    assert m.merged_into_job_id == canon[0].id
    return frozenset(groups), canonicals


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


async def _forge_cluster(session, jobs: list[Job], canonical: Job, version: str) -> None:
    cluster = JobCluster(id=uuid4(), canonical_job_id=canonical.id, dedup_version=version)
    session.add(cluster)
    await session.flush()
    for j in jobs:
        j.cluster_id = cluster.id
        j.is_canonical = j is canonical
        j.merged_into_job_id = None if j is canonical else canonical.id


async def _seed_corpus(session, sources: list[Source]) -> dict[str, Job]:
    jobs: dict[str, Job] = {}
    for i, ext in enumerate(sorted(CORPUS)):
        src = sources[i % len(sources)]
        jobs[ext] = await _seed(session, src, _job(src, ext))
    await session.commit()
    return jobs


async def _touch(session, jobs: dict[str, Job], exts: list[str]) -> None:
    fresh = []
    for ext in exts:
        fresh.append(
            await session.scalar(
                select(Job).where(Job.origin_external_id == ext)
            )
        )
    await _assign_dedup(session, fresh)
    await session.commit()


async def _assert_converged(session) -> None:
    expected_partition, expected_canonicals = _reference()
    partition, canonicals = await _partition(session)
    assert partition == expected_partition, (
        f"got {sorted(map(sorted, partition))} want {sorted(map(sorted, expected_partition))}"
    )
    assert canonicals == expected_canonicals
    assert await _canonical_violations(session) == 0
    # Idempotence: a second full touch pass changes nothing.
    jobs = {
        j.origin_external_id: j
        for j in await session.scalars(select(Job).execution_options(populate_existing=True))
    }
    await _touch(session, jobs, sorted(CORPUS))
    partition2, canonicals2 = await _partition(session)
    assert partition2 == partition and canonicals2 == canonicals
    assert await _canonical_violations(session) == 0


async def test_converge_from_scratch(db_session_commit):
    """Baseline: no prior clusters, one full touch pass."""
    source = await make_source(db_session_commit)
    jobs = await _seed_corpus(db_session_commit, [source])
    await _touch(db_session_commit, jobs, sorted(CORPUS))
    await _assert_converged(db_session_commit)


async def test_converge_from_forged_pre_amendment_clusters(db_session_commit):
    """History (a): one forged conflicting cluster per title family."""
    source = await make_source(db_session_commit)
    jobs = await _seed_corpus(db_session_commit, [source])
    title1 = [jobs[e] for e in sorted(CORPUS) if CORPUS[e][0] == TITLE]
    title2 = [jobs[e] for e in sorted(CORPUS) if CORPUS[e][0] == TITLE2]
    await _forge_cluster(db_session_commit, title1, jobs["CA1"], "phase-h-v1")
    await _forge_cluster(db_session_commit, title2, jobs["DCA"], "phase-h-v1")
    await db_session_commit.commit()
    # Touch ONE member per family: node closure must reconcile all.
    await _touch(db_session_commit, jobs, ["BR1", "DBR"])
    await _assert_converged(db_session_commit)


async def test_converge_forged_canonical_pointer_collision(db_session_commit):
    """Regression (B54): forged cluster canonical lands in a later
    group than the group claiming its cluster — the plan-phase insert
    for the canonical's new cluster must not collide with the
    survivor's not-yet-updated canonical_job_id pointer."""
    source = await make_source(db_session_commit)
    jobs = await _seed_corpus(db_session_commit, [source])
    title1 = [jobs[e] for e in sorted(CORPUS) if CORPUS[e][0] == TITLE]
    await _forge_cluster(db_session_commit, title1, jobs["US1"], "phase-h-v1")
    await db_session_commit.commit()
    # BR1's touch reconciles the forged title1 component (the
    # collision path); DBR touches the untouched title2 family.
    await _touch(db_session_commit, jobs, ["BR1", "DBR"])
    await _assert_converged(db_session_commit)


async def test_converge_from_first_match_clusters(db_session_commit):
    """History (b): clusters formed by first-match-wins union order."""
    source = await make_source(db_session_commit)
    jobs = await _seed_corpus(db_session_commit, [source])
    # First-match simulation: process in reverse first_seen order; each
    # job joins the first existing cluster whose canonical is a
    # duplicate, else starts a new cluster. This is the pre-B24
    # semantics that produced order-dependent, conflict-carrying
    # clusters (bridges merge conflicting sides).
    order = sorted(CORPUS, key=lambda e: (-CORPUS[e][5], e))
    clusters: list[list[Job]] = []
    for ext in order:
        job = jobs[ext]
        placed = False
        for members in clusters:
            canon = members[0]
            if is_duplicate_with_tokens(
                _norm(job), _norm(canon),
                title_tokens(job.title), title_tokens(canon.title),
            ):
                members.append(job)
                placed = True
                break
        if not placed:
            clusters.append([job])
    for members in clusters:
        if len(members) > 1:
            await _forge_cluster(db_session_commit, members, members[0], "phase-h-v1")
    await db_session_commit.commit()
    await _touch(db_session_commit, jobs, ["USPT", "DUS"])
    await _assert_converged(db_session_commit)


async def test_converge_from_partially_enriched_history(db_session_commit):
    """History (c): clusters formed while attributes were unknown,
    then enrichment flips land in stages with touches interleaved."""
    source = await make_source(db_session_commit)
    # Stage 1: CA1/CA2 country unknown, BR2 employment FT, DE1 city
    # unknown — clusters form under the sparse attribute state.
    jobs: dict[str, Job] = {}
    sparse = {
        "CA1": {"country_code": None, "city_raw": None},
        "CA2": {"country_code": None, "city_raw": None},
        "BR2": {"employment_type": FT},
        "DE1": {"city_raw": None},
        "USPT": {"employment_type": UNK_E},
    }
    for ext in sorted(CORPUS):
        jobs[ext] = await _seed(
            db_session_commit, source, _job(source, ext, overrides=sparse.get(ext))
        )
    await db_session_commit.commit()
    await _touch(db_session_commit, jobs, sorted(CORPUS))
    # Stage 2: enrichment flips, one seam touch per flip.
    flips = [
        ("CA1", {"country_code": "CA", "city_raw": "Toronto"}),
        ("USPT", {"employment_type": PT}),
        ("DE1", {"city_raw": "Berlin"}),
        ("CA2", {"country_code": "CA", "city_raw": "Toronto"}),
        ("BR2", {"employment_type": UNK_E}),
    ]
    for ext, changes in flips:
        job = await db_session_commit.scalar(
            select(Job).where(Job.origin_external_id == ext)
        )
        for k, v in changes.items():
            setattr(job, k, v)
        await db_session_commit.flush()
        await _touch(db_session_commit, jobs, [ext])
    await _assert_converged(db_session_commit)


async def test_converge_under_concurrent_cross_source_updates(db_session_commit):
    """Two sessions touch different members concurrently, cross-source,
    starting from forged pre-amendment clusters."""
    s1 = await make_source(db_session_commit)
    s2 = await make_source(db_session_commit)
    jobs = await _seed_corpus(db_session_commit, [s1, s2])
    title1 = [jobs[e] for e in sorted(CORPUS) if CORPUS[e][0] == TITLE]
    await _forge_cluster(db_session_commit, title1, jobs["US1"], "phase-h-v1")
    await db_session_commit.commit()

    maker = async_sessionmaker(db_session_commit.bind, expire_on_commit=False)

    async def run(exts: list[str]) -> None:
        async with maker() as s:
            fresh = [
                await s.scalar(select(Job).where(Job.origin_external_id == e))
                for e in exts
            ]
            await _assign_dedup(s, fresh)
            await s.commit()

    await asyncio.gather(run(["US1", "BR3"]), run(["CA2", "DBR"]))
    await _assert_converged(db_session_commit)


async def test_touch_order_permutations_converge(db_session_commit):
    """History (a) with different touch orders: identical outcome."""
    expected_partition, expected_canonicals = _reference()
    outcomes: set = set()
    touch_orders = [
        ["US1", "DUS"], ["CA1", "DCA"], ["BR2", "DBR"],
        ["DE1", "DUS"], ["RM2", "DBR"], ["USPT", "DCA"],
    ]
    for order in touch_orders:
        source = await make_source(db_session_commit)
        jobs = await _seed_corpus(db_session_commit, [source])
        title1 = [jobs[e] for e in sorted(CORPUS) if CORPUS[e][0] == TITLE]
        title2 = [jobs[e] for e in sorted(CORPUS) if CORPUS[e][0] == TITLE2]
        await _forge_cluster(db_session_commit, title1, jobs["BR1"], "phase-h-v1")
        await _forge_cluster(db_session_commit, title2, jobs["DBR"], "phase-h-v1")
        await db_session_commit.commit()
        await _touch(db_session_commit, jobs, order)
        partition, canonicals = await _partition(db_session_commit)
        assert partition == expected_partition, order
        assert canonicals == expected_canonicals, order
        outcomes.add((partition, tuple(sorted(canonicals.items()))))
        await db_session_commit.rollback()
        await db_session_commit.execute(
            text("TRUNCATE job_occurrence, job, job_cluster, source CASCADE")
        )
        await db_session_commit.commit()
    assert len(outcomes) == 1
