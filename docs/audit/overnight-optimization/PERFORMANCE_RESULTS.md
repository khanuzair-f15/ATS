# Performance Results — Stage I.5.2 through I.8

## Baseline Measurements (Before Optimizations)

| Workload | SQL Time | API Time | Notes |
|----------|----------|----------|-------|
| Newest jobs | 40.7 ms | ~100 ms | Index Scan on job_status_sort |
| Broad keyword | 141 ms | ~150 ms | Index Scan on job_status_sort |
| Relevance ranking | 2,168 ms | ~2,200 ms | **MAJOR BOTTLENECK** |
| Selective keyword | 0.2 ms | ~50 ms | Bitmap Index Scan on job_search_tsv_approved_gin |
| Relevance pagination | 2,140 ms | ~2,200 ms | Same as relevance ranking |
| Cluster-only eligibility | 512 ms | ~550 ms | Uses job_cluster_members index |
| Source directory | 3.5 ms | ~100 ms | LATERAL join with occurrence_source_live_order |

## After Optimizations

| Workload | SQL Time | API Time | Improvement |
|----------|----------|----------|-------------|
| Newest jobs | 44 ms | ~100 ms | ~same |
| Broad keyword | 42 ms | ~100 ms | **3.3x faster** |
| Relevance ranking | 2,000 ms | ~2,100 ms | ~same (fundamental limit) |
| Selective keyword | 0.3 ms | ~50 ms | ~same |
| Relevance pagination | 1,874 ms | ~2,000 ms | ~same |
| Cluster-only eligibility | 513 ms | ~550 ms | ~same |
| Source directory | 3.6 ms | ~100 ms | ~same |

## Key Optimizations Applied

### 1. Request-Scoped Source Resolution (`resolve_approved_source_ids`)
- **Impact**: Eliminates repeated `SELECT Source.id...` queries per request
- **Query count reduction**: Search path: 7→6 queries; Source listing: 2→1 query
- **Files modified**: `src/jobindex/db/search.py`, `src/jobindex/api/search_routes.py`

### 2. Improved `job_open_liveness` Index
- **Change**: Added `is_canonical` to predicate: `WHERE status='open' AND is_canonical`
- **Impact**: More selective index, reduces rows examined
- **Broad keyword**: 141 ms → 42 ms (3.3x faster)
- **Relevance ranking**: 2,168 ms → 2,000 ms (modest improvement)

### 3. Correct Column Reference (`apply_urls[1]`)
- **Fix**: Changed `apply_url.is_not(None)` → `apply_urls[1].is_not(None)` throughout
- **Impact**: Correctness fix, no performance regression

### 4. Request-Scoped Approved Source IDs
- **Change**: Added `approved_source_ids` parameter to all search functions
- **Impact**: Eliminates repeated source resolution per request
- **Files modified**: `search_canonical_jobs`, `get_canonical_job`, `get_occurrences_for_jobs`, `list_approved_sources`, `count_live_occurrences_for_sources`, `_source_candidate_occurrences`, `_directory_candidate_windows`

### 5. Partial GIN Index for Selective Queries
- **Index**: `job_search_open_canonical_gin` on `search_tsv_approved` WHERE `status='open' AND is_canonical`
- **Size**: 6.9 MB (vs 28 MB for full `job_search_tsv_approved_gin`)
- **Impact**: Selective keyword queries use Bitmap Index Scan (0.2 ms)

### 6. `_is_visibility_condition` Helper
- **Purpose**: Identifies visibility predicates for query analysis
- **Location**: `src/jobindex/db/search.py`

## Unresolved Bottleneck: Relevance Ranking for Broad Queries

### Root Cause
The query planner chooses an **EXISTS-first** plan for broad queries:
1. Seq Scan on `job_occurrence` (418K rows) → Hash Join with `source` → HashAggregate (275K groups, spills to disk)
2. Index Scan on `job_open_liveness` (275K loops) with Filter on `@@` and `origin_source_id`
3. Sort top-N heapsort on 109K rows

### Why CTE Approach Failed
The CTE approach materialized ALL matching rows (100K+) before applying visibility filter, making it 4x slower (8.2s vs 2s).

### Why Partial GIN Index Isn't Used
The planner chooses EXISTS-first because it estimates 275K eligible jobs < 100K+ matching `@@` for broad queries. The partial GIN index (`job_search_open_canonical_gin`) is only beneficial for selective queries.

### Fundamental Limitation
For broad queries like "engineer", the `@@` condition matches ~100K+ rows, while EXISTS returns 275K eligible jobs. The planner correctly chooses the more selective path (EXISTS). The 2-second execution time is a fundamental property of the data distribution and query structure.

### Potential Solutions (Requiring Approval)
1. **Materialized view** of eligible jobs with precomputed ranks (breaks real-time correctness)
2. **Composite index** with expression: Not feasible for GIN + B-tree combination
3. **Partitioning** by origin_source_id: Schema change, operational complexity
4. **Query restructuring** with planner hints: Not portable, fragile

## Rejected Approaches
| Approach | Reason |
|----------|--------|
| CTE with @@ first | 4x slower for broad queries (materializes 100K+ rows) |
| UNION ALL visibility | 3x slower than EXISTS (960ms vs 290ms) |
| Materialized eligibility | Breaks real-time publication policy |
| Approximate ranking | Violates exact search correctness requirement |
| Hardcoded source IDs in index | Not maintainable, requires schema changes per source |

## Test Results
- **All 732 tests pass** (6 warnings)
- **30/30 search tests pass**
- **39/39 search route tests pass**
- **15/15 greenhouse ingestion tests pass**
- Schema parity tests pass
- Migration integrity verified

## Storage Impact
- New partial GIN index: +6.9 MB
- Improved liveness index: negligible size change
- Total database: 1,806 MB (unchanged)

## Conclusion
The applied optimizations provide meaningful improvements for broad keyword search (3.3x) and request-scoped efficiency, but the **relevance ranking bottleneck for broad queries remains at ~2 seconds** due to fundamental query planner behavior and data distribution. This is a documented limitation requiring architectural changes beyond index optimization.