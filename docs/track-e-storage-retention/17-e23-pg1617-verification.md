# E2+E3 — Dedicated PG16 + PG17 verification of Track E frozen Phase 2 state

**Assignment:** E2+E3, JI-PROMPT-2026-12-08-07. **State verified:** frozen `652bc22` via separate worktree `/tmp/e23-verify` (Phase 3 worktree untouched; read-only verification, no code changes).
**Engines:** PG16.16 (harness `pg16-fresh`, 127.0.0.1:55436) and PG17.12 (harness `pg17-fresh`, 127.0.0.1:55437). Both clusters were already running with sibling-track databases/sessions at start (Phase 3 `jobindex_retention_phase3_20261208_*`, Track C `trackc_c3_20261208`); this verification used only fresh `e23_*` databases, dropped after. Explicit revisions only (`0025_storage_retention`, `down_revision="0024_s7_coverage"`); bare `alembic upgrade head` never used. DSN guards respected (loopback, non-protected names). Roles `jobindex`/`search_reader`/`search_limiter` created on both clusters (absent at start) with S1 search grants applied per suite DB.
**Contention conditions (binding label):** shared VM, 1.5 CPU; load average ranged 1.2–16.1 during runs (Phase 3 + sibling tracks concurrent). Heavy legs serialized PG16 → PG17. Per -07 resource rules, contended timing results are **not acceptance**.

## Verdict summary

| Check | PG16.16 | PG17.12 | Verdict |
|---|---|---|---|
| tests/db full suite (302 collected) | 299 passed, 3 failed (1,063s) | 300 passed, 2 failed (620s) | **partial** both — failures classified below; no engine-divergent correctness failure |
| Migration 0025 up/down/re-up | pass (5 tables + version 0025 → 0 tables/0 counters @0024 → 5 tables, 3 retention_state rows @0025) | pass (identical) | **pass** |
| W1–W17 gate file (`test_w117_promotion_gate.py`) | pass (inside suite + retention subset) | pass | **pass** (correctness; latency acceptance remains **not measured**, S4 not dispatched) |
| Retention subset (w117+p2+eviction+rejoin+schema = 55) | 54 passed, 1 failed (`test_s3_06_budget_stop_rule`, timing) | 55 passed incl. s3_06 in subset rerun with cloud_queue (56 run: 55 passed, 1 failed `test_evicts_past_horizon_and_writes_tombstone`, timing) | **partial** — rotating timing flakes under contention |
| Engine divergence (correctness) | — | — | **pass** — no test failed on one engine for a correctness reason while passing the other |

## Failure classification (all failures observed)

1. `test_greenhouse_scale.py::test_1500_posting_parse_and_ingest_bounds` — **fail both engines, timing bound**: ingest 123.0s (PG16 suite), 65.3s/68.6s/68.0s (PG16 reruns), 62.5s (PG17) vs 60s ceiling; parse 2.5–3.2s vs 0.83s quiet reference (2026-12-07). Ingest reference quiet: 8.60s. Consistent ~8× slowdown tracks VM load (8–16 during PG16 leg). **Classification: contention-consistent; quiet-VM rerun required before acceptance or regression claim.** Not measured on an uncontended machine in this assignment.
2. `test_retention_p2.py::test_s3_06_budget_stop_rule` — **flaky, timing-sensitive, both engines**: PG16 suite 4 batches vs 1 expected; PG17 suite 7 batches; isolated fresh-DB reruns: passed once, failed twice with `pruned 0 == 50` (first batch recorded, zero pruned — consistent with a rolled-back/timed-out first batch under load). The budget stop rule's wall-clock semantics make this test load-dependent. **Classification: test flakiness under contention; recommend Phase 4 harden (fake clock injection exists in the API) — not an engine divergence.**
3. `test_cloud_queue.py::test_cross_source_isolation` — **order/state-dependent flake**: failed in PG16 full suite (`claim_batch(batch_size=1)` returned 2), passed on fresh DB in isolation, passed in PG17 full suite and subset. **Classification: suite-context state pollution sensitivity, engine-independent.**
4. `test_retention_eviction.py::test_evicts_past_horizon_and_writes_tombstone` — passed in both full suites; failed once in PG17 subset rerun (`scan_complete` False, EWMA 1,199 ms/row — budget stop under load). **Classification: contention timing flake.**

No other failures. Collection = 302 on both engines, matching Phase 2's measured 302.

## Cleanup and deviations

- All `e23_*` databases dropped on both clusters (verified count 0).
- **Deviation:** harnesses left **running**, not stopped — sibling tracks held live sessions at cleanup (Track C on 55436, Phase 3 on 55437); stopping would disrupt authorized concurrent work. Clusters were already running before this assignment started.
- PG16 server reports 16.16 (harness doc recorded 16.15; point-release drift in the VM image, recorded here).
- Grants SQL extracted from S1 workflow applied per suite DB; one trailing heredoc-marker line errored after all grant statements committed (verified `has_column_privilege`/`has_table_privilege` true) — no effect on results.

## What this does not establish

- Quiet-machine timing acceptance for the greenhouse scale bound or the S-3 budget-stop behavior (**not measured**).
- W1–W17 latency acceptance (**not measured**, unchanged).
- Hosted behavior (**not measured**; disposable clusters only).
- Phase 3 state (in-progress worktree deliberately not verified here).
