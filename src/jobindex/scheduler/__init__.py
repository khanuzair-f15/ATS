"""Scheduler: due-source selection and idempotent enqueue (Phase H C-5).

The scheduler decides *which* sources are due for a refresh and inserts
``serverless_task_queue`` rows for them. It never extracts anything
itself: workers claim the tasks it enqueues. Enqueue is idempotent —
the partial unique index ``serverless_task_one_live_refresh_per_source``
guarantees at most one pending/running task per source, and the
``ON CONFLICT DO NOTHING`` insert turns a duplicate enqueue into a
no-op instead of an error, so overlapping scheduler invocations are
safe.

Only validated tenants are scheduled: candidate/rejected sources have
not passed tenant validation and must not be extracted. Enqueueing a
task does not enable hosted extraction — the worker's real-extraction
path stays gated by ``JOBINDEX_REAL_EXTRACTION=1`` at the API layer.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.db.enums import RefreshTier, SourceHealth, TenantStatus
from jobindex.db.models import Source

# Tier priority for due ordering: hottest tiers refresh first.
_TIER_ORDER = {
    RefreshTier.HOT: 0,
    RefreshTier.WARM: 1,
    RefreshTier.COOL: 2,
    RefreshTier.DORMANT: 3,
}

DEFAULT_ENQUEUE_LIMIT = 25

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
            .where(
                Source.enabled.is_(True),
                Source.tenant_status == TenantStatus.VALIDATED,
                Source.health.not_in((SourceHealth.DISABLED, SourceHealth.OPEN)),
                Source.next_due_at <= moment,
                or_(Source.backoff_until.is_(None), Source.backoff_until <= moment),
            )
            .order_by(Source.next_due_at, Source.id)
            .limit(max(0, limit) * 4)  # tier re-ordering happens below
        )
    )
    rows.sort(key=lambda s: (_TIER_ORDER.get(s.refresh_tier, 1), s.next_due_at, str(s.id)))
    return rows[: max(0, limit)]


async def enqueue_due(
    session: AsyncSession,
    now: datetime | None = None,
    limit: int = DEFAULT_ENQUEUE_LIMIT,
    *,
    task_kind: str = "refresh",
) -> list[dict[str, Any]]:
    """Insert one pending task per due source, skipping live duplicates.

    Returns the tasks actually inserted as ``{source_id, task_id, run_id}``
    dicts. Sources that already have a pending/running task are skipped
    silently (idempotent). The caller owns the transaction.
    """
    inserted: list[dict[str, Any]] = []
    for source in await due_sources(session, now=now, limit=limit):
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
        if row is not None:
            inserted.append(
                {"source_id": str(source.id), "task_id": int(row["id"]), "run_id": run_id}
            )
    return inserted


__all__ = ["DEFAULT_ENQUEUE_LIMIT", "due_sources", "enqueue_due"]
