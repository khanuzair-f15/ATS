#!/usr/bin/env python3
"""C3 matching-performance benchmark on disposable PG16 (JI-PROMPT-2026-12-08-07).

Measures, per query class (W1 five + broader sets):
- Shape A exactness: PG result ids vs Python uncapped reference prefix.
- Rows processed (sum Actual Rows x Actual Loops, W1 definition) and
  buffers (shared hit+read, top node) via EXPLAIN (ANALYZE, BUFFERS).
- Execution time median/p95 over 7 runs after 2 warmups, host load
  recorded before/after every block (contended times labelled as such).

SQL forms:
- A_w1 : W1 single-pass plan form — GIN bitmap candidates, unnest of the
         intarray intersection, weights join (memoized PK lookup),
         HashAggregate sum(weight) GROUP BY id, exact score, top-N sort.
- A_t3 : T3 lateral form (kept for the rows-defect comparison).
- B    : frozen Shape B (overlap-count pre-rank width=cap, rescore).
- Bwide: overlap-count pre-rank width=20,000, rescore, cap 5,000.

Usage: JOBINDEX_DATABASE_URL=postgresql://postgres@127.0.0.1:55436/<db> \
  python bench_c3.py [--out bench_c3_results.json] [--load-db]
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
sys.path.insert(0, str(Path(__file__).resolve().parent))

import asyncpg

from jobindex.skills.matching import shapes
from proto_prerank import broad_classes

RUNS = 7
TMP = Path("/tmp/trackc-c3")
CAP = 5000
WIDTH = 20000

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS intarray;
DROP TABLE IF EXISTS c3_jobs;
DROP TABLE IF EXISTS c3_weights;
CREATE TABLE c3_jobs (
  id bigint PRIMARY KEY,
  eligible boolean NOT NULL,
  sort_at timestamptz,
  skill_ids int[] NOT NULL DEFAULT '{}',
  skill_count int NOT NULL
);
CREATE TABLE c3_weights (
  skill_id int PRIMARY KEY,
  weight int NOT NULL,
  df int NOT NULL
);
"""

INDEXES = """
CREATE INDEX c3_jobs_skill_gin ON c3_jobs USING gin (skill_ids gin__int_ops) WHERE eligible;
CREATE INDEX c3_jobs_sort_idx ON c3_jobs (sort_at DESC NULLS LAST, id ASC) WHERE eligible;
ANALYZE c3_jobs;
ANALYZE c3_weights;
"""

# W1 single-pass form: aggregate matched weight in one pass over the
# intersection; sort_at/skill_count ride the GROUP BY (id is PK).
A_W1 = """
WITH u AS (SELECT $1::int[] AS ids),
uw AS (SELECT COALESCE(sum(w.weight),0)::bigint AS user_w
       FROM c3_weights w, u WHERE w.skill_id = ANY(u.ids)),
scored AS (
  SELECT j.id, j.sort_at, j.skill_count, sum(w.weight)::bigint AS matched_w
  FROM c3_jobs j, u
  JOIN LATERAL unnest(j.skill_ids & u.ids) AS s(sid) ON true
  JOIN c3_weights w ON w.skill_id = s.sid
  WHERE j.eligible AND j.skill_ids && u.ids
  GROUP BY j.id, j.sort_at, j.skill_count
)
SELECT s.id,
  (10000 * s.matched_w * LEAST(s.skill_count, 5) / (uw.user_w * 5))::int AS final_score,
  s.sort_at
FROM scored s, uw
ORDER BY final_score DESC, s.sort_at DESC NULLS LAST, s.id ASC LIMIT 5000
"""

# T3 lateral form (rows-defect comparison): candidate CTE + lateral
# aggregate + join back.
A_T3 = """
WITH u AS (SELECT $1::int[] AS ids),
uw AS (SELECT COALESCE(sum(w.weight),0)::bigint AS user_w
       FROM c3_weights w, u WHERE w.skill_id = ANY(u.ids)),
cand AS (
  SELECT j.id, j.sort_at, j.skill_count, j.skill_ids
  FROM c3_jobs j, u WHERE j.eligible AND j.skill_ids && u.ids
),
matched AS (
  SELECT c.id, sum(w.weight)::bigint AS matched_w
  FROM cand c, u
  JOIN LATERAL unnest(c.skill_ids & u.ids) AS s(sid) ON true
  JOIN c3_weights w ON w.skill_id = s.sid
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

B_TEMPLATE = """
WITH u AS (SELECT $1::int[] AS ids),
uw AS (SELECT COALESCE(sum(w.weight),0)::bigint AS user_w
       FROM c3_weights w, u WHERE w.skill_id = ANY(u.ids)),
pre AS (
  SELECT j.id, j.sort_at, j.skill_count, j.skill_ids,
         cardinality(j.skill_ids & u.ids) AS pre_score
  FROM c3_jobs j, u WHERE j.eligible AND j.skill_ids && u.ids
  ORDER BY pre_score DESC, j.sort_at DESC NULLS LAST, j.id ASC LIMIT {width}
),
scored AS (
  SELECT p.id, p.sort_at, p.skill_count, sum(w.weight)::bigint AS matched_w
  FROM pre p, u
  JOIN LATERAL unnest(p.skill_ids & u.ids) AS s(sid) ON true
  JOIN c3_weights w ON w.skill_id = s.sid
  GROUP BY p.id, p.sort_at, p.skill_count
)
SELECT s.id,
  (10000 * s.matched_w * LEAST(s.skill_count, 5) / (uw.user_w * 5))::int AS final_score,
  s.sort_at
FROM scored s, uw
ORDER BY final_score DESC, s.sort_at DESC NULLS LAST, s.id ASC LIMIT 5000
"""

# B2g: overlap top-WIDTH UNION per-rare-skill top-QUOTA ($2 = rare ids),
# exact rescore over the union pool, cap 5,000.
B2G = """
WITH u AS (SELECT $1::int[] AS ids, $2::int[] AS rare_ids),
uw AS (SELECT COALESCE(sum(w.weight),0)::bigint AS user_w
       FROM c3_weights w, u WHERE w.skill_id = ANY(u.ids)),
wide AS (
  SELECT j.id, j.sort_at, j.skill_count, j.skill_ids,
         cardinality(j.skill_ids & u.ids) AS pre_score
  FROM c3_jobs j, u WHERE j.eligible AND j.skill_ids && u.ids
  ORDER BY pre_score DESC, j.sort_at DESC NULLS LAST, j.id ASC LIMIT 20000
),
rare_pool AS (
  SELECT h.id, h.sort_at, h.skill_count, h.skill_ids
  FROM (
    SELECT j.id, j.sort_at, j.skill_count, j.skill_ids,
           sum(w.weight)::bigint AS rare_mw
    FROM c3_jobs j, u
    JOIN LATERAL unnest(j.skill_ids & u.rare_ids) AS s(sid) ON true
    JOIN c3_weights w ON w.skill_id = s.sid
    WHERE j.eligible AND j.skill_ids && u.rare_ids
    GROUP BY j.id, j.sort_at, j.skill_count, j.skill_ids
    ORDER BY rare_mw DESC, j.sort_at DESC NULLS LAST, j.id ASC LIMIT 5000
  ) h
),
pool AS (
  SELECT id, sort_at, skill_count, skill_ids FROM wide
  UNION
  SELECT id, sort_at, skill_count, skill_ids FROM rare_pool
),
scored AS (
  SELECT p.id, p.sort_at, p.skill_count, sum(w.weight)::bigint AS matched_w
  FROM pool p, u
  JOIN LATERAL unnest(p.skill_ids & u.ids) AS s(sid) ON true
  JOIN c3_weights w ON w.skill_id = s.sid
  GROUP BY p.id, p.sort_at, p.skill_count
)
SELECT s.id,
  (10000 * s.matched_w * LEAST(s.skill_count, 5) / (uw.user_w * 5))::int AS final_score,
  s.sort_at
FROM scored s, uw
ORDER BY final_score DESC, s.sort_at DESC NULLS LAST, s.id ASC LIMIT 5000
"""

SEARCH_LIGHT = (
    "SELECT id FROM c3_jobs WHERE eligible "
    "ORDER BY sort_at DESC NULLS LAST, id ASC LIMIT 20"
)

FORMS = {
    "a_w1": A_W1,
    "a_t3": A_T3,
    "b": B_TEMPLATE.format(width=CAP),
    "b_wide": B_TEMPLATE.format(width=WIDTH),
    "b2g": B2G,
}


def form_args(form: str, corpus: shapes.Corpus, skills: tuple[int, ...]) -> tuple:
    if form == "b2g":
        threshold = shapes.B2G_RARE_DF_FRACTION * corpus.n_eligible
        rare = [s for s in skills if corpus.df.get(s, 0) < threshold]
        return (list(skills), rare)
    return (list(skills),)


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


async def explain_once(conn: asyncpg.Connection, sql: str, args: tuple) -> dict:
    raw = await conn.fetchval(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}", *args)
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


async def measure(conn: asyncpg.Connection, sql: str, args: tuple) -> dict:
    await explain_once(conn, sql, args)
    await explain_once(conn, sql, args)
    runs = [await explain_once(conn, sql, args) for _ in range(RUNS)]
    times = [r["exec_ms"] for r in runs]
    return {
        "exec_ms_median": round(statistics.median(times), 1),
        "exec_ms_p95": round(p95(times), 1),
        "exec_ms_min": round(min(times), 1),
        "exec_ms_runs": [round(t, 1) for t in times],
        "rows_processed": runs[0]["rows_processed"],
        "buffers": runs[0]["buffers"],
        "temp_written": runs[0]["temp_written"],
        "result_rows": runs[0]["result_rows"],
    }


async def search_p95(conn: asyncpg.Connection, iterations: int = 200) -> dict:
    times: list[float] = []
    for _ in range(iterations):
        start = time.perf_counter()
        await conn.fetch(SEARCH_LIGHT)
        times.append((time.perf_counter() - start) * 1000)
    return {"p50_ms": round(statistics.median(times), 2), "p95_ms": round(p95(times), 2), "n": iterations}


async def match_worker(dsn: str, ids: list[int], stop: asyncio.Event) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        while not stop.is_set():
            await conn.fetch(A_W1, ids)
    finally:
        await conn.close()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="bench_c3_results.json")
    parser.add_argument("--load-db", action="store_true", help="reload corpus into the DB")
    parser.add_argument("--classes", default="", help="comma-separated subset")
    args = parser.parse_args()
    dsn = os.environ["JOBINDEX_DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://", 1)

    print("generating corpus + references...", flush=True)
    corpus = shapes.generate_corpus(125_000)
    classes = broad_classes(corpus)
    if args.classes:
        wanted = set(args.classes.split(","))
        classes = {k: v for k, v in classes.items() if k in wanted}
    references = {n: shapes.reference_uncapped(corpus, s) for n, s in classes.items()}

    results: dict = {
        "environment": {
            "label": "disposable PG16 harness 127.0.0.1:55436; hosted not measured",
            "loadavg_start": loadavg(),
            "runs_per_measurement": RUNS,
            "nproc": os.cpu_count(),
        },
        "corpus": {"jobs": len(corpus.jobs), "eligible": corpus.n_eligible, "seed": corpus.seed},
        "classes": {},
    }

    conn = await asyncpg.connect(dsn)
    try:
        results["environment"]["server_version"] = await conn.fetchval("SHOW server_version")
        results["environment"]["shared_buffers"] = await conn.fetchval("SHOW shared_buffers")
        results["environment"]["database"] = await conn.fetchval("SELECT current_database()")
        await conn.execute("SET work_mem = '16MB'")
        await conn.execute("SET max_parallel_workers_per_gather = 2")
        await conn.execute("SET statement_timeout = '30s'")
        if args.load_db:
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
            await conn.execute(SCHEMA)
            await conn.copy_to_table(
                "c3_jobs", source=str(TMP / "jobs.csv"), format="csv",
                columns=["id", "eligible", "sort_at", "skill_ids", "skill_count"],
            )
            await conn.copy_to_table(
                "c3_weights", source=str(TMP / "weights.csv"), format="csv",
                columns=["skill_id", "weight", "df"],
            )
            await conn.execute(INDEXES)
            print("corpus loaded", flush=True)
        results["environment"]["loadavg_after_load"] = loadavg()

        for name, skills in classes.items():
            ids = list(skills)
            ref = references[name]
            entry: dict = {
                "n_skills": len(skills),
                "candidates": len(ref),
                "loadavg_before": loadavg(),
                "forms": {},
            }
            for form, sql in FORMS.items():
                fargs = form_args(form, corpus, skills)
                got = [r["id"] for r in await conn.fetch(sql, *fargs)]
                m = await measure(conn, sql, fargs)
                m["exact_prefix"] = got == ref[:CAP]
                m["top20_exact"] = got[:20] == ref[:20]
                denom = min(CAP, len(ref))
                m["seq_overlap"] = round(len(set(got) & set(ref[:CAP])) / denom, 4) if denom else 1.0
                m["r500"] = round(shapes._recall_at(500, got, ref, len(ref)), 4)
                entry["forms"][form] = m
                print(
                    f"{name} {form}: median {m['exec_ms_median']:.0f}ms p95 {m['exec_ms_p95']:.0f}ms "
                    f"rows {m['rows_processed']} buf {m['buffers']} exact={m['exact_prefix']} "
                    f"ovl={m['seq_overlap']:.3f} load={loadavg()}",
                    flush=True,
                )
            entry["loadavg_after"] = loadavg()
            results["classes"][name] = entry

        # 2s timeout behaviour on max200 A_w1.
        print("timeout check max200...", flush=True)
        timeout_info: dict = {}
        try:
            async with conn.transaction():
                await conn.execute("SET LOCAL statement_timeout = '2000ms'")
                rows = await conn.fetch(A_W1, list(classes["max200"]))
            timeout_info["completed_within_2s"] = True
            timeout_info["rows"] = len(rows)
        except asyncpg.QueryCanceledError:
            timeout_info["completed_within_2s"] = False
        timeout_info["connection_reusable"] = (await conn.fetchval("SELECT 42")) == 42
        results["timeout_max200_a_w1"] = timeout_info

        # Interference at 2 concurrent match executions (light search).
        print("interference...", flush=True)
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
            "p95_delta_ms": round(loaded["p95_ms"] - baseline["p95_ms"], 2),
            "loadavg": loadavg(),
        }
        results["environment"]["loadavg_end"] = loadavg()
    finally:
        await conn.close()

    Path(args.out).write_text(json.dumps(results, indent=1, default=str))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    asyncio.run(main())
