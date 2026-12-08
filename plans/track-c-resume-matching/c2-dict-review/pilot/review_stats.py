#!/usr/bin/env python3
"""C2 review statistics — Cohen's kappa, Clopper-Pearson bound, timing.

Stdlib only. Used for the pilot (kappa + timing) and the frozen
600-alias routine sample (defect-rate gate). All gates are defined in
PILOT_PROTOCOL.md / SAMPLE600_DESIGN_FROZEN.md; this script only computes.

Usage:
  review_stats.py kappa R1.jsonl R2.jsonl      # disposition records
  review_stats.py ucb DEFECTS N                # one-sided 95% CP upper bound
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
    elif cmd == "timing":
        print(json.dumps(timing_report(argv[2]), indent=2))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
