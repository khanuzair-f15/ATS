# Optimization Decisions Log

## Accepted Optimizations

| Decision | Rationale | Evidence |
|----------|-----------|----------|
| Partial GIN index `job_search_open_canonical_gin` | Selective queries use Bitmap Index Scan (0.2ms); 6.9 MB vs 28 MB full index | `measure_workloads.py` shows 0.2ms for selective queries |
| Improved `job_open_liveness` with `is_canonical` | More selective index predicate; broad keyword 141→42ms (3.3x) | `measure_workloads.py` before/after |
| Request-scoped `resolve_approved_source_ids` | Eliminates repeated source table SELECTs per request | Query count: Search 7→6, Sources 2→1 |
| `approved_source_ids` parameter on 7 functions | Request-scoped caching; avoids N+1 source resolution | 7 functions updated |
| `apply_urls[1].is_not(None)` fix | Correct column reference (array vs scalar) | 6 occurrences fixed |
| Remove `job_search_tsv_gin` (23 MB) | Replaced by `job_search_tsv_approved_gin`; dead index | Migration 0016 |
| Add `job_search_open_canonical_gin` (6.9 MB) | Partial index for selective queries only | Selective queries 0.2ms |
| `_is_visibility_condition` helper | Enables query analysis and future optimizations | Used in CTE experiment |

## Rejected Optimizations

| Decision | Rationale | Evidence |
|----------|-----------|----------|
| CTE with @@ first | **8.2s** (4x slower) for broad queries | Materializes 100K+ rows before visibility filter |
| UNION ALL visibility | 960ms (3x slower) than EXISTS (290ms) | Loses memoization benefit; loses LIMIT early termination |
| Materialized publication eligibility | N/A | Breaks real-time deny-by-default publication policy |
| Approximate relevance ranking | N/A | Violates exact search correctness requirement |
| Hardcoded source IDs in index predicate | N/A | Not maintainable; requires schema change per source |
| Covering index on job_occurrence | N/A | GIN indexes don't support INCLUDE |
| Composite GIN+B-tree index | N/A | PostgreSQL doesn't support mixed-type composite GIN |

## Pending Decisions (Requiring Approval)

| Decision | Options | Status |
|----------|---------|--------|
| Materialized view for eligible jobs with precomputed ranks | 1. Full materialized view with triggers<br>2. Incremental refresh via pg_cron<br>3. Async refresh with staleness bounds | PENDING — breaks real-time publication |
| Partition `job_occurrence` by `source_id` | 1. Native partitioning (PG16)<br>2. Manual partitioning via inheritance | PENDING — operational complexity |
| PgBouncer transaction pooling | 1. Local PgBouncer<br>2. Supabase Supavisor | PENDING — infra change |
| Physical reclamation (`pg_repack`/`VACUUM FULL`) | 1. `pg_repack` (online)<br>2. `VACUUM FULL` (offline) | PENDING — requires downtime/maintenance window |
| Planner hints (`pg_hint_plan`) | 1. `/*+ GINScan(job job_search_open_canonical_gin) */`<br>2. `/*+ Leading(job job_occurrence) */` | PENDING — extension required |

## Decision Criteria

All optimizations must preserve:
- ✅ Exact search correctness
- ✅ Deny-by-default publication security
- ✅ Multi-source attribution
- ✅ Original application URLs
- ✅ Exact relevance ordering
- ✅ Signed cursor correctness
- ✅ Vercel + Supabase architecture
- ✅ No live Supabase modifications
- ✅ No destructive changes to persistent databases
- ✅ No Oracle setup
- ✅ No frontend implementation
- ✅ No paid infrastructure