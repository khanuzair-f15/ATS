"""B54 reconciliation-cost measurement for untouched pre-amendment clusters.

JI-PROMPT-2026-12-08-01, Uzair Decision 3 (2026-12-09). Measures, on
disposable PG16 (hosted NOT measured), the cost of reconciling forged
pre-amendment conflicting clusters under three policies:

- A touch-driven only: cost of reconciling one forged cluster when a
  member is touched (per-touch latency + WAL + pool rows scanned);
  untouched clusters stay unreconciled (coverage is churn-dependent).
- B scheduled sweep / C integration-time one-off (same mechanics):
  batched sweep touching one representative per forged cluster,
  measured end-to-end (time, WAL, dedup calls, pool rows scanned),
  plus a naive one-cluster-per-call sweep at 10k for contrast.

Pools: 10k/50k/100k jobs across companies of 200 jobs (40 title
groups x 5 postings: US, US, CA, unknown-bridge, US part-time — one
forged conflicting cluster per group), plus a dominant-employer
10k single-company pool for the touch-cost bound. Post-sweep state
is verified against the from-scratch conflict-free reference.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

os.environ.setdefault(
    "JOBINDEX_DATABASE_URL",
    "postgresql+asyncpg://jobindex@127.0.0.1:55488/jobindex_test_disposable",
)
os.environ.setdefault(
    "JOBINDEX_SEARCH_DATABASE_URL",
    "postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55488/jobindex_test_disposable",
)
for v in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
          "all_proxy", "ALL_PROXY", "no_proxy", "NO_PROXY"):
    os.environ.pop(v, None)

from sqlalchemy import insert, select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from jobindex.db.enums import (  # noqa: E402
    EmploymentType,
    JobStatus,
    PlatformClass,
    RemoteStatus,
    TenantStatus,
    TransportClass,
)
from jobindex.db.ingestion import _assign_dedup  # noqa: E402
from jobindex.db.models import Job, JobCluster, JobOccurrence, Platform, Source  # noqa: E402
from jobindex.dedup import (  # noqa: E402
    hard_conflict,
    is_duplicate_with_tokens,
    partition_conflict_free,
    title_tokens,
)
from jobindex.normalize import NormalizedPosting  # noqa: E402

NOW = datetime(2026, 12, 8, tzinfo=UTC)
FT, PT = EmploymentType.FULL_TIME, EmploymentType.PART_TIME
PATTERN = [  # (country, city, employment) per posting in a title group
    ("US", "Austin", FT), ("US", "Austin", FT), ("CA", "Toronto", FT),
    (None, None, FT), ("US", "Austin", PT),
]
ROLES = ["Backend", "Frontend", "Data", "Platform", "ML", "Security",
         "Mobile", "DevOps", "QA", "Product"]
SKILLS = ["Python", "Java", "Go", "Rust"]


def title_for(group: int) -> str:
    return f"{ROLES[group % len(ROLES)]} {SKILLS[group % len(SKILLS)]} Engineer {group}"


def norm_of(title: str, country, city, employment, company: str) -> NormalizedPosting:
    return NormalizedPosting(
        title=title, company=company, company_normalized=company,
        city_raw=city, region_raw=None, country_code=country, location_raw="",
        remote_status=RemoteStatus.UNKNOWN, employment_type=employment,
        salary_min=None, salary_max=None, salary_currency=None,
        salary_period=None, salary_is_estimated=False, posted_at=None,
        description_text="",
    )


def reference_groups(company: str, groups: int) -> set[frozenset[str]]:
    """From-scratch conflict-free partition for one seeded company."""
    out: set[frozenset[str]] = set()
    for g in range(groups):
        postings = [norm_of(title_for(g), c, ci, e, company) for c, ci, e in PATTERN]
        toks = [title_tokens(p.title) for p in postings]

        def sig(i: int, _postings=postings, _toks=toks) -> tuple:
            p = _postings[i]
            return (company, _toks[i], p.country_code or None, p.employment_type,
                    p.city_raw.casefold() if p.city_raw else None, p.remote_status)

        idx: dict[tuple, int] = {}
        sig_of = [idx.setdefault(sig(i), len(idx)) for i in range(len(postings))]
        nb: dict[int, set[int]] = {}
        for i, j in itertools.combinations(range(len(postings)), 2):
            if is_duplicate_with_tokens(postings[i], postings[j], toks[i], toks[j]):
                nb.setdefault(sig_of[i], set()).add(sig_of[j])
                nb.setdefault(sig_of[j], set()).add(sig_of[i])
        order_keys = [((NOW + timedelta(seconds=g * 10 + i)).isoformat(), str(i))
                      for i in range(len(postings))]
        for grp in partition_conflict_free(
            postings, sig_of, {s: frozenset(v) for s, v in nb.items()}, order_keys
        ):
            out.add(frozenset(f"{company}-{g}-{i}" for i in grp))
    return out


async def seed(engine, n_jobs: int, *, single_company: bool = False) -> dict:
    per_company = n_jobs if single_company else 200
    n_companies = max(1, n_jobs // per_company)
    groups_per_company = per_company // len(PATTERN)
    async with engine.begin() as conn:
        await conn.execute(text(
            "TRUNCATE job_enrichment, job_occurrence, change_event, job, "
            "job_cluster, fetch_run, source, platform CASCADE"))
        await conn.execute(insert(Platform).values(
            key="fakeats", display_name="Fake ATS", family="ats",
            platform_class=PlatformClass.C1, wave="S3",
            transport=TransportClass.API_JSON, auth_kind="none",
            coverage_state="outstanding", coverage_reason="bench", notes="bench"))
        sources, jobs, occs, clusters = [], [], [], []
        for c in range(n_companies):
            company = f"co{c:04d}"
            sid = uuid4()
            sources.append(dict(
                id=sid, platform_key="fakeats", tenant_key=company,
                display_name=company, entry_url="https://jobs.fakeats.example/x",
                transport_class=TransportClass.API_JSON, connector="fakeats",
                tenant_status=TenantStatus.VALIDATED, enabled=True))
            for g in range(groups_per_company):
                title = title_for(g)
                member_ids = []
                for i, (country, city, employment) in enumerate(PATTERN):
                    jid = uuid4()
                    member_ids.append(jid)
                    ext = f"{company}-{g}-{i}"
                    jobs.append(dict(
                        id=jid, origin_source_id=sid, origin_external_id=ext,
                        title=title, company=company, company_normalized=company,
                        city_raw=city, region_raw=None, country_code=country,
                        location_raw="", remote_status=RemoteStatus.UNKNOWN,
                        employment_type=employment, status=JobStatus.OPEN,
                        first_seen_at=NOW + timedelta(seconds=g * 10 + i),
                        last_checked_at=NOW,
                        description_hash=b"\x01" * 32, content_hash=b"\x02" * 32))
                    occs.append(dict(
                        id=uuid4(), job_id=jid, source_id=sid, external_id=ext,
                        source_url=f"https://jobs.fakeats.example/x/jobs/{ext}",
                        apply_urls=[], is_live=True, last_seen_at=NOW,
                        title_as_posted=title, location_as_posted=""))
                cid = uuid4()
                clusters.append(dict(id=cid, canonical_job_id=member_ids[0],
                                     dedup_version="phase-h-v1"))
                for k in range(len(member_ids)):
                    jobs[-len(member_ids) + k].update(
                        cluster_id=cid, is_canonical=(k == 0),
                        merged_into_job_id=None if k == 0 else member_ids[0])
        await conn.execute(insert(Source), sources)
        # Jobs first (cluster canonical FK points at job), then
        # clusters, then membership update.
        membership = [
            (j["id"], j.pop("cluster_id", None), j.pop("is_canonical", False),
             j.pop("merged_into_job_id", None))
            for j in jobs
        ]
        for i in range(0, len(jobs), 5000):
            await conn.execute(insert(Job), jobs[i:i + 5000])
        await conn.execute(insert(JobCluster), clusters)
        await conn.execute(
            text("UPDATE job SET cluster_id = :cid, is_canonical = :canon, "
                 "merged_into_job_id = :merged WHERE id = :jid"),
            [{"jid": jid, "cid": cid, "canon": canon, "merged": merged}
             for jid, cid, canon, merged in membership])
        for i in range(0, len(occs), 5000):
            await conn.execute(insert(JobOccurrence), occs[i:i + 5000])
    return {"n_companies": n_companies, "groups_per_company": groups_per_company,
            "per_company": per_company, "n_clusters": len(clusters)}


async def wal_lsn(session) -> str:
    return await session.scalar(text("SELECT pg_current_wal_lsn()::text"))


async def wal_diff(session, start: str) -> int:
    # LSN literal inlined (asyncpg rejects str for pg_lsn params);
    # `start` comes from pg_current_wal_lsn() in this process.
    assert all(c in "0123456789ABCDEF/" for c in start), start
    return int(await session.scalar(text(
        f"SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), '{start}'::pg_lsn)")))


async def verify_reference(session, meta: dict) -> dict:
    rows = (await session.execute(select(
        Job.origin_external_id, Job.cluster_id, Job.company_normalized,
        Job.title, Job.country_code, Job.city_raw, Job.employment_type,
        Job.remote_status))).all()
    by_cluster: dict[object, list] = {}
    for r in rows:
        by_cluster.setdefault(r.cluster_id if r.cluster_id else ("solo", r[0]), []).append(r)
    actual: set[frozenset[str]] = set()
    conflicts = 0
    for members in by_cluster.values():
        actual.add(frozenset(m[0] for m in members))
        norms = [norm_of(m[3], m[4], m[5], m[6], m[2]) for m in members]
        for a, b in itertools.combinations(norms, 2):
            if hard_conflict(a, b):
                conflicts += 1
    expected: set[frozenset[str]] = set()
    for c in range(meta["n_companies"]):
        expected |= reference_groups(f"co{c:04d}", meta["groups_per_company"])
    return {"partition_matches_reference": actual == expected,
            "conflicting_pairs_remaining": conflicts,
            "groups_actual": len(actual), "groups_expected": len(expected)}


async def forged_reps(session) -> list:
    rows = (await session.execute(text(
        "SELECT DISTINCT ON (j.cluster_id) j.id, j.company_normalized "
        "FROM job j JOIN job_cluster c ON c.id = j.cluster_id "
        "WHERE c.dedup_version <> 'phase-h-v2-conflict-free' "
        "ORDER BY j.cluster_id, j.first_seen_at"))).all()
    return rows


async def sweep(session, *, batch: int) -> dict:
    reps = await forged_reps(session)
    pool_by_company: dict[str, int] = {}
    rows = (await session.execute(text(
        "SELECT company_normalized, count(*) FROM job GROUP BY 1"))).all()
    pool_by_company = {r[0]: int(r[1]) for r in rows}
    start_lsn = await wal_lsn(session)
    t0 = time.perf_counter()
    calls = 0
    scanned = 0
    for i in range(0, len(reps), batch):
        chunk = reps[i:i + batch]
        ids = [r[0] for r in chunk]
        scanned += sum(pool_by_company[c] for c in {r[1] for r in chunk})
        jobs = list(await session.scalars(
            select(Job).where(Job.id.in_(ids)).execution_options(populate_existing=True)))
        await _assign_dedup(session, jobs)
        await session.commit()
        calls += 1
    elapsed = time.perf_counter() - t0
    return {"clusters_reconciled": len(reps), "dedup_calls": calls,
            "pool_rows_scanned": scanned, "seconds": round(elapsed, 3),
            "wal_bytes": await wal_diff(session, start_lsn)}


async def touch_one(session) -> dict:
    reps = await forged_reps(session)
    jid, company = reps[len(reps) // 2]
    pool = int(await session.scalar(text(
        "SELECT count(*) FROM job WHERE company_normalized = :c"), {"c": company}))
    start_lsn = await wal_lsn(session)
    t0 = time.perf_counter()
    job = await session.scalar(
        select(Job).where(Job.id == jid).execution_options(populate_existing=True))
    await _assign_dedup(session, [job])
    await session.commit()
    return {"seconds": round(time.perf_counter() - t0, 4),
            "wal_bytes": await wal_diff(session, start_lsn),
            "pool_rows_scanned": pool}


async def main() -> None:
    engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    results: dict = {"loadavg_start": os.getloadavg()}
    async with maker() as session:
        for n in (10_000, 50_000, 100_000):
            # Close any read transaction: seed()'s TRUNCATE needs
            # AccessExclusiveLock, which an open SELECT transaction
            # (AccessShareLock) would block indefinitely.
            await session.rollback()
            meta = await seed(engine, n)
            await session.execute(text("CHECKPOINT"))
            entry: dict = {"meta": meta, "loadavg": os.getloadavg()}
            entry["touch_one"] = await touch_one(session)
            entry["sweep_batched_500"] = await sweep(session, batch=500)
            entry["verify"] = await verify_reference(session, meta)
            if n == 10_000:
                await session.rollback()
                meta = await seed(engine, n)
                await session.execute(text("CHECKPOINT"))
                entry["sweep_naive_1"] = await sweep(session, batch=1)
                entry["verify_naive"] = await verify_reference(session, meta)
                await session.rollback()
                meta = await seed(engine, n, single_company=True)
                await session.execute(text("CHECKPOINT"))
                entry["dominant_employer_meta"] = meta
                entry["dominant_touch_one"] = await touch_one(session)
                entry["dominant_sweep_batched_500"] = await sweep(session, batch=500)
                entry["dominant_verify"] = await verify_reference(session, meta)
            results[str(n)] = entry
            print(n, json.dumps(entry)[:400], flush=True)
    results["loadavg_end"] = os.getloadavg()
    out = Path(__file__).with_name("reconcile_cost_b54_results.json")
    out.write_text(json.dumps(results, indent=2, default=str))
    print("wrote", out)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
