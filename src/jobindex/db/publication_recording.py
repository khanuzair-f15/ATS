"""Append-only publication approval recording (Phase H U-16, local only).

A publication decision records who approved or revoked public publication
for one source, when, on what evidence, and why. Decisions are append-only:
this module exposes no update or delete path, and migration 0022 enforces
immutability with a database trigger.

Recording a decision publishes nothing by itself. A ``PublicationPolicy``
must be built from the records (``build_policy_from_records`` /
``load_publication_policy``) and wired into the search path by a separately
approved change. Until then the hosted default remains the empty
deny-by-default policy from ``publication_policy.default_policy()``, and
migration 0022 must not be applied to the hosted database without its own
approval.

Deny-by-default is preserved throughout: no records means an empty
allowlist, the latest decision per source wins, and a revoke removes the
source. Unknown decision values never approve (fail closed).

Fold ordering (F mf1): decisions order by (decided_at, recorded_at,
record_seq) — decision time first, so a late-recorded earlier decision
never overrides a later one, with the identity ``record_seq`` as the
final tie-break. Ambiguity fails closed: when the latest
(decided_at, recorded_at) group for a source contains conflicting
decisions, the source is not approved regardless of ``record_seq``
order within the group.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.db.models import PublicationApprovalRecord
from jobindex.db.publication_policy import PublicationPolicy
from jobindex.db.search import source_key_for


class PublicationDecision(StrEnum):
    """A recorded publication decision for one source."""

    APPROVE = "approve"
    REVOKE = "revoke"


class ApprovalRecordLike(Protocol):
    """Structural view of a decision record for policy construction.

    ``record_seq`` is the F mf1 identity column: the fold's final
    tie-break after (decided_at, recorded_at). Records must be
    persisted (identity assigned) to take part in the fold.
    """

    source_key: str
    decision: str
    decided_at: datetime
    recorded_at: datetime
    record_seq: int


def _require(value: str, field: str) -> str:
    """Return ``value`` stripped, rejecting blank audit fields."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field} must be a non-empty string")
    return cleaned


def _order_key(record: ApprovalRecordLike) -> tuple[datetime, datetime, int]:
    """Decision ordering: decided_at, then recorded_at, then record_seq."""
    return (record.decided_at, record.recorded_at, record.record_seq)


def latest_decision_by_source(
    records: Iterable[ApprovalRecordLike],
) -> dict[str, ApprovalRecordLike]:
    """Map each source_key to its latest decision record.

    "Latest" is by decision time (``decided_at``), tie-broken by
    ``recorded_at`` and then the identity ``record_seq``, so the
    result is deterministic even when two decisions share a timestamp.
    """
    latest: dict[str, ApprovalRecordLike] = {}
    for record in records:
        current = latest.get(record.source_key)
        if current is None or _order_key(record) > _order_key(current):
            latest[record.source_key] = record
    return latest


def _ambiguous_sources(records: list[ApprovalRecordLike]) -> frozenset[str]:
    """Sources whose latest (decided_at, recorded_at) group conflicts.

    Two decisions stamped identically but disagreeing cannot be
    ordered by decision time; ``record_seq`` only proves write order,
    not which decision the operator meant to be final. F mf1 fails
    closed: such a source is excluded from approval.
    """
    latest_stamp: dict[str, tuple[datetime, datetime]] = {}
    for record in records:
        stamp = (record.decided_at, record.recorded_at)
        current = latest_stamp.get(record.source_key)
        if current is None or stamp > current:
            latest_stamp[record.source_key] = stamp
    decisions: dict[str, set[str]] = {}
    for record in records:
        if (record.decided_at, record.recorded_at) == latest_stamp[record.source_key]:
            decisions.setdefault(record.source_key, set()).add(record.decision)
    return frozenset(key for key, values in decisions.items() if len(values) > 1)


def build_policy_from_records(
    records: Iterable[ApprovalRecordLike],
) -> PublicationPolicy:
    """Build a deny-by-default policy from decision records.

    A source is approved only when its latest decision is ``approve``;
    a latest ``revoke`` (or any unrecognized decision value) leaves it
    unapproved. A source whose latest (decided_at, recorded_at) group
    contains conflicting decisions is ambiguous and fails closed
    (not approved), whatever the ``record_seq`` order inside the
    group. An empty record set builds the empty allowlist.
    """
    materialized = list(records)
    ambiguous = _ambiguous_sources(materialized)
    latest = latest_decision_by_source(materialized)
    approved = frozenset(
        source_key
        for source_key, record in latest.items()
        if record.decision == PublicationDecision.APPROVE and source_key not in ambiguous
    )
    return PublicationPolicy(approved_source_keys=approved)


async def record_publication_decision(
    session: AsyncSession,
    *,
    platform_key: str,
    tenant_key: str,
    decision: PublicationDecision | str,
    decided_by: str,
    evidence_ref: str,
    rationale: str,
    decided_at: datetime | None = None,
) -> PublicationApprovalRecord:
    """Append one publication decision and return the stored record.

    The caller owns the transaction: this flushes (so server defaults and
    the platform foreign key are checked) but never commits. ``source_key``
    is computed from ``platform_key``/``tenant_key`` with the same escaping
    the search path uses, so a record can never name a key the search path
    would render differently. ``decided_at`` defaults to now (UTC); a naive
    datetime is rejected rather than guessed.
    """
    platform = _require(platform_key, "platform_key")
    tenant = _require(tenant_key, "tenant_key")
    try:
        resolved_decision = PublicationDecision(decision)
    except ValueError:
        raise ValueError(
            f"decision must be one of {[d.value for d in PublicationDecision]}, "
            f"got {decision!r}"
        ) from None
    when = decided_at if decided_at is not None else datetime.now(UTC)
    if when.tzinfo is None:
        raise ValueError("decided_at must be timezone-aware")

    record = PublicationApprovalRecord(
        platform_key=platform,
        tenant_key=tenant,
        source_key=source_key_for(platform, tenant),
        decision=resolved_decision.value,
        decided_by=_require(decided_by, "decided_by"),
        decided_at=when,
        evidence_ref=_require(evidence_ref, "evidence_ref"),
        rationale=_require(rationale, "rationale"),
    )
    session.add(record)
    await session.flush()
    await session.refresh(record)
    return record


async def list_publication_records(
    session: AsyncSession,
    *,
    source_key: str | None = None,
    limit: int | None = 1000,
) -> list[PublicationApprovalRecord]:
    """Audit listing of decision records in decision order.

    Ordered by (decided_at, recorded_at, record_seq) ascending so the
    listing reads as the decision history. ``limit=None`` returns
    every record; the default bounds an accidental unbounded audit
    read.
    """
    stmt = select(PublicationApprovalRecord).order_by(
        PublicationApprovalRecord.decided_at,
        PublicationApprovalRecord.recorded_at,
        PublicationApprovalRecord.record_seq,
    )
    if source_key is not None:
        stmt = stmt.where(PublicationApprovalRecord.source_key == source_key)
    if limit is not None:
        stmt = stmt.limit(limit)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def load_publication_policy(session: AsyncSession) -> PublicationPolicy:
    """Build the current publication policy from all recorded decisions.

    Reads every record (the table holds one row per human decision, so it
    stays small) and folds them with ``build_policy_from_records``. With
    no records this returns the empty deny-by-default policy.
    """
    records = await list_publication_records(session, limit=None)
    return build_policy_from_records(records)


__all__ = [
    "ApprovalRecordLike",
    "PublicationDecision",
    "build_policy_from_records",
    "latest_decision_by_source",
    "list_publication_records",
    "load_publication_policy",
    "record_publication_decision",
]
