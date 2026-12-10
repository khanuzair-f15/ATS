"""B55 prefix-index cost measurement (disposable PG16).

Seeds N jobs (25k, 100k) with NULL dedup_prefix, then measures:
backfill UPDATE time (compute prefix_tokens per title in Python,
batched), GIN index size + column storage (pg_total_relation_size
delta), index rebuild time/size, jobs displaced at 2451 B/job (B30).
Run: PYTHONPATH=src venv/bin/python prefix_bench_b55.py
"""
import asyncio
import json
import sys
import time

import asyncpg

sys.path.insert(0, "src")
from jobindex.dedup import prefix_tokens, title_tokens

DSN = dict(host="127.0.0.1", port=55489, user="jobindex",
           database="jobindex_test_disposable")
WORDS = ("senior staff principal lead junior associate chief head "
         "software data platform product cloud security mobile web "
         "engineer developer architect manager analyst scientist "
         "designer consultant specialist administrator technician").split()


def title(i):
    return (f"{WORDS[i % 7]} {WORDS[7 + (i // 7) % 9]} "
            f"{WORDS[16 + (i // 63) % 11]} {i % 977}")


async def measure(n):
    conn = await asyncpg.connect(**DSN)
    await conn.execute("TRUNCATE job, job_occurrence, job_cluster CASCADE")
    pk = await conn.fetchval("SELECT key FROM platform LIMIT 1")
    src = await conn.fetchval(
        "INSERT INTO source (id, platform_key, tenant_key, display_name,"
        " entry_url, transport_class, connector, tenant_status, enabled)"
        " VALUES (gen_random_uuid(), $1, 'bench' || $2::text, 'Bench',"
        " 'https://x.example', 'api_json', $1, 'validated', true)"
        " ON CONFLICT (platform_key, tenant_key)"
        " DO UPDATE SET display_name = EXCLUDED.display_name RETURNING id",
        pk, str(n))
    t0 = time.time()
    rows = [(src, f"bench-{i}", title(i)) for i in range(n)]
    await conn.executemany(
        "INSERT INTO job (id, origin_source_id, origin_external_id, title,"
        " company, company_normalized, content_hash)"
        " VALUES (gen_random_uuid(), $1, $2, $3, 'BenchCo', 'benchco',"
        " decode(md5($2), 'hex'))", rows)
    seed_s = time.time() - t0
    size0 = await conn.fetchval("SELECT pg_total_relation_size('job')")
    idx0 = await conn.fetchval(
        "SELECT pg_relation_size('job_dedup_prefix_gin')")
    ids = await conn.fetch("SELECT id, title FROM job")
    t0 = time.time()
    updates = [(list(prefix_tokens(r["title"])),
                len(title_tokens(r["title"])), r["id"]) for r in ids]
    compute_s = time.time() - t0
    t0 = time.time()
    async with conn.transaction():
        await conn.executemany(
            "UPDATE job SET dedup_prefix=$1, dedup_token_count=$2 WHERE id=$3",
            updates)
    backfill_s = time.time() - t0
    size1 = await conn.fetchval("SELECT pg_total_relation_size('job')")
    idx1 = await conn.fetchval(
        "SELECT pg_relation_size('job_dedup_prefix_gin')")
    await conn.execute("DROP INDEX job_dedup_prefix_gin")
    t0 = time.time()
    await conn.execute(
        "CREATE INDEX job_dedup_prefix_gin ON job USING gin (dedup_prefix)")
    build_s = time.time() - t0
    idx2 = await conn.fetchval(
        "SELECT pg_relation_size('job_dedup_prefix_gin')")
    await conn.execute("VACUUM job")
    size2 = await conn.fetchval("SELECT pg_total_relation_size('job')")
    await conn.close()
    return {
        "n": n, "seed_s": round(seed_s, 2),
        "prefix_compute_s": round(compute_s, 2),
        "backfill_update_s": round(backfill_s, 2),
        "relation_bytes_before": size0,
        "relation_bytes_after_backfill": size1,
        "relation_bytes_after_vacuum": size2,
        "index_bytes_empty": idx0,
        "index_bytes_after_backfill": idx1,
        "index_bytes_rebuilt": idx2,
        "index_build_s": round(build_s, 2),
        "steady_bytes_per_job": round((size2 - size0) / n, 1),
        "jobs_displaced_steady": round((size2 - size0) / 2451),
        "jobs_displaced_peak": round((size1 - size0) / 2451),
    }


async def main():
    out = [await measure(n) for n in (25000, 100000)]
    print(json.dumps(out, indent=2))


asyncio.run(main())
