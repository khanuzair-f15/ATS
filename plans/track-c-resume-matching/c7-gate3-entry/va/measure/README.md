# VA measurement

`load_and_measure_va.py` + `run_va.sh` (disposable clusters
55491 PG16.16 / 55492 PG17.12, loopback only; hosted not measured).
Three DBs per engine: `va_full` (S11 + VA delta), `va_old` (S11 only,
A/B), `va_base`. Outputs `va_results_pg16.json` / `va_results_pg17.json`,
summarized in `VA_MEASUREMENT_REPORT.md`; `E_HANDOFF_FINAL.md` is the
final M18 eight-field handoff for Track E (patch-ready).
`va_schema_delta_DEBUG_LOCAL.sql` is a labelled harness-debug fallback
only — reported results used the real `../schema/va_schema_delta.sql`
(SHA-256 recorded in the results JSON).

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/va/measure`: VA measurement.

### Files contained in this directory

- `E_HANDOFF_FINAL.md`
- `README.md`
- `VA_MEASUREMENT_REPORT.md`
- `load_and_measure_va.py`
- `run_va.sh`
- `va_results_pg16.json`
- `va_results_pg17.json`
- `va_schema_delta_DEBUG_LOCAL.sql`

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
