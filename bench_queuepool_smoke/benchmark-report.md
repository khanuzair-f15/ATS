# S4-D Search Performance Benchmark Report

Run at: 2026-12-03T15:05:57.248425+00:00
Status: smoke_complete
Base URL: http://127.0.0.1:8000
p95 target: 300.0 ms
Warm-up: 1, Measured: 3
Concurrency levels: [1, 8]

## Results

| workload | concurrency | p50_ms | p95_ms | p99_ms | errors | timeouts | p95<300ms | validations_run | validation_failures | pages_fetched | depth_reached | duplicate_identity_count | excluded_url_hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_unfiltered_newest_jobs | 1 | 47.44659999960277 | 70.094020000397 | 72.10712400046759 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 1_unfiltered_newest_jobs | 8 | 231.964099999459 | 232.34786000102758 | 232.38197200116701 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 1 | 77.67069999863452 | 82.3543000027712 | 82.7706200031389 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 8 | 200.1271999997698 | 206.20345999996061 | 206.74357199997758 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 1 | 98.01789999983157 | 99.14343999844277 | 99.24348799831932 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 8 | 150.02719999938563 | 154.81268000003183 | 155.23805600008927 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 1 | 5007.036499999231 | 6839.891719998195 | 7002.812183998104 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 8 | 7729.777700000341 | 7729.79641999882 | 7729.798083998684 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 1 | 46.017200000278535 | 47.045179999258835 | 47.136555999168195 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 8 | 92.12880000086443 | 93.64637999860861 | 93.78127599840809 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 1 | 45.39509999995062 | 48.39335999931791 | 48.65987199926167 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 8 | 139.73670000086713 | 144.77867999994487 | 145.2268559998629 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 1 | 42.327399998612236 | 63.166900000942405 | 65.01930000114953 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 8 | 85.62359999996261 | 91.6600800017477 | 92.19665600190638 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 1 | 44.38979999940784 | 156.36005999949703 | 166.31297199950495 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 8 | 79.7113000007812 | 86.52771999877586 | 87.13362399859761 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 1 | 37.13210000023537 | 39.82111999903282 | 40.06014399892592 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 8 | 82.40680000017164 | 82.57960000300955 | 82.5949600032618 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 1 | 40.21579999971436 | 143.42132000165293 | 152.59514400182525 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 8 | 79.81119999931252 | 85.77693999941403 | 86.30722799942305 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 1 | 301.4261999996961 | 313.02252000168664 | 314.0533040018636 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 8 | 717.6772000002529 | 718.0893999990076 | 718.1260399988969 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 12_deep_keyset_pagination | 1 | 43.92939999979717 | 173.20634999741742 | 191.52310999685142 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 12_deep_keyset_pagination | 8 | 39.17135000028793 | 54.23545999892667 | 56.61277199880715 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 1 | 41.11604999980045 | 148.57318000149462 | 165.51127600165273 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 8 | 38.83434999988822 | 51.748100001077546 | 53.432020001218916 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 1 | 22.530700000061188 | 23.817159999452997 | 23.931511999398936 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 8 | 33.22470000057365 | 36.02568000060273 | 36.27465600060532 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 15_approved_source_directory_pagination | 1 | 14.79635000032431 | 15.28190499966513 | 15.342300999636791 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 15_approved_source_directory_pagination | 8 | 15.843300000597083 | 128.34467500169922 | 147.2221350019936 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 16_coverage_endpoint | 1 | 6.646100000580191 | 6.907279998631566 | 6.930495998458355 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 16_coverage_endpoint | 8 | 13.259200000902638 | 16.251339999507763 | 16.517307999383775 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 1 | 18.829299999197247 | 21.512740001344355 | 21.75126800153521 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 8 | 35.63159999976051 | 38.13378000013472 | 38.356196000167984 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |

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