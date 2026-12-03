# S4 Backend Batch — Final Report (this run only)

**Run:** s4-batch-20261203 · **Window:** 2026-12-03 (5h30m target, 6h hard max)
**Scope honored:** backend only; no commits/pushes/deploys; no hosted writes; no frontend; no permanent architecture adoption.

## Executive summary

Executed the dependency queue Q00→Q12 with builder→verify→review loops. **Verified:** Q00 (environment/DB identity), Q01 (0018 defect containment — all six E-findings confirmed, reproduced on an isolated fixture, production path cleaned), Q02 (test trustworthiness — env-faithful mock, DSN safety guard, disposable regression DB at 0017 with least-privilege grants, 780/780 twice), Q03/Q04 (measured baseline + two exact-equivalence optimizations), Q06 (storage inventory — historical compaction claims falsified), Q07 (write-path review — no unjustified amplification), Q09/Q10 (governance + recovery verified via existing fault-injection suite). **Deferred:** Q08 scale matrix (time). **NOT_APPLICABLE (evidence-based):** Q05 structural eligibility (measured ceiling below target). **NOT ACHIEVED:** relevance p95 <300 ms (SQL-bound exact ranking), 500K-in-400 MiB, 20 ms simulated RTT acceptance.

## New verified results (this run)

| Change | Before | After | Evidence |
|---|---|---|---|
| Newest page 1 @500K, zero workers | 413.9–422.4 ms | **0.076–0.687 ms** | q03_q04_evidence.md (5 samples each side) |
| Deep keyset (100K offset) @500K, zero workers | 980.4–1040.5 ms | **0.113–0.669 ms** | same |
| Relevance page 1 @500K | ~2,370 ms | ~2,370 ms (unchanged) | rank-bound; no regression |
| 0018 experimental path in production | active code path + benchmark import | **removed** (dynamic predicate only) | q01_evidence.md |
| E03 corruption reproduction | unproven suspicion | **confirmed on isolated fixture** | repro_0018_defects.py output |
| Stored-flag vs dynamic drift | unknown | **zero drift both directions** (223,550 = 223,550) | compare_flag_vs_dynamic.py |
| Test isolation (E06) | fixed-settings mock, no DSN guard | env-faithful mock + protected-DSN rejection (verified by an actual block) | q02_evidence.md |
| Benchmark offline tests | 5 failing | **48/48 pass** (column-index remap to current schema) | test run output |
| Storage truth | "941 MiB / 212K@400MiB" claims | **measured 1,810–1,832 MiB @500K; ~105–110K jobs @400 MiB** | q06_storage_evidence.md |

## Failed attempts / rejected hypotheses

1. Blanket FK-join removal from visibility (would regress relevance +600 ms) — rejected; shape switch adopted instead.
2. `SELECT 1` constant-output EXISTS as a blanket hash-preventer — unnecessary once the join-removal equivalence was proven (kept simpler).
3. Covered partial index for subplan build (~100–150 ms best case) — insufficient vs target; not implemented.

## Database writes performed (complete list)

- `s4_q01_0018_defect_fixture`: CREATE + minimal schema + DROP (repro script).
- `s4_q02_regression`: CREATE + Alembic to 0017 + least-privilege grants + test data (rolled back/cleaned by fixtures). Disposable; safe to drop.
- No writes to `jobindex`, `jobindex_benchmark_disposable`, `jobindex_steady_state`, or any hosted target.

## Accepted implementation vs experimental/isolated

- **Accepted (in working tree, tests green):** Q01 containment edits; Q04 visibility shape switch + row-comparison keysets; test-isolation fixes; benchmark test remap.
- **Isolated/preserved, not adopted:** migration 0018 (experimental, applied to 2 DBs — recovery proposal pending approval); no new experimental code was added this run.
- **Proposals only (approval required):** 0018 downgrade on protected/reference DBs; relevance-target menu; representation redesign for 400 MiB @500K.

## Task table

| ID | Disposition | Key evidence |
|---|---|---|
| Q00 | VERIFIED | db_classification.md, CLI auth checks, backup manifest |
| Q01 | VERIFIED | q01_evidence.md (E01–E06 all addressed/reproduced) |
| Q02 | VERIFIED | q02_evidence.md, 780/780 ×2, manifest delta 0 |
| Q03 | VERIFIED | q03_baseline_results.json, q03_zero_worker_plans.json |
| Q04 | VERIFIED | q03_q04_evidence.md |
| Q05 | NOT_APPLICABLE (measured ceiling) | q05_disposition.md |
| Q06 | VERIFIED | q06_storage_evidence.md + JSON |
| Q07 | VERIFIED (capacity conditional) | q07_evidence.md |
| Q08 | DEFERRED_TIME | q09_q10_evidence.md (500K point covered via Q11 run) |
| Q09 | VERIFIED | q09_q10_evidence.md |
| Q10 | VERIFIED | q09_q10_evidence.md |
| Q11 | PARTIAL — regression PASS ×2; workload run executed locally (0 ms RTT); 20 ms simulated RTT NOT MEASURED | REGRESSION_AND_ACCEPTANCE.md, bench_s4_q11_final/ |
| Q12 | COMPLETE as report | S4_BATCH_FINAL_REPORT.md, RESOURCE_SCORECARD.md, OPTIMIZATION_SATURATION_REPORT.md |

## BS / I.11 coverage

All 14 BS areas and I.11 A–J carry explicit dispositions in `S4_BATCH_STATUS.json` (bs_mapping / i11_mapping → per-task evidence files). No ID renumbered or overwritten; new findings documented under their existing E/P identifiers.

## Human decisions required

1. **0018 disposition** on `jobindex` (empty — downgrade cheap) and `jobindex_benchmark_disposable` (data — downgrade rewrites 500K-row table; read-only reference meanwhile). Trigger is proven corrupting on writes (E03).
2. **Relevance target**: exact ranking cannot meet 300 ms at zero workers on this hardware (measured). Menu: precomputed ranks / bounded ranking / alternative rank / newest fallback / larger infrastructure — each with security/correctness tradeoffs. No compromise adopted.
3. **400 MiB @ 500K**: requires ~4.6x representation reduction (major design change) or acceptance of ~105–110K capacity.
4. **20 ms RTT simulation harness** (protocol-level delay injection) if hosted-equivalent local acceptance is required before deployment.

## Marker

`<promise>` NOT EMITTED — the mandatory relevance p95 gate and the 20 ms RTT acceptance did not pass; per START_HERE the promise is withheld even though 10 of 13 queue rows verified green.
