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

Actual benchmark measurements are **pending**. Local PostgreSQL is unavailable on
this Windows development machine (no PostgreSQL, no Docker). The benchmark is
prepared for CI execution; results will be reported once the CI workflow has
run. Per the S4-D acceptance criteria, S4-D is not complete until actual
benchmark measurements are available.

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
