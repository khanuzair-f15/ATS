"""Limiter WAL index trim (JI-PROMPT-2026-12-08-01, Decision 1 C7/C8).

Query inventory (integrated, 2026-12-08): every rate_reservation
query in src/ + tests/ is one of
  - PK lookup/update by id (revalidation, finish, expiry);
  - next-slot overlap: state IN ('reserved','dispatched','completed')
    AND dispatch_at > :t AND domain_keys && :keys (revalidation);
  - prune expiry: state = 'reserved' AND expires_at < now
    (served by rate_reservation_live_idx from 0026);
  - prune delete: state IN ('completed','expired','cancelled')
    AND created_at < now - retention (age scan on a table bounded
    by the 600 s retention; no index serves it today either).
No query filters by source_id, so rate_reservation_source_idx (C7)
is dropped. rate_reservation_dispatch_idx becomes partial on the
next-slot query's exact state predicate (C8), shrinking the index
and its insert maintenance; EXPLAIN evidence is in
docs/track-b-evidence-2026-12-08/gate2b-wal-opt/.

Migration numbering: provisional 0028 chained on 0027_enrichment in
this tree; final ids are set at integration reservation (landing
order -02 0025 -> -01 limiter -> enrichment -> this trim).

HOSTED APPLICATION IS NOT AUTHORIZED: disposable-DB tested locally
(PG16 + PG17 up/down/re-up); hosted application needs its own
explicit approval.

Reversible: downgrade restores the 0026 index set.
"""
from __future__ import annotations

from alembic import op

revision = "0030_limiter_wal_opt"
down_revision = "0029_cluster_canonical_fix"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    "DROP INDEX IF EXISTS public.rate_reservation_source_idx",
    "DROP INDEX IF EXISTS public.rate_reservation_dispatch_idx",
    "CREATE INDEX rate_reservation_dispatch_idx ON public.rate_reservation "
    "(dispatch_at) WHERE state IN ('reserved', 'dispatched', 'completed')",
)

DOWNGRADE_STATEMENTS = (
    "DROP INDEX IF EXISTS public.rate_reservation_dispatch_idx",
    "CREATE INDEX rate_reservation_dispatch_idx ON public.rate_reservation (dispatch_at)",
    "CREATE INDEX rate_reservation_source_idx ON public.rate_reservation "
    "(source_id, created_at)",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
