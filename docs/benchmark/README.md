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
