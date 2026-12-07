"""Gate 3 Step 1 (M8) phase-isolation measurements at 5,000 / 10,000.

Full real-ingest runs at 1,500 showed _assign_dedup dominating wall
time (per-touched-job candidate SELECT materializing the whole
same-company board + per-candidate _job_normalized reconstruction).
Extrapolating full runs to 10,000 would take hours per run, so this
script measures the phases separately, as M8 requires:

1. Dedup-excluded ingest runs (initial / identical / churn1 /
   churn-close / paginated) with _assign_dedup replaced by a no-op
   IN THIS HARNESS ONLY. This isolates listing parse, persist loop
   (load_existing, normalize/hash/diff, DB writes), closure and
   commit at scale. Labelled phase-isolation everywhere; never
   presented as end-to-end task time.
2. Dedup unit-cost microbenchmark: real _assign_dedup over a touched
   sample of 100 jobs against boards of 140 / 1,500 / 5,000 / 10,000
   (boards built by the isolation runs), 3 reps with fresh samples.
   Per-touched-job dedup cost vs board size B; refresh dedup cost
   modelled as N x unit(B=N) and cross-validated against the full
   real runs at 140 and 1,500.
3. Closure-close measurement: after churn1, stale jobs' stale_since_at
   is backdated 96h (harness-only state manipulation on the
   disposable DB, disclosed) so the 72h closure-candidate rule admits
   them; churn-close then measures the closing phase with real closes.

End-to-end task time at 5,000/10,000 is reported as a labelled model:
isolation total + modelled dedup, with the 140/1,500 full-run
validation of that model stated. Hosted latency: not measured (M29).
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
import gate3_bench as g  # noqa: E402

from sqlalchemy import select, text, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: E402

from jobindex.db import ingestion  # noqa: E402
from jobindex.db.models import Job, JobStatus  # noqa: E402

OUT = g.OUT_DIR / "gate3_isolation_results.json"
results: list = []
dropped: dict = {}


def flush() -> None:
    OUT.write_text(json.dumps(
        {"meta": {"started_at": META_START, "method": "phase-isolation + dedup unit-cost microbenchmark",
                  "env_label": "local-disposable PG16 (M29: hosted NOT measured)"},
         "results": results, "databases_dropped": dropped}, indent=2))


META_START = datetime.now(UTC).isoformat()
g.FLUSH = flush


async def _noop_dedup(session, touched):  # noqa: ANN001
    g.REC.dedup_span = (perf_counter(), perf_counter())
    return None


async def isolation_board(sessions, n: int) -> None:  # noqa: ANN001
    tag = f"iso-{n}"
    board = g.gen_board(n, "standard", g.SEED + n)
    sid = await g.make_source(sessions, f"syntheticco-{tag}-{uuid4().hex[:6]}")
    ingestion._assign_dedup = _noop_dedup  # type: ignore[misc]
    try:
        r, ph = await g.run_once(sessions, sid, board)
        c = await g.board_counts(sessions, sid)
        row = g.result_row(f"{tag}/initial-nodedup", n, ph, r, c, "cold")
        row["dedup"] = "excluded (harness stub)"
        results.append(row); flush()
        print(f"[{tag}] initial-nodedup total={ph['total_s']} persist_loop={ph['persist_loop_s']} "
              f"load={ph['load_existing_s']} norm={ph['normalize_hash_s']} write={ph['db_write_s']}", flush=True)

        r, ph = await g.run_once(sessions, sid, board)
        c = await g.board_counts(sessions, sid)
        row = g.result_row(f"{tag}/identical-nodedup", n, ph, r, c, "warm")
        row["dedup"] = "excluded (harness stub)"
        results.append(row); flush()
        print(f"[{tag}] identical-nodedup total={ph['total_s']} persist_loop={ph['persist_loop_s']}", flush=True)

        iso = await g.load_existing_isolated(sessions, sid)
        results.append({"scenario": f"{tag}/load_existing_isolated", "postings": n, **iso}); flush()
        print(f"[{tag}] load_existing median={iso['median_total_s']}", flush=True)

        ch = g.churn(board, g.SEED + 99 + n)
        r, ph = await g.run_once(sessions, sid, ch)
        c = await g.board_counts(sessions, sid)
        row = g.result_row(f"{tag}/churn1-nodedup", len(ch), ph, r, c, "warm")
        row["dedup"] = "excluded (harness stub)"
        results.append(row); flush()
        print(f"[{tag}] churn1 total={ph['total_s']} stale={r.jobs_stale} closure={ph['closure_s']}", flush=True)

        # Backdate stale jobs past the 72h closure rule (disclosed harness
        # manipulation), then re-run: absent jobs now actually close.
        async with sessions.begin() as session:
            res = await session.execute(
                update(Job).where(Job.origin_source_id == sid, Job.status == JobStatus.STALE)
                .values(stale_since_at=text("now() - interval '96 hours'")))
            backdated = res.rowcount
        r, ph = await g.run_once(sessions, sid, ch)
        c = await g.board_counts(sessions, sid)
        row = g.result_row(f"{tag}/churn-close-nodedup", len(ch), ph, r, c, "warm")
        row["dedup"] = "excluded (harness stub)"
        row["backdated_stale_jobs"] = backdated
        results.append(row); flush()
        print(f"[{tag}] churn-close total={ph['total_s']} closed={r.jobs_closed} closure={ph['closure_s']}", flush=True)
    finally:
        ingestion._assign_dedup = g._timed_dedup  # type: ignore[misc]
    return sid


async def dedup_microbench(sessions, sid, n: int, sample: int = 100) -> None:  # noqa: ANN001
    """Real _assign_dedup unit cost: touched sample vs board size n."""
    ingestion._assign_dedup = g._timed_dedup  # type: ignore[misc]
    reps = []
    for rep in range(3):
        async with sessions() as session:
            jobs = list(await session.scalars(
                select(Job).where(Job.origin_source_id == sid, Job.status != JobStatus.CLOSED)
                .order_by(Job.origin_external_id)
                .offset(rep * sample).limit(sample)))
            g.REC.reset()
            t0 = perf_counter()
            await ingestion._assign_dedup(session, jobs)
            t1 = perf_counter()
            await session.rollback()  # microbench only: discard cluster writes
        cand_s = sum(e - s for s, e, sql in g.REC.stmts if g.RE_DEDUP_CAND.search(sql))
        stmt_s = sum(e - s for s, e, _sql in g.REC.stmts)
        reps.append({
            "rep": rep, "touched": len(jobs), "board": n,
            "dedup_total_s": round(t1 - t0, 4),
            "per_touched_job_s": round((t1 - t0) / max(1, len(jobs)), 6),
            "candidate_stmt_s": round(cand_s, 4),
            "stmt_s": round(stmt_s, 4),
            "python_s": round(max(0.0, (t1 - t0) - stmt_s), 4),
            "stmt_count": len(g.REC.stmts),
        })
        print(f"[dedup-micro B={n}] rep{rep} total={t1 - t0:.2f}s per-job={(t1 - t0) / len(jobs):.4f}s", flush=True)
    results.append({
        "scenario": f"dedup-micro/board-{n}", "postings": n, "reps": reps,
        "median_per_touched_job_s": round(
            statistics.median(r["per_touched_job_s"] for r in reps), 6),
        "modelled_full_refresh_dedup_s": round(
            n * statistics.median(r["per_touched_job_s"] for r in reps), 2),
    })
    flush()


async def paginated_isolation(sessions, n: int) -> None:  # noqa: ANN001
    tag = f"iso-paginated-{n}"
    board = g.gen_board(n, "standard", g.SEED + n)
    sid = await g.make_source(sessions, f"syntheticco-{tag}-{uuid4().hex[:6]}")
    ingestion._assign_dedup = _noop_dedup  # type: ignore[misc]
    seg_rows = []
    try:
        cursor, seen, seg = None, (), 0
        while True:
            seg += 1
            r, ph = await g.run_once(sessions, sid, board, page_size=g.PAGE_SIZE,
                                     max_pages=1, start_cursor=cursor, seen=seen)
            c = await g.board_counts(sessions, sid)
            row = g.result_row(f"{tag}/segment-{seg}", n, ph, r, c, "warm" if seg > 1 else "cold")
            row["segment"] = seg
            row["is_final"] = bool(r.listing_complete)
            row["dedup"] = "excluded (harness stub)"
            seg_rows.append(row); results.append(row); flush()
            print(f"[{tag}] seg {seg} total={ph['total_s']} load={ph['load_existing_s']} "
                  f"closure={ph['closure_s']} complete={r.listing_complete}", flush=True)
            if r.listing_complete or r.next_cursor is None:
                break
            cursor, seen = r.next_cursor, tuple(r.seen_external_ids)
            if seg > 40:
                raise RuntimeError("pagination did not converge")
    finally:
        ingestion._assign_dedup = g._timed_dedup  # type: ignore[misc]
    results.append({
        "scenario": f"{tag}/summary", "postings": n, "segments": len(seg_rows),
        "dedup": "excluded (harness stub)",
        "sum_total_s": round(sum(s_["total_s"] for s_ in seg_rows), 4),
        "max_segment_total_s": max(s_["total_s"] for s_ in seg_rows),
        "final_segment_total_s": seg_rows[-1]["total_s"],
        "final_segment_closure_s": seg_rows[-1]["closure_s"],
        "final_segment_load_existing_s": seg_rows[-1]["load_existing_s"],
        "load_existing_first_s": seg_rows[0]["load_existing_s"],
        "load_existing_growth": [s_["load_existing_s"] for s_ in seg_rows],
    })
    flush()


async def main() -> None:
    sizes = [int(x) for x in os.environ.get("GATE3_ISO_SIZES", "5000,10000").split(",")]
    name, engine = await g.fresh_db("iso")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        for n in sizes:
            sid = await isolation_board(sessions, n)
            await dedup_microbench(sessions, sid, n)
            await paginated_isolation(sessions, n)
        # EXPLAIN at the largest size
        async with sessions() as session:
            sid = await session.scalar(
                select(g.Source.id).where(g.Source.tenant_key.like(f"syntheticco-iso-{sizes[-1]}%"))
                .order_by(g.Source.created_at.desc()).limit(1))
        plans = await g.explain_plans(sessions, sid)
        (g.OUT_DIR / "gate3_explain_10000.txt").write_text(
            "\n\n".join(f"=== {k} ===\n{v}" for k, v in plans.items()))
        results.append({"scenario": "explain/largest", "file": "gate3_explain_10000.txt"})
        flush()
    finally:
        await engine.dispose()
        dropped[name] = await g.drop_db(name)
        flush()
    print("ISO DONE", json.dumps({"dropped": dropped}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
