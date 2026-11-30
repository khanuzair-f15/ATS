"""S4-D repair Stage F: ordered live-occurrence access path for the source directory.

``list_approved_sources`` must find, for each approved source, the first live
occurrence (in ``first_seen_at, id`` order) whose URLs satisfy the source's
publication policy. Before this migration the query streamed *every* live
occurrence of every approved source — 40,767 rows for the 50K benchmark — and
the correlated visibility ``EXISTS`` was flattened into a nested-loop semi-join
with a materialised inner relation, rejecting 517,645,406 row combinations
(47.8s, endpoint timeout).

The rewritten query reads a bounded window of candidates per source through a
LATERAL join. That requires an index that returns a source's live occurrences in
``first_seen_at, id`` order without a blocking sort:

    job_occurrence (source_id, first_seen_at, id) WHERE is_live

The index is additive: no query semantics, column, or constraint change.
``occurrence_source_stale(source_id, is_live, last_seen_at)`` already covers
source/liveness filtering; this index additionally supplies the ordering the
directory needs.

Revision ID: 0013_source_directory_indexes
Revises: 0012_hydration_indexes
"""

from __future__ import annotations

from alembic import op

revision: str = "0013_source_directory_indexes"
down_revision: str = "0012_hydration_indexes"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS occurrence_source_live_order
        ON job_occurrence (source_id, first_seen_at, id)
        WHERE is_live
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS occurrence_source_live_order")
