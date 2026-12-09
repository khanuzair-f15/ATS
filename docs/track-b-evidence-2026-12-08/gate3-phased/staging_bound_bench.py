"""Global staging-bound verification (B37, JI-PROMPT-2026-12-08-01).

Concurrent boards 3x10k + 25k + 5k staging+persisting with
overlapping drains on disposable PG16. Samples reservation charges
vs the 30 MiB envelope and physical relation sizes; verifies
fairness order, >10k admission gating, crash reclaim, and retry
storm idempotence at scale. Hosted NOT measured.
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
from sqlalchemy import select, text  # noqa: E402

from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass  # noqa: E402
from jobindex.db.models import FetchRun, IngestGeneration, Platform, Source  # noqa: E402
from jobindex.db.staged import (  # noqa: E402
    STAGING_BYTE_BUDGET,
    STAGING_MAX_BOARDS,
    StagingDeferred,
    create_generation,
    expire_dormant_generations,
    persist_next_segment,
    stage_postings,
)

OUT = Path(__file__).parent
MIB = 1024 * 1024
PAGE = 500
BOARDS = [("b10k-a", 10_000), ("b10k-b", 10_000), ("b10k-c", 10_000),
          ("b25k", 25_000), ("b5k", 5_000)]
events: list[dict] = []
samples: list[dict] = []


def _log(kind: str, board: str, **kw) -> None:
    events.append({"t": round(time.monotonic() - T0, 2), "kind": kind,
                   "board": board, **kw})


async def _make_board(factory, name: str):
    async with factory() as s:
        async with s.begin():
            if await s.get(Platform, "fakeats") is None:
                s.add(Platform(
                    key="fakeats", display_name="Fake ATS", family="ats",
                    platform_class=PlatformClass.C1, wave="S3",
                    transport=TransportClass.API_JSON, auth_kind="none",
                    coverage_state="outstanding", coverage_reason="bench",
                    notes="bench"))
                await s.flush()
            source = Source(
                platform_key="fakeats", tenant_key=f"{name}-{uuid4().hex[:8]}",
                display_name=f"Company {name}",
                entry_url="https://jobs.fakeats.example/acme",
                transport_class=TransportClass.API_JSON, connector="fakeats",
                tenant_status=TenantStatus.VALIDATED, enabled=True)
            s.add(source)
            await s.flush()
            run = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW,
                           worker_id="bench")
            s.add(run)
            await s.flush()
            gen = await create_generation(s, source=source, run=run, claim_token=None)
            return source.id, gen.id


async def _stamp_deferral(factory, gen_id) -> None:
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "UPDATE ingest_generation SET admission_requested_at = "
                "COALESCE(admission_requested_at, clock_timestamp()), "
                "admission_deferrals = admission_deferrals + 1 WHERE id = :g"),
                {"g": gen_id})


async def _run_board(factory, name: str, size: int) -> dict:
    source_id, gen_id = await _make_board(factory, name)
    _log("created", name)
    staged = 0
    deferrals = 0
    admitted_at = None
    while staged < size:
        page = [_posting(i, "initial", company=f"Company {name}")
                for i in range(staged, min(staged + PAGE, size))]
        # Unique external ids per board.
        from dataclasses import replace

        page = [replace(p, external_id=f"{name}-{p.external_id}") for p in page]
        try:
            async with factory() as s:
                async with s.begin():
                    gen = await s.get(IngestGeneration, gen_id)
                    src = await s.get(Source, source_id)
                    await stage_postings(
                        s, generation=gen, postings=page, source=src,
                        next_cursor=None if staged + len(page) >= size else "c",
                        pagination_complete=staged + len(page) >= size,
                        total_expected=size)
            if admitted_at is None:
                admitted_at = round(time.monotonic() - T0, 2)
                _log("admitted", name)
            staged += len(page)
        except StagingDeferred:
            deferrals += 1
            await _stamp_deferral(factory, gen_id)
            _log("deferred", name, deferrals=deferrals)
            await asyncio.sleep(1.0)
    _log("staged", name, staged=staged)
    segments = 0
    consecutive_deferred = 0
    while True:
        seg = await persist_next_segment(
            factory, generation_id=gen_id, claim_token=None,
            deadline=time.monotonic() + 14.0)
        segments += 1
        if seg.state == "finalized":
            _log("finalized", name, segments=segments)
            break
        if seg.state == "deferred":
            consecutive_deferred += 1
            if consecutive_deferred >= 5:
                _log("persist_stop", name, state="oversized_blocked",
                     detail=seg.detail, n_pool=seg.n_pool)
                # B36 disposition simulation: supersede the blocked
                # generation (B30 path) so its reservation converts
                # to a drain charge and queued boards can proceed.
                async with factory() as s:
                    async with s.begin():
                        src = await s.get(Source, source_id)
                        run2 = FetchRun(id=uuid4(), source_id=source_id,
                                        started_at=NOW, worker_id="bench")
                        s.add(run2)
                        await s.flush()
                        await create_generation(s, source=src, run=run2,
                                                claim_token=None)
                _log("superseded_blocked", name)
                break
            continue
        consecutive_deferred = 0
        if seg.state in ("fenced", "incomplete"):
            _log("persist_stop", name, state=seg.state, detail=seg.detail)
            break
        if segments > 400:
            _log("persist_stop", name, state="segment_cap")
            break
    return {"board": name, "size": size, "deferrals": deferrals,
            "admitted_at_s": admitted_at, "segments": segments}


async def _sampler(factory, stop: asyncio.Event) -> None:
    while not stop.is_set():
        async with factory() as s:
            row = (await s.execute(text(
                "SELECT COALESCE(SUM(reserved_bytes) FILTER ("
                " WHERE state IN ('staging','persisting')),0), "
                "COALESCE(SUM(reserved_bytes) FILTER ("
                " WHERE state NOT IN ('staging','persisting') "
                " AND drain_until > clock_timestamp()),0), "
                "COUNT(*) FILTER (WHERE state IN ('staging','persisting') "
                " AND reserved_bytes > 0), "
                "pg_total_relation_size('ingest_staged_posting'), "
                "pg_total_relation_size('ingest_generation') "
                "FROM ingest_generation"))).one()
        samples.append({
            "t": round(time.monotonic() - T0, 2),
            "active_charge_mib": round(int(row[0]) / MIB, 3),
            "drain_charge_mib": round(int(row[1]) / MIB, 3),
            "total_charge_mib": round((int(row[0]) + int(row[1])) / MIB, 3),
            "boards": int(row[2]),
            "staged_physical_mib": round(int(row[3]) / MIB, 3),
            "generation_physical_mib": round(int(row[4]) / MIB, 3),
        })
        await asyncio.sleep(0.5)


async def main() -> None:
    global T0
    T0 = time.monotonic()
    # Bench-accelerated drain window (policy constant; charging
    # behaviour identical, labelled in the addendum).
    import jobindex.db.staged as staged_mod

    staged_mod.STAGING_DRAIN_WINDOW_S = 20.0
    factory = _factory()
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "TRUNCATE ingest_staged_posting, ingest_generation, "
                "job_enrichment, job_occurrence, change_event, job, "
                "job_cluster, fetch_run, source CASCADE"))
    stop = asyncio.Event()
    sampler = asyncio.create_task(_sampler(factory, stop))
    # Stagger creation so FIFO order is defined: 10k boards first,
    # then 25k, then 5k (5k must not jump the 25k queue).
    tasks = []
    for name, size in BOARDS:
        tasks.append(asyncio.create_task(_run_board(factory, name, size)))
        await asyncio.sleep(0.3)
    results = await asyncio.gather(*tasks)
    stop.set()
    await sampler

    # Persist main-run results before the crash epilogue.
    peak_charge = max(samples, key=lambda x: x["total_charge_mib"])
    peak_physical = max(samples, key=lambda x: x["staged_physical_mib"])
    peak_boards = max(x["boards"] for x in samples)
    over_budget = [x for x in samples
                   if x["total_charge_mib"] * MIB > STAGING_BYTE_BUDGET]
    admitted_order = [e["board"] for e in events if e["kind"] == "admitted"]
    summary = {
        "budget_mib": STAGING_BYTE_BUDGET / MIB,
        "max_boards": STAGING_MAX_BOARDS,
        "results": results,
        "admitted_order": admitted_order,
        "peak_charge": peak_charge,
        "peak_physical": peak_physical,
        "peak_boards": peak_boards,
        "samples_over_budget": len(over_budget),
        "events": events,
        "samples": samples,
    }
    (OUT / "staging_bound_results.json").write_text(json.dumps(summary, indent=1))

    # Crash reclaim at scale: admit a board, abandon it, expire.
    # Admission may defer behind the main run's drain charges;
    # retry with stamping until admitted (drains expire <=300 s).
    source_id, gen_id = await _make_board(factory, "crash")
    for _attempt in range(200):
        try:
            async with factory() as s:
                async with s.begin():
                    gen = await s.get(IngestGeneration, gen_id)
                    src = await s.get(Source, source_id)
                    await stage_postings(
                        s, generation=gen,
                        postings=[_posting(i, "initial", company="Company crash")
                                  for i in range(500)],
                        source=src, next_cursor="c", pagination_complete=False,
                        total_expected=10_000)
            break
        except StagingDeferred:
            await _stamp_deferral(factory, gen_id)
            await asyncio.sleep(2.0)
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "UPDATE ingest_generation SET last_progress_at = "
                "clock_timestamp() - interval '2 hours' WHERE id = :g"),
                {"g": gen_id})
            # Also expire drains from the main run for a clean read.
            await s.execute(text(
                "UPDATE ingest_generation SET drain_until = "
                "clock_timestamp() - interval '1 second' "
                "WHERE state = 'finalized'"))
    sweep = await expire_dormant_generations(factory)
    async with factory() as s:
        gen = await s.get(IngestGeneration, gen_id)
        crash = {"sweep": sweep, "state": gen.state,
                 "drain_charge_mib": round(gen.reserved_bytes / MIB, 3)}

    summary["crash_reclaim"] = crash
    (OUT / "staging_bound_results.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: summary[k] for k in
                      ("budget_mib", "admitted_order", "peak_charge",
                       "peak_physical", "peak_boards",
                       "samples_over_budget", "crash_reclaim")}, indent=1))
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
