#!/usr/bin/env python3
"""Timed 200-skill curation pilot (CURATION_PLAN.md section 6).

Selects the first 200 wave-1 skills by skill_id, runs automated
pre-curation checks (generic-category screen, alias sanity, ambiguity
listing) and writes a review queue for agent adjudication. Elapsed time
is measured; extrapolated wave-1 effort uses the section 6 effort model.
Adjudication decisions land in curation/pilot_decisions.json and are
consumed by build_dictionary.py on rebuild.

Stdlib only. No database access.
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "skill_dictionary"
BUILD = DATA / "build"
CURATION = DATA / "curation"
PILOT_SIZE = 200

GENERIC_TAIL = re.compile(
    r"\b(software|systems?|tools?|platforms?|applications?|programs?|suites?)$"
)


def generic_candidate(label: str) -> bool:
    words = label.split()
    if len(words) > 4:
        return False
    if not GENERIC_TAIL.search(label.lower()):
        return False
    # Proper-noun-led names (e.g. "Microsoft Excel") are named products.
    proper = sum(1 for word in words[1:] if word[:1].isupper())
    return proper == 0


def main() -> int:
    started = time.monotonic()
    payload = json.loads((BUILD / "dictionary_v1.json").read_text(encoding="utf-8"))
    skills = sorted(payload["skills"], key=lambda row: row["skill_id"])[:PILOT_SIZE]
    pilot_ids = {row["skill_id"] for row in skills}
    aliases_by_skill: dict[int, list[dict]] = defaultdict(list)
    for alias in payload["aliases"]:
        if alias["skill_id"] in pilot_ids:
            aliases_by_skill[alias["skill_id"]].append(alias)
    form_to_skills: dict[str, set[int]] = defaultdict(set)
    for alias in payload["aliases"]:
        form_to_skills[alias["surface_form_normalized"]].add(alias["skill_id"])

    queue: list[dict] = []
    stats: Counter = Counter()
    for skill in skills:
        aliases = aliases_by_skill[skill["skill_id"]]
        flags: list[str] = []
        if skill["source_class"].startswith("onet") and generic_candidate(skill["label"]):
            flags.append("generic_category_candidate")
        for alias in aliases:
            stats[f"aliases:{alias['match_mode']}"] += 1
            if len(alias["surface_form_normalized"]) <= 2 and alias["match_mode"] == "token":
                flags.append(f"short_token_alias:{alias['surface_form_normalized']}")
            if len(form_to_skills[alias["surface_form_normalized"]]) > 1:
                flags.append(f"ambiguous_form:{alias['surface_form_normalized']}")
        stats["skills"] += 1
        stats["aliases"] += len(aliases)
        if any(
            alias["match_mode"] in ("context_required", "exact_case_sensitive") for alias in aliases
        ):
            stats["context_skills"] += 1
        queue.append(
            {
                "skill_id": skill["skill_id"],
                "concept_key": skill["concept_key"],
                "label": skill["label"],
                "source_class": skill["source_class"],
                "aliases": [
                    {
                        "surface_form": alias["surface_form"],
                        "normalized": alias["surface_form_normalized"],
                        "match_mode": alias["match_mode"],
                        "context_rule_ref": alias["context_rule_ref"],
                    }
                    for alias in aliases
                ],
                "flags": sorted(set(flags)),
            }
        )
    elapsed = time.monotonic() - started
    report = {
        "pilot_size": len(skills),
        "automated_check_elapsed_seconds_measured": round(elapsed, 3),
        "stats": dict(stats),
        "flagged_skills": sum(1 for item in queue if item["flags"]),
        "generic_candidates": [
            item["label"] for item in queue if "generic_category_candidate" in item["flags"]
        ],
        "queue_file": "pilot_queue.json",
        "method": "Automated pre-curation checks over the first 200 wave-1 skills by skill_id; "
        "agent adjudication of flagged exceptions plus sample inspection recorded in "
        "pilot_decisions.json. Double review (second independent reviewer) outstanding: "
        "context_required/exact_case_sensitive/merge/coined aliases stay pending.",
    }
    (CURATION / "pilot_queue.json").write_text(json.dumps(queue, indent=1) + "\n", encoding="utf-8")
    (CURATION / "pilot_report.json").write_text(
        json.dumps(report, indent=1) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
