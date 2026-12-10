"""Record Wave 1a coverage as implemented (JI-PROMPT-2026-12-08-03, local only).

The platform seed (0002) parses `docs/platforms.md`, so fresh databases
already seed the Wave 1a tranche as `implemented` from the reconciled
inventory. Databases seeded before the Wave 1a connector wave still
carry `outstanding` rows; this data migration brings them to the same
evidence-based state: each Wave 1a platform has a registered connector
with fixture-backed tests (JI-PROMPT-2026-12-08-03). TESTED/VERIFIED
machine states are not claimed here: they require CI and hosted
evidence.

NUMBERING: provisional. 0025 is reserved for Track E storage; this
migration is numbered against the actual integrated head at landing
time (cross-track register allocates in landing order). At authoring
time the integrated head is 0024_s7_coverage; integration must
reparent/renumber if Track E/B/F migrations land first.

Idempotent. All other platform rows are untouched.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence: it
is prepared and disposable-DB tested locally; applying it to the hosted
Supabase project needs its own explicit approval.

Reversible: downgrade restores the outstanding rows.
"""

from __future__ import annotations

from alembic import op

revision = "0038_wave1a_coverage"
down_revision = "0037_change_event_index_diet"
branch_labels = None
depends_on = None

WAVE1A_KEYS = (
    "adp",
    "applicantpro",
    "bamboohr",
    "eightfoldai",
    "ejobsitesoftwarecom",
    "gemcom",
    "hibob",
    "hirehive",
    "isolvedhire",
    "jobkit",
    "joincom",
    "polymer",
    "rippling",
    "trakstar",
    "wpjobmanager",
)

_KEYS_SQL = ", ".join(f"'{key}'" for key in WAVE1A_KEYS)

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
