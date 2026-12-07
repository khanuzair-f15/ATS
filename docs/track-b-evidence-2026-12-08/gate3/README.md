# Gate 3 — persistence measurements (JI-PROMPT-2026-12-08-01)

Step 1 measurement evidence (disposable PG16; hosted not measured).
Start with REPORT.md (Track D final report; supersedes the lead
closeout draft of 21:34 UTC — corrections noted in REPORT.md §0).

## Inventory (every file in this directory)

- REPORT.md — Step 1 final report (measured vs modelled, run
  dispositions, dedup bottleneck assessment, reserve +
  operating-point candidates, reproduction, skipped list)
- README.md — this inventory
- gate3_bench.py — full-run harness (calibration + 140 full runs;
  1,500+ full runs superseded by phase isolation, see REPORT.md §3)
- gate3_isolation.py — phase-isolation + dedup unit-cost
  microbenchmark harness (1,500/5,000/10,000)
- gate3_quiet.py — quiet-rerun + large-description harness
- gate3_analyze.py — analysis (calibration, phase table, dedup
  scaling, reserve fits) over bench + isolation results
- gate3_results_calibration.json — bench flush after Figma
  calibration (run 1)
- gate3_results_standard-140.json — bench results through
  standard-140 (calibration + full 140 runs)
- gate3_isolation_results.json — phase-isolation results
  (complete: 1,500/5,000/10,000 + dedup microbenchmark + paginated)
- gate3_quiet_results.json — quiet-rerun attempt 2 results
  (partial: stopped at closeout during paginated-10000 segment 14/20;
  dedup-micro rerun and full-identical-1500 not executed)
- gate3_analysis.json — analysis output (pre-quiet; REPORT.md
  min-of-runs figures incorporate quiet results)
- gate3_explain_10000.txt — EXPLAIN ANALYZE @10,000
  (load_existing selects + dedup candidate query)
- gate3_run.log — bench run 1 log (killed by service restart)
- gate3_run2.log — bench run 2 log (stopped by Track D, dedup pivot)
- gate3_iso.log — isolation run log (completed)
- gate3_quiet.log — quiet attempt 1 log (Figma assertion failure)
- gate3_quiet2.log — quiet attempt 2 log (partial, closeout stop)
- __pycache__/ — Python bytecode cache (generated; not evidence)

All disposable databases created by these runs (`gate3_*`) were
dropped and drop-verified; none remain.
