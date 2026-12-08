# Addendum — strict-spacing fix verification (2026-12-08)

Fix (milestone B6, worktree ji-2026-12-08-01-limiter): dispatch-only
send margin (mark + min(0.25, max(0.1, 0.1·spacing)) s, DB-row
derived) + post-send anchoring (`_finish` re-stamps
`last_dispatch_at` at send completion). Margin alone still violated
under load 8–12.7 (min 0.7889 s, 2 violations, scenario 1); combined
mechanism: **0 violations in all re-run scenarios** (1: min 1.1999 s
@ load 16.5; 1b: 10.4084 s; 3 SIGSTOP: 1.153 s; 4 wake-up: 1.187 s;
5 claim loss: 3.0825 s; 6 retries: 1.19 s; 7 redirects: 1.1532 s).
Pre-fix results preserved in spacing_results_prefix.json; post-fix in
spacing_results.json. Trade-off recorded: post-send anchoring couples
strict-domain throughput to response time (observed gaps 1.2–1.6 s at
1.0 s nominal) — compliance bought with rate headroom on strict
domains only. Hosted re-measurement still required before
strict-spacing acceptance; no maximum race window claimed (M28).
DB tests 17/17 PG16 post-fix.
