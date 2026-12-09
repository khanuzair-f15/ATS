"""S11 M24 fixtures: A-format bundles + disposable-PG store."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # pgstore/bundles sibling imports

FIXTURE_DIR = Path(os.getenv(
    "S11_M24_FIXTURE_DIR",
    str(Path.home() / "workspace/jobindex-q22/s11m24-scratch/fixtures")))
PROTECTED = {"jobindex", "postgres", "template0", "template1", "q26_deployment_125k"}


@pytest.fixture(scope="session")
def bundles(tmp_path_factory) -> dict[str, tuple[Path, str]]:
    """{name: (bundle_dir, manifest_file)} for synthetic v11/v12 + real v1/v2."""
    from bundles import real_bundle, synthetic_bundle

    root = tmp_path_factory.mktemp("s11-bundles")
    out: dict[str, tuple[Path, str]] = {}
    for version in (11, 12):
        bundle_dir = root / f"synth{version}"
        out[f"v{version}"] = (bundle_dir, synthetic_bundle(bundle_dir, version))
    for version in (1, 2):
        if not (FIXTURE_DIR / f"v{version}" / "artifact_manifest.json").is_file():
            pytest.skip(f"S11 fixtures not staged under {FIXTURE_DIR}; run stage_fixtures.py")
        bundle_dir = root / f"real{version}"
        out[f"v{version}"] = (bundle_dir, real_bundle(bundle_dir, FIXTURE_DIR, version))
    return out


@pytest.fixture
def bundle_copy(bundles, tmp_path):
    """Copy a bundle to tmp for mutation tests."""
    counter = iter(range(100))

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


@pytest.fixture(scope="session")
def store(pg_dsn):
    from pgstore import PgPointerStore

    return PgPointerStore(pg_dsn)
