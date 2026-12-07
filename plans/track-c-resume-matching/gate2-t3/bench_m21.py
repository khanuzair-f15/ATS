#!/usr/bin/env python3
"""T3 M21 re-measurement on disposable PG16 (JI-PROMPT-2026-12-08-05).

Loads the frozen 125K synthetic corpus (shapes.generate_corpus, seed
20261208) into a fresh disposable database, then measures per W1 class x
shape: rows processed (sum of Actual Rows x Actual Loops over all plan
nodes), rows scored, buffers (shared hit+read at top node), median/p95
execution time over 5 runs after 1 warmup. Also: deep-page keyset cost,
statement-timeout cancellation + cleanup, admission-lock overhead, and
ordinary-search non-interference at 2 concurrent match executions.

Host load is recorded before/after every measurement block; times from a
contended cell are labelled contended and never presented as uncontended.
Rows/buffers are hardware-independent and are the primary criteria basis.

Usage: JOBINDEX_DATABASE_URL=postgresql://postgres@127.0.0.1:55436/<db> \
  python bench_m21.py [--out bench_results_t3.json]
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

import asyncpg

from jobindex.skills.matching import admission, shapes
from jobindex.skills.matching.keyset import MatchKey, keyset_predicate

RUNS = 5
TMP = Path("/tmp/trackc-t3")

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS intarray;
DROP TABLE IF EXISTS t3_jobs;
DROP TABLE IF EXISTS t3_weights;
CREATE TABLE t3_jobs (
  id bigint PRIMARY KEY,
  eligible boolean NOT NULL,
  sort_at timestamptz,
  skill_ids int[] NOT NULL DEFAULT '{}',
  skill_count int NOT NULL
);
CREATE TABLE t3_weights (
  skill_id int PRIMARY KEY,
  weight int NOT NULL,
  df int NOT NULL
);
"""

INDEXES = """
CREATE INDEX t3_jobs_skill_gin ON t3_jobs USING gin (skill_ids gin__int_ops) WHERE eligible;
CREATE INDEX t3_jobs_sort_idx ON t3_jobs (sort_at DESC NULLS LAST, id ASC) WHERE eligible;
ANALYZE t3_jobs;
ANALYZE t3_weights;
"""

SHAPE_A = """
WITH u AS (SELECT $1::int[] AS ids),
uw AS (SELECT COALESCE(sum(w.weight),0)::bigint AS user_w
       FROM t3_weights w, u WHERE w.skill_id = ANY(u.ids)),
cand AS (
  SELECT j.id, j.sort_at, j.skill_count, j.skill_ids
  FROM t3_jobs j, u WHERE j.eligible AND j.skill_ids && u.ids
),
matched AS (
  SELECT c.id, sum(w.weight)::bigint AS matched_w
  FROM cand c, u
  JOIN LATERAL unnest(c.skill_ids & u.ids) AS s(sid) ON true
  JOIN t3_weights w ON w.skill_id = s.sid
  GROUP BY c.id
),
final AS (
  SELECT c.id, c.sort_at,
    (10000 * m.matched_w * LEAST(c.skill_count, 5) / (uw.user_w * 5))::int AS final_score
  FROM cand c JOIN matched m ON m.id = c.id, uw
)
SELECT id, final_score, sort_at FROM final
ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC LIMIT 5000
"""

SHAPE_B = """
WITH u AS (SELECT $1::int[] AS ids),
uw AS (SELECT COALESCE(sum(w.weight),0)::bigint AS user_w
       FROM t3_weights w, u WHERE w.skill_id = ANY(u.ids)),
pre AS (
  SELECT j.id, j.sort_at, j.skill_count, j.skill_ids,
         cardinality(j.skill_ids & u.ids) AS pre_score
  FROM t3_jobs j, u WHERE j.eligible AND j.skill_ids && u.ids
  ORDER BY pre_score DESC, j.sort_at DESC NULLS LAST, j.id ASC LIMIT 5000
),
matched AS (
  SELECT p.id, sum(w.weight)::bigint AS matched_w
  FROM pre p, u
  JOIN LATERAL unnest(p.skill_ids & u.ids) AS s(sid) ON true
  JOIN t3_weights w ON w.skill_id = s.sid
  GROUP BY p.id
),
final AS (
  SELECT p.id, p.sort_at,
    (10000 * m.matched_w * LEAST(p.skill_count, 5) / (uw.user_w * 5))::int AS final_score
  FROM pre p JOIN matched m ON m.id = p.id, uw
)
SELECT id, final_score, sort_at FROM final
ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC LIMIT 5000
"""

SEARCH_LIGHT = (
    "SELECT id FROM t3_jobs WHERE eligible "
    "ORDER BY sort_at DESC NULLS LAST, id ASC LIMIT 20"
)


def loadavg() -> list[float]:
    return [round(x, 2) for x in os.getloadavg()]


def rows_processed(plan: dict) -> int:
    total = int(plan.get("Actual Rows", 0)) * int(plan.get("Actual Loops", 1))
    for child in plan.get("Plans", []):
        total += rows_processed(child)
    return total


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, int(0.95 * len(ordered) + 0.5) - 1))
    return ordered[idx]


async def explain_once(conn: asyncpg.Connection, sql: str, ids: list[int]) -> dict:
    raw = await conn.fetchval(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}", ids)
    doc = json.loads(raw)[0]
    plan = doc["Plan"]
    return {
        "exec_ms": doc["Execution Time"],
        "planning_ms": doc["Planning Time"],
        "rows_processed": rows_processed(plan),
        "buffers": int(plan.get("Shared Hit Blocks", 0)) + int(plan.get("Shared Read Blocks", 0)),
        "temp_written": int(plan.get("Temp Written Blocks", 0)),
        "result_rows": int(plan.get("Actual Rows", 0)),
    }


async def measure_shape(conn: asyncpg.Connection, sql: str, ids: list[int]) -> dict:
    await explain_once(conn, sql, ids)  # warmup
    runs = [await explain_once(conn, sql, ids) for _ in range(RUNS)]
    times = [r["exec_ms"] for r in runs]
    return {
        "exec_ms_median": statistics.median(times),
        "exec_ms_p95": p95(times),
        "exec_ms_runs": times,
        "rows_processed": runs[0]["rows_processed"],
        "buffers": runs[0]["buffers"],
        "temp_written": runs[0]["temp_written"],
        "result_rows": runs[0]["result_rows"],
        "loadavg_after": loadavg(),
    }


async def search_p95(conn: asyncpg.Connection, iterations: int = 200) -> dict:
    times: list[float] = []
    for _ in range(iterations):
        start = time.perf_counter()
        await conn.fetch(SEARCH_LIGHT)
        times.append((time.perf_counter() - start) * 1000)
    return {"p50_ms": statistics.median(times), "p95_ms": p95(times), "n": iterations}


async def match_worker(dsn: str, ids: list[int], stop: asyncio.Event) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        while not stop.is_set():
            async with conn.transaction():
                await admission.acquire_pg(conn)
                await conn.fetch(SHAPE_A, ids)
    finally:
        await conn.close()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="bench_results_t3.json")
    args = parser.parse_args()
    dsn = os.environ["JOBINDEX_DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://", 1)

    results: dict = {
        "environment": {
            "label": "disposable PG16 harness (Track E pg16-fresh), hosted not measured",
            "loadavg_start": loadavg(),
            "runs_per_measurement": RUNS,
        }
    }

    print("generating corpus...", flush=True)
    corpus = shapes.generate_corpus(125_000)
    classes = shapes.query_classes(corpus)
    results["corpus"] = {
        "jobs": len(corpus.jobs),
        "eligible": corpus.n_eligible,
        "seed": corpus.seed,
        "universe": corpus.universe,
        "classes": {k: list(v) for k, v in classes.items()},
    }
    print("computing python shape metrics...", flush=True)
    results["shape_metrics_python"] = {
        name: {
            "candidates": m.candidates,
            "bounded": m.bounded,
            "r20": m.r20,
            "r100": m.r100,
            "r500": m.r500,
            "seq_overlap": m.seq_overlap,
            "a_prefix_exact": m.a_prefix_exact,
            "b_top20_exact": m.b_top20_exact,
            "b_passes": m.b_passes,
        }
        for name, m in (
            (n, shapes.class_metrics(corpus, s)) for n, s in classes.items()
        )
    }

    TMP.mkdir(parents=True, exist_ok=True)
    with open(TMP / "jobs.csv", "w", newline="") as f:
        w = csv.writer(f)
        for j in corpus.jobs:
            w.writerow([
                j.job_id,
                "true" if j.eligible else "false",
                j.sort_at.isoformat() if j.sort_at else "",
                "{" + ",".join(map(str, j.skill_ids)) + "}",
                len(j.skill_ids),
            ])
    with open(TMP / "weights.csv", "w", newline="") as f:
        w = csv.writer(f)
        for sid in range(1, corpus.universe + 1):
            w.writerow([sid, corpus.weight(sid), corpus.df.get(sid, 0)])

    conn = await asyncpg.connect(dsn)
    try:
        results["environment"]["server_version"] = await conn.fetchval("SHOW server_version")
        results["environment"]["shared_buffers"] = await conn.fetchval("SHOW shared_buffers")
        results["environment"]["database"] = await conn.fetchval("SELECT current_database()")
        await conn.execute("SET work_mem = '16MB'")
        await conn.execute("SET max_parallel_workers_per_gather = 2")
        await conn.execute(SCHEMA)
        await conn.copy_to_table(
            "t3_jobs", source=str(TMP / "jobs.csv"), format="csv",
            columns=["id", "eligible", "sort_at", "skill_ids", "skill_count"],
        )
        await conn.copy_to_table(
            "t3_weights", source=str(TMP / "weights.csv"), format="csv",
            columns=["skill_id", "weight", "df"],
        )
        await conn.execute(INDEXES)
        results["environment"]["loadavg_after_load"] = loadavg()
        print("corpus loaded; measuring shapes...", flush=True)

        results["shapes_pg"] = {}
        for name, skills in classes.items():
            ids = list(skills)
            entry: dict = {"loadavg_before": loadavg()}
            for label, sql in (("a", SHAPE_A), ("b", SHAPE_B)):
                entry[label] = await measure_shape(conn, sql, ids)
                print(f"  {name} shape {label}: median {entry[label]['exec_ms_median']:.0f} ms, "
                      f"rows {entry[label]['rows_processed']}, buffers {entry[label]['buffers']}",
                      flush=True)
            e = await conn.fetchval(
                "SELECT count(*) FROM t3_jobs WHERE eligible AND skill_ids && $1::int[]", ids
            )
            entry["candidates"] = int(e)
            entry["rows_scored_a"] = int(e)
            entry["rows_scored_b"] = min(int(e), 5000)
            results["shapes_pg"][name] = entry

        # Deep-page keyset cost (common, shape A, after rank 4000).
        print("deep-page measurement...", flush=True)
        reference = shapes.reference_uncapped(corpus, classes["common"])
        by_id = {j.job_id: j for j in corpus.jobs}
        deep_job = by_id[reference[3999]]
        user_set = frozenset(classes["common"])
        user_w = sum(corpus.weight(s) for s in classes["common"])
        from jobindex.skills.matching import idf as idf_mod

        matched_w = sum(corpus.weight(s) for s in deep_job.skill_ids if s in user_set)
        deep_key = MatchKey(
            score=idf_mod.score(matched_w, user_w, len(deep_job.skill_ids)),
            sort_at=deep_job.sort_at,
            job_id=deep_job.job_id,
        )
        predicate, params = keyset_predicate(deep_key)
        # SHAPE_A binds $1 to the skill ids; shift predicate placeholders by 1.
        shifted = predicate.replace("$3", "$4").replace("$2", "$3").replace("$1", "$2")
        deep_sql = SHAPE_A.replace(
            "ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC LIMIT 5000",
            f"WHERE {shifted} ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC LIMIT 20",
        )
        raw = await conn.fetchval(
            f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {deep_sql}",
            list(classes["common"]), *params,
        )
        doc = json.loads(raw)[0]
        results["deep_page_common_a"] = {
            "after_rank": 4000,
            "exec_ms": doc["Execution Time"],
            "rows_processed": rows_processed(doc["Plan"]),
            "buffers": int(doc["Plan"].get("Shared Hit Blocks", 0))
            + int(doc["Plan"].get("Shared Read Blocks", 0)),
            "loadavg": loadavg(),
        }

        # Timeout cancellation + cleanup (max200 shape A).
        print("timeout/cleanup checks...", flush=True)
        timeout_info: dict = {}
        try:
            async with conn.transaction():
                await conn.execute("SET LOCAL statement_timeout = '50ms'")
                await conn.fetch(SHAPE_A, list(classes["max200"]))
            timeout_info["cancelled_at_50ms"] = False
        except asyncpg.QueryCanceledError:
            timeout_info["cancelled_at_50ms"] = True
        timeout_info["connection_reusable"] = (await conn.fetchval("SELECT 42")) == 42
        timeout_info["set_local_leak"] = (
            await conn.fetchval("SELECT current_setting('statement_timeout')")
        )
        timeout_info["open_transactions"] = int(
            await conn.fetchval(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = current_database() AND state <> 'idle' AND pid <> pg_backend_pid()"
            )
        )
        timeout_info["advisory_locks"] = int(
            await conn.fetchval("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'")
        )
        results["timeout_cleanup"] = timeout_info

        # Admission overhead.
        overhead: list[float] = []
        for _ in range(50):
            async with conn.transaction():
                start = time.perf_counter()
                await admission.try_acquire_pg(conn)
                overhead.append((time.perf_counter() - start) * 1000)
        results["admission_overhead_ms"] = {
            "median": statistics.median(overhead),
            "p95": p95(overhead),
            "n": len(overhead),
        }

        # Search non-interference at 2 concurrent match executions.
        print("interference measurement...", flush=True)
        baseline = await search_p95(conn)
        stop = asyncio.Event()
        workers = [
            asyncio.create_task(match_worker(dsn, list(classes["common"]), stop))
            for _ in range(2)
        ]
        await asyncio.sleep(1.0)
        loaded = await search_p95(conn)
        stop.set()
        await asyncio.gather(*workers, return_exceptions=True)
        results["interference"] = {
            "baseline": baseline,
            "with_2_match_executions": loaded,
            "p95_delta_ms": loaded["p95_ms"] - baseline["p95_ms"],
            "loadavg": loadavg(),
        }
        results["environment"]["loadavg_end"] = loadavg()
    finally:
        await conn.close()

    Path(args.out).write_text(json.dumps(results, indent=1, default=str))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    asyncio.run(main())
