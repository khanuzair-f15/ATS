# Gate 3 OP-A evidence (JI-PROMPT-2026-12-08-01 Decision 2)

Dedup integrity repairs (PERF-2026-12-08-02/-03), V3fix
prefix-filtered inverted index, touched-job filtering, and the
re-derived persistence operating point proposed for approval.

- `REPORT.md` — findings, measurements, proposed segment size /
  reserve formula / memory bounds (Phase D gated on approval).
- `opa_bench.py` + `opa_bench_results.json` — full-ingest
  benchmarks at 140/1,500/5,000/10,000 (initial/identical/churn),
  description-size and duplicate-rate sensitivities, memory.
- `dedup_cost.json` — isolated `_assign_dedup` costs (match board
  vs scan-only board, touched fractions).

Environment: disposable PG16.16 @55462 (hosted NOT measured).
Regression tests: `tests/db/test_dedup_opa_db.py`.
