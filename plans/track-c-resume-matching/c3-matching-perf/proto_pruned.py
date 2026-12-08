#!/usr/bin/env python3
"""C3 exact branch-and-bound pruned Shape A prototype.

A-pruned: rank candidates by overlap count, exact-score the top-W pool,
take S5 = score of the cap-th result. Every excluded candidate has
overlap <= O_excl (the largest overlap outside the pool), so its score
is bounded by floor(10000 * O_excl * w_max / user_w) where w_max is the
largest user-skill weight (score <= 10000*matched_w/user_w and
matched_w <= overlap * w_max). If bound < S5, no excluded candidate can
enter the top-cap: the result is provably the exact Shape A prefix.
Otherwise widen W (x2) and repeat; W=E degenerates to Shape A.

Reports per class: width at which the bound proves exactness, bound
margin, and exactness vs the uncapped reference.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from jobindex.skills.matching import shapes
from jobindex.skills.matching.shapes import CAP
from proto_prerank import Features, broad_classes


def a_pruned(f: Features, cap: int = CAP, width0: int = 20_000) -> dict:
    ranked = f._pre_order(f.overlap)
    e = len(ranked)
    w_max = max(f.corpus.weight(s) for s in f.user_skills)
    width = min(width0, e)
    rounds = 0
    while True:
        rounds += 1
        pool = ranked[:width]
        ordered = f._order(pool)
        if width >= e:
            return {
                "width": width,
                "rounds": rounds,
                "proven": True,
                "degenerate_full": True,
                "exact": ordered[:cap] == f.reference[:cap],
            }
        s5 = f.exact_key[ordered[cap - 1]].score if len(ordered) >= cap else -1
        o_excl = f.overlap[ranked[width].job_id]
        bound = (10_000 * o_excl * w_max) // f.user_w
        if bound < s5:
            return {
                "width": width,
                "rounds": rounds,
                "proven": True,
                "degenerate_full": False,
                "s5": s5,
                "bound": bound,
                "o_excl": o_excl,
                "exact": ordered[:cap] == f.reference[:cap],
            }
        width = min(width * 2, e)


def main() -> None:
    start = time.time()
    out: dict = {
        "environment": {
            "label": "Python reference, frozen synthetic corpus; hosted not measured",
            "loadavg_start": [round(x, 2) for x in os.getloadavg()],
        },
        "seeds": [],
    }
    for seed in (20261208, 20261209):
        corpus = shapes.generate_corpus(125_000, seed=seed)
        seed_out: dict = {"seed": seed, "classes": {}}
        for name, skills in broad_classes(corpus).items():
            f = Features(corpus, skills)
            r20k = a_pruned(f, width0=20_000)
            r10k = a_pruned(f, width0=10_000)
            seed_out["classes"][name] = {"w20000": r20k, "w10000": r10k, "candidates": len(f.reference)}
            print(
                f"seed={seed} {name}: E={len(f.reference)} "
                f"W20k width={r20k['width']} proven={r20k['proven']} exact={r20k['exact']} "
                f"s5={r20k.get('s5')} bound={r20k.get('bound')} | "
                f"W10k width={r10k['width']} exact={r10k['exact']}",
                flush=True,
            )
        out["seeds"].append(seed_out)
    out["elapsed_s"] = round(time.time() - start, 1)
    out["environment"]["loadavg_end"] = [round(x, 2) for x in os.getloadavg()]
    Path("proto_pruned_results.json").write_text(json.dumps(out, indent=1))
    print(f"wrote proto_pruned_results.json in {out['elapsed_s']}s")


if __name__ == "__main__":
    main()
