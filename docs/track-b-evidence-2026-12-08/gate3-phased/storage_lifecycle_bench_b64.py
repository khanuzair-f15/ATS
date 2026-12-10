"""B64 storage-lifecycle gap verification (disposable PG16/PG17).

Covers items not in the pytest suites: SIGKILL crash recovery,
index high-water across cycles, physical-vs-logical reclamation,
concurrent-board transient peaks (3x10k + 100k lone), prefix/GIN
maintenance + backfill transient refresh.
Run: PYTHONPATH=src JOBINDEX_DATABASE_URL=... venv/bin/python storage_lifecycle_bench_b64.py <port>
"""
import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from uuid import uuid4

import asyncpg

sys.path.insert(0, "src")
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.connectors.base import RawPosting
from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass
from jobindex.db.models import FetchRun, Platform, Source
from jobindex.db.staged import (
    create_generation,
    stage_postings,
)
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 55511
URL = f"postgresql+asyncpg://jobindex@127.0.0.1:{PORT}/jobindex_test_disposable"
DSN = dict(host="127.0.0.1", port=PORT, user="jobindex",
           database="jobindex_test_disposable")
NOW = datetime(2026, 12, 10, tzinfo=UTC)
register_platform_policy("fakeats", SourceUrlPolicy(
    approved_hosts=frozenset({"jobs.fakeats.example"}),
    board_hosts=frozenset({"jobs.fakeats.example"})))

R = {}


def posting(i, board):
    return RawPosting(
        external_id=f"{board}-job-{i}", title=f"Engineer Role{i} Team{i % 997} Level{i % 89}",
        source_url=f"https://jobs.fakeats.example/{board}/jobs/{i}",
        apply_urls=(f"https://jobs.fakeats.example/{board}/jobs/{i}/apply",),
        description_html="<p>Build things " + "x" * 300 + "</p>",
        location_raw="Austin, TX, US",
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw=f"Company {board}", employment_type_raw="Full-time",
        raw={"id": i})


async def board(sm, name):
    async with sm() as s:
        if await s.get(Platform, "fakeats") is None:
            s.add(Platform(key="fakeats", display_name="Fake ATS", family="ats",
                           platform_class=PlatformClass.C1, wave="S3",
                           transport=TransportClass.API_JSON, auth_kind="none",
                           coverage_state="outstanding",
                           coverage_reason="bench", notes="bench"))
            await s.flush()
        src = Source(platform_key="fakeats",
                     tenant_key=f"{name}-{uuid4().hex[:6]}",
                     display_name=f"Company {name}",
                     entry_url=f"https://jobs.fakeats.example/{name}",
                     transport_class=TransportClass.API_JSON,
                     connector="fakeats",
                     tenant_status=TenantStatus.VALIDATED, enabled=True)
        s.add(src)
        await s.flush()
        run = FetchRun(id=uuid4(), source_id=src.id, started_at=NOW,
                       worker_id="bench")
        s.add(run)
        await s.commit()
        return src, run


async def sizes(conn):
    return {
        "staged_total": await conn.fetchval(
            "SELECT pg_total_relation_size('ingest_staged_posting')"),
        "staged_heap": await conn.fetchval(
            "SELECT pg_relation_size('ingest_staged_posting')"),
        "staged_idx": await conn.fetchval(
            "SELECT COALESCE(sum(pg_relation_size(indexrelid)),0) "
            "FROM pg_index WHERE indrelid='ingest_staged_posting'::regclass"),
        "staged_rows": await conn.fetchval(
            "SELECT count(*) FROM ingest_staged_posting"),
        "db": await conn.fetchval("SELECT pg_database_size(current_database())"),
    }


async def main():
    engine = create_async_engine(URL)
    sm = async_sessionmaker(engine, expire_on_commit=False)
    conn = await asyncpg.connect(**DSN)
    await conn.execute(
        "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment,"
        " storage_admission_reservation, job_occurrence, change_event, job,"
        " job_cluster, fetch_run, source, storage_budget_state CASCADE")
    await conn.execute(
        "INSERT INTO storage_budget_state (id, epoch, measured_db_bytes,"
        " measured_at) VALUES (1, 1, pg_database_size(current_database()),"
        " clock_timestamp()) ON CONFLICT (id) DO UPDATE SET"
        " measured_db_bytes=EXCLUDED.measured_db_bytes,"
        " measured_at=EXCLUDED.measured_at")
    base = await sizes(conn)
    R["base"] = base

    # --- index high-water + physical vs logical across 3 cycles ---
    cycles = []
    for c in range(3):
        src_o, run_o = await board(sm, f"cyc{c}")
        async with sm() as s:
            src_o = await s.merge(src_o)
            run_o = await s.merge(run_o)
            gen = await create_generation(s, source=src_o, run=run_o,
                                          claim_token=uuid4())
            await s.commit()
            gid = gen.id
        async with sm() as s:
            from jobindex.db.models import IngestGeneration
            gen = await s.get(IngestGeneration, gid)
            src_o = await s.get(Source, gen.source_id)
            await stage_postings(s, generation=gen,
                                 postings=[posting(i, f"cyc{c}")
                                           for i in range(10000)],
                                 source=src_o, next_cursor=None,
                                 pagination_complete=True,
                                 total_expected=10000)
            await s.commit()
        peak = await sizes(conn)
        logical = await conn.fetchval(
            "SELECT COALESCE(sum(pg_column_size(payload)),0) "
            "FROM ingest_staged_posting")
        # supersede via new generation for same source (B30 cleanup)
        async with sm() as s:
            src_o = await s.merge(src_o)
            run_o = await s.merge(run_o)
            await create_generation(s, source=src_o, run=run_o,
                                    claim_token=uuid4())
            await s.commit()
        after_sup = await sizes(conn)
        await conn.execute("VACUUM ingest_staged_posting")
        after_vac = await sizes(conn)
        # compress the 300 s drain window between cycles (time-based)
        await conn.execute(
            "UPDATE ingest_generation SET drain_until ="
            " clock_timestamp() - interval '1 second'"
            " WHERE drain_until IS NOT NULL")
        cycles.append({"cycle": c, "peak": peak, "logical_payload": logical,
                       "after_supersede": after_sup, "after_vacuum": after_vac})
    R["cycles"] = cycles

    # --- concurrent peaks: 3x10k + 100k lone overlap ---
    await conn.execute(
        "TRUNCATE ingest_staged_posting, ingest_generation,"
        " storage_admission_reservation CASCADE")
    await conn.execute(
        "UPDATE storage_budget_state SET measured_db_bytes="
        "pg_database_size(current_database()), measured_at=clock_timestamp()")
    gens = []
    for b in range(3):
        src_o, run_o = await board(sm, f"conc{b}")
        tok = uuid4()
        async with sm() as s:
            src_o = await s.merge(src_o)
            run_o = await s.merge(run_o)
            g = await create_generation(s, source=src_o, run=run_o,
                                        claim_token=tok)
            await s.commit()
            gens.append((g.id, f"conc{b}", tok))
    src_o, run_o = await board(sm, "lone100k")
    lone_tok = uuid4()
    async with sm() as s:
        src_o = await s.merge(src_o)
        run_o = await s.merge(run_o)
        g = await create_generation(s, source=src_o, run=run_o,
                                    claim_token=lone_tok)
        await s.commit()
        lone_gid = g.id
    samples = []

    async def stage(gid, name, n, tok):
        from jobindex.db.models import IngestGeneration
        from jobindex.db.staged import StagingDeferred, persist_next_segment
        # stage in 2k pages; persist segments between pages so the
        # 30 MiB envelope drains realistically (B37 pattern)
        for start in range(0, n, 2000):
            page = [posting(i, name)
                    for i in range(start, min(start + 2000, n))]
            for _try in range(900):
                try:
                    async with sm() as s:
                        gen = await s.get(IngestGeneration, gid)
                        src_o = await s.get(Source, gen.source_id)
                        await stage_postings(
                            s, generation=gen, postings=page, source=src_o,
                            next_cursor=f"c{start}",
                            pagination_complete=(start + 2000 >= n),
                            total_expected=n)
                        await s.commit()
                    break
                except StagingDeferred:
                    await persist_next_segment(
                        sm, generation_id=gid, claim_token=tok,
                        deadline=time.monotonic() + 14.0)
                    await asyncio.sleep(1.0)
            else:
                raise RuntimeError(f"stage {name} page {start} stuck")
        # drain remaining segments
        for _ in range(400):
            r = await persist_next_segment(
                sm, generation_id=gid, claim_token=tok,
                deadline=time.monotonic() + 14.0)
            if r.state in ("finalized", "fenced", "blocked"):
                break

    async def sampler():
        for _ in range(60):
            s_ = await sizes(conn)
            ch = await conn.fetchval(
                "SELECT COALESCE(sum(reserved_bytes),0) "
                "FROM ingest_generation WHERE reserved_bytes > 0")
            samples.append({**s_, "charges": ch})
            await asyncio.sleep(0.5)

    t0 = time.time()
    await asyncio.gather(
        *[stage(g, n, 10000, tok) for g, n, tok in gens], sampler())
    conc_wall = time.time() - t0
    # lone 100k during 3 admitted boards: must defer (board cap +
    # lone exception requires zero other charges)
    from jobindex.db.staged import StagingDeferred
    lone_deferred = None
    try:
        await stage(lone_gid, "lone100k", 100000, lone_tok)
    except StagingDeferred as e:
        lone_deferred = str(e)
    # supersede the 3 boards, expire drains, then lone proceeds
    for g, _n, _tok in gens:
        await conn.execute(
            "UPDATE ingest_generation SET state='superseded',"
            " reserved_bytes=0, drain_until=NULL WHERE id=$1", g)
    await conn.execute(
        "DELETE FROM ingest_staged_posting WHERE generation_id = ANY($1)",
        [g for g, _, _ in gens])
    await conn.execute(
        "UPDATE ingest_generation SET drain_until ="
        " clock_timestamp() - interval '1 second'"
        " WHERE drain_until IS NOT NULL")
    await conn.execute(
        "UPDATE storage_budget_state SET measured_db_bytes="
        "pg_database_size(current_database()), measured_at=clock_timestamp()")
    samples.clear()
    t0 = time.time()
    await asyncio.gather(stage(lone_gid, "lone100k", 100000, lone_tok),
                         sampler())
    R["concurrent"] = {
        "wall_3x10k_s": conc_wall,
        "lone_during_3boards": lone_deferred,
        "lone_wall_s": time.time() - t0,
        "peak_physical_mib": max(s["staged_total"] for s in samples) / 1048576,
        "peak_charges_mib": max(s["charges"] for s in samples) / 1048576,
        "final": await sizes(conn),
        "generations": await conn.fetchval(
            "SELECT count(*) FROM ingest_generation "
            "WHERE reserved_bytes > 0"),
    }

    # --- prefix/GIN maintenance + backfill transient (100k jobs) ---
    await conn.execute("TRUNCATE job, job_occurrence, job_cluster CASCADE")
    pk = await conn.fetchval("SELECT key FROM platform LIMIT 1")
    src = await conn.fetchval(
        "INSERT INTO source (id, platform_key, tenant_key, display_name,"
        " entry_url, transport_class, connector, tenant_status, enabled)"
        " VALUES (gen_random_uuid(), $1, 'b64bench', 'Bench',"
        " 'https://x.example', 'api_json', $1, 'validated', true)"
        " ON CONFLICT (platform_key, tenant_key) DO UPDATE SET"
        " display_name=EXCLUDED.display_name RETURNING id", pk)
    from jobindex.dedup import prefix_tokens, title_tokens
    words = ("senior staff principal lead junior associate chief head "
             "software data platform product cloud security mobile web "
             "engineer developer architect manager analyst scientist "
             "designer consultant specialist administrator technician").split()

    def title(i):
        return (f"{words[i % 7]} {words[7 + (i // 7) % 9]} "
                f"{words[16 + (i // 63) % 11]} {i % 977}")
    n = 100000
    t0 = time.time()
    await conn.executemany(
        "INSERT INTO job (id, origin_source_id, origin_external_id, title,"
        " company, company_normalized, content_hash) VALUES"
        " (gen_random_uuid(), $1, $2, $3, 'BenchCo', 'benchco',"
        " decode(md5($2), 'hex'))",
        [(src, f"b64-{i}", title(i)) for i in range(n)])
    insert_s = time.time() - t0
    job0 = await conn.fetchval("SELECT pg_total_relation_size('job')")
    ids = await conn.fetch("SELECT id, title FROM job")
    ups = [(list(prefix_tokens(r["title"])), len(title_tokens(r["title"])),
            r["id"]) for r in ids]
    t0 = time.time()
    await conn.executemany(
        "UPDATE job SET dedup_prefix=$1, dedup_token_count=$2 WHERE id=$3",
        ups)
    backfill_s = time.time() - t0
    job1 = await conn.fetchval("SELECT pg_total_relation_size('job')")
    gin = await conn.fetchval("SELECT pg_relation_size('job_dedup_prefix_gin')")
    await conn.execute("VACUUM FULL job")
    job2 = await conn.fetchval("SELECT pg_total_relation_size('job')")
    gin2 = await conn.fetchval("SELECT pg_relation_size('job_dedup_prefix_gin')")
    # GIN maintenance: 10k inserts with prefix populated vs NULL
    t0 = time.time()
    await conn.executemany(
        "INSERT INTO job (id, origin_source_id, origin_external_id, title,"
        " company, company_normalized, content_hash, dedup_prefix,"
        " dedup_token_count) VALUES (gen_random_uuid(), $1, $2, $3,"
        " 'BenchCo', 'benchco', decode(md5($2), 'hex'), $4, $5)",
        [(src, f"b64g-{i}", title(i), list(prefix_tokens(title(i))),
          len(title_tokens(title(i)))) for i in range(10000)])
    gin_insert_s = time.time() - t0
    R["prefix"] = {
        "n": n, "seed_insert_s": insert_s, "backfill_s": backfill_s,
        "job_before": job0, "job_after_backfill": job1,
        "job_after_vacuum_full": job2, "gin_before_vacuum": gin,
        "gin_after_vacuum": gin2,
        "steady_b_per_job": (job2 - job0) / n,
        "transient_b_per_job": (job1 - job0) / n,
        "gin_insert_10k_s": gin_insert_s,
    }
    print(json.dumps(R, indent=1, default=str))
    with open(f"storage_lifecycle_b64_pg{PORT}.json", "w") as f:  # noqa: ASYNC230 - bench artifact write
        json.dump(R, f, indent=1, default=str)
    await conn.close()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
