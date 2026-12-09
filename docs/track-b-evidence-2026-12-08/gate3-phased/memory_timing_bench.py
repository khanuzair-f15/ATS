"""B28: matched-baseline memory + full-invocation timing + convergence.

JI-PROMPT-2026-12-08-01, Uzair directive 2026-12-09 §39.28 items
1+2+5. Each segment runs in a FRESH PROCESS (independent
invocation). The child measures, in-process and in order:

  startup/imports -> connection -> limiter acquire (0.5 rps domain)
  -> synthetic fetch+validation (500-posting page, local source)
  -> persist_next_segment (persistence + checkpoint commit +
     finalization when proven)

RSS (VmRSS from /proc/self/status) is sampled post-import,
post-connection, post-fetch, and continuously (20 ms thread)
during persistence; incremental memory = sampled peak during
persistence minus the post-connection baseline of the SAME
process. ru_maxrss is also recorded. MEMTRACE=1 adds a
tracemalloc snapshot diff for allocation attribution (separate
short runs only; tracemalloc distorts timing).

Parent records true subprocess wall time per invocation, so
startup is included in invocation totals (B20/B25 segment
durations excluded it). Overhead = wall - persist duration.

Modes:
  run <scenario> <size>      staged generation + segment loop
  segment <gen> <token> <source_id>
  rollback                   rollback/cleanup duration probes
"""
from __future__ import annotations

import time as _time

T_START = _time.monotonic()

import asyncio  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import resource  # noqa: E402
import statistics  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
from pathlib import Path  # noqa: E402
from uuid import UUID  # noqa: E402

for _v in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
           "all_proxy", "ALL_PROXY", "no_proxy", "NO_PROXY"):
    os.environ.pop(_v, None)

sys.path.insert(0, str(Path(__file__).parent))
from phased_bench import _factory, _posting, _setup  # noqa: E402

from sqlalchemy import func, select, text  # noqa: E402

from jobindex.cloud.ratelimit import PgRateLimiter  # noqa: E402
from jobindex.db.ingestion import validate_posting  # noqa: E402
from jobindex.db.models import IngestGeneration, Job  # noqa: E402
from jobindex.db.staged import persist_next_segment  # noqa: E402

OUT = Path(__file__).parent
MEMTRACE = os.environ.get("MEMTRACE") == "1"
if MEMTRACE:
    import tracemalloc

    tracemalloc.start(10)


def _rss_mb() -> float:
    with open("/proc/self/status") as fh:
        for line in fh:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024.0
    return 0.0


class _Sampler(threading.Thread):
    def __init__(self, snap_threshold_mb: float | None = None) -> None:
        super().__init__(daemon=True)
        self.peak = 0.0
        self._halt = threading.Event()
        self._snap_at = snap_threshold_mb
        self.peak_snapshot = None

    def run(self) -> None:
        while not self._halt.is_set():
            rss = _rss_mb()
            if rss > self.peak:
                self.peak = rss
                if (
                    MEMTRACE and self._snap_at is not None
                    and rss >= self._snap_at
                ):
                    # Snapshot while peak allocations are live.
                    self.peak_snapshot = tracemalloc.take_snapshot()
                    self._snap_at = rss + 5.0
            self._halt.wait(0.02)

    def stop(self) -> float:
        self._halt.set()
        self.join(timeout=1.0)
        return max(self.peak, _rss_mb())


async def _segment(gen_id: str, token: str, source_id: str) -> None:
    t_imports = _time.monotonic()
    rss_import = _rss_mb()
    factory = _factory()
    async with factory() as s:
        await s.scalar(text("SELECT 1"))
    t_connect = _time.monotonic()
    rss_connect = _rss_mb()
    snap0 = tracemalloc.take_snapshot() if MEMTRACE else None
    # HONEST_DEADLINE=1 anchors the 15 s budget at process start
    # (startup counts against it); default anchors at persist start
    # (B25-comparable) while the parent still measures full wall.
    honest = os.environ.get("HONEST_DEADLINE") == "1"
    deadline = T_START + 15.0 if honest else _time.monotonic() + 15.0
    limiter = PgRateLimiter(
        factory, source_id=source_id, platform_key="fakeats",
        source_rate_rps=0.5,
    )
    t_lim0 = _time.monotonic()
    async with limiter.acquire(
        "https://jobs.fakeats.example/acme/jobs/1", deadline=deadline
    ):
        t_lim = _time.monotonic()
        # Synthetic local fetch: build + validate one 500-posting page.
        page = [_posting(i, "initial") for i in range(500)]
        ok = 0
        for raw in page:
            posting, _reason = validate_posting(raw, "fakeats")
            ok += posting is not None
    t_fetch = _time.monotonic()
    rss_fetch = _rss_mb()
    sampler = _Sampler(snap_threshold_mb=rss_connect + 30.0)
    sampler.start()
    if not honest:
        deadline = _time.monotonic() + 15.0
    seg = await persist_next_segment(
        factory, generation_id=UUID(gen_id), claim_token=UUID(token),
        deadline=deadline,
    )
    peak_sampled = sampler.stop()
    t_end = _time.monotonic()
    out = {
        "state": seg.state, "segment_size": seg.segment_size,
        "reserve_s": seg.reserve_s, "n_pool": seg.n_pool,
        "touched": seg.touched, "persist_s": seg.duration_s,
        "persisted_total": seg.persisted_total,
        "segments_done": seg.segments_done, "detail": seg.detail,
        "t_import_s": t_imports - T_START,
        "t_connect_s": t_connect - t_imports,
        "t_limiter_s": t_lim - t_lim0,
        "t_fetch_validate_s": t_fetch - t_lim,
        "t_persist_wall_s": t_end - t_fetch,
        "t_child_total_s": t_end - T_START,
        "rss_import_mb": rss_import, "rss_connect_mb": rss_connect,
        "rss_fetch_mb": rss_fetch, "rss_peak_sampled_mb": peak_sampled,
        "rss_incremental_mb": peak_sampled - rss_connect,
        "ru_maxrss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0,
        "fetch_validated": ok,
    }
    if MEMTRACE and snap0 is not None:
        snap1 = sampler.peak_snapshot or tracemalloc.take_snapshot()
        diff = snap1.compare_to(snap0, "lineno")
        out["trace_top"] = [
            {"file": str(st.traceback[0].filename).split("/")[-1]
             + ":" + str(st.traceback[0].lineno),
             "size_mb": st.size_diff / 1048576.0, "count": st.count_diff}
            for st in diff[:12]
        ]
        out["trace_total_mb"] = sum(st.size_diff for st in diff) / 1048576.0
    print(json.dumps(out))


async def _run(scenario: str, size: int) -> dict:
    factory = _factory()
    gen_id, token, _staging = await _setup(factory, scenario, size)
    async with factory() as s:
        source_id = await s.scalar(
            select(IngestGeneration.source_id).where(IngestGeneration.id == gen_id)
        )
    segments: list[dict] = []
    load_start = os.getloadavg()
    started = _time.monotonic()
    for _ in range(800):
        t0 = _time.monotonic()
        proc = subprocess.run(
            [sys.executable, __file__, "segment", str(gen_id), str(token),
             str(source_id)],
            capture_output=True, text=True, timeout=180,
            env={**os.environ, "PYTHONPATH": os.environ.get("PYTHONPATH", "src")},
        )
        wall = _time.monotonic() - t0
        if proc.returncode != 0:
            segments.append({"state": "error", "wall_s": wall,
                             "stderr": proc.stderr[-2000:]})
            break
        seg = json.loads(proc.stdout.strip().splitlines()[-1])
        seg["wall_s"] = wall
        seg["overhead_s"] = wall - seg["persist_s"]
        segments.append(seg)
        if seg["state"] in ("finalized", "deferred", "fenced", "incomplete"):
            break
    total_s = _time.monotonic() - started
    async with factory() as s:
        jobs = await s.scalar(select(func.count()).select_from(Job))
        gen = await s.get(IngestGeneration, gen_id)
    ok = [s for s in segments if s["state"] != "error"]

    def agg(key: str) -> dict:
        vals = [s[key] for s in ok]
        if not vals:
            return {}
        return {"median": statistics.median(vals),
                "p95": sorted(vals)[int(0.95 * (len(vals) - 1))],
                "max": max(vals), "sum": sum(vals)}

    result = {
        "scenario": scenario, "size": size, "segments": len(segments),
        "loadavg_start": load_start, "loadavg_end": os.getloadavg(),
        "final_state": segments[-1]["state"] if segments else None,
        "gen_state": gen.state if gen else None, "jobs": jobs,
        "total_wall_s": total_s,
        "invocation_wall": agg("wall_s"), "persist": agg("persist_s"),
        "overhead": agg("overhead_s"),
        "overhead_fraction": (
            sum(s["overhead_s"] for s in ok) / total_s if total_s else None
        ),
        "phases": {k: agg(k) for k in (
            "t_import_s", "t_connect_s", "t_limiter_s",
            "t_fetch_validate_s", "t_persist_wall_s", "t_child_total_s")},
        "memory": {k: agg(k) for k in (
            "rss_import_mb", "rss_connect_mb", "rss_fetch_mb",
            "rss_peak_sampled_mb", "rss_incremental_mb", "ru_maxrss_mb")},
        "max_invocation_wall_s": max((s["wall_s"] for s in ok), default=None),
        "segments_detail": segments,
    }
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
                "job_occurrence, change_event, job, job_cluster, fetch_run, source, "
                "rate_reservation, rate_domain CASCADE"
            ))
    return result


async def _rollback() -> dict:
    """Rollback/cleanup duration: (a) segment-scale write txn abort,
    (b) finalize-time failure after closure writes (tombstone hook
    raises) -> full segment transaction rollback."""
    factory = _factory()
    gen_id, token, _ = await _setup(factory, "initial", 1500)
    write_rollbacks = []
    for _ in range(5):
        async with factory() as s:
            t0 = _time.monotonic()
            try:
                async with s.begin():
                    await s.execute(text(
                        "UPDATE ingest_generation SET segments_done = segments_done + 1 "
                        "WHERE id = :g"), {"g": gen_id})
                    await s.execute(text(
                        "UPDATE ingest_staged_posting SET state = 'persisted' "
                        "WHERE generation_id = :g"), {"g": gen_id})
                    t_raise = _time.monotonic()
                    raise RuntimeError("probe abort")
            except RuntimeError:
                pass
            write_rollbacks.append({
                "txn_work_s": t_raise - t0,
                "rollback_s": _time.monotonic() - t_raise,
            })
    # Drive to finalization, then fail inside finalize via tombstone hook.
    async def boom(session, source, absent):  # noqa: ANN001
        raise RuntimeError("probe finalize failure")

    fin_rollbacks = []
    for _ in range(60):
        seg = await persist_next_segment(
            factory, generation_id=gen_id, claim_token=token,
            deadline=_time.monotonic() + 15.0,
        )
        if seg.state == "finalized":
            break
    # Fresh generation whose finalization has absent identities:
    # Smaller second listing on the SAME source -> 300 absent
    # identities reach the tombstone hook during finalization.
    from uuid import uuid4 as _uuid4

    from phased_bench import NOW as _NOW

    from jobindex.db.models import FetchRun as _FR
    from jobindex.db.models import Source as _Src
    from jobindex.db.staged import create_generation as _cg
    from jobindex.db.staged import stage_postings as _sp

    token2 = _uuid4()
    async with factory() as s:
        async with s.begin():
            src = await s.scalar(
                select(_Src).order_by(_Src.created_at.desc()).limit(1)
            )
            run2 = _FR(id=_uuid4(), source_id=src.id, started_at=_NOW,
                       worker_id="bench")
            s.add(run2)
            await s.flush()
            g2 = await _cg(s, source=src, run=run2, claim_token=token2)
            await _sp(
                s, generation=g2,
                postings=[_posting(i, "initial") for i in range(1200)],
                source=src, next_cursor=None, pagination_complete=True,
                total_expected=1200,
            )
            gen2 = g2.id
    for _ in range(60):
        t0 = _time.monotonic()
        try:
            seg = await persist_next_segment(
                factory, generation_id=gen2, claim_token=token2,
                deadline=_time.monotonic() + 15.0, tombstone_lookup=boom,
            )
            if seg.state in ("finalized", "deferred", "fenced", "incomplete"):
                break
        except RuntimeError:
            fin_rollbacks.append({"rollback_incl_cleanup_s": _time.monotonic() - t0})
            break
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
                "job_occurrence, change_event, job, job_cluster, fetch_run, source, "
                "rate_reservation, rate_domain CASCADE"
            ))
    return {"write_txn_rollbacks": write_rollbacks,
            "finalize_failure_rollbacks": fin_rollbacks}


async def _memprobe() -> None:
    """Attribution probes: drain in-process, then ONE instrumented
    subprocess segment at mid-pool (~5,000) and at finalization."""
    factory = _factory()
    gen_id, token, _ = await _setup(factory, "initial", 10000)
    async with factory() as s:
        source_id = await s.scalar(
            select(IngestGeneration.source_id).where(IngestGeneration.id == gen_id)
        )
    probes = []
    targets = [9800]
    for target in targets:
        for _ in range(200):
            seg = await persist_next_segment(
                factory, generation_id=gen_id, claim_token=token,
                deadline=_time.monotonic() + 15.0,
            )
            if seg.persisted_total >= target or seg.state == "finalized":
                break
        proc = subprocess.run(
            [sys.executable, __file__, "segment", str(gen_id), str(token),
             str(source_id)],
            capture_output=True, text=True, timeout=300,
            env={**os.environ, "PYTHONPATH": os.environ.get("PYTHONPATH", "src"),
                 "MEMTRACE": "1"},
        )
        seg = json.loads(proc.stdout.strip().splitlines()[-1])
        seg["probe_target"] = target
        probes.append(seg)
        print(json.dumps({"probe": target, "state": seg["state"],
                          "incr": seg["rss_incremental_mb"],
                          "trace_total": seg.get("trace_total_mb")}))
        if seg["state"] == "finalized":
            break
    (OUT / "memory_timing_memprobe.json").write_text(json.dumps(probes, indent=1))
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
                "job_occurrence, change_event, job, job_cluster, fetch_run, source, "
                "rate_reservation, rate_domain CASCADE"
            ))


async def _main() -> None:
    mode = sys.argv[1]
    if mode == "memprobe":
        await _memprobe()
        return
    if mode == "segment":
        await _segment(sys.argv[2], sys.argv[3], sys.argv[4])
        return
    if mode == "rollback":
        r = await _rollback()
        print(json.dumps(r, indent=1))
        (OUT / "memory_timing_rollback.json").write_text(json.dumps(r, indent=1))
        return
    scenarios = sys.argv[2].split(",")
    sizes = [int(x) for x in sys.argv[3].split(",")]
    tag = sys.argv[4] if len(sys.argv) > 4 else "b28"
    results = []
    for scenario in scenarios:
        for size in sizes:
            r = await _run(scenario, size)
            print(json.dumps({k: r[k] for k in (
                "scenario", "size", "segments", "final_state", "jobs",
                "total_wall_s", "max_invocation_wall_s", "overhead_fraction")}))
            results.append(r)
            (OUT / f"memory_timing_results_{tag}.json").write_text(
                json.dumps(results, indent=1))


if __name__ == "__main__":
    asyncio.run(_main())
