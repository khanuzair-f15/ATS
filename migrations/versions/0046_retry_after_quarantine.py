"""Retry-After quarantine state on rate_domain (B77, PERF-2026-12-10-15).

Uzair Decision 3 (2026-12-10): a shared quota domain must never
resume before a valid upstream Retry-After expires. The B14
86,400 s sanity cap silently truncated valid longer values, so a
domain could resume up to (value - 86,400 s) early. Valid values
beyond the threshold now persist in full as a fail-closed
quarantine: ``cooldown_until`` carries the full upstream expiry
(admission already honours it), ``quarantine_reason`` records why
the domain is quarantined (NULL = ordinary cooldown), and
``quarantine_review_required`` flags values beyond 30 days for
operator review. The quarantine still expires at the upstream
value; nothing releases it early.

HOSTED APPLICATION IS NOT AUTHORIZED: disposable-DB tested
locally; hosted application needs its own explicit approval.

Reversible: downgrade drops both columns (cooldown_until values
persisted under quarantine remain as ordinary cooldowns).
"""
from __future__ import annotations

from alembic import op

revision = "0046_retry_after_quarantine"
down_revision = "0045_c_epoch_suspect_atomicity"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE public.rate_domain ADD COLUMN quarantine_reason text",
    (
        "ALTER TABLE public.rate_domain "
        "ADD COLUMN quarantine_review_required boolean NOT NULL DEFAULT false"
    ),
)

DOWNGRADE_STATEMENTS = (
    "ALTER TABLE public.rate_domain DROP COLUMN quarantine_review_required",
    "ALTER TABLE public.rate_domain DROP COLUMN quarantine_reason",
)


def upgrade() -> None:
    for stmt in UPGRADE_STATEMENTS:
        op.execute(stmt)


def downgrade() -> None:
    for stmt in DOWNGRADE_STATEMENTS:
        op.execute(stmt)
