"""Enrichment follow-up schema (JI-PROMPT-2026-12-08-01, Gate 4).

Implements CONTRACT_V1 (gate4/CONTRACT_V1.md):

- ``job_enrichment``: per-posting enrichment state machine (six
  states), detail_revision idempotency, bounded attempts with
  backoff, freshness timestamps/triggers.
- Task-queue changes for the ``enrichment_followup`` kind: the
  one-live-per-source index becomes one-running-per-source (M5
  claim exclusion preserved) plus one-live-refresh-per-source
  (listing semantics unchanged), and an idempotency unique index
  on (job_id, detail_revision) makes duplicate enqueue a no-op.

Migration numbering: provisional 0027 with down_revision
"0026_limiter"; final revision id and down_revision are set at
integration reservation time (Track E 0025 lands first, then
0026). Do not renumber other tracks' migrations from here.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's
existence: it is prepared and disposable-DB tested locally;
applying it to the hosted Supabase project needs its own explicit
approval.

Reversible: downgrade drops job_enrichment and restores the
one-live-per-source index.
"""
from __future__ import annotations

from alembic import op

revision = "0027_enrichment"
down_revision = "0026_limiter"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE public.job_enrichment (
        job_id uuid PRIMARY KEY REFERENCES public.job(id) ON DELETE CASCADE,
        state text NOT NULL CHECK (state IN (
            'needs_detail', 'enriched', 'stale_detail',
            'detail_unavailable_transient', 'detail_unavailable_permanent',
            'closed'
        )),
        detail_revision integer NOT NULL DEFAULT 1 CHECK (detail_revision >= 1),
        attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        next_eligible_at timestamptz,
        enriched_at timestamptz,
        enriched_description_hash bytea,
        last_trigger text CHECK (last_trigger IS NULL OR last_trigger IN (
            'initial', 'detail_change', 'freshness_expiry',
            'reprocessing', 'source_reactivation'
        )),
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX job_enrichment_eligible ON public.job_enrichment "
    "(state, next_eligible_at) WHERE state IN "
    "('needs_detail', 'stale_detail', 'detail_unavailable_transient')",
    "REVOKE ALL ON public.job_enrichment FROM PUBLIC",
    "ALTER TABLE public.job_enrichment ENABLE ROW LEVEL SECURITY",
    # Guarded per-role revokes (0026 pattern; C Gate 3a chain audit
    # R-a): platform/search roles may not pre-exist on every target
    # (disposable PG, fresh Supabase), so revoke only where the role
    # exists. Idempotent in both directions of role presence.
    """
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE ALL ON TABLE public.job_enrichment FROM anon;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE public.job_enrichment FROM authenticated;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
            REVOKE ALL ON TABLE public.job_enrichment FROM search_reader;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_limiter') THEN
            REVOKE ALL ON TABLE public.job_enrichment FROM search_limiter;
        END IF;
    END
    $$
    """,
    # M5 claim exclusion becomes one RUNNING task per source; the
    # listing (refresh) one-live semantics are preserved separately
    # so many pending enrichment follow-ups can queue per source.
    "DROP INDEX IF EXISTS public.serverless_task_one_live_per_source",
    "CREATE UNIQUE INDEX serverless_task_one_running_per_source "
    "ON public.serverless_task_queue (source_id) WHERE state = 'running'",
    "CREATE UNIQUE INDEX serverless_task_one_live_refresh_per_source "
    "ON public.serverless_task_queue (source_id) "
    "WHERE state IN ('pending', 'running') AND task_kind = 'refresh'",
    # Contract §1 idempotency: one task per (job, detail_revision).
    "CREATE UNIQUE INDEX serverless_task_enrichment_idempotency "
    "ON public.serverless_task_queue "
    "((payload->>'job_id'), (payload->>'detail_revision')) "
    "WHERE task_kind = 'enrichment_followup'",
    # The 0009 dispatcher function targets the old one-live index;
    # re-scope it to refresh tasks (a source with only pending
    # enrichment follow-ups is still due for a listing run).
    """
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
              AND q.task_kind = 'refresh'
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
      ON CONFLICT (source_id) WHERE state IN ('pending', 'running')
          AND task_kind = 'refresh' DO NOTHING;

      GET DIAGNOSTICS inserted_count = ROW_COUNT;
      RETURN COALESCE(inserted_count, 0);
    END;
    $$;
    """,
)

DOWNGRADE_STATEMENTS = (
    # Restore the 0009 dispatcher function (old one-live index target).
    """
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
    """,
    "DROP INDEX IF EXISTS public.serverless_task_enrichment_idempotency",
    "DROP INDEX IF EXISTS public.serverless_task_one_live_refresh_per_source",
    "DROP INDEX IF EXISTS public.serverless_task_one_running_per_source",
    "CREATE UNIQUE INDEX serverless_task_one_live_per_source "
    "ON public.serverless_task_queue (source_id) WHERE state IN ('pending', 'running')",
    # Dropping the table removes its ACLs with it, so the guarded
    # upgrade revokes need no downgrade counterpart (symmetric
    # under role presence/absence).
    "DROP TABLE IF EXISTS public.job_enrichment",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
