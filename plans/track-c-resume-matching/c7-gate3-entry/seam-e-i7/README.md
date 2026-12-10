# seam-e-i7 — DEP-E-I7 canonical-change seam verification

Verifies that C's Gate 3a stale-mark design composes with E's E-R01 seam constraint (`ck_job_skill_eligible_implies_canonical_open`): canonical transitions must clear skill eligibility in the same row write (or an earlier statement of the same persist transaction), via the C-owned in-transaction seam trigger.

- `seam_schema_delta.sql` — spec-schema delta (seam trigger + recompute eligibility clamp); absorbed into the reserved Gate 3a migration. Not a migration.
- `run_seam.py` — disposable PG16/PG17 harness (X1–X14); `results_pg16.json` / `results_pg17.json`.
- `SEAM_E_I7_VERIFICATION.md` — verdicts, ordering/ownership, negative control, Gate 3c requirements.
- `REGISTER_DELTA.md` — patch-ready DEP-E-I7 register text for the coordinator.

Checkpoint: §21. Labels: disposable measured; hosted not measured; integrated re-proof retained.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/seam-e-i7`: seam-e-i7 — DEP-E-I7 canonical-change seam verification.

### Files contained in this directory

- `README.md`
- `REGISTER_DELTA.md`
- `SEAM_E_I7_VERIFICATION.md`
- `results_pg16.json`
- `results_pg17.json`
- `run_seam.py`
- `seam_schema_delta.sql`

### Subdirectories and their responsibilities

- (none)

### Interfaces

Documents and evidence consumed by the Track C coordinator and Gate 6 integration; no runtime interface.

### Configuration

No configuration; contents are records. Reproduction commands, where applicable, are in the individual reports/scripts.

### Operation

Read-only records. Scripts in this tree, where present, run only against disposable local databases (loopback).

### Testing

Evidence is verified by re-running the recorded harness/script against a disposable database and comparing the recorded result files; see the folder's reports.

### Dependencies

Depends on the Track C code at the recorded commit and, for measurement folders, disposable PostgreSQL 16/17 clusters.

### Known limitations

- Contents reflect the Track C baseline at commit `69585f4`
  (2026-12-10); sibling workstream changes land through Gate 6
  integration and are not reflected here until merged.
- Hosted/production behaviour is not measured by anything in this
  directory; all database evidence is local/disposable.

### Change history

- 2026-12-10: directory record added by Track C Workstream F README
  audit (baseline `69585f4`); pre-existing content above is
  unchanged.
