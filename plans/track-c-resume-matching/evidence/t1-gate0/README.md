# T1 — Gate 0 Verification (Track C, JI-PROMPT-2026-12-08-05)

Workstream T1 evidence for Gate 0 of JI-PROMPT-2026-12-08-05 (Resume
Matching Architecture & Implementation), finally approved by Uzair
2026-12-08 01:07 IST. Amended prompt doc:
`~/workspace/goals/jobindex-q22-q23-cloud-experiments/files/jobindex-resume-matching-implementation-review-2026-12-08.md`
(306 lines, SHA-256 `f1bf428da2bb801b41f5dd5826c430c2e511864217a656d073b8574642f08db4`
— measured 2026-12-07T19:47Z). M1–M26 binding; §7 Gate 0 governs.

## Purpose

Spot re-verify the post-operator baseline read-only, establish S1
workflow-run status for the pin candidate `e17b5633…`, prove RM-19
green at the pin by byte-identity (no repo code executed), carry
hosted state from existing evidence, and return a Gate 0 verdict
(PASS only if S1 PG16+PG17 green at `e17b5633…` + RM-19 identity proof
+ pin recordable).

## Method

- GitHub connector read tools only (`list_commits`, `list_pull_requests`,
  `get_file_contents` via `call-read-tool`), per
  `/opt/hatch/connectors/github/CONNECTOR.md` and the push-verification
  amendment. Repository `khanuzair-f15/ATS`.
- No git/package commands in the local repo, no checkout, no code
  execution/import/test, no pushes, no CI dispatch, no branch creation,
  no hosted/Supabase/Vercel access or mutation.
- Blob identity compared by Git blob SHA only, never decoded text.
- Prior measured evidence cited as text/JSON: Track A operator
  verification, preservation verification, `preservation_result.json`,
  and the -06 Track E RM-19 verdict.
- Every claim labelled measured / estimated / not measured, with
  environment (GitHub read-back vs cited disposable evidence).

## Verdict

**PARTIAL** — spot-check PASS (no drift), RM-19 identity proof PASS,
S1 NOT_DISPATCHED (no green run measured; connector exposes no
Actions-runs read route — see GATE0_VERDICT.md §2). Single remaining
action: Uzair dispatches fresh S1 at `e17b5633…`; Gate 0 passes when
both PG16/PG17 legs are measured fully green at that SHA and the pin
is recorded. Dispatch pack in GATE0_VERDICT.md §5.

## Contents

- `GATE0_VERDICT.md` — spot-check table, S1 status, RM-19 identity
  proof, hosted-state carry, verdict, dispatch pack.
- `raw/` — raw connector outputs (numbered JSON/text) + extracted S1
  workflow content + connector tool catalog.
- `MANIFEST.sha256` — SHA-256 of every file in this directory tree
  except the manifest itself.

Executed 2026-12-07T19:47Z (2026-12-08 01:17 IST) by workstream T1.
Coordinator owns shared files (checkpoint, register, pin record);
this directory is evidence only.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/evidence/t1-gate0`: T1 — Gate 0 Verification (Track C, JI-PROMPT-2026-12-08-05).

### Files contained in this directory

- `GATE0_PASS_RECORD.md`
- `GATE0_VERDICT.md`
- `MANIFEST.sha256`
- `README.md`

### Subdirectories and their responsibilities

- `raw/` — see its README.md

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
