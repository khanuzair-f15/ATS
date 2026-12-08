#!/usr/bin/env python3
"""C3 continuation: deep-page cost + plan-parity measurements.

Per-page cost question (C3_REPORT §6): A-pruned/A_ARR keyset pages
re-run candidate scoring per page (O(E) per page). This measures
page cost at ranks 1/1001/3001/4901 (page size 100) for max200
(quota class) and common (standard broad), verifies page ids equal
the reference sequence slice, and records rows/buffers + times with
host load. Run against PG16 and PG17 DSNs for plan parity (same
corpus seed; rows/buffers are the parity signal, times labelled).

Usage: JOBINDEX_DATABASE_URL=<redacted>
  python bench_quota_deeppage.py [--load-db] [--out bench_quota_deeppage.json]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import asyncpg
from bench_pruned import A_ARR, Q1, explain_rows, timed_fetch
from proto_prerank import broad_classes

from jobindex.skills.matching import shapes

PAGE = 100
RANKS = (1, 1001, 3001, 4901)


def keyset_wrap(sql: str, base: int) -> str:
    """Wrap a scored-sequence query with a keyset page predicate.

    The inner query must select (id, final_score, sort_at) ordered by
    final_score DESC, sort_at DESC NULLS LAST, id ASC. Cursor params
    start at $base (score, sort_at, id); NULL score = first page.
    """
    inner = sql.strip().rstrip(";")
    # Strip the inner LIMIT 5000: the page predicate replaces it.
    inner = inner[: inner.rfind("LIMIT 5000")]
    s, t, i = base, base + 1, base + 2
    # Inner SQL is a module constant from bench_pruned; interpolated
    # values are int param indices + int PAGE only (no user input).
    return f"""
WITH seq AS ({inner})
SELECT id, final_score, sort_at FROM seq
WHERE ${s}::int IS NULL
   OR final_score < ${s}
   OR (final_score = ${s} AND (
        (sort_at IS NULL AND ${t}::timestamptz IS NOT NULL)
        OR sort_at < ${t}
        OR (sort_at IS NOT DISTINCT FROM ${t} AND id > ${i})))
ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC
LIMIT {PAGE}
"""  # noqa: S608


async def measure_page(conn, sql, args, cursor) -> dict:
    page_sql = keyset_wrap(sql, len(args) + 1)
    page_args = (*args, *(cursor or (None, None, None)))
    rows, ms = await timed_fetch(conn, page_sql, *page_args)
    times = [ms]
    for _ in range(4):
        _, t = await timed_fetch(conn, page_sql, *page_args)
        times.append(t)
    ex = await explain_rows(conn, page_sql, *page_args)
    return {
        "ids": [r["id"] for r in rows],
        "last": (rows[-1]["final_score"], rows[-1]["sort_at"], rows[-1]["id"]) if rows else None,
        "median_ms": round(statistics.median(times), 1),
        "min_ms": round(min(times), 1),
        **ex,
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--load-db", action="store_true")
    parser.add_argument("--out", default="bench_quota_deeppage.json")
    args = parser.parse_args()
    dsn = os.environ["JOBINDEX_DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://", 1)
    corpus = shapes.generate_corpus(125_000)
    classes = broad_classes(corpus)
    conn = await asyncpg.connect(dsn)
    version = await conn.fetchval("SHOW server_version")
    if args.load_db:
        await conn.execute("CREATE EXTENSION IF NOT EXISTS intarray")
        await conn.execute("DROP TABLE IF EXISTS c3_jobs")
        await conn.execute("DROP TABLE IF EXISTS c3_weights")
        await conn.execute(
            "CREATE TABLE c3_jobs (id bigint PRIMARY KEY, skill_ids int[] NOT NULL,"
            " skill_count int NOT NULL, sort_at timestamptz, eligible boolean NOT NULL)"
        )
        await conn.execute(
            "CREATE TABLE c3_weights (skill_id int PRIMARY KEY, weight int NOT NULL)"
        )
        await conn.executemany(
            "INSERT INTO c3_jobs VALUES ($1,$2,$3,$4,$5)",
            [(j.job_id, list(j.skill_ids), len(j.skill_ids), j.sort_at, j.eligible)
             for j in corpus.jobs],
        )
        await conn.executemany(
            "INSERT INTO c3_weights VALUES ($1,$2)",
            [(sid, corpus.weight(sid)) for sid in range(1, corpus.universe + 1)],
        )
        await conn.execute("CREATE INDEX c3_jobs_gin ON c3_jobs USING gin (skill_ids)")
        await conn.execute("ANALYZE c3_jobs")
        print("corpus loaded", flush=True)
    # PG arrays are 1-indexed: element i must be weight(skill i), no placeholder.
    wa = [corpus.weight(s) for s in range(1, corpus.universe + 1)]
    results: dict = {
        "environment": {
            "server_version": version,
            "label": "disposable harness; hosted not measured",
            "loadavg_start": [round(x, 2) for x in os.getloadavg()],
        },
        "classes": {},
    }
    for name in ("max200", "common"):
        skills = classes[name]
        ids = list(skills)
        reference = shapes.reference_uncapped(corpus, skills)
        entry: dict = {"E": len(reference), "forms": {}}
        for form, sql, fargs in (
            ("a_arr", A_ARR, (ids, wa)),
            ("a_pruned_q1", Q1, (ids,)),
        ):
            pages: dict = {}
            cursor = None
            ok = True
            # Walk pages sequentially to rank 4901, measuring at RANKS.
            rank = 1
            while rank <= RANKS[-1]:
                if rank in RANKS:
                    m = await measure_page(conn, sql, fargs, cursor)
                else:
                    # Walk-only page: single fetch, no repeats/EXPLAIN.
                    rows, _ms = await timed_fetch(
                        conn, keyset_wrap(sql, len(fargs) + 1),
                        *fargs, *(cursor or (None, None, None)),
                    )
                    m = {
                        "ids": [r["id"] for r in rows],
                        "last": (rows[-1]["final_score"], rows[-1]["sort_at"], rows[-1]["id"])
                        if rows else None,
                    }
                if rank in RANKS:
                    expect = reference[rank - 1 : rank - 1 + PAGE]
                    match = m["ids"] == expect
                    ok = ok and match
                    pages[str(rank)] = {
                        "median_ms": m["median_ms"],
                        "min_ms": m["min_ms"],
                        "rows_processed": m["rows_processed"],
                        "buffers": m["buffers"],
                        "page_exact": match,
                    }
                    print(f"{name} {form} rank={rank} med={m['median_ms']}ms "
                          f"rows={m['rows_processed']} exact={match} "
                          f"load={[round(x,2) for x in os.getloadavg()]}", flush=True)
                if not m["ids"]:
                    break
                cursor = m["last"]
                rank += PAGE
            entry["forms"][form] = {"pages": pages, "all_pages_exact": ok}
        results["classes"][name] = entry
    results["environment"]["loadavg_end"] = [round(x, 2) for x in os.getloadavg()]
    # Bench script: single terminal write after all awaits complete.
    Path(args.out).write_text(  # noqa: ASYNC240
        json.dumps(results, indent=1, default=str), encoding="utf-8"
    )
    print("wrote", args.out)
    await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
