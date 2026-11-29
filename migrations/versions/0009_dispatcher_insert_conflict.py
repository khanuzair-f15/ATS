"""Fix dispatcher inserted-row counting and concurrent insert handling.

Revision ID: 0009_dispatcher_insert_conflict
Revises: 0008_optimize_liveness_triggers
Create Date: 2026-11-29

Migration 0004 returned a scalar using ``RETURNING 1 INTO inserted_count``.
That form does not establish a count for multi-row INSERT ... SELECT, and
overlapping dispatcher transactions could otherwise fail on the live-task
partial unique index instead of letting one transaction win safely.
"""

from __future__ import annotations

from alembic import op

revision: str = "0009_dispatcher_insert_conflict"
down_revision: str = "0008_optimize_liveness_triggers"
branch_labels = None
depends_on = None


DISPATCH_FUNCTION_UPGRADE = """
CREATE OR REPLACE FUNCTION dispatch_serverless_tasks(batch_limit int DEFAULT 25)
RETURNS int
LANGUAGE plpgsql
AS $$
DECLARE
  inserted_count int;
BEGIN
  WITH due_sources AS (
    SELECT s.id AS source_id,
           gen_random_uuid() AS run_id
    FROM source s
    WHERE s.enabled
      AND s.health <> 'open'
      AND (s.backoff_until IS NULL OR s.backoff_until <= now())
      AND s.next_due_at <= now()
      AND NOT EXISTS (
        SELECT 1
        FROM serverless_task_queue q
        WHERE q.source_id = s.id
          AND q.state IN ('pending', 'running')
      )
    ORDER BY s.next_due_at ASC
    LIMIT batch_limit
  )
  INSERT INTO serverless_task_queue
    (source_id, run_id, task_kind, payload, next_claim_at)
  SELECT d.source_id,
         d.run_id,
         'refresh',
         jsonb_build_object('source_id', d.source_id::text, 'tenant_due', now()),
         now()
  FROM due_sources d
  ON CONFLICT (source_id) WHERE state IN ('pending', 'running') DO NOTHING;

  GET DIAGNOSTICS inserted_count = ROW_COUNT;
  RETURN COALESCE(inserted_count, 0);
END;
$$;
"""


DISPATCH_FUNCTION_DOWNGRADE = """
CREATE OR REPLACE FUNCTION dispatch_serverless_tasks(batch_limit int DEFAULT 25)
RETURNS int
LANGUAGE plpgsql
AS $$
DECLARE inserted_count int;
BEGIN
  WITH due_sources AS (
    SELECT s.id AS source_id,
           gen_random_uuid() AS run_id
    FROM source s
    WHERE s.enabled
      AND s.health <> 'open'
      AND (s.backoff_until IS NULL OR s.backoff_until <= now())
      AND s.next_due_at <= now()
      AND NOT EXISTS (
        SELECT 1 FROM serverless_task_queue q
        WHERE q.source_id = s.id
          AND q.state IN ('pending', 'running')
      )
    ORDER BY s.next_due_at ASC
    LIMIT batch_limit
  )
  INSERT INTO serverless_task_queue (source_id, run_id, task_kind, payload, next_claim_at)
  SELECT d.source_id, d.run_id, 'refresh',
         jsonb_build_object('source_id', d.source_id::text, 'tenant_due', now()),
         now()
  FROM due_sources d
  RETURNING 1 INTO inserted_count;

  RETURN COALESCE(inserted_count, 0);
END;
$$;
"""


def upgrade() -> None:
    op.execute(DISPATCH_FUNCTION_UPGRADE)


def downgrade() -> None:
    op.execute(DISPATCH_FUNCTION_DOWNGRADE)
