# V1 report — heldout split (synthetic)

- Evidence label: **simulated (synthetic)** — synthetic results are not production V1 evidence.
- Launch V1 status: not measured (no permitted real captures; M23 0 classes).
- Harness t2-harness-1, engine t2-1, thresholds v1-accepted-2026-12-08.
- Postings: 532; kappa: 1.0 (synthetic gold: kappa=1.0 by construction).
- Exit code: 2 (0 pass / 1 fail / 2 not measured).

| Metric | Value | 95% Wilson CI | Floor | Support (postings/gold/pred) | Verdict |
|---|---|---|---|---|---|
| overall_precision | 1.0000 | [0.998, 1.000] | ≥0.85 | 532/1929/2277 | pass |
| overall_recall | 1.0000 | [0.998, 1.000] | ≥0.75 | 532/1929/2277 | pass |
| boilerplate_precision | 1.0000 | [0.998, 1.000] | ≥0.9 | 532/1929/2277 | pass |
| boilerplate_fp_rate | 0.0000 | [0.000, 0.002] | ≤0.1 | 532/1929/2277 | pass |
| boilerplate_fp_rate[board_a] | 0.0000 | [0.000, 0.006] | ≤0.1 | 142/502/593 | pass |
| boilerplate_fp_rate[board_b] | 0.0000 | [0.000, 0.007] | ≤0.1 | 132/478/571 | pass |
| boilerplate_fp_rate[board_c] | 0.0000 | [0.000, 0.007] | ≤0.1 | 120/444/519 | pass |
| boilerplate_fp_rate[board_d] | 0.0000 | [0.000, 0.006] | ≤0.1 | 138/505/594 | pass |
| negation_suppression | 0.9895 | [0.943, 0.998] | ≥0.9 | 70/95/273 | pass |
| ambiguity[c]_precision | 1.0000 | [0.920, 1.000] | ≥0.9 | 82/44/44 | pass |
| ambiguity[c]_recall | 1.0000 | [0.920, 1.000] | ≥0.7 | 82/44/44 | pass |
| ambiguity[excel]_precision | 1.0000 | [0.206, 1.000] | ≥0.9 | 10/1/1 | not_measured (support 10 < 30 postings) |
| ambiguity[excel]_recall | 1.0000 | [0.206, 1.000] | ≥0.7 | 10/1/1 | not_measured (support 10 < 30 postings) |
| ambiguity[go]_precision | 1.0000 | [0.904, 1.000] | ≥0.9 | 82/36/36 | pass |
| ambiguity[go]_recall | 1.0000 | [0.904, 1.000] | ≥0.7 | 82/36/36 | pass |
| ambiguity[java]_precision | 1.0000 | [0.921, 1.000] | ≥0.9 | 83/45/45 | pass |
| ambiguity[java]_recall | 1.0000 | [0.921, 1.000] | ≥0.7 | 83/45/45 | pass |
| ambiguity[r]_precision | 1.0000 | [0.914, 1.000] | ≥0.9 | 82/41/41 | pass |
| ambiguity[r]_recall | 1.0000 | [0.914, 1.000] | ≥0.7 | 82/41/41 | pass |
| ambiguity[ruby]_precision | 1.0000 | [0.610, 1.000] | ≥0.9 | 9/6/6 | not_measured (support 9 < 30 postings) |
| ambiguity[ruby]_recall | 1.0000 | [0.610, 1.000] | ≥0.7 | 9/6/6 | not_measured (support 9 < 30 postings) |
| ambiguity[rust]_precision | 1.0000 | [0.566, 1.000] | ≥0.9 | 10/5/5 | not_measured (support 10 < 30 postings) |
| ambiguity[rust]_recall | 1.0000 | [0.566, 1.000] | ≥0.7 | 10/5/5 | not_measured (support 10 < 30 postings) |
| ambiguity[spring]_precision | 1.0000 | [0.439, 1.000] | ≥0.9 | 9/3/3 | not_measured (support 9 < 30 postings) |
| ambiguity[spring]_recall | 1.0000 | [0.439, 1.000] | ≥0.7 | 9/3/3 | not_measured (support 9 < 30 postings) |
| ambiguity[swift]_precision | 1.0000 | [0.342, 1.000] | ≥0.9 | 10/2/2 | not_measured (support 10 < 30 postings) |
| ambiguity[swift]_recall | 1.0000 | [0.342, 1.000] | ≥0.7 | 10/2/2 | not_measured (support 10 < 30 postings) |
| multilingual[de]_precision | 1.0000 | [0.967, 1.000] | ≥0.8 | 25/100/113 | pass |
| multilingual[de]_recall | 1.0000 | [0.967, 1.000] | ≥0.6 | 25/100/113 | pass |
| en_parity_gap_precision[de] | 0.0000 | n/a | ≤15.0 | 25/100/113 | pass |
| en_parity_gap_recall[de] | 0.0000 | n/a | ≤15.0 | 25/100/113 | pass |
| multilingual[nl]_precision | 1.0000 | [0.966, 1.000] | ≥0.8 | 24/96/110 | pass |
| multilingual[nl]_recall | 1.0000 | [0.966, 1.000] | ≥0.6 | 24/96/110 | pass |
| en_parity_gap_precision[nl] | 0.0000 | n/a | ≤15.0 | 24/96/110 | pass |
| en_parity_gap_recall[nl] | 0.0000 | n/a | ≤15.0 | 24/96/110 | pass |

## Informational (not gated; no accepted V1 floor)

- Requirement-level accuracy: 0.9969 (2277/2284), 95% Wilson CI [0.994, 0.999]; required→preferred 0, preferred→required 7.
