"""B61 reconciliation-sweep pricing (B54 plan as integration prep).

JI-PROMPT-2026-12-08-01, Uzair closeout item 4 (2026-12-10).
Measures the bounded-batch, durably checkpointed sweep
(`jobindex.db.reconcile_sweep`, migration 0034) on disposable
PostgreSQL (hosted NOT measured; no hosted sweep authorized):

- pools 10k/50k/100k forged pre-amendment clusters (B54 seed):
  per-batch WAL + wall time, total WAL, peak incremental memory
  (VmHWM minus pre-sweep VmRSS, matched in-process baseline),
  storage transient (max sampled database size minus pre-sweep
  size; jobs displaced at B30's 2,451 B/job), convergence proof
  (post-sweep partition == from-scratch reference, B54 verifier);
- kill-resume at 50k: sweep subprocess SIGKILLed mid-run, resumed
  by a new owner; partition must equal the reference and a final
  re-run must select 0 clusters (no double-processing effects);
- concurrent ingestion at 10k: sweep racing live dedup touches on
  the same companies (advisory-lock serialization);
- recurring-backstop steady state at 50k: sweep cost with
  0% / 1% / 10% of clusters re-forged to pre-amendment state.

Wall times carry the machine loadavg at measurement (sibling
agents share 1.5 CPUs); WAL and storage bytes are load-independent.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

PORT = os.environ.get("B61_PORT", "55496")
os.environ.setdefault(
    "JOBINDEX_DATABASE_URL",
    f"postgresql+asyncpg://jobindex@127.0.0.1:{PORT}/jobindex_test_disposable")
os.environ.setdefault(
    "JOBINDEX_SEARCH_DATABASE_URL",
    f"postgresql+asyncpg://search_reader:search_reader@127.0.0.1:{PORT}/jobindex_test_disposable")
for v in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
          "all_proxy", "ALL_PROXY", "no_proxy", "NO_PROXY"):
    os.environ.pop(v, None)

from sqlalchemy import select as _sel  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from jobindex.db.ingestion import _assign_dedup  # noqa: E402
from jobindex.db.models import Job  # noqa: E402
from jobindex.db.reconcile_sweep import claim_sweep, run_sweep, run_sweep_batch  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "b54", Path(__file__).with_name("reconcile_cost_b54.py"))
b54 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(b54)

BATCH = 500
BYTES_PER_JOB = 2451  # B30 measured resident cost


def rss_kb() -> tuple[int, int]:
    rss = hwm = 0
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            rss = int(line.split()[1])
        elif line.startswith("VmHWM:"):
            hwm = int(line.split()[1])
    return rss, hwm


async def db_size(session) -> int:
    return int(await session.scalar(
        text("SELECT pg_database_size(current_database())")))


async def reset_sweep(session) -> None:
    await session.execute(text(
        "UPDATE dedup_reconcile_sweep SET claim_token = NULL, state = 'idle', "
        "cursor_cluster_id = NULL, clusters_done = 0, batches_done = 0, "
        "started_at = NULL, updated_at = now() WHERE id = 1"))
    await session.commit()


async def measured_sweep(maker, token: str) -> dict:
    """Batch loop with per-batch WAL/time and storage sampling."""
    async with maker() as s:
        assert await claim_sweep(s, token)
        size0 = await db_size(s)
        rss0, _ = rss_kb()
        lsn0 = await b54.wal_lsn(s)
    batches = []
    peak_size = size0
    peak_rss = rss0
    t0 = time.perf_counter()
    while True:
        async with maker() as s:
            blsn = await b54.wal_lsn(s)
            bt0 = time.perf_counter()
            r = await run_sweep_batch(s, token, batch_clusters=BATCH)
            bsec = time.perf_counter() - bt0
            bwal = await b54.wal_diff(s, blsn)
            peak_size = max(peak_size, await db_size(s))
        batches.append({"clusters": r["clusters"], "seconds": round(bsec, 4),
                        "wal_bytes": bwal})
        peak_rss = max(peak_rss, rss_kb()[0])
        if r["done"]:
            break
    total_s = time.perf_counter() - t0
    _, hwm = rss_kb()
    async with maker() as s:
        total_wal = await b54.wal_diff(s, lsn0)
        size1 = await db_size(s)
        cp = (await s.execute(text(
            "SELECT clusters_done, batches_done FROM dedup_reconcile_sweep "
            "WHERE id = 1"))).one()
    secs = [b["seconds"] for b in batches if b["clusters"]]
    return {
        "clusters_done": int(cp.clusters_done),
        "batches": len(batches),
        "batch_seconds_median": round(statistics.median(secs), 4) if secs else None,
        "batch_seconds_p95": round(sorted(secs)[int(len(secs) * 0.95) - 1], 4) if secs else None,
        "batch_seconds_max": round(max(secs), 4) if secs else None,
        "batch_wal_median": int(statistics.median(
            [b["wal_bytes"] for b in batches if b["clusters"]])) if secs else None,
        "total_seconds": round(total_s, 3),
        "total_wal_bytes": total_wal,
        "wal_per_cluster": round(total_wal / max(1, int(cp.clusters_done)), 1),
        "peak_incremental_memory_mb": round((hwm - rss0) / 1024, 2),
        "sweep_rss_incremental_mb": round((peak_rss - rss0) / 1024, 2),
        "storage_transient_bytes": peak_size - size0,
        "storage_delta_final_bytes": size1 - size0,
        "jobs_displaced_at_peak": round((peak_size - size0) / BYTES_PER_JOB, 1),
        "loadavg": os.getloadavg(),
    }


async def reforged_fraction(session, meta: dict, fraction: float) -> int:
    """Collapse `fraction` of title groups back into one v1 cluster."""
    groups = meta["groups_per_company"]
    target = round(meta["n_companies"] * groups * fraction)
    if target == 0:
        return 0
    forged = 0
    for c in range(meta["n_companies"]):
        company = f"co{c:04d}"
        for g in range(groups):
            if forged >= target:
                break
            exts = [f"{company}-{g}-{i}" for i in range(len(b54.PATTERN))]
            rows = (await session.execute(text(
                "SELECT id, cluster_id FROM job WHERE origin_external_id = "
                "ANY(:exts) ORDER BY first_seen_at"), {"exts": exts})).all()
            keep = rows[0].cluster_id
            if keep is None:
                continue
            await session.execute(text(
                "UPDATE job SET cluster_id = :keep, "
                "is_canonical = (id = :canon), "
                "merged_into_job_id = CASE WHEN id = :canon THEN NULL "
                "ELSE :canon END WHERE origin_external_id = ANY(:exts)"),
                {"keep": keep, "canon": rows[0].id, "exts": exts})
            await session.execute(text(
                "UPDATE job_cluster SET canonical_job_id = :canon, "
                "dedup_version = 'phase-h-v1' WHERE id = :keep"),
                {"canon": rows[0].id, "keep": keep})
            await session.execute(text(
                "DELETE FROM job_cluster WHERE id <> :keep AND NOT EXISTS "
                "(SELECT 1 FROM job WHERE job.cluster_id = job_cluster.id)"),
                {"keep": keep})
            forged += 1
    await session.commit()
    return forged


async def kill_resume(maker, engine, meta: dict) -> dict:
    await seed_and_reset(engine, maker, 50_000)
    child = subprocess.Popen(  # noqa: ASYNC220, S603 - bench kills this child
        [sys.executable, "-c", _CHILD_SRC],
        env={**os.environ, "PYTHONPATH": "src"}, cwd=Path.cwd())
    # Kill only after the child has durably committed >=3 batches,
    # so the resume genuinely continues mid-sweep.
    for _ in range(300):
        async with maker() as s:
            done_batches = await s.scalar(text(
                "SELECT batches_done FROM dedup_reconcile_sweep WHERE id = 1"))
        if done_batches and done_batches >= 3:
            break
        await asyncio.sleep(1)
    child.kill()  # SIGKILL mid-sweep
    child.wait()
    async with maker() as s:
        cp = (await s.execute(text(
            "SELECT state, clusters_done, batches_done FROM "
            "dedup_reconcile_sweep WHERE id = 1"))).one()
        mid = {"state": cp.state, "clusters_done": int(cp.clusters_done),
               "batches_done": int(cp.batches_done)}
        await s.execute(text(
            "UPDATE dedup_reconcile_sweep SET updated_at = "
            "now() - interval '1 hour' WHERE id = 1"))
        await s.commit()
    resumed = await run_sweep(maker, "tok-resume", batch_clusters=BATCH)
    async with maker() as s:
        verify = await b54.verify_reference(s, meta)
    rerun = await run_sweep(maker, "tok-again", batch_clusters=BATCH)
    return {"at_kill": mid, "resume": resumed, "verify": verify,
            "rerun_clusters": rerun["clusters"]}


_CHILD_SRC = """
import asyncio, os
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from jobindex.db.reconcile_sweep import run_sweep
async def main():
    engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    await run_sweep(maker, "tok-child", batch_clusters=100)
asyncio.run(main())
"""


async def seed_and_reset(engine, maker, n: int) -> dict:
    async with maker() as s:
        await s.rollback()
    meta = await b54.seed(engine, n)
    async with maker() as s:
        await reset_sweep(s)
        await s.execute(text("CHECKPOINT"))
        await s.commit()
    return meta


async def concurrent_ingestion(maker, meta: dict) -> dict:
    async def touches():
        done = 0
        for i in range(40):
            async with maker() as s:
                rows = (await s.execute(text(
                    "SELECT id FROM job WHERE company_normalized = :c "
                    "ORDER BY first_seen_at LIMIT 1 OFFSET :o"),
                    {"c": f"co{i % meta['n_companies']:04d}", "o": i})).all()
                if rows:
                    job = await s.scalar(_sel(Job).where(Job.id == rows[0].id)
                                         .execution_options(populate_existing=True))
                    await _assign_dedup(s, [job])
                    await s.commit()
                    done += 1
        return done

    t0 = time.perf_counter()
    async with asyncio.timeout(900):
        sweep_r, touched = await asyncio.gather(
            run_sweep(maker, "tok-conc", batch_clusters=BATCH), touches())
    async with maker() as s:
        verify = await b54.verify_reference(s, meta)
    return {"sweep": sweep_r, "touches": touched,
            "seconds": round(time.perf_counter() - t0, 3), "verify": verify}


async def main() -> None:
    engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    out = Path(__file__).with_name(f"sweep_pricing_b61_results_{PORT}.json")
    # Phase-split execution (B61_PHASES=pools,steady,concurrent,
    # killresume): each invocation loads prior results and runs only
    # its phases, so a runtime restart loses at most one phase.
    results: dict = (json.loads(out.read_text()) if out.exists()
                     else {"port": PORT, "batch_clusters": BATCH,
                           "loadavg_start": os.getloadavg()})
    phases = os.environ.get("B61_PHASES", "pools,steady,concurrent,killresume").split(",")

    def dump() -> None:  # incremental: survive runtime restarts
        out.write_text(json.dumps(results, indent=2, default=str))
    pool_sizes = [int(x) for x in os.environ.get(
        "B61_POOLS", "10000,50000,100000").split(",")]
    for n in (pool_sizes if "pools" in phases else ()):
        meta = await seed_and_reset(engine, maker, n)
        entry = {"meta": meta, "sweep": await measured_sweep(maker, f"tok-{n}")}
        async with maker() as s:
            entry["verify"] = await b54.verify_reference(s, meta)
        results[str(n)] = entry
        dump()
        print(n, json.dumps(entry)[:500], flush=True)
    skip_base = os.environ.get("B61_SKIP_BASE") == "1"
    meta50 = ({"n_companies": 250, "groups_per_company": 40,
               "per_company": 200, "n_clusters": 10000} if skip_base
              else await seed_and_reset(engine, maker, 50_000) if (
                  "steady" in phases or "killresume" in phases) else None)
    if "steady" in phases and not skip_base:
        await measured_sweep(maker, "tok-steady-base")
    steady = {}
    fracs = [float(x) for x in os.environ.get(
        "B61_STEADY_FRACS", "0.0,0.01,0.10").split(",")]
    for frac in (fracs if "steady" in phases else ()):
        async with maker() as s:
            forged = await reforged_fraction(s, meta50, frac)
        r = await measured_sweep(maker, f"tok-steady-{frac}")
        r["reforged_clusters"] = forged
        steady[str(frac)] = r
        print("steady", frac, json.dumps(r)[:400], flush=True)
    if "steady" in phases:
        results.setdefault("steady_state_50k", {}).update(steady)
        dump()
    if "concurrent" in phases:
        meta10 = await seed_and_reset(engine, maker, 10_000)
        results["concurrent_10k"] = await concurrent_ingestion(maker, meta10)
        dump()
    if "concurrent" in phases:
        print("concurrent", json.dumps(results["concurrent_10k"])[:400], flush=True)
    if "killresume" in phases:
        results["kill_resume_50k"] = await kill_resume(maker, engine, meta50)
    if "killresume" in phases:
        print("kill_resume", json.dumps(results["kill_resume_50k"])[:500], flush=True)
    results["loadavg_end"] = os.getloadavg()
    dump()
    print("wrote", out)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
