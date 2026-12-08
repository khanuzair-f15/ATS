"""Regenerate the C4 fresh synthetic partition (M26 independent set).

Seed 20261209 (generator + split). Writes postings, split manifest,
and v1/v2-engine V1 reports under tests/skills/fixtures/synthetic_v2/.
Synthetic only; reports are simulated evidence, never production V1.

Run: PYTHONPATH=src python plans/track-c-resume-matching/c4-extraction/generate_fresh_partition.py
"""

from __future__ import annotations

import json
from pathlib import Path

from jobindex.skills.extraction.dictionary import AliasIndex
from jobindex.skills.extraction.harness import evaluate, write_outputs
from jobindex.skills.extraction.split import manifest_json, split_postings
from jobindex.skills.extraction.synthetic import build_synthetic_dictionary, generate

SEED = 20261209
OUT = Path("tests/skills/fixtures/synthetic_v2")


def main() -> None:
    posts = generate(seed=SEED)
    result = split_postings(posts, seed=SEED)
    assert result.leakage["passed"] is True
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "postings.jsonl").write_text(
        "".join(json.dumps(p.to_json(), sort_keys=True) + "\n" for p in posts),
        encoding="utf-8",
    )
    (OUT / "split_manifest.json").write_text(
        manifest_json(posts, result, seed=SEED), encoding="utf-8"
    )
    by_id = {p.posting_id: p for p in posts}
    subsets = {
        name: [
            by_id[pid]
            for g in result.groups
            if g.split == name
            for pid in g.posting_ids
        ]
        for name in ("calibration", "heldout")
    }
    for version in (2, 1):
        index = AliasIndex.from_records(
            build_synthetic_dictionary(version), dictionary_version=version
        )
        for name, subset in subsets.items():
            report, rows = evaluate(subset, index, split_name=name)
            stem = f"v1_report_{name}_v{version}engine"
            write_outputs(report, rows, OUT, stem=stem)
            (OUT / f"predictions_{name}_v{version}engine.jsonl").write_text(
                "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows),
                encoding="utf-8",
            )
            print(stem, "exit", report["exit_code"])


if __name__ == "__main__":
    main()
