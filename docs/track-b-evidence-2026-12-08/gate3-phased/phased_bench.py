"""Phase D independent-invocation benchmark (JI-PROMPT-2026-12-08-01).

Each segment runs in a FRESH PROCESS (subprocess re-exec of this
file in `segment` mode), so index-construction cost is charged per
invocation exactly as in independent serverless invocations.
Scenarios: boards 140/1,500/5,000/10,000 x initial / identical /
high-churn / high-duplicates / large-payloads / multi-source pool.
Records per-segment duration, reserve prediction, peak RSS,
deadline deferrals, end-to-end convergence, staging storage.

Usage:
  JOBINDEX_DATABASE_URL=... python phased_bench.py run <scenario> <size>
  JOBINDEX_DATABASE_URL=... python phased_bench.py segment <gen_id> <token>
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

for _v in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
           "all_proxy", "ALL_PROXY", "no_proxy", "NO_PROXY"):
    os.environ.pop(_v, None)

from sqlalchemy import func, select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from jobindex.connectors.base import RawPosting  # noqa: E402
from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass  # noqa: E402
from jobindex.db.models import (  # noqa: E402
    FetchRun, IngestGeneration, IngestStagedPosting, Job, Platform, Source,
)
from jobindex.db.staged import (  # noqa: E402
    create_generation, persist_next_segment, stage_postings,
)
from jobindex.db.url_policies import register_platform_policy  # noqa: E402
from jobindex.db.url_security import SourceUrlPolicy  # noqa: E402

PLATFORM = "fakeats"
register_platform_policy(
    PLATFORM,
    SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"}),
    ),
)
NOW = datetime(2026, 12, 9, tzinfo=UTC)
OUT = Path(__file__).parent


def _factory():
    engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
    return async_sessionmaker(engine, expire_on_commit=False)


def _posting(i: int, scenario: str, company: str = "Acme Inc") -> RawPosting:
    title = f"Engineer {i}"
    desc = "<p>Build things</p>"
    if scenario == "duplicates":
        title = f"Engineer {i % 50}"  # heavy duplicate titles
    if scenario == "large":
        desc = "<p>" + ("lorem ipsum dolor sit amet " * 400) + "</p>"
    if scenario == "churn" and i % 3 == 0:
        title = f"Engineer {i} updated"
    return RawPosting(
        external_id=f"job-{i}", title=title,
        source_url=f"https://jobs.fakeats.example/acme/jobs/{i}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{i}/apply",),
        description_html=desc, location_raw="Austin, TX, US",
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw=company, employment_type_raw="Full-time", raw={"id": i},
    )


async def _setup(factory, scenario: str, size: int) -> tuple[UUID, UUID, float]:
    """Create source+run+generation; stage the full listing. Returns gen id, token, staging bytes."""
    token = uuid4()
    async with factory() as s:
        async with s.begin():
            if await s.get(Platform, PLATFORM) is None:
                s.add(Platform(
                    key=PLATFORM, display_name="Fake ATS", family="ats",
                    platform_class=PlatformClass.C1, wave="S3",
                    transport=TransportClass.API_JSON, auth_kind="none",
                    coverage_state="outstanding", coverage_reason="bench", notes="bench",
                ))
                await s.flush()
            source = Source(
                platform_key=PLATFORM, tenant_key=f"bench-{uuid4().hex[:8]}",
                display_name="Acme Inc",
                entry_url="https://jobs.fakeats.example/acme",
                transport_class=TransportClass.API_JSON, connector=PLATFORM,
                tenant_status=TenantStatus.VALIDATED, enabled=True,
            )
            s.add(source)
            await s.flush()
            run = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW, worker_id="bench")
            s.add(run)
            await s.flush()
            gen = await create_generation(s, source=source, run=run, claim_token=token)
            page = 500
            for start in range(0, size, page):
                postings = [
                    _posting(i, scenario) for i in range(start, min(start + page, size))
                ]
                await stage_postings(
                    s, generation=gen, postings=postings, source=source,
                    next_cursor=None if start + page >= size else str(start + page),
                    pagination_complete=start + page >= size,
                    total_expected=size,
                )
            gen_id = gen.id
    async with factory() as s:
        staging_bytes = await s.scalar(
            text("SELECT pg_total_relation_size('ingest_staged_posting')")
        )
    return gen_id, token, float(staging_bytes or 0)


async def _segment(gen_id: str, token: str) -> None:
    factory = _factory()
    seg = await persist_next_segment(
        factory, generation_id=UUID(gen_id), claim_token=UUID(token),
        deadline=time.monotonic() + 15.0,
    )
    print(json.dumps({
        "state": seg.state, "segment_size": seg.segment_size,
        "reserve_s": seg.reserve_s, "n_pool": seg.n_pool,
        "touched": seg.touched, "duration_s": seg.duration_s,
        "peak_rss_mb": seg.peak_rss_mb, "persisted_total": seg.persisted_total,
        "segments_done": seg.segments_done, "detail": seg.detail,
    }))


async def _run(scenario: str, size: int) -> dict:
    factory = _factory()
    gen_id, token, staging_bytes = await _setup(factory, scenario, size)
    segments: list[dict] = []
    started = time.monotonic()
    deferrals = 0
    for _ in range(800):
        t0 = time.monotonic()
        proc = subprocess.run(
            [sys.executable, __file__, "segment", str(gen_id), str(token)],
            capture_output=True, text=True, timeout=120,
            env={**os.environ, "PYTHONPATH": os.environ.get("PYTHONPATH", "src")},
        )
        wall = time.monotonic() - t0
        line = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "{}"
        seg = json.loads(line)
        seg["wall_s"] = wall
        segments.append(seg)
        if seg["state"] == "deferred":
            deferrals += 1
            break
        if seg["state"] in ("finalized", "fenced", "incomplete"):
            break
    total_s = time.monotonic() - started
    async with factory() as s:
        jobs = await s.scalar(select(func.count()).select_from(Job))
        gen = await s.get(IngestGeneration, gen_id)
        staging_left = await s.scalar(
            text("SELECT pg_total_relation_size('ingest_staged_posting')")
        )
        job_bytes = await s.scalar(text("SELECT pg_total_relation_size('job')"))
    durations = [s["duration_s"] for s in segments]
    result = {
        "scenario": scenario, "size": size,
        "segments": len(segments),
        "segment_sizes": [s["segment_size"] for s in segments],
        "durations_s": durations,
        "median_s": statistics.median(durations) if durations else None,
        "p95_s": (sorted(durations)[int(0.95 * (len(durations) - 1))]
                  if durations else None),
        "max_s": max(durations) if durations else None,
        "reserves_s": [s["reserve_s"] for s in segments],
        "n_pool": segments[0]["n_pool"] if segments else None,
        "peak_rss_mb": max((s["peak_rss_mb"] for s in segments), default=None),
        "deferrals": deferrals,
        "final_state": segments[-1]["state"] if segments else None,
        "jobs": jobs, "total_s": total_s,
        "staging_bytes_peak": staging_bytes,
        "staging_bytes_after": float(staging_left or 0),
        "job_table_bytes": float(job_bytes or 0),
        "gen_state": gen.state if gen else None,
    }
    # cleanup for next scenario
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
                "job_occurrence, change_event, job, job_cluster, fetch_run, source CASCADE"
            ))
    return result


async def _main() -> None:
    mode = sys.argv[1]
    if mode == "segment":
        await _segment(sys.argv[2], sys.argv[3])
        return
    scenarios = sys.argv[2].split(",")
    sizes = [int(x) for x in sys.argv[3].split(",")]
    results = []
    for scenario in scenarios:
        for size in sizes:
            r = await _run(scenario, size)
            print(json.dumps({k: r[k] for k in
                              ("scenario", "size", "segments", "final_state",
                               "median_s", "max_s", "jobs", "total_s")}))
            results.append(r)
            tag = sys.argv[4] if len(sys.argv) > 4 else "pg16"
            (OUT / f"phased_results_{tag}.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    asyncio.run(_main())
