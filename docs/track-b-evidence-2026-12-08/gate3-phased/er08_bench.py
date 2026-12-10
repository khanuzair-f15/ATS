"""E-R08 lone oversized-board admission verification (B43).

Question: B37 admits a lone oversized board on an empty staging
system (charge > 30 MiB envelope) and lets the oldest admitted
board grow past the envelope. Verify this cannot bypass the
overall 400 MiB safety contract.

Scenarios (disposable PG16, chain 0031; hosted NOT measured):
S1 lone classes 25k/40k/60k/100k on empty system: staged physical
   peak, charge vs envelope, persist outcome, retry idempotence,
   crash/dormant reclaim, drain + vacuum reclaim, index high-water.
S2 drain overlap: 10k board finalizes (drain charge live) while a
   40k board attempts admission; drain expiry; physical overlap
   pre-vacuum; superseded 40k drain blocks a 5k board, then the
   5k board progresses and finalizes.
S3 unknown-size: declared 5k delivers 40k (alone, and with a 10k
   competitor admitted); total_expected=None delivers 25k. Charge
   refinement, backstop growth, competitor deferral, eventual
   progress or explicit blocked state.
S4 resident corpus ~100 MiB (finalized 10k boards): 100k lone
   board staged against the corpus; DB footprint vs 400 MiB with
   limiter reservation 9.28 MiB accounted; supported-size
   boundary arithmetic from measured transient B/posting.

Results checkpointed to er08_results.json after every scenario.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

for _v in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
           "all_proxy", "ALL_PROXY", "no_proxy", "NO_PROXY"):
    os.environ.pop(_v, None)

sys.path.insert(0, str(Path(__file__).parent))
from phased_bench import NOW, _factory, _posting  # noqa: E402
from sqlalchemy import text  # noqa: E402

from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass  # noqa: E402
from jobindex.db.models import FetchRun, IngestGeneration, Platform, Source  # noqa: E402
from jobindex.db.staged import (  # noqa: E402
    STAGING_BYTE_BUDGET,
    StagingDeferred,
    _estimate_charge,
    create_generation,
    expire_dormant_generations,
    persist_next_segment,
    stage_postings,
)

OUT = Path(__file__).parent
MIB = 1024 * 1024
PAGE = 500
LIMITER_RESERVATION_MIB = 9.28  # DEP-E-S5 accepted reservation
BUDGET_MIB = 400.0
RESULTS: dict = {"scenarios": {}}
T0 = time.monotonic()


def _save() -> None:
    (OUT / "er08_results.json").write_text(json.dumps(RESULTS, indent=1, default=str))


def _log(msg: str) -> None:
    print(f"[{time.monotonic() - T0:8.1f}s] {msg}", flush=True)


async def _physicals(factory) -> dict:
    async with factory() as s:
        row = (await s.execute(text(
            "SELECT pg_total_relation_size('ingest_staged_posting'), "
            "pg_relation_size('ingest_staged_posting'), "
            "pg_total_relation_size('ingest_generation'), "
            "pg_total_relation_size('job'), "
            "pg_total_relation_size('job_occurrence'), "
            "pg_total_relation_size('job_cluster'), "
            "pg_database_size(current_database()), "
            "pg_wal_lsn_diff(pg_current_wal_lsn(), '0/0'::pg_lsn)"))).one()
    staged_total, staged_heap = int(row[0]), int(row[1])
    return {
        "staged_total_mib": round(staged_total / MIB, 3),
        "staged_heap_mib": round(staged_heap / MIB, 3),
        "staged_index_mib": round((staged_total - staged_heap) / MIB, 3),
        "generation_mib": round(int(row[2]) / MIB, 3),
        "job_mib": round(int(row[3]) / MIB, 3),
        "occurrence_mib": round(int(row[4]) / MIB, 3),
        "cluster_mib": round(int(row[5]) / MIB, 3),
        "db_mib": round(int(row[6]) / MIB, 3),
        "wal_bytes_abs": int(row[7] or 0),
    }


async def _wal_bytes(factory, since_abs: int) -> float:
    now = await _physicals(factory)
    return round((now["wal_bytes_abs"] - since_abs) / MIB, 3)


async def _charges(factory) -> dict:
    async with factory() as s:
        row = (await s.execute(text(
            "SELECT COALESCE(SUM(reserved_bytes) FILTER ("
            " WHERE state IN ('staging','persisting')),0), "
            "COALESCE(SUM(reserved_bytes) FILTER ("
            " WHERE state NOT IN ('staging','persisting') "
            " AND drain_until > clock_timestamp()),0), "
            "COUNT(*) FILTER (WHERE state IN ('staging','persisting') "
            " AND reserved_bytes > 0) FROM ingest_generation"))).one()
    return {
        "active_charge_mib": round(int(row[0]) / MIB, 3),
        "drain_charge_mib": round(int(row[1]) / MIB, 3),
        "total_charge_mib": round((int(row[0]) + int(row[1])) / MIB, 3),
        "boards": int(row[2]),
    }


async def _truncate(factory) -> None:
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "TRUNCATE ingest_staged_posting, ingest_generation, "
                "job_enrichment, job_occurrence, change_event, job, "
                "job_cluster, fetch_run, source CASCADE"))


async def _make_board(factory, name: str, company: str):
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
                display_name=company,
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


def _page(name: str, company: str, start: int, size: int, total: int):
    return [replace(_posting(i, "initial", company=company),
                    external_id=f"{name}-job-{i}")
            for i in range(start, min(start + PAGE, total))]


async def _stage_page(factory, source_id, gen_id, page, *,
                      pagination_complete: bool, total_expected):
    async with factory() as s:
        async with s.begin():
            gen = await s.get(IngestGeneration, gen_id)
            src = await s.get(Source, source_id)
            return await stage_postings(
                s, generation=gen, postings=page, source=src,
                next_cursor=None if pagination_complete else "c",
                pagination_complete=pagination_complete,
                total_expected=total_expected)


async def _stamp_deferral(factory, gen_id) -> None:
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "UPDATE ingest_generation SET admission_requested_at = "
                "COALESCE(admission_requested_at, clock_timestamp()), "
                "admission_deferrals = admission_deferrals + 1 WHERE id = :g"),
                {"g": gen_id})


async def _gen_state(factory, gen_id) -> dict:
    async with factory() as s:
        gen = await s.get(IngestGeneration, gen_id)
        staged_rows = await s.scalar(text(
            "SELECT COUNT(*) FROM ingest_staged_posting WHERE generation_id = :g"),
            {"g": gen_id})
        return {
            "state": gen.state, "seen_count": gen.seen_count,
            "total_expected": gen.total_expected,
            "reserved_mib": round(gen.reserved_bytes / MIB, 3),
            "staged_rows": int(staged_rows or 0),
            "postings_persisted": gen.postings_persisted,
            "drain_until": str(gen.drain_until) if gen.drain_until else None,
        }


async def _persist_attempts(factory, gen_id, n: int = 3) -> list[dict]:
    out = []
    for _ in range(n):
        seg = await persist_next_segment(
            factory, generation_id=gen_id, claim_token=None,
            deadline=time.monotonic() + 14.0)
        out.append({"state": seg.state, "detail": seg.detail,
                    "n_pool": seg.n_pool, "reserve_s": round(seg.reserve_s, 3),
                    "segment_size": seg.segment_size,
                    "persisted_total": seg.persisted_total})
        if seg.state == "finalized":
            break
    return out


async def _persist_to_final(factory, gen_id, cap: int = 600) -> dict:
    segments = 0
    while segments < cap:
        seg = await persist_next_segment(
            factory, generation_id=gen_id, claim_token=None,
            deadline=time.monotonic() + 14.0)
        segments += 1
        if seg.state == "finalized":
            return {"finalized": True, "segments": segments}
        if seg.state in ("fenced", "incomplete"):
            return {"finalized": False, "segments": segments, "state": seg.state,
                    "detail": seg.detail}
        if seg.state == "deferred":
            return {"finalized": False, "segments": segments, "state": "deferred",
                    "detail": seg.detail, "n_pool": seg.n_pool}
    return {"finalized": False, "segments": segments, "state": "segment_cap"}


async def _supersede(factory, source_id) -> None:
    async with factory() as s:
        async with s.begin():
            src = await s.get(Source, source_id)
            run2 = FetchRun(id=uuid4(), source_id=source_id, started_at=NOW,
                            worker_id="bench")
            s.add(run2)
            await s.flush()
            await create_generation(s, source=src, run=run2, claim_token=None)


async def _expire_drains(factory) -> None:
    """Simulate drain-window elapse (labelled; window is policy)."""
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "UPDATE ingest_generation SET drain_until = "
                "clock_timestamp() - interval '1 second' "
                "WHERE drain_until IS NOT NULL AND state NOT IN ('staging','persisting')"))


async def _vacuum(factory) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
    try:
        async with engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.execute(text("VACUUM ingest_staged_posting"))
    finally:
        await engine.dispose()


# ---------------------------------------------------------------- S1
async def scenario_s1(factory, size: int) -> dict:
    name = f"s1-{size}"
    _log(f"S1 lone {size}: start")
    await _truncate(factory)
    base = await _physicals(factory)
    source_id, gen_id = await _make_board(factory, name, f"Company {name}")
    wal0 = base["wal_bytes_abs"]
    peak = {"staged_total_mib": 0.0, "db_mib": 0.0, "total_charge_mib": 0.0}
    deferrals = 0
    staged = 0
    t_stage0 = time.monotonic()
    while staged < size:
        page = _page(name, f"Company {name}", staged, size, size)
        try:
            await _stage_page(factory, source_id, gen_id, page,
                              pagination_complete=staged + len(page) >= size,
                              total_expected=size)
            staged += len(page)
        except StagingDeferred:
            deferrals += 1
            await _stamp_deferral(factory, gen_id)
            await asyncio.sleep(0.5)
            if deferrals > 20:
                break
        if staged % 5000 == 0 or staged >= size:
            ph = await _physicals(factory)
            ch = await _charges(factory)
            peak["staged_total_mib"] = max(peak["staged_total_mib"], ph["staged_total_mib"])
            peak["db_mib"] = max(peak["db_mib"], ph["db_mib"])
            peak["total_charge_mib"] = max(peak["total_charge_mib"], ch["total_charge_mib"])
    stage_s = round(time.monotonic() - t_stage0, 1)
    after_stage = await _physicals(factory)
    gen_after = await _gen_state(factory, gen_id)
    charges_after = await _charges(factory)
    wal_mib = await _wal_bytes(factory, wal0)
    _log(f"S1 {size}: staged in {stage_s}s charge={charges_after['total_charge_mib']} "
         f"staged_phys={after_stage['staged_total_mib']} db={after_stage['db_mib']}")

    persist = await _persist_attempts(factory, gen_id, 3)

    # Retry idempotence: replay first page; charge must not double.
    charge_before = (await _gen_state(factory, gen_id))["reserved_mib"]
    added = await _stage_page(factory, source_id, gen_id,
                              _page(name, f"Company {name}", 0, size, size),
                              pagination_complete=True, total_expected=size)
    charge_after_retry = (await _gen_state(factory, gen_id))["reserved_mib"]

    # Concurrent retry storm on the oversized path (40k class only
    # is representative; run for every class, cheap).
    async def _storm():
        try:
            await _stage_page(factory, source_id, gen_id,
                              _page(name, f"Company {name}", 0, size, size),
                              pagination_complete=True, total_expected=size)
            return "ok"
        except StagingDeferred:
            return "deferred"
    storm = await asyncio.gather(*[_storm() for _ in range(5)])
    charge_after_storm = (await _gen_state(factory, gen_id))["reserved_mib"]

    # Crash: abandon (idle past dormant TTL), sweep reclaims.
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "UPDATE ingest_generation SET last_progress_at = "
                "clock_timestamp() - interval '2 hours' WHERE id = :g"),
                {"g": gen_id})
    sweep = await expire_dormant_generations(factory)
    gen_crash = await _gen_state(factory, gen_id)
    phys_crash = await _physicals(factory)  # pre-vacuum drain transient
    charges_crash = await _charges(factory)
    await _expire_drains(factory)
    sweep2 = await expire_dormant_generations(factory)
    gen_released = await _gen_state(factory, gen_id)
    await _vacuum(factory)
    phys_vac = await _physicals(factory)

    envelope_mib = STAGING_BYTE_BUDGET / MIB
    res = {
        "size": size, "stage_s": stage_s, "deferrals_during_stage": deferrals,
        "expected_charge_mib": round(_estimate_charge(size, 0) / MIB, 3),
        "charge_after_stage": charges_after,
        "charge_vs_envelope_mib": round(charges_after["total_charge_mib"] - envelope_mib, 3),
        "lone_admitted_over_envelope": charges_after["total_charge_mib"] > envelope_mib,
        "peak_sampled": peak,
        "after_stage_physicals": after_stage,
        "gen_after_stage": gen_after,
        "wal_mib_during_stage": wal_mib,
        "persist_attempts": persist,
        "retry_replay_added": added,
        "charge_before_retry_mib": charge_before,
        "charge_after_retry_mib": charge_after_retry,
        "retry_storm_outcomes": storm,
        "charge_after_storm_mib": charge_after_storm,
        "crash_sweep": sweep, "gen_after_crash": gen_crash,
        "physical_pre_vacuum_after_crash": phys_crash,
        "charges_after_crash": charges_crash,
        "drain_release_sweep": sweep2, "gen_after_release": gen_released,
        "physical_post_vacuum": phys_vac,
        "db_baseline_mib": base["db_mib"],
        "db_peak_delta_mib": round(max(peak["db_mib"], phys_crash["db_mib"]) - base["db_mib"], 3),
        "transient_b_per_posting": round(
            (max(peak["db_mib"], phys_crash["db_mib"]) - base["db_mib"]) * MIB / size, 1),
        "staged_b_per_posting": round(after_stage["staged_total_mib"] * MIB / size, 1),
    }
    _log(f"S1 {size}: persist={persist[0]['state']} crash_state={gen_crash['state']} "
         f"postvac_staged={phys_vac['staged_total_mib']}")
    return res


# ---------------------------------------------------------------- S2
async def scenario_s2(factory) -> dict:
    _log("S2 drain overlap: start")
    await _truncate(factory)
    # Board A 10k finalizes -> drain charge live.
    a_src, a_gen = await _make_board(factory, "s2-a10k", "Company s2-a10k")
    staged = 0
    while staged < 10_000:
        page = _page("s2-a10k", "Company s2-a10k", staged, 10_000, 10_000)
        await _stage_page(factory, a_src, a_gen, page,
                          pagination_complete=staged + len(page) >= 10_000,
                          total_expected=10_000)
        staged += len(page)
    fin_a = await _persist_to_final(factory, a_gen)
    charges_drain = await _charges(factory)
    phys_drain = await _physicals(factory)
    _log(f"S2: A finalized={fin_a} drain_charge={charges_drain['drain_charge_mib']}")

    # Board B 40k attempts admission while A's drain is live.
    b_src, b_gen = await _make_board(factory, "s2-b40k", "Company s2-b40k")
    b_first = "admitted"
    try:
        await _stage_page(factory, b_src, b_gen,
                          _page("s2-b40k", "Company s2-b40k", 0, 40_000, 40_000),
                          pagination_complete=False, total_expected=40_000)
    except StagingDeferred as exc:
        b_first = f"deferred:{exc.reason}"
        await _stamp_deferral(factory, b_gen)
    # Drain window elapses (simulated); B now lone-admitted.
    await _expire_drains(factory)
    await expire_dormant_generations(factory)
    staged = 0
    b_deferrals = 0
    peak_overlap = 0.0
    while staged < 40_000:
        page = _page("s2-b40k", "Company s2-b40k", staged, 40_000, 40_000)
        try:
            await _stage_page(factory, b_src, b_gen, page,
                              pagination_complete=staged + len(page) >= 40_000,
                              total_expected=40_000)
            staged += len(page)
        except StagingDeferred:
            b_deferrals += 1
            await _stamp_deferral(factory, b_gen)
            await asyncio.sleep(0.5)
        if staged % 5000 == 0:
            ph = await _physicals(factory)
            peak_overlap = max(peak_overlap, ph["staged_total_mib"])
    phys_b = await _physicals(factory)  # A dead rows not yet vacuumed
    charges_b = await _charges(factory)
    persist_b = await _persist_attempts(factory, b_gen, 2)
    _log(f"S2: B first={b_first} staged phys={phys_b['staged_total_mib']} "
         f"db={phys_b['db_mib']} persist={persist_b[0]['state']}")

    # Supersede B -> drain charge; C 5k must defer, then progress.
    await _supersede(factory, b_src)
    charges_b_drain = await _charges(factory)
    c_src, c_gen = await _make_board(factory, "s2-c5k", "Company s2-c5k")
    c_first = "admitted"
    try:
        await _stage_page(factory, c_src, c_gen,
                          _page("s2-c5k", "Company s2-c5k", 0, 5_000, 5_000),
                          pagination_complete=False, total_expected=5_000)
        c_staged = PAGE
    except StagingDeferred as exc:
        c_first = f"deferred:{exc.reason}"
        await _stamp_deferral(factory, c_gen)
        c_staged = 0
    await _expire_drains(factory)
    await expire_dormant_generations(factory)
    while c_staged < 5_000:
        page = _page("s2-c5k", "Company s2-c5k", c_staged, 5_000, 5_000)
        await _stage_page(factory, c_src, c_gen, page,
                          pagination_complete=c_staged + len(page) >= 5_000,
                          total_expected=5_000)
        c_staged += len(page)
    fin_c = await _persist_to_final(factory, c_gen)
    phys_end = await _physicals(factory)
    await _vacuum(factory)
    phys_vac = await _physicals(factory)
    return {
        "a_finalize": fin_a, "charges_during_a_drain": charges_drain,
        "physical_during_a_drain": phys_drain,
        "b_first_attempt": b_first, "b_deferrals_after_drain_expiry": b_deferrals,
        "b_physical_pre_vacuum_overlap": phys_b, "b_charges": charges_b,
        "b_peak_staged_sampled_mib": peak_overlap,
        "b_persist_attempts": persist_b,
        "charges_b_drain": charges_b_drain,
        "c_first_attempt": c_first, "c_finalize": fin_c,
        "physical_end": phys_end, "physical_post_vacuum": phys_vac,
    }


# ---------------------------------------------------------------- S3
async def _stage_growing(factory, name, company, source_id, gen_id,
                         deliver: int, declared: int | None,
                         track_every: int = 5000) -> dict:
    staged = 0
    deferrals = 0
    track = []
    while staged < deliver:
        page = _page(name, company, staged, deliver, deliver)
        try:
            await _stage_page(factory, source_id, gen_id, page,
                              pagination_complete=staged + len(page) >= deliver,
                              total_expected=declared)
            staged += len(page)
        except StagingDeferred:
            deferrals += 1
            await _stamp_deferral(factory, gen_id)
            await asyncio.sleep(0.5)
            if deferrals > 40:
                break
        if staged % track_every == 0 or staged >= deliver:
            g = await _gen_state(factory, gen_id)
            ch = await _charges(factory)
            track.append({"seen": staged, "reserved_mib": g["reserved_mib"],
                          "total_charge_mib": ch["total_charge_mib"]})
    return {"staged": staged, "deferrals": deferrals, "charge_track": track}


async def scenario_s3(factory) -> dict:
    out = {}
    # S3a declared 5k delivers 40k, alone.
    _log("S3a declared 5k delivers 40k (alone)")
    await _truncate(factory)
    src, gen = await _make_board(factory, "s3a", "Company s3a")
    r = await _stage_growing(factory, "s3a", "Company s3a", src, gen,
                             deliver=40_000, declared=5_000)
    phys = await _physicals(factory)
    persist = await _persist_attempts(factory, gen, 2)
    out["s3a_declared5k_delivers40k_alone"] = {
        **r, "physicals": phys, "persist_attempts": persist,
        "gen": await _gen_state(factory, gen),
        "envelope_exceedance_mib": round(
            r["charge_track"][-1]["total_charge_mib"] - STAGING_BYTE_BUDGET / MIB, 3),
    }
    # S3b underestimated A with competitor B admitted.
    _log("S3b underestimated A (5k->40k) with competitor B 10k")
    await _truncate(factory)
    a_src, a_gen = await _make_board(factory, "s3b-a", "Company s3b-a")
    b_src, b_gen = await _make_board(factory, "s3b-b", "Company s3b-b")
    # A stages 5k (declared 5k), B stages 5k of 10k.
    await _stage_growing(factory, "s3b-a", "Company s3b-a", a_src, a_gen,
                         deliver=5_000, declared=5_000)
    b_first = await _stage_growing(factory, "s3b-b", "Company s3b-b", b_src, b_gen,
                                   deliver=5_000, declared=10_000)
    charges_mid = await _charges(factory)
    # A keeps delivering to 40k (declared stays 5k).
    a_grow = {"staged": 5_000, "deferrals": 0, "charge_track": []}
    staged = 5_000
    while staged < 40_000:
        page = _page("s3b-a", "Company s3b-a", staged, 40_000, 40_000)
        try:
            await _stage_page(factory, a_src, a_gen, page,
                              pagination_complete=staged + len(page) >= 40_000,
                              total_expected=5_000)
            staged += len(page)
        except StagingDeferred:
            a_grow["deferrals"] += 1
            await _stamp_deferral(factory, a_gen)
            await asyncio.sleep(0.5)
        if staged % 5000 == 0:
            ch = await _charges(factory)
            a_grow["charge_track"].append(
                {"seen": staged, "total_charge_mib": ch["total_charge_mib"]})
    a_grow["staged"] = staged
    charges_grown = await _charges(factory)
    phys_grown = await _physicals(factory)
    # B attempts to grow its remaining 5k while A holds oversized charge.
    b_grow_outcome = "admitted"
    try:
        await _stage_page(factory, b_src, b_gen,
                          _page("s3b-b", "Company s3b-b", 5_000, 10_000, 10_000),
                          pagination_complete=False, total_expected=10_000)
        b_staged = 5_000 + PAGE
    except StagingDeferred as exc:
        b_grow_outcome = f"deferred:{exc.reason}"
        await _stamp_deferral(factory, b_gen)
        b_staged = 5_000
    # Supersede A (B36 disposition), expire drain, B progresses + finalizes.
    await _supersede(factory, a_src)
    await _expire_drains(factory)
    await expire_dormant_generations(factory)
    while b_staged < 10_000:
        page = _page("s3b-b", "Company s3b-b", b_staged, 10_000, 10_000)
        await _stage_page(factory, b_src, b_gen, page,
                          pagination_complete=b_staged + len(page) >= 10_000,
                          total_expected=10_000)
        b_staged += len(page)
    fin_b = await _persist_to_final(factory, b_gen)
    out["s3b_underestimated_with_competitor"] = {
        "b_initial": b_first, "charges_mid": charges_mid,
        "a_growth": a_grow, "charges_after_a_growth": charges_grown,
        "physical_after_a_growth": phys_grown,
        "envelope_exceedance_mib": round(
            charges_grown["total_charge_mib"] - STAGING_BYTE_BUDGET / MIB, 3),
        "b_growth_attempt_while_a_oversized": b_grow_outcome,
        "b_finalize_after_a_supersede": fin_b,
    }
    # S3c unknown total (None) delivers 25k.
    _log("S3c unknown total delivers 25k")
    await _truncate(factory)
    src, gen = await _make_board(factory, "s3c", "Company s3c")
    r = await _stage_growing(factory, "s3c", "Company s3c", src, gen,
                             deliver=25_000, declared=None)
    persist = await _persist_attempts(factory, gen, 2)
    out["s3c_unknown_total_delivers25k"] = {
        **r, "persist_attempts": persist, "gen": await _gen_state(factory, gen),
        "default_reserve_charge_mib": round(_estimate_charge(10_000, 0) / MIB, 3),
    }
    return out


# ---------------------------------------------------------------- S4
async def scenario_s4(factory) -> dict:
    _log("S4 resident corpus + 100k lone board")
    await _truncate(factory)
    base = await _physicals(factory)
    corpus_boards = []
    n = 0
    while True:
        n += 1
        name = f"s4-corpus-{n}"
        src, gen = await _make_board(factory, name, f"Company {name}")
        staged = 0
        while staged < 10_000:
            page = _page(name, f"Company {name}", staged, 10_000, 10_000)
            await _stage_page(factory, src, gen, page,
                              pagination_complete=staged + len(page) >= 10_000,
                              total_expected=10_000)
            staged += len(page)
        fin = await _persist_to_final(factory, gen)
        await _expire_drains(factory)
        await expire_dormant_generations(factory)
        await _vacuum(factory)
        ph = await _physicals(factory)
        corpus_boards.append({"board": name, "finalize": fin,
                              "db_mib": ph["db_mib"], "job_mib": ph["job_mib"]})
        _log(f"S4 corpus board {n}: db={ph['db_mib']} job={ph['job_mib']}")
        if ph["db_mib"] - base["db_mib"] >= 100.0 or n >= 8:
            break
    corpus = await _physicals(factory)
    corpus_delta = round(corpus["db_mib"] - base["db_mib"], 3)

    src, gen = await _make_board(factory, "s4-big100k", "Company s4-big100k")
    peak_db = corpus["db_mib"]
    peak_staged = 0.0
    staged = 0
    deferrals = 0
    while staged < 100_000:
        page = _page("s4-big100k", "Company s4-big100k", staged, 100_000, 100_000)
        try:
            await _stage_page(factory, src, gen, page,
                              pagination_complete=staged + len(page) >= 100_000,
                              total_expected=100_000)
            staged += len(page)
        except StagingDeferred:
            deferrals += 1
            await _stamp_deferral(factory, gen)
            await asyncio.sleep(0.5)
        if staged % 5000 == 0 or staged >= 100_000:
            ph = await _physicals(factory)
            peak_db = max(peak_db, ph["db_mib"])
            peak_staged = max(peak_staged, ph["staged_total_mib"])
    after = await _physicals(factory)
    charges = await _charges(factory)
    persist = await _persist_attempts(factory, gen, 2)
    # Drain transient: supersede, measure pre-vacuum, vacuum, measure.
    await _supersede(factory, src)
    phys_drain = await _physicals(factory)
    peak_db = max(peak_db, phys_drain["db_mib"])
    await _vacuum(factory)
    phys_vac = await _physicals(factory)
    transient_delta = round(peak_db - corpus["db_mib"], 3)
    b_per_posting = round(transient_delta * MIB / 100_000, 1)
    headroom = round(BUDGET_MIB - peak_db - LIMITER_RESERVATION_MIB, 3)

    def n_max(corpus_mib: float) -> int:
        avail = (BUDGET_MIB - corpus_mib - LIMITER_RESERVATION_MIB) * MIB
        return int(avail / b_per_posting) if b_per_posting > 0 else 0

    return {
        "corpus_boards": corpus_boards,
        "corpus_baseline": corpus, "corpus_delta_mib": corpus_delta,
        "db_baseline_empty_mib": base["db_mib"],
        "big100k": {
            "deferrals": deferrals, "charges": charges,
            "peak_staged_mib": peak_staged, "peak_db_mib": peak_db,
            "after_stage": after, "persist_attempts": persist,
            "drain_pre_vacuum": phys_drain, "post_vacuum": phys_vac,
            "transient_delta_mib": transient_delta,
            "transient_b_per_posting": b_per_posting,
            "headroom_vs_400_after_limiter_reservation_mib": headroom,
            "within_400": headroom >= 0,
        },
        "boundary_arithmetic": {
            "envelope_charge_boundary_postings": int(
                STAGING_BYTE_BUDGET / (700 * 1.47)),
            "n_max_at_measured_corpus": n_max(corpus["db_mib"]),
            "n_max_at_corpus_320mib": n_max(320.0),
            "n_max_at_e_cap_corpus_362_4mib": n_max(362.4),
            "persist_pool_boundary": 18298,
            "note": "n_max uses measured transient B/posting; corpus "
                    "figures are total-DB corpus footprints",
        },
    }


async def main() -> None:
    factory = _factory()
    RESULTS["envelope_mib"] = STAGING_BYTE_BUDGET / MIB
    RESULTS["budget_mib"] = BUDGET_MIB
    RESULTS["limiter_reservation_mib"] = LIMITER_RESERVATION_MIB
    # Resume: skip scenarios already checkpointed (VM restart
    # interrupted run 1 during S1-100k; partial state discarded).
    prior = OUT / "er08_results.json"
    if prior.exists():
        done = json.loads(prior.read_text()).get("scenarios", {})
        RESULTS["scenarios"].update(done)
        _log(f"resume: skipping {sorted(done)}")
    for size in (25_000, 40_000, 60_000, 100_000):
        if f"s1_lone_{size}" in RESULTS["scenarios"]:
            continue
        RESULTS["scenarios"][f"s1_lone_{size}"] = await scenario_s1(factory, size)
        _save()
    if "s2_drain_overlap" not in RESULTS["scenarios"]:
        RESULTS["scenarios"]["s2_drain_overlap"] = await scenario_s2(factory)
        _save()
    if "s3_unknown_size" not in RESULTS["scenarios"]:
        RESULTS["scenarios"]["s3_unknown_size"] = await scenario_s3(factory)
        _save()
    if "s4_corpus_headroom" not in RESULTS["scenarios"]:
        RESULTS["scenarios"]["s4_corpus_headroom"] = await scenario_s4(factory)
        _save()
    _log("ALL SCENARIOS COMPLETE")
    print(json.dumps(RESULTS["scenarios"]["s4_corpus_headroom"]["boundary_arithmetic"],
                     indent=1))


if __name__ == "__main__":
    asyncio.run(main())
