# S4-D Search Performance Benchmark Report

Run at: 2026-12-03T05:32:15.689788+00:00
Status: smoke_complete
Base URL: http://127.0.0.1:8015
p95 target: 300.0 ms
Warm-up: 1, Measured: 3
Concurrency levels: [1, 8]

## Results

| workload | concurrency | p50_ms | p95_ms | p99_ms | errors | timeouts | p95<300ms | validations_run | validation_failures | pages_fetched | depth_reached | duplicate_identity_count | excluded_url_hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_unfiltered_newest_jobs | 1 | 97.69929999310989 | 102.31251999503002 | 102.7225839952007 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 1_unfiltered_newest_jobs | 8 | 151.6605999931926 | 154.53033999947365 | 154.78542800003197 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 1 | 101.28099999565165 | 112.07362000714056 | 113.0329640081618 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 8 | 157.17189999122638 | 158.8642600167077 | 159.0146920189727 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 1 | 164.6764000033727 | 243.6541000031866 | 250.67434000317007 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 8 | 224.65539998665918 | 225.00460000010207 | 225.035640001297 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 1 | 4404.837200010661 | 4450.43624000391 | 4454.48948800331 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 8 | 6809.664499989594 | 6812.962100005825 | 6813.255220007268 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 1 | 102.99769999983255 | 194.55469999520574 | 202.69309999479447 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 8 | 153.3079000073485 | 160.93738000490703 | 161.61555600469 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 1 | 106.46949999500066 | 111.40167998964898 | 111.84009598917328 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 8 | 179.55930001335219 | 184.87451999098994 | 185.34698398900218 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 1 | 111.8337999942014 | 120.96556001051795 | 121.77727201196831 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 8 | 183.25389998790342 | 184.03924002195708 | 184.10904802498408 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 1 | 102.92299999855459 | 107.40572000213433 | 107.80418400245253 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 8 | 188.04169999202713 | 316.483760002302 | 327.9008320032153 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 1 | 107.49869998835493 | 146.55599998950493 | 150.02775998960715 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 8 | 160.0336999981664 | 163.7685200170381 | 164.10050401871558 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 1 | 103.62420001183636 | 309.29454000724945 | 327.5763480068417 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 8 | 225.62789999938104 | 225.74238000670448 | 225.75255600735545 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 1 | 140.53649999550544 | 144.27744000859093 | 144.60996800975408 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 8 | 178.1665000016801 | 341.55430000682827 | 356.0776600072859 | 0 | 0 | False | 3 | 0 | 0 | 0 | 0 | 0 |
| 12_deep_keyset_pagination | 1 | 98.40909999911673 | 184.02742999605834 | 198.16916599636897 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 12_deep_keyset_pagination | 8 | 98.71364999708021 | 108.9069399946311 | 110.2194679940294 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 1 | 102.27684999699704 | 189.62462499839603 | 204.28052499817568 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 8 | 96.65995000250405 | 101.2293550054892 | 101.56219100550516 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 1 | 186.47849999251775 | 192.7001999836648 | 193.25323998287786 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 8 | 96.53760000946932 | 271.30680000409484 | 286.8418400036171 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 15_approved_source_directory_pagination | 1 | 76.66869999957271 | 82.45241499389522 | 83.3896029915195 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 15_approved_source_directory_pagination | 8 | 76.85374999709893 | 77.83037999397493 | 77.91863599370117 | 0 | 0 | True | 6 | 0 | 6 | 2 | 0 | 0 |
| 16_coverage_endpoint | 1 | 38.66639999614563 | 43.85202000848949 | 44.31296400958672 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 16_coverage_endpoint | 8 | 55.609700008062646 | 57.10946000763215 | 57.242772007593885 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 1 | 78.78060000075493 | 78.82272000715602 | 78.82646400772501 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 8 | 108.69239999738056 | 111.90035998588428 | 112.18551198486239 | 0 | 0 | True | 3 | 0 | 0 | 0 | 0 | 0 |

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