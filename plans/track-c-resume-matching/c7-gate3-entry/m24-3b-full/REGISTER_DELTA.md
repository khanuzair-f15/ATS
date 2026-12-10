# Register delta — Track C Gate 3b full M24 matrix (patch-ready)

Shared register is coordinator single-writer; apply verbatim.

## DEP-C-32 (B derived reserve) — contract pin update

- Pin moves to **Gate 5 contracts V2** (B59 `88c38d7`, SHA-256
  `30b7a8174b2de5573f8a988d4c517b29a83feef18ec61c8b193778cfea1bb922`,
  local; pin updates to remotely verified SHA when B's batch
  lands). V1 (`e2c78dae…`) superseded, retained for audit.
- §2 adaptive-sizing text **byte-identical** V1→V2 (verified
  2026-12-10); §22 alignment AL-1…AL-9 carries over.
- New pinned facts (V2 §8): merged lock order + per-path
  acquisition sequences (binding on C Gate 3c workers);
  role-privilege matrix identical under roles-first/roles-after
  orders (B58/B59 PG16+PG17).
- DEP-C-32 remains **locally supported**; integrated (Step 6 /
  Gate 5) + hosted verification retained.

## DEP-C-32 — pin supersession V2 → V3 (2026-12-10, overnight merge)

- Pin moves to **Gate 5 contracts V3** (B70 `dd1ce47`, SHA-256
  `9688ee2920ef62353aed343fdaf33830279ab4b4cfb403501d18ea73b1a7f1ab`,
  local; pin updates to remotely verified SHA when B's batch
  lands). V2 (`30b7a817…`) superseded, retained for audit.
- §2A normative sizing text **byte-identical** V2→V3 (8,234 bytes,
  verified 2026-12-10); §22 alignment AL-1…AL-9 carries over; C
  sizing consumption unchanged (no drift).
- **§2B/§4B B53 `R_part` partitioned reserve: flag OFF, adoption
  PENDING Uzair — C does NOT adopt.** C sizes with §2A only;
  oversized-pool relief stays gated on that approval (B matrix
  rows PERF-2026-12-07-07 / B53 R_part, PARTIAL).
- B chain head advances to `0035_reconcile_sweep` (B61, down
  `0034_poll_anchor` B60): C provisional
  `0035_c_epoch_suspect_atomicity` renumbers after B 0035 at
  central allocation; B61 sweep lock order added to merged order
  (C paths unchanged); remote B tree not yet runnable (stale
  0033/0034 deletions blocked).
- B 42-row acceptance matrix (`ACCEPTANCE_MATRIX.md`, SHA-256
  `ae4dd597…`, candidate B68) alignment for C-owned rows:
  DEP-C-32 PARTIAL → C Gate 5 segment re-proof (X3/X4 remainders,
  realized-density costs) + Step 6 integrated re-proof; DEP-C-33
  PARTIAL → C re-measures f post-beta (planning 0.20 retained);
  Gate 3 reserve PASS (local) → hosted coefficient re-measurement
  at activation; PERF-2026-12-07-07 PARTIAL → oversized relief
  gated on B53 adoption (above); B35 timing BLOCKED → C supplies
  conflict-freedom corpora for the controlled-load G6/G7 run;
  Migration chain PASS (local) → central renumber incl. C 0035.
- DEP-C-32 remains **locally supported**; integrated + hosted
  verification retained.

## Migration landing (coordinator dispositions, 2026-12-10)

- **B 0027 REVOKE:** resolved at landing bootstrap — F
  operational roles pre-created before the B chain; B also guards
  REVOKEs (0026/0027/0030 existence-guarded per B58/B59; chain
  applies under either role order, privilege matrix identical).
  C chain unaffected.
- **B S-1 duplicates:** E 0025 is canonical owner; B's duplicate
  S-1 migrations removed. Corrected B chain head:
  **`0033_lone_reservation_token`** (down `0032_staging_bound`;
  B-owned token columns + guarded FK to E's
  `storage_admission_reservation`; full 0026→0033 cycle PASS
  PG16+PG17 at B58). C's exclusion of B 0033/0034 duplicates was
  correct.
- **C renumbering at landing:** C R-a/R-b re-derive against B
  head `0033_lone_reservation_token` (+ F renumbered chain
  position); C's provisional `0033`/`0034` numbering collides
  with B's new `0033` and renumbers per reservation discipline;
  chain re-verification at landing uses B's corrected head.

## Fold ordering (coordinator-confirmed + F-countersigned — closed)

- Both folds stand: F publication fold orders by
  (decided_at, recorded_at, record_seq) with ambiguity
  fail-closed; C skill fold orders by `recorded_seq` total order
  (F-C7-1 cure). No shared fold code path may conflate them.
- No-conflation verified 2026-12-10 (Gate 3b full matrix, FOLD
  9/9 PG16+PG17): divergent-stamp and same-stamp-conflict cases
  prove distinct semantics; static assertions pin the two
  ordering implementations (`approval_fold.py` vs
  `publication_recording.py`).
- **F countersignature recorded 2026-12-10:** F verified the
  matrix at SHA-256 `04b904c2d5835626…`
  (`M24_3B_FULL_MATRIX.md`) and countersigned no-conflation —
  publication fold semantics match F WS-A M2; the skill fold is
  a distinct code path; the two-key AND blocks divergent-stamp
  eligibility.
- **Status: fully closed (coordinator-confirmed +
  F-countersigned).** F's integrated kill-switch re-proof at
  activation (QF-11(b)) remains F's duty, unchanged.

## M24 status (Gate 3b full matrix, 2026-12-10)

- Mapping: **PASS 39 · PARTIAL 2 (X3, X4) · NOT-RUN 0** of 41.
  Overall M24 **not declared PASS**.
- X3 remainder: M25 production-shaped convergence (Gate 5).
  X4 remainder: integrated admission conformance vs B's live
  limiter (Gate 5, ADMISSION_DESIGN).
- Findings: F-3B-6 **closed** (generation fencing verified);
  F-3B-7 open (uuid↔cursor-id encoding pin at Gate 3c);
  F-3B-8 **closed** (KeyRing unbounded-window defect fixed +
  regression test).
- Gate 3c ingestion integration remains blocked on: real
  persist-path re-proofs (seam X1–X14, worker contract execution),
  B V2 remote pin, F-3B-7 encoding pin. Gate 5 repeats the full
  matrix integrated; F re-proves M22 + kill-switch at activation
  (QF-11(b)).
