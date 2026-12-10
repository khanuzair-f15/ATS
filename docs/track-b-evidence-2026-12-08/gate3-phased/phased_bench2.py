"""Phase D refresh scenarios: identical / churn / multi-source pool.

First generation ingests the board in-process (setup); the measured
second generation runs segment-by-segment in fresh subprocesses via
phased_bench.py segment mode.
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).parent))
from phased_bench import NOW, _factory, _posting  # noqa: E402
from sqlalchemy import func, select, text  # noqa: E402

from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass  # noqa: E402
from jobindex.db.models import FetchRun, IngestGeneration, Job, Platform, Source  # noqa: E402
from jobindex.db.staged import create_generation, persist_next_segment, stage_postings  # noqa: E402

OUT = Path(__file__).parent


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


async def _gen(factory, source, scenario, size, token, company="Acme Inc"):
    async with factory() as s:
        async with s.begin():
            run = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW, worker_id="bench")
            s.add(run)
            await s.flush()
            gen = await create_generation(s, source=source, run=run, claim_token=token)
            page = 500
            for start in range(0, size, page):
                postings = [
                    _posting(i, scenario, company)
                    for i in range(start, min(start + page, size))
                ]
                await stage_postings(
                    s, generation=gen, postings=postings, source=source,
                    next_cursor=None if start + page >= size else str(start + page),
                    pagination_complete=start + page >= size, total_expected=size,
                )
            return gen.id


async def _drain_inprocess(factory, gen_id, token):
    for _ in range(300):
        seg = await persist_next_segment(
            factory, generation_id=gen_id, claim_token=token,
            deadline=time.monotonic() + 15.0,
        )
        if seg.state in ("finalized", "deferred", "fenced", "incomplete"):
            return seg.state
    return "loop-exhausted"


async def _run(scenario: str, size: int) -> dict:
    factory = _factory()
    token = uuid4()
    async with factory() as s:
        async with s.begin():
            source = await _make_source(s, "main")
            source_id = source.id
    if scenario == "multisource":
        # Second source, same company: pool spans both sources.
        async with factory() as s:
            async with s.begin():
                other = await _make_source(s, "other")
                other_id = other.id
        gen_other = await _gen(factory, other, "initial", size // 2, token)
        await _drain_inprocess(factory, gen_other, token)
    gen1 = await _gen(factory, source, "initial", size, token)
    await _drain_inprocess(factory, gen1, token)
    # Measured second generation.
    gen2 = await _gen(factory, source, scenario, size, token)
    segments = []
    started = time.monotonic()
    for _ in range(300):
        proc = subprocess.run(
            [sys.executable, str(OUT / "phased_bench.py"), "segment",
             str(gen2), str(token)],
            capture_output=True, text=True, timeout=180,
            env={**os.environ, "PYTHONPATH": os.environ.get("PYTHONPATH", "src")},
        )
        line = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "{}"
        seg = json.loads(line)
        segments.append(seg)
        if seg["state"] in ("finalized", "deferred", "fenced", "incomplete"):
            break
    durations = [s["duration_s"] for s in segments]
    async with factory() as s:
        jobs = await s.scalar(select(func.count()).select_from(Job))
        gen = await s.get(IngestGeneration, gen2)
    result = {
        "scenario": scenario, "size": size, "segments": len(segments),
        "segment_sizes": [s["segment_size"] for s in segments],
        "durations_s": durations,
        "median_s": statistics.median(durations) if durations else None,
        "p95_s": (sorted(durations)[int(0.95 * (len(durations) - 1))]
                  if durations else None),
        "max_s": max(durations) if durations else None,
        "reserves_s": [s["reserve_s"] for s in segments],
        "n_pool": segments[0]["n_pool"] if segments else None,
        "peak_rss_mb": max((s["peak_rss_mb"] for s in segments), default=None),
        "final_state": segments[-1]["state"] if segments else None,
        "jobs": jobs, "total_s": time.monotonic() - started,
        "gen_state": gen.state if gen else None,
    }
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
                "job_occurrence, change_event, job, job_cluster, fetch_run, source CASCADE"
            ))
    return result


async def _main() -> None:
    scenarios = sys.argv[1].split(",")
    sizes = [int(x) for x in sys.argv[2].split(",")]
    tag = sys.argv[3] if len(sys.argv) > 3 else "pg16"
    results = []
    for scenario in scenarios:
        for size in sizes:
            r = await _run(scenario, size)
            print(json.dumps({k: r[k] for k in
                              ("scenario", "size", "segments", "final_state",
                               "median_s", "max_s", "jobs", "n_pool")}))
            results.append(r)
            (OUT / f"phased_results2_{tag}.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    asyncio.run(_main())
