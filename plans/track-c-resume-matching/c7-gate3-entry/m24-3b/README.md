# M24 Gate 3b extension Part 2 (S11+VA)

Disposable-only extension of the M24 41-ID matrix
(`../../gate3-prep/M24_TEST_PLAN.md`) onto the S11+VA design
(`../s11/design/s11_schema.sql` + `../va/schema/va_schema_delta.sql`).

- `M24_3B_EXTENSION.md` — report: new-case results, 41-ID mapping
  (PASS 17 · PASS-PRIOR 2 · PARTIAL 12 · NOT-RUN 10), findings
  F-3B-1…6.
- `run_3b.py` — harness: fresh loopback clusters PG16.16 (55511) /
  PG17.12 (55512), pre-VA seed → VA apply (backfill verified) →
  deterministic two-connection interleavings against a reference
  recompute implementing the frozen M17 contract. 85/85 checks PASS
  both engines.
- `results_pg16.json`, `results_pg17.json` — per-check verdicts.

Run: `~/workspace/jobindex-q22/venv/bin/python run_3b.py`
Scratch: `~/workspace/jobindex-q22/m24-3b-scratch/` (clusters stopped
after). Hosted not measured; v2 fixture unapproved, test-only. No
push from this workstream; preservation rides the coordinator's
consolidated batch.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/m24-3b`: M24 Gate 3b extension Part 2 (S11+VA).

### Files contained in this directory

- `M24_3B_EXTENSION.md`
- `README.md`
- `results_pg16.json`
- `results_pg17.json`
- `run_3b.py`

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
