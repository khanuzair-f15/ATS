# C7 Gate 3 entry (JI-PROMPT-2026-12-08-05/-07; Uzair directive 2026-12-09 §6)

DEP-C-32 locally supported → C7 entry execution. Contents:
- `depc32-final/` — DEP-C-32 disposition record, S_skill derivation from the
  approved reserve, finalized tiered-H numerics, stability/convergence re-run.
- `gate3a-s1/` — Gate 3a S1 disposable-PG16/PG17 storage measurement of the
  C5 schema design + M24 pre-reservation subset results.
- `migration-reservation/` — central migration-reservation coordination
  package (no migration authored; allocation is centrally coordinated).
- `s11/` — S11 artefact-residency follow-on to the Gate 3a S1 STOP-AND-REPORT:
  `design/` (residency design + spec schema, 2-epoch retention, STOP-1/2/3
  rulings), `measure/` (PG16/17 measurement: fixed 0.625 MiB PASS, marginal
  density-conditional, displacement PASS all; priced VA/VD/VB package, nothing
  adopted; E handoff draft), `m24/` (M24 extension proofs 15/15 both engines),
  `REGISTER_DELTA.md` (patch-ready register rows). Implementation:
  `src/jobindex/skills/artifacts/`; tests: `tests/skills/artifacts/`,
  `tests/skills/s11_m24/`. Checkpoint §16 records the verdicts.
- `C7_PRESERVATION_MANIFEST.json` — C7 milestone manifest (SHA-256 `475241e7…`).
- `C7_S11_CONSOLIDATED_PRESERVATION_MANIFEST.json` — consolidated manifest for
  the single preservation push carrying C7 + S11 + checkpoint §14+§15+§16 to
  new branch `track-c/c7-gate3-entry` from remote
  `track-c/depc33-recheck@307aba081cb1f8ac6abb4383af87c496d1cd83f4`
  (supersedes the C7 manifest's checkpoint entry only).

Labels throughout: B reserve **locally supported** (disposable PG16/17,
synthetic boards); S11 storage **measured** on disposable PG16.16+PG17.12
(marginal PASS is density-conditional — Gate 5 realized measurement final;
VA adoption is a separate Uzair decision if realized density > 6.18);
integrated (Step 6) and hosted verification **retained / not measured**.
Dictionary v1 canonical, DO NOT ACTIVATE; v2 unapproved.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry`: C7 Gate 3 entry (JI-PROMPT-2026-12-08-05/-07; Uzair directive 2026-12-09 §6).

### Files contained in this directory

- `C7_PRESERVATION_MANIFEST.json`
- `C7_S11_CONSOLIDATED_PRESERVATION_MANIFEST.json`
- `C7_S11_PUSH_RECORD.md`
- `README.md`

### Subdirectories and their responsibilities

- `bgperf/` — see its README.md
- `depc32-final/` — see its README.md
- `gate3a-authoring/` — see its README.md
- `gate3a-duties/` — see its README.md
- `gate3a-s1/` — see its README.md
- `m24-3b/` — see its README.md
- `migration-reservation/` — see its README.md
- `presprep/` — see its README.md
- `s11/` — see its README.md
- `seam-e-i7/` — see its README.md
- `va/` — see its README.md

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
- 2026-12-10: final-completion reconciliation (checkpoint §34) —
  `DECISIONS_PACKET.md` added (Uzair/coordinator decisions D-1…D-6);
  B pin updated V3.1→V3.2 in `gate3a-duties/GATE3C_WORKER_CONTRACT.md`
  (§2A byte-identical, remotely verified @ `d659d051`).
