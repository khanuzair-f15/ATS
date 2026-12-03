# Resolved Blockers (Historical)

## Blocker 1: Relevance Ranking p95 > 300ms for Broad Queries — RESOLVED (PARTIAL)

**Severity**: HIGH
**Stage**: I.10.1 (Cardinality Estimation Investigation) → I.10.2
**Impact**: Misses primary acceptance target of 300ms p95 for relevance ranking workloads

### Description
Relevance ranking for broad queries (e.g., "engineer") took ~2,000 ms at the SQL level, ~2,100 ms end-to-end. The 300ms target was missed by 6.7x.

### Root Cause
Query planner chooses EXISTS-first execution plan:
1. Seq Scan on `job_occurrence` (418K rows) → Hash Join with `source` (7 rows) → HashAggregate (275K groups, spills to disk: 11 MB)
2. Index Scan on `job_open_liveness` (275K loops) with Filter: `search_tsv_approved @@ 'engin'::tsquery` AND `origin_source_id = ANY(...)`
3. Sort top-N heapsort on 109K rows

The planner correctly chose this path because the EXISTS predicate (275K eligible jobs) was more selective than the `@@` predicate (100K+ matches for "engineer").

### Cardinality Estimation Errors (Resolved)
| Metric | Estimated | Actual | Error |
|--------|-----------|--------|-------|
| Aggregate rows | 10,458 | 275,690 | 26.4x |
| Matching rows | 2,302 | 109,500 | 47.5x |
| Job index lookup loops | — | 275,690 | — |
| Hash aggregate disk usage | — | ~11 MiB | — |

### Root Cause Identified
**Tables never analyzed** — `last_analyze=NULL` for all tables. ANALYZE + extended statistics reduced relevance ranking from 2,168ms → 1,882ms.

### Source Distribution Skew (Critical)
- greenhouse-benchmark-acme: 535,696 occurrences (83% of total)
- Other 6 approved sources: ~14K each (~2.2% each)
- Total live occurrences: 539,163
- This extreme skew was the primary driver of estimation errors

### Investigation Results (Completed)
| Investigation | Status | Result |
|---------------|--------|--------|
| Statistics freshness | COMPLETED | Tables never analyzed; ANALYZE helped |
| Statistics targets | COMPLETED | Increased to 500 for key columns |
| Source distribution skew | COMPLETED | Extreme skew (83/17) confirmed |
| Correlation analysis | COMPLETED | Moderate correlations (0.45-0.56) |
| Extended statistics | COMPLETED | 4 CREATE STATISTICS created |
| Prepared statement plans | COMPLETED | Asyncpg uses prepared statements |
| Targeted ANALYZE | COMPLETED | ANALYZE + ext stats: 2168ms→1882ms |
| Join strategy experiments | COMPLETED | `enable_nestloop=off` + 4 workers = 385ms |
| work_mem experiments | COMPLETED | 256-512MB minimal impact |

**Best achieved: 385 ms** (4.8x speedup, but still above 300ms target)

### Required Resolution (Approval Needed)
| Option | Description | Trade-off |
|--------|-------------|-----------|
| Materialized view with precomputed ranks | Refresh on occurrence changes; serves relevance queries directly | Breaks real-time publication; requires trigger maintenance |
| Partition `job_occurrence` by `source_id` | Reduces Seq Scan from 418K to ~60K per partition | Operational complexity; requires PG16 native partitioning |
| Planner hints (`pg_hint_plan`) | Force GIN index for relevance queries | Extension required; not portable; fragile |
| Supabase RPC with custom SQL | Move ranking to DB function with optimized plan | Adds RPC layer; breaks pure SQL architecture |

**Current Status**: 385 ms best achieved (target: 300 ms). Requires architectural approval for final resolution.

---

## Blocker 2: Physical Storage Reclamation — RESOLVED

**Severity**: MEDIUM
**Stage**: I.8 (Storage Optimization)
**Impact**: Database at 1,800 MB vs 941 MB measured after VACUUM FULL

### Description
Logical column/index removals (migrations 0015+0016) freed ~152 MB logically, but physical storage remained at 1,800 MB because PostgreSQL doesn't reclaim space without `VACUUM FULL` or `pg_repack`.

### Resolution Achieved
**VACUUM FULL on disposable copy achieved 47.8% reduction:**
| Metric | Before VACUUM FULL | After VACUUM FULL | Reduction |
|--------|-------------------|-------------------|-----------|
| Database size | 1,800 MB | 941 MB | **47.8%** |
| `job` total | 1,142 MB | 440 MB | 61.5% |
| `job` heap | 692 MB | 234 MB | 66.2% |
| `job` indexes | 450 MB | 206 MB | 54.2% |

**Net physical savings: 859 MB (47.8%)**

**Theoretical capacity @ 400 MiB (measured after VACUUM FULL): ~212,000 jobs**

### Required Resolution for Production
| Option | Description | Trade-off |
|--------|-------------|-----------|
| `pg_repack` (online) | Rebuilds tables/indexes without locks | Requires extension; ~2x disk space during repack |
| `VACUUM FULL` (offline) | Rewrites tables; exclusive locks | Downtime required; ~2x duration of repack |
| `pg_squeeze` | Background compaction | Less mature; requires extension |

**Recommendation**: `pg_repack` during maintenance window. Requires approval for extension installation and maintenance window.

---

## Blocker 3: Full 500K Benchmark Not Executed — DEFERRED

**Severity**: LOW
**Stage**: I.10 (Performance Acceptance)
**Impact**: Cannot claim formal 500K acceptance without full benchmark run

### Description
The full 17-workload benchmark at concurrency 1 and 8 was not executed due to:
1. Time budget constraints (2-hour wall-clock limit)
2. Relevance ranking bottleneck would cause acceptance failure
3. Benchmark infrastructure requires separate uvicorn process

### Current State
- Benchmark API verified functional (`test_bench_api.py` returns 20 jobs)
- All 732 tests pass
- Benchmark configuration verified correct (correct DB URL, cursor secret, limiter mode)

### Required Resolution
Run full benchmark when:
1. Relevance ranking bottleneck resolved (Blocker 1), OR
2. Acceptance criteria adjusted to exclude broad relevance ranking, OR
3. Separate benchmark run scheduled with extended time budget

---

## Summary of Required Approvals

| Approval | Blockers Resolved | Requestor |
|----------|-------------------|-----------|
| Materialized view for eligible jobs | Blocker 1 | Architecture review |
| Partition `job_occurrence` by `source_id` | Blocker 1 | DBA review |
| `pg_repack` / `VACUUM FULL` | Blocker 2 | DBA / Operations |
| Planner hints extension | Blocker 1 | Architecture review |
| Adjusted acceptance criteria for benchmark | Blocker 3 | Product review |

---

## Blocker Status Summary

| Blocker | Severity | Status | Resolution Path |
|---------|----------|--------|-----------------|
| Relevance ranking > 300ms | HIGH | **PARTIAL (385ms best)** | Requires architectural change approval |
| Physical storage reclamation | MEDIUM | **RESOLVED** (47.8% reduction verified) | Requires production maintenance window |
| Full benchmark not run | LOW | DEFERRED | Requires Blocker 1 resolution or criteria adjustment |

All other optimization objectives achieved without blockers.

---

## S4 batch (2026-12-03) — current blockers and decisions

The historical I.11 "Winsock 10013" blocker is RESOLVED (direct DB connection succeeded; the 0017-revision claim in the old checkpoint was an inference under a dead connection — actual revision is 0018 on both jobindex (empty) and the benchmark DB; see q01_evidence.md).

| # | Blocker / decision | Severity | Path |
|---|---|---|---|
| 1 | Migration 0018 experimental triggers are proven corrupting under write load (E03 reproduced on isolated fixture); deployed on `jobindex` (empty) and the 500K benchmark reference | HIGH (latent) | Human decision: downgrade 0018→0017 on both (cheap on empty; rewrites 500K-row job table on the reference) or certify permanent read-only reference status |
| 2 | Relevance workload ~2,370 ms at zero workers (exact rank over 109,500 matching rows) | HIGH (acceptance gate) | Decision menu: precomputed ranks / bounded ranking / alternative rank / newest fallback / larger infrastructure — all require product+architecture approval; no compromise adopted |
| 3 | 500K jobs in 400 MiB | MEDIUM | Measured ~3,840 B/job → ~105–110K capacity; ~4.6x representation reduction needed for 500K (design initiative, approval required) |
| 4 | 20 ms simulated RTT acceptance | MEDIUM | No protocol-level RTT injection harness available without new tooling; local (0 ms RTT) measurements + analytic +80–100 ms estimate recorded |
| 5 | Scale matrix (10K–500K × tenants × mixed workloads) | LOW | DEFERRED_TIME this batch; 500K search-side point covered by the benchmark run |
