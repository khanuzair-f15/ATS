"""Remove 7 dead columns + merge apply_url into apply_urls[1].

Revision ID: 0015_dead_column_removal
Revises: 0014_keyword_trgm_indexes
Create Date: 2026-12-02
"""

from alembic import op

revision = "0015_dead_column_removal"
down_revision = "0014_keyword_trgm_indexes"
branch_labels = None
depends_on = None

UPGRADE = [
    # job: drop 5 dead columns
    "ALTER TABLE job DROP COLUMN salary_raw",
    "ALTER TABLE job DROP COLUMN city_key",
    "ALTER TABLE job DROP COLUMN region_key",
    "ALTER TABLE job DROP COLUMN company_domain",
    "ALTER TABLE job DROP COLUMN apply_host",
    
    # job_occurrence: drop 2 dead columns + drop generated apply_url
    "ALTER TABLE job_occurrence DROP COLUMN salary_raw_as_posted",
    "ALTER TABLE job_occurrence DROP COLUMN raw_payload_ref",
    "ALTER TABLE job_occurrence DROP COLUMN apply_url",
]

DOWNGRADE = [
    # Best-effort schema rollback only — data for dropped columns is NOT restored.
    # Re-add columns as nullable (or with original defaults where applicable).
    "ALTER TABLE job_occurrence ADD COLUMN apply_url text GENERATED ALWAYS AS (apply_urls[1]) STORED",
    "ALTER TABLE job_occurrence ADD COLUMN raw_payload_ref text",
    "ALTER TABLE job_occurrence ADD COLUMN salary_raw_as_posted text",
    "ALTER TABLE job ADD COLUMN apply_host text",
    "ALTER TABLE job ADD COLUMN company_domain text",
    "ALTER TABLE job ADD COLUMN region_key text",
    "ALTER TABLE job ADD COLUMN city_key text",
    "ALTER TABLE job ADD COLUMN salary_raw text",
]

def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in reversed(DOWNGRADE):
        op.execute(statement)