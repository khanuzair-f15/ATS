# Database Classification — S4 Batch

**Verified:** 2026-12-03
**Method:** Direct asyncpg connection to each database on PostgreSQL 16 (port 55432)

| Database | Classification | Alembic Revision | Jobs | Occurrences | Sources | Notes |
|---|---|---|---|---|---|---|
| `jobindex` | PROTECTED | 0018_task_e_eligibility_flag | 0 | 0 | 0 | Empty main database; experimental migration 0018 applied. No writes without authorization. |
| `jobindex_benchmark_disposable` | BENCHMARK_REFERENCE | 0018_task_e_eligibility_flag | 500,242 | 800,290 | 165 | **500K benchmark data with experimental 0018 applied.** DO NOT MUTATE until Q01 containment complete. Identity/integrity uncertain per RULES.md. |
| `jobindex_steady_state` | REGRESSION_TEST | 0016_transient_descriptions | 505,242 | 805,790 | 165 | Pre-0017/0018 known-good state with full dataset. Suitable for regression testing. |
| `jobindex_verify` | CLEAN_REGRESSION_TEST | 0014_keyword_trgm_indexes | 0 | 0 | 0 | Empty, pre-0015 baseline. |
| `jobindex_benchmark_disposable_smoke` | CLEAN_REGRESSION_TEST | 0014_keyword_trgm_indexes | 0 | 0 | 0 | Empty, pre-0015 baseline. |
| `jobindex_benchmark_disposable_500k` | CLEAN_REGRESSION_TEST | 0014_keyword_trgm_indexes | 0 | 0 | 0 | Empty, pre-0015 baseline. |
| `test_migration_full` | CLEAN_REGRESSION_TEST | 0015_dead_column_removal | 0 | 0 | 0 | Empty, at migration 0015. |

## Key Findings

1. **Migration 0018 discrepancy resolved**: I11_CHECKPOINT.md reported jobindex at revision 0017; actual inspection shows **both jobindex and jobindex_benchmark_disposable at 0018_task_e_eligibility_flag**.

2. **jobindex is empty**: The protected main database has 0 jobs/occurrences. The benchmark data lives in `jobindex_benchmark_disposable` and `jobindex_steady_state`.

3. **jobindex_steady_state at 0016**: This is a **known-good pre-experimental state** with full 500K dataset. Ideal for:
   - Creating isolated experimental copies
   - Regression testing against known-good schema
   - Baseline measurements without 0017/0018 changes

4. **jobindex_benchmark_disposable has experimental 0018**: Contains the eligibility flag column, triggers, and partial index. Per RULES.md: "The optimized disposable benchmark copy is a reference until Q01 determines whether migration 0018 may have damaged it. Do not mutate it if identity/integrity is uncertain."

## Safe Recovery Plan

- **For experimental work**: Create new disposable database from `jobindex_steady_state` (0016, has data) or from empty template
- **For regression testing**: Use `jobindex_verify`, `jobindex_benchmark_disposable_smoke`, or `jobindex_benchmark_disposable_500k`
- **For benchmarking**: Use `jobindex_steady_state` (clean 0016 with data) or create fresh copy
- **Protected**: `jobindex` (main) and `jobindex_benchmark_disposable` (reference) — NO WRITES until Q01 gate

## Permissions Verified

- `search_reader` role: SELECT on job, job_occurrence, platform, source (verified in I.5.2)
- `jobindex` role: Full DDL/DML (used for schema changes)
- No admin/postgres credentials available (password auth failed)

## Backup Verification

- `backup_I11_20261202_214540/manifest.json`: 100 SHA-256 verified files, 55 credential-pattern exclusions
- Key source files covered: search.py, search_routes.py, models.py, migrations 0015-0017
- All critical evidence preserved