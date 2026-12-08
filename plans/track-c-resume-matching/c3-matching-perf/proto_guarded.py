#!/usr/bin/env python3
"""C3 guarded B-wide evaluation: rare-skill union guard + width sensitivity.

B2g pool = overlap-count top-W  UNION  per-rare-skill top-Q by
(sort_at DESC NULLS LAST, id ASC), where rare = df < 2% of eligible.
Exact rescore, cap 5,000. Also reports B-wide at W in {10000, 30000}
and which recall floor the pair class fails.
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
from jobindex.skills.matching.keyset import MatchKey, sort_key
from jobindex.skills.matching.shapes import CAP
from proto_prerank import Features, broad_classes, metrics_for

RARE_DF_FRACTION = 0.02
RARE_QUOTA = 1000


def shape_b2g(f: Features, cap: int = CAP, width: int = 20_000) -> list[int]:
    pool: dict[int, object] = {}
    for j in f._pre_order(f.overlap)[:width]:
        pool[j.job_id] = j
    threshold = RARE_DF_FRACTION * f.corpus.n_eligible
    rare_skills = [s for s in f.user_skills if f.corpus.df.get(s, 0) < threshold]
    if rare_skills:
        by_skill: dict[int, list] = {s: [] for s in rare_skills}
        for job in f.candidates:
            for sid in job.skill_ids:
                if sid in by_skill:
                    by_skill[sid].append(job)
        for holders in by_skill.values():
            holders.sort(
                key=lambda j: sort_key(MatchKey(score=0, sort_at=j.sort_at, job_id=j.job_id))
            )
            for j in holders[:RARE_QUOTA]:
                pool[j.job_id] = j
    return f._order(list(pool.values()))[:cap]


def main() -> None:
    start = time.time()
    out: dict = {
        "environment": {
            "label": "Python reference, frozen synthetic corpus; hosted not measured",
            "loadavg_start": [round(x, 2) for x in os.getloadavg()],
            "rare_df_fraction": RARE_DF_FRACTION,
            "rare_quota": RARE_QUOTA,
        },
        "seeds": [],
    }
    for seed in (20261208, 20261209):
        corpus = shapes.generate_corpus(125_000, seed=seed)
        seed_out: dict = {"seed": seed, "classes": {}}
        for name, skills in broad_classes(corpus).items():
            f = Features(corpus, skills)
            entry = {
                "b_wide_w10000": metrics_for(f.shape_b_wide(width=10_000), f.reference),
                "b_wide_w30000": metrics_for(f.shape_b_wide(width=30_000), f.reference),
                "b2g": metrics_for(shape_b2g(f), f.reference),
            }
            seed_out["classes"][name] = entry
            print(
                f"seed={seed} {name}: W10k ovl={entry['b_wide_w10000']['seq_overlap']:.3f} "
                f"pass={entry['b_wide_w10000']['passes']} | W30k ovl={entry['b_wide_w30000']['seq_overlap']:.3f} "
                f"pass={entry['b_wide_w30000']['passes']} | B2g ovl={entry['b2g']['seq_overlap']:.3f} "
                f"r20={entry['b2g']['r20']:.3f} r100={entry['b2g']['r100']:.3f} "
                f"r500={entry['b2g']['r500']:.3f} pass={entry['b2g']['passes']}",
                flush=True,
            )
        out["seeds"].append(seed_out)
    out["elapsed_s"] = round(time.time() - start, 1)
    out["environment"]["loadavg_end"] = [round(x, 2) for x in os.getloadavg()]
    Path("proto_guarded_results.json").write_text(json.dumps(out, indent=1))
    print(f"wrote proto_guarded_results.json in {out['elapsed_s']}s")


if __name__ == "__main__":
    main()
