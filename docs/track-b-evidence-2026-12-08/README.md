# Distributed limiter & extraction performance — evidence (JI-PROMPT-2026-12-08-01)

Evidence root for JI-PROMPT-2026-12-08-01 (approved 2026-12-08 with amendments
M22–M29). Prompt review: `workspace/goals/jobindex-q22-q23-cloud-experiments/files/jobindex-distributed-limiter-review-2026-12-08.md`.

## Subdirectories

- `gate0/` — baseline pin verification (Gate 0).
- `gate1b/` — per-platform quota-domain evidence table (Track C, M17/M3 input to
  Gate 1B domain/mechanism selection): `quota_domain_evidence.md` +
  `quota_domain_evidence.csv` (78/78 platforms, evidence-labelled).

Each subdirectory carries its own README. Hosted behaviour is **not measured**
anywhere in this tree unless a file explicitly labels it otherwise (M29).

## Complete inventory (corrected 2026-12-08 preservation closeout)

- `gate0/` — GATE0_PIN_2026-12-08.md, GATE0_VERIFICATION_2026-12-08.md, gate0_result.json, raw/ (11 read-back files), README.md
- `gate1a/` — REPORT.md, results.json, limiter.py, bench.py, schema.sql, run_gate1a.sh, bench_run.log, README.md
- `gate1b/` — quota_domain_evidence.md/.csv, GATE1B_SELECTION_2026-12-08.md, ENRICHMENT_FOLLOWUP_CONTRACT_DRAFT.md, COORDINATION_TRACK_{C,D,E,F}_2026-12-08.md, PRESERVATION_MILESTONE_B1_2026-12-08.md, b1_paths.bin, model/, README.md
- `gate1b/model/` — THROUGHPUT_MODEL_REPORT.md, throughput_model.py, model_results.json, run2.log, README.md
- `gate3/` — REPORT.md (closeout), gate3_bench.py, gate3_isolation.py, gate3_analyze.py, gate3_quiet.py, gate3_results_standard-140.json, gate3_results_calibration.json, gate3_isolation_results.json, gate3_quiet_results.json, gate3_analysis.json, gate3_explain_10000.txt, gate3_run.log, gate3_run2.log, gate3_iso.log, gate3_quiet.log, gate3_quiet2.log, README.md
