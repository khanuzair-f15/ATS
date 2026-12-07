"""Refusal tests for the DB-test DSN safety guard (tests/db/conftest.py).

Track E Phase 0 (JI-PROMPT-2026-12-08-02): q26_deployment_125k and the
trackd2_* experiment databases join the protected set; the guard must
refuse them before any engine is created.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "db_conftest", Path(__file__).parent / "db" / "conftest.py"
)
assert _spec is not None and _spec.loader is not None
_db_conftest = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _db_conftest  # dataclass resolution needs the module registered
_spec.loader.exec_module(_db_conftest)

_assert_safe_test_dsn = _db_conftest._assert_safe_test_dsn


@pytest.mark.parametrize(
    "database",
    [
        "jobindex",
        "jobindex_benchmark_disposable",
        "q26_deployment_125k",
        "trackd2_stage1",
        "postgres",
    ],
)
def test_protected_databases_refused(database: str) -> None:
    with pytest.raises(RuntimeError, match="protected database"):
        _assert_safe_test_dsn(
            f"postgresql+asyncpg://postgres@127.0.0.1:55436/{database}"
        )


def test_disposable_database_allowed() -> None:
    _assert_safe_test_dsn(
        "postgresql+asyncpg://postgres@127.0.0.1:55436/jobindex_retention_phase0"
    )


def test_non_loopback_refused() -> None:
    with pytest.raises(RuntimeError, match="non-loopback"):
        _assert_safe_test_dsn(
            "postgresql+asyncpg://postgres@db.example.com:5432/jobindex_retention_phase0"
        )
