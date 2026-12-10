# raw

Copied Gate 0/1 evidence artefacts (see ../../README.md and the parent workstream README). Read-only; originals + MANIFEST.sha256 in goal hidden_files track-c-gate0-gate1inputs-2026-12-08/.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/evidence/t1-gate0/raw`: raw.

### Files contained in this directory

- `01_list_commits_final_backend_integration.json`
- `02_list_commits_main.json`
- `03_list_pull_requests_open.json`
- `04_get_s1_workflow_e17b5633.json`
- `04_s1_workflow_content_e17b5633.yml`
- `05_get_ingestion_e715be2.json`
- `06_get_ingestion_e17b5633.json`
- `07_get_rm19test_e715be2.json`
- `08_get_rm19test_e17b5633.json`
- `09_list_commits_at_e17b5633_full.json`
- `10_connector_tool_catalog.txt`
- `README.md`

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
