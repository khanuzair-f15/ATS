"""Align lone-board admission with Track E's landed S-1 contract (B49).

B48 implemented its own footprint table + headroom gate under the
staging-bound lock. E's landed contract (E-R08, file 35 §53)
supersedes it: the footprint is derived from E's S-1 accounting
singleton (storage_budget_state) and lone admission is an atomic
E reservation (storage_admission_reservation) taken under the
budget lock (merged-order position 1) BEFORE B's staging-bound
lock (position 4). This migration creates E's two S-1 tables
(DDL verbatim from E migration 0025, provisional numbering --
E's 0025 lands first at central allocation and this file is
renumbered/reconciled there), seeds the budget singleton with an
in-migration pg_database_size measurement (E seed parity), drops
B48's storage_footprint_snapshot, and adds the lone-reservation
token columns to ingest_generation.

HOSTED APPLICATION IS NOT AUTHORIZED: disposable-DB tested
locally; hosted application needs its own explicit approval.

Reversible: downgrade drops the token columns and S-1 tables and
recreates B48's footprint table.
"""
from __future__ import annotations

from alembic import op

revision = "0034_e_s1_contract"
down_revision = "0033_storage_footprint"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE public.storage_budget_state (
        id smallint NOT NULL,
        epoch bigint NOT NULL DEFAULT 1,
        measured_db_bytes bigint NOT NULL,
        measured_at timestamptz NOT NULL,
        relation_bytes jsonb NOT NULL DEFAULT '{}'::jsonb,
        reserved_bytes bigint NOT NULL DEFAULT 0,
        drift_bytes bigint NOT NULL DEFAULT 0,
        drift_at timestamptz,
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT pk_storage_budget_state PRIMARY KEY (id),
        CONSTRAINT ck_storage_budget_state_singleton CHECK (id = 1),
        CONSTRAINT ck_storage_budget_state_epoch_positive CHECK (epoch >= 1),
        CONSTRAINT ck_storage_budget_state_measured_nonnegative
            CHECK (measured_db_bytes >= 0),
        CONSTRAINT ck_storage_budget_state_reserved_nonnegative
            CHECK (reserved_bytes >= 0)
    )
    """,
    """
    CREATE TABLE public.storage_admission_reservation (
        id bigint GENERATED ALWAYS AS IDENTITY,
        source_id uuid NOT NULL,
        fetch_run_id uuid,
        worker_id text NOT NULL,
        claim_token text,
        state text NOT NULL,
        epoch bigint NOT NULL,
        est_new_jobs integer NOT NULL,
        est_new_occurrences integer NOT NULL,
        est_deferred integer NOT NULL DEFAULT 0,
        est_bytes bigint NOT NULL,
        actual_new_jobs integer,
        actual_new_occurrences integer,
        actual_bytes bigint,
        created_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL,
        committed_at timestamptz,
        delta_applied_at timestamptz,
        released_at timestamptz,
        CONSTRAINT pk_storage_admission_reservation PRIMARY KEY (id),
        CONSTRAINT fk_storage_admission_reservation_source_id
            FOREIGN KEY (source_id) REFERENCES public.source (id)
            ON DELETE RESTRICT,
        CONSTRAINT fk_storage_admission_reservation_fetch_run_id
            FOREIGN KEY (fetch_run_id) REFERENCES public.fetch_run (id)
            ON DELETE SET NULL,
        CONSTRAINT ck_storage_admission_reservation_state_known
            CHECK (state IN ('active', 'committed', 'released', 'expired',
                             'reconciled')),
        CONSTRAINT ck_storage_admission_reservation_epoch_positive
            CHECK (epoch >= 1),
        CONSTRAINT ck_storage_admission_reservation_est_new_jobs_nonnegative
            CHECK (est_new_jobs >= 0),
        CONSTRAINT ck_storage_admission_reservation_est_new_occurrences_nonneg
            CHECK (est_new_occurrences >= 0),
        CONSTRAINT ck_storage_admission_reservation_est_deferred_nonnegative
            CHECK (est_deferred >= 0),
        CONSTRAINT ck_storage_admission_reservation_est_bytes_nonnegative
            CHECK (est_bytes >= 0),
        CONSTRAINT ck_storage_admission_reservation_actual_new_jobs_nonnegative
            CHECK (actual_new_jobs >= 0),
        CONSTRAINT ck_storage_admission_reservation_actual_new_occurrences_nonneg
            CHECK (actual_new_occurrences >= 0),
        CONSTRAINT ck_storage_admission_reservation_actual_bytes_nonnegative
            CHECK (actual_bytes >= 0),
        CONSTRAINT ck_storage_admission_reservation_expiry_after_creation
            CHECK (expires_at > created_at),
        CONSTRAINT ck_storage_admission_reservation_committed_pair
            CHECK ((state IN ('committed', 'reconciled'))
                   = (committed_at IS NOT NULL)),
        CONSTRAINT ck_storage_admission_reservation_released_pair
            CHECK ((state IN ('released', 'expired'))
                   = (released_at IS NOT NULL)),
        CONSTRAINT ck_storage_admission_reservation_committed_requires_actual
            CHECK (state NOT IN ('committed', 'reconciled')
                   OR actual_bytes IS NOT NULL),
        CONSTRAINT ck_storage_admission_reservation_delta_requires_committed
            CHECK (delta_applied_at IS NULL
                   OR state IN ('committed', 'reconciled'))
    )
    """,
    """
    CREATE INDEX reservation_active_expiry
        ON public.storage_admission_reservation (expires_at)
        WHERE state = 'active'
    """,
    """
    CREATE INDEX reservation_source_state
        ON public.storage_admission_reservation (source_id, state)
    """,
    """
    CREATE INDEX reservation_epoch_state
        ON public.storage_admission_reservation (epoch, state)
    """,
    # Seed the S-1 singleton (E 0025 parity): epoch 1 measured
    # against the live database size at migration time.
    """
    INSERT INTO public.storage_budget_state
        (id, epoch, measured_db_bytes, measured_at)
    VALUES (1, 1, pg_database_size(current_database()), clock_timestamp())
    """,
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN lone_reservation_id bigint",
    "ALTER TABLE public.ingest_generation "
    "ADD COLUMN lone_reservation_epoch bigint",
    "DROP TABLE IF EXISTS public.storage_footprint_snapshot",
)

DOWNGRADE_STATEMENTS = (
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS lone_reservation_epoch",
    "ALTER TABLE public.ingest_generation DROP COLUMN IF EXISTS lone_reservation_id",
    "DROP TABLE IF EXISTS public.storage_admission_reservation",
    "DROP TABLE IF EXISTS public.storage_budget_state",
    "CREATE TABLE public.storage_footprint_snapshot ("
    " id integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),"
    " resident_bytes bigint NOT NULL CHECK (resident_bytes >= 0),"
    " outstanding_reservation_bytes bigint NOT NULL DEFAULT 0"
    " CHECK (outstanding_reservation_bytes >= 0),"
    " measured_at timestamptz NOT NULL,"
    " updated_at timestamptz NOT NULL DEFAULT clock_timestamp())",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
