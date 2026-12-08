#!/usr/bin/env python3
"""600-sample defect-gate method validation (SIMULATED; freeze v2 evidence).

Validates the frozen defect-rate gate in review_stats.py
(stratified_ucb: Korn-Graubard effective-sample-size bound with
variance floored at the homogeneity design variance) against the
superseded v1 pooled Clopper-Pearson gate, under stratified sampling
from finite populations with known defect counts. This validates the
STATISTICAL METHOD only; it draws no review sample and says nothing
about the real defect rate of dictionary v1.

Method: for each scenario (population defect counts K_h per stratum),
draw REPS stratified samples without replacement (hypergeometric),
compute both bounds, and report gate pass rate and UCB coverage
(Pr[UCB >= true P]). A valid one-sided 95% UCB has coverage >= 95%
in every scenario. numpy is used for the draws only; the bounds come
from the frozen stdlib code in review_stats.py.

Frozen design: strata N_h = [25488, 6010, 208, 403],
n_h = [411, 120, 33, 36], N = 32109, n = 600 (order as in
review_stats.STRATA). Seed fixed for reproducibility.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_stats import STRATA, clopper_pearson_upper, stratified_ucb

SEED = 20261209
REPS = 20000
NH = np.array([s[1] for s in STRATA])
NH_S = np.array([s[2] for s in STRATA])
N_POP = int(NH.sum())
N_SAMP = int(NH_S.sum())

SCENARIOS = {
    "HOM P=1.00% (all strata 1%)": [255, 60, 2, 4],
    "TOKEN-HIGH P=0.98% (ngram .5%, token 26%)": [127, 30, 54, 105],
    "NGRAM-HIGH P=1.00% (ngram 1.13%, token 0%)": [259, 61, 0, 0],
    "NGRAM-HIGH P=1.12% (ngram 1.27%, token 0%)": [290, 68, 0, 0],
    "CLEAN P=0.30% (all strata .3%)": [76, 18, 1, 1],
    "S3-CONC P=1.00% (token|esco 58%)": [100, 20, 120, 81],
    "S2-CONC P=1.00% (ngram|curated 4.3%)": [40, 260, 5, 16],
    "S4-CONC P=1.00% (token|curated 50%)": [80, 20, 20, 201],
    "MID P=0.60% (homogeneous)": [153, 36, 1, 2],
}


def main():
    rng = np.random.default_rng(SEED)
    pool_cache = {x: clopper_pearson_upper(x, N_SAMP) for x in range(121)}
    kg_cache = {}

    def kg_bound(xs):
        key = tuple(int(v) for v in xs)
        if key not in kg_cache:
            kg_cache[key] = stratified_ucb(list(key))["ucb95"]
        return kg_cache[key]

    print(f"SIMULATED method validation, {REPS} reps/scenario, seed {SEED}")
    for name, k_pop in SCENARIOS.items():
        k_pop = np.array(k_pop)
        true_p = float(k_pop.sum() / N_POP)
        xs = np.stack(
            [rng.hypergeometric(k_pop[i], NH[i] - k_pop[i], NH_S[i], size=REPS)
             for i in range(len(STRATA))], axis=1)
        tot = xs.sum(axis=1)
        pool_u = np.array([pool_cache[min(int(x), 120)] for x in tot])
        kg_u = np.array([kg_bound(xs[r]) for r in range(REPS)])
        bias = (tot.mean() / N_SAMP - true_p) * 100
        print(f"{name}: true P={true_p * 100:.3f}% pooled-bias={bias:+.3f}pp")
        print(f"  pooled CP (v1): pass={np.mean(pool_u <= 0.01) * 100:6.2f}%"
              f" coverage={np.mean(pool_u >= true_p) * 100:6.2f}%")
        print(f"  stratified KG-floored (v2):"
              f" pass={np.mean(kg_u <= 0.01) * 100:6.2f}%"
              f" coverage={np.mean(kg_u >= true_p) * 100:6.2f}%")


if __name__ == "__main__":
    main()
