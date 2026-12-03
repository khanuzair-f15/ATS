"""Transient description processing: add description_hash, remove description columns and search_tsv.

Revision ID: 0016_transient_descriptions
Revises: 0015_dead_column_removal
Create Date: 2026-12-02
"""

from alembic import op

revision = "0016_transient_descriptions"
down_revision = "0015_dead_column_removal"
branch_labels = None
depends_on = None

UPGRADE = [
    # 1. Add description_hash column (nullable, for backfill)
    "ALTER TABLE job ADD COLUMN description_hash bytea",
    
    # 2. Backfill description_hash from existing description_html where not empty
    # Use convert_to with UTF8 to correctly handle Unicode, backslashes, and escape sequences
    "UPDATE job SET description_hash = sha256(convert_to(description_html, 'UTF8')) WHERE description_html != ''",
    
    # 3. Drop search_tsv generated column + its GIN index
    "DROP INDEX IF EXISTS job_search_tsv_gin",
    "ALTER TABLE job DROP COLUMN IF EXISTS search_tsv",
    
    # 4. Drop description columns
    "ALTER TABLE job DROP COLUMN IF EXISTS description_text",
    "ALTER TABLE job DROP COLUMN IF EXISTS description_html",
    
    # 5. Drop raw_payload from job_occurrence
    "ALTER TABLE job_occurrence DROP COLUMN IF EXISTS raw_payload",
]

DOWNGRADE = [
    # Best-effort schema rollback only — data NOT restored.
    "ALTER TABLE job_occurrence ADD COLUMN IF NOT EXISTS raw_payload jsonb",
    "ALTER TABLE job ADD COLUMN IF NOT EXISTS description_html text NOT NULL DEFAULT ''",
    "ALTER TABLE job ADD COLUMN IF NOT EXISTS description_text text NOT NULL DEFAULT ''",
    "ALTER TABLE job ADD COLUMN IF NOT EXISTS search_tsv tsvector "
    "GENERATED ALWAYS AS (to_tsvector('english', "
    "coalesce(title, '') || ' ' || coalesce(company, '') || ' ' || "
    "coalesce(city_raw, '') || ' ' || coalesce(region_raw, '') || ' ' || "
    "coalesce(description_text, ''))) STORED",
    "CREATE INDEX IF NOT EXISTS job_search_tsv_gin ON job USING gin (search_tsv)",
    "ALTER TABLE job DROP COLUMN IF EXISTS description_hash",
]

def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in reversed(DOWNGRADE):
        op.execute(statement)