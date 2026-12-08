"""Disposable-PostgreSQL harness stub for Gate 3 schema tests (C5).

Schema-free scaffolding: this conftest only proves the disposable-PG
wiring (DSN handling, protected-name guard, version probe) that the
Gate 3 M24 specs (S/P/E/C/R) will run on. It creates no schema.

Guard policy (stricter than tests/skills/matching/test_db_pg.py by
design for a stub): skip cleanly unless JOBINDEX_DATABASE_URL names a
loopback database whose name matches the disposable pattern below.
Protected names never match the pattern. At Gate 3 this fixture is
replaced by the real schema fixture; the guard semantics (loopback +
disposable name + protected refusal) must be preserved or tightened,
never loosened.
"""

from __future__ import annotations

import os
import re
from urllib.parse import urlparse

import pytest

PROTECTED = {"jobindex", "postgres", "template0", "template1", "q26_deployment_125k"}

# Disposable database names: explicit test/disposable markers only.
_DISPOSABLE_RE = re.compile(
    r"^(test|disposable|tmp)[_-].*|.*[_-](test|disposable)$|^jobindex_test.*"
)


def disposable_dsn() -> str:
    """Return a sync DSN for the disposable database, or skip the test."""
    url = os.getenv("JOBINDEX_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("JOBINDEX_DATABASE_URL not set")
    parsed = urlparse(url)
    if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        pytest.skip(f"non-loopback database host {parsed.hostname!r} is not disposable")
    dbname = parsed.path.lstrip("/")
    if dbname in PROTECTED or dbname.startswith("trackd2"):
        pytest.skip(f"protected database {dbname!r} is not disposable")
    if not _DISPOSABLE_RE.match(dbname):
        pytest.skip(f"database {dbname!r} does not match the disposable pattern")
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


@pytest.fixture
async def pg_conn():
    """One asyncpg connection to the disposable database (db tests only)."""
    import asyncpg

    conn = await asyncpg.connect(disposable_dsn())
    try:
        yield conn
    finally:
        await conn.close()
