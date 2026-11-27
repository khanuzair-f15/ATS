"""Retain the latest raw occurrence and complete per-run ingestion counters."""

from alembic import op

revision = "0006_greenhouse_ingestion"
down_revision = "0005_fetch_run_attempt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE job_occurrence ADD COLUMN raw_payload jsonb")
    op.execute(
        "ALTER TABLE fetch_run ADD COLUMN jobs_unchanged integer NOT NULL DEFAULT 0,"
        " ADD COLUMN jobs_rejected integer NOT NULL DEFAULT 0"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE fetch_run DROP COLUMN jobs_rejected, DROP COLUMN jobs_unchanged")
    op.execute("ALTER TABLE job_occurrence DROP COLUMN raw_payload")
