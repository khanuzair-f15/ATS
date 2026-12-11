"""Worker-DSN grant completion + B77 quarantine hardening (SEC-2026-12-11-02).

JI-PROMPT-2026-12-11-02, INT-06 follow-up (post-merge cells §7.1-7.4
of ``docs/track-f-security/int-06-verification-2026-12-11.md``).

``jobindex_worker`` (0040) predates the B limiter, E storage, B
staging, enrichment and dedup-sweep runtime tables, so under a worker
DSN those paths fail closed with 42501 (SEC-2026-12-11-02). This
migration completes the grant surface, least-privilege:

- Worker SELECT/INSERT/UPDATE/DELETE + ``FOR ALL`` RLS policies on
  the twelve operational tables the runtime actually writes:
  ``rate_domain``/``rate_reservation``/``rate_waiter`` (B limiter,
  incl. the B77 quarantine columns added by 0046 — table grants and
  the RLS policy cover the new columns; Data API roles and PUBLIC
  hold nothing on them), ``storage_budget_state``/
  ``storage_admission_reservation``/``job_tombstone``/
  ``retention_state``/``retention_batch_log`` (E storage),
  ``ingest_generation``/``ingest_staged_posting`` (B staging),
  ``job_enrichment``, ``dedup_reconcile_sweep``. No DDL, no
  TRUNCATE/REFERENCES/TRIGGER.
- ``scheduler_nonce``: SELECT/INSERT/DELETE only (``record_nonce``
  inserts, reads back on conflict, prunes expired rows; it never
  updates), with matching per-command policies.
- ``scheduler_state``: SELECT only (``scheduler_state_enabled`` on
  the operational session), matching policy. Activation flips stay
  an operator (owner) action.
- ``skill_approval_record``: SELECT + INSERT for the worker.
  Writer determination: no runtime code path inserts skill approval
  decisions today (``src/jobindex/skills/worker.py`` only reads the
  fold); decisions are operator/coordinator records written through
  the operational session, exactly like ``publication_approval_record``
  (0040). The worker is therefore the writer role; append-only is
  enforced by the 0043 trigger and by withholding UPDATE/DELETE.
  ``recorded_seq`` is GENERATED ALWAYS AS IDENTITY, so inserts need
  no sequence privilege (verified INT-06); the sequence refresh
  below is for serial-default tables, not this one.
- Sequence refresh: USAGE/SELECT on all public sequences for the
  worker (0040 granted the then-existing set; this covers sequences
  created after 0040).
- RLS decision for the seven non-RLS operational tables (R10):
  enable RLS with deny-by-grant worker policies instead of leaving
  deny-by-grant alone — ``change_event``, ``fetch_run``,
  ``job_cluster``, ``serverless_task_queue``,
  ``serverless_execution_log``, ``dedup_reconcile_sweep`` get worker
  ``FOR ALL`` policies matching their existing/new DML grants, and
  ``alembic_version`` gets a readiness SELECT policy matching its
  0040 grant. No FORCE RLS: the owner (operator/migration role)
  bypass remains the single named exception, unchanged. Every other
  role still holds no grant, so behaviour for them is identical
  (42501 before RLS is even consulted); the change only adds the
  second wall.
- ``publication_approval_record`` worker policy narrowed from
  ``FOR ALL`` to SELECT + INSERT policies matching its grants
  (§7.4); effective access is unchanged (grant ∩ policy), the
  policy now states the append-only intent on its own.
- Closing sweeps (SEC-2026-12-11-01/03 controls): Data API roles
  revoked on all tables/sequences/functions (0043-0045 pattern);
  PUBLIC EXECUTE re-revoked on every non-extension application
  function. 0046 and this migration create no functions, so there
  are no new per-function revokes to add; the sweep is the
  belt-and-braces assertion of the SEC-2026-12-11-03 control.
  ``scheduler_secret`` remains denied to the worker, permanently.

Reversible: downgrade restores the exact 0046 posture (policies
dropped, grants revoked, the seven tables' RLS disabled, the
``FOR ALL`` approval policy restored). Roles are left in place.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence:
disposable-DB tested locally; hosted application needs its own
explicit approval.
"""
from __future__ import annotations

from alembic import op

revision = "0047_worker_grant_completion"
down_revision = "0046_retry_after_quarantine"
branch_labels = None
depends_on = None

# Operational tables the worker runtime writes (SEC-2026-12-11-02).
_WORKER_DML_TABLES = (
    "rate_domain",
    "rate_reservation",
    "rate_waiter",
    "storage_budget_state",
    "storage_admission_reservation",
    "job_tombstone",
    "retention_state",
    "retention_batch_log",
    "ingest_generation",
    "ingest_staged_posting",
    "job_enrichment",
    "dedup_reconcile_sweep",
)

# Non-RLS operational tables receiving RLS + worker policy (R10
# decision). dedup_reconcile_sweep is in both lists.
_RLS_ENABLE_WORKER_TABLES = (
    "change_event",
    "fetch_run",
    "job_cluster",
    "serverless_task_queue",
    "serverless_execution_log",
    "dedup_reconcile_sweep",
)

_DATA_API_SWEEP = """
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM %I', r);
        END IF;
    END LOOP;
END $$
"""

# SEC-2026-12-11-03 control: PostgreSQL re-merges acldefault PUBLIC
# EXECUTE into every new function, so the standing control is an
# explicit per-function revoke. 0046/0047 create no functions; this
# re-asserts the revoke on every application function (extension
# functions keep their extension ACL, matching the suite contract).
_PUBLIC_EXECUTE_SWEEP = """
DO $$
DECLARE f record;
BEGIN
    FOR f IN
        SELECT p.oid::regprocedure AS sig
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
          AND NOT EXISTS (SELECT 1 FROM pg_depend d
                          WHERE d.objid = p.oid AND d.deptype = 'e')
    LOOP
        EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC', f.sig);
    END LOOP;
END $$
"""

# Downgrade sequence precision: 0040 granted USAGE/SELECT on the
# sequences existing then; revoke only the post-0040 identity
# sequences this migration's refresh newly covered.
_POST_0040_IDENTITY_COLUMNS = (
    ("storage_admission_reservation", "id"),
    ("retention_batch_log", "id"),
    ("publication_approval_record", "record_seq"),
    ("skill_approval_record", "recorded_seq"),
)

_SEQUENCE_REVOKE = """
DO $$
DECLARE pair text[]; seq text;
BEGIN
    FOREACH pair SLICE 1 IN ARRAY ARRAY[
        ['storage_admission_reservation', 'id'],
        ['retention_batch_log', 'id'],
        ['publication_approval_record', 'record_seq'],
        ['skill_approval_record', 'recorded_seq']
    ] LOOP
        seq := pg_get_serial_sequence('public.' || pair[1], pair[2]);
        IF seq IS NOT NULL THEN
            EXECUTE format('REVOKE USAGE, SELECT ON SEQUENCE %s FROM jobindex_worker', seq);
        END IF;
    END LOOP;
END $$
"""

UPGRADE_STATEMENTS = (
    # --- RLS decision: enable on the seven non-RLS tables -----------
    *(
        f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY"
        for table in _RLS_ENABLE_WORKER_TABLES
    ),
    "ALTER TABLE public.alembic_version ENABLE ROW LEVEL SECURITY",
    *(
        f"CREATE POLICY jobindex_worker_all ON public.{table} "
        "FOR ALL TO jobindex_worker USING (true) WITH CHECK (true)"
        for table in _RLS_ENABLE_WORKER_TABLES
    ),
    "CREATE POLICY jobindex_readiness_select ON public.alembic_version "
    "FOR SELECT TO jobindex_readiness USING (true)",
    # --- SEC-2026-12-11-02: worker DML on B/E/C runtime tables ------
    *(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON public.{table} "
        "TO jobindex_worker"
        for table in _WORKER_DML_TABLES
    ),
    *(
        f"CREATE POLICY jobindex_worker_all ON public.{table} "
        "FOR ALL TO jobindex_worker USING (true) WITH CHECK (true)"
        for table in _WORKER_DML_TABLES
        if table not in _RLS_ENABLE_WORKER_TABLES
    ),
    # B77 quarantine columns ride the rate_domain grant/policy above;
    # re-assert PUBLIC holds nothing on the table explicitly.
    "REVOKE ALL ON public.rate_domain FROM PUBLIC",
    # --- scheduler nonce store + activation flag (operational) ------
    "GRANT SELECT, INSERT, DELETE ON public.scheduler_nonce TO jobindex_worker",
    "CREATE POLICY scheduler_nonce_worker_select ON public.scheduler_nonce "
    "FOR SELECT TO jobindex_worker USING (true)",
    "CREATE POLICY scheduler_nonce_worker_insert ON public.scheduler_nonce "
    "FOR INSERT TO jobindex_worker WITH CHECK (true)",
    "CREATE POLICY scheduler_nonce_worker_delete ON public.scheduler_nonce "
    "FOR DELETE TO jobindex_worker USING (true)",
    "GRANT SELECT ON public.scheduler_state TO jobindex_worker",
    "CREATE POLICY scheduler_state_worker_select ON public.scheduler_state "
    "FOR SELECT TO jobindex_worker USING (true)",
    # --- skill approval writer: worker, append-only ------------------
    "GRANT SELECT, INSERT ON public.skill_approval_record TO jobindex_worker",
    "CREATE POLICY skill_approval_record_worker_select "
    "ON public.skill_approval_record FOR SELECT TO jobindex_worker USING (true)",
    "CREATE POLICY skill_approval_record_worker_insert "
    "ON public.skill_approval_record FOR INSERT TO jobindex_worker WITH CHECK (true)",
    # --- sequence refresh (post-0040 sequences) ----------------------
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO jobindex_worker",
    # --- narrow the publication approval worker policy (§7.4) --------
    "DROP POLICY jobindex_worker_all ON public.publication_approval_record",
    "CREATE POLICY jobindex_worker_select ON public.publication_approval_record "
    "FOR SELECT TO jobindex_worker USING (true)",
    "CREATE POLICY jobindex_worker_insert ON public.publication_approval_record "
    "FOR INSERT TO jobindex_worker WITH CHECK (true)",
    # --- closing sweeps ----------------------------------------------
    _DATA_API_SWEEP,
    _PUBLIC_EXECUTE_SWEEP,
)

DOWNGRADE_STATEMENTS = (
    # Restore the 0046 posture exactly.
    "DROP POLICY jobindex_worker_insert ON public.publication_approval_record",
    "DROP POLICY jobindex_worker_select ON public.publication_approval_record",
    "CREATE POLICY jobindex_worker_all ON public.publication_approval_record "
    "FOR ALL TO jobindex_worker USING (true) WITH CHECK (true)",
    _SEQUENCE_REVOKE,
    "DROP POLICY skill_approval_record_worker_insert ON public.skill_approval_record",
    "DROP POLICY skill_approval_record_worker_select ON public.skill_approval_record",
    "REVOKE SELECT, INSERT ON public.skill_approval_record FROM jobindex_worker",
    "DROP POLICY scheduler_state_worker_select ON public.scheduler_state",
    "REVOKE SELECT ON public.scheduler_state FROM jobindex_worker",
    "DROP POLICY scheduler_nonce_worker_delete ON public.scheduler_nonce",
    "DROP POLICY scheduler_nonce_worker_insert ON public.scheduler_nonce",
    "DROP POLICY scheduler_nonce_worker_select ON public.scheduler_nonce",
    "REVOKE SELECT, INSERT, DELETE ON public.scheduler_nonce FROM jobindex_worker",
    *(
        f"DROP POLICY jobindex_worker_all ON public.{table}"
        for table in _WORKER_DML_TABLES
        if table not in _RLS_ENABLE_WORKER_TABLES
    ),
    *(
        f"REVOKE SELECT, INSERT, UPDATE, DELETE ON public.{table} "
        "FROM jobindex_worker"
        for table in _WORKER_DML_TABLES
    ),
    "DROP POLICY jobindex_readiness_select ON public.alembic_version",
    *(
        f"DROP POLICY jobindex_worker_all ON public.{table}"
        for table in _RLS_ENABLE_WORKER_TABLES
    ),
    "ALTER TABLE public.alembic_version DISABLE ROW LEVEL SECURITY",
    *(
        f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY"
        for table in _RLS_ENABLE_WORKER_TABLES
    ),
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
