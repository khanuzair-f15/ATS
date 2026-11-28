# PostgreSQL verification

The S1 workflow starts disposable PostgreSQL 16, applies migrations, provisions the column-restricted search reader and runs the offline suite. The database gate compares collection with the expected count, runs every database test twice, rejects skips and compares durable table snapshots. The persistence benchmark and migration reversal checks run separately. Use the existing pull-request or manual workflow after review. All credentials in this procedure belong to the disposable service.

## Change history

- 2026-11-28 (S4-C2.1) — The expected collection is 168 cases. Search can read platform keys/names, approved source identity fields and job cluster membership. CI checks denial of private source configuration.

## S4-D Search Performance Benchmark

`.github/workflows/s4-search-benchmark.yml` runs the S4-D search performance benchmark against a disposable PostgreSQL 16 service container.

### Trigger

- `push` to branch `s4-search-website`, limited to benchmark-related paths
  (`scripts/benchmark/**`, the workflow itself).
- `workflow_dispatch` for manual execution (seed input only). Concurrency levels
  remain fixed at 1 and 8 in the runner.

### Safety

- Explicit disposable database name (`BENCHMARK_DB`, e.g.
  `jobindex_benchmark_disposable`), created fresh on loopback before seeding.
- PostgreSQL 16 client and server verified.
- `JOBINDEX_BENCHMARK_DATABASE=disposable` fail-closed marker; external and
  Supabase hosts rejected; no existing job inventory allowed before seeding.
- Separate write (jobindex admin) and restricted read (search_reader)
  credentials; search role is column-restricted (no `source.config` or private
  columns). No production secrets are used.
- Fresh migration-applied schema (`alembic upgrade head`); migration head,
  required tables, the 78-platform registry and zero pre-seed job inventory are
  verified before seeding. An isolated smoke dataset is loaded into a separate
  disposable database; the full 500,000-record dataset is loaded only into the
  fresh main disposable database.

- 2026-11-29 (S4-D.4) — Corrected benchmark CI ordering so migrations and all
  setup checks run before the pre-seed inventory assertion. Resolved every
  step-level database URL with `env.BENCHMARK_DB` instead of relying on shell
  expansion inside YAML `env` declarations. Added explicit restricted-role
  permission verification and setup diagnostics that are uploaded even when
  setup fails before dataset generation.
- 2026-11-29 (S4-D.5) — Switched benchmark dataset generation and runner commands
  to module execution (`python -m scripts.benchmark.*`) and corrected diagnostic
  SQL column names (`version_num`, `table_name`).
- 2026-11-29 (S4-D.6) — Added an isolated 2,000-record smoke gate before full
  seeding: migrations, restricted role, dataset counts/eligibility, `/readyz`,
  all four public `/v1` endpoints, 17 workload validators, query plans, and all
  result artifacts. Diagnostics now record the failing stage and redacted config,
  exception signatures, and partial result files; API shutdown and artifact
  upload run on failure. Logged generation/benchmark commands now propagate
  pipeline failures. Removed the unused manual concurrency-level input.
- 2026-11-29 (S4-D.7) — Repaired the smoke dataset generator runtime failure
  (`ValueError: too many values to unpack`) by fixing the shared weighted
  selection contract and its call sites. A local offline regression now executes
  the full 2,000-record smoke path with PostgreSQL I/O mocked and verifies record
  construction, distribution reconciliation, and positive controls before any
  CI rerun. Live PostgreSQL constraint/COPY execution remains a pending CI gate.
- 2026-11-29 (S4-D.8) — Removed the redundant inline `JOBINDEX_USER_AGENT=...`
  assignment from both API startup commands. Its value contains parentheses
  (`(+https://...)`); unquoted expansion made Bash fail with
  `syntax error near unexpected token '('`, while the step-level `env:` already
  supplies the variable. All 19 embedded `run:` blocks were extracted with
  GitHub expressions replaced by representative values and checked with real
  Git for Windows Bash 5.3.15 via `bash -n`; every block passed. Startup,
  timeout, PID capture, endpoint probes, cleanup, and redacted diagnostics were
  also exercised locally with stubbed `uvicorn`/`curl`/`pkill`, no database.
- 2026-11-29 (S4-D.10) — Routine database gate expected count raised from 171
  to 172 for the real PostgreSQL benchmark-generator flush-boundary regression.

### Outputs and failure handling

Artifacts are uploaded even when the benchmark acceptance fails (`if: always()`):
redacted setup diagnostics, generation/benchmark/API logs, smoke and full
dataset-distribution JSON, benchmark-results JSON/CSV, query plans, and the
human-readable benchmark report. Fatally aborted measurements leave a
`status: "partial"` JSON/CSV/report with redacted exception diagnostics for CI
upload. The workflow has a bounded 60-minute timeout and fails on broken smoke
functionality, missing artifacts, full-scale p95 regressions, or unexpected
errors. Results are not fabricated; actual PostgreSQL execution remains pending
CI (no local PostgreSQL 16 / Docker on this Windows development machine).
