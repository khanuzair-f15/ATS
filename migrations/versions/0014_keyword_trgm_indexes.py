"""S4-D repair Stage E: index the keyword-search trigram OR branches.

The keyword condition is

    search_tsv_approved @@ plainto_tsquery(q)
    OR location_raw % q
    OR company % q

PostgreSQL can only use index conditions for a top-level AND; an OR whose
branches are not *all* indexable collapses the whole disjunction into a
post-scan filter. ``job_search_tsv_approved_gin`` covers the FTS branch, but
the two trigram branches compared the RAW columns:

* ``job_location_trgm`` indexes ``coalesce(city_raw,'') || ' ' ||
  coalesce(region_raw,'')`` -- not ``location_raw``.
* ``job_company_trgm`` indexes ``company_normalized`` -- not ``company``.

So at 50K jobs the selective-keyword path ran a 21K-row BitmapAnd heap scan and
filtered (EXPLAIN: "Rows Removed by Filter: 20969", 108ms). Adding GIN trgm
indexes on the two raw columns lets the planner build a BitmapOr of all three
branch index conditions: 108ms -> 4.7ms (23x), buffers 6,444 -> 632. The broad
relevance path (FTS + trigram + ts_rank_cd) drops 116ms -> 79ms.

Semantics are unchanged: the same expressions, only indexed. ``x % y`` uses the
session ``pg_trgm.similarity_threshold`` both before and after this migration;
the 0.6 company-fuzzy and location filters are separate expressions and are not
touched.

Write overhead: two more GIN indexes maintained on every job INSERT/UPDATE of
the indexed columns (measured build cost at 50K rows: ~0.42s combined).

Revision ID: 0014_keyword_trgm_indexes
Revises: 0013_source_directory_indexes
"""

from __future__ import annotations

from alembic import op

revision: str = "0014_keyword_trgm_indexes"
down_revision: str = "0013_source_directory_indexes"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS job_keyword_location_trgm
        ON job USING gin (location_raw gin_trgm_ops)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS job_keyword_company_trgm
        ON job USING gin (company gin_trgm_ops)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS job_keyword_company_trgm")
    op.execute("DROP INDEX IF EXISTS job_keyword_location_trgm")
