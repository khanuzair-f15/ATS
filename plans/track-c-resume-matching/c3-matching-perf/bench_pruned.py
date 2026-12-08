#!/usr/bin/env python3
"""C3 A-pruned (exact branch-and-bound) PG timing + A_arr comparison.

A-pruned Q1: overlap pre-rank LIMIT W+1 (extra row gives o_excl),
exact-score pool W, return top-5000 + s5 + o_excl + user_w + w_max.
Bound = floor(10000 * o_excl * w_max / user_w); bound < s5 proves the
top-5000 exact. On proof failure Q2 = full Shape A (A_w1 form).
Total time = Q1 (+Q2 when needed), measured end-to-end per run.

A_arr: Shape A with matched_w via weight-array subscript sum over the
intersection (no weights join / hash aggregate over unnest rows).
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import asyncpg

from bench_c3 import A_W1, B_TEMPLATE, loadavg, p95, rows_processed
from jobindex.skills.matching import shapes
from proto_prerank import broad_classes

RUNS = 9
WIDTH = 20_000

Q1 = """
WITH u AS (SELECT $1::int[] AS ids),
uw AS (SELECT COALESCE(sum(w.weight),0)::bigint AS user_w, max(w.weight) AS w_max
       FROM c3_weights w, u WHERE w.skill_id = ANY(u.ids)),
pre AS MATERIALIZED (
  SELECT j.id, j.sort_at, j.skill_count, j.skill_ids,
         cardinality(j.skill_ids & u.ids) AS pre_score,
         row_number() OVER (ORDER BY cardinality(j.skill_ids & u.ids) DESC,
                            j.sort_at DESC NULLS LAST, j.id ASC) AS rn
  FROM c3_jobs j, u WHERE j.eligible AND j.skill_ids && u.ids
),
pool AS (SELECT * FROM pre WHERE rn <= 20000),
scored AS (
  SELECT p.id, p.sort_at, p.skill_count, sum(w.weight)::bigint AS matched_w
  FROM pool p, u
  JOIN LATERAL unnest(p.skill_ids & u.ids) AS s(sid) ON true
  JOIN c3_weights w ON w.skill_id = s.sid
  GROUP BY p.id, p.sort_at, p.skill_count
),
final AS (
  SELECT s.id, s.sort_at,
    (10000 * s.matched_w * LEAST(s.skill_count, 5) / (uw.user_w * 5))::int AS final_score
  FROM scored s, uw
)
SELECT f.id, f.final_score, f.sort_at,
  (SELECT pre_score FROM pre WHERE rn = 20001) AS o_excl,
  (SELECT user_w FROM uw) AS user_w,
  (SELECT w_max FROM uw) AS w_max,
  (SELECT count(*) FROM pre) AS pre_n
FROM final f
ORDER BY f.final_score DESC, f.sort_at DESC NULLS LAST, f.id ASC LIMIT 5000
"""

A_ARR = """
WITH u AS (SELECT $1::int[] AS ids, $2::int[] AS wa),
uw AS (SELECT COALESCE(sum(w.weight),0)::bigint AS user_w
       FROM c3_weights w, u WHERE w.skill_id = ANY(u.ids)),
scored AS (
  SELECT j.id, j.sort_at,
    (SELECT COALESCE(sum(u.wa[s]),0)::bigint FROM unnest(j.skill_ids & u.ids) AS s) AS matched_w,
    j.skill_count
  FROM c3_jobs j, u WHERE j.eligible AND j.skill_ids && u.ids
)
SELECT s.id,
  (10000 * s.matched_w * LEAST(s.skill_count, 5) / (uw.user_w * 5))::int AS final_score,
  s.sort_at
FROM scored s, uw
ORDER BY final_score DESC, s.sort_at DESC NULLS LAST, s.id ASC LIMIT 5000
"""


async def timed_fetch(conn: asyncpg.Connection, sql: str, *args: object) -> tuple[list, float]:
    start = time.perf_counter()
    rows = await conn.fetch(sql, *args)
    return rows, (time.perf_counter() - start) * 1000


async def a_pruned_run(conn: asyncpg.Connection, ids: list[int]) -> tuple[list[int], float, dict]:
    rows, ms = await timed_fetch(conn, Q1, ids)
    info: dict = {"q1_ms": round(ms, 1)}
    if not rows:
        return [], ms, info
    o_excl = rows[0]["o_excl"]
    pre_n = rows[0]["pre_n"]
    if o_excl is None or pre_n <= WIDTH:
        info["proven"] = True
        info["degenerate"] = True
        return [r["id"] for r in rows], ms, info
    s5 = rows[-1]["final_score"] if len(rows) >= 5000 else -1
    bound = (10_000 * o_excl * rows[0]["w_max"]) // rows[0]["user_w"]
    info.update({"s5": s5, "bound": int(bound), "o_excl": o_excl})
    if bound < s5:
        info["proven"] = True
        return [r["id"] for r in rows], ms, info
    info["proven"] = False
    rows2, ms2 = await timed_fetch(conn, A_W1, ids)
    info["q2_ms"] = round(ms2, 1)
    return [r["id"] for r in rows2], ms + ms2, info


async def explain_rows(conn: asyncpg.Connection, sql: str, *args: object) -> dict:
    raw = await conn.fetchval(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}", *args)
    doc = json.loads(raw)[0]
    plan = doc["Plan"]
    return {
        "rows_processed": rows_processed(plan),
        "buffers": int(plan.get("Shared Hit Blocks", 0)) + int(plan.get("Shared Read Blocks", 0)),
    }


async def main() -> None:
    dsn = os.environ["JOBINDEX_DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://", 1)
    corpus = shapes.generate_corpus(125_000)
    classes = broad_classes(corpus)
    wanted = ["max200", "max200b", "common", "common20", "common5", "single", "common_rare_pair", "mixed10"]
    classes = {k: classes[k] for k in wanted}
    references = {n: shapes.reference_uncapped(corpus, s) for n, s in classes.items()}
    # PG arrays are 1-indexed: element i (1-based) must be weight(skill i),
    # so the Python list is [w(1), w(2), ...] with no placeholder.
    wa = [corpus.weight(sid) for sid in range(1, corpus.universe + 1)]

    results: dict = {
        "environment": {
            "label": "disposable PG16 harness 127.0.0.1:55436; hosted not measured",
            "loadavg_start": loadavg(),
            "runs": RUNS,
            "width": WIDTH,
        },
        "classes": {},
    }
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("SET work_mem = '16MB'")
        await conn.execute("SET max_parallel_workers_per_gather = 2")
        await conn.execute("SET statement_timeout = '30s'")
        for name, skills in classes.items():
            ids = list(skills)
            ref = references[name]
            entry: dict = {"candidates": len(ref), "loadavg_before": loadavg(), "forms": {}}
            # a_w1
            for form, sql, fargs in (
                ("a_w1", A_W1, (ids,)),
                ("b_wide", B_TEMPLATE.format(width=WIDTH), (ids,)),
                ("a_arr", A_ARR, (ids, wa)),
            ):
                await timed_fetch(conn, sql, *fargs)
                times = []
                got: list[int] = []
                for _ in range(RUNS):
                    rows, ms = await timed_fetch(conn, sql, *fargs)
                    times.append(ms)
                    got = [r["id"] for r in rows]
                m = {
                    "median_ms": round(statistics.median(times), 1),
                    "p95_ms": round(p95(times), 1),
                    "min_ms": round(min(times), 1),
                    "exact_prefix": got == ref[:5000],
                    **(await explain_rows(conn, sql, *fargs)),
                }
                entry["forms"][form] = m
                print(f"{name} {form}: med {m['median_ms']:.0f} p95 {m['p95_ms']:.0f} min {m['min_ms']:.0f} rows {m['rows_processed']} exact={m['exact_prefix']} load={loadavg()}", flush=True)
            # a_pruned
            await a_pruned_run(conn, ids)
            times = []
            got = []
            info = {}
            for _ in range(RUNS):
                got, ms, info = await a_pruned_run(conn, ids)
                times.append(ms)
            m = {
                "median_ms": round(statistics.median(times), 1),
                "p95_ms": round(p95(times), 1),
                "min_ms": round(min(times), 1),
                "exact_prefix": got == ref[:5000],
                "proof": info,
                **(await explain_rows(conn, Q1, ids)),
            }
            entry["forms"]["a_pruned"] = m
            print(f"{name} a_pruned: med {m['median_ms']:.0f} p95 {m['p95_ms']:.0f} min {m['min_ms']:.0f} rows {m['rows_processed']} exact={m['exact_prefix']} proof={info} load={loadavg()}", flush=True)
            entry["loadavg_after"] = loadavg()
            results["classes"][name] = entry
        results["environment"]["loadavg_end"] = loadavg()
    finally:
        await conn.close()
    Path("bench_pruned_results.json").write_text(json.dumps(results, indent=1, default=str))
    print("wrote bench_pruned_results.json")


if __name__ == "__main__":
    asyncio.run(main())
