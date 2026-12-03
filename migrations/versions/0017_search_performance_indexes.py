"""Search performance indexes: partial GIN index and improved liveness index.

Revision ID: 0017_search_performance_indexes
Revises: 0016_transient_descriptions
Create Date: 2026-12-02
"""

from alembic import op

revision = "0017_search_performance_indexes"
down_revision = "0016_transient_descriptions"
branch_labels = None
depends_on = None

UPGRADE = [
    # 1. Add partial GIN index for selective relevance ranking queries
    # Only indexes open canonical jobs, reducing size from 28MB to ~7MB
    "CREATE INDEX job_search_open_canonical_gin "
    "ON job USING gin (search_tsv_approved) "
    "WHERE status = 'open' AND is_canonical",
    
    # 2. Improve job_open_liveness index by adding is_canonical to predicate
    # Makes index more selective for visibility queries
    "DROP INDEX IF EXISTS job_open_liveness",
    "CREATE INDEX job_open_liveness "
    "ON job USING btree (id) "
    "WHERE (status = 'open'::job_status) AND is_canonical",
]

DOWNGRADE = [
    # 1. Drop the partial GIN index (added in upgrade)
    "DROP INDEX IF EXISTS job_search_open_canonical_gin",
    
    # 2. Drop the upgraded job_open_liveness index (with is_canonical predicate)
    "DROP INDEX IF EXISTS job_open_liveness",
    
    # 3. Recreate the original job_open_liveness index (without is_canonical predicate)
    "CREATE INDEX job_open_liveness "
    "ON job USING btree (id) "
    "WHERE (status = 'open'::job_status)",
]

def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)