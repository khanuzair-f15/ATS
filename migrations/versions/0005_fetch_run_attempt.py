"""Keep one auditable fetch run per queue attempt."""

from alembic import op

revision = "0005_fetch_run_attempt"
down_revision = "0004_serverless_execution"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE fetch_run ADD COLUMN attempt integer NOT NULL DEFAULT 1")
    op.execute(
        "ALTER TABLE fetch_run ADD CONSTRAINT ck_fetch_run_positive_attempt CHECK (attempt > 0)"
    )
    op.execute(
        "ALTER TABLE fetch_run ADD CONSTRAINT uq_fetch_run_queue_attempt UNIQUE (queue_id, attempt)"
    )
    op.execute("ALTER TABLE fetch_run DROP CONSTRAINT fetch_run_queue_id_key")


def downgrade() -> None:
    # PostgreSQL refuses this transaction when multiple attempts exist for a task.
    # Never delete or merge attempt history to satisfy the old schema.
    op.execute("ALTER TABLE fetch_run ADD CONSTRAINT fetch_run_queue_id_key UNIQUE (queue_id)")
    op.execute("ALTER TABLE fetch_run DROP CONSTRAINT uq_fetch_run_queue_attempt")
    op.execute("ALTER TABLE fetch_run DROP COLUMN attempt")
