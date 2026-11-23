"""Coordinate bounded strategy invocations using the existing source and platform rows."""

from alembic import op

revision = "0007_strategy_coordination"
down_revision = "0006_greenhouse_ingestion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""ALTER TABLE platform
        ADD COLUMN strategy_token uuid,
        ADD COLUMN strategy_lease_until timestamptz,
        ADD COLUMN strategy_next_at timestamptz,
        ADD COLUMN strategy_cooldown_until timestamptz,
        ADD CONSTRAINT ck_platform_strategy_lease_pair CHECK
            ((strategy_token IS NULL) = (strategy_lease_until IS NULL))""")
    op.execute("""ALTER TABLE source ADD COLUMN strategy_checkpoint bytea,
        ADD COLUMN strategy_status jsonb""")


def downgrade() -> None:
    op.execute("ALTER TABLE source DROP COLUMN strategy_checkpoint, DROP COLUMN strategy_status")
    op.execute("""ALTER TABLE platform DROP COLUMN strategy_token, DROP COLUMN strategy_lease_until,
        DROP COLUMN strategy_next_at, DROP COLUMN strategy_cooldown_until""")
