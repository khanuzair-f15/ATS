"""Disposable-PG harness smoke test (M24 section 0.1 wiring proof).

Proves only that the harness reaches a disposable PG16/PG17 and can
report its version. It creates no schema and asserts nothing about
the Gate 3 design. Skips cleanly without a disposable DSN (see
conftest.py). Gate 3 replaces this with the real schema fixture;
the version probe stays as the first assertion of S1.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db


async def test_disposable_pg_version_is_16_or_17(pg_conn) -> None:
    version = await pg_conn.fetchval("SELECT version()")
    major = await pg_conn.fetchval("SELECT current_setting('server_version_num')::int / 10000")
    assert major in (16, 17), f"expected PG16/PG17 disposable harness, got: {version}"
    # Harness sanity: a trivial round-trip on the same connection.
    assert await pg_conn.fetchval("SELECT 1") == 1
