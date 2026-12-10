"""Storage-retention schema: S-1 accounting, S-2/S-5 tombstones, S-3 state.

JI-PROMPT-2026-12-08-02 Phase 2 (Track E, workstream W1). One storage-owned
migration per the safeguards design (SAFEGUARDS_DESIGN §2, checklist §9):
five tables plus three ``fetch_run`` admission counters.

- ``storage_budget_state`` (S-1): singleton accounting state. Seeded here
  with epoch 1 and ``measured_db_bytes`` computed in-migration from
  ``pg_database_size`` after the new tables exist, so the epoch-1 baseline
  already includes them; ``relation_bytes`` is seeded with per-relation
  ``pg_total_relation_size`` for the reconciliation relation list (§3.6).
- ``storage_admission_reservation`` (S-1): reservation ledger for in-flight
  admission bytes, including ``delta_applied_at`` for the post-commit
  ``reserved_bytes`` delta (§3.4). ``committed_at`` is set for both
  ``committed`` and ``reconciled`` states (reconciliation re-labels
  old-epoch committed rows, §3.6), and ``released_at`` for both
  ``released`` and ``expired`` (the expiry sweep stamps it, §3.4).
- ``job_tombstone`` (S-2/S-4/S-5): two-row model, PK
  ``(origin_source_id, origin_external_id, kind)``. Kind-conditional CHECKs
  keep ``closed_evicted`` (closure evidence required, deferral fields
  forbidden) and ``quota_deferred`` (closure evidence forbidden, deferred
  reason + quota snapshot required, never shed) from conflating.
  ``cluster_id`` and ``admitted_job_id`` deliberately carry no FK: both are
  historical references whose targets may legitimately be deleted
  (fully-evicted clusters, later-evicted admitted jobs). Shed consistency
  is constraint-enforced (stage 1 ⇒ no ``description_hash``, stage 2 ⇒ no
  ``cluster_id``). ``closure_evidence_kind`` reuses the existing
  ``closure_evidence`` enum type so tombstone evidence values are identical
  to job evidence values by construction.
- ``retention_state`` (S-3): one claim row per retention task kind
  (``p1_evict``/``p2_prune``/``tombstone_shed``) holding the run claim,
  keyset cursor, adaptive-controller state, and run-start horizon snapshot.
  Seeded unclaimed; horizons stay NULL until a run snapshots them.
- ``retention_batch_log`` (S-3): per-batch telemetry (30d ops retention).
  The ``(run_id, batch_seq)`` unique constraint's index serves run lookups;
  no second index is created for the same key.
- ``fetch_run`` gains ``admission_deferred``/``deferred_admitted``/
  ``deferred_expired`` counters (S-4 surfacing), int NOT NULL DEFAULT 0
  with non-negative checks, mirroring the existing ``jobs_*`` counters.

Constants (byte estimates, caps, TTLs, horizons) live in
``src/jobindex/db/retention.py`` with measured/estimated basis comments;
this migration carries schema only.

Security posture mirrors migrations 0021/0022: RLS enabled with no
policies on every new table; all privileges revoked from PUBLIC and from
``anon``/``authenticated``/``search_reader`` where those roles exist.
Tombstone rows carry posting identifiers and hashes only (no description
text, no personal data) but are deny-by-default regardless.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence: it is
prepared and disposable-DB tested locally; applying it to the hosted
Supabase project needs its own explicit approval.

Reversible: downgrade drops the five tables and the three ``fetch_run``
columns.
"""

from __future__ import annotations

from alembic import op

revision = "0025_storage_retention"
down_revision = "0024_s7_coverage"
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
    """
    CREATE TABLE public.job_tombstone (
        origin_source_id uuid NOT NULL,
        origin_external_id text NOT NULL,
        kind text NOT NULL,
        state text NOT NULL DEFAULT 'active',
        content_hash bytea NOT NULL,
        description_hash bytea,
        cluster_id uuid,
        was_canonical boolean,
        closure_evidence_kind public.closure_evidence,
        closure_evidence_at timestamptz,
        first_seen_at timestamptz,
        change_event_count integer,
        last_change_at timestamptz,
        first_deferred_at timestamptz,
        last_seen_at timestamptz,
        last_seen_run_id uuid,
        seen_count integer NOT NULL DEFAULT 0,
        deferred_reason text,
        quota_snapshot jsonb,
        admitted_job_id uuid,
        admitted_at timestamptz,
        expires_at timestamptz NOT NULL,
        shed_stage smallint NOT NULL DEFAULT 0,
        shed_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT pk_job_tombstone
            PRIMARY KEY (origin_source_id, origin_external_id, kind),
        CONSTRAINT fk_job_tombstone_origin_source_id
            FOREIGN KEY (origin_source_id) REFERENCES public.source (id)
            ON DELETE RESTRICT,
        CONSTRAINT fk_job_tombstone_last_seen_run_id
            FOREIGN KEY (last_seen_run_id) REFERENCES public.fetch_run (id)
            ON DELETE SET NULL,
        CONSTRAINT ck_job_tombstone_kind_known
            CHECK (kind IN ('closed_evicted', 'quota_deferred')),
        CONSTRAINT ck_job_tombstone_state_known
            CHECK (state IN ('active', 'admitted', 'expired')),
        CONSTRAINT ck_job_tombstone_deferred_reason_known
            CHECK (deferred_reason IN ('source_quota', 'global_budget',
                                       'accounting_stale')),
        CONSTRAINT ck_job_tombstone_change_event_count_nonnegative
            CHECK (change_event_count >= 0),
        CONSTRAINT ck_job_tombstone_seen_count_nonnegative
            CHECK (seen_count >= 0),
        CONSTRAINT ck_job_tombstone_shed_stage_known
            CHECK (shed_stage IN (0, 1, 2)),
        CONSTRAINT ck_job_tombstone_expires_after_created
            CHECK (expires_at > created_at),
        CONSTRAINT ck_job_tombstone_admitted_pair
            CHECK ((state = 'admitted') = (admitted_at IS NOT NULL)),
        CONSTRAINT ck_job_tombstone_admitted_requires_job
            CHECK (state <> 'admitted' OR admitted_job_id IS NOT NULL),
        CONSTRAINT ck_job_tombstone_closed_evicted_fields
            CHECK (kind <> 'closed_evicted' OR (
                closure_evidence_kind IS NOT NULL
                AND closure_evidence_at IS NOT NULL
                AND was_canonical IS NOT NULL
                AND first_seen_at IS NOT NULL
                AND deferred_reason IS NULL
                AND first_deferred_at IS NULL
                AND last_seen_at IS NULL
                AND quota_snapshot IS NULL)),
        CONSTRAINT ck_job_tombstone_quota_deferred_fields
            CHECK (kind <> 'quota_deferred' OR (
                closure_evidence_kind IS NULL
                AND closure_evidence_at IS NULL
                AND was_canonical IS NULL
                AND change_event_count IS NULL
                AND deferred_reason IS NOT NULL
                AND first_deferred_at IS NOT NULL
                AND last_seen_at IS NOT NULL
                AND quota_snapshot IS NOT NULL
                AND shed_stage = 0)),
        CONSTRAINT ck_job_tombstone_shed_stage1_drops_description
            CHECK (shed_stage <> 1 OR description_hash IS NULL),
        CONSTRAINT ck_job_tombstone_shed_stage2_drops_cluster
            CHECK (shed_stage <> 2 OR cluster_id IS NULL)
    )
    """,
    """
    CREATE INDEX tombstone_deferred_queue
        ON public.job_tombstone (origin_source_id, first_deferred_at)
        WHERE kind = 'quota_deferred' AND state = 'active'
    """,
    """
    CREATE INDEX tombstone_expiry
        ON public.job_tombstone (expires_at)
        WHERE state = 'active'
    """,
    """
    CREATE INDEX tombstone_cluster
        ON public.job_tombstone (cluster_id)
        WHERE kind = 'closed_evicted' AND cluster_id IS NOT NULL
    """,
    """
    CREATE INDEX tombstone_kind_state
        ON public.job_tombstone (kind, state)
    """,
    """
    CREATE TABLE public.retention_state (
        task_kind text NOT NULL,
        run_id uuid,
        claim_token text,
        claimed_at timestamptz,
        lease_until timestamptz,
        cursor_at timestamptz,
        cursor_id uuid,
        batch_size integer NOT NULL DEFAULT 50,
        ewma_ms_per_row double precision,
        pause_ms integer NOT NULL DEFAULT 250,
        consecutive_clean integer NOT NULL DEFAULT 0,
        batch_seq bigint NOT NULL DEFAULT 0,
        horizon_approved_days integer,
        horizon_unapproved_days integer,
        run_started_at timestamptz,
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT pk_retention_state PRIMARY KEY (task_kind),
        CONSTRAINT ck_retention_state_task_kind_known
            CHECK (task_kind IN ('p1_evict', 'p2_prune', 'tombstone_shed')),
        CONSTRAINT ck_retention_state_batch_size_bounds
            CHECK (batch_size BETWEEN 25 AND 1000),
        CONSTRAINT ck_retention_state_ewma_positive
            CHECK (ewma_ms_per_row > 0),
        CONSTRAINT ck_retention_state_pause_bounds
            CHECK (pause_ms BETWEEN 100 AND 30000),
        CONSTRAINT ck_retention_state_consecutive_clean_nonnegative
            CHECK (consecutive_clean >= 0),
        CONSTRAINT ck_retention_state_batch_seq_nonnegative
            CHECK (batch_seq >= 0),
        CONSTRAINT ck_retention_state_horizon_approved_positive
            CHECK (horizon_approved_days > 0),
        CONSTRAINT ck_retention_state_horizon_unapproved_positive
            CHECK (horizon_unapproved_days > 0),
        CONSTRAINT ck_retention_state_claim_pair
            CHECK ((run_id IS NULL) = (claim_token IS NULL))
    )
    """,
    """
    CREATE TABLE public.retention_batch_log (
        id bigint GENERATED ALWAYS AS IDENTITY,
        task_kind text NOT NULL,
        run_id uuid NOT NULL,
        batch_seq bigint NOT NULL,
        cursor_before_at timestamptz,
        cursor_before_id uuid,
        cursor_after_at timestamptz,
        cursor_after_id uuid,
        batch_size_before integer NOT NULL,
        batch_size_after integer NOT NULL,
        rows_selected integer NOT NULL DEFAULT 0,
        rows_locked integer NOT NULL DEFAULT 0,
        skipped_locked integer NOT NULL DEFAULT 0,
        skipped_reopened integer NOT NULL DEFAULT 0,
        evicted integer NOT NULL DEFAULT 0,
        promotions integer NOT NULL DEFAULT 0,
        tombstones_written integer NOT NULL DEFAULT 0,
        clusters_deleted integer NOT NULL DEFAULT 0,
        duration_ms integer NOT NULL,
        lock_wait_ms integer NOT NULL DEFAULT 0,
        lock_timeouts integer NOT NULL DEFAULT 0,
        pause_ms integer NOT NULL DEFAULT 0,
        ewma_ms_per_row double precision,
        est_bytes_reclaimed bigint NOT NULL DEFAULT 0,
        dead_tuples_job bigint,
        created_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT pk_retention_batch_log PRIMARY KEY (id),
        CONSTRAINT uq_retention_batch_log_run_id UNIQUE (run_id, batch_seq),
        CONSTRAINT ck_retention_batch_log_task_kind_known
            CHECK (task_kind IN ('p1_evict', 'p2_prune', 'tombstone_shed')),
        CONSTRAINT ck_retention_batch_log_batch_seq_nonnegative
            CHECK (batch_seq >= 0),
        CONSTRAINT ck_retention_batch_log_duration_nonnegative
            CHECK (duration_ms >= 0)
    )
    """,
    """
    ALTER TABLE public.fetch_run
        ADD COLUMN admission_deferred integer NOT NULL DEFAULT 0,
        ADD COLUMN deferred_admitted integer NOT NULL DEFAULT 0,
        ADD COLUMN deferred_expired integer NOT NULL DEFAULT 0,
        ADD CONSTRAINT ck_fetch_run_admission_deferred_nonnegative
            CHECK (admission_deferred >= 0),
        ADD CONSTRAINT ck_fetch_run_deferred_admitted_nonnegative
            CHECK (deferred_admitted >= 0),
        ADD CONSTRAINT ck_fetch_run_deferred_expired_nonnegative
            CHECK (deferred_expired >= 0)
    """,
    "ALTER TABLE public.storage_budget_state ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.storage_admission_reservation ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.job_tombstone ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.retention_state ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.retention_batch_log ENABLE ROW LEVEL SECURITY",
    "REVOKE ALL ON TABLE public.storage_budget_state FROM PUBLIC",
    "REVOKE ALL ON TABLE public.storage_admission_reservation FROM PUBLIC",
    "REVOKE ALL ON TABLE public.job_tombstone FROM PUBLIC",
    "REVOKE ALL ON TABLE public.retention_state FROM PUBLIC",
    "REVOKE ALL ON TABLE public.retention_batch_log FROM PUBLIC",
    """
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE ALL ON TABLE public.storage_budget_state FROM anon;
            REVOKE ALL ON TABLE public.storage_admission_reservation FROM anon;
            REVOKE ALL ON TABLE public.job_tombstone FROM anon;
            REVOKE ALL ON TABLE public.retention_state FROM anon;
            REVOKE ALL ON TABLE public.retention_batch_log FROM anon;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE public.storage_budget_state FROM authenticated;
            REVOKE ALL ON TABLE public.storage_admission_reservation FROM authenticated;
            REVOKE ALL ON TABLE public.job_tombstone FROM authenticated;
            REVOKE ALL ON TABLE public.retention_state FROM authenticated;
            REVOKE ALL ON TABLE public.retention_batch_log FROM authenticated;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
            REVOKE ALL ON TABLE public.storage_budget_state FROM search_reader;
            REVOKE ALL ON TABLE public.storage_admission_reservation FROM search_reader;
            REVOKE ALL ON TABLE public.job_tombstone FROM search_reader;
            REVOKE ALL ON TABLE public.retention_state FROM search_reader;
            REVOKE ALL ON TABLE public.retention_batch_log FROM search_reader;
        END IF;
    END $$
    """,
    """
    INSERT INTO public.storage_budget_state
        (id, epoch, measured_db_bytes, measured_at, relation_bytes,
         reserved_bytes, drift_bytes, drift_at, updated_at)
    VALUES
        (1, 1, pg_database_size(current_database()), now(),
         COALESCE(
             (SELECT jsonb_object_agg(relname, pg_total_relation_size(oid))
              FROM pg_class
              WHERE relnamespace = 'public'::regnamespace
                AND relkind IN ('r', 'p')
                AND relname IN ('job', 'job_occurrence', 'job_cluster',
                                'job_tombstone',
                                'storage_admission_reservation',
                                'serverless_task_queue',
                                'serverless_execution_log',
                                'fetch_run', 'change_event')),
             '{}'::jsonb),
         0, 0, NULL, now())
    """,
    """
    INSERT INTO public.retention_state (task_kind)
    VALUES ('p1_evict'), ('p2_prune'), ('tombstone_shed')
    """,
)

DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS public.retention_batch_log",
    "DROP TABLE IF EXISTS public.retention_state",
    "DROP TABLE IF EXISTS public.job_tombstone",
    "DROP TABLE IF EXISTS public.storage_admission_reservation",
    "DROP TABLE IF EXISTS public.storage_budget_state",
    "ALTER TABLE public.fetch_run DROP COLUMN IF EXISTS admission_deferred",
    "ALTER TABLE public.fetch_run DROP COLUMN IF EXISTS deferred_admitted",
    "ALTER TABLE public.fetch_run DROP COLUMN IF EXISTS deferred_expired",
)


def upgrade() -> None:
    # One statement per execute: asyncpg prepared statements reject
    # multi-command strings.
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
