# Gate 2B WAL investigation (JI-PROMPT-2026-12-08-01, Decision 2)

Full-lifecycle WAL decomposition, optimization-candidate pricing and
proposed revised bounds. Start with REPORT.md. Disposable local
PG16.16/PG17.12 only; hosted not measured.

## Inventory

- REPORT.md — investigation report (decomposition, candidates, bounds)
- wal_bench.py — bench (sections: decomp, lifecycle, workers, fpi,
  candidates, candidates2, verify)
- wal_variant_plugin.py — pytest plugin swapping in candidate variants
- restart_test.py — cluster-restart safety check (phaseA/phaseB)
- wal_results_pg16_decomp.json / wal_results_pg17_decomp.json
- wal_results_pg16_lifecycle.json / wal_results_pg17_lifecycle.json
- wal_results_pg16_workers.json / wal_results_pg17_workers.json
- wal_results_pg16_fpi.json / wal_results_pg16walcomp_*.json
- wal_results_pg16_candidates.json / wal_results_pg16_candidates2.json
- wal_results_pg16_advisory_recheck.json / wal_results_pg16_index_trim.json
- wal_results_pg16_verify.json / wal_results_pg17_verify.json
- aging_check.json / restart_state.json / restart_result.json
- candidates2_pg16.log — bench run log

## Reproduction

```bash
alembic upgrade 0026_limiter   # disposable PG16 :55444 / PG17 :55445
# CREATE EXTENSION pg_walinspect; CREATE EXTENSION pg_stat_statements;
JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex@127.0.0.1:55444/walbench \
WORKTREE_SRC=~/workspace/jobindex-q22/worktrees/track-b-limiter-01/src \
python wal_bench.py pg16 decomp
```
