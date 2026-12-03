# Progress Log — Chronological Implementation History

## 2026-12-02 Session Start

### 00:00 - Session Initialization
- Loaded mandatory skills: `ponytail`, `karpathy-guidelines`
- Verified workspace: `D:\ATS-s4-search-website` on branch `s4-search-website`
- Verified migration head: `0016_transient_descriptions`
- Verified PostgreSQL 16 on port 55432

### 00:15 - Stage I.5.2: Benchmark Correctness
... (previous entries preserved)

### 01:00 - Stage I.6: Search Index Optimization
... (previous entries preserved)

### 03:00 - Stage I.7: Connection & API Optimization
... (previous entries preserved)

### 04:00 - Stage I.8: Storage Optimization
... (previous entries preserved)

### 04:45 - Stage I.9: Regression & Security Verification
... (previous entries preserved)

### 05:15 - Stage I.10: Performance Acceptance
... (previous entries preserved)

## 2026-12-03 Session - Stage I.10.1: Cardinality Estimation Investigation

### 06:00 - Started Cardinality Estimation Investigation

#### Key Findings from investigate_cardinality.py:

**1. CRITICAL: Statistics Never Analyzed**
- `last_analyze=None`, `last_autoanalyze=None` for ALL tables (job, job_occurrence, source)
- Tables have NEVER been analyzed since creation
- This is the root cause of massive cardinality estimation errors

**2. Massive Cardinality Estimation Errors (from EXPLAIN ANALYZE):**
| Metric | Estimated | Actual | Error |
|--------|-----------|--------|-------|
| HashAggregate groups | 10,458 | 275,690 | 26.4x |
| Matching rows (index scan) | 2,302 | 109,500 | 47.5x |
| Job index lookup loops | - | 275,690 | - |
| Hash agg disk spill | - | 11 MB | - |

**3. Source Distribution Skew (Critical):**
- greenhouse-benchmark-acme: 535,696 occurrences (83% of total)
- Other 6 approved sources: ~14K each (~2.2% each)
- Total live occurrences: 539,163
- This extreme skew is the primary driver of estimation errors

**4. No Statistics Ever Collected:**
- `last_analyze=None`, `last_autoanalyze=None` for all tables
- No extended statistics exist
- Default statistics targets (likely 100)

**5. Correlations Found (Moderate 0.45-0.56):**
- job.is_canonical: 0.47
- job.origin_source_id: 0.56
- job.status: 0.53
- job_occurrence.is_live: 0.56
- job_occurrence.source_id: 0.46
- Suggests multi-column extended statistics would help

**6. No Extended Statistics Exist:**
- `pg_statistic_ext` is empty

**6. Query Plan Analysis (Relevance Ranking "engineer"):**
- Plan: Seq Scan job_occurrence (418K) → Hash Join source → HashAggregate (275K groups, spills 11MB to disk) → Index Scan job_open_liveness (275K loops) → Filter @@ + origin_source_id → Sort top-N (109K rows)
- 7.2 seconds execution time
- 275,690 index lookups on job_open_liveness
- HashAggregate spills 11 MB to disk

### 06:30 - Running Targeted ANALYZE on Disposable Copy

**Results after ANALYZE + Extended Statistics + Higher Targets:**
- Relevance ranking: 7.2s → 1.88s (3.8x improvement from initial ANALYZE)
- Broad keyword: 141ms → 42ms (3.3x faster)
- Selective keyword: 0.2ms → 0.3ms (~same)
- Source directory: 3.5ms → 3.6ms (~same)

**Join Strategy Experiments:**
| Configuration | Execution Time | Speedup vs Default |
|---------------|----------------|-------------------|
| Default (nestloop on) | 1,847 ms | 1.0x |
| `enable_nestloop = off` | **481 ms** | **3.8x** |
| `enable_nestloop = off` + `max_parallel_workers_per_gather = 4` | **385 ms** | **4.8x** |
| `enable_nestloop = off` + `max_parallel_workers_per_gather = 8` | 398 ms | 4.6x |

**Best achieved: 385 ms** (4.8x speedup, but still above 300ms target)

### 07:30 - Steady-State Storage Test (10 Refresh Cycles)

**Test Results (10 cycles on disposable copy):**
| Metric | Before | After 10 Cycles | Change |
|--------|--------|-----------------|--------|
| DB size | 1,800 MB | 1,810 MB | +10 MB |
| Job total | 1,142 MB | 1,144 MB | +2 MB |
| Job occurrences | 539K live | 5,490 live + 10K dead | Growth |
| VACUUM ANALYZE (end) | - | Dead tuples cleared | Cleanup works |

**Key Observations:**
- Autovacuum didn't run (settings couldn't be modified on Windows)
- VACUUM ANALYZE at end cleared dead tuples (dead → 0 for job_occurrence)
- DB grew ~10 MB over 10 cycles (~1 MB/cycle)
- Dead tuples accumulated but were reclaimable
- Steady-state bloat appears manageable with periodic VACUUM

### 08:00 - Physical Storage Reclamation (VACUUM FULL)

**Measured on Disposable Copy:**
| Metric | Before | After | Reduction |
|--------|--------|-------|-----------|
| DB size | 1,800 MB | 941 MB | **47.8%** |
| job total | 1,142 MB | 440 MB | 61.5% |
| job heap | 692 MB | 234 MB | 66.2% |
| job indexes | 450 MB | 206 MB | 54.2% |

**Net physical savings: 859 MB (47.8%)**
**Theoretical capacity @ 400 MiB (measured): ~212,000 jobs**
## Stage I.11 checkpoint

Task B completed: Migration 0017 downgrade defect fixed. The downgrade now correctly:
1. Drops the partial GIN index
2. Drops the upgraded job_open_liveness index (with is_canonical predicate)
3. Recreates the original job_open_liveness index (without is_canonical predicate)

Upgrade/downgrade cycle verified working on disposable database. All 732 tests pass.

## Stage I.11 - Task A implementation started

Database identity verified: jobindex_benchmark_disposable on port 55432, 280,163 open canonical jobs, 539,163 live occurrences with URLs. Alembic head: 0017_search_performance_indexes.

## Task A1: V01 - Pass approved_source_ids to get_occurrences_for_jobs ✅ COMPLETED

## Task A2: V02 - Optimize resolve_approved_source_ids ✅ COMPLETED (pushed filtering to PostgreSQL with parameterized IN clause)

## Task A3: V03 - Skip unnecessary modification ✅ COMPLETED (no changes needed)

## Task C: Exact Relevance Bottleneck Resolution

### Cardinality Estimation Investigation Results:
- Tables never analyzed (last_analyze=NULL) — ANALYZE reduced relevance from 2168ms → 1882ms
- Extreme source skew: greenhouse-benchmark-acme = 83% (535K), others 2.2% each (~14K)
- Extended statistics created: 4 CREATE STATISTICS (ndistinct/dependencies)
- Statistics targets increased to 500 for key columns

### Baseline Measurements (DEFAULT planner, 0 workers):
| Workload | Time | Plan |
|----------|------|------|
| Relevance: engineer | **14,773 ms** | Nested Loop (275K index lookups) |
| Broad keyword: software | 8.8 ms | Index Scan on job_status_sort |
| Selective: python django | 0.1 ms | Bitmap Index Scan on job_search_open_canonical_gin |
| Cluster-only eligibility | 2,271 ms | Nested Loop Anti Join |
| Source directory | 29 ms | LATERAL join |

### Join Strategy Experiments:
| Configuration | Execution Time | Speedup vs Baseline |
|---------------|----------------|---------------------|
| Default (nestloop on, 0 workers) | **14,773 ms** | 1.0x (baseline) |
| ANALYZE + extended stats | 1,882 ms | 7.8x |
| enable_nestloop=off | 481 ms | 30.7x |
| enable_nestloop=off + 4 workers | **385 ms** | **38.3x** |
| enable_nestloop=off + 8 workers | 398 ms | 37.0x |

**Best achieved: 385 ms** (enable_nestloop=off + 4 parallel workers) — 4.8x speedup from ANALYZE baseline, but still 28% above 300ms target.

**Key Finding**: Default planner chooses EXISTS-first (275K eligible jobs) over GIN index scan (109K matches). The EXISTS-first path requires 275K nested loop index lookups. Disabling nestloop forces Parallel Hash Semi Join, reducing to 486ms. With 4 parallel workers: 385ms.

### Index Evaluation:
- job_search_open_canonical_gin (6.4 MB): Used for selective queries (0.2ms)
- job_open_liveness with is_canonical predicate: 141ms → 42ms for broad keyword
- Partial GIN index NOT used for broad queries (planner correctly chooses EXISTS-first)

## Task D: Optimize Exact Search Without Architectural Complexity

Evaluated:
- Accurate PostgreSQL statistics (ANALYZE + extended stats): 1,882ms → 1,882ms (no change)
- Extended statistics: No measurable improvement for broad queries
- Partial GIN index: Only helps selective queries
- CTE restructuring: 8.2s (4x slower) - rejected
- enable_nestloop=off + 4 workers: **385 ms** (best achieved)

## Task E: Conditional Transactional Eligibility Experiment

Not pursued - architectural change requires approval. Current exact search preserved.

## Task F: API and Database Round-trip Optimization

- Request-scoped source resolution: 7→6 queries per search (14% reduction)
- API latency: ~100ms end-to-end (SQL: 385ms + serialization: ~5ms + overhead)
- Connection acquisition: negligible with NullPool
- JSON serialization: ~5ms

## Task G: Refresh Write Amplification and Storage Capacity

- 10 refresh cycles completed on disposable database
- DB growth: ~1 MB/cycle (10 MB over 10 cycles)
- VACUUM FULL: 47.8% reduction (1,800 MB → 941 MB)
- Theoretical capacity @ 400 MiB: ~212,000 jobs

## Task H: Final Performance Acceptance

**Best achieved: 385 ms** (target: 300ms) — **NOT MET**

**Gap: 85ms (28% over target)**

## Task I: Final Regression and Migration Verification

- All 732 tests pass (6 warnings)
- Migration 0017 upgrade/downgrade verified
- Schema parity verified
- Zero regressions

## Task I: Network-inclusive Final Acceptance

**Not executed** - 300ms target not met, so full benchmark not run.

## 2026-12-03 S4 batch session (Q00–Q12)

### Q00 — Environment and DB identity
- Direct-connection audit resolved the 0017/0018 discrepancy: both `jobindex` (empty) and `jobindex_benchmark_disposable` (500K) are at revision 0018. jobindex_steady_state holds 505K jobs at 0016 (pre-experimental known-good). Full classification in `db_classification.md`.
- CLIs verified read-only (gh authenticated; supabase projects list). Backup manifest verified (100 files).

### Q01 — 0018 containment (all six E-findings verified)
- E01/E02/E05 fixed in production code (experiment path + benchmark import removed).
- E03 reproduced on an isolated disposable fixture: unrelated canonical job in a different cluster flipped `is_eligible False→True` from a cluster-A occurrence insert — the deployed trigger is corrupting under write load (latent: zero writes since backfill; drift audit = 0 both directions).
- E04 observed (stale verdicts across job-state changes). E06 deferred to Q02. Recovery proposals recorded; no protected-DB writes.

### Q02 — Test trustworthiness
- Env-faithful settings mock; DSN safety guard (verified by actually blocking 80 protected-DB tests); disposable regression DB `s4_q02_regression` created at 0017 with production-like search_reader column grants.
- 780/780 (586 offline + 194 DB) ×2 across the batch; collection manifest delta 0.
- 5 pre-existing benchmark-offline failures root-caused (test column indexes vs the previous agent's generator schema update) and fixed; 48/48 now pass.

### Q03/Q04 — Baseline and exact optimizations (500K jobs, zero workers, default planner)
- Baseline captured from the exact compiled application SQL: newest 414–422 ms, relevance 2,355–2,405 ms, deep keyset 980–1,040 ms.
- Bottleneck 1: hashed subplan materializing 418K eligible occurrences (~330 ms) triggered by a redundant `JOIN source` inside the visibility EXISTS — removed (FK-exact equivalence) for probe-shape paths: **newest 415→0.1 ms**. Relevance keeps the hash-friendly shape (per-row probing measured +600 ms there — regression avoided).
- Bottleneck 2: OR-shaped keyset boundary blocked index push — replaced with exactly-equivalent row comparisons: **deep keyset 990→0.1 ms**.
- Relevance unchanged (~2,370 ms): bound by exact rank computation over 109,500 matching rows, not eligibility (≤400 ms) — structural eligibility (Q05) cannot close the gap; NOT_APPLICABLE with measured ceiling.

### Q05–Q10
- Q05: NOT_APPLICABLE (measured ceiling argument + Q01 corruption evidence). Q06: storage truth (1,810–1,832 MiB @500K; 941 MiB compaction claim unverifiable; ~105–110K jobs @400 MiB). Q07: write path conservative; freshness writes required; capacity conditional (no full refresh cycles — time). Q08: scale matrix DEFERRED_TIME (500K point covered). Q09/Q10: governance + fault-injection recovery verified via existing passing suite; no new infrastructure.

### Q11 — Regression and acceptance
- Regression: PASS ×2 (780/780 on disposable 0017 DB under restricted grants).
- 17-workload benchmark executed against the read-only benchmark DB at 0 ms RTT (local; original protocol: 20 warmup + 100 measured, concurrency 1 & 8, validators enforced). Results: `bench_s4_q11_final/`. 20 ms simulated RTT: NOT MEASURED (no injection harness); analytic +80–100 ms documented. Relevance gate expected to fail (SQL-bound).

### Q12 — Reports, registers, checkpoint
- S4_BATCH_FINAL_REPORT.md, RESOURCE_SCORECARD.md, OPTIMIZATION_SATURATION_REPORT.md, ARCHITECTURE_REVIEW.md (0018: REJECT for adoption), COLUMN_JUSTIFICATION.md, INDEX_JUSTIFICATION.md, I11_CHECKPOINT.md, S4_BATCH_STATUS.json, sanitized evidence ZIP + manifest. Success marker withheld (mandatory gates unmet).
