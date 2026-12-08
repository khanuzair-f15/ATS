#!/usr/bin/env python3
"""C2 review statistics — Cohen's kappa, Clopper-Pearson bound, timing.

Stdlib only. Used for the pilot (kappa + timing) and the frozen
600-alias routine sample (defect-rate gate). All gates are defined in
PILOT_PROTOCOL.md / SAMPLE600_DESIGN_FROZEN.md; this script only computes.

Usage:
  review_stats.py kappa R1.jsonl R2.jsonl      # disposition records
  review_stats.py ucb DEFECTS N                # one-sided 95% CP upper bound
  review_stats.py stratified-ucb X1 X2 X3 X4   # design-weighted 95% UCB
                                               # (Korn-Graubard; freeze v2)
  review_stats.py timing TIMING.jsonl          # per-class timing summary
"""
import json
import math
import statistics
import sys
from collections import Counter

CATEGORIES = ["accept", "reject", "context_required", "stoplist", "escalate"]


def load_jsonl(path):
    return [json.loads(line) for line in open(path) if line.strip()]


def key(rec):
    return (rec["skill_id"], rec["surface_form_normalized"])


def cohens_kappa(pairs, categories):
    """pairs: list of (r1, r2) dispositions. Returns (kappa, raw_agreement)."""
    n = len(pairs)
    if n == 0:
        return None, None
    agree = sum(1 for a, b in pairs if a == b) / n
    c1 = Counter(a for a, _ in pairs)
    c2 = Counter(b for _, b in pairs)
    expected = sum((c1[c] / n) * (c2[c] / n) for c in categories)
    if expected >= 1.0:
        return None, agree
    return (agree - expected) / (1 - expected), agree


def kappa_report(r1_path, r2_path):
    r1 = {key(r): r for r in load_jsonl(r1_path)}
    r2 = {key(r): r for r in load_jsonl(r2_path)}
    common = sorted(set(r1) & set(r2), key=lambda k: (str(k[0]), k[1]))
    missing = sorted(set(r1) ^ set(r2), key=lambda k: (str(k[0]), k[1]))
    pairs = [(r1[k]["disposition"], r2[k]["disposition"]) for k in common]
    kappa, agree = cohens_kappa(pairs, CATEGORIES)
    disagreements = [k for k in common
                     if r1[k]["disposition"] != r2[k]["disposition"]]
    confusion = Counter(pairs)
    return {
        "n_paired": len(common),
        "n_unpaired": len(missing),
        "unpaired_keys": [list(k) for k in missing],
        "kappa_5way": kappa,
        "raw_agreement": agree,
        "disagreements": len(disagreements),
        "adjudication_rate": (len(disagreements) / len(common)) if common else None,
        "confusion": {f"{a}|{b}": c for (a, b), c in sorted(confusion.items())},
        "gate_kappa_ge_0.60": (kappa is not None and kappa >= 0.60),
        "gate_adjudication_le_0.25": (
            len(disagreements) / len(common) <= 0.25) if common else None,
    }


def _binom_cdf(k, n, p):
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i)
               for i in range(k + 1))


def clopper_pearson_upper(defects, n, confidence=0.95):
    """One-sided exact upper bound: smallest p with P(X<=defects|p)=1-conf."""
    if defects >= n:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if _binom_cdf(defects, n, mid) > 1 - confidence:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _betacf(a, b, x):
    """Continued fraction for the incomplete beta function (NR betacf)."""
    fpmin = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-14:
            break
    return h


def _betai(a, b, x):
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def beta_quantile(prob, a, b):
    """Beta(a, b) quantile by bisection on _betai."""
    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if _betai(a, b, mid) < prob:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# Frozen 600-sample design (SAMPLE600_DESIGN_FROZEN.md v2): strata in
# sorted (match_mode, alias_source) order with artefact-pinned sizes.
STRATA = [
    ("ngram|esco_alt_label", 25488, 411),
    ("ngram|jobindex_curated", 6010, 120),
    ("token|esco_alt_label", 208, 33),
    ("token|jobindex_curated", 403, 36),
]


def stratified_ucb(defects, confidence=0.95):
    """Design-weighted one-sided UCB for the population defect rate.

    Korn-Graubard effective-sample-size Clopper-Pearson bound for a
    stratified proportion: p_hat = sum W_h p_h with design-based
    variance (finite-population correction included); n_eff =
    p_hat(1-p_hat)/Var_used, x_eff = p_hat*n_eff; UCB is the
    Beta(x_eff+1, n_eff-x_eff) confidence quantile. Var_used is
    floored at the homogeneity design variance p_hat(1-p_hat)/n_eff0
    (n_eff0 = 1 / sum(W_h^2 (1-f_h) / n_h) = 555.7), i.e. n_eff is
    capped at n_eff0: precision beyond the homogeneity design is not
    claimed from observed defect concentration, which may be luck.
    Zero-defect fallback: x_eff = 0 at n_eff0. Frozen as the
    600-sample defect-rate gate in freeze v2 (method validation:
    sample600_method_validation.py; simulated coverage >= 96.7% at
    the 1% boundary across nine heterogeneity scenarios).
    """
    total_pop = sum(s[1] for s in STRATA)
    weights = [s[1] / total_pop for s in STRATA]
    fracs = [s[2] / s[1] for s in STRATA]
    rates = [defects[i] / STRATA[i][2] for i in range(len(STRATA))]
    p_hat = sum(weights[i] * rates[i] for i in range(len(STRATA)))
    var_hat = sum(weights[i] ** 2 * (1 - fracs[i])
                  * rates[i] * (1 - rates[i]) / (STRATA[i][2] - 1)
                  for i in range(len(STRATA)))
    n_eff0 = 1.0 / sum(weights[i] ** 2 * (1 - fracs[i]) / STRATA[i][2]
                       for i in range(len(STRATA)))
    var_used = max(var_hat, p_hat * (1 - p_hat) / n_eff0)
    if p_hat == 0.0 or var_used == 0.0:
        n_eff = n_eff0
        x_eff = p_hat * n_eff
    else:
        n_eff = p_hat * (1 - p_hat) / var_used
        x_eff = p_hat * n_eff
    bound = beta_quantile(confidence, x_eff + 1, n_eff - x_eff)
    pooled = clopper_pearson_upper(sum(defects),
                                   sum(s[2] for s in STRATA), confidence)
    return {
        "strata": [s[0] for s in STRATA],
        "defects_by_stratum": list(defects),
        "stratified_estimate": p_hat,
        "stratified_estimate_pct": round(p_hat * 100, 3),
        "n_eff": n_eff,
        "x_eff": x_eff,
        "ucb95": bound,
        "ucb95_pct": round(bound * 100, 3),
        "gate_ucb_le_1pct": bound <= 0.01,
        "pooled_cp_ucb95_pct_reported_only": round(pooled * 100, 3),
    }


def timing_report(path):
    rows = load_jsonl(path)
    by_class = {}
    for r in rows:
        by_class.setdefault(r.get("primary_class", "unknown"), []).append(
            r["active_seconds"] / 60.0)
    out = {}
    for cls, vals in sorted(by_class.items()):
        vals.sort()
        out[cls] = {
            "n": len(vals),
            "median_min": statistics.median(vals),
            "p95_min": vals[min(len(vals) - 1, math.ceil(0.95 * len(vals)) - 1)],
            "mean_min": statistics.fmean(vals),
            "total_min": sum(vals),
        }
    return out


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "kappa":
        print(json.dumps(kappa_report(argv[2], argv[3]), indent=2))
    elif cmd == "ucb":
        defects, n = int(argv[2]), int(argv[3])
        bound = clopper_pearson_upper(defects, n)
        print(json.dumps({"defects": defects, "n": n,
                          "ucb95": bound, "ucb95_pct": round(bound * 100, 3),
                          "gate_ucb_le_1pct": bound <= 0.01}, indent=2))
    elif cmd == "stratified-ucb":
        defects = [int(v) for v in argv[2:6]]
        assert len(defects) == len(STRATA), "need one defect count per stratum"
        print(json.dumps(stratified_ucb(defects), indent=2))
    elif cmd == "timing":
        print(json.dumps(timing_report(argv[2]), indent=2))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
