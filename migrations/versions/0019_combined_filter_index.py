"""Combined-filter index: (remote_status, employment_type, sort_at DESC, id DESC).

Q14 (2026-12-03): measured at 500K jobs, zero parallel workers, default planner.
The combined-filter workload (q + location + remote + employment_type + salary,
newest sort) walked ~21,740 rows via job_status_sort and evaluated the
keyword/trigram/similarity filters on each; the remote_status + employment_type
equality predicates are folded into this partial index instead, shrinking the
walked set to ~4,280 rows (measured candidate fetch 125 ms -> 0-16 ms, rm=4,280).

Reversible ordinary index addition. Branches from the accepted head 0017 so the
accepted path never passes through the experimental 0018 eligibility-flag
migration (contained per Q01; see q01_evidence.md).
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0019_combined_filter_index"
down_revision = "0017_search_performance_indexes"
branch_labels = "combined_filter_index"
depends_on = None

INDEX_NAME = "job_remote_type_sort"

UPGRADE_SQL = (
    "CREATE INDEX {name} ON job "
    "(remote_status, employment_type, sort_at DESC, id DESC) "
    "WHERE status = 'open' AND is_canonical"
)

DOWNGRADE_SQL = f"DROP INDEX IF EXISTS {INDEX_NAME}"


def upgrade() -> None:
    op.execute(UPGRADE_SQL.format(name=INDEX_NAME))


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)


# Exported for tests that assert the definition shape without a live DB.
INDEX_DEFINITION = UPGRADE_SQL.format(name=INDEX_NAME)
