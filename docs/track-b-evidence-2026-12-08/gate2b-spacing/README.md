# Gate 2B strict dispatch-spacing verification (JI-PROMPT-2026-12-08-01)

Actual HTTP send/receive timestamp evidence for strict
minimum-spacing domains under adverse conditions (Decision 4).
Start with REPORT.md. Hosted behaviour NOT measured.

## Inventory

- REPORT.md — verdicts in the three M28 classifications, mechanism, candidate fix
- ADDENDUM_RESTART_SPACING.md — PERF-2026-12-10-14 restart-spacing investigation (B76): harness measurement-basis verdict with instrumented reproduction
- spacing_harness.py — harness (sinks, scenarios 1–7, margin experiment, worker3 subprocess mode)
- spacing_results.json — consolidated runs (per-scenario gaps, raw receive/send timestamps, load)
- spacing_results_part1.json / _part3.json / _part4.json / _part5.json — per-run raw outputs (part3's 2b run discarded, see REPORT.md)
- spacing_results_margin.json — margin-fix experiment runs
- spacing_results_pg17.json — PG17 spot-check runs
- run_pg16*.log / run_pg17.log / run_pg16_margin.log — run logs
