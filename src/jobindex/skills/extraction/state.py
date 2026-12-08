"""Extraction-state machine (M19 refinement, Gate 2 T2).

Pure transition logic over an immutable record: no I/O, no clock reads
(the caller passes ``now`` as epoch seconds). Retryable and terminal
states are distinguished explicitly; terminal states have no outgoing
retry transition and leave only through an external change (content
hash, description route, or permission).

States:
    pending                  awaiting (re-)extraction; retryable
    success                  extracted under current (hash, dict_version)
    success_none_recognized  success substate: no skills recognized
    failed_transient         retryable; bounded attempts + backoff
    failed_permanent         terminal per content hash (malformed/no text)
    budget_deferred          retryable next run
    unavailable_retryable    detail fetch pending / route temporarily down
    unavailable_terminal     no description route; terminal until route change
    permission_blocked       terminal until permission change; purge flag
    outdated                 retryable re-extraction (dictionary moved)

Attempt counters are scoped per ``(content_hash, dict_version)``: a
dictionary bump or content change starts a fresh bounded budget.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

MAX_TRANSIENT_ATTEMPTS = 5
BACKOFF_BASE_SECONDS = 60.0
BACKOFF_CAP_SECONDS = 3600.0


class State(StrEnum):
    PENDING = "pending"
    SUCCESS = "success"
    SUCCESS_NONE_RECOGNIZED = "success_none_recognized"
    FAILED_TRANSIENT = "failed_transient"
    FAILED_PERMANENT = "failed_permanent"
    BUDGET_DEFERRED = "budget_deferred"
    UNAVAILABLE_RETRYABLE = "unavailable_retryable"
    UNAVAILABLE_TERMINAL = "unavailable_terminal"
    PERMISSION_BLOCKED = "permission_blocked"
    OUTDATED = "outdated"

    @property
    def is_success(self) -> bool:
        return self in (State.SUCCESS, State.SUCCESS_NONE_RECOGNIZED)

    @property
    def is_terminal(self) -> bool:
        """Terminal states never retry without an external change."""
        return self in (
            State.FAILED_PERMANENT,
            State.UNAVAILABLE_TERMINAL,
            State.PERMISSION_BLOCKED,
        )


class Event(StrEnum):
    EXTRACTION_SUCCEEDED = "extraction_succeeded"
    EXTRACTION_SUCCEEDED_NONE = "extraction_succeeded_none"
    EXTRACTION_FAILED_TRANSIENT = "extraction_failed_transient"
    EXTRACTION_FAILED_PERMANENT = "extraction_failed_permanent"
    BUDGET_DEFERRED = "budget_deferred"
    DETAIL_UNAVAILABLE_RETRYABLE = "detail_unavailable_retryable"
    DETAIL_UNAVAILABLE_TERMINAL = "detail_unavailable_terminal"
    DETAIL_AVAILABLE = "detail_available"
    ROUTE_AVAILABLE = "route_available"
    DICTIONARY_BUMPED = "dictionary_bumped"
    PERMISSION_GRANTED = "permission_granted"
    PERMISSION_WITHDRAWN = "permission_withdrawn"
    PURGE_COMPLETED = "purge_completed"
    CONTENT_CHANGED = "content_changed"


class InvalidTransition(ValueError):
    """Raised when an event is not defined for the current state."""


@dataclass(frozen=True)
class ExtractionRecord:
    """Extraction state for one posting occurrence."""

    state: State = State.PENDING
    content_hash: str = ""
    dict_version: int = 0
    attempts: int = 0  # scoped per (content_hash, dict_version)
    next_retry_at: float | None = None
    purge_required: bool = False
    last_error: str = ""

    @property
    def attempt_scope(self) -> tuple[str, int]:
        return (self.content_hash, self.dict_version)


def backoff_seconds(attempts: int) -> float:
    """Exponential backoff for the *attempts*-th transient failure."""
    return min(BACKOFF_BASE_SECONDS * (2.0 ** max(attempts - 1, 0)), BACKOFF_CAP_SECONDS)


# States from which an extraction attempt outcome may be recorded.
_ATTEMPTABLE = frozenset(
    {
        State.PENDING,
        State.OUTDATED,
        State.BUDGET_DEFERRED,
        State.UNAVAILABLE_RETRYABLE,
        State.FAILED_TRANSIENT,
    }
)

# Transition table: (state, event) -> resulting state. Events whose
# result depends on counters/parameters are handled in ``apply`` and
# listed here with their nominal target for auditability.
TRANSITIONS: dict[tuple[State, Event], State] = {}
for _s in _ATTEMPTABLE:
    TRANSITIONS[(_s, Event.EXTRACTION_SUCCEEDED)] = State.SUCCESS
    TRANSITIONS[(_s, Event.EXTRACTION_SUCCEEDED_NONE)] = State.SUCCESS_NONE_RECOGNIZED
    TRANSITIONS[(_s, Event.EXTRACTION_FAILED_TRANSIENT)] = State.FAILED_TRANSIENT
    TRANSITIONS[(_s, Event.EXTRACTION_FAILED_PERMANENT)] = State.FAILED_PERMANENT
    TRANSITIONS[(_s, Event.BUDGET_DEFERRED)] = State.BUDGET_DEFERRED
    TRANSITIONS[(_s, Event.DETAIL_UNAVAILABLE_RETRYABLE)] = State.UNAVAILABLE_RETRYABLE
    TRANSITIONS[(_s, Event.DETAIL_UNAVAILABLE_TERMINAL)] = State.UNAVAILABLE_TERMINAL
TRANSITIONS[(State.UNAVAILABLE_RETRYABLE, Event.DETAIL_AVAILABLE)] = State.PENDING
TRANSITIONS[(State.UNAVAILABLE_TERMINAL, Event.ROUTE_AVAILABLE)] = State.PENDING
TRANSITIONS[(State.SUCCESS, Event.DICTIONARY_BUMPED)] = State.OUTDATED
TRANSITIONS[(State.SUCCESS_NONE_RECOGNIZED, Event.DICTIONARY_BUMPED)] = State.OUTDATED
TRANSITIONS[(State.FAILED_TRANSIENT, Event.DICTIONARY_BUMPED)] = State.PENDING
TRANSITIONS[(State.PENDING, Event.DICTIONARY_BUMPED)] = State.PENDING
TRANSITIONS[(State.OUTDATED, Event.DICTIONARY_BUMPED)] = State.OUTDATED
TRANSITIONS[(State.BUDGET_DEFERRED, Event.DICTIONARY_BUMPED)] = State.BUDGET_DEFERRED
TRANSITIONS[(State.UNAVAILABLE_RETRYABLE, Event.DICTIONARY_BUMPED)] = (
    State.UNAVAILABLE_RETRYABLE
)
TRANSITIONS[(State.UNAVAILABLE_TERMINAL, Event.DICTIONARY_BUMPED)] = (
    State.UNAVAILABLE_TERMINAL
)
TRANSITIONS[(State.FAILED_PERMANENT, Event.DICTIONARY_BUMPED)] = State.FAILED_PERMANENT
TRANSITIONS[(State.PERMISSION_BLOCKED, Event.DICTIONARY_BUMPED)] = State.PERMISSION_BLOCKED
TRANSITIONS[(State.PERMISSION_BLOCKED, Event.PERMISSION_GRANTED)] = State.PENDING
for _s in State:
    TRANSITIONS[(_s, Event.PERMISSION_WITHDRAWN)] = State.PERMISSION_BLOCKED
    TRANSITIONS[(_s, Event.PURGE_COMPLETED)] = _s
    TRANSITIONS[(_s, Event.CONTENT_CHANGED)] = (
        State.PERMISSION_BLOCKED if _s is State.PERMISSION_BLOCKED else State.PENDING
    )


def apply(
    record: ExtractionRecord,
    event: Event,
    *,
    now: float = 0.0,
    new_dict_version: int | None = None,
    new_content_hash: str | None = None,
    error: str = "",
) -> ExtractionRecord:
    """Apply *event* to *record*, returning the next record (pure)."""
    target = TRANSITIONS.get((record.state, event))
    if target is None:
        raise InvalidTransition(f"{event} not defined from {record.state}")

    if event is Event.PERMISSION_WITHDRAWN:
        return replace(
            record, state=State.PERMISSION_BLOCKED, purge_required=True,
            next_retry_at=None, last_error=error or record.last_error,
        )
    if event is Event.PURGE_COMPLETED:
        return replace(record, purge_required=False)
    if event is Event.PERMISSION_GRANTED:
        return replace(record, state=State.PENDING, attempts=0, next_retry_at=None)
    if event is Event.CONTENT_CHANGED:
        if new_content_hash is None:
            raise InvalidTransition("content_changed requires new_content_hash")
        if new_content_hash == record.content_hash:
            # Idempotent refresh (C4): re-observing identical content
            # never resets attempts or discards a success; convergence
            # under repeated refresh depends on this.
            return record
        if record.state is State.PERMISSION_BLOCKED:
            return replace(record, content_hash=new_content_hash)
        return replace(
            record, state=State.PENDING, content_hash=new_content_hash,
            attempts=0, next_retry_at=None, last_error="",
        )
    if event is Event.DICTIONARY_BUMPED:
        if new_dict_version is None:
            raise InvalidTransition("dictionary_bumped requires new_dict_version")
        if record.state is State.FAILED_TRANSIENT:
            # Fresh attempt scope under the new dictionary version.
            return replace(
                record, state=State.PENDING, dict_version=new_dict_version,
                attempts=0, next_retry_at=None,
            )
        return replace(record, state=target, dict_version=new_dict_version)
    if event is Event.EXTRACTION_FAILED_TRANSIENT:
        attempts = record.attempts + 1
        return replace(
            record, state=State.FAILED_TRANSIENT, attempts=attempts,
            next_retry_at=now + backoff_seconds(attempts), last_error=error,
        )
    if event is Event.EXTRACTION_FAILED_PERMANENT:
        return replace(
            record, state=State.FAILED_PERMANENT, attempts=record.attempts + 1,
            next_retry_at=None, last_error=error,
        )
    if event in (Event.EXTRACTION_SUCCEEDED, Event.EXTRACTION_SUCCEEDED_NONE):
        return replace(
            record, state=target, attempts=record.attempts + 1,
            next_retry_at=None, last_error="",
        )
    return replace(record, state=target, next_retry_at=None, last_error=error)


def is_eligible(record: ExtractionRecord, *, now: float = 0.0) -> bool:
    """True when the posting may be (re-)extracted in the current run."""
    if record.state in (State.PENDING, State.OUTDATED, State.BUDGET_DEFERRED):
        return True
    if record.state is State.FAILED_TRANSIENT:
        if record.attempts >= MAX_TRANSIENT_ATTEMPTS:
            return False
        return record.next_retry_at is None or now >= record.next_retry_at
    return False


def skip_current(record: ExtractionRecord, *, content_hash: str, dict_version: int) -> bool:
    """M19 skip rule: success state with unchanged (hash, dict_version)."""
    return (
        record.state.is_success
        and record.content_hash == content_hash
        and record.dict_version == dict_version
    )


def may_extract(
    record: ExtractionRecord,
    *,
    now: float = 0.0,
    content_hash: str,
    dict_version: int,
) -> bool:
    """Fail-closed extraction gate for callers (C4).

    Extraction may run only when the record is eligible, not skipped
    as current, and no permission/purge restriction applies. A success
    recorded under an older dictionary version is not extractable
    until the caller applies ``DICTIONARY_BUMPED`` (moving it to
    ``outdated``); a permission-blocked or purge-pending record never
    extracts, regardless of eligibility inputs.
    """
    if record.purge_required or record.state is State.PERMISSION_BLOCKED:
        return False
    if record.state.is_terminal:
        return False
    if skip_current(record, content_hash=content_hash, dict_version=dict_version):
        return False
    return is_eligible(record, now=now)


def success_event(*, recognized: bool) -> Event:
    """Map an extraction outcome to its success event (C4).

    Present-but-empty or whitespace-only description text extracts to
    ``EXTRACTION_SUCCEEDED_NONE`` (a success substate), never to a
    permanent failure: ``FAILED_PERMANENT`` is reserved for
    caller-side malformed/undecodable content, and a missing
    description is an ``unavailable_*`` route state, not an extraction
    outcome.
    """
    return Event.EXTRACTION_SUCCEEDED if recognized else Event.EXTRACTION_SUCCEEDED_NONE
