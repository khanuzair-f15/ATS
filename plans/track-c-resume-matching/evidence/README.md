# evidence

## Purpose and responsibilities

Gate 0/1 evidence copied into the repo 2026-12-08 for self-contained resume (originals in goal hidden_files `track-c-gate0-gate1inputs-2026-12-08/`; MANIFEST.sha256 files retained per workstream).

## Files contained in this directory

- `README.md` — this file.

## Subdirectories and their responsibilities

- `t1-gate0/` — Gate 0 PASS record + pin evidence (S1 47900828363, RM-19).
- `w1-m21-resource-bounds/` — M21 resource-bounds benchmark (RESULTS.md criteria; bench_results.json; explain/ plans; scripts/). Raw pgbench logs >500 KB (base_light/base_heavy/load_light/load2_light) omitted from the repo copy; summarized in interference.json/RESULTS.md; originals + MANIFEST.sha256 in goal hidden_files.
- `w2-m26-validation/` — V1 validation design + inventory.
- `w3-m25-convergence/` — convergence model.
- `w4-m22-m23-design/` — epoch design + M23 permission matrix (P2-updated §1.1a).
- `w5-dictionary-prep/` — dictionary schema/curation/licence drafts.

## How the components work

Evidence inputs to GATE1_ARCHITECTURE_FREEZE.md; statuses labelled measured/estimated/not measured inside each document. T3 Shape B mixed10/max200 overlap FAILs and the 200-skill performance case are outstanding production acceptance items, not passes; verified prototype implementation (milestone 1) is distinguished from production acceptance throughout.

## Dependencies and interfaces

Consumed by the freeze, D-2 package, and preservation checkpoint in the parent folder.

## Configuration

None.

## Usage, development and testing instructions

Read-only evidence; do not edit — supersede via new evidence + checkpoint entry.

## Known limitations and maintenance information

W1 times are contention-inflated (1.5-CPU cell); hosted behaviour not measured anywhere in this tree.

## Change history

- 2026-12-08 — Copied into repo at milestone 2 preparation (JI-PROMPT-2026-12-08-05).
