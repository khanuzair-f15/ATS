# Gate 3 preparation (Track C, JI-PROMPT-2026-12-08-05)

Gate 3-entry preparation artefacts, created 2026-12-08 after DEP-C-30
release (B Gate 1B approved). No migration authoring, no persistent
schema implementation, no push — preparation only.

- `M24_TEST_PLAN.md` — schema/provenance/concurrency test inventory
  (M17/M22/M24) for disposable PG16+PG17, run at Gate 3 entry (3a/3b)
  and repeated integrated at Gate 5.
- `GATE3_ENTRY_CHECKLIST.md` — prerequisite tracker, migration
  reservation request draft, B/F dependency owners, D-2 + M18 recap.

Gate 3 prerequisites (tracker in the checklist): DEP-C-30 ✓ released;
DEP-C-32, DEP-C-33, M24 matrix, migration reservation pending.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/gate3-prep`: Gate 3 preparation (Track C, JI-PROMPT-2026-12-08-05).

### Files contained in this directory

- `ARTIFACT_PRESERVATION_PACKAGE.md`
- `GATE3_ENTRY_CHECKLIST.md`
- `M24_TEST_PLAN.md`
- `README.md`

### Subdirectories and their responsibilities

- `c1-determinism/` — see its README.md
- `depc33/` — see its README.md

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
