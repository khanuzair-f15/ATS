"""Durable staged ingestion generations (JI-PROMPT-2026-12-08-01 Phase D).

Adds ingest_generation (durable generation identity + progress
checkpoints + fencing) and ingest_staged_posting (bounded staged
listing rows, cleaned at finalization). RLS + revokes follow the
0026/0027 pattern (deny-by-default).

Migration numbering: provisional 0030 chained on
0029_limiter_wal_opt in this tree; final ids are set at
integration reservation.

HOSTED APPLICATION IS NOT AUTHORIZED: disposable-DB tested
locally (PG16 + PG17 up/down/re-up); hosted application needs its
own explicit approval.

Reversible: downgrade drops both tables.
"""
from __future__ import annotations

from alembic import op

revision = "0030_staged_ingestion"
down_revision = "0029_limiter_wal_opt"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE public.ingest_generation (
        id uuid PRIMARY KEY,
        source_id uuid NOT NULL REFERENCES public.source(id),
        run_id uuid REFERENCES public.fetch_run(id),
        generation_no bigint NOT NULL,
        state text NOT NULL DEFAULT 'staging',
        claim_token uuid,
        pagination_complete boolean NOT NULL DEFAULT false,
        total_expected integer,
        pages_received integer NOT NULL DEFAULT 0,
        next_cursor text,
        seen_count integer NOT NULL DEFAULT 0,
        rejected_count integer NOT NULL DEFAULT 0,
        segments_done integer NOT NULL DEFAULT 0,
        postings_persisted integer NOT NULL DEFAULT 0,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        finalized_at timestamptz,
        CONSTRAINT ingest_generation_state_check
            CHECK (state IN ('staging','persisting','finalized','superseded','aborted')),
        CONSTRAINT ingest_generation_source_no_key UNIQUE (source_id, generation_no)
    )
    """,
    "CREATE INDEX ingest_generation_source_state_idx "
    "ON public.ingest_generation (source_id, state)",
    """
    CREATE TABLE public.ingest_staged_posting (
        generation_id uuid NOT NULL REFERENCES public.ingest_generation(id) ON DELETE CASCADE,
        external_id text NOT NULL,
        seq integer NOT NULL,
        payload jsonb NOT NULL,
        content_hash bytea NOT NULL,
        state text NOT NULL DEFAULT 'staged',
        segment_no integer,
        CONSTRAINT ingest_staged_posting_pkey PRIMARY KEY (generation_id, external_id),
        CONSTRAINT ingest_staged_posting_state_check
            CHECK (state IN ('staged','persisted'))
    )
    """,
    "CREATE INDEX ingest_staged_posting_pending_idx "
    "ON public.ingest_staged_posting (generation_id, seq) WHERE state = 'staged'",
    "ALTER TABLE public.ingest_generation ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.ingest_staged_posting ENABLE ROW LEVEL SECURITY",
    "REVOKE ALL ON public.ingest_generation FROM PUBLIC",
    "REVOKE ALL ON public.ingest_staged_posting FROM PUBLIC",
    # Guarded per-role revokes (0026/0027 pattern; B59 privilege
    # verification): platform/search roles may not pre-exist on
    # every target, so revoke only where the role exists.
    # Idempotent under either role-creation order.
    """
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE ALL ON TABLE public.ingest_generation FROM anon;
            REVOKE ALL ON TABLE public.ingest_staged_posting FROM anon;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE public.ingest_generation FROM authenticated;
            REVOKE ALL ON TABLE public.ingest_staged_posting FROM authenticated;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
            REVOKE ALL ON TABLE public.ingest_generation FROM search_reader;
            REVOKE ALL ON TABLE public.ingest_staged_posting FROM search_reader;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_limiter') THEN
            REVOKE ALL ON TABLE public.ingest_generation FROM search_limiter;
            REVOKE ALL ON TABLE public.ingest_staged_posting FROM search_limiter;
        END IF;
    END
    $$
    """,
)

DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS public.ingest_staged_posting",
    "DROP TABLE IF EXISTS public.ingest_generation",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
