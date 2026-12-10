"""Component-level conflict-freedom DB verification (C-3 amendment).

JI-PROMPT-2026-12-08-01, Uzair Decision 1 (2026-12-09): unknown-
attribute bridges must not merge components with known hard-attribute
conflicts; ambiguous bridges attach deterministically to at most one
conflict-free side; pre-amendment conflicting clusters are split when
touched; enrichment-driven attribute flips re-evaluate and split.
0.85 threshold and remote-location exceptions retained.
Disposable PostgreSQL only.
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
from jobindex.dedup import hard_conflict
from jobindex.normalize import NormalizedPosting

pytestmark = pytest.mark.db

PLATFORM = "fakeats"
NOW = datetime(2026, 12, 8, tzinfo=UTC)
TITLE = "Senior Software Engineer"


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


def _job(
    source: Source,
    external_id: str,
    *,
    first_seen: datetime = NOW,
    city: str | None = "Austin",
    country: str | None = "US",
    remote: RemoteStatus = RemoteStatus.UNKNOWN,
    employment: EmploymentType = EmploymentType.FULL_TIME,
    title: str = TITLE,
) -> Job:
    return Job(
        id=uuid4(),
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


async def _seed(session, source: Source, job: Job) -> Job:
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


async def _partition(session) -> tuple[frozenset[frozenset[str]], dict[str, str]]:
    jobs = list(
        await session.scalars(
            select(Job).execution_options(populate_existing=True)
        )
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
        # Conflict-freedom invariant on every persisted cluster.
        for a, b in itertools.combinations(members, 2):
            assert not hard_conflict(_norm(a), _norm(b)), (
                a.origin_external_id,
                b.origin_external_id,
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


def _bridge_specs() -> list[tuple[str, dict, datetime]]:
    return [
        ("US1", {"country": "US", "city": "Austin"}, NOW),
        ("US2", {"country": "US", "city": "Austin"}, NOW + timedelta(days=1)),
        ("BR", {"country": None, "city": None}, NOW + timedelta(days=2)),
        ("CA1", {"country": "CA", "city": "Toronto"}, NOW + timedelta(days=3)),
        ("CA2", {"country": "CA", "city": "Toronto"}, NOW + timedelta(days=4)),
    ]


async def test_bridge_partition_deterministic_under_permutations(db_session_commit):
    specs = _bridge_specs()
    expected = frozenset({frozenset({"US1", "US2"}), frozenset({"BR", "CA1", "CA2"})})
    seen: set = set()
    for perm in itertools.permutations(specs):
        source = await make_source(db_session_commit)
        jobs = {}
        for ext, kw, fs in perm:
            jobs[ext] = await _seed(
                db_session_commit, source, _job(source, ext, first_seen=fs, **kw)
            )
        await db_session_commit.commit()
        await _assign_dedup(db_session_commit, list(jobs.values()))
        await db_session_commit.commit()
        partition, canonicals = await _partition(db_session_commit)
        assert partition == expected, perm
        # Canonical: earliest first_seen live member per group.
        assert canonicals == {"BR|CA1|CA2": "BR", "US1|US2": "US1"}
        seen.add(partition)
        await db_session_commit.rollback()
        await db_session_commit.execute(
            text("TRUNCATE job_occurrence, job, job_cluster, source CASCADE")
        )
        await db_session_commit.commit()
    assert len(seen) == 1
    assert await _canonical_violations(db_session_commit) == 0


async def test_existing_conflicting_cluster_split_on_touch(db_session_commit):
    """Pre-amendment cluster {US, BR, CA} splits deterministically."""
    source = await make_source(db_session_commit)
    a = await _seed(
        db_session_commit, source,
        _job(source, "A", country="US", city="Austin", first_seen=NOW + timedelta(days=2)),
    )
    br = await _seed(
        db_session_commit, source,
        _job(source, "BR", country=None, city=None, first_seen=NOW),
    )
    c = await _seed(
        db_session_commit, source,
        _job(source, "C", country="CA", city="Toronto", first_seen=NOW + timedelta(days=1)),
    )
    # Forge the pre-amendment state: one cluster, A canonical.
    cluster = JobCluster(id=uuid4(), canonical_job_id=a.id, dedup_version="phase-h-v1")
    db_session_commit.add(cluster)
    await db_session_commit.flush()
    for j in (a, br, c):
        j.cluster_id = cluster.id
        j.is_canonical = j is a
        j.merged_into_job_id = None if j is a else a.id
    await db_session_commit.commit()

    await _assign_dedup(db_session_commit, [br])
    await db_session_commit.commit()
    partition, canonicals = await _partition(db_session_commit)
    assert partition == frozenset({frozenset({"BR", "C"}), frozenset({"A"})})
    assert canonicals == {"BR|C": "BR"}  # earliest first_seen wins
    assert await _canonical_violations(db_session_commit) == 0
    # Old cluster row must not survive as an empty shell.
    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 1
    assert clusters[0].dedup_version == "phase-h-v2-conflict-free"


async def test_enrichment_attribute_flip_splits_cluster(db_session_commit):
    """Attribute change via the enrichment re-evaluation seam splits."""
    source = await make_source(db_session_commit)
    a = await _seed(db_session_commit, source, _job(source, "A", country="US", city="Austin"))
    br = await _seed(db_session_commit, source, _job(source, "BR", country=None, city=None))
    await _assign_dedup(db_session_commit, [a, br])
    await db_session_commit.commit()
    partition, _ = await _partition(db_session_commit)
    assert partition == frozenset({frozenset({"A", "BR"})})

    # Enrichment fills BR's country as CA: now hard-conflicts with A.
    br.country_code = "CA"
    br.city_raw = "Toronto"
    await db_session_commit.flush()
    await _assign_dedup(db_session_commit, [br])  # enrichment seam
    await db_session_commit.commit()
    partition, _ = await _partition(db_session_commit)
    assert partition == frozenset({frozenset({"A"}), frozenset({"BR"})})
    assert await _canonical_violations(db_session_commit) == 0


async def test_concurrent_bridging_unions_conflict_free(db_session_commit):
    """Two sessions bridge concurrently; result stays conflict-free."""
    source = await make_source(db_session_commit)
    await _seed(db_session_commit, source, _job(source, "US", country="US", city="Austin"))
    await _seed(db_session_commit, source, _job(source, "BR", country=None, city=None))
    await _seed(db_session_commit, source, _job(source, "CA", country="CA", city="Toronto"))
    await db_session_commit.commit()

    maker = async_sessionmaker(db_session_commit.bind, expire_on_commit=False)

    async def run(ext: str) -> None:
        async with maker() as s:
            job = await s.scalar(select(Job).where(Job.origin_external_id == ext))
            await _assign_dedup(s, [job])
            await s.commit()

    await asyncio.gather(run("US"), run("CA"))
    partition, _ = await _partition(db_session_commit)
    assert partition == frozenset({frozenset({"BR", "CA"}), frozenset({"US"})})
    assert await _canonical_violations(db_session_commit) == 0
    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 1


async def test_cross_source_recall_no_false_split_without_conflict(db_session_commit):
    """Same job from two sources with complementary unknowns still merges."""
    s1 = await make_source(db_session_commit)
    s2 = await make_source(db_session_commit)
    a = await _seed(db_session_commit, s1, _job(s1, "A", country="US", city=None))
    b = await _seed(db_session_commit, s2, _job(s2, "B", country=None, city="Austin"))
    c = await _seed(db_session_commit, s2, _job(s2, "C", country="US", city="Austin"))
    await _assign_dedup(db_session_commit, [a, b, c])
    await db_session_commit.commit()
    partition, _ = await _partition(db_session_commit)
    assert partition == frozenset({frozenset({"A", "B", "C"})})
