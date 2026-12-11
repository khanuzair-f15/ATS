"""Codify hosted privilege posture into migration lineage (SEC-06/07/21).

JI-PROMPT-2026-12-08-06 WS-C, migration requirement M-F2 (provisional
revision id; the central migration registry allocates the permanent
number in landing order — 0025 remains Track E's).

Before this migration the least-privilege posture existed only as
operator-applied hosted grants (Phase G G4/G5b) and CI workflow SQL:
column-scoped ``search_reader`` grants, ``search_limiter`` bucket-only
DML, RLS policies, role statement timeouts. A rebuild from migrations
alone silently lost all of it (SEC-06). This migration makes the
posture reproducible from lineage:

- Idempotent creation of ``search_reader`` / ``search_limiter`` as
  NOLOGIN roles when absent. LOGIN/password provisioning stays an
  operator step (hosted roles already exist as LOGIN; CI creates them
  LOGIN before migrations' grants run — the DO block is a no-op then).
- PUBLIC and Data API roles (``anon``/``authenticated``/
  ``service_role``, when they exist) hold nothing: schema/table/
  sequence/function privileges revoked, and Data API default
  privileges revoked so future objects do not re-open Data API
  access (SEC-2026-12-11-01: hosted platforms pre-grant Data API
  roles through default ACLs; revoking only existing objects left
  every post-0039 object granted).
- ``search_reader``: schema USAGE + the exact column-scoped SELECT
  projection (platform/source/job/job_occurrence), statement_timeout
  10s, idle_in_transaction_session_timeout 60s. Base-table denial on
  ``publication_approval_record`` and ``search_rate_limit_bucket``
  preserved (F-KS-07).
- ``search_limiter``: schema USAGE + DML on
  ``search_rate_limit_bucket`` only.
- RLS enabled on platform/source/job/job_occurrence with SELECT
  policies for ``search_reader`` (column grants do the scoping; RLS
  is the second wall). Bucket RLS (0021) gains a limiter policy.
  No FORCE: the table owner (migration/operator role) bypasses RLS;
  operational worker access is granted explicit policies in M-F4.
- Function EXECUTE revoked from PUBLIC and Data API roles on every
  function in schema public (SEC-07: trigger functions and
  ``dispatch_serverless_tasks`` included). Owner execution is
  unaffected; the worker grant lands in M-F4.
- ``job_closure_candidates`` view set ``security_invoker = true``
  (SEC-21) and revoked from PUBLIC.

Reversible: downgrade restores PUBLIC function EXECUTE, drops the
policies added here, disables RLS on the four tables enabled here,
resets the view to invoker=false, and revokes the reader/limiter
grants. Roles are left in place (dropping a role that may hold LOGIN
credentials is an operator decision, not a downgrade step).

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence:
prepared and disposable-DB tested locally; hosted application needs
its own explicit approval.
"""
from __future__ import annotations

from alembic import op

revision = "0039_f06_mf2_privilege_hardening"
down_revision = "0038_wave1a_coverage"
branch_labels = None
depends_on = None

_ROLE_GUARD = """
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
        CREATE ROLE search_reader NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_limiter') THEN
        CREATE ROLE search_limiter NOLOGIN;
    END IF;
END
$$
"""

# Data API roles exist only on Supabase-hosted clusters; revoke where
# present, never fail where absent. service_role is included: the
# application never connects through the Data API, so the hosted
# service key must hold no public-schema privileges either
# (SEC-2026-12-11-01; 0041 already revoked it on scheduler tables).
_DATA_API_REVOKE = """
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM %I', r);
        END IF;
    END LOOP;
END
$$
"""

# Hosted platforms pre-grant Data API roles on future objects through
# pg_default_acl. Revoke those entry-based default grants so objects
# created by later migrations start denied (SEC-2026-12-11-01).
_DATA_API_DEFAULT_PRIVILEGES = """
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                'REVOKE ALL ON TABLES FROM %I', r);
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                'REVOKE ALL ON SEQUENCES FROM %I', r);
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                'REVOKE ALL ON FUNCTIONS FROM %I', r);
        END IF;
    END LOOP;
END
$$
"""

UPGRADE_STATEMENTS = (
    _ROLE_GUARD,
    # --- PUBLIC holds nothing -------------------------------------------
    "REVOKE ALL ON SCHEMA public FROM PUBLIC",
    "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC",
    "REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC",
    "REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC",
    _DATA_API_REVOKE,
    # Future objects created by the migration role must not re-open
    # PUBLIC access (SEC-06 rebuild consistency).
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM PUBLIC",
    # PostgreSQL quirk: REVOKE against the implicit default ACL
    # does not materialize a pg_default_acl row. Granting to the
    # owner first materializes the entry so the entry-based Data
    # API revokes below persist. NOTE (SEC-2026-12-11-01, verified
    # PG16.16/PG17.12): PostgreSQL re-merges the built-in
    # acldefault PUBLIC EXECUTE into every new function's ACL at
    # CREATE FUNCTION time, so no default-privilege statement can
    # strip PUBLIC EXECUTE from future functions. The control is
    # the explicit REVOKE in every function-creating migration,
    # asserted by test_no_public_execute_on_functions.
    # CI-2026-12-12-01: the grant target is the migration executor
    # (the owner), never a literal role name — CI's superuser is
    # `jobindex`, hosted/local executors are `postgres`; CURRENT_USER
    # names the executor in every environment and materializes the
    # identical pg_default_acl entry where the executor is postgres.
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO CURRENT_USER",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC",
    _DATA_API_DEFAULT_PRIVILEGES,
    # --- search_reader: column-scoped search projection ------------------
    "GRANT USAGE ON SCHEMA public TO search_reader",
    "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM search_reader",
    "GRANT SELECT (key, display_name) ON public.platform TO search_reader",
    (
        "GRANT SELECT (id, platform_key, tenant_key, display_name, entry_url, tenant_status) "
        "ON public.source TO search_reader"
    ),
    (
        "GRANT SELECT ("
        "id, title, company, company_normalized, city_raw, region_raw, "
        "country_code, location_raw, remote_status, employment_type, "
        "salary_min, salary_max, salary_currency, salary_period, "
        "salary_is_estimated, posted_at, first_seen_at, sort_at, "
        "origin_source_id, cluster_id, is_canonical, status, "
        "search_tsv_approved"
        ") ON public.job TO search_reader"
    ),
    (
        "GRANT SELECT ("
        "id, job_id, source_id, source_url, apply_urls, "
        "title_as_posted, location_as_posted, first_seen_at, last_seen_at, "
        "is_live"
        ") ON public.job_occurrence TO search_reader"
    ),
    "ALTER ROLE search_reader SET statement_timeout = '10s'",
    "ALTER ROLE search_reader SET idle_in_transaction_session_timeout = '60s'",
    # pg_trgm functions the search projection legitimately executes
    # (fuzzy company matching); the PUBLIC EXECUTE revoke above would
    # otherwise break search with 42501 on similarity_op.
    "GRANT EXECUTE ON FUNCTION public.similarity(text, text) TO search_reader",
    "GRANT EXECUTE ON FUNCTION public.similarity_op(text, text) TO search_reader",
    "GRANT EXECUTE ON FUNCTION public.word_similarity(text, text) TO search_reader",
    "GRANT EXECUTE ON FUNCTION public.strict_word_similarity(text, text) TO search_reader",
    "GRANT EXECUTE ON FUNCTION public.word_similarity_op(text, text) TO search_reader",
    "GRANT EXECUTE ON FUNCTION public.strict_word_similarity_op(text, text) TO search_reader",
    # --- search_limiter: bucket table only -------------------------------
    "GRANT USAGE ON SCHEMA public TO search_limiter",
    "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM search_limiter",
    (
        "GRANT SELECT, INSERT, UPDATE, DELETE "
        "ON public.search_rate_limit_bucket TO search_limiter"
    ),
    # --- RLS second wall --------------------------------------------------
    "ALTER TABLE public.platform ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.source ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.job ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.job_occurrence ENABLE ROW LEVEL SECURITY",
    (
        "CREATE POLICY search_reader_select ON public.platform "
        "FOR SELECT TO search_reader USING (true)"
    ),
    (
        "CREATE POLICY search_reader_select ON public.source "
        "FOR SELECT TO search_reader USING (true)"
    ),
    (
        "CREATE POLICY search_reader_select ON public.job "
        "FOR SELECT TO search_reader USING (true)"
    ),
    (
        "CREATE POLICY search_reader_select ON public.job_occurrence "
        "FOR SELECT TO search_reader USING (true)"
    ),
    (
        "CREATE POLICY search_limiter_bucket ON public.search_rate_limit_bucket "
        "FOR ALL TO search_limiter USING (true) WITH CHECK (true)"
    ),
    # --- closure view: invoker semantics (SEC-21) -------------------------
    "ALTER VIEW public.job_closure_candidates SET (security_invoker = true)",
    "REVOKE ALL ON public.job_closure_candidates FROM PUBLIC",
)

DOWNGRADE_STATEMENTS = (
    "ALTER VIEW public.job_closure_candidates SET (security_invoker = false)",
    "DROP POLICY IF EXISTS search_limiter_bucket ON public.search_rate_limit_bucket",
    "DROP POLICY IF EXISTS search_reader_select ON public.job_occurrence",
    "DROP POLICY IF EXISTS search_reader_select ON public.job",
    "DROP POLICY IF EXISTS search_reader_select ON public.source",
    "DROP POLICY IF EXISTS search_reader_select ON public.platform",
    "ALTER TABLE public.job_occurrence DISABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.job DISABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.source DISABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.platform DISABLE ROW LEVEL SECURITY",
    "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM search_limiter",
    "REVOKE USAGE ON SCHEMA public FROM search_limiter",
    "ALTER ROLE search_reader RESET statement_timeout",
    "ALTER ROLE search_reader RESET idle_in_transaction_session_timeout",
    "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM search_reader",
    "REVOKE USAGE ON SCHEMA public FROM search_reader",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO PUBLIC",
    "GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO PUBLIC",
    "GRANT USAGE ON SCHEMA public TO PUBLIC",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
