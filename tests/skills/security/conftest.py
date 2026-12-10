"""Track C Workstream E security fixtures (offline + disposable PG)."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "s11_m24"))  # bundles builder

PROTECTED = {"jobindex", "postgres", "template0", "template1", "q26_deployment_125k"}


@pytest.fixture(scope="session")
def bundles(tmp_path_factory) -> dict[str, tuple[Path, str]]:
    from bundles import synthetic_bundle

    root = tmp_path_factory.mktemp("sec-bundles")
    out: dict[str, tuple[Path, str]] = {}
    for version in (11, 12):
        bundle_dir = root / f"synth{version}"
        out[f"v{version}"] = (bundle_dir, synthetic_bundle(bundle_dir, version))
    return out


@pytest.fixture
def bundle_copy(bundles, tmp_path):
    counter = iter(range(200))

    def _copy(name: str) -> tuple[Path, str]:
        src, manifest = bundles[name]
        dest = tmp_path / f"{name}-{next(counter)}"
        shutil.copytree(src, dest)
        return dest, manifest

    return _copy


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
