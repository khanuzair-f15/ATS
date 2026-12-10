"""Serverless task queue operations.

All SQL is Postgres-native and mirrors the approved source_run_queue / fetch_run
pattern (ADR 0003, docs/schema.md §7, §10). Statements are short, transactional,
and safe to run inside short-lived Vercel serverless invocations.

These functions are deliberately free of business logic: they execute SQL and
return rows. The orchestrator in `worker.py` decides retries, backoff and state
transitions, which keeps this module easy to test with a mocked session.
"""

from __future__ import annotations

import json
from typing import Any, cast

from sqlalchemy import text
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "abandon_fetch_run",
    "claim_batch",
    "create_fetch_run_started",
    "finalize_fetch_run",
    "insert_pending_task",
    "insert_pending_task_idempotent",
    "log_event",
    "mark_task_failed",
    "mark_task_succeeded",
    "reclaim_stale_tasks",
    "refresh_heartbeat",
    "retry_task",
    "update_source_after_run",
]

# ---------------------------------------------------------------------------
# SQL statements
# ---------------------------------------------------------------------------

STRATEGY_KIND = "strategy_refresh"


def _claim_sql(*, strategy: bool = False) -> str:
    joins = ""
    # Enrichment follow-ups claim through their own fairness-ordered
    # claim (cloud/enrichment.py); the listing claim must not take
    # them, and must not claim a source with any running task (the
    # one-running-per-source index arbitrates M5 across kinds).
    condition = """AND q2.task_kind NOT IN ('strategy_refresh', 'enrichment_followup')
              AND NOT EXISTS (SELECT 1 FROM serverless_task_queue r
                              WHERE r.source_id = q2.source_id AND r.state = 'running')"""
    locks = "FOR UPDATE OF q2 SKIP LOCKED"
    if strategy:
        joins = "JOIN source s2 ON s2.id=q2.source_id JOIN platform p ON p.key=s2.platform_key"
        condition = """AND q2.task_kind = 'strategy_refresh'
              AND s2.platform_key = 'greenhouse' AND s2.connector = 'greenhouse'
              AND s2.tenant_status = 'validated' AND s2.health NOT IN ('disabled','open')
              AND s2.entry_url = 'https://job-boards.greenhouse.io/' || s2.tenant_key
              AND s2.config->'strategy_methods' = '["official_api"]'::jsonb
              AND s2.max_concurrency >= 1 AND s2.rate_limit_rps > 0 AND s2.expected_min_jobs >= 0
              AND s2.claimed_task_token IS NULL
              AND coalesce(s2.strategy_status->>'health','') <> 'blocked'
              AND coalesce((s2.strategy_status->>'request_after')::double precision, 0)
                  <= extract(epoch FROM clock_timestamp())
              AND coalesce(s2.backoff_until, '-infinity') <= clock_timestamp()
              AND coalesce(p.strategy_next_at, '-infinity') <= clock_timestamp()
              AND coalesce(p.strategy_cooldown_until, '-infinity') <= clock_timestamp()
              AND coalesce(p.strategy_lease_until, '-infinity') <= clock_timestamp()"""
        locks = "FOR NO KEY UPDATE OF q2, s2, p SKIP LOCKED"
    # Only the fixed clauses above differ; all runtime values remain bind parameters.
    return f"""
    WITH claimed AS (
        UPDATE serverless_task_queue q
        SET state = 'running',
            claim_token = gen_random_uuid(),
            claimed_by = :worker_id,
            claimed_at = clock_timestamp(),
            heartbeat_at = clock_timestamp(),
            attempts = q.attempts + 1
        WHERE q.id IN (
            SELECT q2.id
            FROM serverless_task_queue q2 {joins}
            WHERE q2.state = 'pending'
              AND q2.next_claim_at <= now()
            {condition}
            ORDER BY q2.next_claim_at ASC, q2.id
            {locks}
            LIMIT :batch_size
        )
        RETURNING q.id, q.source_id, q.run_id, q.claim_token, q.task_kind, q.payload,
                  q.attempts, q.max_attempts
    )
    UPDATE source s
    SET claimed_task_token = c.claim_token
    FROM claimed c
    WHERE s.id = c.source_id
    RETURNING c.id, c.source_id, c.run_id, c.claim_token, c.task_kind, c.payload,
              c.attempts, c.max_attempts
    """  # noqa: S608

CLAIM_BATCH_SQL = text(_claim_sql())
STRATEGY_CLAIM_SQL = text(_claim_sql(strategy=True))

INSERT_FETCH_RUN_STARTED_SQL = text(
    """
    INSERT INTO fetch_run (
        source_id, queue_id, attempt, started_at, outcome, error_class, worker_id
    )
    SELECT q.source_id, q.id, q.attempts, now(), NULL, 'none', :worker_id
    FROM serverless_task_queue q
    WHERE q.id = :queue_id AND q.source_id = :source_id
      AND q.state = 'running' AND q.claim_token = :claim_token
    FOR UPDATE OF q
    RETURNING id, started_at
    """
)

FINALIZE_FETCH_RUN_SQL = text(
    """
    UPDATE fetch_run f
    SET finished_at = now(),
        outcome = :outcome,
        http_status = :http_status,
        error_class = :error_class,
        error_detail = :error_detail,
        jobs_found = :jobs_found,
        jobs_new = :jobs_new,
        jobs_updated = :jobs_updated,
        jobs_unchanged = :jobs_unchanged,
        jobs_rejected = :jobs_rejected,
        jobs_stale = :jobs_stale,
        jobs_closed = :jobs_closed,
        pages_fetched = :pages_fetched,
        pages_expected = :pages_expected,
        listing_complete = :listing_complete,
        duration_ms = :duration_ms,
        worker_id = :worker_id
    WHERE f.id = :fetch_run_id
      AND EXISTS (
          SELECT 1 FROM serverless_task_queue q
          WHERE q.id = f.queue_id
            AND q.source_id = f.source_id
            AND q.attempts = f.attempt
            AND q.state = 'running'
            AND q.claim_token = :claim_token
          FOR UPDATE OF q
      )
      AND f.outcome IS NULL
    RETURNING f.id
    """
)

# Fence source health updates on the current claim_token so a stale/reclaimed
# worker cannot corrupt source state after its lease expires.
UPDATE_SOURCE_AFTER_RUN_SQL = text(
    """
    UPDATE source
    SET last_attempt_at = now(),
        last_success_at = CASE WHEN :success THEN now() ELSE last_success_at END,
        consecutive_failures = CASE
            WHEN :success THEN 0
            ELSE consecutive_failures + 1
        END,
        health = CAST(CASE WHEN :success THEN 'healthy' ELSE 'degraded' END AS source_health),
        backoff_until = CASE
            WHEN :success THEN NULL
            ELSE now() + (:backoff_seconds * interval '1 second')
        END,
        next_due_at = CASE
            WHEN :success THEN now() + (:tier_seconds * interval '1 second')
            ELSE LEAST(next_due_at, now() + (:backoff_seconds * interval '1 second'))
        END,
        claimed_task_token = NULL
    WHERE id = :source_id
      AND claimed_task_token = :claim_token
    """
)

MARK_TASK_SUCCEEDED_SQL = text(
    """
    UPDATE serverless_task_queue
    SET state = 'succeeded',
        completed_at = now(),
        result = :result,
        error_detail = NULL
    WHERE id = :task_id
      AND state = 'running'
      AND claim_token = :claim_token
    """
)

MARK_TASK_FAILED_SQL = text(
    """
    UPDATE serverless_task_queue
    SET state = 'failed',
        completed_at = now(),
        result = NULL,
        error_detail = :error_detail
    WHERE id = :task_id
      AND state = 'running'
      AND claim_token = :claim_token
    """
)

RETRY_TASK_SQL = text(
    """
    UPDATE serverless_task_queue
    SET state = 'pending',
        claimed_by = NULL,
        claimed_at = NULL,
        heartbeat_at = NULL,
        next_claim_at = now() + (:backoff_seconds * interval '1 second')
    WHERE id = :task_id
      AND state = 'failed'
      AND attempts < max_attempts
    RETURNING id
    """
)

RETRY_TASK_FENCED_SQL = text(
    """
    UPDATE serverless_task_queue
    SET state = 'pending',
        claimed_by = NULL,
        claimed_at = NULL,
        heartbeat_at = NULL,
        next_claim_at = now() + (:backoff_seconds * interval '1 second')
    WHERE id = :task_id
      AND state = 'failed'
      AND claim_token = :claim_token
      AND attempts < max_attempts
    RETURNING id
    """
)

REFRESH_HEARTBEAT_SQL = text(
    """
    UPDATE serverless_task_queue
    SET heartbeat_at = clock_timestamp()
    WHERE id = :task_id
      AND state = 'running'
      AND claim_token = :claim_token
    RETURNING id
    """
)

RECLAIM_STALE_TASKS_SQL = text(
    """
    WITH reclaimed AS (
        UPDATE serverless_task_queue
        SET state = 'abandoned',
            completed_at = CASE WHEN task_kind='strategy_refresh' THEN now() ELSE completed_at END,
            error_detail = CASE WHEN task_kind='strategy_refresh' THEN 'worker heartbeat expired'
                                ELSE error_detail END,
            claimed_by = NULL,
            claimed_at = NULL,
            heartbeat_at = NULL
        WHERE id IN (SELECT id FROM serverless_task_queue
          WHERE state = 'running' AND ((task_kind = 'strategy_refresh') = :strategy)
          AND (CAST(:only_task AS bigint) IS NULL OR id=:only_task)
          AND heartbeat_at < now() - (:lease_ttl_seconds * interval '1 second')
          ORDER BY heartbeat_at FOR UPDATE SKIP LOCKED LIMIT :limit)
        RETURNING id, source_id, run_id, claim_token, state
    ), cleared_sources AS (
        UPDATE source s
        SET claimed_task_token = NULL
        FROM reclaimed r
        WHERE s.id = r.source_id
          AND s.claimed_task_token = r.claim_token
    )
    SELECT id, source_id, run_id, state, claim_token FROM reclaimed
    """
)

ABANDON_FETCH_RUN_SQL = text(
    """
    UPDATE fetch_run f
    SET outcome = 'abandoned',
        finished_at = now(),
        error_class = 'transient',
        error_detail = 'worker heartbeat expired',
        duration_ms = LEAST(2147483647,
            GREATEST(0, EXTRACT(EPOCH FROM (now()-f.started_at))*1000))::int,
        worker_id = CASE WHEN q.task_kind='strategy_refresh' THEN f.worker_id ELSE :worker_id END
    FROM serverless_task_queue q
    WHERE q.id = :task_id AND q.state = 'abandoned'
      AND f.queue_id = q.id AND f.source_id = q.source_id AND f.attempt = q.attempts
      AND f.outcome IS NULL
    RETURNING f.id
    """
)

LOG_EVENT_SQL = text(
    """
    INSERT INTO serverless_execution_log (task_id, run_id, worker_id, event, detail)
    VALUES (:task_id, :run_id, :worker_id, :event, :detail)
    """
)

INSERT_PENDING_TASK_SQL = text(
    """
    INSERT INTO serverless_task_queue (source_id, run_id, task_kind, payload, next_claim_at)
    VALUES (:source_id, :run_id, 'refresh', :payload, now())
    RETURNING id
    """
)


# ---------------------------------------------------------------------------
# Thin async wrappers
# ---------------------------------------------------------------------------


async def claim_batch(
    session: AsyncSession,
    worker_id: str,
    batch_size: int,
    *, strategy: bool = False,
) -> list[dict[str, Any]]:
    """Claim up to ``batch_size`` pending tasks atomically (SKIP LOCKED).

    Each claimed task is marked ``running`` with its attempt counter
    incremented, so a crashed worker never loses the attempt record and no two
    workers process the same source concurrently.
    """
    result = await session.execute(
        STRATEGY_CLAIM_SQL if strategy else CLAIM_BATCH_SQL,
        {"worker_id": worker_id, "batch_size": 1 if strategy else batch_size}
    )
    return [dict(row) for row in result.mappings()]


async def create_fetch_run_started(
    session: AsyncSession,
    source_id: str,
    queue_id: int,
    worker_id: str,
    claim_token: str,
) -> str:
    """Write a fetch_run at claim/start (outcome NULL). Returns the run id."""
    result = await session.execute(
        INSERT_FETCH_RUN_STARTED_SQL,
        {
            "source_id": source_id,
            "queue_id": queue_id,
            "worker_id": worker_id,
            "claim_token": claim_token,
        },
    )
    row = result.mappings().first()
    if row is None:
        raise RuntimeError("Cannot start a fetch run without the current queue lease")
    return str(row["id"])


async def finalize_fetch_run(
    session: AsyncSession,
    fetch_run_id: str,
    claim_token: str,
    *,
    outcome: str,
    http_status: int | None = None,
    error_class: str = "none",
    error_detail: str | None = None,
    jobs_found: int = 0,
    jobs_new: int = 0,
    jobs_updated: int = 0,
    jobs_unchanged: int = 0,
    jobs_rejected: int = 0,
    jobs_stale: int = 0,
    jobs_closed: int = 0,
    pages_fetched: int | None = None,
    pages_expected: int | None = None,
    listing_complete: bool = False,
    duration_ms: int | None = None,
    worker_id: str,
) -> bool:
    """Finalize the fetch_run row created at claim/start.

    Fenced by ``claim_token`` so a stale/reclaimed worker cannot overwrite
    another worker's completed run. Returns True when the row was
    finalized, False when the fence rejected the write (lease lost or
    run already finalized) so callers can stop instead of publishing
    results they no longer own.
    """
    result = await session.execute(
        FINALIZE_FETCH_RUN_SQL,
        {
            "fetch_run_id": fetch_run_id,
            "claim_token": claim_token,
            "outcome": outcome,
            "http_status": http_status,
            "error_class": error_class,
            "error_detail": error_detail,
            "jobs_found": jobs_found,
            "jobs_new": jobs_new,
            "jobs_updated": jobs_updated,
            "jobs_unchanged": jobs_unchanged,
            "jobs_rejected": jobs_rejected,
            "jobs_stale": jobs_stale,
            "jobs_closed": jobs_closed,
            "pages_fetched": pages_fetched,
            "pages_expected": pages_expected,
            "listing_complete": listing_complete,
            "duration_ms": duration_ms,
            "worker_id": worker_id,
        },
    )
    return result.mappings().first() is not None


async def update_source_after_run(
    session: AsyncSession,
    source_id: str,
    claim_token: str,
    *,
    success: bool,
    backoff_seconds: int,
    tier_seconds: int,
) -> bool:
    """Update source health, backoff, and next-due scheduling after a run.

    Fenced by ``claim_token`` so a stale/reclaimed worker cannot corrupt
    source state after its lease expires. Returns True when the update
    landed, False when the fence rejected it.
    """
    result = await session.execute(
        UPDATE_SOURCE_AFTER_RUN_SQL,
        {
            "source_id": source_id,
            "claim_token": claim_token,
            "success": success,
            "backoff_seconds": backoff_seconds,
            "tier_seconds": tier_seconds,
        },
    )
    return bool(cast(CursorResult[Any], result).rowcount)


async def mark_task_succeeded(
    session: AsyncSession,
    task_id: int,
    claim_token: str,
    result: dict[str, Any] | None = None,
) -> bool:
    """Mark a claimed task as succeeded, persisting its result.

    Fenced by ``claim_token`` so a stale/reclaimed worker cannot overwrite.
    Returns True when the transition landed, False when fenced out.
    """
    executed = await session.execute(
        MARK_TASK_SUCCEEDED_SQL,
        {
            "task_id": task_id,
            "claim_token": claim_token,
            "result": json.dumps(result or {}),
        },
    )
    return bool(cast(CursorResult[Any], executed).rowcount)


async def mark_task_failed(
    session: AsyncSession,
    task_id: int,
    claim_token: str,
    error_detail: str | None = None,
) -> bool:
    """Mark a claimed task as failed, persisting the error detail.

    Fenced by ``claim_token`` so a stale/reclaimed worker cannot overwrite.
    Returns True when the transition landed, False when fenced out.
    """
    executed = await session.execute(
        MARK_TASK_FAILED_SQL,
        {"task_id": task_id, "claim_token": claim_token, "error_detail": error_detail},
    )
    return bool(cast(CursorResult[Any], executed).rowcount)


async def retry_task(
    session: AsyncSession,
    task_id: int,
    backoff_seconds: int,
    *,
    claim_token: str | None = None,
) -> bool:
    """Return a failed task to pending with backoff, if attempts remain.

    Returns True when the task was re-scheduled for retry. When
    ``claim_token`` is given the transition is additionally fenced on
    it, so only the worker that failed the task can reschedule it.
    """
    if claim_token is None:
        result = await session.execute(
            RETRY_TASK_SQL,
            {"task_id": task_id, "backoff_seconds": backoff_seconds},
        )
    else:
        result = await session.execute(
            RETRY_TASK_FENCED_SQL,
            {
                "task_id": task_id,
                "backoff_seconds": backoff_seconds,
                "claim_token": claim_token,
            },
        )
    return result.mappings().first() is not None


async def refresh_heartbeat(
    session: AsyncSession, task_id: int, claim_token: str
) -> bool:
    """Refresh the lease heartbeat for a task the worker still owns.

    Returns True when the heartbeat was updated (worker still owns the running
    task), False when the task was already reclaimed by another worker.
    """
    result = await session.execute(
        REFRESH_HEARTBEAT_SQL,
        {"task_id": task_id, "claim_token": claim_token},
    )
    return result.mappings().first() is not None


async def reclaim_stale_tasks(
    session: AsyncSession, lease_ttl_seconds: int, *, strategy: bool = False,
    only_task: int | None = None,
) -> list[dict[str, Any]]:
    """Mark running tasks whose lease expired as abandoned (worker crash recovery)."""
    result = await session.execute(
        RECLAIM_STALE_TASKS_SQL,
        {"lease_ttl_seconds": lease_ttl_seconds, "strategy": strategy,
         "only_task": only_task, "limit": 1 if strategy else None},
    )
    return [dict(row) for row in result.mappings()]


async def abandon_fetch_run(
    session: AsyncSession, task_id: int, worker_id: str
) -> str | None:
    """Finalize an in-progress fetch_run as abandoned (worker crash recovery)."""
    result = await session.scalar(
        ABANDON_FETCH_RUN_SQL, {"task_id": task_id, "worker_id": worker_id}
    )
    return str(result) if result is not None else None


async def log_event(
    session: AsyncSession,
    task_id: int,
    run_id: str,
    worker_id: str,
    event: str,
    detail: dict[str, Any] | None = None,
) -> None:
    """Append one structured execution-log row."""
    await session.execute(
        LOG_EVENT_SQL,
        {
            "task_id": task_id,
            "run_id": run_id,
            "worker_id": worker_id,
            "event": event,
            "detail": json.dumps(detail or {}),
        },
    )


async def insert_pending_task(
    session: AsyncSession,
    source_id: str,
    run_id: str,
    payload: dict[str, Any],
) -> int:
    """Insert one pending task (used by the dispatcher / tests)."""
    result = await session.execute(
        INSERT_PENDING_TASK_SQL,
        {
            "source_id": source_id,
            "run_id": run_id,
            "payload": json.dumps(payload),
        },
    )
    row = result.mappings().first()
    if row is None:  # pragma: no cover - INSERT ... RETURNING always yields a row
        raise RuntimeError("task INSERT RETURNING produced no row")
    return int(row["id"])


INSERT_PENDING_TASK_IDEMPOTENT_SQL = text(
    """
    INSERT INTO serverless_task_queue (source_id, run_id, task_kind, payload, next_claim_at)
    VALUES (:source_id, :run_id, 'refresh', :payload, now())
    ON CONFLICT (source_id) WHERE state IN ('pending', 'running')
        AND task_kind = 'refresh' DO NOTHING
    RETURNING id
    """
)


async def insert_pending_task_idempotent(
    session: AsyncSession,
    source_id: str,
    run_id: str,
    payload: dict[str, Any],
) -> int | None:
    """Insert one pending refresh task unless the source already has one live.

    Returns the new task id, or None when a pending/running refresh task
    already exists for the source (B 0027's
    ``serverless_task_one_live_refresh_per_source`` index arbitrates; the
    ON CONFLICT predicate matches it exactly). Pending non-refresh tasks
    (e.g. enrichment follow-ups) do not block a refresh enqueue. Used for
    resumable-extraction follow-ups and scheduler enqueue.
    """
    result = await session.execute(
        INSERT_PENDING_TASK_IDEMPOTENT_SQL,
        {
            "source_id": source_id,
            "run_id": run_id,
            "payload": json.dumps(payload),
        },
    )
    row = result.mappings().first()
    return int(row["id"]) if row is not None else None
