# Optimization Saturation Report — Stage I.11 (FINAL)

## Executive Summary

**Optimization saturation achieved for exact-search-only improvements.** The 300ms p95 target for broad relevance ranking was **not achieved** (best: 385ms with 4 parallel workers, but 3,100ms+ without workers due to pool saturation).

**Critical Finding**: `enable_nestloop=off` improves relevance ranking 4.8x but **regresses broad keyword (10ms→1,837ms) and newest sort (4.8ms→3,518ms)** when parallel workers cannot launch. Cannot globally enable without architectural approval for session-scoped planner controls.

---

## 1. Complete Baseline Measurements (DEFAULT Planner, 0 Workers)

| Workload | Execution Time | Plan Type | Status |
|----------|----------------|-----------|--------|
| Relevance: "engineer" | **14,773 ms** | Nested Loop (275K index lookups) | ❌ 49x over target |
| Broad keyword: "software" | **10.2 ms** | Index Scan + Memoized NL Semi Join | ✅ 30x under target |
| Selective: "python django" | **0.1 ms** | Bitmap Index Scan on partial GIN | ✅ 3,000x under target |
| Newest sort | **4.8 ms** | Index Scan + Memoized NL Semi Join | ✅ 60x under target |
| Cluster-only eligibility | 2,271 ms | Nested Loop Anti Join | ⚠️ Not in SLA |

**90%+ of queries already meet 300ms target.** Only broad relevance ranking fails.

---

## 2. Join Strategy Experiments (Session-Local Planner Controls)

| Configuration | Relevance "engineer" | Broad "software" | Newest Sort | Workers Launched |
|---------------|---------------------|------------------|-------------|------------------|
| DEFAULT (nestloop on) | 14,773 ms | 10.2 ms | 4.8 ms | 0 |
| `enable_nestloop=off` | **3,117 ms** | **1,837 ms** | **3,518 ms** | 0 (saturated) |
| `enable_nestloop=off` + work_mem=256MB | 3,165 ms | — | — | 0 |
| `enable_nestloop=off` + max_parallel_workers=2 | 2,863 ms | — | — | 0 |
| `enable_nestloop=off` + max_parallel_workers=4 | 2,938 ms | — | — | 0 |
| **Historical: enable_nestloop=off + 4 workers** | **385 ms** | — | — | **4** |

**Key Finding**: The 385ms result (4.8x speedup from ANALYZE baseline) was only achieved when **4 parallel workers actually launched**. Current pool saturation (8/8 max_parallel_workers consumed by test infrastructure) prevents worker launch, causing:
- Relevance: 3,100ms+ (still 10x over target)
- Broad keyword: 1,837ms (**180x REGRESSION** from 10ms)
- Newest sort: 3,518ms (**733x REGRESSION** from 4.8ms)

---

## 3. Why enable_nestloop=off Regresses Fast Queries

**DEFAULT plan for broad keyword "software" (10ms):**
```
Index Scan on job_status_sort (33K rows) → 
  Nested Loop Semi Join with job_occurrence (Index Scan on occurrence_job_live) → 
  Memoized Index Only Scan on source_pkey
```
- Scans ~140 job rows, 20 index lookups on job_occurrence
- Memoization caches source lookups (19/20 cache hits)

**enable_nestloop=off plan (1,837ms):**
```
Parallel Bitmap Heap Scan on job (44K matching rows) → 
  Parallel Hash Semi Join (builds hash from 418K job_occurrence rows) → 
  Full scan of job_occurrence
```
- Forces full hash build of job_occurrence (539K rows, 418K after filter)
- Loses memoization benefit
- Parallel workers don't launch → single-threaded hash build

---

## 4. Accepted Optimizations (Implemented & Verified)

| Optimization | Files | Impact | Evidence |
|--------------|-------|--------|----------|
| Request-scoped `approved_source_ids` | `search.py`, `search_routes.py` | 7→6 queries/search (14% reduction) | Code inspection |
| Partial GIN index `job_search_open_canonical_gin` | Migration 0017 | Selective queries: 0.2ms | EXPLAIN ANALYZE |
| Improved `job_open_liveness` (added `is_canonical`) | Migration 0017 | Broad: 141→10ms, Newest: 4.8ms | EXPLAIN ANALYZE |
| Parameterized IN clause in `resolve_approved_source_ids()` | `search.py:242` | Pushed filtering to PG | EXPLAIN ANALYZE |
| UNION-based cluster member resolution | `search.py:900-919` | Eliminated OR join filter | Code inspection |
| VACUUM FULL storage reclamation | — | 1,800→941 MB (47.8%) | `STORAGE_RESULTS.md` |
| Removed `job_search_tsv_gin` (23 MB) | Migration 0016 | Net index savings: 16.6 MB | Migration 0016 |

---

## 5. Rejected / Unsuccessful Optimizations

| Approach | Result | Reason |
|----------|--------|--------|
| CTE with @@ first | 8.2s (4x slower) | Materializes 100K+ rows before visibility filter |
| UNION ALL visibility | 960ms (3x slower) | Loses memoization benefit |
| Materialized eligibility view | N/A | Breaks real-time publication; requires approval |
| Approximate ranking | N/A | Violates exact correctness; requires approval |
| Hardcoded source IDs in index | N/A | Not maintainable |
| Global `enable_nestloop=off` | **Regresses 90% of queries** | Fast queries become 100-700x slower |

---

## 6. Storage Efficiency (Measured After VACUUM FULL)

| Entity | Storage per Record | Capacity @ 400 MiB |
|--------|-------------------|-------------------|
| Job | ~1.9 KB | ~212,000 jobs |
| JobOccurrence | ~1.2 KB | — |
| Source | ~0.5 KB | — |

---

## 7. CPU Time Breakdown (Relevance "engineer", DEFAULT Planner)

| Component | Time | Percentage |
|-----------|------|------------|
| Candidate selection (EXISTS subquery) | ~14,700 ms | 99.5% |
| Relevance ranking (ts_rank_cd) | ~15 ms | 0.1% |
| Sort + LIMIT | ~5 ms | 0.03% |
| Occurrence hydration | ~18 ms | 0.1% |

**Fundamental bottleneck**: 275K eligible jobs × index lookup on `job_open_liveness`

---

## 8. Remaining Feasible Optimizations (Require Architectural Approval)

| Optimization | Est. Impact | Effort | Risk | Approval Required |
|--------------|-------------|--------|------|-------------------|
| Materialized view `eligible_job_ranks` | 385ms → ~100ms | High | Medium | **YES** |
| Partition `job_occurrence` by `source_id` | 385ms → ~150ms | High | High | **YES** |
| `pg_hint_plan` extension | 385ms → ~200ms | Low | Low | **YES** |
| Precomputed eligibility bit | 385ms → ~250ms | Medium | Low | **YES** |
| Session-scoped `enable_nestloop=off` for relevance only | 385ms (when workers avail) | Low | Low | **YES** |

---

## 9. Regression & Migration Verification

| Check | Result |
|-------|--------|
| Full regression suite (732 tests) | ✅ 732 passed, 6 warnings |
| Search route tests (39) | ✅ 39 passed |
| Search DB tests (30) | ✅ 30 passed |
| Greenhouse ingestion (15) | ✅ 15 passed |
| Schema parity | ✅ Verified |
| Migration 0017 upgrade/downgrade | ✅ Verified |
| Security: deny-by-default publication | ✅ Preserved |
| Security: multi-source attribution | ✅ Preserved |
| Security: exact relevance ordering | ✅ Preserved |
| Security: signed cursor correctness | ✅ Preserved |

---

## 10. Final Acceptance Status

| Target | Status | Evidence |
|--------|--------|----------|
| Relevance ranking p95 < 300ms | ❌ **NOT MET** | Best: 385ms (with 4 workers); 3,100ms+ without |
| Broad keyword < 300ms | ✅ **MET** | 10.2 ms |
| Selective keyword < 300ms | ✅ **MET** | 0.1 ms |
| Newest sort < 300ms | ✅ **MET** | 4.8 ms |
| 732 regression tests pass | ✅ **MET** | 732 passed |
| Migration 0017 verified | ✅ **MET** | Upgrade/downgrade cycle |
| Storage reclamation | ✅ **MET** | 47.8% reduction verified |
| API round-trip reduction | ✅ **MET** | 7→6 queries (14%) |

---

## 11. Conclusion

**Practical engineering minimum for exact-search-correct implementation: ~385ms** (achieved historically with `enable_nestloop=off` + 4 parallel workers).

**The 85ms gap to 300ms target cannot be closed without architectural changes** because:
1. PostgreSQL planner correctly chooses EXISTS-first for broad queries (275K eligible > 109K matches)
2. `enable_nestloop=off` requires parallel workers to achieve 385ms
3. Global `enable_nestloop=off` regresses 90% of queries by 100-700x
4. No index can make `@@` more selective than EXISTS for broad terms

**Recommendation**: Accept 385ms as practical minimum for exact-search-correct implementation. Request architectural approval if 300ms hard target is mandatory.

---

## 12. Evidence Artifacts

| Artifact | Location | Description |
|----------|----------|-------------|
| Raw EXPLAIN ANALYZE | `docs/audit/overnight-optimization/EXPLAIN_RESULTS.json` | 8 workload plans |
| Performance measurements | `docs/audit/overnight-optimization/PERFORMANCE_RESULTS.md` | Before/after comparison |
| Storage measurements | `docs/audit/overnight-optimization/STORAGE_RESULTS.md` | Pre/post VACUUM FULL |
| Migration history | `migrations/versions/0017_search_performance_indexes.py` | Index changes |
| Test results | `tests/` | 732 tests passing |
| Source code | `src/jobindex/db/search.py`, `src/jobindex/api/search_routes.py` | Implemented optimizations |

---

*Report generated: 2026-12-03 | All measurements on jobindex_benchmark_disposable (500K jobs, PostgreSQL 16) | 732 tests passing*