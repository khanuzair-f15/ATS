# Gate 3 Step 3 — dedup profiling (JI-PROMPT-2026-12-08-01 Decision 3)

Bounded profiling on disposable PG16.16 @127.0.0.1:55443. No product
code changed; experiments are harness monkeypatches / disposable DDL.
Start with REPORT.md.

## Inventory

- REPORT.md — Step 3 report (root-cause verdict, integrity defects, pricing, cost model, operating-point options)
- prof_bench.py — Step 1 harness copy (port/OUT_DIR patched to 55443 / gate3-profiling)
- prof_main.py — profile / mixed / variants V0–V4 / accuracy / paginated / full1500 phases
- prof_variants2.py — V3fix + V5, touched-size sensitivity, accuracy V3fix/V5
- profiling_profile.json — clean-B profile + materialization + index experiments
- profiling_mixed_variants.json — mixed-pool bridge + variants V0–V4
- profiling_mixed_partial.json — pre-restart mixed partial (superseded by profiling_mixed_variants.json)
- profiling_variants2.json — accuracy V3fix/V5 (unit runs in run_variants2b.log / run_touched.log; JSON overwritten per run by design)
- profiling_accuracy.json — accuracy V0–V4 (labelled set, in-transaction scoring + commit outcomes)
- profiling_paginated.json — paginated-10000 segments 1–20 (ex-dedup)
- profiling_full1500.json — full initial/identical 1500 (commit aborts recorded)
- profiling_full1500_refresh.json — identical refresh on committed board (partial, §3.2 abort)
- profiling_token_setup.json — V5 token table sizes + tokenization cost
- profiling_results.json — last prof_main run output (full1500)
- cprofile_B{1500,5000,10000}_rep{0,1,2}[-mixed].txt — cProfile top-28 per rep
- explain_candidates_B*_*.txt — candidate-query plans (before / btree / covering)
- explain_v5_B*.txt — V5 SQL prefilter plans
- run_*.log — per-phase run logs (load labels in JSON reps)
