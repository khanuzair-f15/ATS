"""Disposable-PostgreSQL tests: keyset SQL equivalence + admission (T3).

Run with ``JOBINDEX_DATABASE_URL`` pointing at a fresh disposable
database on a loopback harness cluster (PG16 port 55436 / PG17 port
55437). Protected database names are refused. Every test creates and
drops its own ``t3_``-prefixed tables; nothing pre-existing is touched.
"""

from __future__ import annotations

import os
import random
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import pytest

from jobindex.skills.matching import admission
from jobindex.skills.matching.keyset import ORDER_BY_SQL, MatchKey, keyset_predicate, page_after

pytestmark = pytest.mark.db

PROTECTED = {"jobindex", "postgres", "template0", "template1", "q26_deployment_125k"}


def _dsn() -> str:
    url = os.getenv("JOBINDEX_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("JOBINDEX_DATABASE_URL not set")
    parsed = urlparse(url)
    if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        pytest.fail(f"refusing non-loopback database host {parsed.hostname!r}")
    dbname = parsed.path.lstrip("/")
    if dbname in PROTECTED or dbname.startswith("trackd2"):
        pytest.fail(f"refusing protected database {dbname!r}")
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def _connect() -> object:
    import asyncpg

    return await asyncpg.connect(_dsn())


BASE = datetime(2026, 11, 1, tzinfo=UTC)


def _synthetic_rows(n: int = 400) -> list[MatchKey]:
    rng = random.Random(20261208)  # noqa: S311 - seeded synthetic rows
    return [
        MatchKey(
            score=rng.choice([0, 100, 250, 500, 500, 900, 1000]),
            sort_at=None if rng.random() < 0.3 else BASE + timedelta(days=rng.randrange(30)),
            job_id=i,
        )
        for i in range(1, n + 1)
    ]


async def test_keyset_sql_matches_python_reference() -> None:
    conn = await _connect()
    rows = _synthetic_rows()
    try:
        await conn.execute("DROP TABLE IF EXISTS t3_keyset_test")
        await conn.execute(
            "CREATE TABLE t3_keyset_test ("
            " id bigint PRIMARY KEY, final_score int NOT NULL, sort_at timestamptz)"
        )
        await conn.executemany(
            "INSERT INTO t3_keyset_test (id, final_score, sort_at) VALUES ($1, $2, $3)",
            [(r.job_id, r.score, r.sort_at) for r in rows],
        )

        async def sql_page(cursor: MatchKey | None, limit: int) -> list[int]:
            if cursor is None:
                fetched = await conn.fetch(
                    f"SELECT id FROM t3_keyset_test ORDER BY {ORDER_BY_SQL} LIMIT $1",  # noqa: S608 - constant ORDER BY
                    limit,
                )
            else:
                predicate, params = keyset_predicate(cursor)
                fetched = await conn.fetch(
                    f"SELECT id FROM t3_keyset_test WHERE {predicate} "  # noqa: S608 - builder predicate, bound params
                    f"ORDER BY {ORDER_BY_SQL} LIMIT ${len(params) + 1}",
                    *params,
                    limit,
                )
            return [int(r["id"]) for r in fetched]

        # Full walk equivalence at several page sizes.
        for page_size in (1, 7, 20, 64):
            sql_seen: list[int] = []
            cursor: MatchKey | None = None
            by_id = {r.job_id: r for r in rows}
            while True:
                page = await sql_page(cursor, page_size)
                if not page:
                    break
                sql_seen.extend(page)
                cursor = by_id[page[-1]]
            py_seen: list[int] = []
            py_cursor: MatchKey | None = None
            while True:
                page_keys = page_after(rows, py_cursor, page_size)
                if not page_keys:
                    break
                py_seen.extend(k.job_id for k in page_keys)
                py_cursor = page_keys[-1]
            assert sql_seen == py_seen, f"page_size={page_size}"

        # Explicit dated->NULL transition probe.
        ordered = page_after(rows, None, len(rows))
        transition = next(
            i for i in range(len(ordered) - 1)
            if ordered[i].sort_at is not None
            and ordered[i + 1].sort_at is None
            and ordered[i].score == ordered[i + 1].score
        )
        cursor = ordered[transition]
        expected = [k.job_id for k in ordered[transition + 1 : transition + 6]]
        assert await sql_page(cursor, 5) == expected
    finally:
        await conn.execute("DROP TABLE IF EXISTS t3_keyset_test")
        await conn.close()


async def test_admission_two_holders_third_rejected_release_on_txn_end() -> None:
    c1 = await _connect()
    c2 = await _connect()
    c3 = await _connect()
    try:
        t1 = c1.transaction()
        t2 = c2.transaction()
        t3 = c3.transaction()
        await t1.start()
        await t2.start()
        await t3.start()
        assert await admission.try_acquire_pg(c1) == 0
        assert await admission.try_acquire_pg(c2) == 1
        # Cross-connection visibility: third connection sees both slots held.
        assert await admission.try_acquire_pg(c3) is None
        # Release on transaction end (rollback path).
        await t1.rollback()
        assert await admission.try_acquire_pg(c3) == 0
        await t2.rollback()
        await t3.rollback()
        # After all transactions end, no advisory locks leak.
        leaked = await c1.fetchval(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'"
        )
        assert leaked == 0
    finally:
        await c1.close()
        await c2.close()
        await c3.close()


async def test_statement_timeout_cancels_and_connection_reusable() -> None:
    conn = await _connect()
    try:
        async with conn.transaction():
            await conn.execute("SET LOCAL statement_timeout = '50ms'")
            with pytest.raises(Exception) as excinfo:
                await conn.fetchval(
                    "SELECT count(*) FROM generate_series(1, 200000000) g "
                    "WHERE (g % 7) = 0"
                )
            assert "statement timeout" in str(excinfo.value)
        # Same connection serves the next query; SET LOCAL did not leak.
        assert await conn.fetchval("SELECT 42") == 42
        assert await conn.fetchval("SELECT current_setting('statement_timeout')") == "0"
    finally:
        await conn.close()
