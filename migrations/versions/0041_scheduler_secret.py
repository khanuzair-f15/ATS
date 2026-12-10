"""Restricted scheduler-secret storage + signed scheduler requests.

SEC-08 / SEC-36 (JI-PROMPT-2026-12-08-06, amendment M3). Replaces
the database-GUC bearer secret (readable by every role) and the
pg_net bearer header (queued headers may be readable by database
roles) with:

- ``scheduler_secret``: signing secrets readable only by the
  dedicated ``jobindex_scheduler`` role (and the table owner).
  No PUBLIC/anon/authenticated/search_reader access; RLS enabled
  with no policies as Data API defense in depth.
- ``scheduler_nonce``: concurrency-safe replay store (nonce PK).
- ``scheduler_state``: singleton activation flag, seeded DISABLED.
  The application additionally requires its own environment flag,
  so restoring a backup alone cannot activate scheduled requests.
- ``jobindex_scheduler_headers(...)``: SECURITY INVOKER helper that
  builds HMAC-SHA256 signed pg_net headers. The secret never
  appears in headers, URLs or bodies. EXECUTE is revoked from
  PUBLIC and granted only to ``jobindex_scheduler``.

PROVISIONAL NUMBER: 0026 is a local development allocation.
0025 is reserved by Track E; the permanent number is allocated by
the central migration registry in landing order, and this
migration must be renumbered + re-verified if the registry
allocates differently (WS-B post-0024 extension protocol).

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's
existence. Hosted credential creation, rotation and scheduler
activation each need their own explicit approval.

Reversible: downgrade drops the function, tables and role grants
(the role itself is dropped only if it owns nothing else).
"""
from __future__ import annotations

from alembic import op

revision = "0041_scheduler_secret"
down_revision = "0040_f06_mf4_operational_roles"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'jobindex_scheduler') THEN
            CREATE ROLE jobindex_scheduler NOLOGIN;
        END IF;
    END
    $$
    """,
    """
    CREATE TABLE public.scheduler_secret (
        key_id text NOT NULL,
        secret text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        retired_at timestamptz,
        CONSTRAINT pk_scheduler_secret PRIMARY KEY (key_id),
        CONSTRAINT ck_scheduler_secret_key_id_nonempty CHECK (length(key_id) > 0),
        CONSTRAINT ck_scheduler_secret_secret_nonempty CHECK (length(secret) >= 32)
    )
    """,
    """
    CREATE TABLE public.scheduler_nonce (
        nonce text NOT NULL,
        body_sha256 text NOT NULL,
        seen_at timestamptz NOT NULL,
        expires_at timestamptz NOT NULL,
        CONSTRAINT pk_scheduler_nonce PRIMARY KEY (nonce),
        CONSTRAINT ck_scheduler_nonce_nonce_len CHECK (length(nonce) BETWEEN 16 AND 128),
        CONSTRAINT ck_scheduler_nonce_body_hash_len CHECK (length(body_sha256) = 64)
    )
    """,
    "CREATE INDEX ix_scheduler_nonce_expires_at ON public.scheduler_nonce (expires_at)",
    """
    CREATE TABLE public.scheduler_state (
        id integer NOT NULL,
        enabled boolean NOT NULL DEFAULT false,
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT pk_scheduler_state PRIMARY KEY (id),
        CONSTRAINT ck_scheduler_state_singleton CHECK (id = 1)
    )
    """,
    "INSERT INTO public.scheduler_state (id, enabled) VALUES (1, false)",
    # Signing helper. SECURITY INVOKER: callers need SELECT on
    # scheduler_secret themselves, so no privilege escalation path
    # is introduced. Canonical format mirrors
    # jobindex.api.scheduler_auth.canonical_string (v1).
    """
    CREATE FUNCTION public.jobindex_scheduler_headers(
        p_method text,
        p_endpoint text,
        p_body text,
        p_environment text,
        p_key_id text DEFAULT 'primary'
    ) RETURNS jsonb
    LANGUAGE plpgsql
    SECURITY INVOKER
    SET search_path = public, pg_temp
    AS $$
    DECLARE
        v_secret text;
        v_timestamp bigint;
        v_nonce text;
        v_canonical text;
        v_signature text;
    BEGIN
        SELECT secret INTO v_secret
        FROM public.scheduler_secret
        WHERE key_id = p_key_id AND retired_at IS NULL;
        IF v_secret IS NULL THEN
            RAISE EXCEPTION 'scheduler secret not configured';
        END IF;
        v_timestamp := floor(extract(epoch FROM clock_timestamp()))::bigint;
        v_nonce := encode(gen_random_bytes(16), 'hex');
        v_canonical := 'jobindex-scheduler-v1' || E'\\n'
            || p_environment || E'\\n'
            || p_key_id || E'\\n'
            || upper(p_method) || E'\\n'
            || p_endpoint || E'\\n'
            || v_timestamp::text || E'\\n'
            || v_nonce || E'\\n'
            || encode(digest(convert_to(p_body, 'UTF8'), 'sha256'), 'hex');
        v_signature := encode(
            hmac(convert_to(v_canonical, 'UTF8'), convert_to(v_secret, 'UTF8'), 'sha256'),
            'hex'
        );
        RETURN jsonb_build_object(
            'Content-Type', 'application/json',
            'X-JobIndex-Scheduler-Key-Id', p_key_id,
            'X-JobIndex-Scheduler-Timestamp', v_timestamp::text,
            'X-JobIndex-Scheduler-Nonce', v_nonce,
            'X-JobIndex-Scheduler-Signature', v_signature
        );
    END
    $$
    """,
    # Privilege posture: deny by default, then grant the minimum.
    "ALTER TABLE public.scheduler_secret ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.scheduler_nonce ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.scheduler_state ENABLE ROW LEVEL SECURITY",
    "REVOKE ALL ON public.scheduler_secret FROM PUBLIC",
    "REVOKE ALL ON public.scheduler_nonce FROM PUBLIC",
    "REVOKE ALL ON public.scheduler_state FROM PUBLIC",
    """
    DO $$
    DECLARE r text;
    BEGIN
        FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role',
                                 'search_reader', 'search_limiter'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                EXECUTE format('REVOKE ALL ON public.scheduler_secret FROM %I', r);
                EXECUTE format('REVOKE ALL ON public.scheduler_nonce FROM %I', r);
                EXECUTE format('REVOKE ALL ON public.scheduler_state FROM %I', r);
            END IF;
        END LOOP;
    END
    $$
    """,
    "GRANT USAGE ON SCHEMA public TO jobindex_scheduler",
    # pgcrypto helpers the SECURITY INVOKER signing function calls;
    # mf2 revoked PUBLIC EXECUTE, so grant explicitly.
    "GRANT EXECUTE ON FUNCTION public.gen_random_bytes(integer) TO jobindex_scheduler",
    "GRANT EXECUTE ON FUNCTION public.hmac(bytea, bytea, text) TO jobindex_scheduler",
    "GRANT EXECUTE ON FUNCTION public.digest(bytea, text) TO jobindex_scheduler",
    "GRANT SELECT ON public.scheduler_secret TO jobindex_scheduler",
    "GRANT SELECT ON public.scheduler_state TO jobindex_scheduler",
    # RLS is enabled with no default policies; the scheduler role
    # needs explicit SELECT policies or RLS denies its reads.
    "CREATE POLICY scheduler_secret_scheduler_select ON public.scheduler_secret "
    "FOR SELECT TO jobindex_scheduler USING (true)",
    "CREATE POLICY scheduler_state_scheduler_select ON public.scheduler_state "
    "FOR SELECT TO jobindex_scheduler USING (true)",
    "REVOKE ALL ON FUNCTION public.jobindex_scheduler_headers"
    "(text, text, text, text, text) FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION public.jobindex_scheduler_headers"
    "(text, text, text, text, text) TO jobindex_scheduler",
)

DOWNGRADE_STATEMENTS = (
    "DROP FUNCTION IF EXISTS public.jobindex_scheduler_headers(text, text, text, text, text)",
    "DROP TABLE IF EXISTS public.scheduler_nonce",
    "DROP TABLE IF EXISTS public.scheduler_state",
    "DROP TABLE IF EXISTS public.scheduler_secret",
    """
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'jobindex_scheduler') THEN
            BEGIN
                DROP ROLE jobindex_scheduler;
            EXCEPTION WHEN dependent_objects_still_exist THEN
                RAISE NOTICE 'jobindex_scheduler role retained: dependent objects exist';
            END;
        END IF;
    END
    $$
    """,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
