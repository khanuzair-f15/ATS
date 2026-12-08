#!/usr/bin/env python3
"""C2 pilot selection — FROZEN method (see PILOT_PROTOCOL.md).

Deterministic stratified selection of 50 critical aliases + blinded
reviewer packs. Stdlib only. Run once; output is committed. Re-running
must reproduce byte-identical pilot_50.json (selection key is a pure
function of the frozen seed and alias identity).

Frozen parameters (do not change after the freeze commit; any change is
a new freeze version with the original selection retained on record):
  seed            = "C2-PILOT-20261208-v1"
  primary class   = precedence exact_case_sensitive > context_required
                    > cross_source_merge > jobindex_coined
  certainty       = exact_case_sensitive (2/2) + python dual-skill pair
                    (skill_id 1967, 5534; form "python")
  allocation      = exact 2, context_required 22 (2 certainty + 20 sampled),
                    cross_source_merge 21 (3 slash-compound + 18 other),
                    jobindex_coined 5  -> total 50
  selection key   = SHA-256(seed|skill_id|surface_form_normalized|match_mode),
                    ascending within stratum
  batches         = 5 batches x 10, stratified round-robin by primary class;
                    per-reviewer batch order + within-batch order from
                    SHA-256(seed|R1|...) / SHA-256(seed|R2|...)
  blinding        = packs strip review_status_v1, reviewer_* and
                    adjudication fields (no Gate 2 single-review leakage)
"""
import hashlib
import json
from pathlib import Path

SEED = "C2-PILOT-20261208-v1"
HERE = Path(__file__).resolve().parent
CRITICAL = HERE.parent / "review-set" / "critical_aliases_467.json"
STOPLIST = HERE.parent / "review-set" / "stoplist_forms_7.json"

PRECEDENCE = ["exact_case_sensitive", "context_required",
              "cross_source_merge", "jobindex_coined"]
PYTHON_PAIR = {(1967, "python"), (5534, "python")}
BLIND_STRIP = {"review_status_v1", "reviewer_disposition",
               "reviewer_1", "reviewer_2", "adjudication"}


def primary_class(alias):
    for cls in PRECEDENCE:
        if cls in alias["critical_classes"]:
            return cls
    raise ValueError(alias)


def sel_key(alias, salt=""):
    raw = f"{SEED}{salt}|{alias['skill_id']}|{alias['surface_form_normalized']}|{alias['match_mode']}"
    return hashlib.sha256(raw.encode()).hexdigest()


def take(pool, k, salt=""):
    return sorted(pool, key=lambda a: sel_key(a, salt))[:k]


def select(aliases):
    by = {c: [a for a in aliases if primary_class(a) == c] for c in PRECEDENCE}
    picked = []
    picked += by["exact_case_sensitive"]  # certainty 2/2
    ctx = by["context_required"]
    certainty = [a for a in ctx
                 if (a["skill_id"], a["surface_form_normalized"]) in PYTHON_PAIR]
    rest = [a for a in ctx if a not in certainty]
    picked += certainty + take(rest, 20)
    merge = by["cross_source_merge"]
    picked += take([a for a in merge if a["slash_compound"]], 3)
    picked += take([a for a in merge if not a["slash_compound"]], 18)
    picked += take(by["jobindex_coined"], 5)
    assert len(picked) == 50, len(picked)
    assert len({(a["skill_id"], a["surface_form_normalized"], a["match_mode"])
                for a in picked}) == 50
    return picked


def make_batches(picked):
    """Stratified round-robin into 5 batches of 10 (selection-key order)."""
    ordered = sorted(picked, key=lambda a: (primary_class(a), sel_key(a)))
    batches = [[] for _ in range(5)]
    for i, alias in enumerate(ordered):
        batches[i % 5].append(alias)
    return batches


def blind(alias):
    return {k: v for k, v in alias.items() if k not in BLIND_STRIP}


def pack(batches, stoplist, reviewer):
    order = sorted(range(5), key=lambda b: hashlib.sha256(
        f"{SEED}|{reviewer}|batch{b}".encode()).hexdigest())
    out_batches = []
    for pos, b in enumerate(order):
        items = sorted(batches[b], key=lambda a: sel_key(a, f"|{reviewer}"))
        out_batches.append({
            "batch_id": f"PILOT-{reviewer}-B{pos + 1}",
            "source_batch": b + 1,
            "aliases": [blind(a) for a in items],
        })
    return {
        "pack": f"C2 pilot reviewer pack {reviewer}",
        "seed": SEED,
        "dict_version": 1,
        "instructions": "REVIEWER_INSTRUCTIONS.md",
        "disposition_schema": "../reviewer-protocol/disposition_record.schema.json",
        "timing_schema": "timing_record.schema.json",
        "batches": out_batches,
        "stoplist_module": {
            "module_id": f"PILOT-{reviewer}-S",
            "forms": stoplist,
            "task": "Confirm each stoplist decision and that qualified "
                    "replacements exist and are correctly moded; one "
                    "disposition record per form (skill_id null).",
        },
    }


def main():
    data = json.loads(CRITICAL.read_text())
    stoplist = json.loads(STOPLIST.read_text())
    picked = select(data["aliases"])
    batches = make_batches(picked)
    pilot = {
        "pilot": "C2 timed 50-critical-alias human pilot",
        "seed": SEED,
        "dict_version": data["dict_version"],
        "selection_method": "stratified by primary critical class; certainty: "
                            "exact_case_sensitive 2/2 + python pair; merge "
                            "slash substratum 3; SHA-256 selection key ascending",
        "allocation": {"exact_case_sensitive": 2, "context_required": 22,
                       "cross_source_merge": 21, "jobindex_coined": 5},
        "aliases": [
            {"skill_id": a["skill_id"],
             "surface_form_normalized": a["surface_form_normalized"],
             "match_mode": a["match_mode"],
             "primary_class": primary_class(a),
             "certainty": primary_class(a) == "exact_case_sensitive"
                          or (a["skill_id"], a["surface_form_normalized"]) in PYTHON_PAIR,
             "slash_compound": a["slash_compound"],
             "batch": next(i + 1 for i, b in enumerate(batches) if a in b)}
            for a in sorted(picked, key=lambda x: (primary_class(x), sel_key(x)))
        ],
        "stoplist_module_forms": 7,
    }
    (HERE / "pilot_50.json").write_text(json.dumps(pilot, indent=2) + "\n")
    for reviewer in ("R1", "R2"):
        (HERE / f"pilot_pack_{reviewer}.json").write_text(
            json.dumps(pack(batches, stoplist, reviewer), indent=2) + "\n")
    print("pilot_50.json + pilot_pack_R1.json + pilot_pack_R2.json written")


if __name__ == "__main__":
    main()
