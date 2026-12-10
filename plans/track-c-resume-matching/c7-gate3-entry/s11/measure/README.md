# S11 artefact-residency measurement (disposable PG16 + PG17 + app-side)

Measures the S11 residency split on fresh disposable clusters: PG holds
the dictionary-version registry, the weights-epoch registry (weights
artefact SHA pins; weights rows artefact-resident), the skill approval
record (+`recorded_seq`, F-C7-1 fix), publication fold reuse,
occurrence/job evidence columns, extraction state and the activation
guard over manifest-pinned counts; skills/aliases/mappings/weights live
in the signed build artefact (`dictionary_v1.json` `3b9f3598…`).

Schema under measurement: workstream A's `../design/s11_schema.sql`
(@811a4d9, spec build, not a migration). Scripts:
`base_schema.sql` (pre-C5 stubs for marginal deltas),
`load_and_measure_s11.py`, `app_side_measure.py`,
`weights_artifact.py` (shared deterministic synthetic weights artefact),
`run_all.sh` (recreates `s11_full`/`s11_base` on ports 55491/55492,
loopback only). Results: `S11_MEASUREMENT_REPORT.md`,
`results_pg16.json`, `results_pg17.json`, `app_results.json`,
`MARGINAL_REDUCTION_PACKAGE.md` (W1-density decision package),
`E_HANDOFF_DRAFT.md` (M18 eight-field handoff for E G5).
Disposable only; hosted not measured.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/s11/measure`: S11 artefact-residency measurement (disposable PG16 + PG17 + app-side).

### Files contained in this directory

- `E_HANDOFF_DRAFT.md`
- `MARGINAL_REDUCTION_PACKAGE.md`
- `README.md`
- `S11_MEASUREMENT_REPORT.md`
- `app_results.json`
- `app_side_measure.py`
- `base_schema.sql`
- `load_and_measure_s11.py`
- `results_pg16.json`
- `results_pg17.json`
- `run_all.sh`
- `weights_artifact.py`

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
