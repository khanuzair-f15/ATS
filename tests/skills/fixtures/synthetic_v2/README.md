# synthetic_v2 fixtures

## Purpose and responsibilities

Fresh synthetic partition for C4 dictionary-v2 evaluation
(JI-PROMPT-2026-12-08-07 under -05), generated with generator/split
seed **20261209** as the M26 independent evaluation set: v2
behaviours were tuned on Gate 2 integration findings, not on
held-out results, and the original `synthetic_v1` held-out split
remains an untouched v1 regression.

## Files contained in this directory

- `postings.jsonl` — 1,295 synthetic postings with gold labels
  (simulated; no real employer text, M23: 0 permitted classes).
- `split_manifest.json` — grouped 60/40 split manifest; leakage
  check passed (0 cross-split violations), calibration 763 /
  held-out 532 postings.
- `v1_report_{calibration,heldout}_v2engine.json/.md` — V1 harness
  reports under the dictionary-v2 engine.
- `v1_report_{calibration,heldout}_v1engine.json/.md` — same
  partition under the v1 engine (comparison baseline).
- `predictions_{calibration,heldout}_v{1,2}engine.jsonl` —
  per-posting predictions backing the reports.
- `README.md` — this file.

## Subdirectories and their responsibilities

None.

## How the components work

Regenerate deterministically with
`PYTHONPATH=src python plans/track-c-resume-matching/c4-extraction/generate_fresh_partition.py`.
Reports use the accepted V1 enforcement (denominators, support and
kappa gates, Wilson intervals, zero-denominator = not measured).
Exit code 2 on these reports reflects watchlist ambiguity tokens
(excel/ruby/rust/spring/swift) whose synthetic gold support is 24
postings per token — below the ≥30 per-token floor after splitting —
so they are honestly `not_measured`; core classes and the Gate 2
tokens (go/c/r/java) pass. Synthetic results are simulated evidence;
launch V1 remains **not measured**.

## Dependencies and interfaces

Consumed by `tests/skills/extraction/test_c4_harness.py`. Produced
by `jobindex.skills.extraction.synthetic`, `.split`, and `.harness`.

## Configuration

Seed 20261209 (generator and split). Thresholds:
`v1-accepted-2026-12-08` (unchanged).

## Usage, development and testing instructions

`PYTHONPATH=src python -m pytest tests/skills/extraction/test_c4_harness.py -q`

## Known limitations and maintenance information

- Watchlist tokens need ≥30 gold tags per split for measured
  verdicts; raising generator tag counts requires a new generator
  version and a fresh partition (never tune on this held-out set).
- The generator does not produce list-negation, `not only`, or
  `not required but preferred` phrasings; those v2 behaviours are
  covered by unit tests, not by this partition's metrics.

## Change history

- 2026-12-08 — Created (C4): fresh partition + v1/v2 comparison
  reports.
