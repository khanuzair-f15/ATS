# S4-D Search Performance Benchmark Report

Run at: 2026-12-03T15:12:46.632765+00:00
Status: smoke_complete
Base URL: http://127.0.0.1:8000
p95 target: 300.0 ms
Warm-up: 1, Measured: 3
Concurrency levels: [1, 8]

## Results

| workload | concurrency | p50_ms | p95_ms | p99_ms | errors | timeouts | p95<300ms | validations_run | validation_failures | pages_fetched | depth_reached | duplicate_identity_count | excluded_url_hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_unfiltered_newest_jobs | 1 | 2052.1420999994007 | 2056.5893600014533 | 2056.9846720016358 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 1_unfiltered_newest_jobs | 8 | 2043.8859000005323 | 2044.175879998511 | 2044.2016559983313 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 1 | 2039.3604000000778 | 2071.6612200012605 | 2074.5324040013656 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 2_broad_keyword_search | 8 | 2053.325400000176 | 2053.7523599999986 | 2053.790311999983 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 1 | 2042.3190999990766 | 2070.462100001896 | 2072.9637000021467 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 3_selective_keyword_search | 8 | 2050.813100000596 | 2051.808859999801 | 2051.8973719997302 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 1 | 2057.5583999998344 | 2059.772399999565 | 2059.969199999541 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 4_relevance_ordering | 8 | 2050.9329000014986 | 2051.4383399997314 | 2051.4832679995743 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 1 | 2054.225599998972 | 2059.7807599995576 | 2060.2745519996097 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 5_exact_company_search | 8 | 2027.8696999994281 | 2028.4485800002585 | 2028.5000360003323 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 1 | 2038.8089999996737 | 2038.983960002588 | 2038.999512002847 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 6_trigram_company_fallback | 8 | 2043.6597999996593 | 2043.97876000221 | 2044.0071120024368 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 1 | 2041.2974999999278 | 2047.254059998886 | 2047.7835319987935 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 7_location_filtering | 8 | 2039.8485000005167 | 2040.1460400003998 | 2040.1724880003894 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 1 | 2050.5496000005223 | 2056.922679998388 | 2057.4891759981983 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 8_platform_filtering | 8 | 2049.6234000002005 | 2049.967020000622 | 2049.9975640006596 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 1 | 2034.5305999999255 | 2061.624560000564 | 2064.032912000621 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 9_remote_employment_type_filtering | 8 | 2048.7106000000495 | 2049.0466599985666 | 2049.076531998435 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 1 | 2048.607799999445 | 2052.017540001907 | 2052.320628002126 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 10_salary_filtering | 8 | 2052.2935000008147 | 2052.619839997351 | 2052.648847997043 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 1 | 2051.4502999994875 | 2054.5126400022127 | 2054.784848002455 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 11_combined_filters | 8 | 2042.6843999994162 | 2043.599340002038 | 2043.680668002271 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 12_deep_keyset_pagination | 1 | 2053.339699999924 | 2056.2241999974503 | 2056.4805999972305 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 12_deep_keyset_pagination | 8 | 2051.6181999992114 | 2061.2923000033334 | 2062.1522200036998 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 1 | 2049.287400001049 | 2062.3320000002423 | 2063.4915200001706 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 13_pagination_across_rejected_url_candidates | 8 | 2041.55560000072 | 2062.0718199970725 | 2063.895483996748 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 1 | 0 | 0 | 0 | 1 | 0 | True | 0 | 1 | 0 | 0 | 0 | 0 |
| 14_job_detail_multiple_source_occurrences | 8 | 0 | 0 | 0 | 1 | 0 | True | 0 | 1 | 0 | 0 | 0 | 0 |
| 15_approved_source_directory_pagination | 1 | 2040.635100000145 | 2058.5418599977857 | 2060.133571997576 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 15_approved_source_directory_pagination | 8 | 2044.0994999989925 | 2069.818080000914 | 2072.104176001085 | 3 | 0 | False | 0 | 2 | 3 | 1 | 0 | 0 |
| 16_coverage_endpoint | 1 | 2037.6897000005556 | 2064.598620000106 | 2066.990524000066 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 16_coverage_endpoint | 8 | 2051.905299998907 | 2052.147399999012 | 2052.1689199990215 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 1 | 2051.2612000002264 | 2061.5168799995445 | 2062.428495999484 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |
| 17_valid_search_zero_matching_results | 8 | 2059.454899999764 | 2059.825879998971 | 2059.8588559989003 | 3 | 0 | False | 0 | 1 | 0 | 0 | 0 | 0 |

- Validator coverage: 17 declared, 0 invoked, 0 responses checked
## Database profile
- collected: False
- database: postgresql+asyncpg://jobindex:***@127.0.0.1:55434/jobindex_benchmark_disposable
- server_version: None
- table_sizes: {}
- index_sizes: {}
- settings: {}
- error: ConnectionRefusedError: [WinError 1225] The remote computer refused the network connection

## Notes
- Actual benchmark execution is pending CI (no local PostgreSQL 16 / Docker on this Windows development machine).
- Workload 6 (trigram company fallback) queries a misspelled company value ("acme cor") with no exact eligible match; the route resolves exact first (empty) then falls back to trigram similarity over the public HTTP API. Exact and fuzzy results are never matched together.
- Rate limiting is benchmark-only (server-side high-capacity limiter); production fail-closed behaviour is preserved.
- Keyset pagination is inherently sequential per cursor walk: the reported concurrency applies across repeated walks, not within one walk. `throughput_rps` uses measured wall-clock elapsed time, so it does not overstate throughput when requests overlap.
- Smoke mode verifies functionality with scaled request counts and pagination depth; it does not assert the full-scale p95 target.