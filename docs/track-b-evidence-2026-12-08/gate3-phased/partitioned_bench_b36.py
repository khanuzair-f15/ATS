"""B36 partitioned-dedup verification bench (disposable PG16).

Pools of 25,000 and 40,000 same-company postings:
- exactness: partitioned components vs an in-memory full-pool
  reference (production signature/neighbour semantics over every
  pool row) for a touched sample incl. duplicates, chains, hard
  negatives and unknown-attribute bridges;
- segment times vs the approved reserve priced at N_eff;
- fetched-set sizes, GIN index size, process peak RSS.

Run: PYTHONPATH=src python partitioned_bench_b36.py <N> <seed>
Env: JOBINDEX_DATABASE_URL -> disposable DB at 0031.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import random
import resource
import sys
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

sys.path.insert(0, "src")
for var in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "no_proxy", "NO_PROXY"):
    os.environ.pop(var, None)

from sqlalchemy import insert, select, text, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from jobindex.connectors.base import RawPosting  # noqa: E402
from jobindex.db.enums import (  # noqa: E402
    EmploymentType,
    JobStatus,
    PlatformClass,
    RemoteStatus,
    TenantStatus,
    TransportClass,
)
from jobindex.db.ingestion import _assign_dedup  # noqa: E402
from jobindex.db.models import (  # noqa: E402
    FetchRun,
    Job,
    JobOccurrence,
    Platform,
    Source,
)
from jobindex.db.staged import (  # noqa: E402
    create_generation,
    persist_next_segment,
    reserve_s,
    stage_postings,
)
from jobindex.db.url_policies import register_platform_policy  # noqa: E402
from jobindex.db.url_security import SourceUrlPolicy  # noqa: E402
from jobindex.dedup import is_duplicate_with_tokens, prefix_tokens, title_tokens  # noqa: E402
from jobindex.normalize import NormalizedPosting, normalize_company  # noqa: E402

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
COMPANY_NORM = normalize_company(COMPANY)

LEVELS = ["Senior", "Staff", "Principal", "Lead", "Junior", ""]
SPECIALTIES = [
    "Backend", "Frontend", "Platform", "Data", "Mobile", "Cloud",
    "Security", "Machine Learning", "DevOps", "Quality", "Systems",
    "Network", "Database", "API", "Embedded", "Graphics", "Search",
    "Payments", "Growth", "Infrastructure",
]
ROLES = [
    "Engineer", "Designer", "Analyst", "Manager", "Scientist",
    "Architect", "Recruiter", "Writer", "Lawyer", "Nurse",
    "Teacher", "Accountant", "Consultant", "Operator", "Planner",
    "Developer", "Strategist", "Coordinator", "Specialist", "Technician",
]
CITIES = ["Austin", "Denver", "Seattle", "Boston", "Chicago", None]


def gen_specs(n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    specs: list[dict] = []
    while len(specs) < n:
        r = rng.random()
        if r < 0.18 and specs:
            # Exact duplicate of an earlier spec (cross-source/city variants).
            base = dict(rng.choice(specs))
            base["city"] = rng.choice(CITIES)
            specs.append(base)
        elif r < 0.23:
            # Token-chain variant: drop/add one token of a base title.
            toks = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf"]
            extra = rng.choice([[], ["hotel"], ["hotel", "india"], ["hotel", "india", "juliet"]])
            specs.append({"title": " ".join(toks + extra), "country": "US",
                          "city": "Austin", "remote": RemoteStatus.ONSITE,
                          "employment": EmploymentType.FULL_TIME})
        elif r < 0.26:
            # Hard negatives / unknown bridges on one title.
            specs.append({"title": "Data Analyst",
                          "country": rng.choice(["US", "DE", None]),
                          "city": rng.choice(CITIES),
                          "remote": RemoteStatus.ONSITE,
                          "employment": EmploymentType.FULL_TIME})
        else:
            title = " ".join(
                x for x in [rng.choice(LEVELS), rng.choice(SPECIALTIES), rng.choice(ROLES)] if x
            )
            if rng.random() < 0.3:
                title += f" {rng.choice(['II', 'III', 'Team', 'Group', 'Services'])}"
            specs.append({"title": title, "country": rng.choice(["US", "US", "US", None]),
                          "city": rng.choice(CITIES),
                          "remote": rng.choice([RemoteStatus.ONSITE, RemoteStatus.REMOTE, RemoteStatus.UNKNOWN]),
                          "employment": EmploymentType.FULL_TIME})
    return specs[:n]


def reference_components(rows: list, touched_ids: set) -> dict:
    """Full-pool reference: production neighbour semantics in memory."""
    threshold = 0.85
    norm: dict = {}
    toks: dict = {}
    sig_of: dict = {}
    groups: dict = {}
    cluster_of: dict = {}
    members: dict = {}
    for row in rows:
        n = NormalizedPosting(
            title=row.title, company=row.company,
            company_normalized=row.company_normalized, city_raw=row.city_raw,
            region_raw=row.region_raw, country_code=row.country_code,
            location_raw=row.location_raw, remote_status=row.remote_status,
            employment_type=row.employment_type, salary_min=row.salary_min,
            salary_max=row.salary_max, salary_currency=row.salary_currency,
            salary_period=row.salary_period, salary_is_estimated=row.salary_is_estimated,
            posted_at=row.posted_at, description_text="",
        )
        norm[row.id] = n
        toks[row.id] = title_tokens(row.title)
        sig = (n.company_normalized, toks[row.id], n.country_code or None,
               n.employment_type, n.city_raw.casefold() if n.city_raw else None,
               n.remote_status)
        sig_of[row.id] = sig
        groups.setdefault(sig, []).append(row.id)
        cluster_of[row.id] = row.cluster_id
        if row.cluster_id is not None:
            members.setdefault(row.cluster_id, set()).add(row.id)
    frequency: dict[str, int] = {}
    for t in toks.values():
        for tok in t:
            frequency[tok] = frequency.get(tok, 0) + 1

    def prefix(t: frozenset) -> list[str]:
        if not t:
            return []
        ordered = sorted(t, key=lambda x: (frequency.get(x, 0), x))
        keep = len(t) - math.ceil(threshold * len(t)) + 1
        return ordered[: max(1, keep)]

    sig_index: dict = {}
    for sig, mem in groups.items():
        rep = mem[0]
        for tok in prefix(toks[rep]):
            sig_index.setdefault(tok, set()).add(sig)

    def neighbours(sig) -> set:
        rep = groups[sig][0]
        rt = toks[rep]
        out = set()
        if not rt:
            return out
        cands: set = set()
        for tok in prefix(rt):
            cands |= sig_index.get(tok, set())
        for csig in cands:
            cid = groups[csig][0]
            if len(rt & toks[cid]) * (1.0 + threshold) < threshold * (len(rt) + len(toks[cid])) - 1e-9:
                continue
            if is_duplicate_with_tokens(norm[rep], norm[cid], rt, toks[cid], threshold=threshold):
                out.add(csig)
        return out

    comps: dict = {}
    for tid in touched_ids:
        comp = {tid}
        stack = [tid]
        seen_sigs: set = set()
        seen_clusters: set = set()
        while stack:
            cur = stack.pop()
            sig = sig_of[cur]
            if sig not in seen_sigs:
                seen_sigs.add(sig)
                for nsig in neighbours(sig):
                    for mid in groups[nsig]:
                        if mid not in comp:
                            comp.add(mid)
                            stack.append(mid)
            cid = cluster_of.get(cur)
            if cid is not None and cid not in seen_clusters:
                seen_clusters.add(cid)
                for mid in members.get(cid, ()):
                    if mid not in comp:
                        comp.add(mid)
                        stack.append(mid)
        comps[tid] = frozenset(comp)
    return comps


async def main() -> None:
    n = int(sys.argv[1])
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 36
    url = os.environ["JOBINDEX_DATABASE_URL"]
    engine = create_async_engine(url, pool_pre_ping=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
                "job_occurrence, change_event, job, job_cluster, fetch_run, source CASCADE"))
            platform = await s.get(Platform, PLATFORM)
            if platform is None:
                s.add(Platform(key=PLATFORM, display_name="Fake ATS", family="ats",
                               platform_class=PlatformClass.C1, wave="S3",
                               transport=TransportClass.API_JSON, auth_kind="none",
                               coverage_state="outstanding", coverage_reason="bench", notes="bench"))
                await s.flush()
            sources = []
            for tname in ("bench-a", "bench-b"):
                src = Source(platform_key=PLATFORM, tenant_key=tname, display_name=COMPANY,
                             entry_url=f"https://jobs.fakeats.example/{tname}",
                             transport_class=TransportClass.API_JSON, connector=PLATFORM,
                             tenant_status=TenantStatus.VALIDATED, enabled=True)
                s.add(src)
                sources.append(src)
            await s.flush()
            run = FetchRun(id=uuid4(), source_id=sources[0].id, started_at=NOW, worker_id="bench")
            s.add(run)
            await s.flush()
            source_ids = [x.id for x in sources]
            run_id = run.id
    specs = gen_specs(n, seed)
    rng = random.Random(seed + 1)
    ids = []
    job_rows, occ_rows = [], []
    for i, spec in enumerate(specs):
        jid = uuid4()
        ids.append(jid)
        # Pool lives on source B; the staged listing runs on source
        # A so finalization closure evaluation does not stale-sweep
        # the pool (cross-source candidate pool, same company).
        sid = source_ids[1]
        job_rows.append({
            "id": jid, "origin_source_id": sid, "origin_external_id": f"pool-{i}",
            "title": spec["title"], "company": COMPANY, "company_normalized": COMPANY_NORM,
            "content_hash": f"h{i}".encode(), "city_raw": spec.get("city"),
            "country_code": spec.get("country"), "remote_status": spec.get("remote", RemoteStatus.UNKNOWN),
            "employment_type": spec.get("employment", EmploymentType.FULL_TIME),
            "status": JobStatus.OPEN, "first_seen_at": NOW + timedelta(seconds=i),
            "dedup_prefix": list(prefix_tokens(spec["title"])),
            "dedup_token_count": len(title_tokens(spec["title"])),
        })
        occ_rows.append({
            "id": uuid4(), "job_id": jid, "source_id": sid, "external_id": f"pool-{i}",
            "title_as_posted": spec["title"],
            "source_url": f"https://jobs.fakeats.example/acme/jobs/pool-{i}",
            "is_live": True, "last_seen_at": NOW,
        })
    t0 = time.monotonic()
    async with factory() as s:
        async with s.begin():
            for start in range(0, n, 5000):
                await s.execute(insert(Job), job_rows[start:start + 5000])
                await s.execute(insert(JobOccurrence), occ_rows[start:start + 5000])
    insert_s = time.monotonic() - t0

    # Reference components for a touched sample (deterministic).
    touched_ids = set(rng.sample(ids, 300))
    async with factory() as s:
        rows = (await s.execute(select(
            Job.id, Job.title, Job.company, Job.company_normalized, Job.city_raw,
            Job.region_raw, Job.country_code, Job.location_raw, Job.remote_status,
            Job.employment_type, Job.salary_min, Job.salary_max, Job.salary_currency,
            Job.salary_period, Job.salary_is_estimated, Job.posted_at, Job.cluster_id,
        ).where(Job.company_normalized == COMPANY_NORM, Job.status != JobStatus.CLOSED))).all()
    t0 = time.monotonic()
    ref = reference_components(list(rows), touched_ids)
    ref_s = time.monotonic() - t0

    # Partitioned run on the same touched sample.
    async with factory() as s:
        async with s.begin():
            touched = list((await s.scalars(select(Job).where(Job.id.in_(touched_ids)))).all())
            t0 = time.monotonic()
            await _assign_dedup(s, touched, partitioned=True)
            partitioned_s = time.monotonic() - t0
    async with factory() as s:
        got_rows = (await s.execute(select(Job.id, Job.cluster_id, Job.is_canonical))).all()
    by_cluster: dict = {}
    canonical: dict = {}
    for r in got_rows:
        if r.cluster_id is not None:
            by_cluster.setdefault(r.cluster_id, set()).add(r.id)
            if r.is_canonical:
                canonical[r.cluster_id] = r.id
    mismatches = []
    for tid in touched_ids:
        got = frozenset(by_cluster.get(next((r.cluster_id for r in got_rows if r.id == tid), None), {tid}))
        if got != ref[tid]:
            mismatches.append({"id": str(tid), "ref_size": len(ref[tid]), "got_size": len(got)})
    exact = not mismatches

    # Segment run: stage 500 postings (250 duplicates of pool titles, 250 fresh).
    postings = []
    for i in range(250):
        spec = specs[rng.randrange(n)]
        postings.append(RawPosting(
            external_id=f"seg-{i}", title=spec["title"],
            source_url=f"https://jobs.fakeats.example/acme/jobs/seg-{i}",
            apply_urls=(f"https://jobs.fakeats.example/acme/jobs/seg-{i}/apply",),
            description_html="<p>x</p>", location_raw="Austin, TX, US",
            posted_at_raw="2026-12-01T10:00:00+00:00", company_raw=COMPANY,
            employment_type_raw="Full-time", raw={"id": i}))
    for i in range(250, 500):
        postings.append(RawPosting(
            external_id=f"seg-{i}", title=f"Novel {SPECIALTIES[i % 20]} {ROLES[i % 20]} {i}",
            source_url=f"https://jobs.fakeats.example/acme/jobs/seg-{i}",
            apply_urls=(f"https://jobs.fakeats.example/acme/jobs/seg-{i}/apply",),
            description_html="<p>x</p>", location_raw="Austin, TX, US",
            posted_at_raw="2026-12-01T10:00:00+00:00", company_raw=COMPANY,
            employment_type_raw="Full-time", raw={"id": i}))
    async with factory() as s:
        async with s.begin():
            src = await s.get(Source, source_ids[0])
            run = await s.get(FetchRun, run_id)
            gen = await create_generation(s, source=src, run=run, claim_token=None)
            gen_id = gen.id
            await stage_postings(s, generation=gen, postings=postings, source=src,
                                 next_cursor=None, pagination_complete=True, total_expected=500)
    segments = []
    for _ in range(20):
        res = await persist_next_segment(factory, generation_id=gen_id, claim_token=None,
                                         deadline=None, partitioned_dedup=True)
        segments.append({
            "state": res.state, "segment_size": res.segment_size, "touched": res.touched,
            "n_pool": res.n_pool, "n_eff": res.n_eff, "reserve_s": round(res.reserve_s, 3),
            "duration_s": round(res.duration_s, 3),
            "measured_over_reserve": round(res.duration_s / res.reserve_s, 3) if res.reserve_s else None,
            "dedup_fetched": res.dedup_fetched,
            "peak_rss_mb": round(res.peak_rss_mb, 1), "detail": res.detail[:120],
        })
        if res.state in ("finalized", "blocked", "fenced", "incomplete"):
            break
    async with factory() as s:
        gin_bytes = await s.scalar(text(
            "SELECT pg_relation_size('job_dedup_prefix_gin')"))
        prefix_bytes = await s.scalar(text(
            "SELECT coalesce(sum(pg_column_size(dedup_prefix) + pg_column_size(dedup_token_count)),0) FROM job"))
        job_bytes = await s.scalar(text("SELECT pg_total_relation_size('job')"))
    out = {
        "N": n, "seed": seed, "insert_s": round(insert_s, 2),
        "reference_s": round(ref_s, 2), "partitioned_assign_s": round(partitioned_s, 3),
        "exact_components": exact, "mismatches": mismatches[:10],
        "touched_sample": len(touched_ids),
        "segments": segments,
        "gin_index_bytes": int(gin_bytes or 0),
        "prefix_columns_bytes": int(prefix_bytes or 0),
        "prefix_bytes_per_job": round(int(prefix_bytes or 0) / n, 1),
        "job_total_bytes": int(job_bytes or 0),
        "process_peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1),
        "reserve_formula": "R=1.25*(1.0+0.0045S+0.00047N_eff+T*(0.005+0.0000006N_eff+0.001*pairs))",
    }
    print(json.dumps(out, indent=1))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
