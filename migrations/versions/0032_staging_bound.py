"""Global byte-aware staging concurrency bound (B37).

Adds reservation bookkeeping to ingest_generation: reserved_bytes
(effective charge incl. drain factor), admission queue stamps,
drain window, and last-progress tracking for dormant expiry.
Enforcement lives in staged.py under a global advisory lock.

Migration numbering: provisional 0032 chained on
0031_partitioned_dedup_proto (renumbered from 0031 at the B44
merge, where B36 had landed 0031); final ids are set at
integration reservation.

HOSTED APPLICATION IS NOT AUTHORIZED: disposable-DB tested
locally; hosted application needs its own explicit approval.

Reversible: downgrade drops the added columns/index.
"""
from __future__ import annotations

from alembic import op

revision = "0032_staging_bound"
down_revision = "0031_partitioned_dedup_proto"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN reserved_bytes bigint NOT NULL DEFAULT 0",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN admission_requested_at timestamptz",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN admission_deferrals integer NOT NULL DEFAULT 0",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN drain_until timestamptz",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN last_progress_at timestamptz NOT NULL "
    "DEFAULT clock_timestamp()",
    "CREATE INDEX ingest_generation_admission_idx "
    "ON public.ingest_generation (admission_requested_at) "
    "WHERE state IN ('staging','persisting')",
    "CREATE INDEX ingest_generation_drain_idx "
    "ON public.ingest_generation (drain_until) "
    "WHERE reserved_bytes > 0",
)

DOWNGRADE_STATEMENTS = (
    "DROP INDEX IF EXISTS public.ingest_generation_drain_idx",
    "DROP INDEX IF EXISTS public.ingest_generation_admission_idx",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS last_progress_at",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS drain_until",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS admission_deferrals",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS admission_requested_at",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS reserved_bytes",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
