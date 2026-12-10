"""Poll-cap anchor: rate_domain.last_poll_at (B60).

Poll caps (personio 900 s, hirebridge/jazzhr-public 86,400 s,
teamtailor 28,800 s) govern how often a listing poll may START.
Pre-B60 the poll floor anchored on next_slot_at, which every
admission re-stamps — so the floor acted as an inter-request
spacing and deferred pagination/detail requests by the full poll
interval. The floor now anchors on last_poll_at, stamped only by
poll-initiation admissions. Backfill preserves any live floor:
poll-capped domains inherit their last next_slot_at as the anchor
(conservative — never loosens an in-flight poll floor).

HOSTED APPLICATION IS NOT AUTHORIZED: disposable-DB tested
locally; hosted application needs its own explicit approval.

Reversible: downgrade drops the column (poll floors revert to the
pre-B60 next_slot_at anchor under the old code).
"""
from __future__ import annotations

from alembic import op

revision = "0035_poll_anchor"
down_revision = "0034_lone_reservation_token"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE public.rate_domain ADD COLUMN last_poll_at timestamptz",
    """
    UPDATE public.rate_domain
    SET last_poll_at = next_slot_at
    WHERE poll_interval_s IS NOT NULL
      AND next_slot_at > '1000-01-01'::timestamptz
    """,
)

DOWNGRADE_STATEMENTS = (
    "ALTER TABLE public.rate_domain DROP COLUMN last_poll_at",
)


def upgrade() -> None:
    for stmt in UPGRADE_STATEMENTS:
        op.execute(stmt)


def downgrade() -> None:
    for stmt in DOWNGRADE_STATEMENTS:
        op.execute(stmt)
