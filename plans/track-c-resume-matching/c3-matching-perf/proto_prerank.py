#!/usr/bin/env python3
"""C3 pre-rank prototype evaluation (JI-PROMPT-2026-12-08-07 / C3).

Evaluates stronger Shape-B pre-rank designs against the accepted floors
(R@20>=0.95, R@100>=0.90, R@500>=0.85, capped-sequence overlap>=0.75;
thresholds untouched) on the frozen 125K corpus (seed 20261208) plus an
alternate seed, across the five W1 classes and broader candidate sets.

Designs (candidate features computed once per class, reused):
- B      : frozen Shape B (overlap-count pre-rank, width = cap 5,000).
- B-wide : overlap-count pre-rank to width W (default 20,000), exact
           rescore, cap 5,000. Width is the design knob.
- B-mw   : matched-weight pre-rank, width = cap, exact rescore. In
           PostgreSQL the matched_w aggregate over all E is the Shape A
           cost driver, so B-mw is a recall ceiling reference.
- B-strat: per-user-skill stratified quota (ceil(cap/n_skills) per skill
           by sort_at/id), union trimmed by overlap-count to cap, exact
           rescore.

Usage: python proto_prerank.py [--out proto_results.json]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

from jobindex.skills.matching import idf, shapes
from jobindex.skills.matching.keyset import MatchKey, sort_key
from jobindex.skills.matching.shapes import CAP, Corpus, Job

WIDTH = 20_000


def broad_classes(corpus: Corpus) -> dict[str, tuple[int, ...]]:
    rare10 = shapes.rare_skills(corpus, 10)
    rare1 = shapes.rare_skills(corpus, 1)
    mixed20 = shapes.MIXED10 + (60, 120, 250, 500, 900, 1500, 2600, 3800, 4500, 6000)
    return {
        **shapes.query_classes(corpus),
        "common5": (1, 2, 3, 4, 5),
        "common20": tuple(range(1, 21)),
        "mixed20": mixed20,
        "rare10": rare10,
        "single_rare": rare1,
        "max200b": tuple(range(21, 221)),
        "common_rare_pair": (1, *rare1),
    }


class Features:
    """Per-class candidate features, computed once."""

    def __init__(self, corpus: Corpus, user_skills: tuple[int, ...]) -> None:
        self.corpus = corpus
        self.user_skills = user_skills
        self.user_set = frozenset(user_skills)
        self.user_w = sum(corpus.weight(s) for s in user_skills)
        self.candidates: list[Job] = shapes._candidates(corpus, self.user_set)
        self.overlap: dict[int, int] = {}
        self.matched_w: dict[int, int] = {}
        self.exact_key: dict[int, MatchKey] = {}
        for job in self.candidates:
            mw = 0
            ov = 0
            for sid in job.skill_ids:
                if sid in self.user_set:
                    ov += 1
                    mw += corpus.weight(sid)
            self.overlap[job.job_id] = ov
            self.matched_w[job.job_id] = mw
            self.exact_key[job.job_id] = MatchKey(
                score=idf.score(mw, self.user_w, len(job.skill_ids)),
                sort_at=job.sort_at,
                job_id=job.job_id,
            )
        self.reference = self._order(self.candidates)

    def _order(self, jobs: list[Job]) -> list[int]:
        return [j.job_id for j in sorted(jobs, key=lambda j: sort_key(self.exact_key[j.job_id]))]

    def _pre_order(self, key_score: dict[int, int]) -> list[Job]:
        return sorted(
            self.candidates,
            key=lambda j: sort_key(
                MatchKey(score=key_score[j.job_id], sort_at=j.sort_at, job_id=j.job_id)
            ),
        )

    def shape_b(self, cap: int = CAP) -> list[int]:
        return self._order(self._pre_order(self.overlap)[:cap])

    def shape_b_wide(self, cap: int = CAP, width: int = WIDTH) -> list[int]:
        return self._order(self._pre_order(self.overlap)[:width])[:cap]

    def shape_b_mw(self, cap: int = CAP) -> list[int]:
        return self._order(self._pre_order(self.matched_w)[:cap])

    def shape_b_strat(self, cap: int = CAP) -> list[int]:
        quota = math.ceil(cap / len(self.user_skills))
        by_skill: dict[int, list[Job]] = {sid: [] for sid in self.user_skills}
        for job in self.candidates:
            for sid in job.skill_ids:
                if sid in by_skill:
                    by_skill[sid].append(job)
        picked: dict[int, Job] = {}
        for holders in by_skill.values():
            holders.sort(
                key=lambda j: sort_key(MatchKey(score=0, sort_at=j.sort_at, job_id=j.job_id))
            )
            for j in holders[:quota]:
                picked[j.job_id] = j
        pool = list(picked.values())
        if len(pool) > cap:
            pool.sort(
                key=lambda j: sort_key(
                    MatchKey(score=self.overlap[j.job_id], sort_at=j.sort_at, job_id=j.job_id)
                )
            )
            pool = pool[:cap]
        return self._order(pool)


def metrics_for(got: list[int], reference: list[int], cap: int = CAP) -> dict:
    e = len(reference)
    denom = min(cap, e)
    overlap = (len(set(got) & set(reference[:cap])) / denom) if denom else 1.0
    r20 = shapes._recall_at(20, got, reference, e)
    r100 = shapes._recall_at(100, got, reference, e)
    r500 = shapes._recall_at(500, got, reference, e)
    return {
        "candidates": e,
        "bounded": e > cap,
        "r20": round(r20, 4),
        "r100": round(r100, 4),
        "r500": round(r500, 4),
        "seq_overlap": round(overlap, 4),
        "passes": (
            r20 >= shapes.THRESHOLD_R20
            and r100 >= shapes.THRESHOLD_R100
            and r500 >= shapes.THRESHOLD_R500
            and overlap >= shapes.THRESHOLD_OVERLAP
        ),
    }


def run_seed(seed: int) -> dict:
    corpus = shapes.generate_corpus(125_000, seed=seed)
    out: dict = {"seed": seed, "n_eligible": corpus.n_eligible, "classes": {}}
    for name, skills in broad_classes(corpus).items():
        f = Features(corpus, skills)
        a_ids = f.reference[:CAP]
        entry = {
            "n_skills": len(skills),
            "a_prefix_exact": a_ids == f.reference[:CAP],
            "b": metrics_for(f.shape_b(), f.reference),
            "b_wide": metrics_for(f.shape_b_wide(), f.reference),
            "b_mw": metrics_for(f.shape_b_mw(), f.reference),
            "b_strat": metrics_for(f.shape_b_strat(), f.reference),
        }
        out["classes"][name] = entry
        print(
            f"seed={seed} {name}: E={entry['b']['candidates']} "
            f"B ovl={entry['b']['seq_overlap']:.3f} pass={entry['b']['passes']} | "
            f"Bwide ovl={entry['b_wide']['seq_overlap']:.3f} r500={entry['b_wide']['r500']:.3f} "
            f"pass={entry['b_wide']['passes']} | Bmw ovl={entry['b_mw']['seq_overlap']:.3f} "
            f"pass={entry['b_mw']['passes']} | Bstrat ovl={entry['b_strat']['seq_overlap']:.3f} "
            f"pass={entry['b_strat']['passes']}",
            flush=True,
        )
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="proto_results.json")
    args = parser.parse_args()
    start = time.time()
    results = {
        "environment": {
            "label": "Python reference on frozen synthetic corpus; hosted not measured",
            "loadavg_start": [round(x, 2) for x in os.getloadavg()],
            "width_b_wide": WIDTH,
            "thresholds": {
                "r20": shapes.THRESHOLD_R20,
                "r100": shapes.THRESHOLD_R100,
                "r500": shapes.THRESHOLD_R500,
                "overlap": shapes.THRESHOLD_OVERLAP,
            },
        },
        "seeds": [run_seed(20261208), run_seed(20261209)],
        "elapsed_s": round(time.time() - start, 1),
    }
    results["environment"]["loadavg_end"] = [round(x, 2) for x in os.getloadavg()]
    Path(args.out).write_text(json.dumps(results, indent=1))
    print(f"wrote {args.out} in {results['elapsed_s']}s")


if __name__ == "__main__":
    main()
