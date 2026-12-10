# VA — occurrence delta-varint encoding (approved 2026-12-09 19:20 IST)

Replaces `job_occurrence.skill_ids integer[]` with a delta-varint
`bytea` (sorted IDs, LEB128 deltas). Job `int[]` + GIN untouched;
matching path unchanged. Contents: `schema/` (spec delta SQL applied
after `../s11/design/s11_schema.sql`), `measure/` (PG16/PG17
measurement harness, results, `VA_MEASUREMENT_REPORT.md`,
`E_HANDOFF_FINAL.md`). Python codec:
`src/jobindex/skills/occurrence_codec.py`. Disposable-only; no
migration authored (central reservation pending); dictionary DO NOT
ACTIVATE; v2 candidate unapproved. VA rides the next consolidated
preservation batch (the C7+S11 manifest `965bef70…` is unchanged).

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/va`: VA — occurrence delta-varint encoding (approved 2026-12-09 19:20 IST).

### Files contained in this directory

- `README.md`

### Subdirectories and their responsibilities

- `measure/` — see its README.md
- `schema/` — see its README.md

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
