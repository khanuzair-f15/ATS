"""Distributed rate-limiter schema (JI-PROMPT-2026-12-08-01, Gate 2).

Creates the PostgreSQL-backed coordination state selected at Gate 1B
(Option 1A): configurable quota domains (source / host / platform /
shared) with distinct constraint semantics (request-rate token bucket,
burst, concurrency ceiling, daily quota, strict minimum spacing,
polling-frequency floor), per-request reservations with expiry and
fencing tokens, a fairness waiter queue (round-robin + aging), and
per-source fairness accounting.

Migration numbering: landing order is -02 (Track E storage, 0025)
first. This file is authored as 0026 with down_revision
"0024_s7_coverage" because 0025 is not yet in this tree; the final
revision id and down_revision are set at integration reservation time
(coordinated through the integration coordinator). Do not renumber
other tracks' migrations from here.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence:
it is prepared and disposable-DB tested locally (PG16 + PG17);
applying it to the hosted Supabase project needs its own explicit
approval.

Reversible: downgrade drops the limiter tables.
"""
from __future__ import annotations

from alembic import op

revision = "0027_limiter"
down_revision = "0026_fetch_run_deferred_overflow"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE public.rate_domain (
        domain_key text PRIMARY KEY,
        kind text NOT NULL CHECK (kind IN ('source', 'host', 'platform', 'shared')),
        rate_rps double precision NOT NULL CHECK (rate_rps > 0),
        burst integer NOT NULL CHECK (burst >= 1),
        max_concurrency integer CHECK (max_concurrency IS NULL OR max_concurrency >= 1),
        daily_quota integer CHECK (daily_quota IS NULL OR daily_quota > 0),
        min_spacing_s double precision CHECK (min_spacing_s IS NULL OR min_spacing_s >= 0),
        poll_interval_s double precision CHECK (poll_interval_s IS NULL OR poll_interval_s > 0),
        tokens double precision NOT NULL,
        updated_at timestamptz NOT NULL,
        next_slot_at timestamptz NOT NULL DEFAULT '-infinity'::timestamptz,
        last_dispatch_at timestamptz,
        cooldown_until timestamptz,
        generation bigint NOT NULL DEFAULT 0,
        quota_day date,
        quota_used integer NOT NULL DEFAULT 0 CHECK (quota_used >= 0),
        inflight integer NOT NULL DEFAULT 0 CHECK (inflight >= 0),
        -- Fairness accounting lives on the source domain row (one row
        -- per source already exists); a separate per-(domain, source)
        -- fairness table measured ~172 B/row at Gate 2B and is not
        -- needed for round-robin ordering.
        admissions_total bigint NOT NULL DEFAULT 0 CHECK (admissions_total >= 0),
        last_admitted_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE public.rate_reservation (
        id uuid PRIMARY KEY,
        source_id uuid,
        task_id bigint,
        claim_token uuid,
        fencing_token uuid NOT NULL,
        domain_keys text[] NOT NULL,
        dispatch_at timestamptz NOT NULL,
        expires_at timestamptz NOT NULL,
        state text NOT NULL CHECK (
            state IN ('reserved', 'dispatched', 'completed', 'expired', 'cancelled')
        ),
        dispatched_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    # Pruning scans only live reservations; completed history is deleted
    # by age, so the partial index stays small (storage bound, Gate 2B).
    "CREATE INDEX rate_reservation_live_idx ON public.rate_reservation (expires_at) "
    "WHERE state = 'reserved'",
    "CREATE INDEX rate_reservation_dispatch_idx ON public.rate_reservation (dispatch_at)",
    "CREATE INDEX rate_reservation_source_idx ON public.rate_reservation (source_id, created_at)",
    """
    CREATE TABLE public.rate_waiter (
        id uuid PRIMARY KEY,
        source_id uuid NOT NULL,
        domain_keys text[] NOT NULL,
        enqueued_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX rate_waiter_enqueued_idx ON public.rate_waiter (enqueued_at)",
    # Operational coordination state: no PUBLIC access. The search
    # roles (search_reader / search_limiter) must never read limiter
    # state; they receive no grants here (verified at Gate 2B).
    "REVOKE ALL ON public.rate_domain, public.rate_reservation, "
    "public.rate_waiter FROM PUBLIC",
    # Gate C joint-review changes (Track E, 2026-12-08): match the
    # 0025 hardening pattern — RLS enabled (no policies: owner-only
    # access under FORCE-less RLS denies non-owners by default) and
    # explicit revokes for platform/search roles when they exist.
    "ALTER TABLE public.rate_domain ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.rate_reservation ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.rate_waiter ENABLE ROW LEVEL SECURITY",
    """
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE ALL ON TABLE public.rate_domain FROM anon;
            REVOKE ALL ON TABLE public.rate_reservation FROM anon;
            REVOKE ALL ON TABLE public.rate_waiter FROM anon;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE public.rate_domain FROM authenticated;
            REVOKE ALL ON TABLE public.rate_reservation FROM authenticated;
            REVOKE ALL ON TABLE public.rate_waiter FROM authenticated;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
            REVOKE ALL ON TABLE public.rate_domain FROM search_reader;
            REVOKE ALL ON TABLE public.rate_reservation FROM search_reader;
            REVOKE ALL ON TABLE public.rate_waiter FROM search_reader;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_limiter') THEN
            REVOKE ALL ON TABLE public.rate_domain FROM search_limiter;
            REVOKE ALL ON TABLE public.rate_reservation FROM search_limiter;
            REVOKE ALL ON TABLE public.rate_waiter FROM search_limiter;
        END IF;
    END
    $$
    """,
)

DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS public.rate_waiter",
    "DROP TABLE IF EXISTS public.rate_reservation",
    "DROP TABLE IF EXISTS public.rate_domain",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
