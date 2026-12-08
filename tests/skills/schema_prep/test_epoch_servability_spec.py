"""Epoch servability decision spec (M24 E2/E4 oracle, schema-free).

SPEC ORACLE — NOT PRODUCTION CODE. ``decide_servability`` below is a
test-local reference implementation of the Gate 1 freeze section 3
retention rules, written so the servability matrix is executable
today. At Gate 3 it must be replaced by the production epoch-state
function and these tests re-pointed at it (same matrix, same
boundaries); a divergence between this oracle and production code
at that point is a defect to resolve against the freeze, not a
reason to edit the matrix. See the folder README.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

RETENTION_HOURS = 24.0
MAX_EPOCH_DISTANCE = 4  # current + 4 per dictionary version
MAX_DICT_DISTANCE = 1  # dictionary current + 1


@dataclass(frozen=True)
class Decision:
    cursor: str  # "serve" or a restart code
    page1: str  # "serve", "serve_empty", or "503"


def decide_servability(
    *,
    epoch_state: str,
    age_hours: float,
    epoch_distance: int,
    dict_distance: int,
    is_epoch_zero: bool = False,
) -> Decision:
    """Freeze section 3 retention rules as a pure decision (spec oracle)."""
    if is_epoch_zero:
        return Decision(cursor="serve", page1="serve_empty")
    if epoch_state == "current":
        return Decision(cursor="serve", page1="serve")
    if epoch_state in ("suspect", "unsafe"):
        return Decision(cursor="MATCH_CURSOR_EPOCH_UNSAFE", page1="503")
    if epoch_state == "superseded_safe":
        if dict_distance > MAX_DICT_DISTANCE:
            return Decision(cursor="MATCH_CURSOR_DICT_RETIRED", page1="serve")
        if age_hours > RETENTION_HOURS or epoch_distance > MAX_EPOCH_DISTANCE:
            return Decision(cursor="MATCH_CURSOR_EPOCH_RETIRED", page1="serve")
        return Decision(cursor="serve", page1="serve")
    # retired / unknown
    return Decision(cursor="MATCH_CURSOR_EPOCH_RETIRED", page1="serve")


CASES = [
    # (state, age_h, epoch_dist, dict_dist, cursor, page1)
    ("current", 0.0, 0, 0, "serve", "serve"),
    ("current", 100.0, 0, 0, "serve", "serve"),
    ("superseded_safe", 1.0, 1, 0, "serve", "serve"),
    ("superseded_safe", 24.0, 4, 1, "serve", "serve"),  # all boundaries inclusive
    ("superseded_safe", 24.0 + 1 / 3600, 1, 0, "MATCH_CURSOR_EPOCH_RETIRED", "serve"),
    ("superseded_safe", 1.0, 5, 0, "MATCH_CURSOR_EPOCH_RETIRED", "serve"),
    ("superseded_safe", 1.0, 1, 2, "MATCH_CURSOR_DICT_RETIRED", "serve"),
    ("suspect", 0.0, 0, 0, "MATCH_CURSOR_EPOCH_UNSAFE", "503"),
    ("unsafe", 0.0, 1, 0, "MATCH_CURSOR_EPOCH_UNSAFE", "503"),
    ("retired", 0.0, 9, 0, "MATCH_CURSOR_EPOCH_RETIRED", "serve"),
    ("unknown", 0.0, 0, 0, "MATCH_CURSOR_EPOCH_RETIRED", "serve"),
]


@pytest.mark.parametrize(("state", "age", "edist", "ddist", "cursor", "page1"), CASES)
def test_servability_matrix(
    state: str, age: float, edist: int, ddist: int, cursor: str, page1: str
) -> None:
    decision = decide_servability(
        epoch_state=state, age_hours=age, epoch_distance=edist, dict_distance=ddist
    )
    assert decision.cursor == cursor
    assert decision.page1 == page1


def test_epoch_zero_sentinel_serves_empty() -> None:
    decision = decide_servability(
        epoch_state="current",
        age_hours=0.0,
        epoch_distance=0,
        dict_distance=0,
        is_epoch_zero=True,
    )
    assert decision.page1 == "serve_empty"


def test_suspect_and_unsafe_have_zero_servable_window() -> None:
    for state in ("suspect", "unsafe"):
        for age in (0.0, 1.0, 24.0):
            decision = decide_servability(
                epoch_state=state, age_hours=age, epoch_distance=0, dict_distance=0
            )
            assert decision.cursor != "serve"
            assert decision.page1 == "503"


def test_dict_retirement_takes_precedence_over_epoch_retirement() -> None:
    """Both expired: dict code wins (validation order: dict before epoch)."""
    decision = decide_servability(
        epoch_state="superseded_safe", age_hours=48.0, epoch_distance=9, dict_distance=2
    )
    assert decision.cursor == "MATCH_CURSOR_DICT_RETIRED"
