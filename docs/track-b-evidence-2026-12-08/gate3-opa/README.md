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
- `ADDENDUM_ADVERSARIAL.md` — B29 adversarial dedup verification.
- `ADDENDUM_CONFLICT_FREE.md` — B35 C-3 amendment (component-level
  conflict-freedom) + synthetic-corpus recall trade-off.
- `ADDENDUM_CONVERGENCE.md` — B54 convergence across cluster
  histories + untouched-cluster reconciliation plan (Decision 3).
- `reconcile_cost_b54.py` + `reconcile_cost_b54_results.json` —
  reconciliation sweep costs at 10k/50k/100k pools (B54).
- `ADDENDUM_SWEEP_PRICING.md` — B61 bounded-batch checkpointed
  sweep (`reconcile_sweep.py`, migration 0034): pricing at
  10k/50k/100k, kill-resume, concurrent ingestion, steady-state
  backstop costs, integration preparation plan.
- `sweep_pricing_b61.py` + `sweep_pricing_b61_results_*.json` —
  B61 sweep pricing bench (phase-split, incremental dumps).

Environment: disposable PG16.16 @55462 (hosted NOT measured).
Regression tests: `tests/db/test_dedup_opa_db.py`.
