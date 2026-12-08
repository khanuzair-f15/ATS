# V1 report — calibration split (synthetic)

- Evidence label: **simulated (synthetic)** — synthetic results are not production V1 evidence.
- Launch V1 status: not measured (no permitted real captures; M23 0 classes).
- Harness t2-harness-1, engine t2-1, thresholds v1-accepted-2026-12-08.
- Postings: 764; kappa: 1.0 (synthetic gold: kappa=1.0 by construction).
- Exit code: 0 (0 pass / 1 fail / 2 not measured).

| Metric | Value | 95% Wilson CI | Floor | Support (postings/gold/pred) | Verdict |
|---|---|---|---|---|---|
| overall_precision | 1.0000 | [0.999, 1.000] | ≥0.85 | 764/2776/3271 | pass |
| overall_recall | 1.0000 | [0.999, 1.000] | ≥0.75 | 764/2776/3271 | pass |
| boilerplate_precision | 1.0000 | [0.999, 1.000] | ≥0.9 | 764/2776/3271 | pass |
| boilerplate_fp_rate | 0.0000 | [0.000, 0.001] | ≤0.1 | 764/2776/3271 | pass |
| boilerplate_fp_rate[board_a] | 0.0000 | [0.000, 0.005] | ≤0.1 | 188/692/809 | pass |
| boilerplate_fp_rate[board_b] | 0.0000 | [0.000, 0.005] | ≤0.1 | 182/646/769 | pass |
| boilerplate_fp_rate[board_c] | 0.0000 | [0.000, 0.005] | ≤0.1 | 193/714/837 | pass |
| boilerplate_fp_rate[board_d] | 0.0000 | [0.000, 0.004] | ≤0.1 | 201/724/856 | pass |
| negation_suppression | 1.0000 | [0.971, 1.000] | ≥0.9 | 97/128/383 | pass |
| ambiguity[c]_precision | 1.0000 | [0.942, 1.000] | ≥0.9 | 118/62/62 | pass |
| ambiguity[c]_recall | 1.0000 | [0.942, 1.000] | ≥0.7 | 118/62/62 | pass |
| ambiguity[go]_precision | 1.0000 | [0.942, 1.000] | ≥0.9 | 118/62/62 | pass |
| ambiguity[go]_recall | 1.0000 | [0.942, 1.000] | ≥0.7 | 118/62/62 | pass |
| ambiguity[java]_precision | 1.0000 | [0.953, 1.000] | ≥0.9 | 117/76/77 | pass |
| ambiguity[java]_recall | 1.0000 | [0.953, 1.000] | ≥0.7 | 117/76/77 | pass |
| ambiguity[r]_precision | 1.0000 | [0.943, 1.000] | ≥0.9 | 116/64/64 | pass |
| ambiguity[r]_recall | 1.0000 | [0.943, 1.000] | ≥0.7 | 116/64/64 | pass |
| multilingual[de]_precision | 1.0000 | [0.977, 1.000] | ≥0.8 | 36/144/163 | pass |
| multilingual[de]_recall | 1.0000 | [0.977, 1.000] | ≥0.6 | 36/144/163 | pass |
| en_parity_gap_precision[de] | 0.0000 | n/a | ≤15.0 | 36/144/163 | pass |
| en_parity_gap_recall[de] | 0.0000 | n/a | ≤15.0 | 36/144/163 | pass |
| multilingual[nl]_precision | 1.0000 | [0.977, 1.000] | ≥0.8 | 36/144/160 | pass |
| multilingual[nl]_recall | 1.0000 | [0.977, 1.000] | ≥0.6 | 36/144/160 | pass |
| en_parity_gap_precision[nl] | 0.0000 | n/a | ≤15.0 | 36/144/160 | pass |
| en_parity_gap_recall[nl] | 0.0000 | n/a | ≤15.0 | 36/144/160 | pass |
