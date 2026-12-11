"""M24 residual proofs: shared fixtures (offline + disposable PG)."""

from __future__ import annotations

import os
from urllib.parse import urlparse

import pytest

PROTECTED = {"jobindex", "postgres", "template0", "template1", "q26_deployment_125k"}


@pytest.fixture(scope="session")
def pg_dsn() -> str:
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
