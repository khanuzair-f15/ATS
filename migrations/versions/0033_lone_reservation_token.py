"""Lone-reservation token + storage-deferral bookkeeping (B58).

Landing-prep de-duplication (C Gate 3a chain audit, coordinator
disposition 2026-12-10): the S-1 tables (storage_budget_state,
storage_admission_reservation, footprint snapshot) are owned
canonically by Track E migration 0025_storage_retention, which
lands before this chain at central allocation. B48's
0033_storage_footprint and B49's 0034_e_s1_contract duplicated
that DDL in the B chain; both are removed. This migration keeps
only B-owned objects on ingest_generation:

- storage_deferrals / storage_supported_max /
  storage_blocked_reason: B48 persistent non-fit bookkeeping
  (bounded attempts, supported-size boundary report).
- lone_reservation_id / lone_reservation_epoch: B49 token for
  the E lone-board reservation this generation holds (written
  under B's staging-bound lock after E's reservation commits
  under the budget lock, merged-order 1 -> 4).

The FK to E's storage_admission_reservation is added only when
that table exists (E 0025 precedes this chain at integration;
the B chain also runs standalone on disposable PG without it).
ON DELETE SET NULL: E reservation lifecycle cleanup must never
block generation audit rows; the token is revalidated by plain
read under the staging lock before use.

Enforcement consumes E's reserve/revalidate/release functions
(storage_admission.py, vendored E code replaced by E's
retention.py at integration).

Migration numbering: provisional 0033 chained on
0032_staging_bound; final ids are set at integration reservation.

HOSTED APPLICATION IS NOT AUTHORIZED: disposable-DB tested
locally; hosted application needs its own explicit approval.

Reversible: downgrade drops the FK and columns.
"""
from __future__ import annotations

from alembic import op

revision = "0033_lone_reservation_token"
down_revision = "0032_staging_bound"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN storage_deferrals integer NOT NULL DEFAULT 0",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN storage_supported_max integer",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN storage_blocked_reason text",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN lone_reservation_id bigint",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN lone_reservation_epoch bigint",
    # FK to E's reservation ledger, only where E 0025 has landed.
    """
    DO $$
    BEGIN
        IF to_regclass('public.storage_admission_reservation') IS NOT NULL THEN
            ALTER TABLE public.ingest_generation
                ADD CONSTRAINT fk_ingest_generation_lone_reservation
                FOREIGN KEY (lone_reservation_id)
                REFERENCES public.storage_admission_reservation (id)
                ON DELETE SET NULL;
        END IF;
    END
    $$
    """,
)

DOWNGRADE_STATEMENTS = (
    "ALTER TABLE public.ingest_generation "
    "DROP CONSTRAINT IF EXISTS fk_ingest_generation_lone_reservation",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS lone_reservation_epoch",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS lone_reservation_id",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS storage_blocked_reason",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS storage_supported_max",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS storage_deferrals",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
