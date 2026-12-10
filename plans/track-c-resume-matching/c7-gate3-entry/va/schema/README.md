# VA schema delta

`va_schema_delta.sql` — spec build only (not a migration), applies
after `../../s11/design/s11_schema.sql`. Adds
`job_occurrence.skill_ids_enc bytea`, backfills via strict
`skill_ids_enc_encode`, drops the occ `int[]` column + old registry
trigger + shape CHECKs, adds bytea shape CHECKs (NULL-vs-empty C5
semantics preserved; `permission_blocked` still requires enc NULL),
strict `skill_ids_enc_decode`, bytea-aware registry-window trigger,
and recompute view `job_occurrence_decoded_skill_ids`. The reserved
migration must batch the backfill and verify `decode(encode(x)) = x`
per row before dropping the source column.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/va/schema`: VA schema delta.

### Files contained in this directory

- `README.md`
- `va_schema_delta.sql`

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
