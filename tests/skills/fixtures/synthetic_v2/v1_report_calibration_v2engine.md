# V1 report — calibration split (synthetic)

- Evidence label: **simulated (synthetic)** — synthetic results are not production V1 evidence.
- Launch V1 status: not measured (no permitted real captures; M23 0 classes).
- Harness t2-harness-1, engine t2-1, thresholds v1-accepted-2026-12-08.
- Postings: 763; kappa: 1.0 (synthetic gold: kappa=1.0 by construction).
- Exit code: 2 (0 pass / 1 fail / 2 not measured).

| Metric | Value | 95% Wilson CI | Floor | Support (postings/gold/pred) | Verdict |
|---|---|---|---|---|---|
| overall_precision | 1.0000 | [0.999, 1.000] | ≥0.85 | 763/2744/3231 | pass |
| overall_recall | 1.0000 | [0.999, 1.000] | ≥0.75 | 763/2744/3231 | pass |
| boilerplate_precision | 1.0000 | [0.999, 1.000] | ≥0.9 | 763/2744/3231 | pass |
| boilerplate_fp_rate | 0.0000 | [0.000, 0.001] | ≤0.1 | 763/2744/3231 | pass |
| boilerplate_fp_rate[board_a] | 0.0000 | [0.000, 0.004] | ≤0.1 | 200/717/848 | pass |
| boilerplate_fp_rate[board_b] | 0.0000 | [0.000, 0.005] | ≤0.1 | 185/654/768 | pass |
| boilerplate_fp_rate[board_c] | 0.0000 | [0.000, 0.005] | ≤0.1 | 179/650/761 | pass |
| boilerplate_fp_rate[board_d] | 0.0000 | [0.000, 0.004] | ≤0.1 | 199/723/854 | pass |
| negation_suppression | 1.0000 | [0.963, 1.000] | ≥0.9 | 79/100/298 | pass |
| ambiguity[c]_precision | 1.0000 | [0.940, 1.000] | ≥0.9 | 118/60/60 | pass |
| ambiguity[c]_recall | 1.0000 | [0.940, 1.000] | ≥0.7 | 118/60/60 | pass |
| ambiguity[excel]_precision | 1.0000 | [0.610, 1.000] | ≥0.9 | 14/6/6 | not_measured (support 14 < 30 postings) |
| ambiguity[excel]_recall | 1.0000 | [0.610, 1.000] | ≥0.7 | 14/6/6 | not_measured (support 14 < 30 postings) |
| ambiguity[go]_precision | 1.0000 | [0.934, 1.000] | ≥0.9 | 118/54/54 | pass |
| ambiguity[go]_recall | 1.0000 | [0.934, 1.000] | ≥0.7 | 118/54/54 | pass |
| ambiguity[java]_precision | 1.0000 | [0.945, 1.000] | ≥0.9 | 117/65/66 | pass |
| ambiguity[java]_recall | 1.0000 | [0.945, 1.000] | ≥0.7 | 117/65/66 | pass |
| ambiguity[r]_precision | 1.0000 | [0.931, 1.000] | ≥0.9 | 118/52/52 | pass |
| ambiguity[r]_recall | 1.0000 | [0.931, 1.000] | ≥0.7 | 118/52/52 | pass |
| ambiguity[ruby]_precision | 1.0000 | [0.646, 1.000] | ≥0.9 | 15/7/7 | not_measured (support 15 < 30 postings) |
| ambiguity[ruby]_recall | 1.0000 | [0.646, 1.000] | ≥0.7 | 15/7/7 | not_measured (support 15 < 30 postings) |
| ambiguity[rust]_precision | 1.0000 | [0.646, 1.000] | ≥0.9 | 14/7/7 | not_measured (support 14 < 30 postings) |
| ambiguity[rust]_recall | 1.0000 | [0.646, 1.000] | ≥0.7 | 14/7/7 | not_measured (support 14 < 30 postings) |
| ambiguity[spring]_precision | 1.0000 | [0.676, 1.000] | ≥0.9 | 15/8/8 | not_measured (support 15 < 30 postings) |
| ambiguity[spring]_recall | 1.0000 | [0.676, 1.000] | ≥0.7 | 15/8/8 | not_measured (support 15 < 30 postings) |
| ambiguity[swift]_precision | 1.0000 | [0.701, 1.000] | ≥0.9 | 14/9/9 | not_measured (support 14 < 30 postings) |
| ambiguity[swift]_recall | 1.0000 | [0.701, 1.000] | ≥0.7 | 14/9/9 | not_measured (support 14 < 30 postings) |
| multilingual[de]_precision | 1.0000 | [0.976, 1.000] | ≥0.8 | 35/140/156 | pass |
| multilingual[de]_recall | 1.0000 | [0.976, 1.000] | ≥0.6 | 35/140/156 | pass |
| en_parity_gap_precision[de] | 0.0000 | n/a | ≤15.0 | 35/140/156 | pass |
| en_parity_gap_recall[de] | 0.0000 | n/a | ≤15.0 | 35/140/156 | pass |
| multilingual[nl]_precision | 1.0000 | [0.975, 1.000] | ≥0.8 | 36/144/152 | pass |
| multilingual[nl]_recall | 1.0000 | [0.975, 1.000] | ≥0.6 | 36/144/152 | pass |
| en_parity_gap_precision[nl] | 0.0000 | n/a | ≤15.0 | 36/144/152 | pass |
| en_parity_gap_recall[nl] | 0.0000 | n/a | ≤15.0 | 36/144/152 | pass |

## Informational (not gated; no accepted V1 floor)

- Requirement-level accuracy: 0.9969 (3231/3241), 95% Wilson CI [0.994, 0.998]; required→preferred 0, preferred→required 10.
