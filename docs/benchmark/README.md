# docs/benchmark — S4-D Large-Scale Search Performance Verification Documentation

## Purpose

Documents the **S4-D — Large-Scale Search Performance Verification** effort:
dataset generation methodology, the 17 search workloads, the measurement and
acceptance methodology, environment requirements, safety restrictions, results
(pending CI execution), and query-plan findings.

This is documentation only. No production code, no frontend, no app or web
creation, and no changes to the original ATS or S3 worktrees.

## Files

| File | Purpose |
|------|---------|
| `README.md` | This folder index and acceptance summary. |
| `DATASET_METHODOLOGY.md` | How the exactly-500,000-record synthetic dataset is generated (distributions, seed, eligibility counting). |
| `WORKLOADS.md` | Inventory of the 17 required search workloads and what each validates. |
| `MEASUREMENT_METHODOLOGY.md` | Warm-up / measured protocol, latency definitions, rate-limit configuration, acceptance criteria. |

## Related

- `scripts/benchmark/` — benchmark implementation (`generate_dataset.py`, `run_benchmark.py`, `benchmark_app.py`).
- `.github/workflows/s4-search-benchmark.yml` — manually triggered CI workflow (PostgreSQL 16 service container).

## Status

Measured on a local disposable PostgreSQL 16 (`127.0.0.1:55432`) in smoke mode
(1 warm-up + 3 measured, concurrency 1 & 8): **all 17 workloads pass with 0
errors, 0 timeouts and 17/17 validators invoked at 2K, 10K and 50K jobs**.
Smoke mode verifies functionality and scaled request counts; it does not assert
the full-scale 500K p95 target, and the 500K acceptance benchmark has not been
executed (S4-D remains not complete until that CI run).

Key measured results (50K jobs, smoke mode, dedicated API port):

| Area | Before | After |
|---|---|---|
| `/v1/sources` (WL15) p95 | 10.1s, errors at conc 8 | 85ms, 0 errors |
| Selective keyword raw query | 108ms post-scan filter | 4.7ms (GIN BitmapOr) |
| Reconciliation (in transaction, 50K) | 42,044ms, 8.7M buffer hits | 158ms, 107K buffer hits |
| Generator phase `reconciliation` | 64.4s | 0.98s |
| Visibility predicate (50K set compare) | 24.9s wall | 131ms wall, set-equal |

## Dated change history

- 2026-11-28: Created `docs/benchmark/` with this index for S4-D documentation.
- 2026-11-29 (S4-D.12): Phase 1 diagnostic infrastructure repair completed.
  - Added `scripts/benchmark/diagnostic_init.sh` for common sampler/generator/profiler initialization.
  - Fixed `sample_load.sh` to require `DIAGNOSTIC_ROOT` and write to diagnostic artifact directory.
  - Added signal handlers to `generate_dataset.py` for partial evidence preservation on timeout/interrupt.
  - Updated CI workflow: diagnostic runs source `diagnostic_init.sh`; full benchmark only on explicit `workflow_dispatch`; branch pushes are smoke-only; added `shellcheck` and `actionlint` validation.
  - Added regression test for p95 acceptance threshold and workload validator coverage.
  - Master plan and problem register created at `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`.
- 2026-11-29 (S4-D.13): Phase 2 database write performance optimization completed.
  - Added migration `0008_optimize_liveness_triggers.py`: replaced global-scan liveness trigger with indexed validation of affected job IDs; added DELETE coverage; added parent-row locking (SELECT ... FOR UPDATE) to prevent write skew between concurrent transactions; preserved DEFERRABLE INITIALLY DEFERRED semantics.
  - Optimized reconciliation query in `generate_dataset.py`: starts from live occurrences and joins to jobs using partial indexes.
  - Added regression tests for DELETE liveness coverage, batch validation, write-skew concurrency safety (two independent connections), affected-job-only validation, reconciliation EXPLAIN plan, and original-vs-optimized query equivalence.
  - Updated problem register: P01, P03, P12, P40 locally repaired; P40 added.
  - Completed P12 write-skew prevention with migration `0011_parent_live_occurrence_counter.py`: added parent-row `live_occurrence_count` counter maintained atomically under the deferred liveness trigger, so REPEATABLE READ stale-snapshot write skew cannot leave an open job with zero live occurrences; READ COMMITTED, REPEATABLE READ and SERIALIZABLE all preserved; deferred final-state validation and independent-job concurrency preserved.
- 2026-12-01 (Consolidated repair — SQL execution optimization, Stages B–H):
  - Stage B (P40/P53): reconciliation rewritten set-based; root cause of the
    42–64s in-transaction duration identified with an in-transaction
    `EXPLAIN (ANALYZE, BUFFERS)` capture (stale statistics → BitmapAnd over a
    mis-estimated ~42k-row bitmap, 8.7M buffer hits). Fixed with an
    in-transaction `ANALYZE` (atomicity preserved, 0011 untouched):
    42,044ms → 158ms.
  - Stage C/D (P07/P09/P11/P41/P42/P43/P44/P45): visibility split into two
    EXISTS branches; direct uuid-array approval comparisons; hydration resolved
    once per request via `member_map`; migrations `0012_hydration_indexes`.
  - Stage E (P23/P24/P30/P32): migration `0014_keyword_trgm_indexes` indexes the
    raw keyword trigram branches; selective keyword 108ms → 4.7ms.
  - Stage F (P46): migration `0013_source_directory_indexes` + LATERAL bounded
    window + nested visibility EXISTS + exact fallback; `/v1/sources`
    10.1s → 85ms p95, 0 errors.
  - Duplicate occurrence hydration removed (P09): 9 → 7 statements per page.
  - `is_live`/`is_canonical` predicates emit bare boolean columns so partial
    index predicates are provable (the `IS TRUE` form defeated
    `occurrence_source_live_order`, `occurrence_job_live` and `job_sort`).
  - Full regression on a clean disposable DB: 194 DB tests × 2 runs and 586
    offline tests, 0 failures; database snapshot equality before/after both
    runs; Ruff, Mypy (baseline parity) and `git diff --check` clean.
  - Q27 (2026-12-04): Benchmark measurement correctness repaired (Q26-R04): inclusive percentiles always within the observed sample range, actual `max_in_flight` recorded per row, raw samples/statuses preserved, `acceptance_eligible` labelling separates smoke from acceptance measurements. Q22–Q26 runner smoke p95s (exclusive method, n=3) are superseded as functional evidence only. Full-suite regression at Q27: 811 tests passed with real PostgreSQL; acceptance gate (p95 <300 ms, conc1+8, 500K) remains NOT MET in the cloud VM and hosted NOT MEASURED — Session B pending separate authorization.
  - Track E Phase 2 W5 (2026-12-08, JI-PROMPT-2026-12-08-02): the 17 workload
    correctness validators were rerun through the public routes on a frozen
    0025 candidate whose corpus exercises P1 promotion
    (`tests/db/test_w117_promotion_gate.py`); all 17 passed, gating the D2
    +509 visible-jobs result-set change (U-10b). Latency acceptance
    (p95 <300 ms at scale) remains NOT MEASURED — correctness evidence only,
    no S4 dispatch.
