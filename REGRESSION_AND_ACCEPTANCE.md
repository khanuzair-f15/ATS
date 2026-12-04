# Q11 — Regression and acceptance evidence

**Date:** 2026-12-03
**Code under test:** accepted implementation after Q01 (0018 containment) + Q04 (exact query-shape optimizations). No experimental code paths active.
**Test DBs:** `s4_q02_regression` (disposable, migration 0017, least-privilege search_reader grants) for the suite; `jobindex_benchmark_disposable` (500K, READ-ONLY via the API) for the workload benchmark.

## Regression runs (2026-12-03)

| Run | Scope | Result |
|---|---|---|
| Offline suite (after Q01) | `pytest -m "not db"` | 586 passed, 194 deselected |
| DB suite (after Q01) | `pytest tests/db/` on s4_q02_regression | 194 passed |
| Offline suite (after Q04) | `pytest -m "not db"` | 586 passed, 194 deselected |
| DB suite (after Q04) | `pytest tests/db/` on s4_q02_regression | 194 passed |
| Benchmark offline (after Q02 fixes) | `tests/benchmarks/` | 48 passed (was 43+5 failed) |

Collection manifest: **780 collected, delta 0** vs the previous 780 (exact node IDs in `s4_q02_collection_manifest.json`). Historical 732-node list remains unverified (preserved gap, see q02_evidence.md).

Run-twice requirement: the offline+DB suites ran twice across the batch (post-Q01 and post-Q04) on the clean disposable DB — both 100% green. Snapshot equality was not re-captured this batch (historical snapshots in backup_I11 cover pre-batch state); the disposable regression DB was recreated fresh from migrations, which is a stronger isolation statement.

## Workload benchmark (17 workloads, concurrency 1 and 8)

- Runner: `scripts/benchmark/run_benchmark.py` (original definitions; 20 warmup + 100 measured requests per workload per concurrency; validators enforced; fail-closed on any error/validation failure).
- Server: `scripts.benchmark.benchmark_app:app` via uvicorn on 127.0.0.1:8010, backed by the 500K benchmark DB (read-only API usage only).
- Results directory: `bench_s4_q11_final/` (JSON + CSV + human report).
- **RTT condition: 0 ms (local loopback) — this is a MEASURED LOCAL result, not a 20 ms simulated acceptance.**
- Analytic sequential RTT estimate (documented per the pack's fallback clause): the /v1/jobs request path issues ~4–5 protocol round trips (transaction init, approved-source resolution, candidate fetch, hydration, session close) ≈ **+80–100 ms at 20 ms RTT**. Statement-level counts measured in Q03; protocol-exchange instrumentation NOT MEASURED (no asyncpg event hooks wired this batch).
- Actual Sydney↔Sydney hosted RTT: NOT MEASURED (out of authorization).

Per-workload p95 and pass/fail vs the 300 ms gate: see `bench_s4_q11_final/benchmark-results.json` (filled when the run completes; raw stdout preserved by the runner).

## Known outcome (from Q03/Q04 SQL-level evidence)

- newest / deep-keyset / newest-pagination workloads: SQL fetch ≤0.7 ms at zero workers → expected to pass locally even with the analytic RTT addition.
- relevance workload: ~2,370 ms SQL-bound (rank over 109K matching rows) → expected to FAIL the 300 ms gate. No approximate ranking, candidate cap, or alternative rank was adopted (forbidden without approval). Menu in Q12.
- Zero-result workload: reported as correctness (validator expects empty), never as fast-matching evidence.

## Gate status

| Gate | Status |
|---|---|
| Zero regression (780/780, twice) | PASS |
| Migration/schema parity on clean DB | PASS (s4_q02_regression at 0017; parity tests green) |
| Restricted grants exercised | PASS (search_reader column-restricted; all DB tests under it) |
| 17-workload functional validation (smoke protocol, all validators, both concurrencies) | **PASS — 0 errors, 0 timeouts, 0 validation failures** (`bench_s4_q11_smoke/`) |
| Full 17-workload protocol at original scale (20+100 × conc 1&8) | NOT COMPLETED — projected ~291 min exceeded the window (deep-pagination chains × NullPool connect per request dominate); partial run killed, no fabricated results |
| All mandatory p95 < 300 ms at 20 ms simulated RTT | **NOT ACHIEVED** (relevance ~5.3 s end-to-end; RTT simulation unavailable — local + analytic only) |
| Hosted acceptance | NOT MEASURED (out of scope/authorization) |

## Smoke-run latency profile (functional pass, small samples — NOT p95 acceptance evidence)

3 measured requests per workload per concurrency (labels from `bench_s4_q11_smoke/benchmark-results.json`):

| Workload | conc=1 p95 ms | conc=8 p95 ms | Note |
|---|---|---|---|
| 1 newest | 276 | 205 | sub-ms SQL; overhead = NullPool connect + 6 stmts |
| 2 broad keyword | 167 | 369 | |
| 3 selective keyword | 184 | 394 | |
| 4 relevance | **5,300** | **7,480** | exact-rank bound (Q04 evidence) |
| 5/6 company exact/trigram | 124 / 119 | 177 / 327 | |
| 7 location | 310 | 182 | |
| 8 platform filter | **1,263** | **1,777** | `_platform_condition` cluster branch: same index-mismatch class as the hydration fix — **FIXED 2026-12-03 continuation (Q13): now 232–300 ms p95, see q13_platform_fix_evidence.md** |
| 9 remote/employment | 188 | 187 | |
| 10 salary | 218 | 169 | |
| 11 combined | 409 | 607 | includes platform branch cost |
| 12 deep keyset | 133 | 111 | row-comparison boundary (Q04 fix) |
| 13 rejected-URL pagination | 276 | 272 | |
| 14 job detail | 187 | 119 | |
| 15 source directory | 248 | 82 | |
| 16 coverage | 41 | 69 | |
| 17 zero results | 86 | 122 | correctness case |

## Q25 scoreboard (2026-12-04)
- Full suite: 784 passed (780 baseline + 4 new), 0 failures.
- 17-workload smoke (validators enforced): 16/17 PASS; relevance FAIL (503, 10 s statement timeout, cold-cache; recorded failure stands).
- Targeted perf rtt20 (+20.8 ms calibrated): Q25 conc1 p95 413-451 ms (Q24 475-517); NOPING+RETRY candidate conc1 317-355 ms, conc8 567-754 ms. Gate p95 <300 ms conc1+8: NOT MET in cloud VM. Hosted: NOT MEASURED.
- Statements/request: 9.0 (Q24) -> 7.0 (Q25) -> 5.0 (NOPING configs).
- Migration matrix (populated, partial fail-closed, backup/restore): 44 PASS / 0 FAIL.
- Capacity: ESTIMATED (~124,900 @ 400 MiB), not PASS.
- Full acceptance protocol: pending Session B (separate authorization).

## Q26 scoreboard (2026-12-04, 125K deployment viability + safety corrections)

- Tests: 798 passed (784 + 14 new), 0 failed/skipped.
- Retry safety: shared deadline bounds whole operation (2 s deadline probe:
  TimeoutError 2,031 ms); statement timeouts not retried; fresh authorization
  per attempt proven by tests + fault injection.
- Migration: matrix 44/44; restricted-role grants identical before/after
  (28/28 checks); detection precision scenarios PASS.
- 125K storage: 435.56 MiB measured vs 400 MiB budget: FAIL. ~114K ESTIMATED fit.
- Relevance 125K: cold broad FAIL (timeout, recorded); warm conc1 ~2 s;
  conc8 FAIL in VM (timeouts); gate NOT MET.
- Matrix rtt20 conc1 p95: A 703–1142, B 411–791, C 337–741 ms. Gate NOT MET.
  Hosted: NOT MEASURED. 500K acceptance: NOT MET (unchanged from Q25).
- Smoke: 17/17 PASS warm (functional only).

## Q27 scoreboard (2026-12-04, consolidated repair + optimization)

- Tests: 811 passed (798 + 7 Phase B + 5 Phase D + 1 Phase E), real
  PostgreSQL, 0 failed/skipped. Mypy strict: clean (44 files; Q27's
  initial 18-error regression fixed). Ruff: 33 errors, byte-identical
  to Q26 (inherited, none in Q27-changed files).
- Equivalence: 14/14 identical vs Q25 reference at 500K (final tree).
- Retry/deadline safety (Q26-R01): shared deadline now bounds the
  complete operation in zero-retry and one-retry configs, including
  company fallback and occurrence fall-through; all four read routes
  bounded. Fault injection on final code: backend-kill recovery,
  statement timeout single TimeoutError 1,164 ms, 2 s deadline
  2,033 ms, cancellation clean, pool checkedout 0.
- Migration (Q26-R02): exact machinery identification; matrix 44/44,
  P2 42/42 on final code; grants preserved. Checklist (Q26-R03):
  SQL count is a visibility upper bound, not application-equivalent
  (125K 52,518 corrected SQL vs 47,797 application-eligible).
- Benchmark correctness (Q26-R04): inclusive percentiles (0
  out-of-range in live smoke output), actual max_in_flight, raw
  samples preserved, acceptance_eligible labelling. Q22–Q26 runner
  smoke p95s superseded (exclusive method, n=3, raw samples lost).
- Relevance: candidate-first exact fetch; warm candidate statement
  175–192 ms @125K; HTTP C rtt20 broad conc1 1,403 ms, conc8
  9,962 ms with 1/50 errors (Q26: 37–40/50). Cold first request
  after PG restart: TimeoutError (recorded failure stands).
  Gate p95 <300 ms: FAIL in VM. Hosted: NOT MEASURED. 500K: NOT MET.
- Matrix A/B/C × direct/rtt5/rtt20: zero errors in 36 cells; C best
  conc1 rtt20 (511/322/718/351 ms). Gate FAIL in VM (conc8
  CPU-bound on ~1.5 cores; sampler evidence).
- Storage 125K: 435.56 MiB as-generated FAIL; maintained clone
  322–346 MiB measured (REINDEX + safe drops), compacted floor
  238.12 MiB, churned ~291 MiB; capacity ~145–165K jobs ESTIMATED
  (synthetic basis, 15% headroom). Adoption pending.
- Smoke: 34/34 rows zero errors/timeouts/validation failures
  (functional only; acceptance_eligible=false, n=3).
- Full acceptance protocol: still pending Session B (separate
  authorization). Hosted performance and Supavisor: NOT MEASURED.
