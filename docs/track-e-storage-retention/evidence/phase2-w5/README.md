# phase2-w5

## Purpose
Raw reproducible evidence for the Track E workstream named by this folder; see the parent evidence README and the corresponding numbered report in ../../.

## Responsibilities
Sanitized scripts/results/logs only; no secrets or dumps.

## Files and subfolders
- README.md
- offline-baseline-56ea0e3.log
- offline-head.log
- tests-db-pg16.log
- tests-pg17-subset.log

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
