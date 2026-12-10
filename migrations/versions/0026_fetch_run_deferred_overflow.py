"""fetch_run deferred_overflow counter (E-R02 safeguard 1/6).

Track E Decision-4 Task 5. The E-R02 ratification (Uzair,
2026-12-09) requires metrics that distinguish fetched / admitted /
updated / durably-deferred / overflow-counted postings and coverage
limitations visible in monitoring. The first four persist on
``fetch_run`` (0025 counters + ``jobs_*``); overflow existed only in
ingestion results and the budget-state cumulative block. This adds
the durable per-run ``deferred_overflow`` counter, mirroring the
0025 counters (int NOT NULL DEFAULT 0, non-negative check).

Provisional revision number: central allocation renumbers at
integration (0026 is also Track D's provisional wave-1a coverage
slot); the revision id is unique so the graph stays unambiguous.
"""

from __future__ import annotations

from alembic import op

revision = "0026_fetch_run_deferred_overflow"
down_revision = "0025_storage_retention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE public.fetch_run
            ADD COLUMN deferred_overflow integer NOT NULL DEFAULT 0,
            ADD CONSTRAINT ck_fetch_run_deferred_overflow_nonnegative
                CHECK (deferred_overflow >= 0)
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE public.fetch_run
            DROP CONSTRAINT ck_fetch_run_deferred_overflow_nonnegative,
            DROP COLUMN deferred_overflow
        """
    )
