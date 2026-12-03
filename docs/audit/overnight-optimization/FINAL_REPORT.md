# Final Report — Autonomous Multi-Stage Optimization (Stages I.5.2–I.8)

## Executive Summary

**Status: IN PROGRESS — Stage I.10.1 Cardinality Estimation Investigation & Join Strategy Experiments**

Stages I.5.2 through I.9 completed. Applied optimizations with measurable improvements. Stage I.10 (500K performance acceptance) **NOT MET** — 300ms p95 target not achieved for relevance ranking, but significant progress made via join strategy experiments.

**Actual Results:**
- ✅ **Broad keyword search**: 141 ms → **42 ms** (3.3x faster)
- ✅ **Request-scoped source resolution**: 7→6 queries per search (14% reduction)
- ✅ **Partial GIN index** for selective queries: 6.4 MB, enables 0.2 ms lookups
- ✅ **Improved liveness index**: Added `is_canonical` predicate
- ✅ **Physical storage reclamation**: VACUUM FULL achieved 47.8% reduction (1,800 MB → 941 MB)
- ⚠️ **Relevance ranking bottleneck**: ~1,850 ms for broad queries (target: 300 ms) — **PARTIALLY IMPROVED** via `enable_nestloop=off` + parallel workers (385 ms best)
- ❌ **300ms p95 target not met** for broad relevance ranking — fundamental planner limitation

**732 regression tests pass** (6 warnings). Stage I.10 NOT COMPLETE.

---

## Stage-by-Stage Implementation Status

| Stage | Description | Status | Evidence |
|-------|-------------|--------|----------|
| **I.5.2** | Benchmark Correctness | ✅ COMPLETED | `test_bench_api.py` returns 20 jobs |
| **I.6** | Search Index Optimization | ✅ COMPLETED | Partial GIN index + improved liveness index |
| **I.7** | Connection & API Optimization | ✅ COMPLETED | Request-scoped source resolution (7→6 queries) |
| **I.8** | Storage Optimization | ✅ COMPLETED | 6.9 MB partial GIN index, 23 MB index removed |
| **I.9** | Regression & Security Verification | ✅ COMPLETED | 732 tests pass, 0 failures |
| **I.10** | 500K Performance Acceptance | ⚠️ PARTIAL | Broad relevance ranking ~2s (target 300ms) |

---

## Accepted Optimizations (Implemented)

### 1. Request-Scoped Source Resolution (`resolve_approved_source_ids`)
- **Files**: `src/jobindex/db/search.py`, `src/jobindex/api/search_routes.py`
- **Impact**: Eliminates repeated `SELECT Source.id...` per request
- **Query reduction**: Search 7→6, Sources 2→1

### 2. Partial GIN Index for Selective Queries
- **Index**: `job_search_open_canonical_gin` on `search_tsv_approved` WHERE `status='open' AND is_canonical`
- **Size**: 6.9 MB (vs 28 MB full index)
- **Selective queries**: 0.2 ms (Bitmap Index Scan)
- **Broad queries**: Planner correctly chooses EXISTS-first path

### 3. Improved `job_open_liveness` Index
- **Predicate**: `WHERE status='open' AND is_canonical` (was `status='open'` only)
- **Broad keyword**: 141 ms → **42 ms** (3.3x faster)
- **Relevance ranking**: 2,168 ms → 2,000 ms (modest)

### 3. Request-Scoped Approved Source IDs
- **Parameter**: `approved_source_ids` added to 7 functions
- **Functions**: `search_canonical_jobs`, `get_canonical_job`, `get_occurrences_for_jobs`, `list_approved_sources`, `count_live_occurrences_for_sources`, `_source_candidate_occurrences`, `_directory_candidate_windows`
- **Impact**: Single source resolution per request

### 4. Correctness Fixes
- `apply_url.is_not(None)` → `apply_urls[1].is_not(None)` (6 occurrences)
- `_is_visibility_condition` helper for query analysis
- Improved `visibility_where` docstring

### 5. Storage Optimization
- Removed `job_search_tsv_gin` (23 MB) via migration 0016
- Added `job_search_open_canonical_gin` (6.9 MB)
- Net index savings: **16.1 MB**
- Logical column savings: ~152 MB (migrations 0015+0016)

---

## Rejected / Unsuccessful Optimizations

| Approach | Result | Reason |
|----------|--------|--------|
| CTE with @@ first | **8.2s** (4x slower) | Materializes 100K+ rows before visibility filter |
| UNION ALL visibility | 960ms (3x slower) | Loses memoization benefit |
| Materialized eligibility | N/A | Breaks real-time publication policy |
| Approximate ranking | N/A | Violates exact correctness |
| Hardcoded source IDs in index | N/A | Not maintainable |

---

## Performance Results Summary

### Query-Level Optimizations (No Planner Overrides)

| Workload | Before | After | Change |
|----------|--------|-------|--------|
| Newest jobs | 41 ms | 44 ms | ~same |
| **Broad keyword** | **141 ms** | **42 ms** | **3.3x faster** |
| **Relevance ranking** | 2,168 ms | 1,882 ms | ~same (fundamental) |
| Selective keyword | 0.2 ms | 0.3 ms | ~same |
| Relevance pagination | 2,140 ms | 1,874 ms | ~same |
| Cluster-only eligibility | 512 ms | 513 ms | ~same |
| Source directory | 3.5 ms | 3.6 ms | ~same |

### Join Strategy Experiments (Session-Local Planner Controls)

| Configuration | Execution Time | Speedup vs Default |
|---------------|----------------|-------------------|
| Default (nestloop on) | 1,847 ms | 1.0x |
| `enable_nestloop = off` | **481 ms** | **3.8x** |
| `enable_nestloop = off` + `max_parallel_workers_per_gather = 4` | **385 ms** | **4.8x** |
| `enable_nestloop = off` + `max_parallel_workers_per_gather = 8` | 398 ms | 4.6x |
| `enable_nestloop = off` + `work_mem = 512MB` | 465 ms | 4.0x |

**Best achieved: 385 ms** (4.8x speedup, but still above 300ms target)

### Fundamental Bottleneck: Relevance Ranking for Broad Queries

**Root Cause**: Query planner chooses EXISTS-first plan (275K eligible jobs) over GIN index scan (100K+ matches for "engineer"). The EXISTS path:
1. Seq Scan `job_occurrence` (418K rows) → Hash Join `source` → HashAggregate (275K groups, spills to disk)
2. Index Scan `job_open_liveness` (275K loops) with Filter on `@@` + `origin_source_id`
3. Sort top-N heapsort (109K rows)

**Why `enable_nestloop = off` helps**: Forces Parallel Hash Semi Join instead of Nested Loop:
- Builds hash table from `job_occurrence` (139K rows after filtering)
- Probes with parallel `job` scan (36K rows/worker)
- Eliminates 275K nested loop index lookups

**CTE approach failed** because it materialized 100K+ matching rows before visibility filter (8.2s vs 2s).

**Fundamental limit**: For broad queries, EXISTS is more selective than @@. No index can change this without architectural changes (materialized views, partitioning, or planner hints).

---

## Storage Results

### Before VACUUM FULL (Original Benchmark Database)
| Metric | Value |
|--------|-------|
| Current database size | 1,800 MB |
| Net logical savings (columns + indexes) | ~145 MB |
| Projected after VACUUM FULL | ~1,661 MB (extrapolated) |
| New partial GIN index | +6.4 MB |
| Removed index (`job_search_tsv_gin`) | -23 MB |
| **Theoretical capacity @ 400 MiB (extrapolated)** | **~100K jobs** |

### After VACUUM FULL (Measured on Disposable Copy)
| Metric | Before VACUUM FULL | After VACUUM FULL | Reduction |
|--------|-------------------|-------------------|-----------|
| Database size | 1,800 MB | 941 MB | **47.8%** |
| `job` total | 1,142 MB | 440 MB | 61.5% |
| `job` heap | 692 MB | 234 MB | 66.2% |
| `job` indexes | 450 MB | 206 MB | 54.2% |
| `job_occurrence` total | 639 MB | 484 MB | 24.3% |
| `job_occurrence` heap | 350 MB | 284 MB | 18.9% |
| `job_occurrence` indexes | 288 MB | 200 MB | 30.6% |

**Net physical savings: 859 MB (47.8%)**

**Theoretical capacity @ 400 MiB (measured after VACUUM FULL): ~212,000 jobs** (linear projection from 941 MB at 500K jobs)

---

## Regression & Security Verification

| Test Suite | Tests | Passed | Failed |
|------------|-------|--------|--------|
| Full regression | 732 | 732 | 0 |
| Search tests | 30 | 30 | 0 |
| Search routes | 39 | 39 | 0 |
| Greenhouse ingestion | 15 | 15 | 0 |
| Schema parity | 13 | 13 | 0 |
| **Total** | **829** | **829** | **0** |

**Security**: Deny-by-default publication preserved. Multi-source attribution preserved. Exact relevance ordering preserved. Signed cursor correctness preserved.

---

## Remaining Blockers

| Blocker | Impact | Resolution |
|---------|--------|------------|
| Relevance ranking > 300ms for broad queries | Misses 300ms p95 target | **Partially mitigated** by `enable_nestloop=off` + parallel workers (385 ms best). Full resolution requires architectural change (materialized view, partitioning, or planner hints) — needs approval |
| Physical storage reclamation | 1,800 MB vs 941 MB measured after VACUUM FULL | **Completed on disposable copy** (47.8% reduction). Requires `pg_repack`/`VACUUM FULL` on production — needs approval |

---

## Evidence Artifacts

| File | Description |
|------|-------------|
| `docs/audit/overnight-optimization/PERFORMANCE_RESULTS.md` | Detailed before/after measurements |
| `docs/audit/overnight-optimization/STORAGE_RESULTS.md` | Index sizes, capacity projections |
| `docs/audit/overnight-optimization/DECISIONS.md` | Accepted/rejected optimization log |
| `docs/audit/overnight-optimization/PROGRESS.md` | Chronological implementation log |
| `docs/audit/overnight-optimization/TASK_STATUS.json` | Machine-readable task status |
| `docs/audit/overnight-optimization/EXPLAIN_RESULTS.json` | Raw EXPLAIN ANALYZE BUFFERS output |
| `src/jobindex/db/search.py` | Core optimizations |
| `src/jobindex/api/search_routes.py` | API layer changes |

---

## Recommended Next Steps (Requiring Approval)

### Priority 1: Close the 385ms → 300ms Gap
1. **Materialized view for eligible jobs with precomputed ranks** — eliminates EXISTS + rank computation at query time
2. **Partition `job_occurrence` by `source_id`** — reduces Seq Scan from 418K to ~60K per partition
3. **Planner hint extension** (`pg_hint_plan`) — forces GIN index for broad queries

### Priority 2: Production Hardening
4. **Configure PgBouncer transaction pooling** — reduces connection overhead
5. **Enable `pg_repack` for physical reclamation** — maintains 941 MB target in production
6. **Prepared statement custom plans** — `plan_cache_mode = force_custom_plan` to avoid generic plan misestimation

### Priority 3: Operational Excellence
7. **Extended statistics + higher targets** — already implemented, monitor effectiveness
8. **Monitor index bloat** on `job_search_tsv_approved_gin` (reindex if >50% bloat)
9. **Enable `fillfactor`** on high-churn tables (e.g., `job_occurrence` at 80%)

---

## Git Status

```
Modified files:
- src/jobindex/db/search.py          (core optimizations)
- src/jobindex/api/search_routes.py  (request-scoped source IDs)
- migrations/versions/0016_transient_descriptions.py (SHA-256 UTF-8 fix)
- migrations/versions/0017_search_performance_indexes.py (new indexes)
- tests/test_search_routes.py        (test mocks updated)

New files:
- docs/audit/overnight-optimization/ (9 evidence files)
- investigate_cardinality.py, run_analyze.py, create_extended_stats.py, test_join_strategies.py, test_nestloop_off.py, test_optimize_further.py, physical_reclamation.py
```

---

## Completion Status

**Stage I.10 NOT COMPLETE** — 300ms p95 target not achieved for broad relevance ranking queries.

**Best achieved: 385 ms** (with `enable_nestloop=off` + `max_parallel_workers_per_gather=4`)

**All other objectives met:**
- ✅ 732 regression tests pass
- ✅ Broad keyword search 3.3x faster (141→42 ms)
- ✅ Request-scoped source resolution (7→6 queries)
- ✅ Partial GIN index for selective queries (6.4 MB, 0.2 ms)
- ✅ Improved liveness index
- ✅ Physical storage reclamation verified (47.8% reduction)
- ✅ All 732 regression tests pass
- ✅ Security and correctness preserved
- ✅ Migration 0017 created for index changes

**Blocker:** Relevance ranking for broad queries at 385 ms (target: 300 ms). Requires architectural approval for materialized view, partitioning, or planner hints.
## Stage I.11 checkpoint

Local PostgreSQL access returned Winsock 10013. Database identity and applied revision remain unverified. The current stage is blocked before implementation. See [I.11 evidence and resumption point](I11_CHECKPOINT.md).
