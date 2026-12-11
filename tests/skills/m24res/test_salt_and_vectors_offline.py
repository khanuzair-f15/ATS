"""M24 residual items (2)+(3), offline halves.

Item (2): the salt/kid rotation drill passes with synthetic secrets
and refuses a >24 h dual-verify window at provisioning-check time.
Item (3): the activation cursor-vector set passes locally with
synthetic secrets (kill-switch vectors run on PG in
test_kill_switch_vectors_pg.py). Synthetic-secret passes are
local-scope only, never activation proof.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

M24RES = (Path(__file__).resolve().parents[3]
          / "plans/track-c-resume-matching/c7-gate3-entry/m24res")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, M24RES / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_salt_rotation_drill_synthetic_passes() -> None:
    drill = _load("salt_rotation_drill")
    record = drill.run_drill(b"A" * 32, b"B" * 32, t0=1_800_000_000.0)
    assert record["verdict"] == "PASS", record["steps"]
    by_step = {s["step"]: s for s in record["steps"]}
    assert by_step["dual_verify_inside_window"]["observed"] == "ok"
    assert by_step["old_kid_rejected_after_window"]["observed"] == "MATCH_CURSOR_INVALID"
    assert by_step["service_path_restart_on_rotation"]["observed"] == (
        "MATCH_CURSOR_SKILL_SET_CHANGED")
    assert by_step["token_rotation_restarts_cursor"]["observed"] == (
        "MATCH_CURSOR_SKILL_SET_CHANGED")


def test_salt_rotation_drill_refuses_window_over_24h() -> None:
    drill = _load("salt_rotation_drill")
    record = drill.run_drill(b"A" * 32, b"B" * 32, t0=1_800_000_000.0,
                             window_seconds=24 * 3600 + 1)
    assert record["verdict"] == "FAIL"
    assert record["steps"][-1]["step"] == "dual_verify_window_at_most_24h"
    assert record["steps"][-1]["pass"] is False


def test_activation_cursor_vectors_synthetic_pass() -> None:
    runner = _load("run_activation_vectors")
    results = runner.run_cursor_vectors(b"C" * 32, b"P" * 32)
    failures = [r for r in results if not r["pass"]]
    assert not failures, failures
    assert len(results) == 23
