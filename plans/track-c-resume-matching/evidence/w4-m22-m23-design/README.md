# W4 — M22 weight-epoch design + M23 permission matrix (Gate-1 inputs)

**Track:** C — Resume Matching (JI-PROMPT-2026-12-08-05, final approval
2026-12-08 01:07 IST). **Workstream:** W4 (M22 + M23 design inputs).
**Gate context:** Gate 0 in progress (S1 dispatch outstanding); this
workstream is schema-free Gate-1-input work explicitly permitted in
parallel. Documentation/design only: no code, no branch, no live
requests, no repo scripts executed.

## Contents

| File | What it is |
|---|---|
| `M22_EPOCH_DESIGN.md` | Revocation-safe weight-epoch invalidation design: lifecycle/triggers, fingerprint + computation, unsafe definition/detection, servable-retention bounds, cursor restart contract, dict/provenance/`kid` interactions, audit storage, E1–E11 concurrency + D1–D4 differential test design with Gate 3b/5 pass criteria |
| `M23_PERMISSION_MATRIX.md` | Per-source-class collect/derive/retain/publish-use matrix (10 row-units × 4 columns) with evidence citations + owners, withdrawal rules (purge vs quarantine), coverage-labelling states (M19 × permission basis → job-level), Track F decision questions QF-01…QF-14, fail-closed defaults, proposed register updates |
| `MANIFEST.sha256` | SHA-256 of the three Markdown files in this folder (verify: `sha256sum -c MANIFEST.sha256` from this directory) |

## Headlines for the coordinator

**M22.** Core distinction: *superseded-safe* (old weights computed only
over still-eligible evidence; live sessions finish) vs *unsafe* (weights
influenced by now-restricted evidence; zero servable window, cursors
restart). Revocation transactions suspect-mark epochs in the same
transaction as the approval write; recomputation clears suspect only on
`df`/`N` identity, otherwise the epoch goes audit-only and weights rows
are purged. Ordinary corpus churn refreshes epochs for new sessions but
never restarts live ones. Restart contract: HTTP 400, fixed body
`{"error": {"code": ..., "message": ..., "restart": true}}`, no partial
data, no epoch numbers leaked. Proposed Gate-1 freezes: 24 h
live-session window, current+4 servable epochs, dict current+1, page-1
503 during suspect recomputation, `kid` bundle window 24 h. Tests:
E1–E11 concurrency scenarios + D1–D4 differential leakage oracles
(byte-identical responses + weights tables, current and historical
epochs; pre-revocation cursor replay ⇒ restart), green on PG16+PG17 at
Gate 3b before ingestion integration (M24), repeated integrated at
Gate 5.

**M23.** 40 cells: **0 permitted, 19 not permitted, 21 uncertain
(fail-closed)**. Publish/use is `not permitted` everywhere today (zero
approvals). No derive/retain cell has Track F evidence yet; listing ATS
is closest (Greenhouse packs prepared). Zoho/UltiPro/Paycom and Comeet
are `not permitted` by policy/access, not merely uncertain. Gate 3 may
rely on retained evidence only for classes Track F acknowledges via
QF-01…QF-14; everything else stays `restricted_no_retain` with honest
`permission_blocked` coverage labels. Withdrawal defaults: publish/use
revocation ⇒ quarantine-to-ineligible; derive/retain withdrawal ⇒
purge (token loss and job-board withdrawal default to purge).

## Register updates

Proposed register row text (DEP-C-22/17/21 refinements; new DEP-C-26…29,
DEP-F-04) is in `M23_PERMISSION_MATRIX.md` §6 for coordinator
integration. This workstream did not edit the register.

## Evidence labels

Design proposals are labelled proposed/estimated where numeric; nothing
in this folder is a measured result. Platform/approval facts are
confirmed from the cited reviews and investigation §1. Hosted
performance, recomputation latency, and per-epoch storage are **not
measured** (Gate 5 measures them).

## Sources

- `~/workspace/goals/jobindex-q22-q23-cloud-experiments/files/jobindex-resume-matching-implementation-review-2026-12-08.md` (M2, M16, M17, M19, M22, M23)
- `~/workspace/goals/jobindex-q22-q23-cloud-experiments/files/jobindex-deployment-readiness-review-2026-12-08.md` (§3 item 4, §6 item 4, amendments)
- `~/workspace/your_files/jobindex-q22/JI_INVESTIGATION_REPORTS_2026-12-07.md` §1
- `~/workspace/goals/jobindex-q22-q23-cloud-experiments/files/jobindex-cross-track-dependency-register-2026-12-08.md` (DEP-C-17/21/22)
- PostgreSQL references (text only): `lock-short-transactions`, `lock-deadlock-prevention`, `security-rls-basics`
- Skills read: @ponytail, @karpathy-guidelines, @supabase, @supabase_postgres_best_practices (all available; applied as design discipline, scope unchanged)

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/evidence/w4-m22-m23-design`: W4 — M22 weight-epoch design + M23 permission matrix (Gate-1 inputs).

### Files contained in this directory

- `M22_EPOCH_DESIGN.md`
- `M23_PERMISSION_MATRIX.md`
- `MANIFEST.sha256`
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
