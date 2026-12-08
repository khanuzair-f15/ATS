# scripts

Repository-level operational scripts. Contains only tooling; no production code,
no frontend, no app or web creation, and no changes to the original ATS or S3
worktrees.

## Directories

| Directory | Purpose |
|-----------|---------|
| `benchmark/` | S4-D large-scale search performance benchmark: dataset generation (`generate_dataset.py`), the HTTP benchmark runner (`run_benchmark.py`), the benchmark app entrypoint (`benchmark_app.py`), and their README. |
| `skills/` | Track C skill-dictionary tooling (JI-PROMPT-2026-12-08-05): pinned upstream download, dictionary build with Q1–Q6 gates, and curation pilot. See `scripts/skills/README.md`. |

## Credential tiers (safety)

- Benchmark dataset seeding uses `JOBINDEX_DATABASE_URL` (jobindex admin) on an
  explicitly named disposable PostgreSQL 16 database.
- Benchmark search reads as `search_reader` via
  `JOBINDEX_SEARCH_DATABASE_URL` (read-only, column-restricted).

See `scripts/benchmark/README.md` for full benchmark safety and operating notes.

## Dated change history

- 2026-11-28 (S4-D.1): Added `scripts/benchmark/` and this directory README for
  S4-D benchmark correctness and CI preparation.
