"""M19 transition-table completeness (M24 X1/X2, schema-free part).

Runs against the Gate 2 pure state machine today. At Gate 3 the same
assertions must also hold for the DB-enforced state column (M24 X1
schema part); this module is kept and the DB assertions added beside
it, per the folder README.
"""

from __future__ import annotations

import pytest

from jobindex.skills.extraction.state import (
    MAX_TRANSIENT_ATTEMPTS,
    TRANSITIONS,
    Event,
    ExtractionRecord,
    InvalidTransition,
    State,
    apply,
    is_eligible,
    skip_current,
)

ATTEMPT_OUTCOMES = (
    Event.EXTRACTION_SUCCEEDED,
    Event.EXTRACTION_SUCCEEDED_NONE,
    Event.EXTRACTION_FAILED_TRANSIENT,
    Event.EXTRACTION_FAILED_PERMANENT,
    Event.BUDGET_DEFERRED,
    Event.DETAIL_UNAVAILABLE_RETRYABLE,
    Event.DETAIL_UNAVAILABLE_TERMINAL,
)

TERMINAL = (State.FAILED_PERMANENT, State.UNAVAILABLE_TERMINAL, State.PERMISSION_BLOCKED)


def _record(state: State, **kw: object) -> ExtractionRecord:
    return ExtractionRecord(state=state, content_hash="h1", dict_version=1, **kw)  # type: ignore[arg-type]


def test_every_state_event_pair_is_defined_or_rejected() -> None:
    """Completeness: no (state, event) pair is silently undefined."""
    for state in State:
        for event in Event:
            record = _record(state)
            if (state, event) in TRANSITIONS:
                apply(
                    record,
                    event,
                    now=1000.0,
                    new_dict_version=2,
                    new_content_hash="h2",
                )
            else:
                with pytest.raises(InvalidTransition):
                    apply(
                        record,
                        event,
                        now=1000.0,
                        new_dict_version=2,
                        new_content_hash="h2",
                    )


def test_terminal_states_have_no_retry_edge() -> None:
    """Terminal states never accept an extraction-attempt outcome."""
    for state in TERMINAL:
        assert state.is_terminal
        for event in ATTEMPT_OUTCOMES:
            assert (state, event) not in TRANSITIONS
        assert not is_eligible(_record(state), now=10**9)


def test_retryable_states_are_exactly_the_eligible_set() -> None:
    eligible = {s for s in State if is_eligible(_record(s), now=10**9)}
    assert eligible == {
        State.PENDING,
        State.OUTDATED,
        State.BUDGET_DEFERRED,
        State.FAILED_TRANSIENT,
    }


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (State.SUCCESS, State.OUTDATED),
        (State.SUCCESS_NONE_RECOGNIZED, State.OUTDATED),
        (State.FAILED_TRANSIENT, State.PENDING),
        (State.FAILED_PERMANENT, State.FAILED_PERMANENT),
        (State.PERMISSION_BLOCKED, State.PERMISSION_BLOCKED),
        (State.UNAVAILABLE_TERMINAL, State.UNAVAILABLE_TERMINAL),
    ],
)
def test_dictionary_bump_reeligibility(before: State, after: State) -> None:
    out = apply(_record(before, attempts=3), Event.DICTIONARY_BUMPED, new_dict_version=2)
    assert out.state is after
    assert out.dict_version == 2
    if before is State.FAILED_TRANSIENT:
        assert out.attempts == 0  # fresh (hash, dict_version) scope


def test_permission_grant_and_withdrawal() -> None:
    granted = apply(_record(State.PERMISSION_BLOCKED), Event.PERMISSION_GRANTED)
    assert granted.state is State.PENDING
    assert granted.attempts == 0
    for state in State:
        withdrawn = apply(_record(state), Event.PERMISSION_WITHDRAWN)
        assert withdrawn.state is State.PERMISSION_BLOCKED
        assert withdrawn.purge_required
        purged = apply(withdrawn, Event.PURGE_COMPLETED)
        assert not purged.purge_required
        assert purged.state is State.PERMISSION_BLOCKED


def test_content_change_reeligibility_except_permission_blocked() -> None:
    for state in State:
        out = apply(_record(state, attempts=2), Event.CONTENT_CHANGED, new_content_hash="h2")
        assert out.content_hash == "h2"
        if state is State.PERMISSION_BLOCKED:
            assert out.state is State.PERMISSION_BLOCKED
        else:
            assert out.state is State.PENDING
            assert out.attempts == 0


def test_transient_attempts_bounded_per_scope() -> None:
    record = _record(State.PENDING)
    for i in range(MAX_TRANSIENT_ATTEMPTS):
        record = apply(record, Event.EXTRACTION_FAILED_TRANSIENT, now=float(i * 10000))
        assert record.attempts == i + 1
    assert not is_eligible(record, now=10**9)
    # A dictionary bump opens a fresh bounded scope.
    record = apply(record, Event.DICTIONARY_BUMPED, new_dict_version=2)
    assert is_eligible(record, now=10**9)


def test_skip_rule_requires_success_and_unchanged_scope() -> None:
    ok = _record(State.SUCCESS)
    assert skip_current(ok, content_hash="h1", dict_version=1)
    assert not skip_current(ok, content_hash="h2", dict_version=1)
    assert not skip_current(ok, content_hash="h1", dict_version=2)
    none_ok = _record(State.SUCCESS_NONE_RECOGNIZED)
    assert skip_current(none_ok, content_hash="h1", dict_version=1)
    assert not skip_current(_record(State.PENDING), content_hash="h1", dict_version=1)


def test_budget_deferred_is_retryable_never_terminal() -> None:
    """M24 X4 pure part: budget deferral never lands in a terminal state."""
    out = apply(_record(State.PENDING), Event.BUDGET_DEFERRED)
    assert out.state is State.BUDGET_DEFERRED
    assert not out.state.is_terminal
    assert is_eligible(out)
