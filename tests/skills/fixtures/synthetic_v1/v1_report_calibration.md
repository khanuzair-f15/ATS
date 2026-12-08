# V1 report — calibration split (synthetic)

- Evidence label: **simulated (synthetic)** — synthetic results are not production V1 evidence.
- Launch V1 status: not measured (no permitted real captures; M23 0 classes).
- Harness t2-harness-1, engine t2-1, thresholds v1-accepted-2026-12-08.
- Postings: 763; kappa: 1.0 (synthetic gold: kappa=1.0 by construction).
- Exit code: 0 (0 pass / 1 fail / 2 not measured).

| Metric | Value | 95% Wilson CI | Floor | Support (postings/gold/pred) | Verdict |
|---|---|---|---|---|---|
| overall_precision | 1.0000 | [0.999, 1.000] | ≥0.85 | 763/2785/3276 | pass |
| overall_recall | 1.0000 | [0.999, 1.000] | ≥0.75 | 763/2785/3276 | pass |
| boilerplate_precision | 1.0000 | [0.999, 1.000] | ≥0.9 | 763/2785/3276 | pass |
| boilerplate_fp_rate | 0.0000 | [0.000, 0.001] | ≤0.1 | 763/2785/3276 | pass |
| boilerplate_fp_rate[board_a] | 0.0000 | [0.000, 0.005] | ≤0.1 | 190/706/828 | pass |
| boilerplate_fp_rate[board_b] | 0.0000 | [0.000, 0.005] | ≤0.1 | 181/635/761 | pass |
| boilerplate_fp_rate[board_c] | 0.0000 | [0.000, 0.005] | ≤0.1 | 194/711/830 | pass |
| boilerplate_fp_rate[board_d] | 0.0000 | [0.000, 0.004] | ≤0.1 | 198/733/857 | pass |
| negation_suppression | 1.0000 | [0.971, 1.000] | ≥0.9 | 97/129/384 | pass |
| ambiguity[c]_precision | 1.0000 | [0.949, 1.000] | ≥0.9 | 118/72/72 | pass |
| ambiguity[c]_recall | 1.0000 | [0.949, 1.000] | ≥0.7 | 118/72/72 | pass |
| ambiguity[go]_precision | 1.0000 | [0.944, 1.000] | ≥0.9 | 119/65/65 | pass |
| ambiguity[go]_recall | 1.0000 | [0.944, 1.000] | ≥0.7 | 119/65/65 | pass |
| ambiguity[java]_precision | 1.0000 | [0.942, 1.000] | ≥0.9 | 116/61/62 | pass |
| ambiguity[java]_recall | 1.0000 | [0.942, 1.000] | ≥0.7 | 116/61/62 | pass |
| ambiguity[r]_precision | 1.0000 | [0.939, 1.000] | ≥0.9 | 117/59/59 | pass |
| ambiguity[r]_recall | 1.0000 | [0.939, 1.000] | ≥0.7 | 117/59/59 | pass |
| multilingual[de]_precision | 1.0000 | [0.977, 1.000] | ≥0.8 | 35/140/160 | pass |
| multilingual[de]_recall | 1.0000 | [0.977, 1.000] | ≥0.6 | 35/140/160 | pass |
| en_parity_gap_precision[de] | 0.0000 | n/a | ≤15.0 | 35/140/160 | pass |
| en_parity_gap_recall[de] | 0.0000 | n/a | ≤15.0 | 35/140/160 | pass |
| multilingual[nl]_precision | 1.0000 | [0.976, 1.000] | ≥0.8 | 36/144/159 | pass |
| multilingual[nl]_recall | 1.0000 | [0.976, 1.000] | ≥0.6 | 36/144/159 | pass |
| en_parity_gap_precision[nl] | 0.0000 | n/a | ≤15.0 | 36/144/159 | pass |
| en_parity_gap_recall[nl] | 0.0000 | n/a | ≤15.0 | 36/144/159 | pass |
