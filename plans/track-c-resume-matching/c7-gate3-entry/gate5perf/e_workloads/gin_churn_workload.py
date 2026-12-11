"""E-R10 combined-peak workload: Track C GIN churn (refresh waves).

Standalone (asyncpg only). Run against a disposable/integrated DB at
0034_c_skill_evidence with a populated corpus (dictionary v11
active). Each wave rewrites skill_ids_enc for every Nth occurrence
(default every 20th = 5%), which stale-marks the touched jobs via
trigger; optionally recompute-restores them (id-ordered segment
recompute from decoded occurrence evidence). Measures WAL, heap/GIN
growth, stale counts per wave, then VACUUM reclaim and REINDEX
CONCURRENTLY workspace (peak DB size sampled during the rebuild).
Prints one JSON object.

Usage:
  python gin_churn_workload.py --dsn postgresql://postgres@127.0.0.1:PORT/DB \
      --waves 3 [--every 20] [--restore] [--dict-version 11]

Expected figures (Track C Gate 5, disposable PG16/17, see
E_HANDOFF_GATE5.md section 6): 5% wave at 125K (6,877 occs/jobs):
refresh WAL 38,875,938 B + restore 26,659,962 B, GIN
4,939,776 -> 6,029,312 B after restore (PG16 wave 0; later waves
in report section 1). At 500K (27,511 occs/jobs): refresh
120,823,359 B + restore 107,430,322 B, GIN 16,392,192 ->
21,405,696 B. Per-wave WAL and GIN growth scale with refreshed
occurrences / eligible corpus; REINDEX CONCURRENTLY workspace
~= new GIN size (old + new coexist during the build): 4,571,136 B
at 125K / 16,703,488 B at 500K sampled peak delta.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import time

import asyncpg


async def wal_state(conn):
    r = await conn.fetchrow("SELECT wal_bytes, wal_records, wal_fpi FROM pg_stat_wal")
    lsn = await conn.fetchval("SELECT pg_current_wal_lsn()::text")
    return {"wal_bytes": r["wal_bytes"], "wal_records": r["wal_records"],
            "wal_fpi": r["wal_fpi"], "lsn": lsn}


async def wal_delta(conn, before):
    after = await wal_state(conn)
    def _lsn_int(s):
        hi, lo = s.split("/")
        return (int(hi, 16) << 32) | int(lo, 16)
    lsn_bytes = _lsn_int(after["lsn"]) - _lsn_int(before["lsn"])
    return {"wal_bytes_delta": after["wal_bytes"] - before["wal_bytes"],
            "lsn_diff_bytes": lsn_bytes,
            "wal_fpi_delta": after["wal_fpi"] - before["wal_fpi"]}


async def sizes(conn):
    return {
        "job": await conn.fetchval("SELECT pg_total_relation_size('job')"),
        "job_occurrence": await conn.fetchval("SELECT pg_total_relation_size('job_occurrence')"),
        "gin": await conn.fetchval("SELECT pg_total_relation_size('job_skill_ids_gin')"),
        "stale_idx": await conn.fetchval("SELECT pg_total_relation_size('job_skill_stale')"),
        "db": await conn.fetchval("SELECT pg_database_size(current_database())"),
        "stale_jobs": await conn.fetchval(
            "SELECT count(*) FROM job WHERE skill_provenance_state='stale'"),
        "eligible_jobs": await conn.fetchval("SELECT count(*) FROM match_eligible_job")}


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--waves", type=int, default=3)
    ap.add_argument("--every", type=int, default=20)
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--dict-version", type=int, default=11)
    args = ap.parse_args()

    conn = await asyncpg.connect(args.dsn)
    out = {"workload": "gin_churn", "loadavg_start": os.getloadavg(),
           "pg_version": await conn.fetchval("SELECT version()"),
           "waves": []}
    max_sid = await conn.fetchval("SELECT max(skill_id) FROM skill_id_registry")
    for w in range(args.waves):
        before = await sizes(conn)
        wal0 = await wal_state(conn)
        rows = await conn.fetch(
            """SELECT id, job_id, skill_ids_enc_decode(skill_ids_enc) AS skills
                 FROM job_occurrence WHERE skill_ids_enc IS NOT NULL
                ORDER BY id""")
        recs, touched = [], set()
        for i, r in enumerate(rows):
            if i % args.every != (w % args.every):
                continue
            s = set(r["skills"] or [])
            cand = max_sid - (i % 97)
            if s:
                s.discard(min(s))
            if cand not in s:
                s.add(cand)
            elif s:
                s.discard(max(s))
            recs.append((r["id"], sorted(s)))
            touched.add(r["job_id"])
        t0 = time.perf_counter()
        await conn.execute("CREATE TEMP TABLE _churn (id uuid, skill_ids int[])")
        await conn.copy_records_to_table("_churn", records=recs, columns=["id", "skill_ids"])
        await conn.execute(
            """UPDATE job_occurrence o
                  SET skill_ids_enc = skill_ids_enc_encode(c.skill_ids),
                      skill_extraction_state = CASE WHEN cardinality(c.skill_ids) > 0
                                                    THEN 'success' ELSE 'success_none_recognized' END
                 FROM _churn c WHERE o.id = c.id""")
        await conn.execute("DROP TABLE _churn")
        entry = {"wave": w, "occs_refreshed": len(recs), "jobs_touched": len(touched),
                 "refresh_seconds": round(time.perf_counter() - t0, 2),
                 "loadavg": round(os.getloadavg()[0], 3),
                 "wal_refresh": await wal_delta(conn, wal0),
                 "sizes_before": before, "sizes_after_refresh": await sizes(conn)}
        if args.restore:
            wal0 = await wal_state(conn)
            t0 = time.perf_counter()
            async with conn.transaction():
                await conn.execute(
                    "SELECT id FROM job WHERE id = ANY($1) ORDER BY id FOR UPDATE",
                    sorted(touched, key=str))
                await conn.execute(
                    """UPDATE job j SET
                         skill_ids = coalesce(u.union_ids, '{}'), skill_dict_version = $2,
                         skill_provenance_state = 'current',
                         skill_provenance_epoch = j.skill_provenance_epoch + 1,
                         skill_input_fingerprint = decode(md5(j.id::text), 'hex'),
                         skill_match_eligible = (j.is_canonical AND cardinality(coalesce(u.union_ids, '{}')) > 0)
                       FROM job jj
                       LEFT JOIN (SELECT o.job_id,
                                    array_agg(DISTINCT s ORDER BY s) FILTER (WHERE s IS NOT NULL) AS union_ids
                           FROM job_occurrence o
                           LEFT JOIN LATERAL unnest(skill_ids_enc_decode(o.skill_ids_enc)) AS s ON true
                          WHERE o.job_id = ANY($1) AND o.skill_ids_enc IS NOT NULL
                          GROUP BY o.job_id) u ON u.job_id = jj.id
                      WHERE j.id = jj.id AND jj.id = ANY($1)""",
                    sorted(touched, key=str), args.dict_version)
            entry["restore_seconds"] = round(time.perf_counter() - t0, 2)
            entry["wal_restore"] = await wal_delta(conn, wal0)
            entry["sizes_after_restore"] = await sizes(conn)
        out["waves"].append(entry)
    pre = await sizes(conn)
    wal0 = await wal_state(conn)
    t0 = time.perf_counter()
    await conn.execute("VACUUM job")
    await conn.execute("VACUUM job_occurrence")
    out["vacuum_plain"] = {"seconds": round(time.perf_counter() - t0, 2),
                           "wal": await wal_delta(conn, wal0),
                           "sizes_before": pre, "sizes_after": await sizes(conn)}
    pre = await sizes(conn)
    peak = {"db": pre["db"]}
    stop = asyncio.Event()

    async def sampler():
        c2 = await asyncpg.connect(args.dsn)
        while not stop.is_set():
            try:
                peak["db"] = max(peak["db"], await c2.fetchval(
                    "SELECT pg_database_size(current_database())"))
            except Exception:
                pass
            await asyncio.sleep(0.2)
        await c2.close()

    task = asyncio.create_task(sampler())
    wal0 = await wal_state(conn)
    t0 = time.perf_counter()
    await conn.execute("REINDEX INDEX CONCURRENTLY job_skill_ids_gin")
    secs = time.perf_counter() - t0
    stop.set()
    await task
    post = await sizes(conn)
    out["reindex_concurrently"] = {
        "seconds": round(secs, 2), "wal": await wal_delta(conn, wal0),
        "gin_before": pre["gin"], "gin_after": post["gin"],
        "db_before": pre["db"], "db_peak_sampled": peak["db"],
        "workspace_peak_delta_bytes": peak["db"] - pre["db"]}
    out["loadavg_end"] = os.getloadavg()
    print(json.dumps(out, indent=2, default=str))
    await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
