# Register / checkpoint delta — S11 integration (DEP-C-32 dispositioned + S11 rows)

Patch-ready for the shared cross-track dependency register
(`docs/jobindex-cross-track-dependency-register-2026-12-08.md`,
single-writer via coordinator), `PRESERVATION_CHECKPOINT_2026-12-08.md`
§16, and `plans/track-c-resume-matching/gate3-prep/GATE3_ENTRY_CHECKLIST.md`.
Evidence: `c7-gate3-entry/s11/` (branch `track-c/c7-gate3-entry`;
local chain `811a4d9` A → `2a914fb` A2 → `1f140fd` A3 → `b80b2bb` C →
`fe7dd6a` A4 → `a8899ed` C2 → `c2177ac` B). Labels: disposable
PG16.16 + PG17.12 **measured** unless labelled estimate/projection;
hosted **not measured**; integrated (Step 6) verification retained.
No new DEP-C ID is assigned here (DEP-C-34 is F M23 re-acknowledgements);
S11 tracker rows below are for the coordinator to file under existing
Gate 3 rows or a coordinator-assigned ID.

## DEP-C-32 row — status confirmed dispositioned (no text change beyond §15 delta)

> **DEP-C-32 DISPOSITIONED — LOCALLY SUPPORTED (B Phase D + B25,
> accepted Uzair 2026-12-09) + C H-finalization complete**
> (`c7-gate3-entry/depc32-final/REGISTER_DELTA.md` text stands).
> S11 integration does not reopen DEP-C-32: reserve params fixed
> (pairs coefficient 0.001 estimated, 12 s ceiling, 15 s budget),
> S_skill = 20 (D-5 cap-bound) on the contract-v1 follow-up shape,
> tiered H finalized (claims W 6/15/40/108 tiers). **Integrated
> Step 6 + hosted verification retained**; pairs skew-verified at
> integration; Gate 5 re-proves integrated (M25 production-shaped +
> real-c + skew). D-2 ceilings unchanged.

## S11 storage row — add to Gate 3 prerequisite tracker (Gate 3a S1 storage)

> **Gate 3a storage (S11 artefact-residency) — FIXED PASS, MARGINAL
> DENSITY-CONDITIONAL (measured, disposable PG16.16+PG17.12).**
> C5 as-built fixed 16.727 MiB > 8 MiB FAIL stands permanently
> (§15 S1 record; two-dictionary 26.422 MiB). S11 (dictionary bulk
> in SHA-pinned artefacts; authorization state in PG) measures
> fixed **0.625 MiB ≤ 8 MiB PASS** (12.8× margin; two-dictionary
> 0.633 MiB; full-ID-allocation projection ≈1.07 MiB, labelled).
> Marginal s(1): **196.12/196.28 B/job PASS** at achieved density
> 5.911 skills/job; **232.98 B/job SENSITIVITY FAIL** at W1 density
> 8.494; 200 B/job crossing ≈6.18 skills/job (labelled linear fit).
> Displacement **PASS all** ceilings at every measured point
> (W1 p=1: 7,062/7,472/6,286/10,223). Priced remedy package
> delivered, **nothing adopted**: VA occurrence delta-varint
> −44.7 → 188.25 B/job at W1 (PASS, package recommendation);
> VD hash truncation incremental −25.7 → 162.53; VB drop
> occurrence arrays incremental −13.9 → 148.60; VC rejected
> (487.42 measured). **Gate 5 realized-density measurement is
> final authority (D-2); VA adoption is a separate Uzair decision
> if realized density > 6.18 skills/job.** Gate 3a authoring
> unblocked on storage. Evidence: `s11/measure/S11_MEASUREMENT_REPORT.md`,
> `s11/measure/MARGINAL_REDUCTION_PACKAGE.md`, `s11/measure/E_HANDOFF_DRAFT.md`.

## S11 correctness row — add (M24 + STOP rulings + retention)

> **S11 M24 extension proofs 15/15 PASS on PG16.16 and PG17.12**
> (proofs 1, 1b, STOP-2, STOP-1/3, 2–6, retention a–f; baseline
> subset 22/22; offline loader proofs 8/8). **F-S11-2 CLOSED**
> (PG-pinned counts/gates cross-checked at load/gate/flip —
> dishonest staging unservable; proof 1b) and **F-S11-3 CLOSED**
> in spec (`recorded_seq` on both approval folds; proof 6;
> production 0022 `recorded_seq` add/backfill is reserved-migration
> scope). **STOP-1/2/3 RESOLVED:** fresh-read servability (TTL =
> dict-version propagation only, never servability); publish
> blocked with 2 unresolved suspects (`PublishBlocked` + PG
> publish-guard trigger); dict-retention in `skill_epoch_cursor_state`
> (cursors fail `MATCH_CURSOR_EPOCH_RETIRED`). **Two-epoch weights
> retention (Decision 2) compatibility:** cursor COMPATIBLE;
> historical window NARROWED BY DECISION, COMPATIBLE; rollback/drop
> COMPATIBLE; dropped-epoch reproducibility from PG alone ends at
> drop (audit pins survive permanently); security COMPATIBLE
> (no resurrection). Not-run 41-ID items needing the authored
> migration / recompute worker / B fencing / F integration recorded
> with reasons in `s11/m24/M24_S11_REPORT.md`. Evidence:
> `s11/design/S11_DESIGN.md` (§11, §12.4), `s11/m24/M24_S11_REPORT.md`.

## Migration reservation row — update (still central; no migration authored)

> **Central migration reservation STILL PENDING — Gate 3a authoring
> unblocked on storage does not allocate migrations.** C requests
> R-a/R-b onto the actual head after E `0025_storage_retention`
> (preserved remote `0d278116…`, not integrated) + B chain
> integration (B 0026–0030 provisional; 0026 must relink
> 0024→0025 at reservation). S11 authored **no migration**
> (`s11/design/s11_schema.sql` is a spec build); the reserved C
> migration carries the S11 schema deltas incl. F-S11-3 production
> `publication_approval_record.recorded_seq` add/backfill + fold
> switch. Package: `migration-reservation/RESERVATION_PACKAGE.md`.

## Gate 3 prerequisite tracker — replace status line with:

> DEP-C-30 ✓; DEP-C-33 ✓ delivered + re-checked + H finalized;
> **DEP-C-32 ✓ dispositioned / locally supported** (integrated/hosted
> retained); **Gate 3a S1 storage ✓ S11 measured** (fixed 0.625 MiB
> PASS; marginal density-conditional, Gate 5 realized measurement
> final; VA = separate Uzair decision if density > 6.18);
> **S11 M24 15/15 ✓ both engines** (F-S11-2/3 closed; STOP-1/2/3
> resolved; 2-epoch retention compatible); migration reservation
> ☐ central (E 0025 → B → C R-a/R-b; no migration authored);
> dictionary DO NOT ACTIVATE; v2 unapproved; C2 human review
> blocked on reviewer confirmation (independent).

## Checkpoint addendum line (§16 summary):

> 2026-12-09 S11 integration: fixed 0.625 MiB PASS measured
> PG16+17 (C5 16.727 MiB FAIL retained permanently); marginal
> 196.12 @5.911 PASS / 232.98 @W1 8.494 SENSITIVITY FAIL with
> priced VA/VD/VB package, nothing adopted; displacement PASS
> all; 2-epoch retention compatible (cursor/historical/rollback/
> security; dropped reproducibility ends at drop, audit pins
> survive); M24 15/15 both engines, F-S11-2/3 closed, STOP-1/2/3
> resolved; Gate 3a authoring unblocked on storage, migration
> reservation still central; Gate 5 realized-density measurement
> final authority, VA adoption = separate Uzair decision if
> realized density > 6.18. Dictionary DO NOT ACTIVATE; v2
> unapproved; hosted not measured; no migration authored.
