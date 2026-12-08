#!/usr/bin/env python3
"""C2 600-alias routine sample — FROZEN design (SAMPLE600_DESIGN_FROZEN.md).

Default run: verify the population against the pinned dictionary artefact
and print strata + allocation (no draw). `--draw` executes the frozen draw
and writes sample600_draw.json; the draw is a separate recorded step taken
only after the freeze commit and reviewer confirmation. Stdlib only.

Frozen parameters:
  population  = dictionary v1 aliases (artefact SHA-256
                3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e)
                with review_status in {auto_generated_pending,
                single_reviewed}, excluding the 467 critical aliases
                (identity: skill_id + surface_form_normalized + match_mode)
  strata      = match_mode x alias_source (4 strata)
  allocation  = proportional with minimum 30 per stratum (take-all if a
                stratum population < 30); n = 600
  seed        = "C2-SAMPLE600-20261208-v1"
  draw key    = SHA-256(seed|skill_id|surface_form_normalized|match_mode),
                ascending within stratum; no replacements
"""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

SEED = "C2-SAMPLE600-20261208-v1"
ARTEFACT_SHA256 = "3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]  # worktree root
DICT = ROOT / "data/skill_dictionary/build/dictionary_v1.json"
CRITICAL = HERE.parent / "review-set" / "critical_aliases_467.json"
N = 600
MIN_PER_STRATUM = 30


def alias_key(a):
    return (a["skill_id"], a["surface_form_normalized"], a["match_mode"])


def population():
    raw = DICT.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert digest == ARTEFACT_SHA256, f"artefact drift: {digest}"
    aliases = json.loads(raw)["aliases"]
    critical = {alias_key(a) for a in json.loads(CRITICAL.read_text())["aliases"]}
    pop = [a for a in aliases
           if a["review_status"] in ("auto_generated_pending", "single_reviewed")
           and alias_key(a) not in critical]
    pop.sort(key=lambda a: (a["skill_id"], a["surface_form_normalized"],
                            a["match_mode"]))
    return pop


def allocation(strata_sizes):
    alloc = {s: min(MIN_PER_STRATUM, n) for s, n in strata_sizes.items()}
    remaining = N - sum(alloc.values())
    big = {s: n for s, n in strata_sizes.items() if alloc[s] < n}
    total_big = sum(big.values())
    for s, n in sorted(big.items()):
        share = remaining * n / total_big
        alloc[s] += int(share)
    # distribute rounding remainder by largest fractional part
    leftover = N - sum(alloc.values())
    fracs = sorted(big, key=lambda s: -(remaining * big[s] / total_big
                                        - int(remaining * big[s] / total_big)))
    for s in fracs[:leftover]:
        alloc[s] += 1
    assert sum(alloc.values()) == N
    return alloc


def draw_key(a):
    raw = f"{SEED}|{a['skill_id']}|{a['surface_form_normalized']}|{a['match_mode']}"
    return hashlib.sha256(raw.encode()).hexdigest()


def main():
    pop = population()
    strata = Counter((a["match_mode"], a["alias_source"]) for a in pop)
    alloc = allocation(dict(strata))
    pop_hash = hashlib.sha256(json.dumps(
        [list(alias_key(a)) for a in pop]).encode()).hexdigest()
    print(json.dumps({
        "population_n": len(pop),
        "population_list_sha256": pop_hash,
        "artefact_sha256": ARTEFACT_SHA256,
        "strata": {f"{m}|{s}": {"population": strata[(m, s)],
                                "allocation": alloc[(m, s)]}
                   for (m, s) in sorted(strata)},
    }, indent=2))
    if "--draw" in sys.argv:
        sample = []
        for stratum in sorted(strata):
            pool = [a for a in pop
                    if (a["match_mode"], a["alias_source"]) == stratum]
            sample += sorted(pool, key=draw_key)[:alloc[stratum]]
        assert len(sample) == N
        out = {"seed": SEED, "population_n": len(pop),
               "population_list_sha256": pop_hash,
               "artefact_sha256": ARTEFACT_SHA256,
               "sample": [{"skill_id": a["skill_id"],
                           "surface_form_normalized": a["surface_form_normalized"],
                           "match_mode": a["match_mode"],
                           "alias_source": a["alias_source"],
                           "stratum": f"{a['match_mode']}|{a['alias_source']}"}
                          for a in sample]}
        (HERE / "sample600_draw.json").write_text(json.dumps(out, indent=2) + "\n")
        print("sample600_draw.json written (frozen draw executed)")


if __name__ == "__main__":
    main()
