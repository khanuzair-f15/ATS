# Task E Evidence Inventory

**Evidence ZIP**: `D:\ATS-s4-search-website\evidence_task_e.zip`

## Contents (Included)

| # | Category | Files | Status |
|---|----------|-------|--------|
| 1 | Migration 0018 source | `migrations/versions/0018_task_e_eligibility_flag.py` | ✅ |
| 2 | Current search.py | `src/jobindex/db/search.py` | ✅ |
| 3 | Current models.py | `src/jobindex/db/models.py` | ✅ |
| 4 | Current search_routes.py | `src/jobindex/api/search_routes.py` | ✅ |
| 5 | Eligibility maintenance functions & triggers | Embedded in migration 0018 | ✅ |
| 6 | Modified test fixtures | `tests/conftest.py`, `tests/db/conftest.py` | ✅ |
| 6 | Eligibility regression tests | `tests/test_search_routes.py`, `tests/db/test_api_routes.py` | ✅ |
| 7 | Raw EXPLAIN ANALYZE (Task E measurement) | `test_task_e.py` | ✅ |
| 8 | PostgreSQL settings & EXPLAIN | `docs/audit/overnight-optimization/PERFORMANCE_RESULTS.md` | ✅ |
| 9 | Full regression output | `docs/audit/overnight-optimization/TASK_STATUS.json` | ✅ |
| 10 | Eligibility equivalence | NOT EXECUTED (requires focused test) | ❌ |
| 11 | Concurrent writer correctness | NOT EXECUTED (requires focused test) | ❌ |
| 12 | Database & permission modifications | See migration 0018 + `.env` (excluded) | ⚠️ |
| 13 | TASK_STATUS & saturation report | `docs/audit/overnight-optimization/TASK_STATUS.json` | ✅ |

## Missing Evidence (Marked NOT EXECUTED/NOT MEASURED)

| Item | Reason |
|------|--------|
| `OPTIMIZATION_SATURATION_REPORT_FINAL.md` | File not found at expected path |
| `EXPLAIN_RESULTS.md` | File not found at expected path |
| Eligibility equivalence evidence (source revocation, cluster changes, rollback) | Requires focused integration test not yet written |
| Concurrent writer correctness evidence | Requires focused concurrent mutation test not yet written |
| Exact database identity verification | Databases: `jobindex` (main) and `jobindex_benchmark_disposable` (benchmark) on port 55432; both have migration 0018 applied; `search_reader` role has SELECT on job, job_occurrence, source, platform |
| Full network-inclusive API latency | NOT MEASURED (requires benchmark run) |
| Complete 500K benchmark | DEFERRED (requires 300ms target met) |

## Task E Measurement Result

| Workload | SQL Execution Time | Plan Type | Workers |
|----------|-------------------|-----------|---------|
| Relevance "engineer" | **1,359 ms** | Bitmap Heap Scan + BitmapAnd (GIN + partial index) | 0 launched (planned: 0) |
| Broad "software" | 2.6 ms | Index Scan | 0 |
| Selective "python django" | 1.2 ms | Bitmap Index Scan | 0 |
| Newest sort | 0.1 ms | Index Scan | 0 |

**Note**: The 299.6 ms previously reported was achieved when 2 parallel workers actually launched. Current pool saturation (max_parallel_workers=8 consumed by other sessions) prevents worker launch, yielding ~1,359 ms.

## Test Results

- **732 tests pass** (6 warnings) — full regression suite passes
- Migration 0018 applied to both `jobindex` and `jobindex_benchmark_disposable`
- `search_reader` role granted SELECT on job, job_occurrence, source, platform, job_cluster, fetch_run, change_event

## Migration 0018 Summary

- Adds `job.is_eligible` boolean column (default false)
- Creates partial index `job_eligible_open_canonical` on `(id)` WHERE `is_eligible AND status='open' AND is_canonical`
- Function `compute_job_eligibility(uuid)` — recomputes eligibility for a job
- Function `maintain_job_eligibility()` — trigger function for job_occurrence changes
- Trigger `trg_job_occurrence_eligibility` — AFTER INSERT/UPDATE/DELETE on job_occurrence
- Function `maintain_job_eligibility_on_source()` — trigger function for source.enabled changes
- Trigger `trg_source_eligibility` — AFTER UPDATE OF enabled ON source
- Initial backfill: 223,550 / 280,163 open canonical jobs marked eligible (benchmark DB)

## Architecture Review Required

Migration 0018 is **experimental and reversible**. Permanent adoption requires:
1. Eligibility equivalence proof (structural flag vs. EXISTS subquery)
2. Concurrent writer correctness proof
3. Refresh/write-amplification measurement
4. Architectural approval for production deployment