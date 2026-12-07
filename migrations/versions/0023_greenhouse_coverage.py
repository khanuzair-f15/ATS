"""Record Greenhouse coverage as verified (Phase H WS2 D1, local only).

The platform seed (0002) parses `docs/platforms.md`, so fresh databases
already seed Greenhouse as `verified` from the reconciled inventory.
Databases seeded before the reconciliation still carry the Phase-0
`outstanding` row; this data migration brings them to the same
evidence-based state: Greenhouse is implemented (registered connector
with fixture-backed tests), tested (offline suite passing), and
live-verified (complete live runs indexed real jobs from Boulevard and
Figma; see `docs/coverage.md` and the S3 reports it cites).

Idempotent: setting the same values on an already-verified row is a
no-op. All other platform rows are untouched and remain `outstanding`.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence: it
is prepared and disposable-DB tested locally; applying it to the hosted
Supabase project needs its own explicit approval.

Reversible: downgrade restores the Phase-0 outstanding row.
"""
from __future__ import annotations

from alembic import op

revision = "0023_greenhouse_coverage"
down_revision = "0022_publication_approval_record"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    UPDATE public.platform
    SET coverage_state = 'verified',
        coverage_reason = 'live-verified: complete live runs indexed real jobs '
            || '(see docs/coverage.md)'
    WHERE key = 'greenhouse'
    """,
)

DOWNGRADE_STATEMENTS = (
    """
    UPDATE public.platform
    SET coverage_state = 'outstanding',
        coverage_reason = 'not started: no connector yet (owner: unassigned)'
    WHERE key = 'greenhouse'
    """,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
