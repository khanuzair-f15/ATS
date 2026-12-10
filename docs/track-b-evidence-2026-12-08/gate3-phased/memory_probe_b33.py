"""B33 finalize-memory probes (JI-PROMPT-2026-12-08-01).

Drains a staged generation in-process to a target, then runs ONE
instrumented subprocess segment (memory_timing_bench.py segment
mode, matched same-process baseline, no tracemalloc) at mid-pool
(non-finalizing) and at finalization. Used for duplicates-10,000
where a full honest run is ~580 invocations; the segment
measurement itself is identical to B28's.

Usage: JOBINDEX_DATABASE_URL=... HONEST_DEADLINE=1 python memory_probe_b33.py <scenario> <size>
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

for _v in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
           "all_proxy", "ALL_PROXY", "no_proxy", "NO_PROXY"):
    os.environ.pop(_v, None)

sys.path.insert(0, str(Path(__file__).parent))
from phased_bench import _factory, _setup  # noqa: E402

from sqlalchemy import select, text  # noqa: E402

from jobindex.db.models import IngestGeneration  # noqa: E402
from jobindex.db.staged import persist_next_segment  # noqa: E402

OUT = Path(__file__).parent
BENCH = str(Path(__file__).parent / "memory_timing_bench.py")


async def _probe(factory, gen_id, token, source_id, label: str) -> dict:
    proc = subprocess.run(
        [sys.executable, BENCH, "segment", str(gen_id), str(token), str(source_id)],
        capture_output=True, text=True, timeout=300,
        env={**os.environ, "PYTHONPATH": os.environ.get("PYTHONPATH", "src")},
    )
    if proc.returncode != 0:
        return {"label": label, "state": "error", "stderr": proc.stderr[-2000:]}
    seg = json.loads(proc.stdout.strip().splitlines()[-1])
    seg["label"] = label
    return seg


async def _drain_to(factory, gen_id, token, target: int) -> dict:
    last = None
    for _ in range(2000):
        seg = await persist_next_segment(
            factory, generation_id=gen_id, claim_token=token,
            deadline=time.monotonic() + 15.0,
        )
        last = seg
        if seg.persisted_total >= target or seg.state == "finalized":
            break
    return {"state": last.state, "persisted_total": last.persisted_total,
            "segments_done": last.segments_done}


async def _main() -> None:
    scenario, size = sys.argv[1], int(sys.argv[2])
    factory = _factory()
    gen_id, token, _ = await _setup(factory, scenario, size)
    async with factory() as s:
        source_id = await s.scalar(
            select(IngestGeneration.source_id).where(IngestGeneration.id == gen_id)
        )
    probes = []
    mid = await _drain_to(factory, gen_id, token, size // 2)
    probes.append({"label": "drain_mid", **mid})
    probes.append(await _probe(factory, gen_id, token, source_id, "nonfinalizing_midpool"))
    fin = await _drain_to(factory, gen_id, token, size - 200)
    probes.append({"label": "drain_final", **fin})
    probes.append(await _probe(factory, gen_id, token, source_id, "finalizing"))
    # If the probe segment did not finalize (segment smaller than
    # remainder), drain once more and probe again.
    if probes[-1].get("state") != "finalized":
        fin2 = await _drain_to(factory, gen_id, token, size - 10)
        probes.append({"label": "drain_final2", **fin2})
        probes.append(await _probe(factory, gen_id, token, source_id, "finalizing2"))
    result = {"scenario": scenario, "size": size, "probes": probes,
              "loadavg": os.getloadavg()}
    out = OUT / f"memory_timing_probe_b33_{scenario}{size}.json"
    out.write_text(json.dumps(result, indent=1))
    for p in probes:
        print(json.dumps({k: p.get(k) for k in (
            "label", "state", "segment_size", "persisted_total",
            "rss_connect_mb", "rss_peak_sampled_mb", "rss_incremental_mb")}))
    async with factory() as s:
        async with s.begin():
            await s.execute(text(
                "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
                "job_occurrence, change_event, job, job_cluster, fetch_run, source, "
                "rate_reservation, rate_domain CASCADE"
            ))


if __name__ == "__main__":
    asyncio.run(_main())
