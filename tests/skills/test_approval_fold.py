"""Offline tests for the two-key skill eligibility fold (Gate 3a).

Pins the skill-key fold (recorded_seq total order, F-C7-1), the
publication-key fold it composes with (F mf1 ordering + ambiguity
fail-closed), and the M23 basis gate. All source keys are synthetic;
nothing touches a database.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from jobindex.skills.approval_fold import (
    eligible_sources,
    is_source_eligible,
    latest_skill_decision_by_source,
    skill_approved_sources,
)

T0 = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)
SRC = "syntheticpub-acme-test"
OTHER = "syntheticpub-beta-test"


def _skill(source_key: str, decision: str, recorded_seq: int) -> SimpleNamespace:
    return SimpleNamespace(source_key=source_key, decision=decision, recorded_seq=recorded_seq)


def _pub(
    source_key: str,
    decision: str,
    *,
    decided_at: datetime = T0,
    recorded_at: datetime | None = None,
    record_seq: int = 1,
) -> SimpleNamespace:
    return SimpleNamespace(
        source_key=source_key,
        decision=decision,
        decided_at=decided_at,
        recorded_at=recorded_at if recorded_at is not None else decided_at,
        record_seq=record_seq,
    )


# --- skill-key fold: recorded_seq total order -------------------------------


def test_skill_fold_empty_approves_nothing() -> None:
    assert skill_approved_sources([]) == frozenset()


def test_skill_fold_single_approve() -> None:
    assert skill_approved_sources([_skill(SRC, "approve", 1)]) == frozenset({SRC})


def test_skill_fold_latest_seq_wins_revoke_removes() -> None:
    records = [_skill(SRC, "approve", 1), _skill(SRC, "revoke", 2)]
    assert skill_approved_sources(records) == frozenset()
    # Input order must not matter: recorded_seq is the total order.
    assert skill_approved_sources(list(reversed(records))) == frozenset()


def test_skill_fold_reapprove_after_revoke_restores() -> None:
    records = [_skill(SRC, "approve", 1), _skill(SRC, "revoke", 2), _skill(SRC, "approve", 3)]
    assert skill_approved_sources(records) == frozenset({SRC})


def test_skill_fold_same_stamp_pair_orders_by_seq() -> None:
    """F-C7-1: a same-transaction approve+revoke folds by recorded_seq.

    Under the retired (decided_at, recorded_at, id) ordering this pair
    could fold to 'approve'; the seq order makes the revoke final.
    """
    records = [_skill(SRC, "revoke", 7), _skill(SRC, "approve", 6)]
    assert skill_approved_sources(records) == frozenset()
    latest = latest_skill_decision_by_source(records)
    assert latest[SRC].decision == "revoke"
    assert latest[SRC].recorded_seq == 7


def test_skill_fold_unknown_decision_never_approves() -> None:
    assert skill_approved_sources([_skill(SRC, "maybe", 1)]) == frozenset()


def test_skill_fold_seq_tie_conflict_fails_closed() -> None:
    """Conflicting decisions at the greatest seq: ambiguous, excluded."""
    records = [_skill(SRC, "approve", 5), _skill(SRC, "revoke", 5)]
    assert skill_approved_sources(records) == frozenset()
    assert SRC not in latest_skill_decision_by_source(records)


def test_skill_fold_seq_tie_agreement_approves() -> None:
    records = [_skill(SRC, "approve", 5), _skill(SRC, "approve", 5)]
    assert skill_approved_sources(records) == frozenset({SRC})


def test_skill_fold_sources_are_independent() -> None:
    records = [
        _skill(SRC, "approve", 1),
        _skill(OTHER, "approve", 2),
        _skill(OTHER, "revoke", 3),
    ]
    assert skill_approved_sources(records) == frozenset({SRC})


# --- two-key eligibility ------------------------------------------------------


def test_two_key_all_legs_pass() -> None:
    assert is_source_eligible(
        SRC,
        [_pub(SRC, "approve")],
        [_skill(SRC, "approve", 1)],
        {SRC: "permitted"},
    )


def test_two_key_publication_revoke_blocks() -> None:
    pub = [
        _pub(SRC, "approve", record_seq=1),
        _pub(SRC, "revoke", decided_at=T0 + timedelta(days=1), record_seq=2),
    ]
    assert not is_source_eligible(SRC, pub, [_skill(SRC, "approve", 1)], {SRC: "permitted"})


def test_two_key_skill_revoke_blocks() -> None:
    skill = [_skill(SRC, "approve", 1), _skill(SRC, "revoke", 2)]
    assert not is_source_eligible(SRC, [_pub(SRC, "approve")], skill, {SRC: "permitted"})


def test_two_key_missing_publication_record_blocks() -> None:
    assert not is_source_eligible(SRC, [], [_skill(SRC, "approve", 1)], {SRC: "permitted"})


def test_two_key_missing_skill_record_blocks() -> None:
    assert not is_source_eligible(SRC, [_pub(SRC, "approve")], [], {SRC: "permitted"})


def test_two_key_publication_ambiguity_blocks() -> None:
    """F mf1: same-stamp approve+revoke on the publication key fails closed."""
    pub = [_pub(SRC, "approve", record_seq=1), _pub(SRC, "revoke", record_seq=2)]
    assert not is_source_eligible(SRC, pub, [_skill(SRC, "approve", 1)], {SRC: "permitted"})


def test_two_key_publication_decision_time_beats_record_seq() -> None:
    """A late-recorded earlier approve does not override a later revoke."""
    pub = [
        _pub(SRC, "revoke", decided_at=T0 + timedelta(days=2), record_seq=1),
        _pub(
            SRC,
            "approve",
            decided_at=T0,
            recorded_at=T0 + timedelta(days=3),
            record_seq=2,
        ),
    ]
    assert not is_source_eligible(SRC, pub, [_skill(SRC, "approve", 1)], {SRC: "permitted"})


def test_two_key_basis_gate() -> None:
    pub = [_pub(SRC, "approve")]
    skill = [_skill(SRC, "approve", 1)]
    for basis in ("restricted_retain_no_use", "restricted_no_retain", "permitted-ish", ""):
        assert not is_source_eligible(SRC, pub, skill, {SRC: basis}), basis
    # Missing basis entry fails closed too.
    assert not is_source_eligible(SRC, pub, skill, {})
    assert is_source_eligible(SRC, pub, skill, {SRC: "permitted"})


def test_eligible_sources_intersects_all_legs() -> None:
    pub = [_pub(SRC, "approve", record_seq=1), _pub(OTHER, "approve", record_seq=2)]
    skill = [_skill(SRC, "approve", 1), _skill(OTHER, "approve", 2)]
    # OTHER lacks the permitted basis, so only SRC is eligible.
    assert eligible_sources(pub, skill, {SRC: "permitted"}) == frozenset({SRC})
    assert eligible_sources(pub, skill, {SRC: "permitted", OTHER: "permitted"}) == frozenset(
        {SRC, OTHER}
    )
    assert eligible_sources([], [], {}) == frozenset()
