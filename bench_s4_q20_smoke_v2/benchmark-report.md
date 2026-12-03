# S4-D Search Performance Benchmark Report

Run at: 2026-12-03T14:42:47.056427+00:00
Status: smoke_complete
Base URL: http://127.0.0.1:8000
p95 target: 300.0 ms
Warm-up: 1, Measured: 3
Concurrency levels: [1, 8]

## Results

| workload | concurrency | p50_ms | p95_ms | p99_ms | errors | timeouts | p95<300ms | validations_run | validation_failures | pages_fetched | depth_reached | duplicate_identity_count | excluded_url_hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_unfiltered_newest_jobs | 1 | 106.17330000059155 | 110.83530000069004 | 111.2497000006988 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 1_unfiltered_newest_jobs | 8 | 167.58499999923515 | 175.67438000187394 | 176.3934360021085 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 1 | 105.75099999914528 | 108.80361999988963 | 109.0749639999558 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 8 | 196.3995000005525 | 224.50434000093082 | 227.00254800096445 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 1 | 182.6311999993777 | 190.71266000064497 | 191.43101200075762 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 8 | 237.94450000059442 | 245.52070000172534 | 246.19414000182587 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 1 | 4835.43439999994 | 5073.685100000148 | 5094.862940000166 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 8 | 8862.619400000767 | 8863.310239999555 | 8863.371647999447 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 1 | 121.76559999898018 | 123.25096000022313 | 123.38299200033362 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 8 | 168.66599999957543 | 169.3260599997302 | 169.38473199974396 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 1 | 129.73570000031032 | 191.57344000013836 | 197.07012800012308 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 8 | 183.4658000007039 | 219.1826599966589 | 222.35749199629936 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 1 | 120.24540000129491 | 133.22519999819633 | 134.3789599979209 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 8 | 188.5892000009335 | 188.80177999890293 | 188.82067599872244 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 1 | 121.84659999911673 | 220.40902000080678 | 229.170124000957 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 8 | 209.93950000047334 | 214.74766000028467 | 215.1750520002679 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 1 | 125.4492999996728 | 275.0348799992935 | 288.33137599925976 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 8 | 155.6421000004775 | 163.27752000070177 | 163.9562240007217 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 1 | 109.90700000002107 | 111.56443999861949 | 111.7117679984949 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 8 | 165.97159999946598 | 168.79508000056376 | 169.04605600066134 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 1 | 426.8800999998348 | 451.3734200001636 | 453.55060400019283 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 8 | 845.5431999991561 | 847.251400001187 | 847.4032400013675 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 12_deep_keyset_pagination | 1 | 109.66024999925139 | 135.4918500005624 | 139.5650100007515 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 12_deep_keyset_pagination | 8 | 108.66110000006302 | 117.50550000169824 | 118.52526000211583 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 1 | 106.1344999998255 | 114.8138749982536 | 115.61901499782834 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 8 | 108.53195000072446 | 273.28735500068433 | 300.33107100087364 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 1 | 80.19939999940107 | 193.02808000065852 | 203.0572960007703 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 8 | 115.2473000001919 | 115.30165999829478 | 115.30649199812615 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 15_approved_source_directory_pagination | 1 | 77.1302499997546 | 79.17584499909935 | 79.20476899880668 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 15_approved_source_directory_pagination | 8 | 81.91245000034542 | 85.7479899997088 | 85.76327799948558 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 16_coverage_endpoint | 1 | 38.16539999934321 | 39.890340001147706 | 40.043668001308106 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 16_coverage_endpoint | 8 | 55.409599999620696 | 61.77530000022671 | 62.341140000280575 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 1 | 90.1358999999502 | 92.6755200005573 | 92.90126400061126 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 8 | 104.44929999903252 | 106.08856000326341 | 106.23427200363949 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |

- Validator coverage: 17 declared, 17 invoked, 120 responses checked
## Database profile
- collected: True
- database: postgresql+asyncpg://jobindex:***@127.0.0.1:55432/jobindex_benchmark_disposable
- server_version: 16.16
- table_sizes: {'job': 1231421440, 'job_occurrence': 669835264, 'job_cluster': 9781248, 'source': 221184, 'platform': 81920}
- index_sizes: {'alembic_version_pkc': 16384, 'change_event_idempotent': 16384, 'change_event_job_time': 16384, 'change_event_pkey': 16384, 'change_event_run': 16384, 'fetch_run_complete_listing': 16384, 'fetch_run_failures': 16384, 'fetch_run_pkey': 16384, 'fetch_run_source_time': 16384, 'uq_fetch_run_queue_attempt': 16384, 'job_cluster_members': 1449984, 'job_company_trgm': 44277760, 'job_eligible_open_canonical': 9101312, 'job_keyword_company_trgm': 44277760, 'job_keyword_location_trgm': 70541312, 'job_location_trgm': 51617792, 'job_one_canonical_per_cluster': 3596288, 'job_open_liveness': 17694720, 'job_origin_identity': 86319104, 'job_pkey': 33251328, 'job_remote_type': 7233536, 'job_salary_floor': 17006592, 'job_search_open_canonical_gin': 16424960, 'job_search_tsv_approved_gin': 30261248, 'job_sort': 29433856, 'job_status_sort': 42737664, 'job_cluster_canonical_job_id_key': 2318336, 'job_cluster_pkey': 2375680, 'job_occurrence_job': 26714112, 'job_occurrence_pkey': 34357248, 'occurrence_fetch_run': 16384, 'occurrence_identity': 120111104, 'occurrence_job_live': 18333696, 'occurrence_next_check': 26419200, 'occurrence_source_live_order': 40853504, 'occurrence_source_stale': 35438592, 'platform_pkey': 16384, 'serverless_execution_log_event': 16384, 'serverless_execution_log_pkey': 16384, 'serverless_execution_log_run': 16384, 'serverless_execution_log_task': 16384, 'serverless_task_one_live_per_source': 16384, 'serverless_task_pending': 16384, 'serverless_task_queue_pkey': 16384, 'serverless_task_run': 16384, 'serverless_task_source_run': 40960, 'serverless_task_source_state': 16384, 'source_due': 16384, 'source_pkey': 16384, 'source_tenant': 40960}
- settings: {'shared_buffers': '128MB', 'work_mem': '4MB', 'max_connections': '100', 'random_page_cost': '4', 'effective_cache_size': '4GB'}

## Notes
- Actual benchmark execution is pending CI (no local PostgreSQL 16 / Docker on this Windows development machine).
- Workload 6 (trigram company fallback) queries a misspelled company value ("acme cor") with no exact eligible match; the route resolves exact first (empty) then falls back to trigram similarity over the public HTTP API. Exact and fuzzy results are never matched together.
- Rate limiting is benchmark-only (server-side high-capacity limiter); production fail-closed behaviour is preserved.
- Keyset pagination is inherently sequential per cursor walk: the reported concurrency applies across repeated walks, not within one walk. `throughput_rps` uses measured wall-clock elapsed time, so it does not overstate throughput when requests overlap.
- Smoke mode verifies functionality with scaled request counts and pagination depth; it does not assert the full-scale p95 target.