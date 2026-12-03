# S4-D Search Performance Benchmark Report

Run at: 2026-12-03T05:49:55.430931+00:00
Status: smoke_complete
Base URL: http://127.0.0.1:8016
p95 target: 300.0 ms
Warm-up: 1, Measured: 3
Concurrency levels: [1, 8]

## Results

| workload | concurrency | p50_ms | p95_ms | p99_ms | errors | timeouts | p95<300ms | validations_run | validation_failures | pages_fetched | depth_reached | duplicate_identity_count | excluded_url_hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_unfiltered_newest_jobs | 1 | 672.6572000043234 | 674.2574000090826 | 674.3996400095057 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 1_unfiltered_newest_jobs | 8 | 676.591900002677 | 715.901739988476 | 719.3959479872137 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 1 | 670.3988999943249 | 672.5504400063073 | 672.7416880073724 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 8 | 756.8385000049602 | 761.2071000039577 | 761.5954200038686 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 1 | 738.7816999980714 | 742.9670599900419 | 743.3390919893282 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 8 | 752.2886999940965 | 759.056520005106 | 759.6581040060846 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 1 | 4975.178599997889 | 5041.61875997961 | 5047.5245519779855 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 8 | 7409.552700002678 | 7436.46810001228 | 7438.860580013134 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 1 | 674.3298000073992 | 849.456119997194 | 865.0229039962869 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 8 | 701.9706999999471 | 705.8950599952368 | 706.2438919948181 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 1 | 746.0713000036776 | 896.3653599726968 | 909.7248319699429 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 8 | 796.8880000116769 | 802.3558599990793 | 802.8418919979595 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 1 | 682.1076000051107 | 696.7894800065551 | 698.0945360066835 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 8 | 717.0856000011554 | 721.2178600078914 | 721.5851720084902 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 1 | 740.068600003724 | 881.1335200007306 | 893.6726240004646 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 8 | 813.0208000075072 | 837.4743399734143 | 839.6479879703838 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 1 | 668.6489999992773 | 681.32586000429 | 682.4526920047356 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 8 | 708.5344999941299 | 714.6919400198385 | 715.2392680221237 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 1 | 682.2960999998031 | 843.4535199950915 | 857.7786239946727 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 8 | 747.6535000023432 | 757.7124399802415 | 758.6065679782769 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 1 | 697.2596999985399 | 729.6190199966077 | 732.4954039964359 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 8 | 717.9436000005808 | 751.499199992395 | 754.4819199916674 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 12_deep_keyset_pagination | 1 | 661.9999500035192 | 677.3128550092224 | 679.2030510108452 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 12_deep_keyset_pagination | 8 | 662.2488499997417 | 680.4386799958593 | 682.653255994228 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 1 | 658.2147999943118 | 680.7134799761116 | 683.2651759704459 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 8 | 665.174850000767 | 813.5321500136342 | 831.5073100176232 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 1 | 559.4300999946427 | 564.9672599858604 | 565.4594519850798 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 8 | 561.1572000052547 | 576.8087400036165 | 578.1999880034709 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 15_approved_source_directory_pagination | 1 | 516.6701999987708 | 687.8149349897285 | 715.9985869881348 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 15_approved_source_directory_pagination | 8 | 511.10890000563813 | 519.1985349818424 | 520.0065869781247 | 0 | 0 | False | 6 | 0 | 6 | 2 | 0 | 0 |
| 16_coverage_endpoint | 1 | 251.627700010431 | 256.6104599973187 | 257.05337199615315 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 16_coverage_endpoint | 8 | 264.6275000006426 | 431.76271998963784 | 446.61918398865964 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 1 | 612.8045999939786 | 614.0953800000716 | 614.2101160006132 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 8 | 510.8207000012044 | 518.8389799994184 | 519.5517159992596 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |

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