# Gate 2B WAL optimization evidence (JI-PROMPT-2026-12-08-01 Decision 1)

Implementation + re-measurement of candidates C1–C8+C10 against
the Uzair-approved WAL bounds. Disposable PostgreSQL only; hosted
NOT measured.

## Contents

- `REPORT.md` — implementation summary, per-bound verdicts,
  derived 4-domain / 10-rps bounds, correctness evidence.
- `wal_opt_bench.py` — bench harness (lifecycle | mixes |
  cardinality | explain).
- `wal_opt_results_pg16_lifecycle.json` — acceptance lifecycle run
  (least-contended); `*_contended.json` / `*_run2.json` retain
  contended runs, labelled.
- `wal_opt_results_pg16_rate10.json` — 10-rps focused runs.
- `wal_opt_results_pg16_mixes.json`, `wal_opt_results_pg17_mixes.json`
  — attempt/rejection/poll/revalidation/provisioning/cooldown WAL.
- `wal_opt_results_pg16_cardinality.json` — beta/8k/10k-tenant
  domain cardinality.
- `wal_opt_results_pg16_explain.json` — EXPLAIN (ANALYZE, BUFFERS)
  for the integrated reservation-query inventory + index list.
- `wal_opt_results_pg17_lifecycle.json` — PG17 lifecycle runs.
- `bench_*.log` — bench run logs.

## Reproduction

Disposable PG16 :55460 / PG17 :55461, `alembic upgrade
0028_limiter_wal_opt`, `CREATE EXTENSION pg_walinspect`, then run
`wal_opt_bench.py <label> <section>` with `JOBINDEX_DATABASE_URL`
and `WORKTREE_SRC` set (proxy vars unset). Parent directory:
`docs/track-b-evidence-2026-12-08/` (Track B evidence root).
