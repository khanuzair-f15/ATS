"""Storage-aware lone-board admission (B48, E-R08 Option (a)).

Adds the S-1 resident-footprint interface table
``storage_footprint_snapshot`` (populated by Track E's accounting;
Track B reads only) and storage-deferral bookkeeping columns on
ingest_generation. Enforcement lives in staged.py under the
existing staging-bound advisory lock: lone-board admission and
growth beyond the B37 envelope require verified headroom under
the 400 MiB database budget.

S-1 accounting contract (authoritative, no double-counting):
  total = resident_bytes
        + outstanding_reservation_bytes   (E storage reservations)
        + B37 charges of other generations (active + drains)
        + candidate projected peak (its B37 charge, drain incl.)
``resident_bytes`` EXCLUDES the staging relations
(ingest_staged_posting, ingest_generation); staged physical space
is accounted through B37 charges. The candidate's own existing
reservation is excluded from "other" charges when its growth is
revalidated, so its peak is counted exactly once.

Migration numbering: provisional 0033 chained on
0032_staging_bound; final ids are set at integration reservation.

HOSTED APPLICATION IS NOT AUTHORIZED: disposable-DB tested
locally; hosted application needs its own explicit approval.

Reversible: downgrade drops the table and columns.
"""
from __future__ import annotations

from alembic import op

revision = "0033_storage_footprint"
down_revision = "0032_staging_bound"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    "CREATE TABLE public.storage_footprint_snapshot ("
    " id integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),"
    " resident_bytes bigint NOT NULL CHECK (resident_bytes >= 0),"
    " outstanding_reservation_bytes bigint NOT NULL DEFAULT 0"
    " CHECK (outstanding_reservation_bytes >= 0),"
    " measured_at timestamptz NOT NULL,"
    " updated_at timestamptz NOT NULL DEFAULT clock_timestamp())",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN storage_deferrals integer NOT NULL DEFAULT 0",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN storage_supported_max integer",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN storage_blocked_reason text",
)

DOWNGRADE_STATEMENTS = (
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS storage_blocked_reason",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS storage_supported_max",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS storage_deferrals",
    "DROP TABLE IF EXISTS public.storage_footprint_snapshot",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
