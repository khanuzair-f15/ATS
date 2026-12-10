"""Least-privilege operational roles (D6/M5, SEC-09 local implementation).

JI-PROMPT-2026-12-08-06 WS-C, migration requirement M-F4
(provisional revision id; central registry allocates the permanent
number in landing order — 0025 remains Track E's).

Before this migration every operational path (extraction workers,
ingestion, readiness probe, publication recording) connected as the
database owner via ``JOBINDEX_DATABASE_URL`` (SEC-09). This migration
creates the two runtime roles that replace owner use at runtime:

- ``jobindex_worker`` — extraction/ingestion/recording runtime.
  DML on the operational tables it actually writes (platform,
  source, job, job_cluster, job_occurrence, fetch_run, change_event,
  serverless_task_queue, serverless_execution_log), sequence usage,
  SELECT on the closure view, EXECUTE on
  ``dispatch_serverless_tasks(int)``, and append-only publication
  recording (SELECT + INSERT on ``publication_approval_record``;
  UPDATE/DELETE denied at privilege level as well as by the 0022
  trigger). Explicit RLS policies (FOR ALL) on every RLS-enabled
  table it touches — no BYPASSRLS attribute.
- ``jobindex_readiness`` — readiness probe only. CONNECT + schema
  USAGE + SELECT on ``alembic_version``; no application-table
  access at all.

Roles are created NOLOGIN when absent; LOGIN/password provisioning
and DSN rotation are operator steps (hosted adoption needs its own
approval). ``search_reader`` / ``search_limiter`` are unchanged
(M-F2). Schema migration itself remains an owner operation run by
the operator — the single named exception to "no runtime owner
privileges", because DDL requires ownership; no application runtime
path migrates.

Reversible: downgrade drops the policies and revokes the grants;
roles are left in place (dropping credentialed roles is an operator
decision).

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence.
"""
from __future__ import annotations

from alembic import op

revision = "0040_f06_mf4_operational_roles"
down_revision = "0039_f06_mf2_privilege_hardening"
branch_labels = None
depends_on = None

_WORKER_TABLES = (
    "platform",
    "source",
    "job",
    "job_cluster",
    "job_occurrence",
    "fetch_run",
    "change_event",
    "serverless_task_queue",
    "serverless_execution_log",
)

# Tables with RLS enabled by M-F2/0021/0022 that the worker touches.
_WORKER_RLS_TABLES = (
    "platform",
    "source",
    "job",
    "job_occurrence",
    "publication_approval_record",
)

_ROLE_GUARD = """
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'jobindex_worker') THEN
        CREATE ROLE jobindex_worker NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'jobindex_readiness') THEN
        CREATE ROLE jobindex_readiness NOLOGIN;
    END IF;
END
$$
"""

_CONNECT_GRANT = """
DO $$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO jobindex_worker, jobindex_readiness',
        current_database()
    );
END
$$
"""

UPGRADE_STATEMENTS = (
    _ROLE_GUARD,
    _CONNECT_GRANT,
    "GRANT USAGE ON SCHEMA public TO jobindex_worker, jobindex_readiness",
    *(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON public.{table} TO jobindex_worker"
        for table in _WORKER_TABLES
    ),
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO jobindex_worker",
    # Append-only publication recording: read + insert, never rewrite.
    "GRANT SELECT, INSERT ON public.publication_approval_record TO jobindex_worker",
    # Closure predicate view (security_invoker=true since M-F2: the
    # worker's own table grants carry the read).
    "GRANT SELECT ON public.job_closure_candidates TO jobindex_worker",
    # Scheduled dispatch entry point (SEC-07: PUBLIC execute was
    # revoked in M-F2; the worker is the only runtime caller).
    "GRANT EXECUTE ON FUNCTION public.dispatch_serverless_tasks(int) TO jobindex_worker",
    *(
        f"CREATE POLICY jobindex_worker_all ON public.{table} "
        "FOR ALL TO jobindex_worker USING (true) WITH CHECK (true)"
        for table in _WORKER_RLS_TABLES
    ),
    # Readiness: revision visibility only, no application data.
    "GRANT SELECT ON public.alembic_version TO jobindex_readiness",
)

DOWNGRADE_STATEMENTS = (
    "REVOKE SELECT ON public.alembic_version FROM jobindex_readiness",
    *(
        f"DROP POLICY IF EXISTS jobindex_worker_all ON public.{table}"
        for table in _WORKER_RLS_TABLES
    ),
    "REVOKE EXECUTE ON FUNCTION public.dispatch_serverless_tasks(int) FROM jobindex_worker",
    "REVOKE SELECT ON public.job_closure_candidates FROM jobindex_worker",
    "REVOKE SELECT, INSERT ON public.publication_approval_record FROM jobindex_worker",
    "REVOKE USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public FROM jobindex_worker",
    *(
        f"REVOKE SELECT, INSERT, UPDATE, DELETE ON public.{table} FROM jobindex_worker"
        for table in _WORKER_TABLES
    ),
    "REVOKE USAGE ON SCHEMA public FROM jobindex_worker, jobindex_readiness",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
