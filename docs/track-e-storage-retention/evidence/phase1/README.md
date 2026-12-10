# phase1

## Purpose
Raw reproducible evidence for the Track E workstream named by this folder; see the parent evidence README and the corresponding numbered report in ../../.

## Responsibilities
Sanitized scripts/results/logs only; no secrets or dumps.

## Files and subfolders
- README.md
- alembic_125k_phase1.log
- alembic_125k_phase1_b3.log
- alembic_verify_pg16.log
- alembic_verify_pg17.log
- collect_db_phase1.log
- dist_125k_phase1.json
- dist_125k_phase1_b3.json
- gen_125k_phase1.log
- gen_125k_phase1_b3.log
- mypy_phase1.log
- phase1_summary.md
- ruff_phase1.log
- runA2_results.json
- runB_results.json
- u09_rehearsal.py
- u09_results.json
- u09_runA.log
- u09_runA2.log
- u09_runB.log
- u09_runB2.log
- u09_runB3.log
- verify_pg16.log
- verify_pg17.log
- verify_phase1.sh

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
