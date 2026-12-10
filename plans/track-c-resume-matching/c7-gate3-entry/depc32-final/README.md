# DEP-C-32 finalization — S_skill derivation + tiered-H numerics

`h_finalization_model.py` → `h_finalization_results.json` (stdlib,
reproducible). Derivation and verdicts: `DEPC32_DISPOSITION_AND_H_FINALIZATION.md`.
Register/checkpoint delta: `REGISTER_DELTA.md`.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/depc32-final`: DEP-C-32 finalization — S_skill derivation + tiered-H numerics.

### Files contained in this directory

- `DEPC32_DISPOSITION_AND_H_FINALIZATION.md`
- `README.md`
- `REGISTER_DELTA.md`
- `h_finalization_model.py`
- `h_finalization_results.json`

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
