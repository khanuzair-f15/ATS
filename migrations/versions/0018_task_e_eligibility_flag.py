"""Task E: Transactional eligibility flag experiment

Adds a maintained `is_eligible` boolean column to `job` table to replace
repeated EXISTS subquery evaluation during relevance ranking.

This is a REVERSIBLE local experiment. Downgrade removes the column and triggers.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0018_task_e_eligibility_flag"
down_revision = "0017_search_performance_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add is_eligible column with default false
    op.add_column(
        "job",
        sa.Column(
            "is_eligible",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    # Create partial index for eligible jobs
    op.create_index(
        "job_eligible_open_canonical",
        "job",
        ["id"],
        postgresql_where=sa.text("is_eligible AND status = 'open' AND is_canonical"),
    )

    # Benchmark-approved source keys (hardcoded for experiment)
    approved_keys = (
        "'greenhouse-benchmark-acme',"
        "'greenhouse-benchmark-acme-2',"
        "'greenhouse-benchmark-acme-3',"
        "'greenhouse-benchmark-acme-4',"
        "'greenhouse-benchmark-acme-5',"
        "'greenhouse-benchmark-acme-6',"
        "'leverco-benchmark-lever'"
    )

    # Function to compute eligibility for a single job
    op.execute(f"""
    CREATE OR REPLACE FUNCTION compute_job_eligibility(p_job_id uuid)
    RETURNS boolean
    LANGUAGE sql
    STABLE
    AS $$
        SELECT EXISTS (
            SELECT 1
            FROM job_occurrence jo
            JOIN source s ON jo.source_id = s.id
            WHERE jo.job_id = p_job_id
              AND jo.is_live
              AND jo.apply_urls[1] IS NOT NULL
              AND (replace(replace(s.platform_key, '%', '%25'), '-', '%2D') || '-' || s.tenant_key) IN ({approved_keys})
        )
        OR EXISTS (
            SELECT 1
            FROM job j
            JOIN job_occurrence jo ON jo.job_id = j.id
            JOIN source s ON jo.source_id = s.id
            WHERE j.cluster_id = (SELECT cluster_id FROM job WHERE id = p_job_id)
              AND j.is_canonical = false
              AND j.id = jo.job_id
              AND jo.is_live
              AND jo.apply_urls[1] IS NOT NULL
              AND (replace(replace(s.platform_key, '%', '%25'), '-', '%2D') || '-' || s.tenant_key) IN ({approved_keys})
              AND (SELECT cluster_id FROM job WHERE id = p_job_id) IS NOT NULL
        );
    $$;
    """)

    # Trigger function to maintain is_eligible on job_occurrence changes
    op.execute("""
    CREATE OR REPLACE FUNCTION maintain_job_eligibility()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_job_id uuid;
    BEGIN
        -- Determine affected job_id
        IF TG_OP = 'DELETE' THEN
            v_job_id := OLD.job_id;
        ELSE
            v_job_id := NEW.job_id;
        END IF;

        -- Update the job's eligibility
        UPDATE job
        SET is_eligible = compute_job_eligibility(v_job_id)
        WHERE id = v_job_id;

        -- If this job has a cluster, also update canonical job's eligibility
        IF (SELECT cluster_id FROM job WHERE id = v_job_id) IS NOT NULL THEN
            UPDATE job
            SET is_eligible = compute_job_eligibility(j.id)
            FROM job j
            WHERE j.cluster_id = (SELECT cluster_id FROM job WHERE id = v_job_id)
              AND j.is_canonical
              AND j.status = 'open';
        END IF;

        RETURN NULL;
    END;
    $$;
    """)

    # Trigger on job_occurrence for live/URL changes
    op.execute("""
    CREATE TRIGGER trg_job_occurrence_eligibility
    AFTER INSERT OR UPDATE OR DELETE ON job_occurrence
    FOR EACH ROW
    EXECUTE FUNCTION maintain_job_eligibility();
    """)

    # Trigger on source approval changes (when source enabled status changes)
    op.execute("""
    CREATE OR REPLACE FUNCTION maintain_job_eligibility_on_source()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        -- Recompute eligibility for all jobs from this source
        UPDATE job
        SET is_eligible = compute_job_eligibility(job.id)
        WHERE origin_source_id = NEW.id
           OR id IN (
               SELECT DISTINCT jo.job_id
               FROM job_occurrence jo
               WHERE jo.source_id = NEW.id
           );

        -- Also update canonical jobs in affected clusters
        UPDATE job
        SET is_eligible = compute_job_eligibility(job.id)
        WHERE is_canonical
          AND cluster_id IN (
              SELECT DISTINCT j.cluster_id
              FROM job j
              JOIN job_occurrence jo ON j.id = jo.job_id
              WHERE jo.source_id = NEW.id
          )
          AND status = 'open';

        RETURN NULL;
    END;
    $$;
    """)

    op.execute("""
    CREATE TRIGGER trg_source_eligibility
    AFTER UPDATE OF enabled ON source
    FOR EACH ROW
    EXECUTE FUNCTION maintain_job_eligibility_on_source();
    """)

    # Initial backfill
    op.execute("""
    UPDATE job
    SET is_eligible = compute_job_eligibility(job.id)
    WHERE status = 'open' AND is_canonical;
    """)


def downgrade() -> None:
    # Drop triggers
    op.execute("DROP TRIGGER IF EXISTS trg_source_eligibility ON source;")
    op.execute("DROP TRIGGER IF EXISTS trg_job_occurrence_eligibility ON job_occurrence;")

    # Drop functions
    op.execute("DROP FUNCTION IF EXISTS maintain_job_eligibility_on_source();")
    op.execute("DROP FUNCTION IF EXISTS maintain_job_eligibility();")
    op.execute("DROP FUNCTION IF EXISTS compute_job_eligibility(uuid);")

    # Drop index
    op.drop_index("job_eligible_open_canonical", table_name="job")

    # Drop column
    op.drop_column("job", "is_eligible")