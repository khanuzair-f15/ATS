"""Two-key skill eligibility fold (Gate 3a, Track C).

A source's skills may influence matching only when **both** approval
keys approve it and its M23 permission basis permits use:

    eligible(source) = publication fold approves
                       AND skill fold approves
                       AND skill_permission_basis == 'permitted'

Every leg fails closed: a missing record, a latest ``revoke``, an
unrecognized decision value, an ambiguous latest group, or a missing
or non-``permitted`` basis all leave the source ineligible.

Ordering reconciliation (F-C7-1 / F mf1): the two keys deliberately
order differently. The publication key keeps the F mf1 ordering
(decided_at, recorded_at, record_seq) with ambiguity fail-closed on
conflicting decisions in the latest (decided_at, recorded_at) group —
decision time is primary there because publication decisions are
recorded against evidence dated by ``decided_at``. The skill key
orders by ``recorded_seq`` alone, a total order: skill decisions are
operational grants/revokes whose effective order is write order, and
the retired (decided_at, recorded_at, id) ordering folded a
same-transaction approve(high UUID) + revoke(low UUID) pair to
``approve`` (F-C7-1). The divergence is intentional and flagged for
Gate 3b confirmation; do not "unify" the orderings without that
decision.

These are pure functions over record-like objects plus a basis
mapping. Records must be persisted (identity sequence assigned).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Protocol

from jobindex.db.publication_recording import ApprovalRecordLike, build_policy_from_records

APPROVE = "approve"
PERMITTED_BASIS = "permitted"


class SkillApprovalRecordLike(Protocol):
    """Structural view of a skill-key decision record for the fold."""

    source_key: str
    decision: str
    recorded_seq: int


def latest_skill_decision_by_source(
    records: Iterable[SkillApprovalRecordLike],
) -> dict[str, SkillApprovalRecordLike]:
    """Map each source_key to its latest skill decision by recorded_seq.

    ``recorded_seq`` is a total order, so the latest record is the one
    with the greatest sequence. A source whose greatest sequence is
    shared by conflicting decisions (impossible under the database
    uniqueness constraint, possible in hand-built record sets) is
    ambiguous and omitted — fail closed rather than guessed.
    """
    latest: dict[str, SkillApprovalRecordLike] = {}
    ambiguous: set[str] = set()
    for record in records:
        current = latest.get(record.source_key)
        if current is None or record.recorded_seq > current.recorded_seq:
            latest[record.source_key] = record
            ambiguous.discard(record.source_key)
        elif record.recorded_seq == current.recorded_seq and record.decision != current.decision:
            ambiguous.add(record.source_key)
    return {key: record for key, record in latest.items() if key not in ambiguous}


def skill_approved_sources(
    records: Iterable[SkillApprovalRecordLike],
) -> frozenset[str]:
    """Sources whose latest skill decision is ``approve``.

    A latest ``revoke``, an unrecognized decision value, or an
    ambiguous greatest-sequence group leaves the source unapproved.
    """
    latest = latest_skill_decision_by_source(records)
    return frozenset(
        source_key for source_key, record in latest.items() if record.decision == APPROVE
    )


def eligible_sources(
    publication_records: Iterable[ApprovalRecordLike],
    skill_records: Iterable[SkillApprovalRecordLike],
    permission_basis: Mapping[str, str],
) -> frozenset[str]:
    """Sources passing both approval keys and the M23 basis gate.

    The publication leg reuses the F mf1 fold
    (``build_policy_from_records``) so the two-key check can never
    drift from the publication policy semantics. ``permission_basis``
    maps source_key to its ``source.skill_permission_basis``; a
    source absent from the mapping is not ``permitted``.
    """
    publication_approved = build_policy_from_records(publication_records).approved_keys
    skill_approved = skill_approved_sources(skill_records)
    return frozenset(
        source_key
        for source_key in publication_approved & skill_approved
        if permission_basis.get(source_key) == PERMITTED_BASIS
    )


def is_source_eligible(
    source_key: str,
    publication_records: Iterable[ApprovalRecordLike],
    skill_records: Iterable[SkillApprovalRecordLike],
    permission_basis: Mapping[str, str],
) -> bool:
    """Whether one source passes both approval keys and the M23 gate."""
    return source_key in eligible_sources(publication_records, skill_records, permission_basis)


__all__ = [
    "APPROVE",
    "PERMITTED_BASIS",
    "SkillApprovalRecordLike",
    "eligible_sources",
    "is_source_eligible",
    "latest_skill_decision_by_source",
    "skill_approved_sources",
]
