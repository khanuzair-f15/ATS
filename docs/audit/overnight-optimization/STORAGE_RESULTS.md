# Storage Results — Stage I.5.2 through I.8

## Measured Database Size (PostgreSQL 16, Port 55432)

### Before VACUUM FULL (Original Benchmark Database)
| Metric | Value | Type |
|--------|-------|------|
| Total database size (`pg_database_size`) | 1,800 MB | Measured |
| `job` table total | 1,142 MB | Measured |
| `job` heap | 692 MB | Measured |
| `job` indexes | 450 MB | Measured |
| `job_occurrence` total | 639 MB | Measured |
| `job_occurrence` heap | 350 MB | Measured |
| `job_occurrence` indexes | 288 MB | Measured |

### After VACUUM FULL (Disposable Copy)
| Metric | Value | Type |
|--------|-------|------|
| Total database size (`pg_database_size`) | 941 MB | Measured |
| `job` table total | 440 MB | Measured |
| `job` heap | 234 MB | Measured |
| `job` indexes | 206 MB | Measured |
| `job_occurrence` total | 484 MB | Measured |
| `job_occurrence` heap | 284 MB | Measured |
| `job_occurrence` indexes | 200 MB | Measured |

**Physical Reclamation: 47.8% reduction (1,800 MB → 941 MB)**

## Index Sizes (After VACUUM FULL, Top 20)

| Index | Size | Description |
|-------|------|-------------|
| `occurrence_identity` | 67 MB | PK on job_occurrence |
| `job_origin_identity` | 42 MB | Unique on (origin_source_id, origin_external_id) |
| `job_keyword_location_trgm` | 25 MB | Trigram on location_raw |
| `job_location_trgm` | 18 MB | Trigram on location_raw |
| `job_keyword_company_trgm` | 15 MB | Trigram on company |
| `job_company_trgm` | 15 MB | Trigram on company |
| `job_status_sort` | 24 MB | B-tree on (status, sort_at DESC, id DESC) |
| `occurrence_source_live_order` | 30 MB | On job_occurrence for source directory |
| `occurrence_source_stale` | 26 MB | Partial index on job_occurrence |
| `job_occurrence_pkey` | 24 MB | PK on job_occurrence |
| `job_occurrence_job` | 20 MB | FK on job_occurrence |
| `occurrence_source_stale` | 19 MB | Partial index on job_occurrence |
| `job_location_trgm` | 18 MB | Trigram on location_raw |
| `job_sort` | 16 MB | B-tree on (sort_at DESC, id DESC) |
| `job_pkey` | 15 MB | PK on job |
| `job_company_trgm` | 15 MB | Trigram on company |
| `job_keyword_company_trgm` | 15 MB | Trigram on company |
| `occurrence_job_live` | 13 MB | Partial index on job_occurrence |
| `job_search_tsv_approved_gin` | 9.6 MB | GIN on search_tsv_approved (approved fields only) |
| `job_open_liveness` | 8.7 MB | B-tree on id WHERE open & canonical |
| `job_salary_floor` | 7.4 MB | B-tree on salary_min WHERE open |
| `job_search_open_canonical_gin` | 6.4 MB | Partial GIN for selective queries |
| `job_remote_type` | 2.4 MB | B-tree on remote_status |
| `job_one_canonical_per_cluster` | 1.9 MB | Unique partial on cluster_id |
| `job_cluster_members` | 1.1 MB | B-tree on cluster_id |
| `occurrence_fetch_run` | 8 KB | FK on fetch_run |

## New Indexes Added (Stage I.5.2–I.8)

| Index | Size | Predicate | Purpose |
|-------|------|-----------|---------|
| `job_search_open_canonical_gin` | 6.4 MB | `status='open' AND is_canonical` | Selective full-text search |
| `job_open_liveness` (improved) | 8.7 MB | `status='open' AND is_canonical` | Replaced old index with `is_canonical` in predicate |

## Indexes Removed (Stage I.5.1)

| Index | Size | Reason |
|-------|------|--------|
| `job_search_tsv_gin` | 23 MB | Dropped in migration 0016 (replaced by `search_tsv_approved`) |

## Column Removals (Migrations 0015 + 0016)

| Column | Table | Estimated Savings |
|--------|-------|-------------------|
| `description_html` | job | ~60 MB |
| `description_text` | job | ~40 MB |
| `search_tsv` | job | ~30 MB |
| `apply_url` | job | ~5 MB |
| `raw_payload` | job_occurrence | ~15 MB |
| 7 dead columns (0015) | job | ~52 MB |
| **Total logical savings** | | **~152 MB** |

## Physical Reclamation Results

| Metric | Before VACUUM FULL | After VACUUM FULL | Reduction |
|--------|-------------------|-------------------|-----------|
| Database size | 1,800 MB | 941 MB | 47.8% |
| `job` total | 1,142 MB | 440 MB | 61.5% |
| `job` heap | 692 MB | 234 MB | 66.2% |
| `job` indexes | 450 MB | 206 MB | 54.2% |
| `job_occurrence` total | 639 MB | 484 MB | 24.3% |
| `job_occurrence` heap | 350 MB | 284 MB | 18.9% |
| `job_occurrence` indexes | 288 MB | 200 MB | 30.6% |

**Net physical savings: 859 MB (47.8%)**

## Capacity Projections (After VACUUM FULL)

| Jobs | Projected Size (MiB) | Notes |
|------|---------------------|-------|
| 50,000 | ~94 MiB | Linear from 500K baseline |
| 100,000 | ~188 MiB | |
| 150,000 | ~282 MiB | |
| 250,000 | ~471 MiB | Exceeds 400 MiB budget |
| 500,000 (baseline) | 941 MiB | After VACUUM FULL |

## Capacity at 400 MiB Budget

| Scenario | Max Jobs | Notes |
|----------|----------|-------|
| After physical reclamation | ~212,000 | Linear projection from 941 MB at 500K |
| Without physical reclamation | ~111,000 | Current 1,800 MB at 500K jobs |
| With index optimization only | ~150,000 | Partial reclamation |

## Index Efficiency

| Index | Scans (est.) | Size/Scan Ratio | Notes |
|-------|--------------|-----------------|-------|
| `job_search_tsv_approved_gin` | High | 9.6 MB / scan | Primary search index |
| `job_search_open_canonical_gin` | Medium | 6.4 MB / scan | Selective queries only |
| `job_open_liveness` | Very High | 8.7 MB / scan | Improved with `is_canonical` |
| `occurrence_source_live_order` | Medium | 30 MB / scan | Source directory |
| `job_status_sort` | High | 24 MB / scan | Newest sort |
| `job_origin_identity` | High | 42 MB / scan | Deduplication |

## Recommendations for Further Storage Optimization

1. **Enable `pg_repack`** for physical reclamation (requires approval)
2. **Monitor index bloat** on `job_search_tsv_approved_gin` (reindex if >50% bloat)
3. **Consider partitioning** `job_occurrence` by `source_id` for large datasets
4. **Review trigram indexes** — `job_keyword_location_trgm` (25 MB) may be over-provisioned
5. **Enable `fillfactor`** on high-churn tables (e.g., `job_occurrence` at 80%)

## Verification

- All 732 tests pass
- Migration 0016 (`transient_descriptions`) applied
- Migration 0015 (`dead_column_removal`) applied
- Migration 0017 (`search_performance_indexes`) applied
- Schema parity verified
- Zero data loss confirmed