"""Append-only publication approval recording (Phase H U-16, local only).

A publication decision records who approved or revoked public publication
for one source, when, on what evidence, and why. Decisions are append-only:
this module exposes no update or delete path, and migration 0022 enforces
immutability with a database trigger.

Recording a decision publishes nothing by itself. The search path loads
the record-backed effective policy per request from the
``publication_effective_policy`` view (``load_effective_policy``, M-F1);
``build_policy_from_records`` / ``load_publication_policy`` are the
audit-side mirror. Hosted application of migrations 0022/M-F1 still
requires its own approval; until then the hosted default remains the
empty deny-by-default policy.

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
from typing import Any, Protocol

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.db.models import PublicationApprovalRecord
from jobindex.db.publication_policy import (
    PublicationPolicy,
    is_never_publishable_source_key,
    is_never_publishable_tenant,
)
from jobindex.db.search import source_key_for


class PublicationPolicyUnavailableError(RuntimeError):
    """The effective publication policy could not be loaded.

    Raised instead of ever falling back to a cached or empty policy:
    callers must fail closed (HTTP 503), because an empty result set
    from a successful load is legitimate deny-all while a load failure
    is not (SEC-26/31).
    """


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
    tenant_key: str
    decision: str
    decided_at: datetime
    recorded_at: datetime
    record_seq: int
    id: Any


def _require(value: str, field: str) -> str:
    """Return ``value`` stripped, rejecting blank audit fields."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field} must be a non-empty string")
    return cleaned


def _order_key(record: ApprovalRecordLike) -> tuple[datetime, datetime, int]:
    """Decision ordering: decided_at, then recorded_at, then record_seq.

    ``decided_at`` is primary (D3): a backdated approve can never
    supersede a newer revocation. ``record_seq`` (monotonic insertion
    order, M-F1) is the deterministic tie-break, replacing the
    arbitrary UUID ordering.
    """
    return (record.decided_at, record.recorded_at, record.record_seq)


def latest_decision_by_source(
    records: Iterable[ApprovalRecordLike],
) -> dict[str, ApprovalRecordLike]:
    """Map each source_key to its latest decision record.

    "Latest" is by (``decided_at``, ``recorded_at``, ``record_seq``).
    """
    latest: dict[str, ApprovalRecordLike] = {}
    for record in records:
        current = latest.get(record.source_key)
        if current is None or _order_key(record) > _order_key(current):
            latest[record.source_key] = record
    return latest


def _latest_group_is_ambiguous(
    records: list[ApprovalRecordLike], latest: ApprovalRecordLike
) -> bool:
    """True when the latest (decided_at, recorded_at) group conflicts.

    A group holding both approve and revoke at identical timestamps
    has no trustworthy order (historical backfill cannot invent one):
    the source fails closed instead of reactivating (M2). Mirrors the
    effective-policy view exactly.
    """
    return any(
        record.decided_at == latest.decided_at
        and record.recorded_at == latest.recorded_at
        and record.decision != latest.decision
        for record in records
    )


def build_policy_from_records(
    records: Iterable[ApprovalRecordLike],
) -> PublicationPolicy:
    """Build a deny-by-default policy from decision records.

    A source is approved only when its latest decision is ``approve``,
    its latest timestamp group is unambiguous, and its tenant is not
    synthetic/validation. A latest ``revoke`` (or any unrecognized
    decision value) leaves it unapproved. An empty record set builds
    the empty allowlist. This fold is the audit-side mirror of the
    ``publication_effective_policy`` view; parity is test-proven.
    """
    by_source: dict[str, list[ApprovalRecordLike]] = {}
    for record in records:
        tenant_key = getattr(record, "tenant_key", None)
        if tenant_key is not None:
            synthetic = is_never_publishable_tenant(tenant_key)
        else:
            # Records without a tenant column (skill-fold projections)
            # derive the tenant segment from the source key.
            synthetic = is_never_publishable_source_key(record.source_key)
        if synthetic:
            continue
        by_source.setdefault(record.source_key, []).append(record)
    approved: set[str] = set()
    for source_key, source_records in by_source.items():
        latest = max(source_records, key=_order_key)
        if latest.decision != PublicationDecision.APPROVE:
            continue
        if _latest_group_is_ambiguous(source_records, latest):
            continue
        approved.add(source_key)
    return PublicationPolicy(approved_source_keys=frozenset(approved))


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
    if is_never_publishable_tenant(tenant):
        raise ValueError(
            f"tenant_key {tenant!r} is a synthetic/validation tenant and "
            "can never be publication-approved"
        )
    try:
        resolved_decision = PublicationDecision(decision)
    except ValueError:
        raise ValueError(
            f"decision must be one of {[d.value for d in PublicationDecision]}, got {decision!r}"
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
    no records this returns the empty deny-by-default policy. This is
    the audit-side loader (operational session); the search path uses
    ``load_effective_policy`` against the view.
    """
    records = await list_publication_records(session, limit=None)
    return build_policy_from_records(records)


async def load_effective_policy(session: AsyncSession) -> PublicationPolicy:
    """Load the effective publication policy from the database view.

    One statement inside the caller's transaction, so policy and job
    data share one snapshot and a retry re-resolves in its fresh
    snapshot (SEC-26/31). The view exposes only derived source keys;
    ``search_reader`` can read it while the base record table stays
    denied (42501, F-KS-07).

    Fail-closed: any database error (missing view, permission denial,
    unavailable database) raises ``PublicationPolicyUnavailableError``
    — never an empty policy. An empty view result is legitimate
    deny-all and returns the empty policy. Malformed keys (empty or
    non-text) are invalid policy and also fail closed.
    """
    try:
        result = await session.execute(
            text("SELECT source_key FROM public.publication_effective_policy")
        )
        keys = [row[0] for row in result.all()]
    except SQLAlchemyError as exc:
        if getattr(exc, "connection_invalidated", False):
            # Disconnect-class: propagate unwrapped so the caller's
            # bounded retry restarts the whole operation (policy load
            # included) on a fresh snapshot instead of failing closed
            # on a transient connection loss.
            raise
        raise PublicationPolicyUnavailableError(
            f"effective publication policy unavailable: {type(exc).__name__}"
        ) from exc
    approved: set[str] = set()
    for key in keys:
        if not isinstance(key, str) or not key.strip():
            raise PublicationPolicyUnavailableError(
                "effective publication policy contains an invalid source key"
            )
        approved.add(key)
    return PublicationPolicy(approved_source_keys=frozenset(approved))


__all__ = [
    "ApprovalRecordLike",
    "PublicationDecision",
    "PublicationPolicyUnavailableError",
    "build_policy_from_records",
    "latest_decision_by_source",
    "list_publication_records",
    "load_effective_policy",
    "load_publication_policy",
    "record_publication_decision",
]
