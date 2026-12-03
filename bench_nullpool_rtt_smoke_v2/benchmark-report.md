# S4-D Search Performance Benchmark Report

Run at: 2026-12-03T14:58:00.076701+00:00
Status: smoke_complete
Base URL: http://127.0.0.1:8000
p95 target: 300.0 ms
Warm-up: 1, Measured: 3
Concurrency levels: [1, 8]

## Results

| workload | concurrency | p50_ms | p95_ms | p99_ms | errors | timeouts | p95<300ms | validations_run | validation_failures | pages_fetched | depth_reached | duplicate_identity_count | excluded_url_hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_unfiltered_newest_jobs | 1 | 654.5781000004354 | 663.8491800003976 | 664.6732760003943 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 1_unfiltered_newest_jobs | 8 | 687.5607000001764 | 702.2517599994899 | 703.5576319994288 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 1 | 660.444400000415 | 664.1747199981182 | 664.5063039979141 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 8 | 730.7949000005465 | 755.3260200005752 | 757.5065640005778 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 1 | 727.3473999994167 | 737.6867800008768 | 738.6058360010065 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 8 | 761.1636000001454 | 771.4430400003039 | 772.356768000318 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 1 | 5783.494600000267 | 5823.340479997933 | 5826.882335997724 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 8 | 7844.400899999528 | 7849.86659999995 | 7850.352439999988 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 1 | 656.4809999999852 | 672.8062799978943 | 674.2574159977084 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 8 | 671.39810000117 | 680.5147400005808 | 681.3251080005284 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 1 | 739.3021000007138 | 924.7922799982916 | 941.2802959980763 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 8 | 774.4278000009217 | 789.798539999174 | 791.1648279990186 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 1 | 694.9793999992835 | 697.9603800013138 | 698.2253560014942 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 8 | 694.7842999998102 | 873.8806999990629 | 889.8003799989965 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 1 | 714.2637000015384 | 714.4618799979071 | 714.4794959975843 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 8 | 875.9137000015471 | 891.9988600013312 | 893.428652001312 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 1 | 692.586899998787 | 704.7554400032823 | 705.8370880036819 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 8 | 756.7569999991974 | 772.6821399985056 | 774.0977079984441 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 1 | 672.6665999995021 | 691.4733600006002 | 693.1450720006978 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 8 | 754.7500000000582 | 764.6356000004744 | 765.5143200005114 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 1 | 999.4661000000633 | 1190.5467200016574 | 1207.531664001799 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 8 | 1160.7156999998551 | 1171.2248200004979 | 1172.158964000555 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 12_deep_keyset_pagination | 1 | 666.3835500003188 | 839.1016249997847 | 858.7258449997535 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 12_deep_keyset_pagination | 8 | 676.4345499996125 | 732.5896800019109 | 734.5572960022402 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 1 | 685.7083999993847 | 733.2580649979718 | 735.6599329974051 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 8 | 683.5556500009261 | 714.7241750033572 | 717.6421950041549 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 1 | 656.6812000000937 | 657.4699600012536 | 657.5400720013567 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 8 | 611.7376999991393 | 623.8191200016445 | 624.8930240018672 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 15_approved_source_directory_pagination | 1 | 507.70365000062156 | 732.9307899999549 | 769.0526379999937 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 15_approved_source_directory_pagination | 8 | 502.60549999984505 | 649.1560149998804 | 673.0784030000177 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 16_coverage_endpoint | 1 | 254.3558999986999 | 419.2693800010602 | 433.92835600127 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 16_coverage_endpoint | 8 | 244.86069999875326 | 445.6982200030325 | 463.55044400341285 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 1 | 500.0184000000445 | 667.3951799981296 | 682.2731159979594 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 8 | 516.055399999459 | 523.6771400002908 | 524.3546280003648 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |

- Validator coverage: 17 declared, 17 invoked, 120 responses checked
## Database profile
- collected: True
- database: postgresql+asyncpg://jobindex:***@127.0.0.1:55434/jobindex_benchmark_disposable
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