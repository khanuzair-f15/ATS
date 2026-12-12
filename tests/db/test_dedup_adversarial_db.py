"""Adversarial dedup verification (JI-PROMPT-2026-12-08-01, §39.28 item 3).

Verifies B24 complete-component unions against: (a) bridge chains and
diamonds with ingestion-order permutations (partition + canonical must
be deterministic), (b) hard-negative conflict rules incl. partial-
signature bridges and signature-grouping false-edge probes, (c) skewed
title distributions / oversized groups / cross-source pools / expensive
unions with dedup-phase time measured against the approved reserve,
(d) concurrent bridging unions (one survivor, no orphans, no deadlock).
The 0.85 direct-match threshold (contract C-3) is unchanged throughout.
Disposable PostgreSQL only.
"""

from __future__ import annotations

import asyncio
import itertools
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.db.enums import (
    EmploymentType,
    JobStatus,
    PlatformClass,
    RemoteStatus,
    TenantStatus,
    TransportClass,
)
from jobindex.db.ingestion import _assign_dedup, ingest_listing
from jobindex.db.models import Job, JobCluster, JobOccurrence, Platform, Source
from jobindex.db.staged import reserve_s
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy
from jobindex.dedup import is_duplicate, title_tokens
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
    # Truncate before AND after: a prior test's teardown error must
    # not leak same-company pool rows into this test's dedup pool.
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


async def _partition(session) -> tuple[frozenset[frozenset[str]], dict[str, str]]:
    """(partition by external_id, {frozenset members: canonical external_id})."""
    jobs = list(await session.scalars(select(Job)))
    by_cluster: dict[object, list[Job]] = {}
    for j in jobs:
        # Unclustered jobs are singletons, not one None-group.
        key = j.cluster_id if j.cluster_id is not None else ("solo", j.id)
        by_cluster.setdefault(key, []).append(j)
    groups: set[frozenset[str]] = set()
    canonicals: dict[str, str] = {}
    for cid, members in by_cluster.items():
        exts = frozenset(m.origin_external_id for m in members)
        groups.add(exts)
        if not isinstance(cid, tuple):
            canon = [m for m in members if m.is_canonical]
            assert len(canon) == 1, f"cluster {cid} has {len(canon)} canonicals"
            canonicals["|".join(sorted(exts))] = canon[0].origin_external_id
    return frozenset(groups), canonicals


async def _truncate(session) -> None:
    await session.rollback()
    await session.execute(
        text(
            "TRUNCATE job_enrichment, job_occurrence, change_event, "
            "job, job_cluster, fetch_run, source CASCADE"
        )
    )
    await session.commit()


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


# ---------------------------------------------------------------------------
# (a) Bridge cases: transitive merge + deterministic partition/canonical
# ---------------------------------------------------------------------------

_CHAIN_WORDS = ["north", "south", "east", "west", "river",
                "mountain", "ocean", "forest", "desert", "island"]


def _chain_specs() -> list[tuple[str, str, datetime]]:
    """7/8/9/10-token nested titles: adjacent J>=0.85, endpoints 0.70."""
    return [
        (f"chain{size}", " ".join(_CHAIN_WORDS[:size]), NOW + timedelta(days=size))
        for size in (7, 8, 9, 10)
    ]


async def test_bridge_chain_partition_deterministic_under_permutations(
    db_session_commit,
):
    specs = _chain_specs()
    # Sanity: only adjacent pairs are direct duplicates.
    probe_src = await make_source(db_session_commit)
    probes = [_job(probe_src, ext, title, first_seen=fs) for ext, title, fs in specs]
    for i, a in enumerate(probes):
        for b in probes[i + 1:]:
            expect = abs(int(a.origin_external_id[5:]) - int(b.origin_external_id[5:])) == 1
            assert is_duplicate(_norm(a), _norm(b)) is expect
    await _truncate(db_session_commit)

    outcomes: set[tuple[frozenset[frozenset[str]], tuple[tuple[str, str], ...]]] = set()
    for perm in itertools.permutations(range(4)):
        source = await make_source(db_session_commit)
        jobs: dict[str, Job] = {}
        # Seed + dedup incrementally in permuted ingestion order.
        for idx in perm:
            ext, title, fs = specs[idx]
            jobs[ext] = await _seed(
                db_session_commit, source, _job(source, ext, title, first_seen=fs)
            )
            await _assign_dedup(db_session_commit, [jobs[ext]])
            await db_session_commit.commit()
        partition, canonicals = await _partition(db_session_commit)
        outcomes.add((partition, tuple(sorted(canonicals.items()))))
        assert await _canonical_violations(db_session_commit) == 0
        await _truncate(db_session_commit)

    assert len(outcomes) == 1, f"partition/canonical varies by ingestion order: {outcomes}"
    (partition, canonicals), = outcomes
    assert partition == frozenset({frozenset(ext for ext, _, _ in specs)})
    # Earliest first_seen (chain7) is canonical in every order.
    assert dict(canonicals) == {"chain10|chain7|chain8|chain9": "chain7"}


def _diamond_specs() -> list[tuple[str, str, datetime]]:
    """A-B-D / A-C-D diamond: edges AB, AC, BD, CD; AD and BC are 0.818."""
    t = [f"tok{i}" for i in range(1, 21)]
    a = t[:]                       # t1..t20
    b = [*t[:19], "uone"]          # J(A,B)=19/21
    c = [*t[1:], "utwo"]           # J(A,C)=19/21
    d = [*t[1:19], "uone", "utwo"]  # J(B,D)=J(C,D)=19/21; J(A,D)=J(B,C)=18/22
    return [
        ("diaA", " ".join(a), NOW),
        ("diaB", " ".join(b), NOW + timedelta(days=1)),
        ("diaC", " ".join(c), NOW + timedelta(days=2)),
        ("diaD", " ".join(d), NOW + timedelta(days=3)),
    ]


async def test_bridge_diamond_merges_transitively_deterministically(
    db_session_commit,
):
    specs = _diamond_specs()
    probe_src = await make_source(db_session_commit)
    probes = {ext: _job(probe_src, ext, title, first_seen=fs) for ext, title, fs in specs}
    edges = {("diaA", "diaB"), ("diaA", "diaC"), ("diaB", "diaD"), ("diaC", "diaD")}
    for x, y in itertools.combinations(probes, 2):
        assert is_duplicate(_norm(probes[x]), _norm(probes[y])) is ((x, y) in edges)
    await _truncate(db_session_commit)

    outcomes = set()
    for perm in itertools.permutations(range(4)):
        source = await make_source(db_session_commit)
        for idx in perm:
            ext, title, fs = specs[idx]
            job = await _seed(
                db_session_commit, source, _job(source, ext, title, first_seen=fs)
            )
            await _assign_dedup(db_session_commit, [job])
            await db_session_commit.commit()
        partition, canonicals = await _partition(db_session_commit)
        outcomes.add((partition, tuple(sorted(canonicals.items()))))
        await _truncate(db_session_commit)

    assert len(outcomes) == 1
    (partition, canonicals), = outcomes
    assert partition == frozenset({frozenset({"diaA", "diaB", "diaC", "diaD"})})
    assert dict(canonicals) == {"diaA|diaB|diaC|diaD": "diaA"}


# ---------------------------------------------------------------------------
# (b) Hard-negative conflict rules + signature false-edge probes
# ---------------------------------------------------------------------------

_TITLE = "Senior Software Engineer"


async def _run_pair(session, a_kw: dict, b_kw: dict) -> tuple[Job, Job]:
    source = await make_source(session)
    a = await _seed(session, source, _job(source, "hnA", _TITLE, **a_kw))
    b = await _seed(session, source, _job(source, "hnB", _TITLE, **b_kw))
    await _assign_dedup(session, [a, b])
    await session.commit()
    await session.refresh(a)
    await session.refresh(b)
    return a, b


async def test_hard_negative_direct_conflicts_never_cluster(db_session_commit):
    cases = [
        ({"country": "US"}, {"country": "CA"}),
        ({"employment": EmploymentType.FULL_TIME}, {"employment": EmploymentType.PART_TIME}),
        ({"city": "Austin"}, {"city": "Denver"}),
        ({"remote": RemoteStatus.REMOTE}, {"remote": RemoteStatus.ONSITE}),
    ]
    for a_kw, b_kw in cases:
        a, b = await _run_pair(db_session_commit, a_kw, b_kw)
        assert a.cluster_id is None and b.cluster_id is None, (a_kw, b_kw)
        await _truncate(db_session_commit)


async def test_hard_negative_partial_signature_bridge_never_links(db_session_commit):
    """Bridge shares country with A, city with C; every edge is blocked."""
    source = await make_source(db_session_commit)
    a = await _seed(db_session_commit, source,
                    _job(source, "A", _TITLE, country="US", city="Austin"))
    bridge = await _seed(db_session_commit, source,
                         _job(source, "B", _TITLE, country="US", city="Denver"))
    c = await _seed(db_session_commit, source,
                    _job(source, "C", _TITLE, country="CA", city="Denver"))
    # Pairwise: A-B city-blocked, B-C country-blocked, A-C both-blocked.
    assert not is_duplicate(_norm(a), _norm(bridge))
    assert not is_duplicate(_norm(bridge), _norm(c))
    assert not is_duplicate(_norm(a), _norm(c))
    await _assign_dedup(db_session_commit, [a, bridge, c])
    await db_session_commit.commit()
    partition, _ = await _partition(db_session_commit)
    assert partition == frozenset(
        {frozenset({"A"}), frozenset({"B"}), frozenset({"C"})}
    )
    assert list(await db_session_commit.scalars(select(JobCluster))) == []


async def test_hard_negative_employment_bridge_never_links(db_session_commit):
    source = await make_source(db_session_commit)
    a = await _seed(db_session_commit, source,
                    _job(source, "A", _TITLE, country="US",
                         employment=EmploymentType.FULL_TIME))
    bridge = await _seed(db_session_commit, source,
                         _job(source, "B", _TITLE, country="US",
                              employment=EmploymentType.PART_TIME))
    c = await _seed(db_session_commit, source,
                    _job(source, "C", _TITLE, country="CA",
                         employment=EmploymentType.PART_TIME))
    await _assign_dedup(db_session_commit, [a, bridge, c])
    await db_session_commit.commit()
    partition, _ = await _partition(db_session_commit)
    assert partition == frozenset(
        {frozenset({"A"}), frozenset({"B"}), frozenset({"C"})}
    )


async def test_remote_city_waiver_edge_is_exact(db_session_commit):
    """Both-REMOTE waives city conflict; REMOTE vs ONSITE stays blocked."""
    source = await make_source(db_session_commit)
    a = await _seed(db_session_commit, source,
                    _job(source, "A", _TITLE, city="Austin", remote=RemoteStatus.REMOTE))
    b = await _seed(db_session_commit, source,
                    _job(source, "B", _TITLE, city="Denver", remote=RemoteStatus.REMOTE))
    c = await _seed(db_session_commit, source,
                    _job(source, "C", _TITLE, city="Denver", remote=RemoteStatus.ONSITE))
    assert is_duplicate(_norm(a), _norm(b))       # waiver edge
    assert not is_duplicate(_norm(b), _norm(c))   # remote/onsite block
    assert not is_duplicate(_norm(a), _norm(c))
    await _assign_dedup(db_session_commit, [a, b, c])
    await db_session_commit.commit()
    partition, _ = await _partition(db_session_commit)
    assert partition == frozenset({frozenset({"A", "B"}), frozenset({"C"})})


async def test_unknown_field_bridge_characterization(db_session_commit):
    """C-3 amendment (2026-12-09): conflict-free components.

    Bridge B has unknown country/city, so it is a pairwise C-3
    duplicate of both A (US/Austin) and C (CA/Toronto), while A and C
    hard-conflict pairwise. Under the amended policy the sides are
    never merged: B attaches to exactly one conflict-free side —
    the signature-smallest (CA/Toronto) — and A stays separate.
    """
    source = await make_source(db_session_commit)
    a = await _seed(db_session_commit, source,
                    _job(source, "A", _TITLE, country="US", city="Austin"))
    bridge = await _seed(db_session_commit, source,
                         _job(source, "B", _TITLE, country=None, city=None))
    c = await _seed(db_session_commit, source,
                    _job(source, "C", _TITLE, country="CA", city="Toronto"))
    assert is_duplicate(_norm(a), _norm(bridge))
    assert is_duplicate(_norm(bridge), _norm(c))
    assert not is_duplicate(_norm(a), _norm(c))
    await _assign_dedup(db_session_commit, [a, bridge, c])
    await db_session_commit.commit()
    partition, _ = await _partition(db_session_commit)
    assert partition == frozenset({frozenset({"B", "C"}), frozenset({"A"})})
    assert await _canonical_violations(db_session_commit) == 0


async def test_signature_grouping_no_false_edges(db_session_commit):
    """Signature/decision alignment probes (grouping must not invent edges)."""
    # Country codes are canonicalized by schema: the ISO2 check
    # constraint rejects non-uppercase codes, so the decision's raw
    # country comparison can never see case variants from the DB.
    from sqlalchemy.exc import IntegrityError

    source = await make_source(db_session_commit)
    with pytest.raises(IntegrityError):
        await _seed(db_session_commit, source,
                    _job(source, "bad", _TITLE, country="us"))
    await db_session_commit.rollback()
    await _truncate(db_session_commit)
    # Unknown country never blocks: None vs US is a duplicate.
    a, b = await _run_pair(db_session_commit, {"country": None}, {"country": "US"})
    assert a.cluster_id is not None and a.cluster_id == b.cluster_id
    await _truncate(db_session_commit)
    # City case differs: decision casefolds -> duplicate.
    a, b = await _run_pair(db_session_commit, {"city": "Austin"}, {"city": "austin"})
    assert a.cluster_id is not None and a.cluster_id == b.cluster_id
    await _truncate(db_session_commit)
    # Signature-irrelevant fields (region) differ: still duplicates.
    source = await make_source(db_session_commit)
    a = await _seed(db_session_commit, source, _job(source, "A", _TITLE))
    b = await _seed(db_session_commit, source, _job(source, "B", _TITLE))
    b.region_raw = "CO"
    await db_session_commit.flush()
    await _assign_dedup(db_session_commit, [a, b])
    await db_session_commit.commit()
    await db_session_commit.refresh(a)
    await db_session_commit.refresh(b)
    assert a.cluster_id is not None and a.cluster_id == b.cluster_id


# ---------------------------------------------------------------------------
# (c) Skew, oversized groups, cross-source pools, expensive unions + timing
# ---------------------------------------------------------------------------


async def _bulk_seed(session, source: Source, rows: list[dict]) -> list[UUID]:
    """Bulk-insert jobs (+live occurrences); returns job ids in row order.

    Commits per 1000-row chunk: a single-transaction 5,000-row
    load fires ~10k deferred liveness-guard triggers inside one
    COMMIT (30 s conftest cap; stale statistics flip guard plans
    ~12x, JI-PROMPT-2026-12-12-01). Rows/ids are identical;
    callers already commit immediately after seeding.
    """
    ids = [r["id"] for r in rows]
    for start in range(0, len(rows), 1000):
        chunk = rows[start : start + 1000]
        await session.execute(insert(Job), chunk)
        await session.execute(
            insert(JobOccurrence),
            [
                {
                    "id": uuid4(), "job_id": r["id"], "source_id": source.id,
                    "external_id": r["origin_external_id"],
                    "source_url": f"https://jobs.fakeats.example/acme/jobs/{r['origin_external_id']}",
                    "apply_urls": [], "is_live": True, "last_seen_at": NOW,
                    "title_as_posted": r["title"], "location_as_posted": r["location_raw"],
                }
                for r in chunk
            ],
        )
        await session.commit()
    return ids


def _bulk_row(source: Source, ext: str, title: str, *, day: int = 0) -> dict:
    fs = NOW + timedelta(days=day)
    return {
        "id": uuid4(), "origin_source_id": source.id, "origin_external_id": ext,
        "title": title, "company": "Acme Inc", "company_normalized": "acme",
        "city_raw": "Austin", "region_raw": "TX", "country_code": "US",
        "location_raw": "Austin, TX, US", "remote_status": RemoteStatus.UNKNOWN,
        "employment_type": EmploymentType.FULL_TIME, "status": JobStatus.OPEN,
        "first_seen_at": fs, "last_checked_at": fs,
        "description_hash": b"\x01" * 32, "content_hash": b"\x02" * 32,
    }


async def _timed_dedup(session, touched_ids: list[UUID]) -> float:
    jobs = list(
        await session.scalars(select(Job).where(Job.id.in_(touched_ids)))
    )
    start = time.perf_counter()
    await _assign_dedup(session, jobs)
    await session.commit()
    return time.perf_counter() - start


def _reserve(n_pool: int, s: int, t: int, titles: list[str]) -> float:
    distinct = len(set(titles))
    density = 1.0 - distinct / max(1, len(titles))
    return reserve_s(n_pool, s, t, density)


async def test_skewed_title_distribution_50pct(db_session_commit):
    """2,500/5,000 one title; touch 250 more of it. Time vs reserve."""
    source = await make_source(db_session_commit)
    rows = [_bulk_row(source, f"dom{i}", _TITLE) for i in range(2500)]
    rows += [_bulk_row(source, f"uniq{i}", f"Unique Role Number {i} Specialist")
             for i in range(2500)]
    await _bulk_seed(db_session_commit, source, rows)
    await db_session_commit.commit()

    new_rows = [_bulk_row(source, f"new{i}", _TITLE, day=1) for i in range(250)]
    new_ids = await _bulk_seed(db_session_commit, source, new_rows)
    await db_session_commit.commit()

    titles = [r["title"] for r in rows + new_rows]
    reserve = _reserve(5250, 250, 250, titles)
    elapsed = await _timed_dedup(db_session_commit, new_ids)
    print(f"\nskew50: dedup {elapsed:.2f}s reserve {reserve:.2f}s "
          f"ratio {elapsed / reserve:.3f}")
    assert elapsed <= reserve, "dedup phase exceeds approved reserve"

    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 1
    members = int(await db_session_commit.scalar(
        text("SELECT count(*) FROM job WHERE cluster_id = :c"),
        {"c": clusters[0].id},
    ))
    assert members == 2750
    assert await _canonical_violations(db_session_commit) == 0


async def test_oversized_duplicate_group_500(db_session_commit):
    source = await make_source(db_session_commit)
    rows = [_bulk_row(source, f"g{i}", _TITLE) for i in range(500)]
    ids = await _bulk_seed(db_session_commit, source, rows)
    await db_session_commit.commit()
    elapsed = await _timed_dedup(db_session_commit, ids[:1])
    reserve = _reserve(500, 1, 1, [_TITLE] * 500)
    print(f"\ngroup500: dedup {elapsed:.2f}s reserve {reserve:.2f}s "
          f"ratio {elapsed / reserve:.3f}")
    assert elapsed <= reserve
    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 1
    assert await _canonical_violations(db_session_commit) == 0


async def test_chain_skew_distinct_titles_giant_component(db_session_commit):
    """5,000 distinct titles, sliding-window chain: pairs estimate = 1
    (all titles distinct) yet one 5,000-member component forms. This
    is the pairs-estimate adequacy stress: union cost is O(component),
    not O(T*pairs)."""
    source = await make_source(db_session_commit)
    rows = []
    for i in range(5000):
        title = " ".join(f"tok{j}" for j in range(i, i + 20))
        rows.append(_bulk_row(source, f"ch{i}", title))
    await _bulk_seed(db_session_commit, source, rows)
    await db_session_commit.commit()

    touched = [r["id"] for r in rows[::20]]  # 250 spread touches
    titles = [r["title"] for r in rows]
    reserve = _reserve(5000, 250, 250, titles)
    elapsed = await _timed_dedup(db_session_commit, touched)
    print(f"\nchain5000: dedup {elapsed:.2f}s reserve {reserve:.2f}s "
          f"ratio {elapsed / reserve:.3f}")
    assert elapsed <= reserve, "dedup phase exceeds approved reserve"

    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 1
    members = int(await db_session_commit.scalar(
        text("SELECT count(*) FROM job WHERE cluster_id = :c"),
        {"c": clusters[0].id},
    ))
    assert members == 5000
    assert await _canonical_violations(db_session_commit) == 0


async def test_variant_dense_pool_pairs_adequacy(db_session_commit):
    """100 title variants x 50 copies: distinct=100, pairs=50; every
    pair is a duplicate (19/21). Scoring must stay signature-linear."""
    source = await make_source(db_session_commit)
    base = [f"base{j}" for j in range(19)]
    rows = []
    for v in range(100):
        title = " ".join([*base, f"variant{v}"])
        for k in range(50):
            rows.append(_bulk_row(source, f"v{v}k{k}", title))
    await _bulk_seed(db_session_commit, source, rows)
    await db_session_commit.commit()

    touched = [r["id"] for r in rows[::100]]  # 50 touches
    titles = [r["title"] for r in rows]
    reserve = _reserve(5000, 50, 50, titles)
    elapsed = await _timed_dedup(db_session_commit, touched)
    print(f"\nvariants: dedup {elapsed:.2f}s reserve {reserve:.2f}s "
          f"ratio {elapsed / reserve:.3f}")
    assert elapsed <= reserve, "dedup phase exceeds approved reserve"
    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 1
    assert await _canonical_violations(db_session_commit) == 0


async def test_expensive_union_two_250_clusters(db_session_commit):
    """Two 250-member clusters bridged by one job -> 501-member union."""
    specs = {ext: (title, fs) for ext, title, fs in _diamond_specs()}
    t1, t2, bridge_title = specs["diaA"][0], specs["diaD"][0], specs["diaB"][0]
    source = await make_source(db_session_commit)
    rows1 = [_bulk_row(source, f"c1-{i}", t1) for i in range(250)]
    rows2 = [_bulk_row(source, f"c2-{i}", t2) for i in range(250)]
    ids1 = await _bulk_seed(db_session_commit, source, rows1)
    ids2 = await _bulk_seed(db_session_commit, source, rows2)
    await db_session_commit.commit()
    await _timed_dedup(db_session_commit, [ids1[0], ids2[0]])
    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 2

    bridge = await _seed(
        db_session_commit, source,
        _job(source, "bridge", bridge_title, first_seen=NOW + timedelta(days=5)),
    )
    await db_session_commit.commit()
    reserve = _reserve(501, 1, 1, [t1] * 250 + [t2] * 250 + [bridge_title])
    elapsed = await _timed_dedup(db_session_commit, [bridge.id])
    print(f"\nunion501: dedup {elapsed:.2f}s reserve {reserve:.2f}s "
          f"ratio {elapsed / reserve:.3f}")
    assert elapsed <= reserve
    clusters = list(await db_session_commit.scalars(select(JobCluster)))
    assert len(clusters) == 1
    members = int(await db_session_commit.scalar(
        text("SELECT count(*) FROM job WHERE cluster_id = :c"),
        {"c": clusters[0].id},
    ))
    assert members == 501
    assert await _canonical_violations(db_session_commit) == 0


class _Connector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, postings: list[RawPosting]):
        self.postings = postings

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        return ListingPage(postings=tuple(self.postings), is_last=True)

    async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
        return posting_


def _posting(external_id: str, title: str) -> RawPosting:
    return RawPosting(
        external_id=external_id, title=title,
        source_url=f"https://jobs.fakeats.example/acme/jobs/{external_id}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{external_id}/apply",),
        description_html="<p>Build things</p>", location_raw="Austin, TX, US",
        salary_raw=None, posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw="Acme Inc", employment_type_raw="Full-time", remote_raw=None,
        raw={"id": external_id},
    )


async def test_cross_source_interleaved_arrivals(db_session_commit):
    """3 sources, interleaved batches; final partition = reference."""
    sources = [await make_source(db_session_commit) for _ in range(3)]
    chain = [" ".join(_CHAIN_WORDS[:s]) for s in (7, 8, 9, 10)]
    boards: list[list[RawPosting]] = [[], [], []]
    # Chain members spread across sources; plus per-source uniques.
    for i, title in enumerate(chain):
        boards[i % 3].append(_posting(f"s{i % 3}-chain{i}", title))
    unique_words = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot",
                    "golf", "hotel", "india", "juliet", "kilo", "lima"]
    for s in range(3):
        boards[s] += [_posting(f"s{s}-u{j}", f"{unique_words[s * 4 + j]} Specialist")
                      for j in range(4)]
        boards[s].append(_posting(f"s{s}-dup", _TITLE))
    # Interleaved arrival: ingest in two rounds per source.
    for round_ in range(2):
        for s in range(3):
            half = boards[s][: len(boards[s]) // 2] if round_ == 0 else boards[s]
            await ingest_listing(
                db_session_commit, source=sources[s], connector=_Connector(half)
            )
            await db_session_commit.commit()

    partition, _canonicals = await _partition(db_session_commit)
    chain_exts = frozenset({"s0-chain0", "s1-chain1", "s2-chain2", "s0-chain3"})
    dup_exts = frozenset({"s0-dup", "s1-dup", "s2-dup"})
    assert chain_exts in partition
    assert dup_exts in partition
    assert len(partition) == 2 + 12  # 2 clusters + 12 uniques
    assert await _canonical_violations(db_session_commit) == 0


# ---------------------------------------------------------------------------
# (d) Concurrent bridging unions
# ---------------------------------------------------------------------------


async def test_concurrent_union_canonical_flip_no_abort(db_engine):
    """S1 creates cluster {A,B} uncommitted; S2 bridges C (earliest
    first_seen, so canonical flips). S2 must re-expand under lock:
    commit succeeds, one survivor, canonical_job_id == C."""
    # Own engine: the fixture pool (2) starves S2 behind S1 + probe.
    from sqlalchemy.ext.asyncio import create_async_engine

    from jobindex.settings import get_settings

    engine = create_async_engine(
        get_settings().database_url, pool_size=6, max_overflow=0
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as setup:
        source = await make_source(setup)
        a = await _seed(setup, source, _job(source, "A", _TITLE,
                                            first_seen=NOW + timedelta(days=1)))
        await _seed(setup, source, _job(source, "B", _TITLE,
                                        first_seen=NOW + timedelta(days=2)))
        await setup.commit()
        a_id, source_id = a.id, source.id

    s1 = sessions()
    task: asyncio.Task | None = None
    try:
        a1 = await s1.get(Job, a_id)
        await _assign_dedup(s1, [a1])  # cluster {A,B} created, locks held, uncommitted

        async with sessions() as s3:
            src = await s3.get(Source, source_id)
            c = await _seed(s3, src, _job(src, "C", _TITLE, first_seen=NOW))
            await s3.commit()
            c_id = c.id

        async def s2_run() -> None:
            async with sessions() as s2:
                c2 = await s2.get(Job, c_id)
                await _assign_dedup(s2, [c2])
                await s2.commit()

        task = asyncio.create_task(s2_run())
        # Wait until S2 is blocked on a lock held by S1 (deterministic race).
        for _ in range(200):
            if task.done():
                raise AssertionError(
                    f"S2 finished before blocking; race not staged: {task.exception()!r}"
                )
            async with engine.connect() as probe:
                waiting = await probe.scalar(
                    text(
                        "SELECT count(*) FROM pg_locks l "
                        "JOIN pg_stat_activity a ON a.pid = l.pid "
                        "WHERE NOT l.granted AND a.datname = current_database() "
                        "AND l.pid <> pg_backend_pid()"
                    )
                )
            if waiting:
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("S2 never blocked on S1's locks; race not staged")
        await s1.commit()
    except BaseException:
        if task is not None and not task.done():
            task.cancel()
        raise
    finally:
        await s1.close()
    await asyncio.wait_for(task, timeout=30)
    await engine.dispose()

    async with sessions() as check:
        clusters = list(await check.scalars(select(JobCluster)))
        assert len(clusters) == 1
        assert clusters[0].canonical_job_id == c_id
        jobs = {j.origin_external_id: j for j in await check.scalars(select(Job))}
        assert {j.cluster_id for j in jobs.values()} == {clusters[0].id}
        assert jobs["C"].is_canonical is True
        assert await _canonical_violations(check) == 0


async def test_concurrent_bridge_ingestion_one_survivor(db_engine):
    """Two sources concurrently ingest boards bridging two clusters."""
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    specs = {ext: title for ext, title, _ in _diamond_specs()}
    async with sessions() as setup:
        src_a = await make_source(setup)
        src_b = await make_source(setup)
        await setup.commit()
        a_id, b_id = src_a.id, src_b.id

    async def run(source_id, board):
        async with sessions() as session:
            source = await session.get(Source, source_id)
            result = await ingest_listing(
                session, source=source, connector=_Connector(board)
            )
            await session.commit()
            return result

    board_a = [_posting(f"a{i}", specs["diaA"]) for i in range(4)]
    board_a += [_posting("abridge", specs["diaB"])]
    board_b = [_posting(f"b{i}", specs["diaD"]) for i in range(4)]
    board_b += [_posting("bbridge", specs["diaC"])]
    results = await asyncio.gather(run(a_id, board_a), run(b_id, board_b))
    assert all(r.jobs_new == 5 for r in results)

    async with sessions() as check:
        jobs = list(await check.scalars(select(Job)))
        assert len(jobs) == 10
        clusters = list(await check.scalars(select(JobCluster)))
        assert len(clusters) == 1  # diamond fully bridged across sources
        assert all(j.cluster_id == clusters[0].id for j in jobs)
        assert sum(1 for j in jobs if j.is_canonical) == 1
        assert await _canonical_violations(check) == 0


async def test_title_token_sanity_for_fixtures():
    # Guard: fixture titles tokenize as assumed (no dropped tokens).
    assert title_tokens(" ".join(_CHAIN_WORDS[:7])) == frozenset(_CHAIN_WORDS[:7])
    specs = {ext: title for ext, title, _ in _diamond_specs()}
    assert len(title_tokens(specs["diaA"])) == 20
    assert len(title_tokens(specs["diaD"])) == 20
