# 43 — Push #13 consolidated preparation (push #12 + §58, one card)

Prepared 2026-12-10 ~04:10 IST (proactive consolidation, no GitHub write made).
Purpose: replace two pending preservation steps — the expired push #12
card and the unpreserved §58 milestone — with ONE verified batch and ONE
approval card, per the binding batching rule (compatible same-branch
verified milestones consolidate into one push-files call).

## Package

- Branch: `ji-2026-12-08-02-storage-retention-e1`
- Remote base (re-verified fresh via call-read-tool list_commits,
  2026-12-10): `365b6e74eab81bd1af241a70705261697b577963` (push #11) — unchanged.
- Local HEAD: `3d4e8d9` (commits since ba03adb: 109fbf8 E-R11,
  b3d4621 + 13f9360 push-#12 evidence + sanitization, 380f74f 0027 index
  diet, 757e507 §58 records, 3d4e8d9 §58 addendum).
- Files: **103** (91 added, 12 modified, 0 deleted) vs ba03adb.
- Manifest: `PUSH13_MANIFEST.txt`, SHA-256
  `b05aa758353967aef9cc0498640f3dda4ebc44a3422acd502c6fb505fa3c1f73`
  (blob SHA per path at HEAD 3d4e8d9).
- Secret scan over the full diff: clean — sole pattern hit is
  `JOBINDEX_SEARCH_CURSOR_SECRET=<redacted>` (placeholder from the
  push-#12 sanitization commit 13f9360).
- Supersedes: push #12 frozen package (90 files, manifest `1a6c4b95…`,
  card connector-attempt-66762574… EXPIRED, nothing pushed) — its 90
  paths are a strict subset of this package with identical blobs at
  13f9360, carried forward unchanged except MANIFEST.txt/README/
  checkpoint updates from §58.

## Contents

1. **Raw-evidence preservation (ex-push #12):** 90 files under
   `docs/track-e-storage-retention/evidence/` (E-R01 re-proof,
   change-event measurement, maintenance feasibility, phases 0–3,
   safeguards, gate0, codebase map, coordination) — sanitized scripts,
   result JSON, logs, reproduction READMEs; no dumps or secrets.
2. **E2 change-event optimization (§58, D-E-36):** migration
   `0027_change_event_index_diet` (partial idempotency unique indexes,
   drop unused `change_event_run`; −12.1% maintained B/event,
   275.1 vs 313.1), E-R11 emission-parity fix in generic ingestion,
   regression tests (salary-only update parity, status
   double-transition), schema-parity updates, file 42, checkpoint §58
   + addendum (eviction timing flake root-caused: EWMA seeding under
   load, baseline-reproduced, assertion untouched).
3. **Records:** checkpoint §§58, decision register D-E-36, docs
   MANIFEST regenerated (51 entries), README, INDEX_JUSTIFICATION,
   docs/schema.md, master plan sync.

## Verification status carried (not re-run in this preparation)

- §58: measured on disposable PG16.16 + PG17.12 @0026, identical size
  figures both engines; reconstruction 100%/100%; collection 407.
  Capacity: 54,741 → 57,649 central estimated (index diet alone);
  E-R11 parity emission costs back to ≈53,464 sensitivity at e_upd 1.9
  (hosted mix not measured; E-R01 charge already covers it).
- Push-#12 evidence: sanitized at 13f9360; each folder carries its
  reproduction README.
- G5 remains partial; E-R06 armed; hosted untouched; main
  `58ba693e` and final-backend-integration `e17b5633` unchanged.

## Integration warning (new, for candidate assembly)

E's migration `0027_change_event_index_diet` collides by number with
B58's `0027` role-guarded revokes on the B branch. Both are branch-local
provisional numbers. At candidate assembly E's index-diet migration
must renumber after the B block (allocation E 0025–0026 → B 0027–0034,
B60 poll-caps 0035 → E index-diet 0036, then D/F/C shift by one from
the earlier plan), with down_revision set to the actual integrated
head and explicit-revision PG16/PG17 re-verification. No renumbering
is done in this preservation package.

## Execution on approval (single card)

1. Re-verify remote HEAD = 365b6e74 and no pending card for this scope
   (register + permissions.list_pending).
2. Add this report as repo docs `43-push13-consolidated-preparation.md`,
   regenerate docs MANIFEST (52 entries), regenerate PUSH13 manifest
   (104 files) — hash change stated in the push message, not silent.
3. One push-files call; verify_tree.py 100% blob comparison; record
   remote SHA in PENDING_APPROVAL_REGISTER.md and checkpoint.

## Still gated separately

Integration-candidate assembly (E3/E4/E5) remains paused on the
execution-risk flag from worktree creation; it needs Uzair's explicit
go-ahead. B's current limiter head is `ded0464` (B59-prep); B60
poll-caps sits in its own worktree and adds migration 0035 to the
allocation above.
