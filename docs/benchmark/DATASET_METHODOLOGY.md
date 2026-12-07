# Dataset Methodology — S4-D Synthetic Job Generation

## Scope

Exactly **500,000 physical synthetic job records** are generated in a disposable
PostgreSQL 16 database. 500,000 physical records is NOT the same as 500,000
publicly visible jobs: only records passing the deny-by-default publication
policy count as publicly eligible.

## Reproducibility

- Fixed seed via `JOBINDEX_BENCHMARK_SEED` (default `20261128`).
- Python `random.Random(seed)` drives all distributions, so every run produces
  byte-identical data for the same seed.
- Reported distributions are deterministic.

## Fail-closed safety

The generator (`scripts/benchmark/generate_dataset.py`) refuses to run unless
`JOBINDEX_BENCHMARK_DATABASE=disposable` is set. It never connects to staging or
production Supabase and makes no real extraction or external platform requests.

## Schema and constraints

- Existing migrations are applied (`alembic upgrade 0021_search_rate_limit_bucket`; never bare `upgrade head` — retired `0018_task_e_eligibility_flag` is a second head by design) before generation.
- All existing indexes are preserved; no new indexes or migrations are created.
- All integrity constraints and deferred triggers are honoured (open jobs must
  have live occurrences, one canonical per cluster, salary range validity,
  country/ISO code checks, etc.). Nothing is bypassed or permanently weakened.
- Bulk loading uses PostgreSQL `COPY` for efficiency within a single transaction.

## Credential tiers

- **Seeding/admin writes** use `JOBINDEX_DATABASE_URL` (jobindex user): creates
  sources, jobs, occurrences; provisions the `search_reader` role.
- **Benchmark search path** reads as `search_reader` via
  `JOBINDEX_SEARCH_DATABASE_URL` (read-only, column-restricted, 10s statement
  timeout). Separate fixture-seeding and restricted search credentials.

## Source and publication model

- The 78-platform registry from migration `0002_seed_platforms` is preserved
  exactly (verified: `COUNT(*) FROM platform = 78`).
- One benchmark source (`greenhouse-benchmark-acme`, platform `greenhouse`,
  tenant `benchmark-acme`) is **approved** for publication inside this isolated
  environment only — publication approval exists only inside the benchmark,
  never in production.
- 25 restricted sources per platform across several platforms are created but
  **not** approved; jobs on them are excluded from public results.
- A URL security policy is registered for the benchmark source
  (`boards.greenhouse.io`, HTTPS, `/acme/jobs/` path prefix) so its application
  URLs validate.

## Distributions

| Attribute | Distribution |
|-----------|-------------|
| Job titles | ~90 titles; common ("Software Engineer", "Senior Software Engineer", "Product Manager") weighted high; 80 niche roles weighted low |
| Companies | ~140 companies; 10 common weighted high, 120 rare weighted 1 |
| Locations/countries | ~23 real cities across 10 countries + "Remote", plus 60 rare townships |
| Remote / hybrid / onsite | remote 30%, hybrid 40%, onsite 30% |
| Employment type | full_time 60%, part_time 15%, contract 15%, temporary 5%, internship 3%, volunteer 1%, per_diem 1% |
| Salary | known 45%, partially known 5%, estimated 20%, unknown 30% (EUR/USD/GBP; year period) |
| Posting dates | Skewed toward recent within last 180 days (exponential distribution) |
| Status | open 70%, stale 20%, closed 10% |
| Canonical / non-canonical | canonical 80%, non-canonical 20% |
| Cluster membership | ~15% of canonical jobs clustered; non-canonical jobs may join clusters as duplicates |
| Occurrences per job | 1 (55%), 2 (30%), 3 (15%); ~30% of multi-occurrence jobs span multiple sources |
| Source attribution | 75% of jobs on the approved source; 25% on restricted sources |
| Application URLs | ~85% valid on approved source; invalid URLs use wrong host/path/scheme |

## Publicly eligible job count

After generation the script reports:
- `target_job_count`: 500,000
- `publicly_eligible_jobs`: count of open + canonical + approved-source-origin jobs with at least one eligible live occurrence
- `publicly_eligible_ratio`: publicly eligible / 500,000

This is reported in the generator's JSON output and in the benchmark results.

## Verification

The generator verifies the platform count is exactly 78 before loading and exits
non-zero otherwise, protecting the 78-platform registry invariant.

## Dated change history

- 2026-11-28: Initial dataset methodology for S4-D.
