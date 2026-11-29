"""Phase 2: Optimize deferred liveness triggers and add DELETE coverage.

Revision ID: 0008_optimize_liveness_triggers
Revises: 0007_strategy_coordination
Create Date: 2026-11-29

This migration replaces the global-scan liveness trigger with an efficient
indexed validation that only checks affected job IDs. It also adds DELETE
coverage and prevents write-skew concurrency anomalies via parent-row locking.

Concurrency safety (P12):
The original trigger (assert_open_jobs_have_live_occurrence) executed a full
table scan on every occurrence INSERT/UPDATE and job status change, which is
both slow and vulnerable to write skew: two concurrent transactions can each
deactivate a different live occurrence of the same open job, both observe the
other's occurrence as live at commit time, and both commit — leaving an open
job with zero live occurrences.

The fix: each trigger function acquires a row lock (SELECT ... FOR UPDATE) on
the affected parent job row before validating liveness. This serializes
conflicting liveness mutations for the same job while preserving concurrency
between unrelated jobs. Under READ COMMITTED, acquiring the lock waits for
any prior transaction to commit, then re-reads the row with the committed
state visible — so the second transaction sees the first's changes and
correctly rejects.

Row-level triggers validate each affected job using the optimized function,
which performs an indexed lookup via the job_open_liveness partial index
instead of a full table scan.

The downgrade restores the original trigger definitions exactly.
"""

from __future__ import annotations

from alembic import op

revision: str = "0008_optimize_liveness_triggers"
down_revision: str = "0007_strategy_coordination"
branch_labels: str | None = None
depends_on: str | None = None

# -----------------------------------------------------------------------------
# New efficient liveness validation function
# -----------------------------------------------------------------------------
# Validates only the provided job_ids array. Uses the job_open_liveness
# partial index (WHERE status = 'open') for indexed lookups per job.

NEW_LIVENESS_FUNCTION: str = """
CREATE OR REPLACE FUNCTION assert_open_jobs_have_live_occurrence_optimized(
    p_job_ids uuid[]
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    bad_job uuid;
BEGIN
    IF p_job_ids IS NULL OR array_length(p_job_ids, 1) = 0 THEN
        RETURN;
    END IF;

    -- Check only the affected jobs that are open and have no live occurrences.
    -- The partial index job_open_liveness (WHERE status = 'open') makes this
    -- an indexed lookup per job_id instead of a full table scan.
    SELECT j.id INTO bad_job
    FROM job j
    WHERE j.id = ANY(p_job_ids)
      AND j.status = 'open'
      AND NOT EXISTS (
          SELECT 1 FROM job_occurrence o
          WHERE o.job_id = j.id AND o.is_live
      )
    LIMIT 1;

    IF bad_job IS NOT NULL THEN
        RAISE EXCEPTION 'job % is open with zero live occurrences', bad_job;
    END IF;
END $$;
"""

# -----------------------------------------------------------------------------
# Trigger function for job_occurrence (INSERT, UPDATE, DELETE)
# -----------------------------------------------------------------------------
# Acquires row locks on affected parent job rows (SELECT ... FOR UPDATE) to
# serialize conflicting liveness mutations and prevent write skew. Locks are
# acquired in consistent UUID order when both old and new job IDs are involved
# (occurrence reassignment). Then validates only the affected jobs.

OCCURRENCE_TRIGGER_FUNCTION: str = """
CREATE OR REPLACE FUNCTION job_occurrence_liveness_trigger() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    first_job uuid;
    second_job uuid;
BEGIN
    IF TG_OP = 'DELETE' THEN
        first_job := OLD.job_id;
        second_job := NULL;
    ELSIF TG_OP = 'INSERT' THEN
        first_job := NEW.job_id;
        second_job := NULL;
    ELSIF NEW.job_id <> OLD.job_id THEN
        -- Occurrence reassignment: lock both parent jobs in consistent order.
        IF OLD.job_id < NEW.job_id THEN
            first_job := OLD.job_id;
            second_job := NEW.job_id;
        ELSE
            first_job := NEW.job_id;
            second_job := OLD.job_id;
        END IF;
    ELSE
        first_job := NEW.job_id;
        second_job := NULL;
    END IF;

    -- Serialize conflicting liveness mutations for the same job (P12).
    -- SELECT ... FOR UPDATE waits for concurrent transactions to commit,
    -- then re-reads with committed state visible under READ COMMITTED.
    IF second_job IS NULL THEN
        PERFORM id FROM job WHERE id = first_job FOR UPDATE;
    ELSE
        PERFORM id FROM job WHERE id = first_job FOR UPDATE;
        PERFORM id FROM job WHERE id = second_job FOR UPDATE;
    END IF;

    -- Validate only the affected jobs that are open with zero live occurrences.
    IF second_job IS NULL THEN
        PERFORM assert_open_jobs_have_live_occurrence_optimized(ARRAY[first_job]);
    ELSE
        PERFORM assert_open_jobs_have_live_occurrence_optimized(ARRAY[first_job, second_job]);
    END IF;
    RETURN NULL;
END $$;
"""

# -----------------------------------------------------------------------------
# Trigger function for job status changes
# -----------------------------------------------------------------------------
# Validates only this job if it's becoming open. The transaction already holds
# a row lock on the job from the UPDATE statement, so no additional lock is
# needed here.

JOB_STATUS_TRIGGER_FUNCTION: str = """
CREATE OR REPLACE FUNCTION job_status_liveness_trigger() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    -- Validate only this job if it's becoming open
    IF NEW.status = 'open' THEN
        PERFORM assert_open_jobs_have_live_occurrence_optimized(ARRAY[NEW.id]);
    END IF;
    RETURN NEW;
END $$;
"""

# -----------------------------------------------------------------------------
# UPGRADE statements
# -----------------------------------------------------------------------------
UPGRADE: list[str] = [
    # 1. Create the optimized validation function
    NEW_LIVENESS_FUNCTION,
    # 2. Create row-level trigger function for job_occurrence
    OCCURRENCE_TRIGGER_FUNCTION,
    # 3. Create row-level trigger function for job status
    JOB_STATUS_TRIGGER_FUNCTION,
    # 4. Drop old deferred triggers
    "DROP TRIGGER IF EXISTS occurrence_liveness_guard ON job_occurrence",
    "DROP TRIGGER IF EXISTS job_status_liveness_guard ON job",
    # 5. Drop old function
    "DROP FUNCTION IF EXISTS assert_open_jobs_have_live_occurrence()",
    # 6. Create new DEFERRABLE INITIALLY DEFERRED triggers
    #    Row-level trigger fires at COMMIT time (deferred), validating each
    #    affected job individually via index-supported lookup.
    """
    CREATE CONSTRAINT TRIGGER occurrence_liveness_guard
    AFTER INSERT OR UPDATE OF is_live, job_id OR DELETE ON job_occurrence
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    EXECUTE FUNCTION job_occurrence_liveness_trigger()
    """,
    """
    CREATE CONSTRAINT TRIGGER job_status_liveness_guard
    AFTER INSERT OR UPDATE OF status ON job
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    EXECUTE FUNCTION job_status_liveness_trigger()
    """,
]

# -----------------------------------------------------------------------------
# DOWNGRADE statements (restore original behavior)
# -----------------------------------------------------------------------------
DOWNGRADE: list[str] = [
    # Drop new triggers
    "DROP TRIGGER IF EXISTS occurrence_liveness_guard ON job_occurrence",
    "DROP TRIGGER IF EXISTS job_status_liveness_guard ON job",
    # Drop new functions
    "DROP FUNCTION IF EXISTS job_occurrence_liveness_trigger()",
    "DROP FUNCTION IF EXISTS job_status_liveness_trigger()",
    "DROP FUNCTION IF EXISTS assert_open_jobs_have_live_occurrence_optimized(uuid[])",
    # Restore original function and triggers
    """
    CREATE FUNCTION assert_open_jobs_have_live_occurrence() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE bad uuid;
    BEGIN
      SELECT j.id INTO bad
      FROM job j
      WHERE j.status = 'open'
        AND NOT EXISTS (SELECT 1 FROM job_occurrence o
                        WHERE o.job_id = j.id AND o.is_live)
      LIMIT 1;
      IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'job % is open with zero live occurrences', bad;
      END IF;
      RETURN NULL;
    END $$
    """,
    """
    CREATE CONSTRAINT TRIGGER occurrence_liveness_guard
    AFTER INSERT OR UPDATE OF is_live, job_id ON job_occurrence
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    EXECUTE FUNCTION assert_open_jobs_have_live_occurrence()
    """,
    """
    CREATE CONSTRAINT TRIGGER job_status_liveness_guard
    AFTER INSERT OR UPDATE OF status ON job
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    EXECUTE FUNCTION assert_open_jobs_have_live_occurrence()
    """,
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)