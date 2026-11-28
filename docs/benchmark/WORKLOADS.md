# Workload Inventory — S4-D Search Performance Verification

## Scope

The 17 required search workloads are benchmarked at concurrency levels 1 and 8.
Each workload uses realistic positive controls and verifies returned results for
correctness. No workload is run against an empty allowlist and claimed as
passing.

The benchmark app overrides the deny-by-default publication policy to approve
the single benchmark source (`greenhouse-benchmark-acme`) so publicly eligible
jobs exist. Workload 17 (zero results) uses a keyword that matches nothing.

## Workload list

| # | Workload | Request shape | Validates |
|---|----------|---------------|-----------|
| 1 | Unfiltered newest jobs | `GET /v1/jobs?sort=newest&limit=20` | Baseline listing, newest ordering, open status only |
| 2 | Broad keyword search | `GET /v1/jobs?q=engineer&sort=newest&limit=20` | Keyword matching over approved fields, recall |
| 3 | Selective keyword search | `GET /v1/jobs?q=Niche+Role+001&sort=newest&limit=20` | Rare-term selectivity |
| 4 | Relevance ordering | `GET /v1/jobs?q=engineer&sort=relevance&limit=20` | DB relevance ranking, keyset with rank |
| 5 | Exact company search | `GET /v1/jobs?company=acme+corp&sort=newest&limit=20` | Exact `company_normalized` match |
| 6 | Trigram company fallback | `GET /v1/jobs?company=acme+cor&sort=newest&limit=20` | Misspelled company value with no exact eligible match; route resolves exact (empty) then falls back to trigram similarity over the public HTTP API. Validates eligible fuzzy match (`acme corp`), excludes exact match on the misspelled value and unrelated companies. No public `company_mode` parameter; mode is resolved internally and carried in the signed cursor. |
| 7 | Location filtering | `GET /v1/jobs?location=Berlin&sort=newest&limit=20` | Trigram + FTS location matching |
| 8 | Platform filtering | `GET /v1/jobs?platform=greenhouse&sort=newest&limit=20` | Platform EXISTS filter via eligible occurrences |
| 9 | Remote + employment-type filtering | `GET /v1/jobs?remote=hybrid&employment_type=full_time&sort=newest&limit=20` | Composite enum filtering |
| 10 | Salary filtering | `GET /v1/jobs?salary_min=70000.00&salary_currency=USD&salary_period=year&sort=newest&limit=20` | Salary floor (currency+period, non-estimated) |
| 11 | Combined filters | `q=engineer&location=Berlin&remote=hybrid&employment_type=full_time&salary_min=70000.00&salary_currency=USD&salary_period=year` | Combined filter selectivity |
| 12 | Deep keyset pagination | Page 1→50 via `next_cursor`, `limit=20` | Cursor continuation, no duplicates, deep scan |
| 13 | Pagination across rejected URL candidates | Page walk with invalid-URL candidates interspersed | URL-aware pagination skips invalid candidates, `next_cursor` never null prematurely |
| 14 | Job detail with multiple source occurrences | `GET /v1/jobs/{id}` for a job with multiple occurrences | Detail projection, occurrence attribution, apply_url eligibility |
| 15 | Approved source-directory pagination | `GET /v1/sources?platform=greenhouse&limit=20` | Source listing under deny-by-default allowlist |
| 16 | Coverage endpoint | `GET /v1/coverage` | Coverage report shape and constants |
| 17 | Valid search with zero matching results | `GET /v1/jobs?q=zzzxxxyyynonexistentjobquery&sort=newest&limit=20` | Empty result set returns HTTP 200, not error |

## Correctness checks

- Workload 1: every returned job has `status == "open"`.
- Workload 2: every returned job's title or company contains the keyword.
- Workload 5: every returned job's `company_normalized == "acme corp"`.
- Workload 6: nonempty results; every returned job's `company_normalized == "acme corp"` (the eligible fuzzy match); no job matches the misspelled query exactly or the unrelated company.
- Workload 12: no duplicate job ids across pages; newest-first order preserved.
- Workload 17: `jobs == []` and `total_returned == 0`, HTTP 200.

## Cursor / pagination parameters documented

For every paginated workload the benchmark records: request limit, filter
parameters, and cursor depth (number of pages walked).

## Dated change history

- 2026-11-28: Initial workload inventory for S4-D.
