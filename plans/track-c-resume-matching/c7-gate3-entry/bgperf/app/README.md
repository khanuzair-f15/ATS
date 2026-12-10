# Track C app-side measurement consolidation (M20)

Local/disposable only. Re-measures and extends the S11 app-side figures
(`../../s11/measure/app_results.json`) with the real loader
(`src/jobindex/skills/artifacts/loader.py`) at HEAD 49d9674.

- `app_measure.py` — harness: bundle build (same construction as S11),
  6 fresh cold subprocesses per format (raw JSON, gz), stage/RSS
  decomposition, picker linear-vs-trigram benches, VA codec bench,
  compact-bundle sizing estimates.
- `results.json` — full machine-readable results (all runs).
- `APP_SIDE_MEASUREMENTS.md` — consolidated M20 report; supersedes S11
  app-side figures where stated.

Run: `python3 app_measure.py results.json` (writes bundle to
`/tmp/trackc_app_bundle*`). Hosted / Vercel serverless behaviour is NOT
measured here.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/bgperf/app`: Track C app-side measurement consolidation (M20).

### Files contained in this directory

- `APP_SIDE_MEASUREMENTS.md`
- `README.md`
- `app_measure.py`
- `results.json`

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
