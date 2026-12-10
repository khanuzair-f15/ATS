# W5 — Dictionary Preparation (Licence Artefacts, Provenance Schema Draft, Curation Plan)

**Track:** C — Resume Matching Architecture & Implementation
**Prompt:** JI-PROMPT-2026-12-08-05 (final approval 2026-12-08 01:07 IST)
**Workstream:** W5 (schema-free Gate-1-input workstream; runs during Gate 0)
**Date:** 2026-12-08 (IST)
**Status:** DRAFTS ONLY — Gate 1 freeze candidates. No dictionary data was downloaded,
no code was written in the repository, no branch was created, and no DDL was executed.

## What this workstream produced

| File | Contents |
|---|---|
| `LICENCE_ARTEFACTS.md` | Gate-1-ready drafts: NOTICE / THIRD-PARTY-NOTICES text, README credits block, product credits-page placement specification, release-notes change-indication template, download provenance record template, and the M4 / §6(a)–(e) compliance checklist |
| `SCHEMA_DRAFT.md` | DDL text draft (not executed) for the dictionary registry, dictionary entries, weights epochs + weights, upstream mapping (provenance + segregation), aliases/surface forms, label history; indexes, immutability enforcement, RLS/grants posture, segregation verification queries, and M18 storage-sizing inputs |
| `CURATION_PLAN.md` | Wave definitions (R2), alias curation method with ambiguity stoplists and extractor handoffs, curation QA with the V1 feedback loop (M26-safe), segregation handling specification, dict_version bump / M19 convergence cost model, and the effort estimation method (all figures labelled estimated) |
| `MANIFEST.sha256` | SHA-256 of the files above |

## Authority and inputs

- Amended prompt: `files/jobindex-resume-matching-implementation-review-2026-12-08.md`
  — §2.4 (licence verification), M4 (dictionary), M16/M22 (weights epochs, coordinated
  in the schema draft), M18 (storage), M19/M25 (convergence), M26 (validation integrity),
  R2 (curation waves), §6 D-3 + licence acceptance items (a)–(e).
- Official licence pages re-fetched as text on 2026-12-08 to confirm attribution wording
  (URLs cited in §2.4 only):
  - ESCO Skills & Competences copyright notice — `esco.ec.europa.eu/en/copyright-notice-esco-skills-competences`
  - O*NET Database Content License — `onetcenter.org/license_db.html` (31.0)
- Skills consulted: @supabase_postgres_best_practices (query-index-types,
  schema-constraints, security-rls-basics references read; applied to the schema draft).

## Licence confirmation results (2026-12-08 re-fetch)

Evidence reporting, not legal advice (per §2.4).

- **ESCO page confirms:** EU-owned Europa content is licensed CC BY 4.0 unless otherwise
  indicated; the ESCO Transversal skills hierarchy is based in part on Bertelsmann
  Stiftung Kompetenz- und Berufekarten licensed **CC BY-SA 4.0** (the share-alike
  carve-out D-3(c) excludes); the ESCO skill hierarchy is partially based on O*NET and
  the Canadian Skills and Knowledge Checklist (ESCO's own attribution chain — see
  LICENCE_ARTEFACTS.md §1.4 transparency note).
- **ESCO page does not itself carry** the service acknowledgement line
  "This service uses the ESCO classification of the European Commission." That line
  rests on the §2.4 verification (official Handbook content as surfaced in search plus
  uniform reuser corroboration, anchored by the directly read copyright notice and
  Commission Decision 2011/833/EU). The verification limit recorded in §2.4 stands;
  the draft artefacts include the line because D-3/§6(a) accepted the §2.4 attribution
  texts.
- **O*NET page confirms (31.0):** CC BY 4.0 for the Database; modified-use attribution
  verbatim structure including the USDOL/ETA non-endorsement sentence; trademark
  adjective-only rule; licence scope limited to downloadable files on the O*NET
  Database / Database Releases Archive / Spanish Language Resources pages (Career
  Exploration Tools and other website content are under separate licences — seed must
  come from downloadable database files, never OnLine scraping); developer registration
  is optional ("asked to complete an optional registration form" — D-3(e) skip stands);
  version number must appear in attribution.
- **O*NET recommendation noted:** for modified information, O*NET recommends providing
  a download link to a file listing all changes (or contact details). The draft
  artefacts satisfy this with the mapping-table provenance summary + per-dict_version
  release notes linked from the credits page (LICENCE_ARTEFACTS.md §3).

## Boundaries honoured

- No dictionary download (Gate 2, after Gate 1 freeze).
- No repository code, no branch/worktree, no git or package commands in the repo.
- DDL is text for Gate 1 review only; migration numbering remains subject to the M14
  central reservation record (no revision number is claimed here).
- Every numeric claim is labelled measured / estimated / not measured. ESCO's 13,939
  skill count is from the approved prompt (§2.1/R2); all wave sizes and effort figures
  in these drafts are **estimated** with their basis stated, to be replaced by counts
  measured at Gate 2 download and a timed curation pilot.

## Open items handed to Gate 1

Listed in full at the end of each artefact file. Headlines: credits placement beyond
the §6(a) minimum; JobIndex-coined cross-domain skill policy for the transversal
soft-skill gap; licence-text archiving (link vs repo snapshot); O*NET changes-list
link target; normalization spec freeze with the extractor workstream; weights
smoothing formula + zero-df weight (M16 freeze); repo-canonical vs DB-canonical
dictionary source; wave-1 frequency-inclusion threshold (depends on the W2 labelled
set); dict_version bump cadence after launch.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/evidence/w5-dictionary-prep`: W5 — Dictionary Preparation (Licence Artefacts, Provenance Schema Draft, Curation Plan).

### Files contained in this directory

- `CURATION_PLAN.md`
- `LICENCE_ARTEFACTS.md`
- `MANIFEST.sha256`
- `README.md`
- `SCHEMA_DRAFT.md`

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
