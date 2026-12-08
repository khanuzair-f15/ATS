"""Gate 3 Step 3 — corrected V3 + V5 (stored-token SQL prefilter simulation).

V3-fix: token inverted index built ONCE per _assign_dedup call (the first
V3 rebuilt it per touched job — implementation flaw, corrected here).
V5: simulates a stored title-token column: harness temp table
prof_job_tokens(job_id, tokens text[]) + GIN index; candidate retrieval
prefilters in SQL by token overlap, then exact Jaccard + is_duplicate in
Python on the small surviving set. Temp table is disposable-DB only;
tokenization cost moves to ingest-time (measured separately, reported).
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).parent))
import prof_bench as g  # noqa: E402
import prof_main as pm  # noqa: E402

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: E402

from jobindex import dedup as dedup_mod  # noqa: E402
from jobindex.db import ingestion  # noqa: E402
from jobindex.db.models import Job, JobStatus  # noqa: E402
from jobindex.normalize import NormalizedPosting  # noqa: E402

OUT = g.OUT_DIR / "profiling_variants2.json"
results: list = []
dropped: dict = {}
START = datetime.now(UTC).isoformat()


def flush() -> None:
    OUT.write_text(json.dumps(
        {"meta": {"started_at": START, "method": "V3-fix + V5 stored-token prefilter",
                  "env_label": "local-disposable PG16.16 @55443 (hosted NOT measured)"},
         "results": results, "databases_dropped": dropped}, indent=2))


g.FLUSH = flush


async def dedup_v3fix(session, touched) -> dict:  # noqa: ANN001
    if not touched:
        return {"scored": 0, "matches": 0}
    await session.flush()
    stats = {"scored": 0, "matches": 0, "prefilter_skips": 0, "index_build_s": 0.0}
    # one candidate fetch + index build per company per call
    by_company: dict[str, list] = {}
    for job in touched:
        if job.status is not JobStatus.CLOSED:
            by_company.setdefault(job.company_normalized, []).append(job)
    for comp, jobs in by_company.items():
        t0 = perf_counter()
        rows = list(await session.execute(select(
            Job.id, Job.title, Job.company, Job.company_normalized, Job.city_raw,
            Job.region_raw, Job.country_code, Job.location_raw, Job.remote_status,
            Job.employment_type, Job.salary_min, Job.salary_max, Job.salary_currency,
            Job.salary_period, Job.salary_is_estimated, Job.posted_at,
        ).where(Job.company_normalized == comp, Job.status != JobStatus.CLOSED)))
        cands = []
        inv: dict[str, list[int]] = {}
        for i, r in enumerate(rows):
            ct = dedup_mod._title_tokens(r.title)
            cands.append((r, ct))
            for t in ct:
                inv.setdefault(t, []).append(i)
        stats["index_build_s"] += perf_counter() - t0
        for job in jobs:
            job_n = ingestion._job_normalized(job)
            job_tok = dedup_mod._title_tokens(job.title)
            overlap: dict[int, int] = {}
            for t in job_tok:
                for i in inv.get(t, ()):
                    overlap[i] = overlap.get(i, 0) + 1
            match = None
            for i in sorted(overlap):
                r, ct = cands[i]
                if r.id == job.id:
                    continue
                if overlap[i] < 0.85 * max(len(job_tok), len(ct)) - 1e-9:
                    stats["prefilter_skips"] += 1
                    continue
                union = len(job_tok | ct)
                if union == 0 or overlap[i] / union < 0.85:
                    stats["prefilter_skips"] += 1
                    continue
                stats["scored"] += 1
                cn = NormalizedPosting(
                    title=r.title, company=r.company, company_normalized=r.company_normalized,
                    city_raw=r.city_raw, region_raw=r.region_raw, country_code=r.country_code,
                    location_raw=r.location_raw, remote_status=r.remote_status,
                    employment_type=r.employment_type, salary_min=r.salary_min,
                    salary_max=r.salary_max, salary_currency=r.salary_currency,
                    salary_period=r.salary_period, salary_is_estimated=r.salary_is_estimated,
                    posted_at=r.posted_at, description_text="")
                if dedup_mod.is_duplicate(job_n, cn):
                    match = await session.get(Job, r.id)
                    break
            if match is not None:
                stats["matches"] += 1
                await pm._cluster_write(session, job, match)
    return stats


async def dedup_v5(session, touched) -> dict:  # noqa: ANN001
    if not touched:
        return {"scored": 0, "matches": 0}
    await session.flush()
    stats = {"scored": 0, "matches": 0, "prefilter_skips": 0, "sql_candidates": 0}
    for job in touched:
        if job.status is JobStatus.CLOSED:
            continue
        job_n = ingestion._job_normalized(job)
        job_tok = sorted(dedup_mod._title_tokens(job.title))
        rows = list(await session.execute(text(
            "SELECT j.id, t.tokens "
            "FROM prof_job_tokens t JOIN job j ON j.id = t.job_id "
            "WHERE j.company_normalized = :comp AND j.id <> :jid "
            "AND j.status <> 'closed' AND t.tokens && :toks"),
            {"comp": job.company_normalized, "jid": job.id, "toks": job_tok}))
        stats["sql_candidates"] += len(rows)
        match = None
        job_set = set(job_tok)
        for r in rows:
            ct = set(r.tokens)
            union = len(job_set | ct)
            if union == 0 or len(job_set & ct) / union < 0.85:
                stats["prefilter_skips"] += 1
                continue
            stats["scored"] += 1
            cand = await session.get(Job, r.id)
            if cand is not None and dedup_mod.is_duplicate(job_n, ingestion._job_normalized(cand)):
                match = cand
                break
        if match is not None:
            stats["matches"] += 1
            await pm._cluster_write(session, job, match)
    return stats


async def setup_tokens(sessions) -> dict:  # noqa: ANN001
    t0 = perf_counter()
    async with sessions.begin() as session:
        await session.execute(text(
            "CREATE TEMP TABLE prof_job_tokens (job_id uuid PRIMARY KEY, tokens text[])"))
        rows = list(await session.execute(select(Job.id, Job.title)))
        tok_s0 = perf_counter()
        payload = [{"jid": r.id, "toks": sorted(dedup_mod._title_tokens(r.title))} for r in rows]
        tok_s = perf_counter() - tok_s0
        await session.execute(
            text("INSERT INTO prof_job_tokens (job_id, tokens) VALUES (:jid, :toks)"), payload)
        await session.execute(text(
            "CREATE INDEX prof_job_tokens_gin ON prof_job_tokens USING gin (tokens)"))
        await session.execute(text("ANALYZE prof_job_tokens"))
    # temp tables are session-scoped; use a real table instead for cross-session reps
    return {"rows": len(payload), "tokenize_all_s": round(tok_s, 4),
            "setup_total_s": round(perf_counter() - t0, 4)}


async def setup_tokens_real(sessions) -> dict:  # noqa: ANN001
    t0 = perf_counter()
    async with sessions.begin() as session:
        await session.execute(text("DROP TABLE IF EXISTS prof_job_tokens"))
        await session.execute(text(
            "CREATE TABLE prof_job_tokens (job_id uuid PRIMARY KEY, tokens text[])"))
        rows = list(await session.execute(select(Job.id, Job.title)))
        tok_s0 = perf_counter()
        payload = [{"jid": r.id, "toks": sorted(dedup_mod._title_tokens(r.title))} for r in rows]
        tok_s = perf_counter() - tok_s0
        await session.execute(
            text("INSERT INTO prof_job_tokens (job_id, tokens) VALUES (:jid, :toks)"), payload)
        await session.execute(text(
            "CREATE INDEX prof_job_tokens_gin ON prof_job_tokens USING gin (tokens)"))
        await session.execute(text("ANALYZE prof_job_tokens"))
        size = await session.scalar(text(
            "SELECT pg_total_relation_size('prof_job_tokens')"))
    return {"rows": len(payload), "tokenize_all_s": round(tok_s, 4),
            "tokenize_per_job_ms": round(1000 * tok_s / max(1, len(payload)), 4),
            "setup_total_s": round(perf_counter() - t0, 4),
            "table_plus_index_bytes": int(size)}


async def variant2_rep(sessions, sid, n: int, variant: str, rep: int) -> dict:  # noqa: ANN001
    jobs = await pm.touched_sample(sessions, sid, rep)
    load0 = pm.loadavg()
    async with sessions() as session:
        ids = [j.id for j in jobs]
        jobs = list(await session.scalars(select(Job).where(Job.id.in_(ids))))
        g.REC.reset()
        t0 = perf_counter()
        stats = await (dedup_v3fix(session, jobs) if variant == "V3fix" else dedup_v5(session, jobs))
        t1 = perf_counter()
        await session.rollback()
    row = {"variant": variant, "rep": rep, "touched": len(jobs),
           "total_s": round(t1 - t0, 4),
           "per_touched_job_s": round((t1 - t0) / max(1, len(jobs)), 6),
           "stmt_s": round(sum(e - s for s, e, _ in g.REC.stmts), 4),
           "stmt_count": len(g.REC.stmts), **stats,
           "load_before": load0, "load_after": pm.loadavg()}
    print(f"[variant2 {variant} B={n} rep{rep}] per-job={row['per_touched_job_s']}s {stats}", flush=True)
    return row


async def accuracy_run2(variant: str) -> dict:
    import random as _random
    rng = _random.Random(20261208)
    postings, truth = pm.labelled_board(rng)
    name, engine = await g.fresh_db(f"profacc{variant}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        sid = await g.make_source(sessions, f"labelco-{variant}-{uuid4().hex[:6]}")
        # V5 needs tokens for jobs as they are ingested: pre-create table,
        # populate after a dedup-free ingest is NOT production-faithful for
        # token maintenance; instead ingest with V3fix-equivalent token
        # maintenance simulated by refreshing tokens inside the variant.
        if variant == "V5":
            async with sessions.begin() as session:
                await session.execute(text("DROP TABLE IF EXISTS prof_job_tokens"))
                await session.execute(text(
                    "CREATE TABLE prof_job_tokens (job_id uuid PRIMARY KEY, tokens text[])"))
                await session.execute(text(
                    "CREATE INDEX prof_job_tokens_gin ON prof_job_tokens USING gin (tokens)"))

            async def _v5_ingest(session, touched):  # noqa: ANN001
                await session.flush()
                for j in touched:
                    await session.execute(text(
                        "INSERT INTO prof_job_tokens (job_id, tokens) VALUES (:jid, :toks) "
                        "ON CONFLICT (job_id) DO UPDATE SET tokens = EXCLUDED.tokens"),
                        {"jid": j.id, "toks": sorted(dedup_mod._title_tokens(j.title))})
                await dedup_v5(session, touched)
            ingestion._assign_dedup = _v5_ingest  # type: ignore[misc]
        else:
            async def _v3_ingest(session, touched):  # noqa: ANN001
                await dedup_v3fix(session, touched)
            ingestion._assign_dedup = _v3_ingest  # type: ignore[misc]
        commit_error = None
        t0 = perf_counter()
        from jobindex.db.ingestion import ingest_listing
        from jobindex.db.models import Source
        async with sessions() as session:
            source = await session.get(Source, sid)
            connector = g.FakeConnector(postings)
            await ingest_listing(session, source=source, connector=connector, detail_budget=0)
            await session.flush()
            jobs0 = list(await session.scalars(select(Job).where(Job.origin_source_id == sid)))
            ext = {j.id: j.origin_external_id for j in jobs0}
            snapshot = [(j.id, j.cluster_id, j.is_canonical, j.merged_into_job_id) for j in jobs0]
            try:
                await session.commit()
            except Exception as exc:  # noqa: BLE001
                commit_error = f"{type(exc).__name__}: {str(exc)[:300]}"
                await session.rollback()
        ingestion._assign_dedup = g._timed_dedup  # type: ignore[misc]
        elapsed = perf_counter() - t0

        class _J:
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
            row = {"variant": variant, "postings": len(postings),
                   "truth_pairs": len(truth), "pred_pairs": len(pred_pairs),
                   "tp": tp, "fp_false_merges": fp, "fn_missed": fn,
                   "recall": round(tp / max(1, len(truth)), 4),
                   "precision": round(tp / max(1, len(pred_pairs)), 4),
                   "clusters": len(by_cluster), "canonical_violations": violations[:10],
                   "canonical_violation_count": len(violations),
                   "jobs_after": len(jobs), "dedup_elapsed_s": round(elapsed, 3),
                   "ingest_commit_error": commit_error,
                   "load": pm.loadavg()}
        print(f"[accuracy2 {variant}] recall={row['recall']} fp={fp} fn={fn} viol={len(violations)}", flush=True)
        return row
    finally:
        await engine.dispose()
        dropped[name] = await g.drop_db(name)
        flush()


async def touched_sensitivity() -> None:
    for n in (5000, 10000):
        name, engine = await g.fresh_db(f"proftouch{n}")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            sid = await pm.build_board(sessions, n)
            await setup_tokens_real(sessions)
            for touched_n in (1, 10, 100):
                for variant in ("V0", "V3fix", "V5"):
                    reps = []
                    for rep in range(2):
                        jobs = await pm.touched_sample(sessions, sid, rep, sample=touched_n)
                        load0 = pm.loadavg()
                        async with sessions() as session:
                            ids = [j.id for j in jobs]
                            jobs = list(await session.scalars(select(Job).where(Job.id.in_(ids))))
                            g.REC.reset()
                            t0 = perf_counter()
                            if variant == "V0":
                                await ingestion._assign_dedup(session, jobs)
                                stats = {}
                            elif variant == "V3fix":
                                stats = await dedup_v3fix(session, jobs)
                            else:
                                stats = await dedup_v5(session, jobs)
                            t1 = perf_counter()
                            await session.rollback()
                        reps.append({"rep": rep, "total_s": round(t1 - t0, 4),
                                     "per_touched_job_s": round((t1 - t0) / touched_n, 6),
                                     **stats, "load_before": load0, "load_after": pm.loadavg()})
                    results.append({"scenario": f"touched-sensitivity/{variant}/B{n}/t{touched_n}",
                                    "postings": n, "touched": touched_n, "reps": reps,
                                    "median_total_s": round(statistics.median(r["total_s"] for r in reps), 4)})
                    flush()
                    print(f"[touched {variant} B={n} t={touched_n}] totals={[r['total_s'] for r in reps]}", flush=True)
        finally:
            await engine.dispose()
            dropped[name] = await g.drop_db(name)
            flush()


async def main() -> None:
    if os.environ.get("PROF_TOUCHED"):
        await touched_sensitivity()
        print("TOUCHED DONE", json.dumps({"dropped": dropped}), flush=True)
        return
    if os.environ.get("PROF_ACC2"):
        for variant in ("V3fix", "V5"):
            results.append({"scenario": f"accuracy/{variant}", **await accuracy_run2(variant)})
            flush()
        print("ACC2 DONE", json.dumps({"dropped": dropped}), flush=True)
        return
    sizes = [int(x) for x in os.environ.get("PROF_SIZES", "1500,5000,10000").split(",")]
    flush()
    for n in sizes:
        name, engine = await g.fresh_db(f"profv2{n}")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            sid = await pm.build_board(sessions, n)
            setup = await setup_tokens_real(sessions)
            results.append({"scenario": f"v5-token-setup/B{n}", **setup})
            flush()
            # EXPLAIN the V5 candidate query
            async with sessions() as session:
                job = await session.scalar(select(Job).where(Job.origin_source_id == sid).limit(1))
                toks = sorted(dedup_mod._title_tokens(job.title))
                rows = (await session.execute(text(
                    "EXPLAIN (ANALYZE, BUFFERS) SELECT j.id FROM prof_job_tokens t "
                    "JOIN job j ON j.id = t.job_id WHERE j.company_normalized = :comp "
                    "AND j.status <> 'closed' AND t.tokens && :toks"),
                    {"comp": job.company_normalized, "toks": toks})).scalars().all()
                (g.OUT_DIR / f"explain_v5_B{n}.txt").write_text("\n".join(str(r) for r in rows))
                await session.rollback()
            for variant in ("V3fix", "V5"):
                reps = [await variant2_rep(sessions, sid, n, variant, rep) for rep in range(2)]
                results.append({"scenario": f"variant/{variant}/B{n}", "postings": n, "reps": reps,
                                "median_per_touched_job_s": round(
                                    statistics.median(r["per_touched_job_s"] for r in reps), 6)})
                flush()
        finally:
            await engine.dispose()
            dropped[name] = await g.drop_db(name)
            flush()
    print("VARIANTS2 DONE", json.dumps({"dropped": dropped}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
