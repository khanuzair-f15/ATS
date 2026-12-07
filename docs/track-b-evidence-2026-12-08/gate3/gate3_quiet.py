"""Gate 3 Step 1 quiet reruns + large-description variant.

Runs after gate3_isolation.py, ideally at lower cell load:
1. Figma calibration rerun (contention anchor at rerun time).
2. Identical-refresh phase-isolation reruns at 1,500 / 5,000
   (dedup excluded; min-of-runs vs the contended isolation runs).
3. Dedup microbenchmark rerun at B=1,500 (anchor vs contended reps).
4. Large-description variant (median 35KB, cap 120KB): initial +
   identical phase-isolation at 1,500 / 5,000; normalize/hash and
   persist-loop cost vs standard variant.
5. One full real identical-refresh run at 1,500 IF the dedup
   microbenchmark predicts < 600s (model validation anchor);
   otherwise recorded as skipped with the prediction.

Load average is recorded before/after every run. Local-disposable
PG16 only; hosted NOT measured (M29).
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import statistics
import sys
from contextlib import redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).parent))
import gate3_bench as g  # noqa: E402
import gate3_isolation as iso  # noqa: E402

from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: E402

from jobindex.db import ingestion  # noqa: E402
from jobindex.settings import get_settings  # noqa: E402

OUT = g.OUT_DIR / "gate3_quiet_results.json"
results: list = []
dropped: dict = {}
START = datetime.now(UTC).isoformat()


def loadavg():
    return [round(x, 2) for x in os.getloadavg()]


def flush():
    OUT.write_text(json.dumps(
        {"meta": {"started_at": START, "finished_at": datetime.now(UTC).isoformat(),
                  "env_label": "local-disposable PG16 (M29: hosted NOT measured)"},
         "results": results, "databases_dropped": dropped}, indent=2))


g.FLUSH = flush


async def board_runs(sessions, n, variant, *, dedup: bool, label_prefix):  # noqa: ANN001
    board = g.gen_board(n, variant, g.SEED + n)
    desc = [len(p.description_html.encode()) for p in board]
    sid = await g.make_source(sessions, f"syntheticco-quiet-{label_prefix}-{uuid4().hex[:6]}")
    if not dedup:
        ingestion._assign_dedup = iso._noop_dedup  # type: ignore[misc]
    try:
        for label in ("initial", "identical"):
            la0 = loadavg()
            r, ph = await g.run_once(sessions, sid, board)
            c = await g.board_counts(sessions, sid)
            row = g.result_row(f"quiet-{label_prefix}/{label}", n, ph, r, c,
                               "cold" if label == "initial" else "warm")
            row["dedup"] = "real" if dedup else "excluded (harness stub)"
            row["variant"] = variant
            row["loadavg_before"] = la0
            row["loadavg_after"] = loadavg()
            row["desc_bytes_median"] = int(statistics.median(desc))
            row["desc_bytes_mean"] = int(statistics.mean(desc))
            results.append(row); flush()
            print(f"[quiet-{label_prefix}] {label} total={ph['total_s']} persist={ph['persist_loop_s']} "
                  f"norm={ph['normalize_hash_s']} dedup={ph['dedup_s']} load={la0}", flush=True)
    finally:
        ingestion._assign_dedup = g._timed_dedup  # type: ignore[misc]
    return sid


async def main():
    # 1. Figma calibration rerun (contention anchor)
    name, engine = await g.fresh_db("qfigma")
    try:
        get_settings.cache_clear()
        get_settings().request_jitter_ms = 0  # type: ignore[attr-defined]
        from tests.benchmarks.figma_persistence import measure as figma_measure

        buf = io.StringIO()
        la0 = loadavg()
        cal_error = None
        try:
            with redirect_stdout(buf):
                await figma_measure(engine)
        except AssertionError as exc:
            # Enrichment-identical assert is timing-sensitive under cell
            # contention (deadline shifts which postings get enriched);
            # persistence rows printed before it remain valid anchors.
            cal_error = f"AssertionError: {exc}"
        rows = [json.loads(ln) for ln in buf.getvalue().splitlines() if ln.startswith("{")]
        results.append({"scenario": "quiet/calibration-figma140", "rows": rows,
                        "error": cal_error,
                        "loadavg_before": la0, "loadavg_after": loadavg()})
        flush()
        print(f"[quiet] figma rerun rows={len(rows)} load={la0}", flush=True)
    finally:
        await engine.dispose()
        dropped[name] = await g.drop_db(name)
        flush()

    name, engine = await g.fresh_db("quiet")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        # 2+4. standard reruns + large variant (dedup excluded)
        sid1500 = await board_runs(sessions, 1500, "standard", dedup=False, label_prefix="std-1500")
        await board_runs(sessions, 5000, "standard", dedup=False, label_prefix="std-5000")
        await board_runs(sessions, 1500, "large", dedup=False, label_prefix="large-1500")
        await board_runs(sessions, 5000, "large", dedup=False, label_prefix="large-5000")
        # paginated reruns (dedup excluded) with load recorded per segment
        iso.results = results
        _orig_flush = iso.flush
        iso.flush = flush
        try:
            await iso.paginated_isolation(sessions, 5000)
            await iso.paginated_isolation(sessions, 10000)
        finally:
            iso.flush = _orig_flush
        # 3. dedup micro rerun at B=1500
        iso.results = results
        await iso.dedup_microbench(sessions, sid1500, 1500)
        micro = next(r for r in results if r.get("scenario") == "dedup-micro/board-1500")
        # 5. full real identical at 1500 if predicted feasible
        predicted = micro["modelled_full_refresh_dedup_s"]
        if predicted < 600:
            board = g.gen_board(1500, "standard", g.SEED + 1500)
            la0 = loadavg()
            r, ph = await g.run_once(sessions, sid1500, board)
            c = await g.board_counts(sessions, sid1500)
            row = g.result_row("quiet/full-identical-1500", 1500, ph, r, c, "warm")
            row["dedup"] = "real"
            row["predicted_dedup_s"] = predicted
            row["loadavg_before"] = la0
            row["loadavg_after"] = loadavg()
            results.append(row); flush()
            print(f"[quiet] full identical 1500 total={ph['total_s']} dedup={ph['dedup_s']} "
                  f"predicted={predicted}", flush=True)
        else:
            results.append({"scenario": "quiet/full-identical-1500", "status": "skipped",
                            "reason": f"predicted dedup {predicted}s >= 600s bound",
                            "predicted_dedup_s": predicted})
            flush()
            print(f"[quiet] full identical skipped: predicted dedup {predicted}s", flush=True)
    finally:
        await engine.dispose()
        dropped[name] = await g.drop_db(name)
        flush()
    print("QUIET DONE", json.dumps({"dropped": dropped}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
