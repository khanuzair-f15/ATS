"""API-boundary validation and privacy-safe helpers for matching (C6).

The Gate 4 ``POST /api/match`` route must validate everything a client
sends before any candidate query runs. This module is the pure-logic
core of that boundary:

- ``validate_skill_set_for_match``: canonicalizes the client skill set
  and checks dictionary compatibility against the pinned dictionary
  version's visible skill IDs. Rejection is *generic*: unknown,
  retired, not-yet-introduced and restricted skill IDs produce the
  identical error, so the response cannot be used to probe which IDs
  exist or which are restricted (M17: restricted skills must not
  influence observable match metadata — including error shape).
- ``validate_sort_mode``: Phase 0 accepts only the frozen match order.
- ``log_safe_cursor_summary``: the allowlisted cursor fields that may
  appear in logs/metrics. Fingerprints, MACs, salts, raw skill arrays
  and error ``reason`` strings are never loggable.
- ``detail_fetch_rejection_event``: maps a Track B limiter rejection
  class to the extraction state-machine event (Gate 1B re-base,
  ADMISSION_DESIGN [B-G2] point 4). Limiter rejection is always
  retryable; it never produces a terminal state.

No skill array is retained by any function here: inputs are validated
and returned as canonical tuples for the caller's request scope only.
"""

from __future__ import annotations

from collections.abc import Iterable
from collections.abc import Set as AbstractSet
from typing import Literal

from jobindex.skills.extraction.state import Event
from jobindex.skills.matching.cursor import (
    SORT_MODE_MATCH,
    MatchCursorPayload,
    canonical_skill_ids,
)

# Client-visible rejection code for every skill-set boundary failure.
# One code for all causes (empty, oversized, malformed, unknown,
# retired, restricted): per-cause codes would leak dictionary state.
CODE_SKILL_SET_INVALID = "MATCH_SKILL_SET_INVALID"
CODE_SORT_MODE_INVALID = "MATCH_SORT_MODE_INVALID"

DetailFetchRejection = Literal[
    "rate_limited", "quota_exhausted", "concurrency_full", "domain_unavailable"
]


class BoundaryRejection(ValueError):
    """Generic boundary rejection; ``code`` is the only client-visible part."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def validate_skill_set_for_match(
    skill_ids: Iterable[int],
    *,
    visible_skill_ids: AbstractSet[int],
) -> tuple[int, ...]:
    """Canonicalize ``skill_ids`` and require dictionary visibility.

    ``visible_skill_ids`` is the pinned dictionary version's visible
    set (``Dictionary.visible_skill_ids()``): introduced at or before
    the version and not retired in it. Any ID outside the set —
    unknown, retired, future, or restricted — rejects the whole set
    with the generic code; the error names no ID and no cause.
    """
    try:
        canonical = canonical_skill_ids(tuple(skill_ids))
    except ValueError as exc:
        raise BoundaryRejection(CODE_SKILL_SET_INVALID) from exc
    if any(sid not in visible_skill_ids for sid in canonical):
        raise BoundaryRejection(CODE_SKILL_SET_INVALID)
    return canonical


def validate_sort_mode(sort_mode: str) -> str:
    """Phase 0 serves exactly the frozen match order; anything else 400s."""
    if sort_mode != SORT_MODE_MATCH:
        raise BoundaryRejection(CODE_SORT_MODE_INVALID)
    return sort_mode


def log_safe_cursor_summary(payload: MatchCursorPayload) -> dict[str, object]:
    """Allowlisted cursor fields for logs/metrics (never fp/MAC/salt)."""
    return {
        "kid": payload.kid,
        "dict_version": payload.dict_version,
        "weight_epoch": payload.weight_epoch,
        "formula_version": payload.formula_version,
        "cursor_version": payload.version,
    }


def detail_fetch_rejection_event(rejection: DetailFetchRejection) -> Event:
    """Map a B limiter rejection to a retryable extraction event.

    Rate/concurrency/domain rejections defer to the next run; daily
    quota exhaustion also defers (next-eligible time, when B provides
    one, is scheduling metadata, not a state change). No limiter
    rejection maps to a terminal event.
    """
    mapping: dict[DetailFetchRejection, Event] = {
        "rate_limited": Event.BUDGET_DEFERRED,
        "quota_exhausted": Event.BUDGET_DEFERRED,
        "concurrency_full": Event.BUDGET_DEFERRED,
        "domain_unavailable": Event.BUDGET_DEFERRED,
    }
    return mapping[rejection]
