# scripts/benchmark — S4-D Large-Scale Search Performance Benchmark

## Purpose

Contains the benchmark implementation for **S4-D — Large-Scale Search Performance
Verification**: dataset generation (exactly 500,000 reproducible synthetic job
records) and the HTTP benchmark runner for the 17 required search workloads at
concurrency levels 1 and 8.

This directory holds only benchmark tooling. No production code, no frontend, no
app or web creation, and no changes to the original ATS or S3 worktrees.

## Files

| File | Purpose |
|------|---------|
| `generate_dataset.py` | Fixed-seed generator for 500,000 synthetic job records via PostgreSQL COPY. Provisions the least-privilege `search_reader` role, verifies the 78-platform registry, and reports exact distributions plus publicly eligible job counts. |
| `config.py` | Shared benchmark source contract plus `native_postgres_dsn()` (SQLAlchemy URL to native asyncpg DSN at connection boundaries) and `redact_secrets()` for diagnostics. |
| `benchmark_app.py` | Benchmark-only FastAPI entrypoint: restricted publication policy, high-capacity benchmark limiter, loopback-only reset endpoint, and `/readyz` bound to the search database. |
| `run_benchmark.py` | HTTP benchmark runner: 17 workloads x concurrency (1, 8); 20 warm-up + 100 measured requests each; p50/p95/p99/min/max/mean, wall-clock throughput, errors, timeouts; correctness validation; JSON + CSV + report output. |
| `README.md` | This file. |

## Credential tiers (safety)

- **Seeding/admin writes** use `JOBINDEX_DATABASE_URL` (jobindex user) — creates sources, jobs, occurrences; provisions `search_reader`.
- **Benchmark search path** reads as `search_reader` via `JOBINDEX_SEARCH_DATABASE_URL` (read-only, column-restricted, 10s statement timeout).

The generator is **fail-closed**: it refuses to run unless `JOBINDEX_BENCHMARK_DATABASE=disposable` is set. It never connects to staging or production Supabase and makes no real extraction or external platform requests.

Both credential URLs stay driver-qualified (`postgresql+asyncpg://...`) for SQLAlchemy/Alembic. Only native `asyncpg.connect()` boundaries call `native_postgres_dsn()`, which strips the driver suffix while preserving host, port, database, credentials and query options. Invalid URLs fail closed and never echo credentials.

## Environment requirements

- PostgreSQL 16 (disposable, e.g. a GitHub Actions `postgres:16` service container)
- Python 3.12 with the `jobindex` package installed (`pip install -e ".[dev]"`)
- `asyncpg` (already a project dependency)
- The migration-applied schema (`alembic upgrade 0020_retire_0018` must have run — the
  accepted head; bare `head` is ambiguous across the 0018/0019 branches; the
  78-platform registry from migration `0002_seed_platforms` is preserved)

## Running locally (when PostgreSQL is available)

```bash
# 1. Apply migrations (seeds the 78-platform registry)
alembic upgrade 0020_retire_0018

# 2. Generate the benchmark dataset (fail-closed, disposable only)
JOBINDEX_BENCHMARK_DATABASE=disposable \
JOBINDEX_BENCHMARK_SEED=20261128 \
python -m scripts.benchmark.generate_dataset

# 3. Start the benchmark API (development app factory, rate limiter in local mode)
JOBINDEX_SEARCH_DATABASE_URL=postgresql+asyncpg://search_reader:search_reader@localhost:5432/jobindex \
JOBINDEX_SEARCH_CURSOR_SECRET=benchmark-cursor-secret-do-not-use-in-production \
JOBINDEX_SEARCH_LIMITER_MODE=local \
uvicorn scripts.benchmark.benchmark_app:app --host 127.0.0.1 --port 8000

# 4. Run the benchmark
python -m scripts.benchmark.run_benchmark --base-url http://127.0.0.1:8000 --out-dir benchmark_out
```

`benchmark_app.py` is the benchmark-only FastAPI entrypoint. It publishes only
approved benchmark sources in this isolated process, installs a high-capacity
in-memory limiter, restricts the rate-limiter reset endpoint to loopback clients,
and binds `/readyz` to the restricted search database.

Public search routes are mounted under `/v1`:
`GET /v1/jobs`, `GET /v1/jobs/{id}`, `GET /v1/sources`, and `GET /v1/coverage`.
The benchmark-only `POST /__benchmark/reset-rate-limiter` intentionally remains
at the root path and is not a public API route.

## Rate-limit configuration

The development app factory uses an in-memory limiter (limit=60 per 60s window,
keyed by client host). Because the benchmark server runs in a separate uvicorn
process, resetting a limiter object inside the HTTP **client** process has no
effect on the server. To avoid this measurement-integrity defect:

- `scripts/benchmark/benchmark_app.py` installs an explicitly configured
  benchmark-only rate limiter whose capacity is set by
  `JOBINDEX_SEARCH_RATE_LIMIT` (default 100,000 requests/minute), sufficient for
  the full measurement protocol. This is benchmark-only; the production
  fail-closed boundary in `jobindex.api.rate_limit.get_rate_limiter` is untouched.
- `scripts/benchmark/run_benchmark.py` resets the limiter in the **server**
  process via the benchmark-only `POST /__benchmark/reset-rate-limiter` endpoint
  before each warm-up and measurement phase. Production fail-closed behaviour is
  preserved.

## Dataset generation safety

`scripts/benchmark/generate_dataset.py` is fail-closed:

- Refuses to run unless `JOBINDEX_BENCHMARK_DATABASE=disposable`.
- Rejects any database host that is not loopback and not explicitly authorized
  via `JOBINDEX_BENCHMARK_AUTHORIZED_HOST`; Supabase hosts are always rejected.
- Connects only to the explicitly-named disposable database (CI:
  `jobindex_benchmark_disposable`), never the S1 `jobindex` database.
- Asserts no existing job inventory before seeding (fresh migration-applied
  schema).
- Uses separate write (jobindex admin) and restricted read (search_reader)
  credential tiers. The search role never sees `source.config` or other private
  columns.
- Never uses production secrets and never accesses live Supabase.

Disposable smoke-test mode: set `JOBINDEX_BENCHMARK_SMOKE_TEST=1` to load a
small (2,000-record) dataset into the isolated smoke database and run the same 17
workload validators through the runner with scaled counts (1 warm-up, 3 measured
requests, pagination depth 2). Smoke mode keeps concurrency levels (1, 8) and
functionality gates but does not assert the full-scale p95 < 300 ms target. The
full benchmark remains exactly 500,000 records with the documented protocol.

## Measurement correctness (Q27, Q26-R04)

Percentiles use inclusive linear interpolation and always lie within
the observed sample range `[min, max]` (n=0 → null, n=1 → the sample).
Each result row records the actual peak in-flight concurrency
(`max_in_flight`; paginated walks record 1), preserves raw
`samples_ms` with `sample_statuses`/`sample_errors` (timeouts and
errors are included in latency sets, never excluded to manufacture
passing latency), and carries `acceptance_eligible` (not smoke,
≥100 measured requests, ≥100 samples). The report records
`measurement_kind`, `run_label` (`JOBINDEX_BENCHMARK_RUN_LABEL`),
`timing_scope: http_end_to_end` and `percentile_method`. Smoke output
is functional evidence only and is never acceptance evidence.
Supersession: Q22–Q26 runner smoke p95s used exclusive-quantiles
extrapolation on 3 samples and may exceed the observed maximum; no
acceptance verdict rested on them, and their raw samples were not
preserved, so they cannot be recomputed.

## Output

- `benchmark-results.json` — machine-readable full or smoke report; failures
  write a `status: "partial"` report with redacted exception diagnostics
- `benchmark-results.csv` — per-workload, per-concurrency summary
- `query-plans.txt` — restricted-role `EXPLAIN` plans
- `benchmark-report.md` — human-readable acceptance/failure summary
- `dataset-distribution.json` — per-category dataset distribution
  (written via `JOBINDEX_BENCHMARK_DISTRIBUTION_OUT`)

`throughput_rps` uses measured wall-clock elapsed time, so overlapping requests
at concurrency 8 are not reported as if they were serial. Keyset pagination is
inherently sequential within one cursor walk; the reported concurrency applies
across repeated walks, not inside a single walk.

## Workload correctness notes (verified by code inspection)

- All 17 workloads are defined in `run_benchmark.py`. Relevance sorting
  requires a non-empty `q` (enforced by `SearchParams`).
- Workload 6 (`6_trigram_company_fallback`) queries a misspelled company value
  (`acme cor`) with no exact eligible match; the route resolves exact first
  (empty) then falls back to trigram similarity over the public HTTP API. The
  validator requires a nonempty eligible fuzzy match (`acme corp`) and excludes
  both an exact match on the misspelled value and an unrelated company.
  `company_mode` is resolved internally (no public parameter) and carried in the
  signed cursor.
- Workload 15 (`15_approved_source_directory_pagination`) exercises
  `/sources` cursor pagination.

## Dated change history

- 2026-11-28: Created `scripts/benchmark/` with `generate_dataset.py`,
  `run_benchmark.py`, and this README for S4-D benchmark preparation.
- 2026-11-28 (S4-D.1): Corrected rate-limiter measurement integrity (server-side
  benchmark-only limiter + `/__benchmark/reset-rate-limiter` endpoint; removed
  ineffective client-process reset); added fail-closed database-safety checks
  (explicit disposable DB name, loopback/authorized host only, Supabase host
  rejection, no existing job inventory, separate write/read credentials);
  fixed dataset-integrity defects (closed-job closure evidence, guaranteed live
  occurrence per open job for the deferred liveness trigger, generated columns
  excluded from COPY); added `JOBINDEX_BENCHMARK_SMOKE_TEST` smoke-test mode and
  `dataset-distribution.json` output; marked workload 15 as paginated. Reported
  workload 6 trigram company fallback as an unresolved functional contract defect.
- 2026-11-28 (S4-D.2): Repaired the company-matching contract defect
  (`search_routes.py` hardcoded `company_mode="exact"`): exact match now
  precedes trigram fallback, the resolved mode is preserved across cursor pages,
  and exact/fuzzy results are never mixed. Workload 6 now genuinely reaches
  trigram fallback over the public HTTP API (misspelled company value,
  positive fuzzy-match validator, unrelated-company exclusion). Added offline
  HTTP and PostgreSQL regression tests and offline benchmark tests for WL 6.
- 2026-11-29 (S4-D.5): Benchmark entry points now use module execution
  (`python -m scripts.benchmark.generate_dataset` and
  `python -m scripts.benchmark.run_benchmark`) so relative `scripts.*` imports
  resolve from the repository root without `sys.path` changes. Corrected CI
  diagnostic SQL to use `alembic_version.version_num` and
  `information_schema.tables.table_name`.
- 2026-11-29 (S4-D.6): Native `asyncpg.connect()` boundaries now convert
  SQLAlchemy URLs to native DSNs without echoing credentials. Generator writes
  are transactional with staged foreign keys and approved application-path
  reconciliation. Public workload URLs use `/v1`, readiness probes the search DB,
  and reset is loopback-only. Added an isolated smoke gate, redacted diagnostics,
  wall-clock throughput, and partial-result artifacts on failure.
- 2026-11-29 (S4-D.7): Corrected the generator's weighted-selection contract so
  every distribution selects values instead of pretending the weight is part of
  the value. Common locations now use explicit weights (10 vs. 1 for rare
  townships). Added an offline regression that runs the real 2,000-record smoke
  generation path with only PostgreSQL I/O faked; it checks COPY row widths,
  types/enums, lifecycle/canonical invariants, approved fixture identities,
  workload-positive controls, reconciliation, and serialized distribution output.
  This is local DB-mocked evidence, not live PostgreSQL execution.
- 2026-11-29 (S4-D.9): Benchmark readiness supplies the restricted search probe as a callable. Each GET /readyz runs one SELECT 1 using the search credentials. Success returns 200 and a database failure returns 503.
- 2026-11-29 (S4-D.10): Flush buffered parent jobs immediately before every
  intermediate occurrence batch. The 10,000-row occurrence threshold can be
  crossed while fewer than 10,000 jobs have been COPYed; without the parent
  flush, real PostgreSQL rejects the child COPY via
  `job_occurrence_job_id_fkey`. Added an offline regression that runs the real
  generator over 11,000 jobs with the real threshold and a fake connection
  enforcing parent existence and COPY chronology, plus a disposable-PostgreSQL
  regression that rolls back its outer transaction. The 2,000-record smoke
  gate, 500,000-record target, 17 workloads, concurrency 1/8 and p95 target are
  unchanged.

## S4-D.11 diagnostic procedure (2026-11-29)

Branch pushes run the existing 2,000-job smoke protocol. For an approved scaling investigation, dispatch the workflow twice on the same commit and seed, first with `diagnostic-10000`, then with `diagnostic-50000`. Each dispatch receives a fresh PostgreSQL 16 service. Review both diagnostic artifacts before separately selecting `full`. Only that selection attempts the 500,000-job acceptance protocol.

Generator JSON lines report cumulative jobs generated, completed COPY batches and rows every 10,000 jobs. COPY counts are transaction-local until the commit completes. The final distribution records wall seconds for the generation loop excluding interleaved COPY, the three COPY targets, batched cluster assignments, eligibility reconciliation, commit including deferred checks, and post-commit ANALYZE. Compare seconds per job and the 50k/10k time ratio by phase. A start event without an end event identifies unfinished work. An interrupted commit has unknown duration; do not enter zero for it.

`sample_load.sh` samples the disposable service and runner about every 30 seconds. Compare changes in WAL bytes and requested/timed checkpoints, backend waits, COPY progress, table/index bytes, CPU, memory and disk. A checkpoint duration includes paced writing and cannot be subtracted from generator wall time. Keep the current checkpoint settings for the first comparison. Consider a separate disposable max_wal_size experiment only if requested checkpoints and write pressure coincide and disk headroom permits.

`profile_search.py` makes serial, untimed-for-acceptance ASGI calls to the real benchmark app on the restricted smoke database. It records physical connect, SQL driver wall time, repository wall time excluding SQL, FastAPI serialization and other ASGI time. Each captured SELECT is replayed separately with its original binds using read-only EXPLAIN (ANALYZE, BUFFERS). Replay warms caches and is separate from request timing. These samples do not include network transit or reproduce concurrency-eight contention.

Run 46195556268 completed the 17 smoke workloads. Each of the five ordinary search probes scheduled only three measured requests at the concurrency-eight setting, so at most three were in flight. The deferred row triggers in migration 0001 invoke a global open-job/live-occurrence anti-join once per triggering job or occurrence event. Cluster assignments also issue one UPDATE per assigned job. If commit dominates, investigate a separately reviewed affected-job liveness check with equivalent transaction and concurrency guarantees. If assignments dominate, compare a set-based update on disposable data. For search, compare platform membership and hydration plan loops, keyword vector construction, relevance sorting and duplicate occurrence reads before proposing production changes.

## S4-D.12 Phase 1 diagnostic infrastructure repair (2026-11-29)

Created `scripts/benchmark/diagnostic_init.sh` — common initialization for all diagnostic runs. Must be sourced before running sampler, generator, or profiler. Creates the output directory (`DIAGNOSTIC_ROOT`), exports it, and installs EXIT/INT/TERM/ERR traps that preserve partial evidence by killing tracked children and writing partial distribution JSON on interrupt.

Updated `scripts/benchmark/sample_load.sh` to require `DIAGNOSTIC_ROOT` (set by `diagnostic_init.sh`) and write to `${DIAGNOSTIC_ROOT}/postgres-runner.txt`. All sampler output is captured in the diagnostic artifact.

Updated `scripts/benchmark/generate_dataset.py` with signal handlers (SIGINT/SIGTERM) that write the partial `partial_distributions` to `JOBINDEX_BENCHMARK_DISTRIBUTION_OUT` before exiting. Progress updates now also update the in-memory partial distributions dict so interrupted runs leave evidence.

Updated `.github/workflows/s4-search-benchmark.yml`:
- Diagnostic load step now sources `diagnostic_init.sh` before starting sampler and generator, ensuring consistent `DIAGNOSTIC_ROOT` and trap handling.
- Profile step sources `diagnostic_init.sh` to write `search.jsonl` to the same diagnostic root.
- Full benchmark only runs on explicit `workflow_dispatch` with `mode=full` (no tag-triggered execution).
- Branch pushes run `smoke-only` matrix (no diagnostic/full on push).
- Added `shellcheck` validation for all `.sh` files.
- Added `actionlint` validation for workflow syntax.
- Diagnostic artifact upload path includes `search.jsonl`.

Added regression test `test_smoke_benchmark_p95_target` in `tests/benchmarks/test_benchmark_offline.py` verifying the p95 acceptance threshold logic and that all 17 workloads have validators.

## S4-D.13 Phase 2: Database Write Performance Optimization (2026-11-29)

Created migration `migrations/versions/0008_optimize_liveness_triggers.py`:

- **Replaced global-scan liveness trigger** with efficient indexed validation via `assert_open_jobs_have_live_occurrence_optimized(p_job_ids uuid[])` — only validates affected job IDs using `job_open_liveness` partial index.
- **Added DELETE coverage** on `job_occurrence` via row-level + statement-level trigger pair (`P03` fix).
- **Added parent-row locking (SELECT ... FOR UPDATE)** in deferred triggers to prevent write skew: concurrent deactivation of separate live occurrences of the same open job cannot both commit (`P12` fix).
- **Preserves DEFERRABLE INITIALLY DEFERRED** semantics for final-state validation.
- Downgrade restores original behavior.

Created migration `migrations/versions/0011_parent_live_occurrence_counter.py`:
- **Added parent-row `job.live_occurrence_count` counter** (backfilled from live occurrences) maintained atomically under the deferred liveness trigger — locking reads fetch the latest committed counter under REPEATABLE READ, preventing stale-snapshot write skew where an open job loses its final live occurrence (`P12` completion).
- **READ COMMITTED, REPEATABLE READ and SERIALIZABLE preserved**; deferred final-state validation and independent-job concurrency preserved; counter cannot silently diverge (maintained in the same transaction as the occurrence change).
- Downgrade restores the 0008 trigger functions and drops the counter column.

Updated `scripts/benchmark/generate_dataset.py`:
- **Optimized reconciliation query** — starts from `job_occurrence` (filtered by `is_live`) and joins to `job`, using `occurrence_job_live` and `job_open_liveness` partial indexes (`P40` fix).

Added regression tests:
- `tests/db/test_invariants.py`: `test_occurrence_delete_triggers_liveness`, `test_multiple_occurrence_changes_batch_validated`, `test_concurrent_deactivation_cannot_leave_open_job_without_live_occurrence` (write-skew with two independent connections), `test_liveness_only_validates_affected_jobs`.
- `tests/db/test_benchmark_generator.py`: `test_reconciliation_query_uses_efficient_plan` (EXPLAIN plan uses partial indexes), `test_reconciliation_queries_are_equivalent` (original vs optimized produce identical results), `test_liveness_trigger_only_scans_affected_jobs`.

Updated permanent problem register: P01, P03, P12, P40 marked as Phase 2 locally repaired (CI verification pending).

## S4-D Consolidated Backend Performance Repair — Stages B–H (2026-12-01)

Created migrations:
- `0012_hydration_indexes.py` — `job_occurrence_job` (unconditional, for candidate hydration joins) and `job_cluster_members` (non-canonical cluster member lookups) (P07/P43/P45).
- `0013_source_directory_indexes.py` — `occurrence_source_live_order` (ordered live-occurrence access path for the source directory LATERAL window) (P46).
- `0014_keyword_trgm_indexes.py` — `job_keyword_location_trgm`, `job_keyword_company_trgm` (raw trigram OR branches of the keyword predicate) (P23/P24/P30/P32).

Updated `scripts/benchmark/generate_dataset.py`:
- Stage B: Reconciliation rewritten set-based (job-driven + EXISTS, LIKE ANY prefix patterns, `live_occurrence_count > 0`).
- In-transaction `ANALYZE job, job_occurrence, source` before reconciliation fixes the stale-statistics BitmapAnd root cause (42s → 158ms at 50K).
- Env-gated in-transaction `EXPLAIN (ANALYZE, BUFFERS)` capture via `JOBINDEX_BENCHMARK_RECONCILE_PLAN_OUT`.

Updated `scripts/benchmark/run_benchmark.py`:
- Token-based keyword validator (`_validate_keyword_page`) — every query token must match the job's public text (faithful to `plainto_tsquery` AND-semantics; fixes false negative where `Niche Role 001` matched `Niche Role 077` in location `Township 001`).

Updated `scripts/benchmark/config.py`:
- Generator admin URL now comes from `get_settings().database_url` (env-driven, no hardcoded credentials/ports).

Updated `src/jobindex/db/search.py`:
- Visibility predicate split into two EXISTS branches (own + non-canonical cluster member) with direct uuid-array approval comparisons (`= ANY(uuid[])`).
- Hydration resolves visible target set once via `member_map` UNION (`job_pkey` + `job_cluster_members`).
- Duplicate occurrence hydration removed — route reuses repository-hydrated rows via `SearchResult.occurrences`.
- Bare boolean predicates (`is_live`, `is_canonical`) so partial index predicates are provable (the `IS TRUE` form defeated `occurrence_source_live_order`, `occurrence_job_live`, `job_sort`).
- LATERAL bounded candidate window per source (`_SOURCE_CANDIDATE_WINDOW = 32`) with exact per-source ordered scan fallback.

Updated `src/jobindex/api/search_routes.py`:
- Reuses repository-hydrated occurrences via `SearchResult.occurrences` instead of re-querying.

Updated `src/jobindex/db/models.py`:
- ORM declarations for all five new indexes; `SearchResult.occurrences` carries hydrated rows for route reuse.

Updated `tests/db/test_benchmark_generator.py`:
- Env-driven admin URL from `get_settings().database_url` (no hardcoded credentials/ports, CI port 5432 compatible).

Added four DB tests in `tests/db/test_search.py`:
- `test_source_directory_fallback_beyond_candidate_window` — 32 invalid URLs then a valid one at position 33; source listed with valid URL.
- `test_source_directory_excluded_when_no_valid_apply_url` — no valid occurrence; source excluded entirely.
- `test_source_directory_occurrence_via_cluster_member` — valid occurrence via cluster membership.
- `test_source_directory_pagination_order_no_duplicates` — 5 approved + 1 unapproved, limit=2 walked to exhaustion; keys strictly increasing, no duplicates, unapproved excluded.

Updated `tests/benchmarks/test_benchmark_offline.py`:
- In-transaction ANALYZE registered in fake-connection allowlist.

Benchmark evidence (smoke mode, port 8001, seed 20261128):
- 50K (50,000 jobs / 79,857 occ): worst p95 438ms (from 20–33s baseline), 17/17 workloads pass, 0 errors.
- 10K: worst p95 341ms; 2K: worst p95 366ms.
- `/v1/sources` (WL15): 10.1s p95 (errors at conc 8) → 85ms p95, 0 errors.
- Reconciliation (in transaction, 50K): 42,044ms → 158ms; phase `reconciliation` 0.98s.
- Full regression: 194 DB tests × 2 passes + 586 offline tests, 0 failures; snapshot equality before/after both runs.

Updated permanent problem register: P07, P09, P11, P23, P24, P30, P40, P44, P46, P53, P55 marked locally repaired; P13 (500K) intentionally left open.
