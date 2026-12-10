# V1 report — heldout split (synthetic)

- Evidence label: **simulated (synthetic)** — synthetic results are not production V1 evidence.
- Launch V1 status: not measured (no permitted real captures; M23 0 classes).
- Harness t2-harness-1, engine t2-1, thresholds v1-accepted-2026-12-08.
- Postings: 532; kappa: 1.0 (synthetic gold: kappa=1.0 by construction).
- Exit code: 0 (0 pass / 1 fail / 2 not measured).

| Metric | Value | 95% Wilson CI | Floor | Support (postings/gold/pred) | Verdict |
|---|---|---|---|---|---|
| overall_precision | 1.0000 | [0.998, 1.000] | ≥0.85 | 532/1936/2287 | pass |
| overall_recall | 1.0000 | [0.998, 1.000] | ≥0.75 | 532/1936/2287 | pass |
| boilerplate_precision | 1.0000 | [0.998, 1.000] | ≥0.9 | 532/1936/2287 | pass |
| boilerplate_fp_rate | 0.0000 | [0.000, 0.002] | ≤0.1 | 532/1936/2287 | pass |
| boilerplate_fp_rate[board_a] | 0.0000 | [0.000, 0.007] | ≤0.1 | 132/480/557 | pass |
| boilerplate_fp_rate[board_b] | 0.0000 | [0.000, 0.007] | ≤0.1 | 124/454/531 | pass |
| boilerplate_fp_rate[board_c] | 0.0000 | [0.000, 0.006] | ≤0.1 | 135/488/583 | pass |
| boilerplate_fp_rate[board_d] | 0.0000 | [0.000, 0.006] | ≤0.1 | 141/514/616 | pass |
| negation_suppression | 1.0000 | [0.961, 1.000] | ≥0.9 | 75/95/290 | pass |
| ambiguity[c]_precision | 1.0000 | [0.910, 1.000] | ≥0.9 | 82/39/39 | pass |
| ambiguity[c]_recall | 1.0000 | [0.910, 1.000] | ≥0.7 | 82/39/39 | pass |
| ambiguity[go]_precision | 1.0000 | [0.920, 1.000] | ≥0.9 | 81/44/44 | pass |
| ambiguity[go]_recall | 1.0000 | [0.920, 1.000] | ≥0.7 | 81/44/44 | pass |
| ambiguity[java]_precision | 1.0000 | [0.938, 1.000] | ≥0.9 | 84/56/58 | pass |
| ambiguity[java]_recall | 1.0000 | [0.938, 1.000] | ≥0.7 | 84/56/58 | pass |
| ambiguity[r]_precision | 1.0000 | [0.924, 1.000] | ≥0.9 | 83/47/47 | pass |
| ambiguity[r]_recall | 1.0000 | [0.924, 1.000] | ≥0.7 | 83/47/47 | pass |
| multilingual[de]_precision | 1.0000 | [0.966, 1.000] | ≥0.8 | 25/100/110 | pass |
| multilingual[de]_recall | 1.0000 | [0.966, 1.000] | ≥0.6 | 25/100/110 | pass |
| en_parity_gap_precision[de] | 0.0000 | n/a | ≤15.0 | 25/100/110 | pass |
| en_parity_gap_recall[de] | 0.0000 | n/a | ≤15.0 | 25/100/110 | pass |
| multilingual[nl]_precision | 1.0000 | [0.966, 1.000] | ≥0.8 | 24/96/109 | pass |
| multilingual[nl]_recall | 1.0000 | [0.966, 1.000] | ≥0.6 | 24/96/109 | pass |
| en_parity_gap_precision[nl] | 0.0000 | n/a | ≤15.0 | 24/96/109 | pass |
| en_parity_gap_recall[nl] | 0.0000 | n/a | ≤15.0 | 24/96/109 | pass |
