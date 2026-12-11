"""Publication effective-policy view + deterministic approval ordering (M-F1).

PROVISIONAL NUMBERING: revision ``0026`` is provisional for local
development under JI-PROMPT-2026-12-08-06 Workstream A. The central
migration registry allocates the permanent number in landing order
(0025 is reserved by Track E); at landing, renumber this revision and
rebase ``down_revision`` onto the then-current head, then re-run the
lineage/parity verification. Do not treat ``0026`` as allocated.

What this migration does (SEC-26…33, F-KS-01…07; amendments M1/M2):

1. ``record_seq`` identity column on ``publication_approval_record``
   with a deterministic backfill (``decided_at, recorded_at, id``
   order). Decision ordering becomes ``decided_at`` primary,
   ``recorded_at`` secondary, ``record_seq`` tie-break (D3),
   replacing the arbitrary UUID tie-break.
2. Replacement latest-per-source index matching the new ordering.
3. Synthetic-tenant CHECK (``tenant_key !~ '^__.*__$'``) added
   ``NOT VALID`` and validated only when no historical row violates
   it — historical approval evidence is never deleted or rewritten
   to make the constraint pass (M2). ``NOT VALID`` still enforces
   the check on new writes.
4. ``publication_effective_policy`` view (owner-rights,
   ``security_barrier``): exposes ONLY ``source_key`` and
   ``platform_key`` for sources whose latest decision is
   ``approve``. Synthetic tenants are excluded in the view even if
   an erroneous approval record exists. If the latest
   ``(decided_at, recorded_at)`` group contains conflicting
   decisions (genuinely ambiguous historical ordering), the source
   is excluded — fail closed, never invent an order and never
   reactivate a possibly-revoked source (M2). Ambiguous groups are
   listable via the query documented in the WS-A evidence.
5. Least-privilege ownership: dedicated ``publication_policy_owner``
   NOLOGIN role owns the view, holds SELECT on the base table, and
   is admitted through one explicit RLS SELECT policy. The view is
   revoked from PUBLIC (and anon/authenticated where they exist)
   and granted SELECT to ``search_reader`` only (where that role
   exists). ``search_reader`` keeps its 0022 denial on the base
   table (42501 preserved, F-KS-07). No write access through the
   view (plain SELECT view over a DISTINCT ON subquery is not
   auto-updatable; no INSTEAD OF triggers exist).

``security_barrier`` applicability: set explicitly. The view is the
only object ``search_reader`` can read that touches approval data;
the barrier prevents user-supplied leaky functions in reader queries
from being pushed below the view's WHERE/DISTINCT ON semantics.
Cost is negligible at decision-table scale (one row per human
decision) and is measured in WS-A evidence.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence.

Reversible: downgrade drops the view, RLS policy, role grants and
role, the CHECK, restores the 0022 index, and drops ``record_seq``.
Approval rows themselves are never touched by either direction.
"""
from __future__ import annotations

from alembic import op

revision = "0042_f06_mf1_publication_policy"
down_revision = "0041_scheduler_secret"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    # 1. record_seq: add nullable, deterministic backfill, then identity.
    #    The 0022 append-only trigger blocks UPDATE; disable it only for
    #    the backfill window (owner-only migration operation; the
    #    backfill writes only the new column, never decision evidence),
    #    then re-enable it before any other statement runs.
    "ALTER TABLE public.publication_approval_record "
    "ADD COLUMN record_seq bigint",
    "ALTER TABLE public.publication_approval_record "
    "DISABLE TRIGGER publication_approval_record_no_update_delete",
    """
    UPDATE public.publication_approval_record AS r
    SET record_seq = ordered.seq
    FROM (
        SELECT id,
               row_number() OVER (
                   ORDER BY decided_at, recorded_at, id
               ) AS seq
        FROM public.publication_approval_record
    ) AS ordered
    WHERE ordered.id = r.id
    """,
    "ALTER TABLE public.publication_approval_record "
    "ENABLE TRIGGER publication_approval_record_no_update_delete",
    "ALTER TABLE public.publication_approval_record "
    "ALTER COLUMN record_seq SET NOT NULL",
    "ALTER TABLE public.publication_approval_record "
    "ALTER COLUMN record_seq ADD GENERATED ALWAYS AS IDENTITY",
    # Identity sequence starts at 1; advance it past the backfilled max
    # so new records continue monotonically.
    """
    DO $$
    DECLARE
        max_seq bigint;
    BEGIN
        SELECT COALESCE(max(record_seq), 0) INTO max_seq
        FROM public.publication_approval_record;
        PERFORM setval(
            pg_get_serial_sequence(
                'public.publication_approval_record', 'record_seq'
            ),
            GREATEST(max_seq, 1),
            max_seq > 0
        );
    END $$
    """,
    # 2. Replacement latest-per-source index (new ordering tuple).
    "DROP INDEX IF EXISTS public.publication_approval_record_source_latest",
    """
    CREATE INDEX publication_approval_record_source_latest
        ON public.publication_approval_record
        (source_key, decided_at DESC, recorded_at DESC, record_seq DESC)
    """,
    # 3. Synthetic-tenant CHECK: NOT VALID first; validate only when
    #    no historical row violates it (evidence preserved, M2).
    """
    ALTER TABLE public.publication_approval_record
        ADD CONSTRAINT ck_publication_approval_record_tenant_not_synthetic
        CHECK (tenant_key !~ '^__.*__$') NOT VALID
    """,
    """
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM public.publication_approval_record
            WHERE tenant_key ~ '^__.*__$'
        ) THEN
            ALTER TABLE public.publication_approval_record
                VALIDATE CONSTRAINT
                ck_publication_approval_record_tenant_not_synthetic;
        END IF;
    END $$
    """,
    # 4. Dedicated non-login view owner + base-table SELECT + RLS policy.
    """
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_roles WHERE rolname = 'publication_policy_owner'
        ) THEN
            CREATE ROLE publication_policy_owner NOLOGIN;
        END IF;
    END $$
    """,
    "GRANT SELECT ON TABLE public.publication_approval_record "
    "TO publication_policy_owner",
    """
    CREATE POLICY publication_policy_owner_select
        ON public.publication_approval_record
        FOR SELECT TO publication_policy_owner
        USING (true)
    """,
    # 5. Effective-policy view: derived identifiers only, fail-closed
    #    on ambiguous latest groups and synthetic tenants.
    """
    CREATE VIEW public.publication_effective_policy
    WITH (security_barrier = true) AS
    SELECT latest.source_key, latest.platform_key
    FROM (
        SELECT DISTINCT ON (r.source_key)
            r.source_key, r.platform_key, r.decision,
            r.decided_at, r.recorded_at
        FROM public.publication_approval_record AS r
        WHERE r.tenant_key !~ '^__.*__$'
        ORDER BY r.source_key, r.decided_at DESC,
                 r.recorded_at DESC, r.record_seq DESC
    ) AS latest
    WHERE latest.decision = 'approve'
      AND NOT EXISTS (
          SELECT 1
          FROM public.publication_approval_record AS conflict
          WHERE conflict.source_key = latest.source_key
            AND conflict.decided_at = latest.decided_at
            AND conflict.recorded_at = latest.recorded_at
            AND conflict.decision <> latest.decision
      )
    """,
    "ALTER VIEW public.publication_effective_policy "
    "OWNER TO publication_policy_owner",
    "REVOKE ALL ON TABLE public.publication_effective_policy FROM PUBLIC",
    """
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE ALL ON TABLE public.publication_effective_policy FROM anon;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE public.publication_effective_policy
                FROM authenticated;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            REVOKE ALL ON TABLE public.publication_effective_policy
                FROM service_role;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
            GRANT SELECT ON TABLE public.publication_effective_policy
                TO search_reader;
        END IF;
    END $$
    """,
)

DOWNGRADE_STATEMENTS = (
    "DROP VIEW IF EXISTS public.publication_effective_policy",
    "DROP POLICY IF EXISTS publication_policy_owner_select "
    "ON public.publication_approval_record",
    "REVOKE SELECT ON TABLE public.publication_approval_record "
    "FROM publication_policy_owner",
    """
    DO $$
    BEGIN
        IF EXISTS (
            SELECT 1 FROM pg_roles WHERE rolname = 'publication_policy_owner'
        ) THEN
            BEGIN
                DROP ROLE publication_policy_owner;
            EXCEPTION WHEN dependent_objects_still_exist THEN
                RAISE NOTICE 'publication_policy_owner role retained: dependent objects exist';
            END;
        END IF;
    END $$
    """,
    "ALTER TABLE public.publication_approval_record "
    "DROP CONSTRAINT IF EXISTS "
    "ck_publication_approval_record_tenant_not_synthetic",
    "DROP INDEX IF EXISTS public.publication_approval_record_source_latest",
    """
    CREATE INDEX publication_approval_record_source_latest
        ON public.publication_approval_record
        (source_key, decided_at DESC, recorded_at DESC, id DESC)
    """,
    "ALTER TABLE public.publication_approval_record "
    "DROP COLUMN IF EXISTS record_seq",
)


def upgrade() -> None:
    # One statement per execute: asyncpg prepared statements reject
    # multi-command strings.
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
