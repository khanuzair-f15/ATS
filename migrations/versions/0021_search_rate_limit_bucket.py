"""Shared search rate-limit bucket table (Phase G hosted activation).

The public search API contract requires rate limiting that holds across
serverless instances; the in-memory limiter cannot provide it. This
migration creates the single fixed-window counter table used by
``PostgresRateLimiter`` (one atomic upsert per request).

Security posture (Supabase Data API defense in depth):
- Row Level Security is enabled with no policies, so the Data API roles
  (``anon``/``authenticated``) can neither read nor write the table even
  if the ``public`` schema is exposed.
- All privileges are revoked from PUBLIC and from the Data API roles
  and ``search_reader`` where those roles exist.
- DML is granted only to the dedicated ``search_limiter`` role when the
  operator has created it (role creation and its password stay outside
  migrations; see HOSTED_DEPLOYMENT_PLAN.md Phase G).

Reversible: downgrade drops the table.
"""
from __future__ import annotations

from alembic import op

revision = "0021_search_rate_limit_bucket"
down_revision = "0020_retire_0018"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE public.search_rate_limit_bucket (
        key text PRIMARY KEY,
        window_start timestamptz NOT NULL,
        count integer NOT NULL CHECK (count >= 0)
    )
    """,
    """
    CREATE INDEX search_rate_limit_bucket_window_idx
        ON public.search_rate_limit_bucket (window_start)
    """,
    "ALTER TABLE public.search_rate_limit_bucket ENABLE ROW LEVEL SECURITY",
    "REVOKE ALL ON TABLE public.search_rate_limit_bucket FROM PUBLIC",
    """
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE ALL ON TABLE public.search_rate_limit_bucket FROM anon;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE public.search_rate_limit_bucket FROM authenticated;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
            REVOKE ALL ON TABLE public.search_rate_limit_bucket FROM search_reader;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_limiter') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE
                ON TABLE public.search_rate_limit_bucket TO search_limiter;
        END IF;
    END $$
    """,
)

DOWNGRADE_SQL = "DROP TABLE IF EXISTS public.search_rate_limit_bucket"


def upgrade() -> None:
    # One statement per execute: asyncpg prepared statements reject
    # multi-command strings.
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)
