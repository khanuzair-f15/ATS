"""B53 partitioned-reserve benchmark + fit (JI-PROMPT-2026-12-08-01).

Measures partitioned-dedup segments (persist_next_segment with
partitioned_dedup=True, deadline = now+15 s per invocation) over
same-company pools of 25k-100k across eight scenario families,
records per-segment wall time vs the reported reserve, dedup
instrumentation (fetch/partition timings, fetched rows, nodes,
pairs scored, rounds), RSS delta vs a post-pool-load baseline,
and convergence behaviour. Then fits:

- dedup-phase time (fetch_s + partition_s) and total segment
  duration on (S, T, F, P, nodes) by least squares;
- a recalibrated pairs estimate P(T, F, seed_tokens) from
  measured pairs_scored (log-log);
- reserve_partitioned_s coefficients in reserve form
  (S, T, F, P_est) scaled by a safety multiplier so the reserve
  bounds measured duration for >= 99% of in-sample segments;
- the node-cap factor from the fetched_rows / est_fetched ratio
  distribution (max over non-truncated segments, floor 1.5).

Modes:
  run       all scenarios (or --only a,b), fit, write --out JSON
  validate  re-run the validation subset with the coefficients
            currently in staged.py; per-segment bound verdicts
            (measured > reserve, > 15 s, or RSS delta > 64 MB
            are explicit failure rows; limits are not raised)
  spot      run one scenario, write --out JSON (PG17 spot check)

Env: JOBINDEX_DATABASE_URL -> disposable DB migrated to 0034.
Run: PYTHONPATH=src python partition_reserve_bench_b53.py run
"""
from __future__ import annotations

import argparse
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
from jobindex.db.ingestion import DEDUP_VERSION  # noqa: E402
from jobindex.db.models import (  # noqa: E402
    FetchRun,
    Job,
    JobCluster,
    JobOccurrence,
    Platform,
    Source,
)
from jobindex.db.staged import (  # noqa: E402
    create_generation,
    partitioned_pairs_est,
    persist_next_segment,
    stage_postings,
)
from jobindex.db.url_policies import register_platform_policy  # noqa: E402
from jobindex.db.url_security import SourceUrlPolicy  # noqa: E402
from jobindex.dedup import prefix_tokens, title_tokens  # noqa: E402
from jobindex.normalize import normalize_company  # noqa: E402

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
LOC = {
    "us": "Austin, TX, US",
    "de": "Berlin, BE, DE",
    "br": "Sao Paulo, SP, BR",
    "unknown": "",
}
LEVELS = ["Senior", "Staff", "Principal", "Lead", "Junior", "Associate", "Chief", ""]
SPECIALTIES = [
    "Backend", "Frontend", "Platform", "Data", "Mobile", "Cloud", "Security",
    "DevOps", "Quality", "Systems", "Network", "Database", "API", "Embedded",
    "Graphics", "Search", "Payments", "Growth", "Infrastructure", "Analytics",
    "Android", "iOS", "Kernel", "Compiler", "Storage", "Streaming", "Identity",
    "Billing", "Risk", "Fraud", "Pricing", "Catalog", "Checkout", "Messaging",
    "Realtime", "Batch", "ETL", "Warehouse", "Lakehouse", "MLOps", "NLP",
    "Vision", "Robotics", "Firmware", "Hardware", "FirmwareQA", "SRE",
    "Observability", "Release", "Build", "Tooling", "SDK", "Web", "Desktop",
    "Enterprise", "Consumer", "Marketplace", "Logistics", "Support", "Sales",
]
ROLES = [
    "Engineer", "Designer", "Analyst", "Manager", "Scientist", "Architect",
    "Recruiter", "Writer", "Lawyer", "Nurse", "Teacher", "Accountant",
    "Consultant", "Operator", "Planner", "Developer", "Strategist",
    "Coordinator", "Specialist", "Technician", "Administrator", "Auditor",
    "Advisor", "Agent", "Assistant", "Associate", "Broker", "Buyer",
    "Chemist", "Clerk", "Coach", "Counsel", "Curator", "Director",
    "Editor", "Estimator", "Examiner", "Inspector", "Instructor",
    "Investigator", "Librarian", "Machinist", "Mechanic", "Mediator",
    "Officer", "Pharmacist", "Producer", "Programmer", "Supervisor",
]
QUALIFIERS = [
    "II", "III", "Team", "Group", "Services", "Platform", "Core", "Edge",
    "Global", "Digital", "Online", "Remote", "Hybrid", "Enterprise",
    "Commercial", "Clinical", "Financial", "Technical", "Strategic",
    "Regional", "National", "Central", "Advanced", "Applied", "Systems",
    "Solutions", "Products", "Programs", "Projects", "Operations",
    "Development", "Engineering", "Management", "Support", "Quality",
    "Research", "Design", "Delivery", "Integration", "Automation",
]


def diverse_title(rng: random.Random) -> str:
    # Large-vocab category combos (levels x specialties x roles x
    # qualifiers, ~10^6 combos): realistic 3-6-token titles,
    # low duplication. ~12% carry a second specialty+qualifier
    # pair (7-8 tokens, 2-token prefixes).
    parts = [rng.choice(LEVELS), rng.choice(SPECIALTIES), rng.choice(ROLES)]
    if rng.random() < 0.45:
        parts.append(rng.choice(QUALIFIERS))
    if rng.random() < 0.12:
        parts += [rng.choice(SPECIALTIES), rng.choice(QUALIFIERS)]
    if rng.random() < 0.2:
        parts.append(f"Track{rng.randint(1, 400)}")
    return " ".join(p for p in parts if p)


def diverse_specs(n: int, rng: random.Random, dup_rate: float = 0.05) -> list[dict]:
    specs: list[dict] = []
    for _ in range(n):
        if specs and rng.random() < dup_rate:
            specs.append(dict(rng.choice(specs)))
        else:
            specs.append({"title": diverse_title(rng), "country": "US"})
    return specs


def chain_title(i: int, width: int = 20) -> str:
    return " ".join(f"t{k:04d}" for k in range(i, i + width))


def family_title(variant: int) -> str:
    base = ["aaa", "bbb"] + [f"m{i:02d}" for i in range(1, 9)]
    kind = variant % 21
    if kind == 0:
        toks = base
    elif kind <= 8:  # drop one m-token: J = 9/10
        toks = [t for t in base if t != f"m{kind:02d}"]
    elif kind <= 16:  # add one token: J = 10/11
        toks = base + [f"x{kind - 8:02d}"]
    else:  # swap one token: J = 9/11 (hard negative)
        toks = [t for t in base if t != f"m{kind - 16:02d}"] + [f"x{kind - 16:02d}"]
    return " ".join(sorted(toks))


def staged_diverse(pool_titles: list[str], rng: random.Random, n_dup: int, n_fresh: int) -> list[dict]:
    out = [{"title": rng.choice(pool_titles), "loc": "us"} for _ in range(n_dup)]
    out += [{"title": diverse_title(rng), "loc": "us"} for _ in range(n_fresh)]
    rng.shuffle(out)
    return out


# ---------------------------------------------------------------------------
# Scenario builders: (pool_specs, generations)
# pool spec: title, country, city, remote, source ('pool'|'src1'|'src2'),
#            cluster_group (optional forged-cluster key)
# generation: {source: 'stage'|'src1'|'src2', staged: [{title, loc}]}
# ---------------------------------------------------------------------------


def sc_diverse(pool_n: int, seed: int):
    rng = random.Random(seed)
    pool = diverse_specs(pool_n, rng)
    titles = [s["title"] for s in pool]
    return pool, [{"source": "stage", "staged": staged_diverse(titles, rng, 300, 700)}]


def sc_dominant(pool_n: int, seed: int):
    rng = random.Random(seed)
    pool = []
    for i in range(pool_n):
        if i % 2 == 0:
            pool.append({"title": family_title(i // 2), "country": "US"})
        else:
            pool.append({"title": diverse_title(rng), "country": "US"})
    staged = [{"title": family_title(i), "loc": "us"} for i in range(500)]
    staged += [{"title": diverse_title(rng), "loc": "us"} for _ in range(500)]
    rng.shuffle(staged)
    return pool, [{"source": "stage", "staged": staged}]


def sc_long_chain(pool_n: int, seed: int):
    rng = random.Random(seed)
    pool = [{"title": chain_title(i), "country": "US"} for i in range(2000)]
    pool += diverse_specs(pool_n - 2000, rng)
    titles = [s["title"] for s in pool[2000:]]
    staged = [{"title": chain_title(i), "loc": "us"} for i in range(0, 2000, 20)]
    staged += staged_diverse(titles, rng, 300, 600)
    rng.shuffle(staged)
    return pool, [{"source": "stage", "staged": staged}]


def sc_unknown_bridges(pool_n: int, seed: int):
    rng = random.Random(seed)
    pool = []
    for k in range(500):
        title = " ".join(sorted([f"a{k:03d}", "bravo", "charlie", "delta", "echo", "foxtrot"]))
        for _ in range(3):
            pool.append({"title": title, "country": "US", "city": "Austin", "remote": RemoteStatus.ONSITE})
        for _ in range(3):
            pool.append({"title": title, "country": "DE", "city": "Berlin", "remote": RemoteStatus.ONSITE})
        for _ in range(2):
            pool.append({"title": title, "country": None, "city": None, "remote": RemoteStatus.UNKNOWN})
    pool += diverse_specs(pool_n - len(pool), rng)
    titles = [s["title"] for s in pool[4000:]]
    staged = []
    for k in range(250):
        title = " ".join(sorted([f"a{k:03d}", "bravo", "charlie", "delta", "echo", "foxtrot"]))
        staged.append({"title": title, "loc": "unknown"})
    staged += staged_diverse(titles, rng, 250, 500)
    rng.shuffle(staged)
    return pool, [{"source": "stage", "staged": staged}]


def sc_cross_source(pool_n: int, seed: int):
    rng = random.Random(seed)
    half = pool_n // 2
    pool = [dict(s, source="src1") for s in diverse_specs(half, rng)]
    pool += [dict(s, source="src2") for s in diverse_specs(pool_n - half, rng)]
    src1_titles = [s["title"] for s in pool[:half]]
    staged = staged_diverse(src1_titles, rng, 500, 500)
    return pool, [{"source": "src2", "staged": staged}]


def sc_cluster_reconciliation(pool_n: int, seed: int):
    rng = random.Random(seed)
    pool = []
    for k in range(250):
        title = " ".join(sorted([f"c{k:03d}", "golf", "hotel", "india", "juliet", "kilo"]))
        for _ in range(2):
            pool.append({"title": title, "country": "US", "city": "Austin",
                         "remote": RemoteStatus.ONSITE, "cluster_group": k})
        for _ in range(2):
            pool.append({"title": title, "country": "BR", "city": "Sao Paulo",
                         "remote": RemoteStatus.ONSITE, "cluster_group": k})
    pool += diverse_specs(pool_n - len(pool), rng)
    titles = [s["title"] for s in pool[1000:]]
    staged = []
    for k in range(250):
        title = " ".join(sorted([f"c{k:03d}", "golf", "hotel", "india", "juliet", "kilo"]))
        staged.append({"title": title, "loc": "us"})
    staged += staged_diverse(titles, rng, 250, 500)
    rng.shuffle(staged)
    return pool, [{"source": "stage", "staged": staged}]


def sc_concurrent(pool_n: int, seed: int):
    rng = random.Random(seed)
    pool = diverse_specs(pool_n, rng)
    titles = [s["title"] for s in pool]
    fresh_a = [diverse_title(rng) for _ in range(600)]
    staged_a = [{"title": rng.choice(titles), "loc": "us"} for _ in range(400)]
    staged_a += [{"title": t, "loc": "us"} for t in fresh_a]
    rng.shuffle(staged_a)
    staged_b = [{"title": t, "loc": "us"} for t in fresh_a[:250]]
    staged_b += [{"title": rng.choice(titles), "loc": "us"} for _ in range(250)]
    staged_b += [{"title": diverse_title(rng), "loc": "us"} for _ in range(500)]
    rng.shuffle(staged_b)
    return pool, [
        {"source": "src1", "staged": staged_a},
        {"source": "src2", "staged": staged_b},
    ]


def sc_giant(pool_n: int, seed: int):
    rng = random.Random(seed)
    pool = [{"title": chain_title(i), "country": "US"} for i in range(5000)]
    pool += diverse_specs(pool_n - 5000, rng)
    return pool, [{"source": "stage", "staged": [{"title": chain_title(2500), "loc": "us"}]}]


SCENARIOS = {
    "diverse-25k": lambda: sc_diverse(25000, 5301),
    "diverse-40k": lambda: sc_diverse(40000, 5302),
    "diverse-60k": lambda: sc_diverse(60000, 5303),
    "diverse-100k": lambda: sc_diverse(100000, 5304),
    "dominant-25k": lambda: sc_dominant(25000, 5311),
    "dominant-60k": lambda: sc_dominant(60000, 5312),
    "long-chain-25k": lambda: sc_long_chain(25000, 5321),
    "long-chain-40k": lambda: sc_long_chain(40000, 5322),
    "unknown-bridges-25k": lambda: sc_unknown_bridges(25000, 5331),
    "cross-source-40k": lambda: sc_cross_source(40000, 5341),
    "cluster-reconciliation-25k": lambda: sc_cluster_reconciliation(25000, 5351),
    "concurrent-25k": lambda: sc_concurrent(25000, 5361),
    "giant-component-25k": lambda: sc_giant(25000, 5371),
}
VALIDATION = ["diverse-25k", "dominant-60k", "long-chain-40k", "giant-component-25k"]


# ---------------------------------------------------------------------------
# DB helpers (patterns from tests/db/test_partitioned_dedup_db.py)
# ---------------------------------------------------------------------------


async def reset_db(factory) -> None:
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


async def make_sources(factory) -> dict:
    out = {}
    async with factory() as s:
        async with s.begin():
            for key in ("pool", "stage", "src1", "src2"):
                src = Source(platform_key=PLATFORM, tenant_key=f"b53-{key}",
                             display_name=COMPANY,
                             entry_url=f"https://jobs.fakeats.example/b53-{key}",
                             transport_class=TransportClass.API_JSON, connector=PLATFORM,
                             tenant_status=TenantStatus.VALIDATED, enabled=True)
                s.add(src)
                await s.flush()
                run = FetchRun(id=uuid4(), source_id=src.id, started_at=NOW, worker_id="bench")
                s.add(run)
                await s.flush()
                out[key] = (src.id, run.id)
    return out


async def load_pool(factory, sources: dict, specs: list[dict]) -> float:
    t0 = time.monotonic()
    job_rows, occ_rows = [], []
    cluster_members: dict[int, list] = {}
    for i, spec in enumerate(specs):
        jid = uuid4()
        sid = sources[spec.get("source", "pool")][0]
        title = spec["title"]
        job_rows.append({
            "id": jid, "origin_source_id": sid, "origin_external_id": f"pool-{i}",
            "title": title, "company": COMPANY, "company_normalized": COMPANY_NORM,
            "content_hash": f"h{i}".encode(), "city_raw": spec.get("city"),
            "country_code": spec.get("country"),
            "remote_status": spec.get("remote", RemoteStatus.UNKNOWN),
            "employment_type": spec.get("employment", EmploymentType.FULL_TIME),
            "status": JobStatus.OPEN, "first_seen_at": NOW + timedelta(seconds=i),
            "dedup_prefix": list(prefix_tokens(title)),
            "dedup_token_count": len(title_tokens(title)),
        })
        occ_rows.append({
            "id": uuid4(), "job_id": jid, "source_id": sid, "external_id": f"pool-{i}",
            "title_as_posted": title,
            "source_url": f"https://jobs.fakeats.example/acme/jobs/pool-{i}",
            "is_live": True, "last_seen_at": NOW,
        })
        if "cluster_group" in spec:
            cluster_members.setdefault(spec["cluster_group"], []).append(jid)
    async with factory() as s:
        async with s.begin():
            # Bulk-load speed only (load time is not measured):
            # drop the dedup GIN index, recreate it after insert.
            await s.execute(text("DROP INDEX IF EXISTS job_dedup_prefix_gin"))
            for start in range(0, len(job_rows), 5000):
                await s.execute(insert(Job), job_rows[start:start + 5000])
                await s.execute(insert(JobOccurrence), occ_rows[start:start + 5000])
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "CREATE INDEX job_dedup_prefix_gin ON public.job USING gin (dedup_prefix)"))
            # Forge pre-existing conflicting clusters (US+BR members).
            for _group, members in cluster_members.items():
                cid = uuid4()
                await s.execute(insert(JobCluster), [{
                    "id": cid, "canonical_job_id": members[0],
                    "dedup_version": DEDUP_VERSION,
                    "created_at": NOW, "updated_at": NOW,
                }])
                await s.execute(
                    update(Job).where(Job.id.in_(members)).values(
                        cluster_id=cid, is_canonical=False))
                await s.execute(
                    update(Job).where(Job.id == members[0]).values(is_canonical=True))
    async with factory() as s:
        async with s.begin():
            await s.execute(text("ANALYZE job"))
    return time.monotonic() - t0


def _posting(i: int, spec: dict) -> RawPosting:
    return RawPosting(
        external_id=f"new-{i}",
        title=spec["title"],
        source_url=f"https://jobs.fakeats.example/acme/jobs/new-{i}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/new-{i}/apply",),
        description_html="<p>Build things</p>",
        location_raw=LOC[spec.get("loc", "us")],
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw=COMPANY,
        employment_type_raw="Full-time",
        raw={"id": i},
    )


async def stage_generation(factory, sources: dict, gen_spec: dict) -> tuple:
    sid, rid = sources[gen_spec["source"]]
    staged = gen_spec["staged"]
    cap_env = os.environ.get("B53_STAGED_CAP")
    if cap_env:  # calibration runs only: truncate the staged board
        staged = staged[: int(cap_env)]
    async with factory() as s:
        async with s.begin():
            source = await s.get(Source, sid)
            run = await s.get(FetchRun, rid)
            gen = await create_generation(s, source=source, run=run, claim_token=None)
            gen_id = gen.id
            for start in range(0, len(staged), 250):
                chunk = staged[start:start + 250]
                last = start + 250 >= len(staged)
                await stage_postings(
                    s, generation=gen,
                    postings=[_posting(start + j, p) for j, p in enumerate(chunk)],
                    source=source, next_cursor=None if last else f"c{start}",
                    pagination_complete=last, total_expected=len(staged),
                )
    # Window order in persist_next_segment (partitioned): title, seq.
    ordered_titles = [p["title"] for p in sorted(staged, key=lambda p: p["title"])]
    return gen_id, ordered_titles


def rss_peak_kb() -> int:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def rss_current_mb() -> float:
    try:
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return 0.0


_CLK_TCK = os.sysconf("SC_CLK_TCK")


def _proc_cpu_s(pid: int) -> float:
    try:
        with open(f"/proc/{pid}/stat") as fh:
            parts = fh.read().rsplit(") ", 1)[-1].split()
        return (int(parts[11]) + int(parts[12])) / _CLK_TCK
    except (OSError, ValueError, IndexError):
        return 0.0


async def backend_cpu_s(factory) -> float:
    """Summed CPU seconds of this database's backends (excl. sampler)."""
    async with factory() as s:
        pids = (await s.execute(text(
            "SELECT pid FROM pg_stat_activity "
            "WHERE datname = current_database() AND pid <> pg_backend_pid()"))).scalars().all()
    return sum(_proc_cpu_s(int(p)) for p in pids)


def trim_memory() -> None:
    import ctypes
    import gc

    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except OSError:
        pass


async def run_generation(factory, gen_id, ordered_titles: list[str], label: str,
                         scenario: str, rows: list[dict], baseline_kb: int,
                         baseline_current_mb: float = 0.0,
                         max_inv: int = 400) -> dict:
    idx = 0
    inv = 0
    defer_streak = 0
    converged = False
    blocked = False
    t_start = time.monotonic()
    while inv < max_inv:
        inv += 1
        cpu0 = time.process_time()
        db0 = await backend_cpu_s(factory)
        t0 = time.monotonic()
        res = await persist_next_segment(
            factory, generation_id=gen_id, claim_token=None,
            deadline=time.monotonic() + 15.0, partitioned_dedup=True,
        )
        wall = time.monotonic() - t0
        cpu_s = (time.process_time() - cpu0) + (await backend_cpu_s(factory) - db0)
        stats = dict(res.dedup_stats or {})
        seg_titles = ordered_titles[idx:idx + res.segment_size] if res.segment_size else []
        seed_tokens = set()
        for t in seg_titles:
            seed_tokens.update(prefix_tokens(t))
        p_est = float(stats.get("est_pairs_used", 0.0)) or (
            partitioned_pairs_est(res.touched, res.n_eff, len(seed_tokens)) if res.segment_size else 0.0)
        row = {
            "scenario": scenario, "generation": label, "invocation": inv,
            "state": res.state, "detail": res.detail[:160],
            "duration_s": round(wall, 4), "duration_cpu_s": round(cpu_s, 4),
            "result_duration_s": round(res.duration_s, 4),
            "reserve_s": round(res.reserve_s, 4),
            "measured_reserve_ratio": round(wall / res.reserve_s, 4) if res.reserve_s > 0 else None,
            "S": res.segment_size, "T": res.touched, "est_fetched": res.n_eff,
            "n_pool": res.n_pool, "p_est": round(p_est, 1),
            "seed_tokens": len(seed_tokens),
            "rss_delta_mb": round((rss_peak_kb() - baseline_kb) / 1024.0, 2),
            "rss_current_delta_mb": round(rss_current_mb() - baseline_current_mb, 2),
            "load1": round(os.getloadavg()[0], 2),
            "dedup_stats": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in stats.items()},
            "fetched_touched_ratio": (
                round(stats["fetched_rows"] / max(1, res.touched), 3)
                if stats.get("fetched_rows") is not None else None
            ),
            "failure": bool(
                (res.reserve_s > 0 and wall > res.reserve_s)
                or wall > 15.0
                or (rss_peak_kb() - baseline_kb) / 1024.0 > 64.0
                or rss_current_mb() - baseline_current_mb > 64.0
            ),
        }
        rows.append(row)
        print(f"  [{scenario}/{label}#{inv}] {res.state} S={res.segment_size} "
              f"F={res.n_eff} wall={wall:.2f}s reserve={res.reserve_s:.2f} "
              f"fetched={stats.get('fetched_rows')} pairs={stats.get('pairs_scored')}",
              flush=True)
        if res.state in ("persisted", "finalized"):
            idx += res.segment_size
            defer_streak = 0
            if res.state == "finalized":
                converged = True
                break
        elif res.state == "blocked":
            blocked = True
            break
        elif res.state == "deferred":
            defer_streak += 1
            if defer_streak >= 3:
                break
        else:
            break
    return {
        "generation": label, "invocations": inv, "converged": converged,
        "blocked": blocked, "convergence_wall_s": round(time.monotonic() - t_start, 3),
        "staged_total": len(ordered_titles), "staged_persisted": idx,
    }


async def run_scenario(factory, name: str) -> dict:
    pool, gen_specs = SCENARIOS[name]()
    await reset_db(factory)
    sources = await make_sources(factory)
    load_s = await load_pool(factory, sources, pool)
    gens = []
    for gi, gspec in enumerate(gen_specs):
        gid, titles = await stage_generation(factory, sources, gspec)
        gens.append((gid, titles, f"gen{gi}-{gspec['source']}"))
    trim_memory()
    baseline_kb = rss_peak_kb()
    baseline_current_mb = rss_current_mb()
    rows: list[dict] = []
    gen_summaries = []
    if len(gens) == 1:
        gid, titles, label = gens[0]
        gen_summaries.append(await run_generation(
            factory, gid, titles, label, name, rows, baseline_kb, baseline_current_mb))
    else:
        # Interleaved segment calls across generations.
        states = {label: {"idx": 0, "inv": 0, "done": False, "converged": False,
                          "blocked": False, "defer": 0} for _g, _t, label in gens}
        t_start = time.monotonic()
        active = True
        while active:
            active = False
            for gid, titles, label in gens:
                st = states[label]
                if st["done"]:
                    continue
                active = True
                st["inv"] += 1
                cpu0 = time.process_time()
                db0 = await backend_cpu_s(factory)
                t0 = time.monotonic()
                res = await persist_next_segment(
                    factory, generation_id=gid, claim_token=None,
                    deadline=time.monotonic() + 15.0, partitioned_dedup=True)
                wall = time.monotonic() - t0
                cpu_s = (time.process_time() - cpu0) + (await backend_cpu_s(factory) - db0)
                stats = dict(res.dedup_stats or {})
                seg_titles = titles[st["idx"]:st["idx"] + res.segment_size] if res.segment_size else []
                seed_tokens = set()
                for t in seg_titles:
                    seed_tokens.update(prefix_tokens(t))
                p_est = float(stats.get("est_pairs_used", 0.0)) or (
            partitioned_pairs_est(res.touched, res.n_eff, len(seed_tokens)) if res.segment_size else 0.0)
                rows.append({
                    "scenario": name, "generation": label, "invocation": st["inv"],
                    "state": res.state, "detail": res.detail[:160],
                    "duration_s": round(wall, 4), "duration_cpu_s": round(cpu_s, 4),
            "result_duration_s": round(res.duration_s, 4),
                    "reserve_s": round(res.reserve_s, 4),
                    "measured_reserve_ratio": round(wall / res.reserve_s, 4) if res.reserve_s > 0 else None,
                    "S": res.segment_size, "T": res.touched, "est_fetched": res.n_eff,
                    "n_pool": res.n_pool, "p_est": round(p_est, 1),
                    "seed_tokens": len(seed_tokens),
                    "rss_delta_mb": round((rss_peak_kb() - baseline_kb) / 1024.0, 2),
                    "rss_current_delta_mb": round(rss_current_mb() - baseline_current_mb, 2),
                    "load1": round(os.getloadavg()[0], 2),
            "load1": round(os.getloadavg()[0], 2),
            "rss_current_delta_mb": round(rss_current_mb() - baseline_current_mb, 2),
            "load1": round(os.getloadavg()[0], 2),
                    "dedup_stats": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in stats.items()},
                    "fetched_touched_ratio": (
                        round(stats["fetched_rows"] / max(1, res.touched), 3)
                        if stats.get("fetched_rows") is not None else None),
                    "failure": bool((res.reserve_s > 0 and wall > res.reserve_s)
                                    or wall > 15.0
                                    or (rss_peak_kb() - baseline_kb) / 1024.0 > 64.0
                                    or rss_current_mb() - baseline_current_mb > 64.0),
                })
                if res.state in ("persisted", "finalized"):
                    st["idx"] += res.segment_size
                    st["defer"] = 0
                    if res.state == "finalized":
                        st["converged"] = True
                        st["done"] = True
                elif res.state == "blocked":
                    st["blocked"] = True
                    st["done"] = True
                elif res.state == "deferred":
                    st["defer"] += 1
                    if st["defer"] >= 3:
                        st["done"] = True
                else:
                    st["done"] = True
                if st["inv"] >= 400:
                    st["done"] = True
        wall_total = round(time.monotonic() - t_start, 3)
        for _gid, titles, label in gens:
            st = states[label]
            gen_summaries.append({
                "generation": label, "invocations": st["inv"],
                "converged": st["converged"], "blocked": st["blocked"],
                "convergence_wall_s": wall_total,
                "staged_total": len(titles), "staged_persisted": st["idx"],
            })
    seg = [r for r in rows if r["state"] in ("persisted", "finalized", "blocked")]
    summary = {
        "scenario": name, "pool_n": len(pool), "pool_load_s": round(load_s, 2),
        "generations": gen_summaries,
        "invocations": len(rows),
        "convergence_wall_s": round(sum(g["convergence_wall_s"] for g in gen_summaries), 3),
        "converged": all(g["converged"] for g in gen_summaries),
        "deferrals": sum(1 for r in rows if r["state"] == "deferred"),
        "blocks": sum(1 for r in rows if r["state"] == "blocked"),
        "max_duration_s": max((r["duration_s"] for r in rows), default=0.0),
        "max_duration_cpu_s": max((r.get("duration_cpu_s", 0.0) for r in rows), default=0.0),
        "max_measured_reserve_ratio": max(
            (r["measured_reserve_ratio"] or 0.0 for r in seg), default=0.0),
        "max_rss_delta_mb": max((r["rss_delta_mb"] for r in rows), default=0.0),
        "max_rss_current_delta_mb": max(
            (r.get("rss_current_delta_mb", 0.0) for r in rows), default=0.0),
        "max_fetched_rows": max(
            (r["dedup_stats"].get("fetched_rows", 0) for r in seg), default=0),
        "max_component_nodes": max(
            (r["dedup_stats"].get("max_component_nodes", 0) for r in seg), default=0),
        "failure_rows": sum(1 for r in rows if r["failure"]),
    }
    print(f"[{name}] pool={len(pool)} inv={summary['invocations']} "
          f"max_dur={summary['max_duration_s']}s max_ratio={summary['max_measured_reserve_ratio']} "
          f"defer={summary['deferrals']} blocks={summary['blocks']} "
          f"max_rss={summary['max_rss_delta_mb']}MB converged={summary['converged']}",
          flush=True)
    return {"summary": summary, "segments": rows}


# ---------------------------------------------------------------------------
# Fit
# ---------------------------------------------------------------------------


def ols(X: list[list[float]], y: list[float]) -> tuple[list[float], float]:
    import numpy as np

    Xm = np.array(X, dtype=float)
    ym = np.array(y, dtype=float)
    coef, _res, _rank, _sv = np.linalg.lstsq(Xm, ym, rcond=None)
    pred = Xm @ coef
    ss_res = float(((ym - pred) ** 2).sum())
    ss_tot = float(((ym - ym.mean()) ** 2).sum()) or 1.0
    return [float(c) for c in coef], 1.0 - ss_res / ss_tot


def fit(rows: list[dict]) -> dict:
    fit_rows = [r for r in rows if r["state"] in ("persisted", "finalized") and r["dedup_stats"]]
    out: dict = {"fit_rows": len(fit_rows)}
    loads = sorted(r.get("load1", 0.0) for r in fit_rows)
    if loads:
        out["load1_median"] = loads[len(loads) // 2]
        out["load1_max"] = loads[-1]
    low_load = [r for r in fit_rows if r.get("load1", 0.0) < 3.0]
    out["low_load_rows"] = len(low_load)
    if len(low_load) >= 40:
        # Durations under host contention (load >> 1.5 CPUs)
        # measure queueing, not segment work; fit on the
        # low-load subset and say so.
        fit_rows = low_load
        out["fit_basis"] = "low-load subset (load1 < 3.0)"
    else:
        out["fit_basis"] = "all rows (insufficient low-load rows)"
    if len(fit_rows) < 10:
        out["error"] = "too few fit rows"
        return out

    def feats(r, p_key):
        st = r["dedup_stats"]
        return [1.0, r["S"], r["T"], r["est_fetched"], p_key(r), st.get("nodes", 0)]

    y_dedup = [r["dedup_stats"].get("fetch_s", 0.0) + r["dedup_stats"].get("partition_s", 0.0)
               for r in fit_rows]
    # Fit on CPU time (bench + DB backend CPU): segment work
    # independent of host queueing under parallel-track load.
    # Wall durations and load1 are recorded per segment; the
    # reserve is a work bound, validated against wall at the
    # validation run's load.
    y_total = [r.get("duration_cpu_s", r["duration_s"]) for r in fit_rows]
    out["fit_duration_basis"] = "cpu_s (bench process + DB backend CPU)"
    X = [feats(r, lambda r: r["dedup_stats"].get("pairs_scored", 0)) for r in fit_rows]
    coef_d, r2_d = ols(X, y_dedup)
    coef_t, r2_t = ols(X, y_total)
    names = ["base", "per_segment", "per_touched", "per_fetched", "per_pair", "per_node"]
    out["dedup_phase_regression"] = {"coefficients": dict(zip(names, coef_d)), "r2": r2_d}
    out["total_duration_regression"] = {"coefficients": dict(zip(names, coef_t)), "r2": r2_t}

    # Pairs recalibration: log P = a + b log T + c log(F/seed).
    prows = [r for r in fit_rows if r["dedup_stats"].get("pairs_scored", 0) > 0
             and r["T"] > 0 and r["est_fetched"] > 0 and r["seed_tokens"] > 0]
    Xp = [[1.0, math.log(r["T"]), math.log(r["est_fetched"] / r["seed_tokens"])] for r in prows]
    yp = [math.log(r["dedup_stats"]["pairs_scored"]) for r in prows]
    (a, b, c), r2_p = ols(Xp, yp)
    out["pairs_model"] = {
        "form": "P = exp(a) * T^b * (F/seed_tokens)^c, capped at F*20",
        "a": a, "b_T": b, "c_F_per_seed": c, "r2_log": r2_p, "rows": len(prows),
        "old_form_ratio_median": None,
    }
    ratios_old = sorted(
        r["dedup_stats"]["pairs_scored"] / max(1e-9, r["p_est"]) for r in prows if r["p_est"] > 0)
    if ratios_old:
        out["pairs_model"]["old_form_ratio_median"] = ratios_old[len(ratios_old) // 2]
        out["pairs_model"]["old_form_ratio_max"] = ratios_old[-1]

    def p_new(r) -> float:
        # Admission prices the estimator simulation's own scored
        # pairs (est_pairs_used, recorded as p_est); the log-log
        # model above is retained as a diagnostic only.
        return float(r["p_est"])

    sim_ratios = sorted(
        r["dedup_stats"]["pairs_scored"] / r["p_est"]
        for r in fit_rows if r["p_est"] > 0 and r["dedup_stats"].get("pairs_scored", 0) > 0)
    if sim_ratios:
        out["pairs_model"]["sim_pairs_ratio_median"] = sim_ratios[len(sim_ratios) // 2]
        out["pairs_model"]["sim_pairs_ratio_max"] = sim_ratios[-1]
        out["pairs_model"]["sim_pairs_ratio_min"] = sim_ratios[0]

    # Reserve-form regression: duration ~ [1, S, T, F, P_new]; drop
    # negative terms iteratively (coefficients must stay >= 0).
    cols = [("base", lambda r: 1.0), ("per_segment", lambda r: float(r["S"])),
            ("per_touched", lambda r: float(r["T"])),
            ("per_fetched", lambda r: float(r["est_fetched"])),
            ("per_pair", p_new)]
    active = list(cols)
    while True:
        Xr = [[f(r) for _n, f in active] for r in fit_rows]
        coef_r, r2_r = ols(Xr, y_total)
        neg = [i for i, cv in enumerate(coef_r) if cv < 0 and active[i][0] != "base"]
        if not neg:
            break
        active = [c for i, c in enumerate(active) if i not in neg]
    fitted = {n: 0.0 for n, _f in cols}
    for (n, _f), cv in zip(active, coef_r):
        fitted[n] = max(0.0, cv)
    out["reserve_form_regression"] = {"coefficients": fitted, "r2": r2_r}

    # Safety multiplier: reserve = 1.25 * m * fitted_pred must
    # bound measured duration for >= 99% of fit rows.
    preds = [sum(fitted[n] * f(r) for n, f in cols) for r in fit_rows]
    ratios = sorted(y / max(1e-9, 1.25 * p) for y, p in zip(y_total, preds))
    k = math.ceil(0.99 * len(ratios)) - 1
    m = max(1.0, ratios[k])
    final = {n: v * m for n, v in fitted.items()}
    reserves = [1.25 * sum(final[n] * f(r) for n, f in cols) for r in fit_rows]
    covered = sum(1 for y, rv in zip(y_total, reserves) if rv >= y)
    worst = max(y / rv for y, rv in zip(y_total, reserves))
    out["reserve_coefficients"] = {
        "coefficients": final, "safety_multiplier_over_fit": m,
        "in_sample_coverage": covered / len(fit_rows),
        "worst_measured_reserve_ratio": worst,
        "formula": "1.25 * (base + per_segment*S + per_fetched*F + per_touched*T + per_pair*P_est)",
    }

    # Node-cap factor from fetched/est ratio distribution.
    def ratio(r):
        return r["dedup_stats"].get("fetched_rows", 0) / max(1, r["est_fetched"])

    stable_rows = [r for r in fit_rows]
    blocked_rows = [r for r in rows if r["state"] == "blocked" and r["dedup_stats"]]
    r_stable = sorted(ratio(r) for r in stable_rows)
    r_blocked = sorted(ratio(r) for r in blocked_rows)
    out["node_cap"] = {
        "ratio_max_persisted": r_stable[-1] if r_stable else None,
        "ratio_p99_persisted": r_stable[math.ceil(0.99 * len(r_stable)) - 1] if r_stable else None,
        "ratio_max_blocked_truncated": r_blocked[-1] if r_blocked else None,
        "factor": max(1.5, r_stable[-1]) if r_stable else 1.5,
        "note": "factor covers max fetched/est ratio over persisted segments; "
                "blocked rows are round-cap-truncated estimates the cap exists to catch",
    }
    return out


# ---------------------------------------------------------------------------


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["run", "validate", "spot"])
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="partition_reserve_results_b53.json")
    args = ap.parse_args()

    url = os.environ["JOBINDEX_DATABASE_URL"]
    engine = create_async_engine(
        url, pool_pre_ping=False,
        connect_args={"server_settings": {"max_parallel_workers_per_gather": "0"}})
    factory = async_sessionmaker(engine, expire_on_commit=False)

    if args.mode == "spot":
        names = [args.only] if args.only else ["diverse-25k"]
    elif args.mode == "validate":
        names = VALIDATION
    elif args.only:
        names = [n.strip() for n in args.only.split(",") if n.strip()]
    else:
        names = list(SCENARIOS)

    results = {}
    all_rows: list[dict] = []
    # Checkpoint/resume: a partial results file from an
    # interrupted run seeds completed scenarios.
    if os.path.exists(args.out):
        try:
            prev = json.load(open(args.out))
            if prev.get("mode") == args.mode:
                results = prev.get("scenarios", {})
                all_rows = prev.get("segments", [])
                print(f"resuming: {sorted(results)} already done", flush=True)
        except (ValueError, OSError):
            pass
    for name in names:
        if name in results:
            continue
        res = await run_scenario(factory, name)
        results[name] = res["summary"]
        all_rows.extend(res["segments"])
        with open(args.out, "w") as fh:
            json.dump({"bench": "partition_reserve_bench_b53", "mode": args.mode,
                       "scenarios": results, "segments": all_rows,
                       "partial": True}, fh, indent=1, default=str)
    await engine.dispose()

    doc: dict = {
        "bench": "partition_reserve_bench_b53",
        "mode": args.mode,
        "scenarios": results,
        "segments": all_rows,
    }
    if args.mode == "run":
        doc["fit"] = fit(all_rows)
    if args.mode == "validate":
        verdicts = {}
        for name in names:
            srows = [r for r in all_rows if r["scenario"] == name]
            fails = [r for r in srows if r["failure"]]
            verdicts[name] = {
                "verdict": "PASS" if not fails else "FAIL",
                "failure_rows": [
                    {"invocation": r["invocation"], "state": r["state"],
                     "duration_s": r["duration_s"], "reserve_s": r["reserve_s"],
                     "rss_delta_mb": r["rss_delta_mb"], "detail": r["detail"]}
                    for r in fails
                ],
                "max_duration_s": max((r["duration_s"] for r in srows), default=0.0),
                "max_measured_reserve_ratio": max(
                    (r["measured_reserve_ratio"] or 0.0 for r in srows), default=0.0),
                "max_rss_delta_mb": max((r["rss_delta_mb"] for r in srows), default=0.0),
                "max_rss_current_delta_mb": max(
                    (r.get("rss_current_delta_mb", 0.0) for r in srows), default=0.0),
            }
        doc["verdicts"] = verdicts
    with open(args.out, "w") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print(f"wrote {args.out}: {len(all_rows)} segment rows", flush=True)
    if args.mode == "run" and "fit" in doc:
        print(json.dumps(doc["fit"], indent=1, default=str), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
