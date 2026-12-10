"""Staging physical-storage measurement (JI-PROMPT-2026-12-08-01, B30).

Measures ingest_staged_posting + ingest_generation physical size
(pg_total_relation_size: heap + indexes + toast) vs logical payload,
post-finalization retention/reuse, abandoned-generation orphans,
concurrent staging peaks, and storage-admission deferral bounds.

Usage: JOBINDEX_DATABASE_URL=... python staging_storage_bench.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

for _v in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
           "all_proxy", "ALL_PROXY", "no_proxy", "NO_PROXY"):
    os.environ.pop(_v, None)

sys.path.insert(0, str(Path(__file__).parent))
from phased_bench import NOW, _factory, _posting  # noqa: E402
from sqlalchemy import func, select, text  # noqa: E402

from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass  # noqa: E402
from jobindex.db.models import (  # noqa: E402
    FetchRun,
    IngestGeneration,
    IngestStagedPosting,
    Job,
    Platform,
    Source,
)
from jobindex.db.staged import create_generation, persist_next_segment, stage_postings  # noqa: E402

OUT = Path(__file__).parent
SIZE = 10_000
MIB = 1024 * 1024


async def _sizes(s) -> dict:
    row = (await s.execute(text(
        "SELECT pg_total_relation_size('ingest_staged_posting'), "
        "pg_relation_size('ingest_staged_posting'), "
        "pg_indexes_size('ingest_staged_posting'), "
        "pg_total_relation_size('ingest_generation'), "
        "pg_relation_size('ingest_generation'), "
        "pg_indexes_size('ingest_generation'), "
        "pg_total_relation_size('job')"
    ))).one()
    stats = (await s.execute(text(
        "SELECT n_live_tup, n_dead_tup, last_autovacuum IS NOT NULL "
        "FROM pg_stat_user_tables WHERE relname='ingest_staged_posting'"
    ))).one()
    logical = (await s.execute(text(
        "SELECT count(*), coalesce(sum(pg_column_size(payload)),0), "
        "coalesce(sum(pg_column_size(content_hash)),0) FROM ingest_staged_posting"
    ))).one()
    return {
        "staged_total_b": int(row[0]), "staged_heap_b": int(row[1]),
        "staged_indexes_b": int(row[2]),
        "generation_total_b": int(row[3]), "generation_heap_b": int(row[4]),
        "generation_indexes_b": int(row[5]),
        "job_total_b": int(row[6]),
        "staged_live_tup": int(stats[0]), "staged_dead_tup": int(stats[1]),
        "autovacuum_ran": bool(stats[2]),
        "staged_rows": int(logical[0]),
        "logical_payload_b": int(logical[1]),
        "logical_hash_b": int(logical[2]),
    }


async def _make_source(s, name: str) -> Source:
    if await s.get(Platform, "fakeats") is None:
        s.add(Platform(
            key="fakeats", display_name="Fake ATS", family="ats",
            platform_class=PlatformClass.C1, wave="S3",
            transport=TransportClass.API_JSON, auth_kind="none",
            coverage_state="outstanding", coverage_reason="bench", notes="bench",
        ))
        await s.flush()
    source = Source(
        platform_key="fakeats", tenant_key=f"{name}-{uuid4().hex[:8]}",
        display_name="Acme Inc", entry_url="https://jobs.fakeats.example/acme",
        transport_class=TransportClass.API_JSON, connector="fakeats",
        tenant_status=TenantStatus.VALIDATED, enabled=True,
    )
    s.add(source)
    await s.flush()
    return source


async def _stage_full(factory, source, size, token, scenario="initial"):
    async with factory() as s:
        async with s.begin():
            run = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW, worker_id="bench")
            s.add(run)
            await s.flush()
            gen = await create_generation(s, source=source, run=run, claim_token=token)
            page = 500
            for start in range(0, size, page):
                postings = [_posting(i, scenario) for i in range(start, min(start + page, size))]
                await stage_postings(
                    s, generation=gen, postings=postings, source=source,
                    next_cursor=None if start + page >= size else str(start + page),
                    pagination_complete=start + page >= size, total_expected=size,
                )
            return gen.id


async def _drain(factory, gen_id, token, max_segments=400, **kw):
    states = []
    for _ in range(max_segments):
        seg = await persist_next_segment(
            factory, generation_id=gen_id, claim_token=token,
            deadline=time.monotonic() + 15.0, **kw,
        )
        states.append(seg.state)
        if seg.state in ("finalized", "deferred", "fenced", "incomplete"):
            return seg.state, states
    return "loop-exhausted", states


async def _vacuum(full: bool = False):
    from sqlalchemy.ext.asyncio import create_async_engine
    engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
    async with engine.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text(
            "VACUUM FULL ingest_staged_posting" if full else "VACUUM ingest_staged_posting"))
    await engine.dispose()


async def _truncate(factory):
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
                "job_occurrence, change_event, job, job_cluster, fetch_run, source CASCADE"
            ))


async def _main() -> None:
    factory = _factory()
    results: dict = {"size": SIZE}
    token = uuid4()

    def save():
        (OUT / "staging_storage_results.json").write_text(json.dumps(results, indent=1))

    await _truncate(factory)
    await _vacuum(full=True)

    # (a) peak physical size at full staging + mid-drain.
    async with factory() as s:
        async with s.begin():
            source = await _make_source(s, "main")
    async with factory() as s:
        results["empty"] = await _sizes(s)
    gen1 = await _stage_full(factory, source, SIZE, token)
    async with factory() as s:
        results["peak_full_staging"] = await _sizes(s)
    seg = await persist_next_segment(factory, generation_id=gen1, claim_token=token,
                                     deadline=time.monotonic() + 15.0)
    async with factory() as s:
        results["mid_drain_after_1_segment"] = await _sizes(s)
    state, _ = await _drain(factory, gen1, token)
    results["run1_final_state"] = state
    async with factory() as s:
        results["after_finalize_pre_vacuum"] = await _sizes(s)
        jobs = await s.scalar(select(func.count()).select_from(Job))
    results["jobs_after_run1"] = int(jobs)
    job_bytes_per_job = results["after_finalize_pre_vacuum"]["job_total_b"] / max(jobs, 1)
    results["job_bytes_per_job"] = job_bytes_per_job
    peak = (results["peak_full_staging"]["staged_total_b"]
            + results["peak_full_staging"]["generation_total_b"])
    results["peak_staging_physical_b"] = peak
    results["peak_jobs_displaced"] = peak / job_bytes_per_job
    results["peak_mib"] = peak / MIB

    save()
    # (b) vacuum + reuse: second identical 10,000 run.
    await _vacuum()
    async with factory() as s:
        results["after_vacuum"] = await _sizes(s)
    gen2 = await _stage_full(factory, source, SIZE, token)
    async with factory() as s:
        results["run2_peak_full_staging"] = await _sizes(s)
    state2, _ = await _drain(factory, gen2, token)
    results["run2_final_state"] = state2
    await _vacuum()
    async with factory() as s:
        results["run2_after_vacuum"] = await _sizes(s)
    await _vacuum(full=True)
    async with factory() as s:
        results["after_vacuum_full"] = await _sizes(s)

    save()
    # (c) abandoned generation: stage, persist 2 segments, worker dies;
    # a new generation supersedes it.
    await _truncate(factory)
    async with factory() as s:
        async with s.begin():
            source = await _make_source(s, "abandoned")
    gen_a = await _stage_full(factory, source, SIZE, token)
    for _ in range(2):
        await persist_next_segment(factory, generation_id=gen_a, claim_token=token,
                                   deadline=time.monotonic() + 15.0)
    async with factory() as s:
        results["abandoned_before_supersede"] = await _sizes(s)
        orphan = await s.scalar(
            select(func.count()).select_from(IngestStagedPosting)
            .where(IngestStagedPosting.generation_id == gen_a))
    results["abandoned_rows_before_supersede"] = int(orphan)
    gen_b = await _stage_full(factory, source, SIZE, token)  # supersedes gen_a
    async with factory() as s:
        results["after_supersede_new_gen_staged"] = await _sizes(s)
        orphan_after = await s.scalar(
            select(func.count()).select_from(IngestStagedPosting)
            .where(IngestStagedPosting.generation_id == gen_a))
        gen_a_state = (await s.get(IngestGeneration, gen_a)).state
    results["abandoned_rows_after_supersede"] = int(orphan_after)
    results["abandoned_gen_state"] = gen_a_state
    state_b, _ = await _drain(factory, gen_b, token)
    results["superseding_gen_final_state"] = state_b
    async with factory() as s:
        results["after_superseding_finalize"] = await _sizes(s)
        orphan_final = await s.scalar(
            select(func.count()).select_from(IngestStagedPosting)
            .where(IngestStagedPosting.generation_id == gen_a))
    results["abandoned_rows_after_superseding_finalize"] = int(orphan_final)

    save()
    # (d) concurrent staging: 3 sources x 10,000 staged before any drain.
    await _truncate(factory)
    sources = []
    for i in range(3):
        async with factory() as s:
            async with s.begin():
                sources.append(await _make_source(s, f"conc{i}"))
    gens = [await _stage_full(factory, src, SIZE, token) for src in sources]
    async with factory() as s:
        results["concurrent_3x_peak"] = await _sizes(s)
    conc_peak = (results["concurrent_3x_peak"]["staged_total_b"]
                 + results["concurrent_3x_peak"]["generation_total_b"])
    results["concurrent_peak_mib"] = conc_peak / MIB
    results["concurrent_jobs_displaced"] = conc_peak / job_bytes_per_job
    for g in gens:
        await _drain(factory, g, token)
    async with factory() as s:
        results["concurrent_after_all_finalized"] = await _sizes(s)

    save()
    # (e) storage admission closed: repeated segment calls + repeated
    # generation cycles must not accumulate staged rows unboundedly.
    await _truncate(factory)
    async with factory() as s:
        async with s.begin():
            source = await _make_source(s, "deferred")

    async def closed(session, src, n_new):
        return False

    gen_d = await _stage_full(factory, source, SIZE, token)
    defer_states = []
    for _ in range(5):
        seg = await persist_next_segment(
            factory, generation_id=gen_d, claim_token=token,
            deadline=time.monotonic() + 15.0, storage_admission=closed)
        defer_states.append((seg.state, seg.detail))
    async with factory() as s:
        results["deferred_after_5_calls"] = await _sizes(s)
    results["defer_call_states"] = defer_states
    # Next scheduled run supersedes the deferred generation and re-stages.
    gen_d2 = await _stage_full(factory, source, SIZE, token)
    async with factory() as s:
        results["deferred_after_supersede_cycle"] = await _sizes(s)
        rows_d = await s.scalar(select(func.count()).select_from(IngestStagedPosting)
                                .where(IngestStagedPosting.generation_id == gen_d))
        rows_d2 = await s.scalar(select(func.count()).select_from(IngestStagedPosting)
                                 .where(IngestStagedPosting.generation_id == gen_d2))
    results["deferred_old_gen_rows"] = int(rows_d)
    results["deferred_new_gen_rows"] = int(rows_d2)
    # Admission opens: new generation drains fully.
    state_d2, _ = await _drain(factory, gen_d2, token)
    results["deferred_recovery_final_state"] = state_d2
    async with factory() as s:
        results["deferred_after_recovery"] = await _sizes(s)

    (OUT / "staging_storage_results.json").write_text(json.dumps(results, indent=1))
    print(json.dumps({k: results[k] for k in (
        "peak_mib", "peak_jobs_displaced", "job_bytes_per_job",
        "run1_final_state", "run2_final_state",
        "abandoned_rows_before_supersede", "abandoned_rows_after_supersede",
        "abandoned_rows_after_superseding_finalize",
        "concurrent_peak_mib", "concurrent_jobs_displaced",
        "deferred_old_gen_rows", "deferred_new_gen_rows",
        "deferred_recovery_final_state")}, indent=1))


if __name__ == "__main__":
    asyncio.run(_main())
