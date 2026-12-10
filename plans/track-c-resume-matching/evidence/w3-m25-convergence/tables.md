# Generated tables (model.py) — simulation/estimated, seeded

## Scenario results: runs to milestones (500-posting detail board unless stated)

| Scenario | T95 | T99 | T100 success | T resolved | T empty | max wait (med) | terminal (med) | final backlog (med) | backlog slope/run (med) |
|---|---|---|---|---|---|---|---|---|---|
| a_best_case | 24 | 25 | 25 | 25 | 25 | 25 | 0 | 0 | 0.00 |
| b1_pay30 | 34 | 36 | 36 | 36 | 36 | 36 | 0 | 0 | 0.00 |
| b2_pay60 | 60 | 62 | 63 | 63 | 63 | 63 | 0 | 0 | -7.92 |
| b3_pay_explicit_joint | 24 | 25 | 25 | 25 | 25 | 25 | 0 | 0 | 0.00 |
| b3b_pay_joint_fresh15_lambda5 | 24 (p90 24, max 24) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | not converged | 25 | 0 | 173 | 1.33 |
| b3c_pay_joint_fresh50_lambda5 | 24 (p90 24, max 24) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 34 (p90 35, max 35) | 25 | 0 | 0 | 0.00 |
| b4_pay_explicit_disjoint | 34 | 36 | 36 | 36 | 36 | 36 | 0 | 0 | 0.00 |
| c_deadline_16 | 30 | 31 | 32 | 32 | 32 | 32 | 0 | 0 | 0.00 |
| c_deadline_12 | 40 | 42 | 42 | 42 | 42 | 42 | 0 | 0 | 0.00 |
| c_deadline_8 | 60 | 62 | 63 | 63 | 63 | 63 | 0 | 0 | -7.92 |
| d_fail_5 | 25 (p90 26, max 26) | 26 (p90 27, max 27) | 27 (p90 28, max 29) | 27 (p90 28, max 29) | 27 (p90 28, max 29) | 27 | 0 | 0 | 0.00 |
| d_fail_10 | 27 (p90 27, max 28) | 28 (p90 28, max 29) | 29 (p90 31, max 31) | 29 (p90 31, max 31) | 29 (p90 31, max 31) | 29 | 0 | 0 | 0.00 |
| d_fail_20 | 30 (p90 31, max 31) | 32 (p90 32, max 32) | 35 (p90 38, max 41) [19/20 seeds] | 34 (p90 38, max 41) | 34 (p90 38, max 41) | 34 | 0 | 0 | 0.00 |
| d_fail10_poison1 | 28 (p90 29, max 29) | 29 (p90 30, max 32) [15/20 seeds] | not converged | 35 (p90 39, max 41) | 35 (p90 39, max 41) | 30 | 4 | 0 | 0.00 |
| d_outage | 28 (p90 29, max 29) | 29 (p90 30, max 30) | 30 (p90 31, max 32) | 30 (p90 31, max 32) | 30 (p90 31, max 32) | 30 | 0 | 0 | 0.00 |
| e_lambda_5 | 24 (p90 24, max 24) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 34 (p90 35, max 35) | 25 | 0 | 0 | 0.00 |
| e_lambda_20 | 24 (p90 24, max 24) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | not converged | 25 | 0 | 504 | -0.01 |
| e_lambda_50 | 24 (p90 24, max 24) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | not converged | 25 | 0 | 3654 | 29.77 |
| e_lambda5_fail10 | 27 (p90 27, max 28) | 28 (p90 28, max 29) | 29 (p90 31, max 33) | 29 (p90 31, max 33) | 40 (p90 43, max 46) | 29 | 0 | 0 | 0.00 |
| g_bump_best | 49 | 50 | 50 | 50 | 50 | 24 | 0 | 0 | -9.80 |
| g_bump_production | 132 (p90 133, max 133) | 134 (p90 135, max 136) | 135 (p90 137, max 138) | 135 (p90 137, max 138) | 172 (p90 178, max 181) | 55 | 0 | 0 | -7.27 |
| h_moderate | 46 (p90 46, max 47) | 48 (p90 48, max 48) | 48 (p90 49, max 53) | 48 (p90 49, max 53) | 94 (p90 97, max 100) | 48 | 0 | 0 | -5.39 |
| h_stressed | 66 (p90 67, max 69) | 69 (p90 70, max 72) | 70 (p90 72, max 72) | 70 (p90 72, max 72) | 229 (p90 245, max 254) | 70 | 0 | 0 | -2.13 |
| h_stressed_lambda8 | 67 (p90 68, max 68) | 70 (p90 71, max 71) | 70 (p90 71, max 72) | 70 (p90 71, max 72) | not converged | 70 | 0 | 614 | 0.88 |
| i_quota5 | 95 | 99 | 100 | 100 | 100 | 100 | 0 | 0 | -5.00 |
| i_cadence3 | 72 | 75 | 75 | 75 | 75 | 75 | 0 | 0 | -6.94 |
| i_no_detail_route | not converged | not converged | not converged | not converged | not converged | 0 | 0 | 500 | 0.00 |
| f_listing_blind | not converged | not converged | not converged | not converged | not converged | 1 | 0 | 480 | 0.00 |

## Two-board fairness (shared quota 20/run)

| Scenario | boardA T100 | boardB T100 | Jain (service shares) |
|---|---|---|---|
| f_round_robin | 50 | 50 | 1.000 |
| f_proportional | 50 | 50 | 1.000 |
| f_strict_priority | 25 | 50 | 1.000 |
| f_global_fifo | 25 | 50 | 1.000 |
| f_asym_round_robin | 30 | 10 | 0.692 |
| f_asym_proportional | 30 | 30 | 0.692 |
| f_asym_strict_priority | 25 | 30 | 0.692 |
| f_strict_lambdaA | 25.0 | None | 0.500 |
| f_rr_lambdaA | 50.0 | 50.0 | 0.725 |

## Analytical cross-checks

| Case | S_skill | f | λ | μ=S(1−f) | ceil(N/μ) | fluid T_empty | NegBin p90 runs | stable |
|---|---|---|---|---|---|---|---|---|
| best | 20 | 0.0 | 0.0 | 20.00 | 25 | 25.0 | 25.0 | True |
| pay30 | 14 | 0.0 | 0.0 | 14.00 | 36 | 35.71 | 35.71 | True |
| pay60 | 8 | 0.0 | 0.0 | 8.00 | 63 | 62.5 | 62.5 | True |
| deadline16 | 16 | 0.0 | 0.0 | 16.00 | 32 | 31.25 | 31.25 | True |
| deadline12 | 12 | 0.0 | 0.0 | 12.00 | 42 | 41.67 | 41.67 | True |
| deadline8 | 8 | 0.0 | 0.0 | 8.00 | 63 | 62.5 | 62.5 | True |
| fail5 | 20 | 0.05 | 0.0 | 19.00 | 27 | 26.32 | 26.65 | True |
| fail10 | 20 | 0.1 | 0.0 | 18.00 | 28 | 27.78 | 28.28 | True |
| fail20 | 20 | 0.2 | 0.0 | 16.00 | 32 | 31.25 | 32.05 | True |
| lam5 | 20 | 0.0 | 5.0 | 20.00 | 25 | 33.33 | 25.0 | True |
| lam5_f10 | 20 | 0.1 | 5.0 | 18.00 | 28 | 38.46 | 28.28 | True |
| h_moderate | 11 | 0.05 | 5.0 | 10.45 | 48 | 91.74 | 48.46 | True |
| h_stressed | 8 | 0.1 | 5.0 | 7.20 | 70 | 227.27 | 70.7 | True |
| quota5 | 5 | 0.0 | 0.0 | 5.00 | 100 | 100.0 | 100.0 | True |

## Sensitivity: fluid runs-to-empty, N=500 (— = unstable, λ ≥ μ)

| S_skill | f | μ | λ=0 | λ=5 | λ=10 |
|---|---|---|---|---|---|
| 20 | 0% | 20.0 | 25 | 33 | 50 |
| 20 | 5% | 19.0 | 26 | 36 | 56 |
| 20 | 10% | 18.0 | 28 | 38 | 62 |
| 20 | 20% | 16.0 | 31 | 46 | 83 |
| 16 | 0% | 16.0 | 31 | 46 | 83 |
| 16 | 5% | 15.2 | 33 | 49 | 96 |
| 16 | 10% | 14.4 | 35 | 53 | 114 |
| 16 | 20% | 12.8 | 39 | 64 | 179 |
| 12 | 0% | 12.0 | 42 | 71 | 250 |
| 12 | 5% | 11.4 | 44 | 78 | 357 |
| 12 | 10% | 10.8 | 46 | 86 | 625 |
| 12 | 20% | 9.6 | 52 | 109 | — |
| 8 | 0% | 8.0 | 62 | 167 | — |
| 8 | 5% | 7.6 | 66 | 192 | — |
| 8 | 10% | 7.2 | 69 | 227 | — |
| 8 | 20% | 6.4 | 78 | 357 | — |
| 5 | 0% | 5.0 | 100 | — | — |
| 5 | 5% | 4.8 | 105 | — | — |
| 5 | 10% | 4.5 | 111 | — | — |
| 5 | 20% | 4.0 | 125 | — | — |
