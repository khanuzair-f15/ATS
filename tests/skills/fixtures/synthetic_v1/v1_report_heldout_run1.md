# V1 report — heldout split (synthetic)

- Evidence label: **simulated (synthetic)** — synthetic results are not production V1 evidence.
- Launch V1 status: not measured (no permitted real captures; M23 0 classes).
- Harness t2-harness-1, engine t2-1, thresholds v1-accepted-2026-12-08.
- Postings: 531; kappa: 1.0 (synthetic gold: kappa=1.0 by construction).
- Exit code: 0 (0 pass / 1 fail / 2 not measured).

| Metric | Value | 95% Wilson CI | Floor | Support (postings/gold/pred) | Verdict |
|---|---|---|---|---|---|
| overall_precision | 1.0000 | [0.998, 1.000] | ≥0.85 | 531/1945/2292 | pass |
| overall_recall | 1.0000 | [0.998, 1.000] | ≥0.75 | 531/1945/2292 | pass |
| boilerplate_precision | 1.0000 | [0.998, 1.000] | ≥0.9 | 531/1945/2292 | pass |
| boilerplate_fp_rate | 0.0000 | [0.000, 0.002] | ≤0.1 | 531/1945/2292 | pass |
| boilerplate_fp_rate[board_a] | 0.0000 | [0.000, 0.007] | ≤0.1 | 134/494/576 | pass |
| boilerplate_fp_rate[board_b] | 0.0000 | [0.000, 0.007] | ≤0.1 | 123/443/523 | pass |
| boilerplate_fp_rate[board_c] | 0.0000 | [0.000, 0.007] | ≤0.1 | 136/485/576 | pass |
| boilerplate_fp_rate[board_d] | 0.0000 | [0.000, 0.006] | ≤0.1 | 138/523/617 | pass |
| negation_suppression | 1.0000 | [0.962, 1.000] | ≥0.9 | 75/96/291 | pass |
| ambiguity[c]_precision | 1.0000 | [0.927, 1.000] | ≥0.9 | 82/49/49 | pass |
| ambiguity[c]_recall | 1.0000 | [0.927, 1.000] | ≥0.7 | 82/49/49 | pass |
| ambiguity[go]_precision | 1.0000 | [0.924, 1.000] | ≥0.9 | 82/47/47 | pass |
| ambiguity[go]_recall | 1.0000 | [0.924, 1.000] | ≥0.7 | 82/47/47 | pass |
| ambiguity[java]_precision | 1.0000 | [0.918, 1.000] | ≥0.9 | 83/41/43 | pass |
| ambiguity[java]_recall | 1.0000 | [0.918, 1.000] | ≥0.7 | 83/41/43 | pass |
| ambiguity[r]_precision | 1.0000 | [0.916, 1.000] | ≥0.9 | 84/42/42 | pass |
| ambiguity[r]_recall | 1.0000 | [0.916, 1.000] | ≥0.7 | 84/42/42 | pass |
| multilingual[de]_precision | 1.0000 | [0.965, 1.000] | ≥0.8 | 24/96/107 | pass |
| multilingual[de]_recall | 1.0000 | [0.965, 1.000] | ≥0.6 | 24/96/107 | pass |
| en_parity_gap_precision[de] | 0.0000 | n/a | ≤15.0 | 24/96/107 | pass |
| en_parity_gap_recall[de] | 0.0000 | n/a | ≤15.0 | 24/96/107 | pass |
| multilingual[nl]_precision | 1.0000 | [0.966, 1.000] | ≥0.8 | 24/96/108 | pass |
| multilingual[nl]_recall | 1.0000 | [0.966, 1.000] | ≥0.6 | 24/96/108 | pass |
| en_parity_gap_precision[nl] | 0.0000 | n/a | ≤15.0 | 24/96/108 | pass |
| en_parity_gap_recall[nl] | 0.0000 | n/a | ≤15.0 | 24/96/108 | pass |
