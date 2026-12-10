"""Remediation prototype probe: job_occurrence(job_id) index.

Usage: remediation_index_probe.py <dsn_va> <dsn_old> <label> <out.json>

The S11 schema carries no index on job_occurrence(job_id), so the
canonical segment recompute (job_id = ANY(segment)) seq-scans all
occurrence rows: measured segment cost is O(corpus), not O(segment).
Prototype: add CREATE INDEX job_occurrence_job_id_idx ON
job_occurrence(job_id) (disposable DBs only) and re-measure segment
recompute (SQL incremental + Python-codec paths), single-job and
20-job recompute, index build time and size. Before/after on the
same loaded corpus (5.911 density state left by the main harness).
Adoption is contract-changing (schema + storage) — flagged for Uzair;
this probe only measures.
"""
import asyncio
import json
import os
import statistics
import sys
import time

import asyncpg

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from load_and_measure_bgperf import recompute_txn, recompute_python_txn, stats  # noqa: E402


async def measure(conn, enc, job_ids):
    seg = job_ids[:500]
    out = {}
    for path, fn in (("sql", recompute_txn), ("python", recompute_python_txn)):
        ts = []
        for _ in range(15):
            t0 = time.perf_counter()
            await fn(conn, seg, enc)
            ts.append((time.perf_counter() - t0) * 1000)
        out[f"segment500_{path}_ms"] = stats(ts)
    for size in (1, 20):
        ts = []
        for _ in range(30):
            t0 = time.perf_counter()
            await recompute_txn(conn, job_ids[:size], enc)
            ts.append((time.perf_counter() - t0) * 1000)
        out[f"jobs{size}_sql_ms"] = stats(ts)
    plan = await conn.fetch(
        """EXPLAIN SELECT o.job_id, array_agg(DISTINCT s ORDER BY s)
           FROM job_occurrence o, unnest(%s) s
           WHERE o.job_id = ANY($1::uuid[]) GROUP BY o.job_id"""
        % ("skill_ids_enc_decode(o.skill_ids_enc)" if enc == "va" else "o.skill_ids"),
        seg)
    out["plan"] = [r[0] for r in plan]
    return out


async def main():
    dsn_va, dsn_old, label, out_path = sys.argv[1:5]
    res = {"label": label, "host_load": os.getloadavg(), "hosted_measured": False}
    for enc, dsn in (("va", dsn_va), ("old", dsn_old)):
        conn = await asyncpg.connect(dsn)
        job_ids = [r[0] for r in await conn.fetch(
            "SELECT id FROM job ORDER BY origin_external_id")]
        # order by external id numeric suffix for a stable segment
        job_ids = [r[0] for r in await conn.fetch(
            "SELECT id FROM job ORDER BY (substring(origin_external_id from 5))::int")]
        entry = {"n_jobs": len(job_ids),
                 "n_occs": await conn.fetchval("SELECT count(*) FROM job_occurrence")}
        entry["before"] = await measure(conn, enc, job_ids)
        t0 = time.perf_counter()
        await conn.execute(
            "CREATE INDEX job_occurrence_job_id_idx ON job_occurrence (job_id)")
        entry["index_build_s"] = round(time.perf_counter() - t0, 3)
        await conn.execute("ANALYZE job_occurrence")
        entry["index_bytes"] = await conn.fetchval(
            "SELECT pg_relation_size('job_occurrence_job_id_idx')")
        entry["index_bytes_per_job"] = round(entry["index_bytes"] / len(job_ids), 2)
        entry["after"] = await measure(conn, enc, job_ids)
        res[enc] = entry
        await conn.close()
    json.dump(res, open(out_path, "w"), indent=1, default=str)
    print(json.dumps({e: {"before_sql": res[e]["before"]["segment500_sql_ms"]["median"],
                           "after_sql": res[e]["after"]["segment500_sql_ms"]["median"],
                           "before_py": res[e]["before"]["segment500_python_ms"]["median"],
                           "after_py": res[e]["after"]["segment500_python_ms"]["median"],
                           "idx_b_per_job": res[e]["index_bytes_per_job"]}
                      for e in ("va", "old")}, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
