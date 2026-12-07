"""Append-only publication approval records (Phase H U-16, local only).

Creates ``publication_approval_record``: one immutable row per publication
decision (approve/revoke) for a source, with decider, decision time,
evidence reference, and rationale. ``PublicationPolicy`` instances can be
built from these records (latest decision per source_key wins); building
or wiring such a policy is a separate, later approval.

Why a new table: no existing table can hold these records honestly.
``change_event`` is job-scoped (``job_id`` NOT NULL), ``source.config`` and
the ``tos_note``/``robots_note`` fields are single mutable values with no
history, and ``fetch_run`` audits fetch attempts, not human decisions.

Append-only enforcement: a BEFORE UPDATE OR DELETE trigger raises, so
history cannot be rewritten even by a role with table privileges short of
dropping the trigger.

Security posture (Supabase Data API defense in depth, mirroring 0021):
- Row Level Security is enabled with no policies, so the Data API roles
  (``anon``/``authenticated``) can neither read nor write the table.
- All privileges are revoked from PUBLIC and from the Data API roles and
  ``search_reader`` where those roles exist. If record-backed policy
  loading is later approved for the search path, grant SELECT to the
  reading role in that change, not here.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence: it is
prepared and disposable-DB tested locally; applying it to the hosted
Supabase project needs its own explicit approval.

Reversible: downgrade drops the trigger, its function, and the table.
"""
from __future__ import annotations

from alembic import op

revision = "0022_publication_approval_record"
down_revision = "0021_search_rate_limit_bucket"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE public.publication_approval_record (
        id uuid NOT NULL DEFAULT gen_random_uuid(),
        platform_key text NOT NULL,
        tenant_key text NOT NULL,
        source_key text NOT NULL,
        decision text NOT NULL,
        decided_by text NOT NULL,
        decided_at timestamptz NOT NULL DEFAULT now(),
        evidence_ref text NOT NULL,
        rationale text NOT NULL,
        recorded_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT pk_publication_approval_record PRIMARY KEY (id),
        CONSTRAINT fk_publication_approval_record_platform_key
            FOREIGN KEY (platform_key) REFERENCES public.platform (key)
            ON DELETE RESTRICT,
        CONSTRAINT ck_publication_approval_record_decision_known
            CHECK (decision IN ('approve', 'revoke')),
        CONSTRAINT ck_publication_approval_record_tenant_key_nonempty
            CHECK (btrim(tenant_key) <> ''),
        CONSTRAINT ck_publication_approval_record_source_key_nonempty
            CHECK (btrim(source_key) <> ''),
        CONSTRAINT ck_publication_approval_record_decided_by_nonempty
            CHECK (btrim(decided_by) <> ''),
        CONSTRAINT ck_publication_approval_record_evidence_ref_nonempty
            CHECK (btrim(evidence_ref) <> ''),
        CONSTRAINT ck_publication_approval_record_rationale_nonempty
            CHECK (btrim(rationale) <> '')
    )
    """,
    """
    CREATE INDEX publication_approval_record_source_latest
        ON public.publication_approval_record
        (source_key, decided_at DESC, recorded_at DESC, id DESC)
    """,
    """
    CREATE FUNCTION public.publication_approval_record_immutable()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION
            'publication_approval_record is append-only: % is not permitted', TG_OP;
    END
    $$
    """,
    """
    CREATE TRIGGER publication_approval_record_no_update_delete
        BEFORE UPDATE OR DELETE ON public.publication_approval_record
        FOR EACH ROW
        EXECUTE FUNCTION public.publication_approval_record_immutable()
    """,
    "ALTER TABLE public.publication_approval_record ENABLE ROW LEVEL SECURITY",
    "REVOKE ALL ON TABLE public.publication_approval_record FROM PUBLIC",
    """
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE ALL ON TABLE public.publication_approval_record FROM anon;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE public.publication_approval_record FROM authenticated;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
            REVOKE ALL ON TABLE public.publication_approval_record FROM search_reader;
        END IF;
    END $$
    """,
)

DOWNGRADE_STATEMENTS = (
    "DROP TRIGGER IF EXISTS publication_approval_record_no_update_delete "
    "ON public.publication_approval_record",
    "DROP FUNCTION IF EXISTS public.publication_approval_record_immutable()",
    "DROP TABLE IF EXISTS public.publication_approval_record",
)


def upgrade() -> None:
    # One statement per execute: asyncpg prepared statements reject
    # multi-command strings.
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
