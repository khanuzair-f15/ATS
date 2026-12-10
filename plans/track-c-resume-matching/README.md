# Track C — Resume Matching (JI-PROMPT-2026-12-08-05)

Branch `track-c/resume-matching-05`, based on shared baseline pin `e17b5633cc5d720f7e91a4737274c40c62271520` (tree-equal local base; see checkpoint §38). Prompt and mandatory criteria M1–M26 live in the goal review document (`jobindex-resume-matching-implementation-review-2026-12-08.md`); this folder holds branch-resident Gate 1 architecture records.

- `GATE1_ARCHITECTURE_FREEZE.md` — Gate 1 freeze document (V1 thresholds + matching criteria ACCEPTED 2026-12-08; D-2 bands revised-proposed, Gate 3 blocked until Uzair accepts them).
- `D2_REVISED_DECISION_PACKAGE_2026-12-08.md` — revised D-2 decision package (corpus-shrink recomputation on Track E Phase 0 measured 0024 inputs; proposed ceilings Option A 7,900 / 8,400 / 7,300 / 11,200; awaiting Uzair's acceptance).
- `gate2-t3/` — Gate 2 T3 design docs + benchmark evidence (admission design, M21 re-measurement).
- `PRESERVATION_CHECKPOINT_2026-12-08.md` — milestone preservation/resume checkpoint (read first in a new session).
- `MILESTONE1_MANIFEST.txt` — milestone 1 push manifest (30 files, blob SHAs; remote commit 6675d29c…).
- `evidence/` — Gate 0/1 evidence copies (W1–W5, Gate 0 record) for repo-alone resume.
- `docs/` — governing documents (review doc, cross-track register snapshot, RM investigation excerpt).
- Evidence: `hidden_files/track-c-gate0-gate1inputs-2026-12-08/` in the goal workspace (Gate 0 pass record, W1–W5 workstream evidence).

Boundaries: disposable-environment implementation only; no frontend/resume parsing; no hosted changes; no pushes except Gate 6a-approved preservation; V1/V6 launch gates intact.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Track C (resume matching, JI-PROMPT-2026-12-08-05) branch-resident records: Gate 1 architecture freeze, decision packages, gate evidence, and preservation checkpoints for the skills/matching work. Prompt and mandatory criteria M1-M26 live in the goal review document under docs/.

### Files contained in this directory

- `CHECKPOINT_S13_MANIFEST.txt`
- `CHECKPOINT_S13_PUSH_RECORD.md`
- `D2_REVISED_DECISION_PACKAGE_2026-12-08.md`
- `DEPC33_PUSH_RECORD.md`
- `DEPC33_RECHECK_MANIFEST.txt`
- `GATE1_ARCHITECTURE_FREEZE.md`
- `MILESTONE1_MANIFEST.txt`
- `MILESTONE2_MANIFEST.txt`
- `PRESERVATION_CHECKPOINT_2026-12-08.md`
- `README.md`

### Subdirectories and their responsibilities

- `c7-gate3-entry/` — see its README.md
- `docs/` — see its README.md
- `evidence/` — see its README.md
- `gate2-t3/` — see its README.md
- `gate3-prep/` — see its README.md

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
