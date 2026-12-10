# M24 Gate 3b full-matrix completion (pre-3c)

Disposable PG16.16 + PG17.12 harness executing every M24
PARTIAL/NOT-RUN entry that is executable pre-3c on the migrated
schema (0033/0034), plus the coordinator fold no-conflation check.
Spec-API serving surface (frozen cursor/keyset/IDF code over
`match_eligible_job` + migrated epoch registry) stands in for the
serving stack; integrated re-proof remains Gate 3c/5 and F
activation re-proof (QF-11(b)).

Run: `~/workspace/jobindex-q22/venv/bin/python run_full.py [--engine 16|17]`

Outputs: `results_pg16.json` / `results_pg17.json`; report:
`M24_3B_FULL_MATRIX.md`.
