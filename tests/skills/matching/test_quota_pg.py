"""Disposable-PG tests: class-aware admission + timeout cleanup (C3 cont.).

Run with JOBINDEX_DATABASE_URL on a loopback harness cluster
(PG16 55436 / PG17 55437). Protected names refused (same guard as
test_db_pg.py). Advisory locks only — no tables created.
"""

from __future__ import annotations

import os
from urllib.parse import urlparse

import pytest

from jobindex.skills.matching import quota
from jobindex.skills.matching.quota import MatchClass, RejectReason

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


async def test_class_admission_accounting_pg() -> None:
    c1, c2, c3 = await _connect(), await _connect(), await _connect()
    try:
        t1, t2, t3 = c1.transaction(), c2.transaction(), c3.transaction()
        await t1.start()
        await t2.start()
        await t3.start()
        try:
            q1 = await quota.try_acquire_class_pg(c1, MatchClass.QUOTA_200)
            assert q1.admitted
            # Second quota execution: quota slot held -> budget_deferred.
            q2 = await quota.try_acquire_class_pg(c2, MatchClass.QUOTA_200)
            assert not q2.admitted and q2.reason is RejectReason.QUOTA_FULL
            assert q2.state == "budget_deferred"
            await t2.rollback()  # abort contract releases its global slot
            # One standard still fits beside the quota holder.
            s1 = await quota.try_acquire_class_pg(c3, MatchClass.STANDARD)
            assert s1.admitted
            # Third execution of any class: total bound reached.
            t2 = c2.transaction()
            await t2.start()
            s2 = await quota.try_acquire_class_pg(c2, MatchClass.STANDARD)
            assert not s2.admitted and s2.reason is RejectReason.TOTAL_FULL
            await t2.rollback()
        finally:
            await t1.rollback()
            await t3.rollback()
        # All slots released at transaction end: quota admits again.
        t1 = c1.transaction()
        await t1.start()
        again = await quota.try_acquire_class_pg(c1, MatchClass.QUOTA_200)
        assert again.admitted
        await t1.rollback()
    finally:
        for c in (c1, c2, c3):
            await c.close()


async def test_statement_timeout_cancellation_cleanup_pg() -> None:
    conn = await _connect()
    try:
        tr = conn.transaction()
        await tr.start()
        out = await quota.try_acquire_class_pg(conn, MatchClass.QUOTA_200)
        assert out.admitted
        await conn.execute(f"SET LOCAL statement_timeout = {quota.STATEMENT_TIMEOUT_MS}")
        with pytest.raises(Exception) as excinfo:
            await conn.fetchval("SELECT pg_sleep(5)")
        assert "statement timeout" in str(excinfo.value).lower() or "cancel" in str(
            excinfo.value
        ).lower()
        await tr.rollback()  # cancelled txn ends -> xact locks release
        # Connection reusable and quota slot free for the next execution.
        assert await conn.fetchval("SELECT 1") == 1
        tr = conn.transaction()
        await tr.start()
        again = await quota.try_acquire_class_pg(conn, MatchClass.QUOTA_200)
        assert again.admitted
        await tr.rollback()
    finally:
        await conn.close()
