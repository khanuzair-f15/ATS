"""Add approved-field full-text search vector and matching GIN index.

Revision ID: 0010_search_approved_vector
Revises: 0009_dispatcher_insert_conflict
Create Date: 2026-11-29

Public search matches only approved fields (title, company, company_normalized,
city_raw, region_raw, country_code, location_raw) and deliberately excludes
employer-authored `description_text`. The existing `search_tsv` column includes
`description_text`, so its GIN index `job_search_tsv_gin` cannot serve the public
search expression (P08). This migration adds a stored generated column
`search_tsv_approved` computed over the approved fields only, plus a matching GIN
index `job_search_tsv_approved_gin`, so the public keyword match and relevance
ranking can use an index-supported tsvector instead of recomputing
`to_tsvector('english', ...)` per candidate (P22).

Search semantics are unchanged: `search_tsv_approved` is byte-identical to
`to_tsvector('english', <approved-field expression>)`, so `@@` matching and
`ts_rank_cd` produce exactly the same rows and ranks as before. The
`search_reader` role must be granted SELECT on `search_tsv_approved` (see
`scripts/benchmark/generate_dataset.py` provision_search_reader).
"""

from __future__ import annotations

from alembic import op

revision: str = "0010_search_approved_vector"
down_revision: str = "0009_dispatcher_insert_conflict"
branch_labels: str | None = None
depends_on: str | None = None

# Approved-field expression must match src/jobindex/db/search.py exactly so the
# stored column and the query remain semantically identical.
_APPROVED_TSV_EXPR: str = (
    "to_tsvector('english', "
    "coalesce(title, '') || ' ' || coalesce(company, '') || ' ' || "
    "coalesce(company_normalized, '') || ' ' || coalesce(city_raw, '') || ' ' || "
    "coalesce(region_raw, '') || ' ' || coalesce(country_code, '') || ' ' || "
    "coalesce(location_raw, ''))"
)

SEARCH_TSV_APPROVED_COLUMN: str = (
    f"ALTER TABLE job ADD COLUMN search_tsv_approved tsvector "
    f"GENERATED ALWAYS AS ({_APPROVED_TSV_EXPR}) STORED"
)

SEARCH_TSV_APPROVED_GIN_INDEX: str = (
    "CREATE INDEX job_search_tsv_approved_gin ON job USING gin (search_tsv_approved)"
)

UPGRADE: list[str] = [
    SEARCH_TSV_APPROVED_COLUMN,
    SEARCH_TSV_APPROVED_GIN_INDEX,
]

DOWNGRADE: list[str] = [
    "DROP INDEX IF EXISTS job_search_tsv_approved_gin",
    "ALTER TABLE job DROP COLUMN IF EXISTS search_tsv_approved",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
