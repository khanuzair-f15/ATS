"""Record S7 C1 coverage as implemented (Phase H, local only).

The platform seed (0002) parses `docs/platforms.md`, so fresh databases
already seed the S7 C1 tranche as `implemented` from the reconciled
inventory. Databases seeded before the Phase H connector wave still
carry `outstanding` rows; this data migration brings them to the same
evidence-based state: each S7 platform has a registered connector with
fixture-backed tests (JI-PROMPT-2026-12-07-01). TESTED/VERIFIED machine
states are not claimed here: they require CI and hosted evidence.

Idempotent. All other platform rows are untouched.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence: it
is prepared and disposable-DB tested locally; applying it to the hosted
Supabase project needs its own explicit approval.

Reversible: downgrade restores the outstanding rows.
"""
from __future__ import annotations

from alembic import op

revision = "0024_s7_coverage"
down_revision = "0023_greenhouse_coverage"
branch_labels = None
depends_on = None

S7_KEYS = (
    "ashby",
    "breezyhr",
    "comeet",
    "leverco",
    "manatal",
    "personio",
    "pinpoint",
    "recruitee",
    "smartrecruiters",
    "workable",
)

_KEYS_SQL = ", ".join(f"'{key}'" for key in S7_KEYS)

UPGRADE_STATEMENTS = (
    f"""
    UPDATE public.platform
    SET coverage_state = 'implemented',
        coverage_reason = 'connector registered with a fixture-backed test '
            || '(see docs/coverage.md)'
    WHERE key IN ({_KEYS_SQL})
    """,
)

DOWNGRADE_STATEMENTS = (
    f"""
    UPDATE public.platform
    SET coverage_state = 'outstanding',
        coverage_reason = 'not started: no connector yet (owner: unassigned)'
    WHERE key IN ({_KEYS_SQL})
    """,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
