"""Keep coverage CLI test output inside the pytest temporary directory."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolate_coverage_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jobindex.cli.coverage.DEFAULT_REPORT_PATH", tmp_path / "coverage.md")
