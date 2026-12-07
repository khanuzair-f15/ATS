-- Gate 1A disposable prototype schema (JI-PROMPT-2026-12-08-01, M23/M24).
-- Scratch only: created in disposable databases ji08_gate1a_*; not a repo migration.
-- Pattern reference (read-only): repo migration 0021 PostgresRateLimiter
-- (src/jobindex/api/rate_limit.py) — atomic upsert, fail-closed, NullPool.
-- This prototype differs: reservation semantics (future slots, deadline-aware),
-- multi-domain token buckets, optional slot leasing.

CREATE TABLE IF NOT EXISTS domain_state (
    domain_key     text PRIMARY KEY,
    rate_rps       double precision NOT NULL CHECK (rate_rps > 0),
    burst          integer NOT NULL CHECK (burst >= 1),
    tokens         double precision NOT NULL,
    updated_at     timestamptz NOT NULL,
    generation     bigint NOT NULL DEFAULT 1,
    cooldown_until timestamptz
);

CREATE TABLE IF NOT EXISTS slot_lease (
    lease_id    uuid PRIMARY KEY,
    worker_id   text NOT NULL,
    domain_keys text[] NOT NULL,
    generations jsonb NOT NULL,          -- domain_key -> generation at lease time
    slots       timestamptz[] NOT NULL,  -- common dispatch times (M24)
    created_at  timestamptz NOT NULL,
    expires_at  timestamptz NOT NULL,
    used        integer NOT NULL DEFAULT 0
);
