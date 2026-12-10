# gate3a-duties — Gate 3a/3c duties and worker contract

Contents:
- `GATE3C_WORKER_CONTRACT.md` — the Gate 3c worker contract: Track B's
  sizing logic inherited clause by clause (DEP-C-32), Track C's worker
  clauses (lock order, epoch CAS, adaptive sizing, codec recompute,
  fencing, stale-mark discipline), the retained oversized-pool liveness
  limitation, the fixed-500 re-open condition, verification duties, and
  open items.

Document only. No code, no migration, no activation. Dictionary v1
canonical, DO NOT ACTIVATE; v2 candidate unapproved. Hosted not measured;
integrated (Step 6 / Gate 5) verification retained as final authority.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/gate3a-duties`: gate3a-duties — Gate 3a/3c duties and worker contract.

### Files contained in this directory

- `GATE3A_SCHEMA_DUTIES.md`
- `GATE3C_WORKER_CONTRACT.md`
- `README.md`
- `REGISTER_DELTA.md`
- `duties_schema.sql`
- `results_pg16.json`
- `results_pg17.json`
- `run_duties.py`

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
