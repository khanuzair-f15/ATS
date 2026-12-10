# DEP-C-33 stability re-check (Track C, C7)

Re-runs λ < S_skill(1−f) against Track B Gate 4 measured freshness mechanics
(contract v1) and proposes the tiered freshness horizon H for the freeze slot.

- `STABILITY_RECHECK.md` — definitions, verdict per regime, H proposal, D-2 conclusion.
- `stability_model.py` / `stability_results.json` — reproducible model (stdlib; run `python3 stability_model.py`).
- `REGISTER_DELTA.md` — patch-ready register/checkpoint deltas for the parent single-writer.

Labels: B mechanics measured (disposable PG16); change rates assumed; S_skill
simulation/estimated pending DEP-C-32. No hosted behaviour claimed.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/gate3-prep/depc33`: DEP-C-33 stability re-check (Track C, C7).

### Files contained in this directory

- `README.md`
- `REGISTER_DELTA.md`
- `STABILITY_RECHECK.md`
- `stability_model.py`
- `stability_results.json`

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
