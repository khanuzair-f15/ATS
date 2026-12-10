"""Partitioned-dedup prototype + oversized-pool blocking (B36).

JI-PROMPT-2026-12-08-01, Uzair Decision 2 (2026-12-09): bounded
research/design/disposable prototype for signature-partitioned
deduplication. Permanent architecture adoption is NOT authorized
by this migration; it exists so the prototype can be measured on
disposable databases.

Adds:
- job.dedup_prefix text[] + GIN index: lexicographic prefix
  tokens of the title (prefix-filter partition key, computable
  per job at write time). NULL = unbackfilled.
- ingest_generation blocked_* / next_retry_at: explicit
  oversized-pool blocking record with bounded retry cadence.

Migration numbering: provisional 0031 chained on
0030_staged_ingestion in this tree; final ids are set at
integration reservation.

HOSTED APPLICATION IS NOT AUTHORIZED: disposable-DB tested
locally; hosted application needs its own explicit approval.

Reversible: downgrade drops the added columns and index.
"""
from __future__ import annotations

from alembic import op

revision = "0032_partitioned_dedup_proto"
down_revision = "0031_staged_ingestion"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE public.job ADD COLUMN dedup_prefix text[]",
    "ALTER TABLE public.job ADD COLUMN dedup_token_count integer",
    "CREATE INDEX job_dedup_prefix_gin ON public.job USING gin (dedup_prefix)",
    "ALTER TABLE public.ingest_generation ADD COLUMN blocked_reason text",
    "ALTER TABLE public.ingest_generation ADD COLUMN blocked_pool_size integer",
    "ALTER TABLE public.ingest_generation ADD COLUMN blocked_attempts integer NOT NULL DEFAULT 0",
    "ALTER TABLE public.ingest_generation ADD COLUMN next_retry_at timestamptz",
)

DOWNGRADE_STATEMENTS = (
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS next_retry_at",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS blocked_attempts",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS blocked_pool_size",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS blocked_reason",
    "DROP INDEX IF EXISTS public.job_dedup_prefix_gin",
    "ALTER TABLE public.job DROP COLUMN IF EXISTS dedup_token_count",
    "ALTER TABLE public.job DROP COLUMN IF EXISTS dedup_prefix",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
