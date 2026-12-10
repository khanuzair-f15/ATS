# seam-e-i7 — DEP-E-I7 canonical-change seam verification

Verifies that C's Gate 3a stale-mark design composes with E's E-R01 seam constraint (`ck_job_skill_eligible_implies_canonical_open`): canonical transitions must clear skill eligibility in the same row write (or an earlier statement of the same persist transaction), via the C-owned in-transaction seam trigger.

- `seam_schema_delta.sql` — spec-schema delta (seam trigger + recompute eligibility clamp); absorbed into the reserved Gate 3a migration. Not a migration.
- `run_seam.py` — disposable PG16/PG17 harness (X1–X14); `results_pg16.json` / `results_pg17.json`.
- `SEAM_E_I7_VERIFICATION.md` — verdicts, ordering/ownership, negative control, Gate 3c requirements.
- `REGISTER_DELTA.md` — patch-ready DEP-E-I7 register text for the coordinator.

Checkpoint: §21. Labels: disposable measured; hosted not measured; integrated re-proof retained.
