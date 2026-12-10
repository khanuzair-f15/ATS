# W2 — M26 Validation Integrity + V1 Labelled-Set Inventory

**Track:** C — Resume Matching (JI-PROMPT-2026-12-08-05, final approval 2026-12-08 01:07 IST)
**Workstream:** W2 of the Gate-0/Gate-1-input parallel workstreams
**Scope:** documentation + inventory only. No calibration, no labelling, no
harness code, no live requests, no repo code execution, no branch.

## Contents

| File | Content |
|---|---|
| `VALIDATION_DESIGN.md` | M26 validation-integrity design: cluster-aware split protocol with concrete near-duplicate method (normalization, word 5-gram shingles, exact Jaccard at inventory scale, MinHash/LSH scale path, thresholds 0.80/0.90/0.70 proposed), grouping audit, 60/40 stratified partition, leakage check (0 straddling groups), threshold-freeze procedure with proposed per-class floors, capped-pagination acceptance with Recall@K = \|∩\|/min(K,E) semantics and worked examples (E=0, E=3/K=20, E=5,854/K=500), reconciled Gate 4/5 criterion table (C1–C8), V1 harness specification (labelling schema, double-labelling/adjudication, per-class metrics, report format) |
| `INVENTORY.md` | Labelled-set inventory: S7 fixtures (151 Greenhouse postings etc. — synthetic text, 0 labellable), discovery samples (78 platforms, 444 files; 23-description prototype set, 2 full-length), Personio multilingual material (1 real German posting), failure-class mapping with measured probes, gap analysis, Gate 2 capture requirements R-G2-1…8, blockers B1–B4 |
| `MANIFEST.sha256` | SHA-256 of the files in this directory |

## Headline results

- **Split protocol:** split unit = connected component of (canonical cluster
  ∪ near-duplicate group); exact pairwise Jaccard grouping at V1 scale;
  leakage check must return 0 straddling groups with max cross-split
  similarity reported.
- **Threshold freeze:** Gate 1 proposes per-class precision/recall floors
  (overall P ≥ 0.85 / R ≥ 0.75 anchored on the investigation's V1);
  calibration blocked until Uzair's recorded acceptance; held-out touched
  only by the frozen harness; post-held-out changes force a fresh partition
  or a calibration-contaminated label.
- **Recall:** Recall@K = |TopK_capped ∩ TopK_uncapped| / min(K, E);
  E = 0 is no-match (excluded, counted); shape (a) requires exact
  capped-sequence equality with the first 5,000 uncapped results.
- **Inventory:** existing real-text material ≈ 23 descriptions (21 truncated)
  vs a ≥ 300-description V1 need; committed fixtures are synthetic-text and
  contribute 0 labellable postings. Gate 2 requires fresh full-text captures
  (R-G2-1…8), subject to blocker B1 (whether private raw captures survive
  and carry a labelling-retention basis).

## Inputs read

Amended prompt `jobindex-resume-matching-implementation-review-2026-12-08.md`
(M7, M16, M20, M26, R1, §2.1); `JI_INVESTIGATION_REPORTS_2026-12-07.md` §1;
WAVE1/WAVE2 reports, `FUTURE_VERIFICATION_PLAN.md`,
`PLATFORM_SKILL_AVAILABILITY_MATRIX.csv`, extraction experiment artefacts;
discovery evidence tree (78 platforms); S7 fixture tree + READMEs (plain-text
reads only).

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/evidence/w2-m26-validation`: W2 — M26 Validation Integrity + V1 Labelled-Set Inventory.

### Files contained in this directory

- `INVENTORY.md`
- `MANIFEST.sha256`
- `README.md`
- `VALIDATION_DESIGN.md`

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
