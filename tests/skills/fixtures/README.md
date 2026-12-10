# tests/skills/fixtures

## Purpose and responsibilities

Committed fixture data for the skills tests. Gate 2 fixtures are
synthetic only: no real description text is captured, derived, or
retained without documented M23 permission (0 classes permitted at
Gate 2; Greenhouse figma/boulevard are restricted_no_retain).

## Files contained in this directory

- `README.md` — this file.

## Subdirectories and their responsibilities

- `synthetic_v1/` — the synthetic V1 labelled set: generated
  postings with gold labels, the grouped split manifest with leakage
  result, and calibration/held-out V1 reports with predictions.

## How the components work

Fixtures are generated deterministically by
`jobindex.skills.extraction.synthetic.generate` (seed 20261208) and
split by `jobindex.skills.extraction.split.split_postings`; the
harness writes the reports. Tests read these artefacts; they do not
regenerate them.

## Dependencies and interfaces

Consumed by `tests/skills/extraction/test_harness.py`.

## Configuration

Generation seed and split constants are recorded in
`synthetic_v1/split_manifest.json`.

## Usage, development and testing instructions

Regenerate only through the T2 fixture procedure (generate → split →
calibration evaluate → held-out evaluate once); any tuning after
held-out results requires a fresh held-out set under M26.

## Known limitations and maintenance information

Synthetic results are simulated evidence and are not production V1
evidence; launch V1 remains not measured until permitted real
captures exist.

## Change history

- 2026-12-08 — Created with Gate 2 T2 synthetic V1 set.
