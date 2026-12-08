"""C4: retryable vs terminal states, re-eligibility, convergence.

Covers the M19/M25 behaviours the Gate 2 table tests left implicit:
exhausted transient scopes, idempotent refresh, the fail-closed
``may_extract`` gate, permission revocation/grant cycles, and a
production-shaped convergence simulation (shared per-run budget,
transient failures, dictionary bump, permission withdrawal) proving
bounded attempts and no terminal reattempts. Synthetic only.
"""

import pytest

from jobindex.skills.extraction.state import (
    BACKOFF_CAP_SECONDS,
    MAX_TRANSIENT_ATTEMPTS,
    Event,
    ExtractionRecord,
    InvalidTransition,
    State,
    apply,
    backoff_seconds,
    is_eligible,
    may_extract,
    success_event,
)


def rec(state: State, **kw: object) -> ExtractionRecord:
    return ExtractionRecord(state=state, content_hash="h1", dict_version=1, **kw)  # type: ignore[arg-type]


def test_exhausted_transient_scope_revives_only_on_external_change() -> None:
    record = rec(State.FAILED_TRANSIENT, attempts=MAX_TRANSIENT_ATTEMPTS)
    assert not is_eligible(record, now=10**9)
    bumped = apply(record, Event.DICTIONARY_BUMPED, new_dict_version=2)
    assert bumped.state is State.PENDING and bumped.attempts == 0
    assert is_eligible(bumped)
    changed = apply(record, Event.CONTENT_CHANGED, new_content_hash="h2")
    assert changed.state is State.PENDING and changed.attempts == 0


def test_backoff_is_capped() -> None:
    assert backoff_seconds(1) == 60.0
    assert backoff_seconds(20) == BACKOFF_CAP_SECONDS


def test_identical_content_refresh_is_idempotent() -> None:
    success = rec(State.SUCCESS, attempts=1)
    assert apply(success, Event.CONTENT_CHANGED, new_content_hash="h1") is success
    transient = rec(State.FAILED_TRANSIENT, attempts=3, next_retry_at=500.0)
    assert apply(transient, Event.CONTENT_CHANGED, new_content_hash="h1") is transient
    blocked = rec(State.PERMISSION_BLOCKED, purge_required=True)
    assert apply(blocked, Event.CONTENT_CHANGED, new_content_hash="h1") is blocked


def test_permission_grant_only_from_blocked() -> None:
    for state in State:
        if state is State.PERMISSION_BLOCKED:
            continue
        with pytest.raises(InvalidTransition):
            apply(rec(state), Event.PERMISSION_GRANTED)


def test_bump_while_blocked_updates_version_then_grant_reextracts() -> None:
    blocked = rec(State.SUCCESS)
    blocked = apply(blocked, Event.PERMISSION_WITHDRAWN)
    assert blocked.state is State.PERMISSION_BLOCKED and blocked.purge_required
    assert not may_extract(blocked, content_hash="h1", dict_version=1)
    blocked = apply(blocked, Event.DICTIONARY_BUMPED, new_dict_version=2)
    assert blocked.state is State.PERMISSION_BLOCKED and blocked.dict_version == 2
    blocked = apply(blocked, Event.PURGE_COMPLETED)
    assert not blocked.purge_required
    assert not may_extract(blocked, content_hash="h1", dict_version=2)
    granted = apply(blocked, Event.PERMISSION_GRANTED)
    assert granted.state is State.PENDING and granted.attempts == 0
    assert may_extract(granted, content_hash="h1", dict_version=2)


def test_may_extract_matrix() -> None:
    assert may_extract(rec(State.PENDING), content_hash="h1", dict_version=1)
    assert may_extract(rec(State.OUTDATED), content_hash="h1", dict_version=1)
    assert may_extract(rec(State.BUDGET_DEFERRED), content_hash="h1", dict_version=1)
    assert not may_extract(rec(State.SUCCESS), content_hash="h1", dict_version=1)
    assert not may_extract(rec(State.SUCCESS), content_hash="h2", dict_version=1)
    assert not may_extract(
        rec(State.SUCCESS_NONE_RECOGNIZED), content_hash="h1", dict_version=1
    )
    assert not may_extract(rec(State.UNAVAILABLE_RETRYABLE), content_hash="h1", dict_version=1)
    for state in (State.FAILED_PERMANENT, State.UNAVAILABLE_TERMINAL):
        assert not may_extract(rec(state), content_hash="h1", dict_version=1)
    due = rec(State.FAILED_TRANSIENT, attempts=1, next_retry_at=100.0)
    assert not may_extract(due, now=50.0, content_hash="h1", dict_version=1)
    assert may_extract(due, now=100.0, content_hash="h1", dict_version=1)
    purging = rec(State.PENDING, purge_required=True)
    assert not may_extract(purging, content_hash="h1", dict_version=1)


def test_success_event_mapping() -> None:
    assert success_event(recognized=True) is Event.EXTRACTION_SUCCEEDED
    assert success_event(recognized=False) is Event.EXTRACTION_SUCCEEDED_NONE


def test_convergence_under_budget_failures_bump_and_withdrawal() -> None:
    """M19/M25 simulation: 500 postings, 20/run budget, deterministic
    transient failures (every 7th first attempt), a dictionary bump
    at run 30, permission withdrawal for 10 postings at run 10 with
    re-grant at run 40. Asserts convergence, bounded attempts per
    scope, and that terminal/blocked records are never attempted.
    """
    n = 500
    records = [
        ExtractionRecord(state=State.PENDING, content_hash=f"h{i}", dict_version=1)
        for i in range(n)
    ]
    withdrawn = set(range(0, n, 50))  # 10 postings
    attempts_by_scope: dict[tuple[int, str, int], int] = {}
    terminal_attempts = 0
    run = 0
    while run < 200:
        run += 1
        now = run * 3600.0
        if run == 10:
            for i in withdrawn:
                records[i] = apply(records[i], Event.PERMISSION_WITHDRAWN)
        if run == 30:
            records = [
                apply(r, Event.DICTIONARY_BUMPED, new_dict_version=2) for r in records
            ]
        if run == 40:
            for i in withdrawn:
                records[i] = apply(records[i], Event.PURGE_COMPLETED)
                records[i] = apply(records[i], Event.PERMISSION_GRANTED)
        budget = 20
        for i, record in enumerate(records):
            if budget == 0:
                break
            if record.state.is_terminal or record.purge_required:
                if may_extract(
                    record, now=now, content_hash=record.content_hash,
                    dict_version=record.dict_version,
                ):
                    terminal_attempts += 1
                continue
            if not may_extract(
                record, now=now, content_hash=record.content_hash,
                dict_version=record.dict_version,
            ):
                continue
            budget -= 1
            scope = (i, record.content_hash, record.dict_version)
            attempts_by_scope[scope] = attempts_by_scope.get(scope, 0) + 1
            if i % 7 == 0 and record.attempts == 0:
                records[i] = apply(
                    record, Event.EXTRACTION_FAILED_TRANSIENT, now=now, error="flaky"
                )
            elif i % 11 == 0:
                records[i] = apply(record, Event.EXTRACTION_SUCCEEDED_NONE)
            else:
                records[i] = apply(record, Event.EXTRACTION_SUCCEEDED)
        if all(r.state.is_success for r in records):
            break
    assert run < 200, "did not converge"
    assert all(r.state.is_success for r in records)
    assert all(r.dict_version == 2 for r in records)
    assert terminal_attempts == 0
    assert max(attempts_by_scope.values()) <= MAX_TRANSIENT_ATTEMPTS
    # Idempotent refresh after convergence changes nothing.
    refreshed = [
        apply(r, Event.CONTENT_CHANGED, new_content_hash=r.content_hash)
        for r in records
    ]
    assert refreshed == records
