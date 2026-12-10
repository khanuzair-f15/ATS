"""Scheduler: due-source selection and idempotent enqueue (Phase H C-5).

The scheduler decides *which* sources are due for a refresh and inserts
``serverless_task_queue`` rows for them. It never extracts anything
itself: workers claim the tasks it enqueues. Enqueue is idempotent —
the partial unique index ``serverless_task_one_live_refresh_per_source``
(B 0027) guarantees at most one pending/running refresh task per
source, and the ``ON CONFLICT DO NOTHING`` insert (predicate matching
that index exactly) turns a duplicate enqueue into a no-op instead of
an error, so overlapping scheduler invocations are safe. Pending
non-refresh tasks do not block a refresh enqueue.

Only validated tenants are scheduled: candidate/rejected sources have
not passed tenant validation and must not be extracted. Enqueueing a
task does not enable hosted extraction — the worker's real-extraction
path stays gated by ``JOBINDEX_REAL_EXTRACTION=1`` at the API layer.

``enqueue_due_gated`` (Track E Phase 3) layers the Gate A storage
policy on top: under storage pressure it caps how many sources enqueue,
restricts which refresh tiers may enqueue, pauses new-source
onboarding, and in the pause shape gives closure-confirming sources
(those with stale jobs awaiting a confirming refresh) priority so P1
eviction can free space. ``enqueue_due`` keeps its original ungated
behaviour and return contract for existing callers.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.db.enums import JobStatus, RefreshTier, SourceHealth, TenantStatus
from jobindex.db.models import Job, Source, StorageBudgetState
from jobindex.db.retention import (
    REFRESH_TIER_SECONDS,
    AdmissionConfig,
    PressureBand,
    deferred_source_report,
    pressure_band,
    resident_bytes,
    scheduler_enqueue_policy,
    tombstone_pressure,
)

# Tier priority for due ordering: hottest tiers refresh first.
_TIER_ORDER = {
    RefreshTier.HOT: 0,
    RefreshTier.WARM: 1,
    RefreshTier.COOL: 2,
    RefreshTier.DORMANT: 3,
}

DEFAULT_ENQUEUE_LIMIT = 25

# Bare ON CONFLICT DO NOTHING (Gate C integration): migration 0027
# replaces serverless_task_one_live_per_source with one-running +
# one-live-refresh partial indexes, so an arbiter predicate naming
# the old index no longer resolves. The bare form no-ops on either
# schema's live-task unique violation, preserving idempotent enqueue.
_INSERT_TASK_SQL = text(
    """
    INSERT INTO serverless_task_queue (source_id, run_id, task_kind, payload, next_claim_at)
    VALUES (:source_id, :run_id, 'refresh', CAST(:payload AS jsonb), now())
    ON CONFLICT (source_id) WHERE state IN ('pending', 'running')
        AND task_kind = 'refresh' DO NOTHING
    RETURNING id
    """
)

# Non-refresh kinds have no one-live partial index (Gate 4 split the
# index by kind); guard with NOT EXISTS so a live task of the same
# kind still makes the enqueue a no-op.
_INSERT_TASK_GUARDED_SQL = text(
    """
    INSERT INTO serverless_task_queue (source_id, run_id, task_kind, payload, next_claim_at)
    SELECT :source_id, :run_id, :task_kind, CAST(:payload AS jsonb), now()
    WHERE NOT EXISTS (
        SELECT 1 FROM serverless_task_queue
        WHERE source_id = :source_id AND task_kind = :task_kind
          AND state IN ('pending', 'running')
    )
    RETURNING id
    """
)


def _due_conditions(moment: datetime, *, validated_only: bool = True) -> list[Any]:
    """The due predicate shared by every scheduler selection.

    A source is due when it is enabled, its ``next_due_at`` has passed,
    it is not in backoff, and its health is not disabled/open. The
    validated-only form additionally requires
    ``tenant_status == validated``; the onboarding report reuses the
    same predicate minus that one condition so "due but unvalidated"
    means exactly "would be due if validated".
    """
    conditions: list[Any] = [
        Source.enabled.is_(True),
        Source.health.not_in((SourceHealth.DISABLED, SourceHealth.OPEN)),
        Source.next_due_at <= moment,
        or_(Source.backoff_until.is_(None), Source.backoff_until <= moment),
    ]
    if validated_only:
        conditions.append(Source.tenant_status == TenantStatus.VALIDATED)
    return conditions


def _sort_due(rows: list[Source]) -> list[Source]:
    rows.sort(key=lambda s: (_TIER_ORDER.get(s.refresh_tier, 1), s.next_due_at, str(s.id)))
    return rows


async def due_sources(
    session: AsyncSession,
    now: datetime | None = None,
    limit: int = DEFAULT_ENQUEUE_LIMIT,
) -> list[Source]:
    """Enabled, validated sources whose refresh is due, hottest tier first."""
    moment = now or datetime.now(UTC)
    rows = list(
        await session.scalars(
            select(Source)
            .where(*_due_conditions(moment))
            .order_by(Source.next_due_at, Source.id)
            .limit(max(0, limit) * 4)  # tier re-ordering happens below
        )
    )
    return _sort_due(rows)[: max(0, limit)]


async def _insert_task(
    session: AsyncSession, source: Source, task_kind: str
) -> dict[str, Any] | None:
    """Insert one pending task for ``source``; None when a live task exists."""
    run_id = str(uuid4())
    payload = {"tier": str(source.refresh_tier), "platform_key": source.platform_key}
    result = await session.execute(
        _INSERT_TASK_SQL if task_kind == "refresh" else _INSERT_TASK_GUARDED_SQL,
        {
            "source_id": str(source.id),
            "run_id": run_id,
            "task_kind": task_kind,
            "payload": json.dumps(payload),
        },
    )
    row = result.mappings().first()
    if row is None:
        return None
    return {"source_id": str(source.id), "task_id": int(row["id"]), "run_id": run_id}


async def enqueue_due(
    session: AsyncSession,
    now: datetime | None = None,
    limit: int = DEFAULT_ENQUEUE_LIMIT,
    *,
    task_kind: str = "refresh",
) -> list[dict[str, Any]]:
    """Insert one pending task per due source, skipping live duplicates.

    Returns the tasks actually inserted as ``{source_id, task_id, run_id}``
    dicts. Sources that already have a pending/running refresh task are
    skipped silently (idempotent; B 0027 refresh-scoped index). The
    caller owns the transaction.
    """
    inserted: list[dict[str, Any]] = []
    for source in await due_sources(session, now=now, limit=limit):
        task = await _insert_task(session, source, task_kind)
        if task is not None:
            inserted.append(task)
    return inserted


async def _read_gate_a_inputs(
    session: AsyncSession, moment: datetime, config: AdmissionConfig
) -> dict[str, Any]:
    """Gate A inputs from plain (unlocked) reads.

    The budget singleton is read with a plain SELECT — deliberately no
    ``FOR UPDATE``: the budget row is lock position 1 of the safeguards
    ordering and belongs to admission; the scheduler must never take it
    ahead of (or while holding) source/queue writes. A slightly stale
    snapshot is acceptable here because the accounting-staleness check
    already fails closed to the pause shape. A missing singleton row
    is likewise fail-closed: accounted 0 with ``accounting_stale``
    true, which the policy maps to the pause shape.
    """
    budget = await session.get(StorageBudgetState, 1)
    if budget is None:
        accounted_bytes = 0
        accounting_stale = True
    else:
        # Resident basis (section 59): staged bytes are charged
        # via reservations, never counted in resident as well.
        accounted_bytes = resident_bytes(budget) + int(budget.reserved_bytes)
        accounting_stale = (
            moment - budget.measured_at
        ).total_seconds() > config.accounting_stale_after_s
    pressure = await tombstone_pressure(session)
    tombstone_total_bytes = int(pressure["total_bytes"])
    band_pressure = pressure_band(tombstone_total_bytes, config)
    return {
        "accounted_bytes": accounted_bytes,
        "accounting_stale": accounting_stale,
        "tombstone_total_bytes": tombstone_total_bytes,
        "pressure_band": band_pressure,
        "tombstone_over_hard": band_pressure is PressureBand.OVER_HARD,
    }


async def _stale_job_source_ids(session: AsyncSession, due: list[Source]) -> set[Any]:
    """Due sources holding at least one stale job (plain SELECT, no locks)."""
    if not due:
        return set()
    rows = await session.scalars(
        select(Job.origin_source_id)
        .where(
            Job.origin_source_id.in_([s.id for s in due]),
            Job.status == JobStatus.STALE,
        )
        .distinct()
    )
    return set(rows)


def _stretch(source: Source, moment: datetime) -> datetime:
    """Push a deferred source's next due time out by one tier interval.

    Estimated policy: the stretch is ``max(now, next_due_at)`` plus one
    ``REFRESH_TIER_SECONDS`` interval for the source's tier. This is a
    scheduling estimate, not a measured optimum — it simply keeps
    deferred sources from being re-evaluated (and re-deferred) on every
    scheduler tick while pressure lasts.
    """
    interval = REFRESH_TIER_SECONDS.get(str(source.refresh_tier), 12 * 3600)
    source.next_due_at = max(moment, source.next_due_at) + timedelta(seconds=interval)
    return source.next_due_at


async def enqueue_due_gated(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    config: AdmissionConfig | None = None,
    limit: int | None = None,
    task_kind: str = "refresh",
) -> dict[str, Any]:
    """Enqueue due sources under the Gate A storage policy; return a report.

    Reads the budget singleton and tombstone pressure without locks
    (see ``_read_gate_a_inputs``), derives the enqueue policy via
    ``scheduler_enqueue_policy``, then selects from the full due set
    (same predicate and tier ordering as ``due_sources``):

    - Normal: no policy cap; the caller's ``limit`` (default
      ``DEFAULT_ENQUEUE_LIMIT``) applies and every tier may enqueue.
    - Throttle/Restrict: only the policy's allowed tiers enqueue, up
      to the policy cap; Restrict also pauses onboarding.
    - Pause (including stale accounting or tombstone over-hard):
      closure-confirming sources — validated due sources with stale
      jobs — enqueue first, then hot-tier due sources, up to the cap.

    Due validated sources that do not enqueue are deferred: their
    ``next_due_at`` is stretched by one tier interval (estimated
    policy, see ``_stretch``) and they are listed in the report with a
    reason (``tier_deferred``, ``over_limit`` or
    ``closure_priority_deferred``). Enqueued sources are never
    stretched. When onboarding is paused, due-but-unvalidated sources
    are listed with reason ``onboarding_paused`` and are not stretched
    (they were never schedulable). A selected source whose insert hits
    a live duplicate task is neither enqueued nor deferred — its live
    task already covers the refresh.

    Lock ordering: this function locks nothing explicitly. It reads
    the budget row, tombstones and jobs with plain SELECTs, updates
    ``source.next_due_at`` for deferred sources, and inserts queue
    rows — the same write footprint as ``enqueue_due`` plus the
    ``next_due_at`` stretch. The caller owns the transaction.

    The report is JSON-friendly: string ids, ISO timestamps, and the
    policy normalized to plain types. ``inserted`` matches
    ``enqueue_due``'s return style (``{source_id, task_id, run_id}``
    dicts).
    """
    moment = now or datetime.now(UTC)
    cfg = config or AdmissionConfig()
    caller_limit = DEFAULT_ENQUEUE_LIMIT if limit is None else max(0, limit)

    inputs = await _read_gate_a_inputs(session, moment, cfg)
    policy = scheduler_enqueue_policy(
        accounted_bytes=inputs["accounted_bytes"],
        accounting_stale=inputs["accounting_stale"],
        tombstone_over_hard=inputs["tombstone_over_hard"],
    )
    # The policy band is the effective band: gate_a_band(accounted)
    # degraded to pause when accounting is stale or tombstones are
    # over the hard cap.
    band = policy["band"]
    limit_cap: int | None = policy["limit_cap"]
    effective_limit = caller_limit if limit_cap is None else min(caller_limit, limit_cap)
    allowed_tiers: set[str] | None = policy["allowed_tiers"]
    closure_priority: bool = policy["closure_priority"]
    onboarding_paused: bool = policy["onboarding_paused"]

    due = _sort_due(
        list(
            await session.scalars(
                select(Source)
                .where(*_due_conditions(moment))
                .order_by(Source.next_due_at, Source.id)
            )
        )
    )

    deferred: list[dict[str, Any]] = []
    if closure_priority:
        stale_ids = await _stale_job_source_ids(session, due)
        candidates = [s for s in due if s.id in stale_ids] + [
            s for s in due if s.id not in stale_ids and s.refresh_tier is RefreshTier.HOT
        ]
        candidate_ids = {s.id for s in candidates}
        selected = candidates[:effective_limit]
        selected_ids = {s.id for s in selected}
        for source in due:
            if source.id in selected_ids:
                continue
            reason = "over_limit" if source.id in candidate_ids else "closure_priority_deferred"
            deferred.append(
                {
                    "source_id": str(source.id),
                    "reason": reason,
                    "next_due_at": _stretch(source, moment).isoformat(),
                }
            )
    else:
        eligible = [s for s in due if allowed_tiers is None or str(s.refresh_tier) in allowed_tiers]
        selected = eligible[:effective_limit]
        selected_ids = {s.id for s in selected}
        for source in due:
            if source.id in selected_ids:
                continue
            reason = (
                "tier_deferred"
                if allowed_tiers is not None and str(source.refresh_tier) not in allowed_tiers
                else "over_limit"
            )
            deferred.append(
                {
                    "source_id": str(source.id),
                    "reason": reason,
                    "next_due_at": _stretch(source, moment).isoformat(),
                }
            )

    if onboarding_paused:
        unvalidated_due = _sort_due(
            list(
                await session.scalars(
                    select(Source)
                    .where(
                        *_due_conditions(moment, validated_only=False),
                        Source.tenant_status != TenantStatus.VALIDATED,
                    )
                    .order_by(Source.next_due_at, Source.id)
                )
            )
        )
        for source in unvalidated_due:
            deferred.append(
                {
                    "source_id": str(source.id),
                    "reason": "onboarding_paused",
                    "next_due_at": source.next_due_at.isoformat(),
                }
            )

    inserted: list[dict[str, Any]] = []
    for source in selected:
        task = await _insert_task(session, source, task_kind)
        if task is not None:
            inserted.append(task)
    await session.flush()

    return {
        "band": str(band),
        "accounted_bytes": inputs["accounted_bytes"],
        "accounting_stale": inputs["accounting_stale"],
        "tombstone_over_hard": inputs["tombstone_over_hard"],
        "tombstone_total_bytes": inputs["tombstone_total_bytes"],
        "pressure_band": str(inputs["pressure_band"]),
        "policy": {
            "band": str(band),
            "limit_cap": limit_cap,
            "allowed_tiers": sorted(allowed_tiers) if allowed_tiers is not None else None,
            "closure_priority": closure_priority,
            "onboarding_paused": onboarding_paused,
            "effective_limit": effective_limit,
        },
        "inserted": inserted,
        "enqueued_source_ids": [task["source_id"] for task in inserted],
        "deferred_sources": deferred,
        "onboarding_paused": onboarding_paused,
        "deferred_source_report": await deferred_source_report(session, now=moment),
    }


__all__ = ["DEFAULT_ENQUEUE_LIMIT", "due_sources", "enqueue_due", "enqueue_due_gated"]
