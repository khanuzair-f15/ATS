# er01-reproof-va

## Purpose
Raw reproducible evidence for the Track E workstream named by this folder; see the parent evidence README and the corresponding numbered report in ../../.

## Responsibilities
Sanitized scripts/results/logs only; no secrets or dumps.

## Files and subfolders
- README.md
- measure_transient.py
- reproof.py
- reproof_pg16.json
- reproof_pg16_run1.json
- reproof_pg17.json
- reproof_pg17_run1.json
- reproof_pg17_run2_precorrection.json
- run_pg16.log
- run_pg16_r2.log
- run_pg17.log
- run_pg17_r2.log
- run_pg17_r3.log
- setup.py
- setup.sh
- transient_pg55436.json
- transient_pg55437.json

## Interfaces
Reproduction entry points are the scripts in this folder (disposable PG16/17, explicit revisions).

## Configuration
Seed 20261128 unless a file states otherwise; sanitize NO_PROXY for local runs.

## Operation
Disposable databases only; never hosted.

## Testing
Verdicts: parent-folder numbered reports (evidence-labelled).

## Dependencies
../../07-harness-restoration.md, ../../08-pg17-harness.md.

## Change history
- 2026-12-10: preserved (push #12).
