# Gate 3a authoring — R-a/R-b migrations + verification

Central migration reservation granted 2026-12-10. This directory
holds the Gate 3a authoring evidence for Track C's two reserved
revisions:

- `0033_c_skill_dictionary` (R-a, dictionary side) —
  `migrations/versions/0033_c_skill_dictionary.py`
- `0034_c_skill_evidence` (R-b, evidence side) —
  `migrations/versions/0034_c_skill_evidence.py`

Provisional numbering: the central registry assigns permanent
numbers at landing (renumber + rebase onto the actual integrated
head, then re-run lineage verification). Landing order:
E 0025 -> B 0026..0032 -> F renumbered chain -> C R-a/R-b ->
D coverage. Explicit-revision lineage only; the retired `0018`
terminal stays in the raw graph and is never applied.

## Contents

- `run_chain.py` — assembles the integrated chain in scratch
  (copies only; B 0026 and F mf2 relinked in copy) and verifies
  explicit-revision upgrade 0001 -> 0034, R-b/R-a downgrade,
  re-upgrade, on disposable PG16+PG17.
- `chain_results_pg16.json` / `chain_results_pg17.json`
- `run_reproof.py` — Gate 3b re-proof of R1/R2 duties, DEP-E-I7
  seam and M24 subset on the migrated schema.
- `reproof_results_pg16.json` / `reproof_results_pg17.json`
- `run_storage.py` — M18 storage re-measure on the migrated
  schema (fixed/marginal/displacement, both densities).
- `storage_results_pg16.json` / `storage_results_pg17.json`,
  `STORAGE_REMEASURE.md`
- `GATE3A_AUTHORING_REPORT.md` — consolidated verdicts.
- `REGISTER_DELTA.md` — patch-ready cross-track register updates.

All verification is disposable-cluster only. No hosted execution,
no ingestion integration (Gate 3c), dictionary DO NOT ACTIVATE.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/gate3a-authoring`: Gate 3a authoring — R-a/R-b migrations + verification.

### Files contained in this directory

- `GATE3A_AUTHORING_REPORT.md`
- `README.md`
- `REGISTER_DELTA.md`
- `STORAGE_REMEASURE.md`
- `chain_results_pg16.json`
- `chain_results_pg17.json`
- `reproof_results_pg16.json`
- `reproof_results_pg17.json`
- `run_chain.py`
- `run_reproof.py`
- `run_storage.py`
- `storage_results_pg16.json`
- `storage_results_pg17.json`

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
