# S4-D Search Performance Benchmark Report

Run at: 2026-12-03T04:06:16.638564+00:00
Status: smoke_complete
Base URL: http://127.0.0.1:8012
p95 target: 300.0 ms
Warm-up: 1, Measured: 3
Concurrency levels: [1, 8]

## Results

| workload | concurrency | p50_ms | p95_ms | p99_ms | errors | timeouts | p95<300ms | validations_run | validation_failures | pages_fetched | depth_reached | duplicate_identity_count | excluded_url_hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_unfiltered_newest_jobs | 1 | 147.87820000492502 | 275.989599985769 | 287.37727998406626 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 1_unfiltered_newest_jobs | 8 | 201.29880000604317 | 204.6831600018777 | 204.98399200150743 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 1 | 138.63030000356957 | 166.67303997965064 | 169.1657279775245 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 8 | 243.20250000164378 | 368.61515999480616 | 379.7629519941984 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 1 | 182.8492000058759 | 183.58755999652203 | 183.65319199569058 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 8 | 229.2756999959238 | 394.13374001160264 | 408.7877880129963 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 1 | 4741.100499988534 | 5299.531600018963 | 5349.169920021668 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 8 | 7474.456800002372 | 7479.702720002388 | 7480.169024002389 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 1 | 104.80459999234881 | 123.91357999294996 | 125.6121559930034 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 8 | 176.59350000030827 | 177.19560000114143 | 177.2491200012155 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 1 | 114.80660000233911 | 118.93472000374459 | 119.30166400386952 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 8 | 196.58740000159014 | 327.1217799920123 | 338.72483599116094 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 1 | 126.13010000495706 | 310.42814000102226 | 326.8101880006725 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 8 | 181.46430001070257 | 182.20931999967434 | 182.27554399869405 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 1 | 1184.698400000343 | 1263.4926800179528 | 1270.4966160195181 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 8 | 1773.824700008845 | 1776.846000016667 | 1777.1145600173622 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 1 | 110.86829999112524 | 188.25300001481082 | 195.1316400169162 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 8 | 184.5579000073485 | 186.74723999283742 | 186.94184799154755 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 1 | 108.32420000224374 | 217.6812200108543 | 227.4018440116197 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 8 | 168.52319998724852 | 168.8428800116526 | 168.87129601382185 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 1 | 397.8776000003563 | 409.2334400047548 | 410.2428480051458 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 8 | 603.9315999951214 | 607.3559200071031 | 607.6603040081682 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 12_deep_keyset_pagination | 1 | 106.12514999957057 | 132.82040501144365 | 137.0046410134819 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 12_deep_keyset_pagination | 8 | 103.68444999767235 | 111.23842999368208 | 112.18544599279994 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 1 | 106.00110000086715 | 275.8792050080956 | 304.49344100925373 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 8 | 102.82290000031935 | 272.4673750140937 | 301.1577150161611 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 1 | 83.28839999740012 | 186.507420023554 | 195.6824440258788 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 8 | 117.78090000734664 | 118.71149999496993 | 118.79421999386977 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 15_approved_source_directory_pagination | 1 | 82.7080000017304 | 247.91019001349923 | 273.09635801721015 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 15_approved_source_directory_pagination | 8 | 78.5134499965352 | 82.11746000743005 | 82.49445200955961 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 16_coverage_endpoint | 1 | 40.05850000248756 | 41.41983999579679 | 41.54084799520206 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 16_coverage_endpoint | 8 | 67.50160000228789 | 69.37701998103876 | 69.54372397914995 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 1 | 80.90470000752248 | 85.98123997508083 | 86.43248797219712 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 8 | 118.65140000008978 | 122.11226000217721 | 122.41989200236276 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |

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