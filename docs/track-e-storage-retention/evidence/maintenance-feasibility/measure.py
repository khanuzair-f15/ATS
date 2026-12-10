"""Track E Decision 4: maintenance feasibility at ~105k scale (disposable PG16).

Clone of Phase0 125k corpus (@0024, seed 20261128) migrated 0024->0025->0026,
churned to 105,219 live jobs with bloat, then VACUUM / REINDEX CONCURRENTLY /
VACUUM FULL measured. Writes results.json next to this file.
"""
import asyncio
import json
import os
import subprocess
import time
from pathlib import Path

import asyncpg

PORT = 55436
DB = "jobindex_maint_feas_20261209"
REPO = Path.home() / "workspace/jobindex-q22/repo-ji02-storage"
OUT = Path(__file__).parent / "results.json"
R = {"db": DB, "port": PORT}


def migrate(rev: str) -> str:
    env = dict(os.environ)
    env.update({
        "JOBINDEX_DATABASE_URL": f"postgresql+asyncpg://postgres@127.0.0.1:{PORT}/{DB}",
        "JOBINDEX_SEARCH_DATABASE_URL":
            f"postgresql+asyncpg://search_reader:search_reader@127.0.0.1:{PORT}/{DB}",
        "JOBINDEX_SEARCH_CURSOR_SECRET": "test-secret",
        "NO_PROXY": "localhost,127.0.0.1",
        "PYTHONPATH": f"{REPO}:{REPO}/src",
    })
    subprocess.run(
        [str(Path.home() / "workspace/jobindex-q22/venv/bin/alembic"), "upgrade", rev],
        cwd=REPO, env=env, check=True, capture_output=True, text=True)
    return rev


async def snap(c, label):
    db = await c.fetchval("SELECT pg_database_size(current_database())")
    rels = await c.fetch(
        "SELECT relname, pg_total_relation_size(oid) t, pg_relation_size(oid) h, "
        "pg_indexes_size(oid) i FROM pg_class WHERE relnamespace='public'::regnamespace "
        "AND relkind='r' ORDER BY t DESC LIMIT 8")
    idx = await c.fetch(
        "SELECT indexrelname, relname, pg_relation_size(indexrelid) s "
        "FROM pg_stat_user_indexes WHERE relname IN ('job','job_occurrence') ORDER BY s DESC")
    dead = await c.fetch(
        "SELECT relname, n_live_tup, n_dead_tup FROM pg_stat_user_tables "
        "WHERE relname IN ('job','job_occurrence')")
    counts = {
        "job": await c.fetchval("SELECT count(*) FROM job"),
        "job_occurrence": await c.fetchval("SELECT count(*) FROM job_occurrence"),
    }
    R[label] = {
        "db_bytes": db, "counts": counts,
        "relations": [dict(r) for r in rels],
        "indexes": [dict(r) for r in idx],
        "tuples": [dict(r) for r in dead],
    }
    print(f"[{label}] db={db/1048576:.2f} MiB jobs={counts['job']} occ={counts['job_occurrence']}")
    return db


async def temp_bytes(c):
    return await c.fetchval(
        "SELECT temp_bytes FROM pg_stat_database WHERE datname=current_database()")


async def probe(stop, results):
    """Concurrent read/write probe during maintenance."""
    c = await asyncpg.connect(host="127.0.0.1", port=PORT, user="postgres", database=DB)
    n = 0
    max_ms = 0.0
    errors = 0
    t0 = time.perf_counter()
    while not stop.is_set():
        s = time.perf_counter()
        try:
            await c.fetchval("SELECT count(*) FROM job WHERE id = (SELECT id FROM job LIMIT 1)")
            await c.execute(
                "UPDATE job_occurrence SET apply_urls = apply_urls "
                "WHERE id = (SELECT id FROM job_occurrence LIMIT 1)")
        except Exception:
            errors += 1
        max_ms = max(max_ms, (time.perf_counter() - s) * 1000)
        n += 1
        await asyncio.sleep(0.05)
    results.update({"probe_ops": n, "probe_max_ms": round(max_ms, 1),
                    "probe_errors": errors, "probe_s": round(time.perf_counter() - t0, 2)})
    await c.close()


async def sampler(stop, peaks):
    c = await asyncpg.connect(host="127.0.0.1", port=PORT, user="postgres", database=DB)
    while not stop.is_set():
        peaks.append(await c.fetchval("SELECT pg_database_size(current_database())"))
        await asyncio.sleep(0.5)
    await c.close()


async def main():
    c = await asyncpg.connect(host="127.0.0.1", port=PORT, user="postgres", database=DB)
    rev0 = await c.fetchval("SELECT version_num FROM alembic_version")
    R["migrations"] = []
    if rev0.startswith("0024"):
        R["migrations"] = [migrate("0025_storage_retention"),
                           migrate("0026_fetch_run_deferred_overflow")]
    R["revision"] = await c.fetchval("SELECT version_num FROM alembic_version")
    R["server_version"] = await c.fetchval("SHOW server_version")
    R["autovacuum_defaults"] = dict(await c.fetchrow(
        "SELECT current_setting('autovacuum') av, current_setting('autovacuum_vacuum_scale_factor') sf"))
    await snap(c, "baseline_125k_0026")

    # Controlled bloat: autovacuum off on the two hot tables during churn.
    await c.execute("ALTER TABLE job SET (autovacuum_enabled=false)")
    await c.execute("ALTER TABLE job_occurrence SET (autovacuum_enabled=false)")

    # Churn round 1: delete 19,781 jobs (125,000 -> 105,219) + update waves.
    t0 = time.perf_counter()
    # Evict unclustered jobs only (cluster canonical FK/trigger machinery is
    # production eviction's concern, not maintenance workspace measurement).
    await c.execute(
        "CREATE TEMP TABLE del_jobs AS SELECT id FROM job WHERE cluster_id IS NULL "
        "ORDER BY md5(id::text) LIMIT 19781")
    async with c.transaction():
        # Replica mode for the synthetic eviction only: per-row FK/trigger
        # checks (unindexed merged_into self-FK) make the delete O(n^2);
        # the eviction set is FK-safe by construction and dead-tuple/bloat
        # outcome is identical. Labelled deviation in EVIDENCE.md.
        await c.execute("SET LOCAL session_replication_role = replica")
        await c.execute(
            "UPDATE job SET status='closed', closure_evidence_kind='manual', "
            "closure_evidence_at=now(), stale_since_at=NULL "
            "WHERE id IN (SELECT id FROM del_jobs)")
        await c.execute("DELETE FROM job_occurrence WHERE job_id IN (SELECT id FROM del_jobs)")
        await c.execute("DELETE FROM job WHERE id IN (SELECT id FROM del_jobs)")
    R["churn1_delete_s"] = round(time.perf_counter() - t0, 2)
    for i in range(3):
        t0 = time.perf_counter()
        await c.execute(
            "UPDATE job SET title = title || ' x' WHERE id IN "
            "(SELECT id FROM job ORDER BY md5(id::text || $1) LIMIT 31500)", str(i))
        R[f"churn1_job_update{i}_s"] = round(time.perf_counter() - t0, 2)
    for i in range(2):
        await c.execute(
            "UPDATE job_occurrence SET source_url = source_url || '?r=' || $1 WHERE id IN "
            "(SELECT id FROM job_occurrence ORDER BY md5(id::text || $1) LIMIT 60000)", str(i))
    await c.execute("ANALYZE job")
    await c.execute("ANALYZE job_occurrence")
    await snap(c, "bloated_105219")

    # VACUUM (non-FULL): reclamation behaviour.
    tb0 = await temp_bytes(c)
    t0 = time.perf_counter()
    await c.execute("VACUUM job")
    await c.execute("VACUUM job_occurrence")
    R["vacuum"] = {"duration_s": round(time.perf_counter() - t0, 2),
                   "temp_bytes_delta": (await temp_bytes(c)) - tb0}
    await snap(c, "after_vacuum")
    # Reuse test: update wave should reuse freed space, minimal growth.
    await c.execute(
        "UPDATE job SET title = title || ' y' WHERE id IN "
        "(SELECT id FROM job ORDER BY md5(id::text || 'reuse') LIMIT 20000)")
    await snap(c, "after_vacuum_reuse_wave")
    # Re-bloat lightly so REINDEX has dead index entries to reclaim.
    await c.execute(
        "UPDATE job SET title = title || ' z' WHERE id IN "
        "(SELECT id FROM job ORDER BY md5(id::text || 'z') LIMIT 30000)")
    await c.execute(
        "DELETE FROM job_occurrence WHERE id IN "
        "(SELECT id FROM job_occurrence WHERE is_live=false "
        "ORDER BY md5(id::text || 'd') LIMIT 10000)")
    await snap(c, "pre_reindex")

    # REINDEX CONCURRENTLY on the largest indexes.
    targets = [r["indexrelname"] for r in R["pre_reindex"]["indexes"][:4]]
    R["reindex"] = {}
    for ix in targets:
        before = await c.fetchval("SELECT pg_relation_size($1::regclass)", ix)
        db_before = await c.fetchval("SELECT pg_database_size(current_database())")
        tb0 = await temp_bytes(c)
        stop = asyncio.Event()
        pres, peaks = {}, []
        pt = asyncio.create_task(probe(stop, pres))
        st = asyncio.create_task(sampler(stop, peaks))
        t0 = time.perf_counter()
        await c.execute(f'REINDEX INDEX CONCURRENTLY "{ix}"')
        dur = time.perf_counter() - t0
        stop.set()
        await asyncio.gather(pt, st)
        after = await c.fetchval("SELECT pg_relation_size($1::regclass)", ix)
        db_after = await c.fetchval("SELECT pg_database_size(current_database())")
        R["reindex"][ix] = {
            "index_before": before, "index_after": after,
            "db_before": db_before, "db_after": db_after,
            "db_peak_sampled": max(peaks) if peaks else None,
            "workspace_peak_minus_before": (max(peaks) - db_before) if peaks else None,
            "duration_s": round(dur, 2),
            "temp_bytes_delta": (await temp_bytes(c)) - tb0,
            **pres,
        }
        print(f"REINDEX {ix}: {before/1048576:.2f}->{after/1048576:.2f} MiB "
              f"peak+{(max(peaks)-db_before)/1048576:.2f} MiB {dur:.1f}s probe_max={pres.get('probe_max_ms')}ms")
    await snap(c, "after_reindex")

    # Post-maintenance regrowth: 2 simulated churn rounds (5% touch + 1% turnover each).
    R["regrowth"] = {}
    for rnd in (1, 2):
        t0 = time.perf_counter()
        await c.execute(
            "UPDATE job SET title = title || ' g' WHERE id IN "
            "(SELECT id FROM job ORDER BY md5(id::text || $1) LIMIT 5260)", f"g{rnd}")
        await c.execute(
            "UPDATE job_occurrence SET source_url = source_url || '&g=' || $1 WHERE id IN "
            "(SELECT id FROM job_occurrence ORDER BY md5(id::text || $1) LIMIT 8000)", f"g{rnd}")
        await c.execute(
            "DELETE FROM job_occurrence WHERE id IN "
            "(SELECT id FROM job_occurrence WHERE is_live=false "
            "ORDER BY md5(id::text || $1) LIMIT 1600)", f"g{rnd}")
        key = f"regrowth_round{rnd}"
        await snap(c, key)
        R["regrowth"][key] = {"duration_s": round(time.perf_counter() - t0, 2)}

    # VACUUM FULL on job (last; confirms workspace + lock cost).
    db_before = await c.fetchval("SELECT pg_database_size(current_database())")
    tb0 = await temp_bytes(c)
    stop = asyncio.Event()
    pres, peaks = {}, []
    pt = asyncio.create_task(probe(stop, pres))
    st = asyncio.create_task(sampler(stop, peaks))
    t0 = time.perf_counter()
    await c.execute("VACUUM FULL job")
    dur = time.perf_counter() - t0
    stop.set()
    await asyncio.gather(pt, st)
    R["vacuum_full_job"] = {
        "db_before": db_before,
        "db_peak_sampled": max(peaks) if peaks else None,
        "workspace_peak_minus_before": (max(peaks) - db_before) if peaks else None,
        "duration_s": round(dur, 2),
        "temp_bytes_delta": (await temp_bytes(c)) - tb0, **pres}
    await snap(c, "after_vacuum_full_job")
    await c.close()
    OUT.write_text(json.dumps(R, indent=1, default=str))
    print("DONE", OUT)


if __name__ == "__main__":
    asyncio.run(main())
