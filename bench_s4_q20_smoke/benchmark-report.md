# S4-D Search Performance Benchmark Report

Run at: 2026-12-03T13:29:32.647715+00:00
Status: smoke_complete
Base URL: http://127.0.0.1:8000
p95 target: 300.0 ms
Warm-up: 1, Measured: 3
Concurrency levels: [1, 8]

## Results

| workload | concurrency | p50_ms | p95_ms | p99_ms | errors | timeouts | p95<300ms | validations_run | validation_failures | pages_fetched | depth_reached | duplicate_identity_count | excluded_url_hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_unfiltered_newest_jobs | 1 | 109.79299999962677 | 126.96968000091147 | 128.49649600102566 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 1_unfiltered_newest_jobs | 8 | 154.21879999939847 | 159.2929999998887 | 159.74403999993228 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 1 | 106.3689999991766 | 121.15600000051927 | 122.47040000063862 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 8 | 213.9073999996981 | 214.13941999999224 | 214.1600440000184 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 1 | 169.26599999987957 | 180.4805400006444 | 181.47738800071238 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 8 | 233.44019999967713 | 233.63513999920542 | 233.6524679991635 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 1 | 3806.490699999813 | 4793.714199999886 | 4881.467399999893 | 2 | 0 | False | 1 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 8 | 2042.5826999999117 | 2042.8555800002869 | 2042.8798360003204 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 1 | 2051.957999999104 | 2055.7741800006625 | 2056.113396000801 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 8 | 2029.3156999996427 | 2029.7910799998135 | 2029.833335999829 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 1 | 2054.8476000003575 | 2057.007779999549 | 2057.199795999477 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 8 | 2043.0034000000887 | 2043.5554599996976 | 2043.6045319996629 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 1 | 2053.6159000002954 | 2056.349199999022 | 2056.5921599989088 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 8 | 2049.6968000006746 | 2050.1446399990527 | 2050.1844479989086 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 1 | 2049.8771000002307 | 2054.6422399998846 | 2055.065807999854 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 8 | 2049.371500000234 | 2049.68559999852 | 2049.7135199983672 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 1 | 2037.6622999992833 | 2070.063019999907 | 2072.9430839999627 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 8 | 2043.12199999913 | 2043.3858799997324 | 2043.4093359997858 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 1 | 2051.375299999563 | 2060.670860000937 | 2061.4971320010595 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 8 | 2055.811399999584 | 2056.1201000009532 | 2056.1475400010754 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 1 | 2040.8013999995092 | 2049.345280000489 | 2050.104736000576 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 8 | 2046.7695999996067 | 2047.2485800009963 | 2047.29115600112 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 12_deep_keyset_pagination | 1 | 2044.9341000003187 | 2056.899419999536 | 2057.9630039994663 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 12_deep_keyset_pagination | 8 | 2043.5465999998996 | 2071.682220000548 | 2074.1831640006053 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 1 | 2050.2013999994233 | 2057.031679999818 | 2057.638815999853 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 8 | 2041.7313999996622 | 2059.0392999998585 | 2060.577779999876 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 1 | 2040.817000000061 | 2072.1510400000625 | 2074.936288000062 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 8 | 2032.2386999996525 | 2032.8015600012804 | 2032.851592001425 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 15_approved_source_directory_pagination | 1 | 2043.1007999995927 | 2057.894460000898 | 2059.209452001014 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 15_approved_source_directory_pagination | 8 | 2042.6648000002388 | 2056.566019999991 | 2057.8016839999696 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 16_coverage_endpoint | 1 | 2027.340199999344 | 2059.8897799989572 | 2062.7830759989224 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 16_coverage_endpoint | 8 | 2038.4950999996363 | 2038.785079999252 | 2038.8108559992177 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 1 | 2052.1797999999762 | 2057.5281400006133 | 2058.0035480006704 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 8 | 2041.3202999998248 | 2041.6325999991386 | 2041.6603599990776 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |

- Validator coverage: 17 declared, 4 invoked, 19 responses checked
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