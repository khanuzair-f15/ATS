"""Gate 3 Step 3 dedup profiling (JI-PROMPT-2026-12-08-01 Decision 3).

Bounded profiling on disposable PG16 (127.0.0.1:55443). No product code
changes: all experiments are harness monkeypatches / disposable-DB DDL,
rolled back or dropped. PERF-2026-12-08-01 stays suspected until profile
+ plan evidence agree.

Phases (env PROF_PHASES, comma list):
  profile   clean per-size DBs: build board (dedup stubbed), cProfile +
            counter-instrumented _assign_dedup reps, materialization
            probes, EXPLAIN candidate query, index experiment
  mixed     Step 1 bridge: 1500+5000+10000 boards in ONE db (pool > B)
  variants  optimization experiments V1..V4 unit costs per size
  accuracy  labelled synthetic duplicate set: recall/false-merge/canonical
  paginated paginated-10000 ex-dedup, segments 1-20 (leftover 15-20)
  full1500  full real initial + identical at 1500 (leftover validation)
"""

from __future__ import annotations

import asyncio
import cProfile
import io
import json
import os
import pstats
import random
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).parent))
import prof_bench as g  # noqa: E402

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: E402

from jobindex import dedup as dedup_mod  # noqa: E402
from jobindex.db import ingestion  # noqa: E402
from jobindex.db.models import Job, JobCluster, JobOccurrence, JobStatus  # noqa: E402
from jobindex.normalize import NormalizedPosting  # noqa: E402

OUT = g.OUT_DIR / "profiling_results.json"
results: list = []
dropped: dict = {}
START = datetime.now(UTC).isoformat()


def loadavg() -> list:
    return [round(x, 2) for x in os.getloadavg()]


def flush() -> None:
    OUT.write_text(json.dumps(
        {"meta": {"started_at": START, "method": "dedup profiling Step 3",
                  "env_label": "local-disposable PG16.16 @55443 (M29: hosted NOT measured)",
                  "load_at_start": loadavg()},
         "results": results, "databases_dropped": dropped}, indent=2))


g.FLUSH = flush


async def _noop_dedup(session, touched):  # noqa: ANN001
    g.REC.dedup_span = (perf_counter(), perf_counter())
    return None


# ---------------------------------------------------------------- counters
class Counters:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.calls: dict[str, int] = {}
        self.time_s: dict[str, float] = {}
        self.dup_true = 0
        self.dup_calls = 0

    def wrap(self, name, fn):  # noqa: ANN001
        def inner(*a, **kw):  # noqa: ANN002, ANN003
            t0 = perf_counter()
            r = fn(*a, **kw)
            self.calls[name] = self.calls.get(name, 0) + 1
            self.time_s[name] = self.time_s.get(name, 0.0) + (perf_counter() - t0)
            if name == "is_duplicate":
                self.dup_calls += 1
                if r:
                    self.dup_true += 1
            return r
        return inner


CNT = Counters()
_ORIG = {}


def install_counters() -> None:
    _ORIG["job_normalized"] = ingestion._job_normalized
    _ORIG["blocking_key"] = ingestion.blocking_key
    _ORIG["is_duplicate"] = ingestion.is_duplicate
    _ORIG["title_tokens"] = dedup_mod._title_tokens
    ingestion._job_normalized = CNT.wrap("_job_normalized", _ORIG["job_normalized"])
    ingestion.blocking_key = CNT.wrap("blocking_key", _ORIG["blocking_key"])
    ingestion.is_duplicate = CNT.wrap("is_duplicate", _ORIG["is_duplicate"])
    dedup_mod._title_tokens = CNT.wrap("_title_tokens", _ORIG["title_tokens"])


def remove_counters() -> None:
    ingestion._job_normalized = _ORIG["job_normalized"]
    ingestion.blocking_key = _ORIG["blocking_key"]
    ingestion.is_duplicate = _ORIG["is_duplicate"]
    dedup_mod._title_tokens = _ORIG["title_tokens"]


# ------------------------------------------------------------------ boards
async def build_board(sessions, n: int, *, real_dedup: bool = False) -> str:  # noqa: ANN001
    board = g.gen_board(n, "standard", g.SEED + n)
    sid = await g.make_source(sessions, f"syntheticco-prof-{n}-{uuid4().hex[:6]}")
    if not real_dedup:
        ingestion._assign_dedup = _noop_dedup  # type: ignore[misc]
    try:
        r, ph = await g.run_once(sessions, sid, board)
    finally:
        ingestion._assign_dedup = g._timed_dedup  # type: ignore[misc]
    print(f"[build B={n} real_dedup={real_dedup}] total={ph['total_s']} new={r.jobs_new}", flush=True)
    return sid


async def touched_sample(sessions, sid, rep: int, sample: int = 100):  # noqa: ANN001
    async with sessions() as session:
        return list(await session.scalars(
            select(Job).where(Job.origin_source_id == sid, Job.status != JobStatus.CLOSED)
            .order_by(Job.origin_external_id).offset(rep * sample).limit(sample)))


async def profile_rep(sessions, sid, n: int, rep: int, sample: int = 100, label: str = "") -> dict:  # noqa: ANN001
    jobs = await touched_sample(sessions, sid, rep, sample)
    load0 = loadavg()
    async with sessions() as session:
        # re-fetch inside this session so identity map matches production path
        ids = [j.id for j in jobs]
        jobs = list(await session.scalars(select(Job).where(Job.id.in_(ids))))
        CNT.reset()
        g.REC.reset()
        install_counters()
        pr = cProfile.Profile()
        t0 = perf_counter()
        pr.enable()
        try:
            await ingestion._assign_dedup(session, jobs)
        finally:
            pr.disable()
            remove_counters()
        t1 = perf_counter()
        await session.rollback()
    load1 = loadavg()
    cand_s = sum(e - s for s, e, sql in g.REC.stmts if g.RE_DEDUP_CAND.search(sql))
    stmt_s = sum(e - s for s, e, _ in g.REC.stmts)
    buf = io.StringIO()
    pstats.Stats(pr, stream=buf).sort_stats("cumulative").print_stats(28)
    top = buf.getvalue()
    (g.OUT_DIR / f"cprofile_B{n}_rep{rep}{label}.txt").write_text(top)
    # extract key function rows
    keys = {}
    for line in top.splitlines():
        for k in ("_assign_dedup", "_job_normalized", "blocking_key", "is_duplicate",
                  "_title_tokens", "_title_similarity", "title_fingerprint", "choose_canonical"):
            if k in line and k not in keys:
                parts = line.split()
                keys[k] = {"ncalls": parts[0], "tottime": parts[1], "cumtime": parts[3]}
    row = {
        "rep": rep, "touched": len(jobs), "board_label": n, "label": label,
        "dedup_total_s": round(t1 - t0, 4),
        "per_touched_job_s": round((t1 - t0) / max(1, len(jobs)), 6),
        "candidate_stmt_s": round(cand_s, 4), "stmt_s": round(stmt_s, 4),
        "python_s": round(max(0.0, (t1 - t0) - stmt_s), 4),
        "stmt_count": len(g.REC.stmts),
        "counters_calls": dict(CNT.calls),
        "counters_time_s": {k: round(v, 4) for k, v in CNT.time_s.items()},
        "is_duplicate_calls": CNT.dup_calls, "matches_found": CNT.dup_true,
        "match_rate": round(CNT.dup_true / max(1, len(jobs)), 4),
        "candidates_scored_per_touched": round(CNT.dup_calls / max(1, len(jobs)), 2),
        "cprofile_key_functions": keys,
        "load_before": load0, "load_after": load1,
    }
    print(f"[profile B={n} rep{rep}{label}] per-job={row['per_touched_job_s']}s "
          f"stmt={stmt_s:.2f} py={row['python_s']:.2f} matches={CNT.dup_true}/{len(jobs)} "
          f"scored/job={row['candidates_scored_per_touched']} load={load0}->{load1}", flush=True)
    return row


async def materialization_probe(sessions, sid, n: int) -> dict:  # noqa: ANN001
    """Time candidate fetch: full ORM entity vs column-light select."""
    out = {}
    async with sessions() as session:
        job = await session.scalar(select(Job).where(Job.origin_source_id == sid).limit(1))
        comp = job.company_normalized
        for mode in ("full_entity", "column_light"):
            times, stmt_times, counts = [], [], []
            for _ in range(3):
                g.REC.reset()
                t0 = perf_counter()
                if mode == "full_entity":
                    rows = list(await session.scalars(select(Job).where(
                        Job.company_normalized == comp, Job.id != job.id,
                        Job.status != JobStatus.CLOSED)))
                    counts.append(len(rows))
                else:
                    rows = list(await session.execute(select(
                        Job.id, Job.title, Job.company_normalized, Job.city_raw,
                        Job.region_raw, Job.country_code, Job.location_raw,
                        Job.remote_status, Job.employment_type, Job.cluster_id,
                        Job.status, Job.first_seen_at, Job.description_hash,
                    ).where(Job.company_normalized == comp, Job.id != job.id,
                            Job.status != JobStatus.CLOSED)))
                    counts.append(len(rows))
                t1 = perf_counter()
                times.append(round(t1 - t0, 4))
                stmt_times.append(round(sum(e - s for s, e, _ in g.REC.stmts), 4))
                session.expunge_all()
            out[mode] = {"wall_s": times, "stmt_s": stmt_times, "rows": counts,
                         "materialization_est_s": [round(w - s, 4) for w, s in zip(times, stmt_times)]}
    print(f"[materialize B={n}] full={out['full_entity']['wall_s']} light={out['column_light']['wall_s']} rows={out['full_entity']['rows']}", flush=True)
    return out


CAND_SQL = ("SELECT * FROM job WHERE company_normalized = 'syntheticco' "
            "AND status <> 'closed' AND id <> '00000000-0000-0000-0000-000000000001'::uuid")


async def explain_candidate(sessions, tag: str) -> str:  # noqa: ANN001
    async with sessions() as session:
        rows = (await session.execute(text(f"EXPLAIN (ANALYZE, BUFFERS) {CAND_SQL}"))).scalars().all()
        plan = "\n".join(str(r) for r in rows)
        await session.rollback()
    (g.OUT_DIR / f"explain_candidates_{tag}.txt").write_text(plan)
    return plan


async def index_inventory(sessions) -> list:  # noqa: ANN001
    async with sessions() as session:
        rows = (await session.execute(text(
            "SELECT indexname, indexdef FROM pg_indexes WHERE tablename='job' ORDER BY indexname"))).all()
    return [{"index": r[0], "def": r[1]} for r in rows]


async def index_experiment(sessions, n: int) -> dict:  # noqa: ANN001
    """Reversible: create candidate index, re-plan + re-time, drop."""
    out = {"indexes_before": await index_inventory(sessions)}
    out["plan_before"] = await explain_candidate(sessions, f"B{n}_before")
    async with sessions.begin() as session:
        await session.execute(text(
            "CREATE INDEX prof_cand_idx ON job (company_normalized, status) "
            "WHERE status <> 'closed'"))
        await session.execute(text("ANALYZE job"))
    out["plan_after_btree"] = await explain_candidate(sessions, f"B{n}_btree")
    async with sessions.begin() as session:
        await session.execute(text("DROP INDEX prof_cand_idx"))
        await session.execute(text(
            "CREATE INDEX prof_cand_cov_idx ON job (company_normalized, status) "
            "INCLUDE (title, city_raw, country_code, employment_type, remote_status, cluster_id) "
            "WHERE status <> 'closed'"))
        await session.execute(text("ANALYZE job"))
    out["plan_after_covering"] = await explain_candidate(sessions, f"B{n}_covering")
    async with sessions.begin() as session:
        await session.execute(text("DROP INDEX prof_cand_cov_idx"))
    out["indexes_after_drop"] = await index_inventory(sessions)
    print(f"[index B={n}] done", flush=True)
    return out


SIZES = [int(x) for x in os.environ.get("PROF_SIZES", "1500,5000,10000").split(",")]


async def phase_profile() -> None:
    for n in SIZES:
        name, engine = await g.fresh_db(f"prof{n}")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            sid = await build_board(sessions, n)
            reps = [await profile_rep(sessions, sid, n, rep) for rep in range(3)]
            med = statistics.median(r["per_touched_job_s"] for r in reps)
            results.append({"scenario": f"profile/clean-B{n}", "postings": n, "reps": reps,
                            "median_per_touched_job_s": round(med, 6),
                            "modelled_full_refresh_dedup_s": round(n * med, 2),
                            "load": loadavg()})
            flush()
            results.append({"scenario": f"materialization/B{n}",
                            **await materialization_probe(sessions, sid, n)})
            flush()
            results.append({"scenario": f"index-experiment/B{n}",
                            **await index_experiment(sessions, n)})
            flush()
        finally:
            await engine.dispose()
            dropped[name] = await g.drop_db(name)
            flush()


async def phase_mixed() -> None:
    """Step 1 bridge: three boards, one DB, one company (pool > label)."""
    name, engine = await g.fresh_db("profmixed")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        sids = {}
        for n in (1500, 5000, 10000):
            sids[n] = await build_board(sessions, n)
            reps = [await profile_rep(sessions, sids[n], n, rep, label="-mixed") for rep in range(2)]
            pool = sum(x for x in (1500, 5000, 10000) if x <= n)
            results.append({"scenario": f"profile/mixed-B{n}", "postings": n,
                            "candidate_pool_at_measure": pool, "reps": reps,
                            "median_per_touched_job_s": round(
                                statistics.median(r["per_touched_job_s"] for r in reps), 6)})
            flush()
    finally:
        await engine.dispose()
        dropped[name] = await g.drop_db(name)
        flush()


# ------------------------------------------------------------- variants
def _tokens_cached(cache: dict, job_id, title: str):  # noqa: ANN001
    t = cache.get(job_id)
    if t is None:
        t = dedup_mod._title_tokens(title)
        cache[job_id] = t
    return t


async def dedup_variant(session, touched, variant: str, cap: int | None = None) -> dict:  # noqa: ANN001
    """Harness re-implementation of _assign_dedup loop with one change each.

    Cluster-write tail copied from ingestion._assign_dedup semantics.
    Returns counters (scored, matches).
    """
    if not touched:
        return {"scored": 0, "matches": 0}
    await session.flush()
    stats = {"scored": 0, "matches": 0, "prefilter_skips": 0}
    tok_cache: dict = {}
    norm_cache: dict = {}
    for job in touched:
        if job.status is JobStatus.CLOSED:
            continue
        job_n = _ORIG.get("job_normalized", ingestion._job_normalized)(job)
        job_tok = _tokens_cached(tok_cache, job.id, job.title)
        if variant in ("V2", "V3"):
            rows = list(await session.execute(select(
                Job.id, Job.title, Job.company, Job.company_normalized, Job.city_raw,
                Job.region_raw, Job.country_code, Job.location_raw, Job.remote_status,
                Job.employment_type, Job.salary_min, Job.salary_max, Job.salary_currency,
                Job.salary_period, Job.salary_is_estimated, Job.posted_at, Job.cluster_id,
            ).where(Job.company_normalized == job.company_normalized, Job.id != job.id,
                    Job.status != JobStatus.CLOSED)))
            cands = [(r.id, r.title, NormalizedPosting(
                title=r.title, company=r.company, company_normalized=r.company_normalized,
                city_raw=r.city_raw, region_raw=r.region_raw, country_code=r.country_code,
                location_raw=r.location_raw, remote_status=r.remote_status,
                employment_type=r.employment_type, salary_min=r.salary_min,
                salary_max=r.salary_max, salary_currency=r.salary_currency,
                salary_period=r.salary_period, salary_is_estimated=r.salary_is_estimated,
                posted_at=r.posted_at, description_text="")) for r in rows]
        else:
            entities = list(await session.scalars(select(Job).where(
                Job.company_normalized == job.company_normalized, Job.id != job.id,
                Job.status != JobStatus.CLOSED)))
            cands = []
            for e in entities:
                cn = norm_cache.get(e.id)
                if cn is None:
                    cn = _ORIG.get("job_normalized", ingestion._job_normalized)(e)
                    norm_cache[e.id] = cn
                cands.append((e.id, e.title, cn))
        if variant == "V3":
            # token inverted index: only candidates sharing >= ceil(0.85*max) tokens can pass
            inv: dict[str, list[int]] = {}
            cand_toks = []
            for i, (cid, title, _cn) in enumerate(cands):
                ct = _tokens_cached(tok_cache, cid, title)
                cand_toks.append(ct)
                for t in ct:
                    inv.setdefault(t, []).append(i)
            overlap: dict[int, int] = {}
            for t in job_tok:
                for i in inv.get(t, ()):
                    overlap[i] = overlap.get(i, 0) + 1
            order = [i for i, ov in overlap.items()
                     if ov >= 0.85 * max(len(job_tok), len(cand_toks[i])) - 1e-9]
            order.sort()
            stats["prefilter_skips"] += len(cands) - len(order)
            scan = [(cands[i][0], cands[i][2]) for i in order]
        elif variant == "V4":
            scan = [(cid, cn) for cid, _t, cn in cands[:cap]]
        else:
            scan = []
            for cid, title, cn in cands:
                ct = _tokens_cached(tok_cache, cid, title)
                union = len(job_tok | ct)
                if union == 0 or len(job_tok & ct) / union < 0.85:
                    stats["prefilter_skips"] += 1
                    continue
                scan.append((cid, cn))
        match_id = None
        for cid, cn in scan:
            stats["scored"] += 1
            if dedup_mod.is_duplicate(job_n, cn):
                match_id = cid
                break
        if match_id is None:
            continue
        stats["matches"] += 1
        match = await session.get(Job, match_id)
        await _cluster_write(session, job, match)
    return stats


async def _cluster_write(session, job, match) -> None:  # noqa: ANN001
    """Cluster assignment tail, semantics copied from _assign_dedup."""
    from jobindex.dedup import CanonicalCandidate, choose_canonical
    cluster_id = match.cluster_id or job.cluster_id
    if cluster_id is None:
        members = [job, match]
    else:
        members = list(await session.scalars(select(Job).where(
            (Job.cluster_id == cluster_id) | (Job.id.in_([job.id, match.id])))))
    live_ids = set(await session.scalars(select(JobOccurrence.job_id).where(
        JobOccurrence.job_id.in_([m.id for m in members]),
        JobOccurrence.is_live.is_(True))))
    cand_objs = [CanonicalCandidate(
        id=m.id, is_live=m.id in live_ids, first_seen_at=m.first_seen_at,
        description_text="x" if m.description_hash else "") for m in members]
    canonical = members[choose_canonical(cand_objs)]
    if cluster_id is None:
        cluster = JobCluster(id=uuid4(), canonical_job_id=canonical.id,
                             dedup_version=ingestion.DEDUP_VERSION)
        session.add(cluster)
        await session.flush()
        cluster_id = cluster.id
    for member in members:
        member.cluster_id = cluster_id
        member.is_canonical = False
        member.merged_into_job_id = canonical.id if member.id != canonical.id else None
    await session.flush()
    canonical.is_canonical = True
    canonical.merged_into_job_id = None
    cluster_row = await session.get(JobCluster, cluster_id)
    if cluster_row is not None:
        cluster_row.canonical_job_id = canonical.id


async def variant_rep(sessions, sid, n: int, variant: str, rep: int, cap=None) -> dict:  # noqa: ANN001
    jobs = await touched_sample(sessions, sid, rep)
    load0 = loadavg()
    async with sessions() as session:
        ids = [j.id for j in jobs]
        jobs = list(await session.scalars(select(Job).where(Job.id.in_(ids))))
        g.REC.reset()
        t0 = perf_counter()
        if variant == "V0":
            await ingestion._assign_dedup(session, jobs)
            stats = {"scored": None, "matches": None}
        else:
            stats = await dedup_variant(session, jobs, variant, cap)
        t1 = perf_counter()
        await session.rollback()
    row = {"variant": variant, "cap": cap, "rep": rep, "touched": len(jobs),
           "total_s": round(t1 - t0, 4),
           "per_touched_job_s": round((t1 - t0) / max(1, len(jobs)), 6),
           "stmt_s": round(sum(e - s for s, e, _ in g.REC.stmts), 4),
           "stmt_count": len(g.REC.stmts), **stats,
           "load_before": load0, "load_after": loadavg()}
    print(f"[variant {variant} B={n} rep{rep}] per-job={row['per_touched_job_s']}s stats={stats}", flush=True)
    return row


async def phase_variants() -> None:
    for n in SIZES:
        name, engine = await g.fresh_db(f"profvar{n}")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            sid = await build_board(sessions, n)
            for variant, cap in (("V0", None), ("V1", None), ("V2", None), ("V3", None), ("V4", 50)):
                reps = [await variant_rep(sessions, sid, n, variant, rep, cap) for rep in range(2)]
                results.append({"scenario": f"variant/{variant}/B{n}", "postings": n, "reps": reps,
                                "median_per_touched_job_s": round(
                                    statistics.median(r["per_touched_job_s"] for r in reps), 6)})
                flush()
        finally:
            await engine.dispose()
            dropped[name] = await g.drop_db(name)
            flush()


# ------------------------------------------------------------- accuracy
def labelled_board(rng: random.Random, n_base: int = 400):
    """Postings with planted duplicate clusters + hard negatives.

    Returns (postings, truth_pairs) where truth_pairs are external-id
    pairs that SHOULD merge under contract C-3 semantics.
    """
    from jobindex.connectors.base import RawPosting
    postings = []
    truth: set[frozenset] = set()

    _seq = [3_000_000]
    _idmap: dict[str, str] = {}

    def mk(ext, title, city="Austin, TX", country="US", etype="Full-time", remote="Hybrid"):
        _seq[0] += 1
        num = str(_seq[0])
        _idmap[ext] = num
        return RawPosting(
            external_id=num, title=title,
            source_url=f"https://job-boards.greenhouse.io/labelco/jobs/{num}",
            apply_urls=(f"https://job-boards.greenhouse.io/labelco/jobs/{num}#app",),
            description_html="<p>labelled synthetic description text for dedup accuracy</p>" * 12,
            location_raw=city, company_raw="LabelCo",
            employment_type_raw=etype, remote_raw=remote)

    roles = ["Software Engineer", "Data Scientist", "Product Manager", "DevOps Engineer",
             "QA Engineer", "Data Engineer", "Security Engineer", "Mobile Engineer"]
    teams = ["Core", "Growth", "Data", "Mobile", "Infra", "Search", "Payments", "AI"]
    i = 0
    # true clusters: exact + near variants (Jaccard >= 0.85)
    for c in range(120):
        role, team = roles[c % len(roles)], teams[(c // len(roles)) % len(teams)]
        base = f"Senior {role} {team} {c}"
        ids = [f"c{c}-a", f"c{c}-b", f"c{c}-c"]
        postings.append(mk(ids[0], base))
        postings.append(mk(ids[1], base))  # exact cross-source dup
        postings.append(mk(ids[2], f"{role} {team} Senior {c}"))  # token reorder
        for x in ids:
            for y in ids:
                if x < y:
                    truth.add(frozenset((x, y)))
    # hard negatives: same title, conflicting city / country / type / remote-onsite
    for c in range(60):
        role, team = roles[c % len(roles)], teams[c % len(teams)]
        t = f"Staff {role} {team} N{c}"
        postings.append(mk(f"n{c}-a", t, city="Austin, TX"))
        postings.append(mk(f"n{c}-b", t, city="Denver, CO"))  # city conflict -> no merge
        postings.append(mk(f"n{c}-c", t, city="London, UK", country="GB"))  # country conflict
    # below-threshold title variants (Jaccard < 0.85) -> no merge
    for c in range(60):
        postings.append(mk(f"b{c}-a", f"Principal Platform Engineer Backend Systems {c}"))
        postings.append(mk(f"b{c}-b", f"Principal Platform Engineer Frontend {c}"))
    # fillers: unique titles
    for c in range(n_base):
        postings.append(mk(f"f{c}", f"Unique Role Number {c} Specialist"))
    rng.shuffle(postings)
    truth = {frozenset((_idmap[a], _idmap[b])) for pair in truth for a, b in [tuple(pair)]}
    return postings, truth


async def accuracy_run(variant: str, cap=None) -> dict:
    rng = random.Random(20261208)
    postings, truth = labelled_board(rng)
    name, engine = await g.fresh_db(f"profacc{variant}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        sid = await g.make_source(sessions, f"labelco-{variant}-{uuid4().hex[:6]}")
        # production-faithful: variant active during real ingest
        if variant == "V0":
            ingestion._assign_dedup = g._timed_dedup  # type: ignore[misc]
        else:
            async def _variant_dedup(session, touched, _v=variant, _c=cap):  # noqa: ANN001
                await dedup_variant(session, touched, _v, _c)
            ingestion._assign_dedup = _variant_dedup  # type: ignore[misc]
        commit_error = None
        t0 = perf_counter()
        # ingest without commit: read cluster state in-transaction, then
        # attempt commit separately (deferred canonical trigger may abort;
        # that outcome is recorded as a product-path finding, not hidden)
        from jobindex.connectors.base import Tenant
        from jobindex.db.ingestion import ingest_listing
        from jobindex.db.models import Source
        async with sessions() as session:
            source = await session.get(Source, sid)
            connector = g.FakeConnector(postings)
            await ingest_listing(session, source=source, connector=connector, detail_budget=0)
            await session.flush()
            jobs = list(await session.scalars(select(Job).where(Job.origin_source_id == sid)))
            ext = {j.id: j.origin_external_id for j in jobs}
            snapshot = [(j.id, j.cluster_id, j.is_canonical, j.merged_into_job_id) for j in jobs]
            try:
                await session.commit()
            except Exception as exc:  # noqa: BLE001 - record integrity failure mode
                commit_error = f"{type(exc).__name__}: {str(exc)[:300]}"
                await session.rollback()
        ingestion._assign_dedup = g._timed_dedup  # type: ignore[misc]
        elapsed = perf_counter() - t0
        # rebuild job views from snapshot for scoring
        class _J:  # noqa: D401 - minimal view
            pass
        jobs = []
        for jid, cid, canon, merged in snapshot:
            o = _J()
            o.id, o.cluster_id, o.is_canonical, o.merged_into_job_id = jid, cid, canon, merged
            jobs.append(o)
        if True:
            by_cluster: dict = {}
            for j in jobs:
                if j.cluster_id:
                    by_cluster.setdefault(j.cluster_id, []).append(j)
            pred_pairs: set[frozenset] = set()
            for members in by_cluster.values():
                ids = [ext[m.id] for m in members]
                for x in ids:
                    for y in ids:
                        if x < y:
                            pred_pairs.add(frozenset((x, y)))
            # canonical integrity
            violations = []
            for cid, members in by_cluster.items():
                canon = [m for m in members if m.is_canonical]
                if len(canon) != 1:
                    violations.append(f"cluster {cid}: {len(canon)} canonicals")
                    continue
                c0 = canon[0]
                if c0.merged_into_job_id is not None:
                    violations.append(f"cluster {cid}: canonical merged_into set")
                for m in members:
                    if m.id != c0.id and m.merged_into_job_id != c0.id:
                        violations.append(f"cluster {cid}: member merged_into wrong")
            tp = len(pred_pairs & truth)
            fp = len(pred_pairs - truth)
            fn = len(truth - pred_pairs)
            row = {"variant": variant, "cap": cap, "postings": len(postings),
                   "truth_pairs": len(truth), "pred_pairs": len(pred_pairs),
                   "tp": tp, "fp_false_merges": fp, "fn_missed": fn,
                   "recall": round(tp / max(1, len(truth)), 4),
                   "precision": round(tp / max(1, len(pred_pairs)), 4),
                   "clusters": len(by_cluster), "canonical_violations": violations[:10],
                   "canonical_violation_count": len(violations),
                   "jobs_after": len(jobs), "dedup_elapsed_s": round(elapsed, 3),
                   "ingest_commit_error": commit_error,
                   "load": loadavg()}
        print(f"[accuracy {variant}] recall={row['recall']} fp={fp} fn={fn} viol={len(violations)}", flush=True)
        return row
    finally:
        await engine.dispose()
        dropped[name] = await g.drop_db(name)
        flush()


async def phase_accuracy() -> None:
    for variant, cap in (("V0", None), ("V1", None), ("V2", None), ("V3", None), ("V4", 50), ("V4", 10)):
        results.append({"scenario": f"accuracy/{variant}", **await accuracy_run(variant, cap)})
        flush()


# ------------------------------------------------------------- leftovers
async def phase_paginated() -> None:
    name, engine = await g.fresh_db("profpage")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        n = 10000
        board = g.gen_board(n, "standard", g.SEED + n)
        sid = await g.make_source(sessions, f"syntheticco-profpage-{uuid4().hex[:6]}")
        ingestion._assign_dedup = _noop_dedup  # type: ignore[misc]
        seg_rows = []
        try:
            cursor, seen, seg = None, (), 0
            while True:
                seg += 1
                r, ph = await g.run_once(sessions, sid, board, page_size=g.PAGE_SIZE,
                                         max_pages=1, start_cursor=cursor, seen=seen)
                c = await g.board_counts(sessions, sid)
                row = g.result_row(f"prof-paginated-10000/segment-{seg}", n, ph, r, c,
                                   "warm" if seg > 1 else "cold")
                row["segment"] = seg
                row["is_final"] = bool(r.listing_complete)
                row["dedup"] = "excluded (harness stub)"
                row["load"] = loadavg()
                seg_rows.append(row)
                results.append(row)
                flush()
                print(f"[paginated] seg {seg} total={ph['total_s']} complete={r.listing_complete} load={loadavg()}", flush=True)
                if r.listing_complete or r.next_cursor is None:
                    break
                cursor, seen = r.next_cursor, tuple(r.seen_external_ids)
        finally:
            ingestion._assign_dedup = g._timed_dedup  # type: ignore[misc]
        results.append({"scenario": "prof-paginated-10000/summary", "postings": n,
                        "segments": len(seg_rows),
                        "segments_15_20": [s for s in seg_rows if s["segment"] >= 15],
                        "max_segment_total_s": max(s["total_s"] for s in seg_rows),
                        "final_segment_total_s": seg_rows[-1]["total_s"],
                        "final_segment_closure_s": seg_rows[-1]["closure_s"]})
        flush()
    finally:
        await engine.dispose()
        dropped[name] = await g.drop_db(name)
        flush()


async def phase_full1500() -> None:
    name, engine = await g.fresh_db("proffull")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        n = 1500
        board = g.gen_board(n, "standard", g.SEED + n)
        sid = await g.make_source(sessions, f"syntheticco-proffull-{uuid4().hex[:6]}")
        for label in ("initial", "identical"):
            load0 = loadavg()
            # ingest in-transaction: phases measured pre-commit; commit
            # outcome recorded separately (canonical trigger may abort)
            from jobindex.db.ingestion import ingest_listing
            from jobindex.db.models import Source
            commit_error = None
            async with sessions() as session:
                source = await session.get(Source, sid)
                connector = g.FakeConnector(board)
                g.REC.reset()
                r = await ingest_listing(session, source=source, connector=connector,
                                         detail_budget=0)
                t_end = perf_counter()
                await session.flush()
                c = await g.board_counts(sessions, sid)
                try:
                    await session.commit()
                    t_commit = perf_counter()
                except Exception as exc:  # noqa: BLE001
                    commit_error = f"{type(exc).__name__}: {str(exc)[:300]}"
                    await session.rollback()
                    t_commit = perf_counter()
            ph = g.phases(t_end, t_commit, connector)
            row = g.result_row(f"prof-full-1500/{label}", n, ph, r, c,
                               "cold" if label == "initial" else "warm")
            row["dedup"] = "real (full validation)"
            row["ingest_commit_error"] = commit_error
            row["load_before"] = load0
            row["load_after"] = loadavg()
            results.append(row)
            flush()
            print(f"[full1500 {label}] total={ph['total_s']} dedup={ph.get('dedup_s')} "
                  f"commit_error={bool(commit_error)} load={load0}", flush=True)
            if commit_error:
                print("[full1500] initial rolled back; identical leg runs on empty board "
                      "(labelled)", flush=True)
    finally:
        await engine.dispose()
        dropped[name] = await g.drop_db(name)
        flush()


PHASES = {"profile": phase_profile, "mixed": phase_mixed, "variants": phase_variants,
          "accuracy": phase_accuracy, "paginated": phase_paginated, "full1500": phase_full1500}


async def main() -> None:
    phases = os.environ.get("PROF_PHASES", "profile").split(",")
    flush()
    for p in phases:
        print(f"=== PHASE {p} load={loadavg()} ===", flush=True)
        await PHASES[p.strip()]()
    # final DB inventory on this cluster
    admin = g.create_async_engine(g.ADMIN_URL, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT datname FROM pg_database WHERE datname LIKE 'prof%' OR datname LIKE 'gate3%'"))).all()
    await admin.dispose()
    results.append({"scenario": "final-db-inventory", "remaining_test_dbs": [r[0] for r in rows]})
    flush()
    print("PROF DONE", json.dumps({"dropped": dropped, "remaining": [r[0] for r in rows]}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
