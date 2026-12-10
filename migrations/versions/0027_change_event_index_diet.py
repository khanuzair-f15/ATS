"""change_event index diet (E2 lossless optimization, 2026-12-10).

Measured on identical disposable corpora (E2 evidence,
change-event-optimization/): the idempotency unique index costs
98.3 B/event of 317.6 B/event maintained, driven by carrying the
``new_value`` text in every entry. Production emission checks each
content field at most once per (occurrence, run) — one compare per
field per listing — so for non-status fields the narrower key
(occurrence_id, field, fetch_run_id) rejects exactly the duplicates
production can produce. Status transitions are the exception:
open->stale->closed can legitimately emit two status events in one
run, distinguished by new_value, so the status partial index keeps
new_value in its key. The two partial unique indexes together are
production-equivalent to the original constraint and strictly
narrower on disk.

``change_event_run`` (fetch_run_id) has no production reader: no
code path queries change_event by fetch_run_id and no production
path deletes fetch_run rows (FK RESTRICT checks therefore never
scan it); it served only test cleanup and hypothetical run-scoped
debugging. Dropped; run-scoped audit queries remain correct via
sequential scan on a bounded table.

Provisional revision number: central allocation renumbers at
integration; the revision id is unique so the graph stays
unambiguous.
"""

from __future__ import annotations

from alembic import op

revision = "0027_change_event_index_diet"
down_revision = "0026_fetch_run_deferred_overflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE public.change_event
            DROP CONSTRAINT change_event_idempotent
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX change_event_idempotent_content
            ON public.change_event (occurrence_id, field, fetch_run_id)
            WHERE field <> 'status'
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX change_event_idempotent_status
            ON public.change_event (occurrence_id, new_value, fetch_run_id)
            WHERE field = 'status'
        """
    )
    op.execute("DROP INDEX public.change_event_run")


def downgrade() -> None:
    # The partial content index is stricter than the original
    # constraint for non-status rows and equivalent for status rows,
    # so restoring the original constraint cannot fail on data
    # written under the partial indexes.
    op.execute("CREATE INDEX change_event_run ON public.change_event (fetch_run_id)")
    op.execute("DROP INDEX public.change_event_idempotent_status")
    op.execute("DROP INDEX public.change_event_idempotent_content")
    op.execute(
        """
        ALTER TABLE public.change_event
            ADD CONSTRAINT change_event_idempotent
                UNIQUE (occurrence_id, field, new_value, fetch_run_id)
        """
    )
