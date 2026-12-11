"""E-R10 combined-peak workload: Track C epoch-publish + dictionary-flip.

Standalone (asyncpg only). Run against a disposable/integrated DB at
0034_c_skill_evidence with dictionary v11 active and a populated
corpus. Measures, per publish cycle and for one dictionary flip:
WAL bytes (pg_stat_wal + LSN diff), wall ms, stale-marked jobs, and
two-epoch retention state. Prints one JSON object.

Usage:
  python epoch_publish_workload.py --dsn postgresql://postgres@127.0.0.1:PORT/DB \
      --cycles 20 [--flip] [--dict-version 11] [--flip-to 12]

Expected figures (Track C Gate 5, disposable PG16/17, see
E_HANDOFF_GATE5.md section 6): publish WAL by LSN difference mean
1,975 B/cycle PG16 (min 1,888, max 2,800) / 2,388 B/cycle PG17
(min 1,888, max 11,024) over 20 cycles — pg_stat_wal delta reads 0
per cycle (counters flush lazily), so judge by lsn_diff_bytes;
latency fsync-bound, contention-labelled. Dictionary flip WAL
scales with the stale-marked job count (job-row rewrite per
stale-marked job): 560,055,362 B at 125K / 1,999,424,035 B at 500K
(PG16); recompute-restore 490,107,791 B at 125K / 2,730,730,776 B
at 500K.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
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


async def publish_epoch(conn, dict_version, ep, eligible):
    fp = hashlib.sha256(f"er10-ep{dict_version}-{ep}".encode()).digest()
    async with conn.transaction():
        await conn.execute(
            """INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,
                 input_fingerprint, permission_fingerprint, df_vector_hash,
                 eligible_job_count, trigger_kind)
               VALUES ($1,$2,'building',$3,$3,$3,$4,'freshness_refresh')""",
            dict_version, ep, fp, eligible)
        await conn.execute(
            """UPDATE skill_weights_epoch SET weights_artifact_sha256=$3,
                 weights_format_version=1
               WHERE dict_version=$1 AND weights_epoch=$2""",
            dict_version, ep,
            hashlib.sha256(f"er10-weights-{dict_version}-{ep}".encode()).hexdigest())
        await conn.execute(
            "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now() "
            "WHERE dict_version=$1 AND status='current'", dict_version)
        await conn.execute(
            "UPDATE skill_weights_epoch SET status='current' "
            "WHERE dict_version=$1 AND weights_epoch=$2", dict_version, ep)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--cycles", type=int, default=20)
    ap.add_argument("--dict-version", type=int, default=11)
    ap.add_argument("--flip", action="store_true",
                    help="also flip active dictionary to --flip-to and back")
    ap.add_argument("--flip-to", type=int, default=12)
    args = ap.parse_args()

    conn = await asyncpg.connect(args.dsn)
    out = {"workload": "epoch_publish", "loadavg_start": os.getloadavg(),
           "pg_version": await conn.fetchval("SELECT version()")}
    eligible = await conn.fetchval("SELECT count(*) FROM match_eligible_job")
    start_ep = await conn.fetchval(
        "SELECT coalesce(max(weights_epoch),0) FROM skill_weights_epoch "
        "WHERE dict_version=$1", args.dict_version)
    cycles = []
    for i in range(1, args.cycles + 1):
        wal0 = await wal_state(conn)
        t0 = time.perf_counter()
        await publish_epoch(conn, args.dict_version, start_ep + i, eligible)
        cycles.append({"epoch": start_ep + i,
                       "ms": round((time.perf_counter() - t0) * 1000, 2),
                       "loadavg": round(os.getloadavg()[0], 3),
                       "wal": await wal_delta(conn, wal0)})
    wals = [c["wal"]["wal_bytes_delta"] for c in cycles]
    out["publish_cycles"] = cycles
    out["publish_summary"] = {
        "wal_bytes_per_publish_mean": round(sum(wals) / len(wals)),
        "wal_bytes_per_publish_min": min(wals), "wal_bytes_per_publish_max": max(wals),
        "servable_undropped": await conn.fetchval(
            "SELECT count(*) FROM skill_weights_epoch WHERE dict_version=$1 "
            "AND dropped_at IS NULL AND status IN ('current','superseded')",
            args.dict_version),
        "epoch_table_bytes": await conn.fetchval(
            "SELECT pg_total_relation_size('skill_weights_epoch')")}
    if args.flip:
        wal0 = await wal_state(conn)
        t0 = time.perf_counter()
        async with conn.transaction():
            await conn.execute(
                "UPDATE skill_dictionary_version SET status='superseded', "
                "superseded_at=now() WHERE dict_version=$1", args.dict_version)
            await conn.execute(
                "UPDATE skill_dictionary_version SET status='active', "
                "activated_at=now() WHERE dict_version=$1", args.flip_to)
        out["flip"] = {"to": args.flip_to,
                       "seconds": round(time.perf_counter() - t0, 2),
                       "wal": await wal_delta(conn, wal0),
                       "stale_after": await conn.fetchval(
                           "SELECT count(*) FROM job WHERE skill_provenance_state='stale'"),
                       "eligible_after": await conn.fetchval(
                           "SELECT count(*) FROM match_eligible_job")}
        wal0 = await wal_state(conn)
        t0 = time.perf_counter()
        async with conn.transaction():
            await conn.execute(
                "UPDATE skill_dictionary_version SET status='superseded', "
                "superseded_at=now() WHERE dict_version=$1", args.flip_to)
            await conn.execute(
                "UPDATE skill_dictionary_version SET status='active', "
                "activated_at=now() WHERE dict_version=$1", args.dict_version)
        out["flip_back"] = {"seconds": round(time.perf_counter() - t0, 2),
                            "wal": await wal_delta(conn, wal0),
                            "stale_after": await conn.fetchval(
                                "SELECT count(*) FROM job WHERE skill_provenance_state='stale'"),
                            "note": "re-activation does not auto-restore currency; "
                                    "recompute-restore is a separate workload "
                                    "(see gin_churn_workload.py --restore)"}
    out["loadavg_end"] = os.getloadavg()
    print(json.dumps(out, indent=2, default=str))
    await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
