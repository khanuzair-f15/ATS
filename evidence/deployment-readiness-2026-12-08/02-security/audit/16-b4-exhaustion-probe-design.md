# B4 session-pooler exhaustion — hosted probe design (design only, not run)

**Status of the underlying question:** not measured. G7 measured the
limiter session-pooler peaking at 2 backends against a pool_size of
15 under G7 load (concurrent-8, all 200; total backends 23/60).
Exhaustion behaviour above 15 concurrent limiter calls was not
induced hosted; fail-closed on backend loss is disposable-verified
only (checkpoint §20/§21).

## Why this matters

`PostgresRateLimiter` opens one NullPool connection per search
request against the session pooler (`rate_limit.py:147-150`,
connect timeout 3 s, command timeout 5 s). Under a burst, limiter
connections queue at Supavisor. The security-relevant questions are:
(1) does the limiter fail closed (503) rather than fail open
(unlimited) when the pooler saturates; (2) does saturation of the
limiter path starve the search path (separate transaction-pooler
backends, same database `max_connections` 60); (3) at what
concurrency does latency degrade beyond the search deadline budget.

## Probe design (requires its own hosted approval; not authorized here)

Preconditions: Preview deployment at the release-candidate SHA;
SSO bypass token created for the probe window only and revoked
after (standing rule, count returns to 0); operator watching
Supabase Reports; abort thresholds agreed in advance.

1. **Baseline:** single-connection limiter proof (60×200, 429 at
   61) re-run to confirm identity conditions hold.
2. **Ramp:** 16 → 32 → 64 concurrent search requests, distinct
   client identities where achievable, 60 s per step. Record per
   step: HTTP status distribution (200/429/503), p50/p95 latency,
   limiter bucket row counts, `pg_stat_activity` snapshots
   (total backends, per-role backends, wait events) before/during/
   after each step (G7 companion shape).
3. **Saturation point:** continue ramping in steps of 16 until
   either 503s appear or total backends reach 45/60 (75% — abort
   threshold). Record the concurrency at first 503 and whether
   429 semantics survive (counted requests never exceed limit×keys
   in any window).
4. **Backend-loss check:** with traffic flowing, terminate the
   limiter's pooler backends (`pg_terminate_backend` on
   search_limiter sessions, operator-run). Expected: 503 with
   `Retry-After`, never 200-unlimited; recovery within one
   window after backends return.
5. **Cross-path interference:** during the saturation step, run
   the search smoke (healthz/readyz/one keyword search) and
   record whether search-path latency stays inside the deadline
   budget.

Pass criteria: no window in which counted requests exceed the
configured limit; saturation produces 503/429 only (fail closed);
search path unaffected beyond its deadline budget; backends drain
to baseline ≤60 s after load stops.

Abort criteria: total backends ≥45/60 sustained, any 200 response
after limiter backend loss, or Preview instability affecting
non-probe traffic.

Evidence bundle: probe script + raw status/latency logs,
`pg_stat_activity` snapshots, bucket counts, bypass-token
creation/revocation records, verdict per criterion with status
words. Until this probe runs, B4 remains: adequate at G7 load
(measured), exhaustion behaviour not measured.
