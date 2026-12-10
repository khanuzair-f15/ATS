# Gate 3a S1 measurement (disposable PG16 + PG17)

Builds the C5 schema design (spec DDL, not a migration) on fresh disposable
clusters, loads dictionary v1 (canonical artefact `3b9f3598…`), measures
fixed/marginal storage vs the strict 8 MiB / 200 B-per-job ceilings, and runs
the pre-reservation M24 subset. Scripts: `build_schema.sql`, `load_and_measure.py`,
`m24_subset.sql`. Results: `S1_MEASUREMENT_REPORT.md` + `results_pg16.json` /
`results_pg17.json`. Disposable only; hosted not measured.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/gate3a-s1`: Gate 3a S1 measurement (disposable PG16 + PG17).

### Files contained in this directory

- `README.md`
- `S1_MEASUREMENT_REPORT.md`
- `build_schema.sql`
- `load_and_measure.py`
- `m24_subset.sql`
- `results_pg16.json`
- `results_pg17.json`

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
