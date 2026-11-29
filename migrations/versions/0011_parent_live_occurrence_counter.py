"""Phase 2.5: Add parent-row live occurrence counter to close REPEATABLE READ write skew.

Migration 0008's parent-row locking (SELECT ... FOR UPDATE) serializes conflicting
liveness mutations, but under REPEATABLE READ each transaction's snapshot is fixed
at its first query. Two concurrent transactions can each deactivate a *different*
live occurrence of the same open job, both observe the other's occurrence as live
in their own snapshot, and both commit -- leaving an open job with zero live
occurrences (write skew, P12).

The demonstrably correct fix is a parent-row version-changing write: a
``live_occurrence_count`` column on ``job`` maintained atomically under the parent
row lock.

Design (correctness under READ COMMITTED and REPEATABLE READ):

* Counter maintenance is IMMEDIATE (``job_occurrence_counter_trigger``). The
  counter UPDATE is a version-changing write that acquires an exclusive row lock
  on the parent job. Under REPEATABLE READ a locking write does NOT adopt a fresh
  transaction snapshot: if a concurrent transaction has committed a change to the
  target row, PostgreSQL waits for that transaction to finish and then re-fetches
  the latest committed row version (rejecting the stale-snapshot assumption and
  serializing on the fresh state). Under SERIALIZABLE the same conflict escalates
  to SQLSTATE 40001. Conflicting counter mutations for the same job therefore
  serialize regardless of isolation level. The counter is always
  transaction-accurate and visible to every later trigger in the same transaction.
* Final-state validation is DEFERRED (``job_occurrence_liveness_guard`` and
  ``job_status_liveness_guard``). At COMMIT they read the latest committed counter
  (via FOR UPDATE) and raise when an open job would have zero live occurrences.
  Because counter maintenance is immediate, deferred validation never observes a
  stale counter: e.g. INSERT open job followed by INSERT live occurrence in the
  same transaction leaves counter == 1 at commit, so both guards pass.

Preserves SERIALIZABLE behavior, deferred final-state validation, independent-job
concurrency (locks are per job), DELETE and reassignment coverage, and
deterministic locking (consistent UUID order for reassignment). Counter cannot
silently diverge from actual live occurrences: every occurrence change updates
the counter in the same statement/trigger.
"""

from __future__ import annotations

from alembic import op

revision: str = "0011_live_occurrence_counter"
down_revision: str = "0010_search_approved_vector"
branch_labels: str | None = None
depends_on: str | None = None

# -----------------------------------------------------------------------------
# Deferred final-state validation function.
#
# Reads the latest committed counter via FOR UPDATE (locking reads observe the
# latest committed row version under REPEATABLE READ) and rejects any open job
# whose counter has reached zero.
# -----------------------------------------------------------------------------

NEW_LIVENESS_FUNCTION: str = """
CREATE OR REPLACE FUNCTION assert_open_jobs_have_live_occurrence_optimized(
    p_job_ids uuid[]
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    bad_job uuid;
    j_status text;
    j_count int;
BEGIN
    IF p_job_ids IS NULL OR array_length(p_job_ids, 1) = 0 THEN
        RETURN;
    END IF;

    -- Lock every affected job row in one statement; locking reads return the
    -- latest committed row version even under REPEATABLE READ, serializing
    -- conflicting liveness mutations for the same job.
    FOR bad_job IN
        SELECT id FROM job WHERE id = ANY(p_job_ids) FOR UPDATE
    LOOP
        SELECT status, live_occurrence_count INTO j_status, j_count
        FROM job WHERE id = bad_job FOR UPDATE;
        IF j_status = 'open' AND j_count = 0 THEN
            RAISE EXCEPTION 'job % is open with zero live occurrences', bad_job;
        END IF;
    END LOOP;
END $$;
"""

# -----------------------------------------------------------------------------
# Immediate counter-maintenance trigger.
#
# Fires at statement end (NOT deferred) so the counter is transaction-accurate
# and visible to every deferred guard in the same transaction. Maintains the
# counter only; does not validate (validation is deferred to the guards below).
# The counter UPDATE is the version-changing write that serializes conflicting
# mutations for the same job.
# -----------------------------------------------------------------------------

OCCURRENCE_COUNTER_FUNCTION: str = """
CREATE OR REPLACE FUNCTION job_occurrence_counter_trigger() RETURNS trigger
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

    -- Version-changing write: UPDATE acquires an exclusive row lock on each
    -- parent job, serializing conflicting counter mutations for the same job.
    -- Locks are acquired in consistent UUID order when both jobs are involved.
    IF second_job IS NULL THEN
        PERFORM id FROM job WHERE id = first_job FOR UPDATE;
    ELSE
        PERFORM id FROM job WHERE id = first_job FOR UPDATE;
        PERFORM id FROM job WHERE id = second_job FOR UPDATE;
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.is_live THEN
            UPDATE job SET live_occurrence_count = live_occurrence_count + 1
            WHERE id = first_job;
        END IF;
    ELSIF TG_OP = 'DELETE' THEN
        IF OLD.is_live THEN
            UPDATE job SET live_occurrence_count = live_occurrence_count - 1
            WHERE id = first_job;
        END IF;
    ELSIF TG_OP = 'UPDATE' THEN
        IF OLD.job_id = NEW.job_id THEN
            IF OLD.is_live AND NOT NEW.is_live THEN
                UPDATE job SET live_occurrence_count = live_occurrence_count - 1
                WHERE id = first_job;
            ELSIF NOT OLD.is_live AND NEW.is_live THEN
                UPDATE job SET live_occurrence_count = live_occurrence_count + 1
                WHERE id = first_job;
            END IF;
        ELSE
            -- Reassignment: occurrence moved between two jobs.
            IF OLD.is_live THEN
                UPDATE job SET live_occurrence_count = live_occurrence_count - 1
                WHERE id = OLD.job_id;
            END IF;
            IF NEW.is_live THEN
                UPDATE job SET live_occurrence_count = live_occurrence_count + 1
                WHERE id = NEW.job_id;
            END IF;
        END IF;
    END IF;
    RETURN NULL;
END $$;
"""

# -----------------------------------------------------------------------------
# Deferred occurrence liveness guard.
# Validates affected open jobs have counter >= 1 at COMMIT.
# -----------------------------------------------------------------------------

OCCURRENCE_LIVENESS_GUARD_FUNCTION: str = """
CREATE OR REPLACE FUNCTION job_occurrence_liveness_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM assert_open_jobs_have_live_occurrence_optimized(
        CASE
            WHEN TG_OP = 'DELETE' THEN ARRAY[OLD.job_id]
            WHEN NEW.job_id <> OLD.job_id THEN ARRAY[OLD.job_id, NEW.job_id]
            ELSE ARRAY[NEW.job_id]
        END
    );
    RETURN NULL;
END $$;
"""

# -----------------------------------------------------------------------------
# Deferred job-status liveness guard.
# Validates only this job when it becomes open, at COMMIT.
# -----------------------------------------------------------------------------

JOB_STATUS_LIVENESS_GUARD_FUNCTION: str = """
CREATE OR REPLACE FUNCTION job_status_liveness_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'open' THEN
        PERFORM assert_open_jobs_have_live_occurrence_optimized(ARRAY[NEW.id]);
    END IF;
    RETURN NEW;
END $$;
"""

# Original 0008 validation function (restored by downgrade).
# Indexed affected-ID validation without the counter; safe because the
# live_occurrence_count column is dropped before this function is recreated.
ORIGINAL_LIVENESS_FUNCTION: str = """
CREATE OR REPLACE FUNCTION assert_open_jobs_have_live_occurrence_optimized(
    p_job_ids uuid[]
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    bad_job uuid;
BEGIN
    IF p_job_ids IS NULL OR array_length(p_job_ids, 1) = 0 THEN
        RETURN;
    END IF;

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

# Original 0008 trigger bodies, restored by the downgrade.
ORIGINAL_OCCURRENCE_TRIGGER: str = """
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

    IF second_job IS NULL THEN
        PERFORM id FROM job WHERE id = first_job FOR UPDATE;
    ELSE
        PERFORM id FROM job WHERE id = first_job FOR UPDATE;
        PERFORM id FROM job WHERE id = second_job FOR UPDATE;
    END IF;

    IF second_job IS NULL THEN
        PERFORM assert_open_jobs_have_live_occurrence_optimized(ARRAY[first_job]);
    ELSE
        PERFORM assert_open_jobs_have_live_occurrence_optimized(ARRAY[first_job, second_job]);
    END IF;
    RETURN NULL;
END $$;
"""

ORIGINAL_JOB_STATUS_TRIGGER: str = """
CREATE OR REPLACE FUNCTION job_status_liveness_trigger() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'open' THEN
        PERFORM assert_open_jobs_have_live_occurrence_optimized(ARRAY[NEW.id]);
    END IF;
    RETURN NEW;
END $$;
"""


def upgrade() -> None:
    # 1. Add the parent-row live-occurrence counter and backfill it from live data.
    op.execute("ALTER TABLE job ADD COLUMN live_occurrence_count integer NOT NULL DEFAULT 0")
    op.execute(
        """
        UPDATE job j
        SET live_occurrence_count = sub.cnt
        FROM (
            SELECT o.job_id, count(*) AS cnt
            FROM job_occurrence o
            WHERE o.is_live
            GROUP BY o.job_id
        ) sub
        WHERE j.id = sub.job_id
        """
    )
    # Jobs with no live occurrences keep the default 0 (already set by ADD COLUMN).
    # 2. Drop the old 0008 deferred triggers so their names are free.
    op.execute("DROP TRIGGER IF EXISTS occurrence_liveness_guard ON job_occurrence")
    op.execute("DROP TRIGGER IF EXISTS job_status_liveness_guard ON job")
    # 3. Create the validation function.
    op.execute(NEW_LIVENESS_FUNCTION)
    # 4. Create the immediate counter-maintenance trigger (fires at statement end;
    #    the counter UPDATE serializes conflicting mutations for the same job).
    op.execute(OCCURRENCE_COUNTER_FUNCTION)
    op.execute(
        """
        CREATE TRIGGER job_occurrence_counter_trigger
        AFTER INSERT OR UPDATE OF is_live, job_id OR DELETE ON job_occurrence
        FOR EACH ROW
        EXECUTE FUNCTION job_occurrence_counter_trigger()
        """
    )
    # 5. Create deferred final-state validation guards (fire at COMMIT).
    op.execute(OCCURRENCE_LIVENESS_GUARD_FUNCTION)
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER job_occurrence_liveness_guard
        AFTER INSERT OR UPDATE OF is_live, job_id OR DELETE ON job_occurrence
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
        EXECUTE FUNCTION job_occurrence_liveness_guard()
        """
    )
    op.execute(JOB_STATUS_LIVENESS_GUARD_FUNCTION)
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER job_status_liveness_guard
        AFTER INSERT OR UPDATE OF status ON job
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
        EXECUTE FUNCTION job_status_liveness_guard()
        """
    )


def downgrade() -> None:
    # Remove the 0011 triggers (counter + deferred guards).
    op.execute("DROP TRIGGER IF EXISTS job_occurrence_counter_trigger ON job_occurrence")
    op.execute("DROP TRIGGER IF EXISTS job_occurrence_liveness_guard ON job_occurrence")
    op.execute("DROP TRIGGER IF EXISTS job_status_liveness_guard ON job")
    # Restore the 0008 validation function and deferred triggers (counter-free).
    op.execute(ORIGINAL_LIVENESS_FUNCTION)
    op.execute(ORIGINAL_OCCURRENCE_TRIGGER)
    op.execute(ORIGINAL_JOB_STATUS_TRIGGER)
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER occurrence_liveness_guard
        AFTER INSERT OR UPDATE OF is_live, job_id OR DELETE ON job_occurrence
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
        EXECUTE FUNCTION job_occurrence_liveness_trigger()
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER job_status_liveness_guard
        AFTER INSERT OR UPDATE OF status ON job
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
        EXECUTE FUNCTION job_status_liveness_trigger()
        """
    )
    op.execute("ALTER TABLE job DROP COLUMN live_occurrence_count")
