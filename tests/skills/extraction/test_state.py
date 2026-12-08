"""Extraction-state machine tests: every transition + re-eligibility."""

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

ATTEMPTABLE = [
    State.PENDING, State.OUTDATED, State.BUDGET_DEFERRED,
    State.UNAVAILABLE_RETRYABLE, State.FAILED_TRANSIENT,
]


def rec(state: State, **kw: object) -> ExtractionRecord:
    return ExtractionRecord(state=state, content_hash="h1", dict_version=1, **kw)  # type: ignore[arg-type]


@pytest.mark.parametrize("state", ATTEMPTABLE)
def test_attempt_outcomes(state: State) -> None:
    assert apply(rec(state), Event.EXTRACTION_SUCCEEDED).state is State.SUCCESS
    none = apply(rec(state), Event.EXTRACTION_SUCCEEDED_NONE)
    assert none.state is State.SUCCESS_NONE_RECOGNIZED and none.state.is_success
    assert apply(rec(state), Event.BUDGET_DEFERRED).state is State.BUDGET_DEFERRED
    assert apply(rec(state), Event.DETAIL_UNAVAILABLE_RETRYABLE).state is (
        State.UNAVAILABLE_RETRYABLE
    )
    assert apply(rec(state), Event.DETAIL_UNAVAILABLE_TERMINAL).state is (
        State.UNAVAILABLE_TERMINAL
    )


def test_transient_backoff_and_bound() -> None:
    r = rec(State.PENDING)
    for attempt in range(1, MAX_TRANSIENT_ATTEMPTS + 1):
        r = apply(r, Event.EXTRACTION_FAILED_TRANSIENT, now=1000.0, error="boom")
        assert r.attempts == attempt
        assert r.next_retry_at is not None and r.next_retry_at > 1000.0
    assert not is_eligible(r, now=10**9)  # bounded: exhausted scope never retries
    due = apply(rec(State.PENDING), Event.EXTRACTION_FAILED_TRANSIENT, now=0.0)
    assert not is_eligible(due, now=30.0)
    assert is_eligible(due, now=61.0)


def test_dictionary_bump_rules() -> None:
    for state in (State.SUCCESS, State.SUCCESS_NONE_RECOGNIZED):
        bumped = apply(rec(state), Event.DICTIONARY_BUMPED, new_dict_version=2)
        assert bumped.state is State.OUTDATED and bumped.dict_version == 2
    transient = apply(
        rec(State.FAILED_TRANSIENT, attempts=4), Event.DICTIONARY_BUMPED, new_dict_version=2
    )
    assert transient.state is State.PENDING and transient.attempts == 0
    assert transient.attempt_scope == ("h1", 2)
    assert apply(rec(State.FAILED_PERMANENT), Event.DICTIONARY_BUMPED,
                 new_dict_version=2).state is State.FAILED_PERMANENT
    assert apply(rec(State.PERMISSION_BLOCKED), Event.DICTIONARY_BUMPED,
                 new_dict_version=2).state is State.PERMISSION_BLOCKED


def test_permission_rules() -> None:
    for state in State:
        withdrawn = apply(rec(state), Event.PERMISSION_WITHDRAWN)
        assert withdrawn.state is State.PERMISSION_BLOCKED
        assert withdrawn.purge_required
    granted = apply(rec(State.PERMISSION_BLOCKED, purge_required=True),
                    Event.PERMISSION_GRANTED)
    assert granted.state is State.PENDING
    purged = apply(rec(State.PERMISSION_BLOCKED, purge_required=True), Event.PURGE_COMPLETED)
    assert not purged.purge_required and purged.state is State.PERMISSION_BLOCKED


def test_content_change_rules() -> None:
    for state in State:
        changed = apply(rec(state, attempts=3), Event.CONTENT_CHANGED, new_content_hash="h2")
        if state is State.PERMISSION_BLOCKED:
            assert changed.state is State.PERMISSION_BLOCKED
        else:
            assert changed.state is State.PENDING and changed.attempts == 0
        assert changed.content_hash == "h2"


def test_terminal_states_never_retry() -> None:
    for state in (State.FAILED_PERMANENT, State.UNAVAILABLE_TERMINAL,
                  State.PERMISSION_BLOCKED):
        assert state.is_terminal
        assert not is_eligible(rec(state), now=10**9)
        for event in (Event.EXTRACTION_SUCCEEDED, Event.EXTRACTION_FAILED_TRANSIENT,
                      Event.BUDGET_DEFERRED):
            with pytest.raises(InvalidTransition):
                apply(rec(state), event)


def test_route_and_detail_availability() -> None:
    assert apply(rec(State.UNAVAILABLE_TERMINAL), Event.ROUTE_AVAILABLE).state is State.PENDING
    assert apply(rec(State.UNAVAILABLE_RETRYABLE), Event.DETAIL_AVAILABLE).state is State.PENDING
    with pytest.raises(InvalidTransition):
        apply(rec(State.SUCCESS), Event.ROUTE_AVAILABLE)


def test_eligibility_and_skip_rule() -> None:
    assert is_eligible(rec(State.PENDING))
    assert is_eligible(rec(State.OUTDATED))
    assert is_eligible(rec(State.BUDGET_DEFERRED))
    assert not is_eligible(rec(State.SUCCESS))
    assert not is_eligible(rec(State.UNAVAILABLE_RETRYABLE))
    success = rec(State.SUCCESS)
    assert skip_current(success, content_hash="h1", dict_version=1)
    assert not skip_current(success, content_hash="h2", dict_version=1)
    assert not skip_current(success, content_hash="h1", dict_version=2)
    assert not skip_current(rec(State.FAILED_TRANSIENT), content_hash="h1", dict_version=1)


def test_transition_table_covers_every_state() -> None:
    states_in_table = {state for state, _event in TRANSITIONS}
    assert states_in_table == set(State)
    # Every table entry applies without raising (with required params).
    for (state, event), _target in TRANSITIONS.items():
        apply(rec(state), event, now=0.0, new_dict_version=2, new_content_hash="h2")
