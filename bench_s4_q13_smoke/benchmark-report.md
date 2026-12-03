# S4-D Search Performance Benchmark Report

Run at: 2026-12-03T05:01:18.547432+00:00
Status: smoke_complete
Base URL: http://127.0.0.1:8013
p95 target: 300.0 ms
Warm-up: 1, Measured: 3
Concurrency levels: [1, 8]

## Results

| workload | concurrency | p50_ms | p95_ms | p99_ms | errors | timeouts | p95<300ms | validations_run | validation_failures | pages_fetched | depth_reached | duplicate_identity_count | excluded_url_hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_unfiltered_newest_jobs | 1 | 156.5303999959724 | 261.3361200026702 | 270.6521840032656 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 1_unfiltered_newest_jobs | 8 | 164.7823000093922 | 169.99545996950474 | 170.45885196595918 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 1 | 117.64869999024086 | 120.36778000183403 | 120.60947600286454 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 8 | 168.2264999981271 | 168.35790000332054 | 168.36958000378218 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 1 | 251.13530000089668 | 310.0863800063962 | 315.32647600688506 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 8 | 243.39170000166632 | 249.92695999681018 | 250.50787199637853 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 1 | 4885.0805000110995 | 5655.608839992783 | 5724.100247991155 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 8 | 7336.72989999468 | 7337.400399992475 | 7337.459999992279 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 1 | 127.83729999500792 | 200.77186000125948 | 207.25493200181518 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 8 | 168.67749999801163 | 170.30109999759588 | 170.44541999755893 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 1 | 113.42989999684505 | 116.20406000874937 | 116.45065200980753 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 8 | 177.48819998814724 | 195.72436002199538 | 197.3453520250041 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 1 | 123.31660000199918 | 132.13623997289687 | 132.92020797031 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 8 | 175.15199999616016 | 314.75513999466784 | 327.1643079945352 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 1 | 109.90920000767801 | 299.6707800106378 | 316.5384760109009 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 8 | 227.9084000037983 | 232.4733799789101 | 232.8791559766978 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 1 | 110.70350000227336 | 113.12936000758782 | 113.34499200806022 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 8 | 190.3870999958599 | 194.16584000864532 | 194.5017280097818 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 1 | 116.99709999084007 | 297.96424000523984 | 314.0502080065198 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 8 | 312.8273999900557 | 317.8346400061855 | 318.27972800761927 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 1 | 487.0835000037914 | 534.9919400061481 | 539.2504680063576 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 8 | 646.9217999983812 | 648.9815400185762 | 649.1646280203713 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 12_deep_keyset_pagination | 1 | 113.68504999700235 | 262.4651800033462 | 279.36351600583293 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 12_deep_keyset_pagination | 8 | 106.40900000726106 | 144.15222497918876 | 150.15220497414703 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 1 | 114.39365000114776 | 202.7246399935393 | 217.2593279911962 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 8 | 114.99054999876535 | 271.2999950104859 | 297.2056790126953 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 1 | 83.5506000003079 | 88.55658000684343 | 89.00155600742437 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 8 | 119.13550000463147 | 123.95013999484945 | 124.37810799397994 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 15_approved_source_directory_pagination | 1 | 82.63535000151023 | 125.78697499629925 | 132.21731499637826 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 15_approved_source_directory_pagination | 8 | 80.98299999255687 | 83.8919999951031 | 84.33047999278642 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 16_coverage_endpoint | 1 | 45.25380000995938 | 54.539279991877265 | 55.364655990269966 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 16_coverage_endpoint | 8 | 54.70559999230318 | 56.860020000021905 | 57.051524000708014 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 1 | 82.50219999172259 | 285.4932400165126 | 303.5368880187161 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 8 | 113.53020000387914 | 124.23245998215862 | 125.1837719802279 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |

- Validator coverage: 17 declared, 17 invoked, 120 responses checked
## Database profile
- collected: False
- database: None
- server_version: None
- table_sizes: {}
- index_sizes: {}
- settings: {}
- error: JOBINDEX_SEARCH_DATABASE_URL not set

## Notes
- Actual benchmark execution is pending CI (no local PostgreSQL 16 / Docker on this Windows development machine).
- Workload 6 (trigram company fallback) queries a misspelled company value ("acme cor") with no exact eligible match; the route resolves exact first (empty) then falls back to trigram similarity over the public HTTP API. Exact and fuzzy results are never matched together.
- Rate limiting is benchmark-only (server-side high-capacity limiter); production fail-closed behaviour is preserved.
- Keyset pagination is inherently sequential per cursor walk: the reported concurrency applies across repeated walks, not within one walk. `throughput_rps` uses measured wall-clock elapsed time, so it does not overstate throughput when requests overlap.
- Smoke mode verifies functionality with scaled request counts and pagination depth; it does not assert the full-scale p95 target.