# C5 — Gate 3 schema preparation (JI-PROMPT-2026-12-08-07 under -05)

Preparation only: **no permanent migration authored or applied**; Gate 3
entry prerequisites + central reservation pending (order 0025 E → B
limiter → C). Local branch `track-c/c5-schema-prep` from `2b99601`.

## Deliverables

| File | Content |
|---|---|
| `SCHEMA_DESIGN.md` | Minimal skill-schema specification (dictionary/mapping/alias/weights/epochs, occurrence evidence columns, job derived canonical, two-key approval, M23 fields), M17 invariants + 24 mutation paths, M22 epoch handling, indexes, RLS/grants, immutability. DDL is specification text, not a migration. |
| `STORAGE_MODEL.md` | Bottom-up byte model vs accepted D-2 ceilings, M18 eight-field handoff draft, stop triggers ST-1…ST-8. |
| `MIGRATION_DEPENDENCY.md` | Landing order + renumbering, R-a/R-b split, lock compatibility vs E 0025/B limiter, backfill, ready-to-file reservation request. |
| `M24_EXECUTION_SPECS.md` | Execution-ready specs for all 41 M24 IDs (S/P/E/C/X/R), leakage-oracle construction, tamper matrix, 3a→3b→3c→Gate 5 order. |

Scaffolding tests: `tests/skills/schema_prep/` (44 passed, 1 skipped —
measured offline; PG smoke skips without a disposable DSN).

## Headline finding (stop-and-report class, estimated)

Bottom-up at measured dictionary-v1 artefact widths: **fixed ≈10.91 MiB
vs the accepted ≤8 MiB ceiling — FAIL (estimated)**; marginal 178 B/job
at p=1 reconciles with freeze s(p) and passes ≤200 centrally (thin under
sensitivities). Displacement at p=1 breaches all four Option A ceilings
(8,331/8,876/7,956/11,736 vs 7,900/8,400/7,300/11,200); p≤0.5 passes.
Options priced in `STORAGE_MODEL.md` §4.3: S1 build + measure at Gate 3a
+ stop-and-report (recommended sequencing; Gate 3a dictionary load
measures fixed exactly before R-b depends on it), S2 mapping
artefact-only, **S3 = S2 + drop label trigram (only option passing all
accepted ceilings; two freeze amendments)**, S4 ceiling amendment to
Option B. Decision needed before/at Gate 3 entry; no ceiling is treated
as amended by this preparation.

## Conflicts recorded

- Freeze §2 state vocabulary vs implemented `state.py` (C-1 in
  `MIGRATION_DEPENDENCY.md` §6): R-b stores `state.py` vocabulary
  (recommended); `success_none_recognized` distinction preserved.
- W4 df>0-only weight rows superseded by freeze mandatory zero-df rows
  (priced in the model).
- B/E lock compatibility estimated until their migrations exist; re-issue
  before C reservation if B alters `job`-family tables.

## Next actions

1. Coordinator/Uzair decision on storage options S1–S4 (S1 sequencing
   recommended; S3 if ceilings must hold at p=1 without amendment).
2. Gate 3 entry when prerequisites land: DEP-C-32/33, E 0025 + B limiter
   landed, central reservation filed (text ready), M24 3a→3b execution
   per `M24_EXECUTION_SPECS.md`.
3. Dictionary activation remains blocked (alias double-review); schema
   loads dictionary in loaded-but-inactive state.
