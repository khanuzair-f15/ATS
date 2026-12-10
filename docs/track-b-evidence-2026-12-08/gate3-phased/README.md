# Gate 3 Phase D evidence

Durable staged persistence implementation + verification evidence
(JI-PROMPT-2026-12-08-01 Phase D, Uzair-approved 2026-12-09).

- REPORT.md — implementation + verification report (B20).
- ADDENDUM_B24_BENCH.md — benchmark refresh under B24 union
  semantics (B25): pairs coefficient re-validation.
- ADDENDUM_STAGING_STORAGE.md — B30 staging physical storage:
  peak/reuse/abandoned-generation cleanup/concurrent peaks/
  admission bounds + pool liveness bound (~19.3k) finding
  (staging_storage_bench.py, staging_storage_results.json).
- ADDENDUM_STAGING_BOUND.md — B37 global byte-aware staging
  concurrency bound (≤3 boards, 30 MiB charge envelope, drain
  accounting, FIFO admission) + full-scale verification
  (staging_bound_bench.py, staging_bound_results.json).
- ADDENDUM_ER08.md — B43 E-R08 lone oversized-board admission
  vs the 400 MiB contract: 25k–100k lone peaks, drain overlap,
  unknown-size growth, ~103 MiB resident corpus headroom,
  supported-size boundary (er08_bench.py, er08_results.json).
- b24_bench_summary.json — consolidated B25 run summary.
- phased_bench.py — independent-invocation benchmark harness
  (fresh process per segment).
- phased_results*.json — raw benchmark results (PG16/PG17).

Environments: disposable PG16.16/PG17.12 only; hosted NOT measured.
- ADDENDUM_MEMORY_TIMING.md — B28 matched-baseline memory,
  full-invocation timing, convergence (§39.28 items 1+2+5).
- memory_timing_bench.py — instrumented independent-invocation
  harness (RSS sampling, phase timing, rollback probes).
- memory_timing_summary.json — consolidated B28 data.
- ADDENDUM_PARTITIONED.md — B36 oversized-pool partitioned dedup:
  liveness-bound reconciliation (18,252 touched / 18,288
  zero-touched), structural blocking record + bounded retry
  cadence, signature-partitioned prototype exactness at
  25,000/40,000/degenerate pools, adoption requirements.
  Artifacts: liveness_bound_b36.json, partitioned_bench_b36.py,
  partitioned_bench_{25000,40000,degenerate25000}.json.
- ADDENDUM_PARTITION_RESERVE.md — B53 partitioned reserve
  re-derivation: frontier-closure admission estimate,
  mid-segment oversized-component revalidation, fitted reserve
  formula + supported envelope, durable component-cursor
  continuation design (not implemented). Artifacts:
  partition_reserve_bench_b53.py,
  partition_reserve_results_b53.json,
  partition_reserve_validation_b53.json,
  partition_reserve_spot_pg17_b53.json.
