"""S4-D repair Stage D: indexes for occurrence hydration and cluster lookups.

The occurrence-hydration query in ``jobindex.db.search.get_occurrences_for_jobs``
looks up every occurrence belonging to a canonical job and to its cluster members.
Before this migration two access paths had no supporting index:

* ``job_occurrence.job_id`` — the only index was ``occurrence_job_live``, a
  *partial* index (``WHERE is_live``). Hydration must also return inactive
  occurrences (the API reports them as inactive links), so the join could not use
  the partial index and fell back to a nested loop whose join filter rejected
  every occurrence row in the table (~1M rows at 50K jobs).
* ``job.cluster_id`` for non-canonical members — ``job_one_canonical_per_cluster``
  is partial on ``is_canonical``, so the cluster-member lookup sequentially scanned
  ``job`` once per target row.

Both indexes are additive: no query semantics, no column, and no constraint change.

Revision ID: 0012_hydration_indexes
Revises: 0011_live_occurrence_counter
"""

from __future__ import annotations

from alembic import op

revision: str = "0012_hydration_indexes"
down_revision: str = "0011_live_occurrence_counter"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Full btree on job_id so hydration can fetch live AND inactive occurrences.
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS job_occurrence_job
        ON job_occurrence (job_id)
        """
    )
    # Non-canonical cluster members by cluster_id (canonical rows are covered by
    # the unique job_one_canonical_per_cluster index).
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS job_cluster_members
        ON job (cluster_id)
        WHERE is_canonical = false AND cluster_id IS NOT NULL
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS job_cluster_members")
    op.execute("DROP INDEX IF EXISTS job_occurrence_job")
