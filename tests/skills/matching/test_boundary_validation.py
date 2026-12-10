"""C6 API-boundary tests: generic skill-set rejection (no dictionary
probing), sort-mode freeze, log-safe cursor summaries, and the
limiter-rejection -> extraction-state mapping."""

from __future__ import annotations

import pytest

from jobindex.skills.extraction.state import Event, ExtractionRecord, State, apply
from jobindex.skills.matching import boundary as bd
from jobindex.skills.matching import cursor as mc

VISIBLE = frozenset({1, 2, 3, 10, 20})


def test_valid_set_canonicalizes() -> None:
    assert bd.validate_skill_set_for_match([20, 1, 20, 3], visible_skill_ids=VISIBLE) == (
        1,
        3,
        20,
    )


@pytest.mark.parametrize(
    "bad",
    [
        [],  # empty
        [999],  # unknown
        [1, 999],  # one unknown among valid
        [0],  # malformed id
        [-5],  # malformed id
        [True],  # bool is not an id
        list(range(1, 202)),  # oversized (>200)
    ],
)
def test_every_bad_set_rejects_with_the_same_generic_code(bad: list[object]) -> None:
    with pytest.raises(bd.BoundaryRejection) as excinfo:
        bd.validate_skill_set_for_match(bad, visible_skill_ids=VISIBLE)  # type: ignore[arg-type]
    assert excinfo.value.code == bd.CODE_SKILL_SET_INVALID
    # The error must not name the offending ID or cause.
    assert str(excinfo.value) == bd.CODE_SKILL_SET_INVALID


def test_unknown_and_retired_are_indistinguishable() -> None:
    """Retired-in-this-version IDs are simply absent from the visible
    set, so probing cannot distinguish unknown vs retired vs future."""
    codes = set()
    for probe in ([999], [4], [1, 4], [2, 999]):
        with pytest.raises(bd.BoundaryRejection) as excinfo:
            bd.validate_skill_set_for_match(probe, visible_skill_ids=VISIBLE)
        codes.add(excinfo.value.code)
    assert codes == {bd.CODE_SKILL_SET_INVALID}


def test_sort_mode_frozen() -> None:
    assert bd.validate_sort_mode(mc.SORT_MODE_MATCH) == mc.SORT_MODE_MATCH
    for bad in ("newest", "", "MATCH_SCORE", "match-score"):
        with pytest.raises(bd.BoundaryRejection) as excinfo:
            bd.validate_sort_mode(bad)
        assert excinfo.value.code == bd.CODE_SORT_MODE_INVALID


def test_log_safe_summary_is_allowlist_only() -> None:
    payload = mc.MatchCursorPayload(
        version=1,
        kid="kid-2026-12-a",
        fingerprint="3d3d4d4811e75cfc44d54ad04e37f6ec",
        dict_version=8,
        weight_epoch=4,
        formula_version="idf1000_ln_v1",
        filter_hash="d" * 64,
        score=8123,
        sort_at=None,
        job_id=4242,
    )
    summary = bd.log_safe_cursor_summary(payload)
    assert summary == {
        "kid": "kid-2026-12-a",
        "dict_version": 8,
        "weight_epoch": 4,
        "formula_version": "idf1000_ln_v1",
        "cursor_version": 1,
    }
    rendered = repr(summary)
    assert payload.fingerprint not in rendered
    assert payload.filter_hash not in rendered
    assert "4242" not in rendered


@pytest.mark.parametrize(
    "rejection", ["rate_limited", "quota_exhausted", "concurrency_full", "domain_unavailable"]
)
def test_limiter_rejection_is_always_retryable(rejection: str) -> None:
    event = bd.detail_fetch_rejection_event(rejection)  # type: ignore[arg-type]
    assert event is Event.BUDGET_DEFERRED
    # The mapped event must land in a non-terminal state from PENDING.
    record = apply(ExtractionRecord(), event)
    assert record.state is State.BUDGET_DEFERRED
    assert not record.state.is_terminal
