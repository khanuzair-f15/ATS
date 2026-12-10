"""Durable checkpoint for the dedup reconciliation sweep (B61).

B54 plan (integration-time one-off sweep + scheduled recurring
backstop) priced as an integration preparation job: the sweep
reconciles pre-amendment clusters (dedup_version older than the
current conflict-free policy) in bounded batches, advancing a
durable cursor atomically with each batch's dedup writes so a
killed sweep resumes without re-processing or double effects.

This migration creates only the singleton checkpoint row the
sweep fences on:

- claim_token: the fencing token of the worker that owns the
  sweep; every batch re-verifies it under the checkpoint row
  lock, so a superseded worker cannot advance the cursor.
- cursor_cluster_id: keyset cursor (last cluster id scanned);
  batches select stale-version clusters with id > cursor in id
  order (keyset pagination, no OFFSET).
- clusters_done / batches_done: progress accounting, updated in
  the same transaction as the batch's dedup writes.
- state: idle | running | done.

REVOKEs are role-guarded (0027/B58 pattern): idempotent whether
or not the operational roles pre-exist.

Migration numbering: provisional 0034 chained on
0033_lone_reservation_token; final ids are set at integration
reservation.

HOSTED APPLICATION IS NOT AUTHORIZED: disposable-DB tested
locally; hosted application and any hosted sweep need their own
explicit approval.

Reversible: downgrade drops the table.
"""
from __future__ import annotations

from alembic import op

revision = "0035_reconcile_sweep"
down_revision = "0034_poll_anchor"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE public.dedup_reconcile_sweep (
        id integer PRIMARY KEY CHECK (id = 1),
        claim_token text,
        state text NOT NULL DEFAULT 'idle'
            CHECK (state IN ('idle', 'running', 'done')),
        cursor_cluster_id uuid,
        clusters_done bigint NOT NULL DEFAULT 0,
        batches_done bigint NOT NULL DEFAULT 0,
        started_at timestamptz,
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "INSERT INTO public.dedup_reconcile_sweep (id) VALUES (1)",
    "REVOKE ALL ON public.dedup_reconcile_sweep FROM PUBLIC",
    """
    DO $$
    DECLARE r text;
    BEGIN
        FOREACH r IN ARRAY ARRAY['anon', 'authenticated',
                                 'search_reader', 'search_limiter']
        LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                EXECUTE format(
                    'REVOKE ALL ON public.dedup_reconcile_sweep FROM %I', r);
            END IF;
        END LOOP;
    END
    $$
    """,
)

DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS public.dedup_reconcile_sweep",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
