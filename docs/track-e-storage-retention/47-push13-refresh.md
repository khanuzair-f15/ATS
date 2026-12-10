# 47 — Push #13 refresh (§§58–60 consolidated, one card)

Prepared 2026-12-10 (checkpoint §61). Refreshes the push #13 package
prepared in file 43 so one approval preserves every verified milestone
through §60. No GitHub write made; no approval card issued — the
package stays frozen-ready for Uzair's pending approval.

## Supersession

- **Supersedes:** file 43 package — 103 files at local HEAD `3d4e8d9`,
  `PUSH13_MANIFEST.txt` SHA-256
  `b05aa758353967aef9cc0498640f3dda4ebc44a3422acd502c6fb505fa3c1f73`.
  That manifest is retired; do not execute against it.
- **Successor:** `PUSH13_MANIFEST.txt` regenerated over the refreshed
  inventory below (blob SHA per path at the frozen local HEAD). Its
  SHA-256 is recorded in the goal-workspace copy of this file and in
  the push message at execution (this in-repo line differs by design
  to avoid manifest self-reference).
- Push #12 (90 files, manifest `1a6c4b95…`, card
  `connector-attempt-66762574…` EXPIRED) remains superseded: its paths
  are a strict subset of this package with identical blobs.

## Package

- Branch: `ji-2026-12-08-02-storage-retention-e1`
- Remote base re-verified fresh 2026-12-10 via `github call-read-tool`
  (`list_commits`): `365b6e74eab81bd1af241a70705261697b577963`
  (push #11) — unchanged, no reconciliation needed.
- Pending-card check 2026-12-10: `PENDING_APPROVAL_REGISTER.md` shows
  push #12 EXPIRED and no live E card; `permissions.list_pending`
  returns zero pending approvals. No duplicate card risk.
- Local frozen HEAD: the §61 commit (parent `88976cc`).
- Files: **116** (97 added, 19 modified, 0 deleted) vs `ba03adb`
  (push #11 frozen local HEAD).
- Secret scan over the full diff: clean (pattern hits are the
  `<redacted>` placeholder from push-#12 sanitization `13f9360` and
  the synthetic disposable test-role fixture in
  `test_suset_nonsuperuser_db.py`; no real credential).

## Scope delta vs the superseded 103-file package

+13 paths (103 → 116):

- §59 (D-E-37): `44-resident-semantics.md`,
  `src/jobindex/db/retention.py`, `src/jobindex/scheduler/__init__.py`,
  `tests/db/test_lone_board_admission_db.py`,
  `tests/db/test_storage_safeguards_db.py`,
  `tests/test_admission_units.py`,
  `25-phase5-preparation.md` (E-R10 inputs).
- §60 (D-E-38): `45-suset-mirror.md`,
  `tests/db/test_suset_nonsuperuser_db.py`.
- Refresh records: `43-push13-consolidated-preparation.md`,
  `46-final-overnight-report.md`, this file,
  `12-resume-handoff.md` (§§58–61 addendum).
- Blob updates inside already-inventoried paths:
  `IMPLEMENTATION_CHECKPOINT.md` (§§59–61),
  `06-decision-register.md` (D-E-37/38), `MANIFEST.txt`, `README.md`,
  `src/jobindex/db/models.py`.

Contents otherwise as file 43: push-#12 raw evidence (90 files,
sanitized, reproduction READMEs) + §58 E2 (migration 0027 index diet
−12.1% B/event measured, E-R11 parity fix, file 42).

## Verification status carried (not re-run in this refresh)

- §58: pass disposable PG16+PG17; collection 407; capacity 57,649
  central estimated (53,464 E-R11 sensitivity).
- §59: pass disposable PG16+PG17; collection 409.
- §60: pass disposable PG16+PG17 non-superuser; collection **412**.
- G5 partial; E-R06 armed; hosted not measured; `main` `58ba693e…`
  and `final-backend-integration` `e17b5633…` unchanged.
- Integration warning stands (file 43): E's `0027` renumbers to 0036
  at candidate assembly (B block 0027–0035 → E diet 0036 → D 0037 →
  F 0038–0041 → C 0042–0043), explicit-revision re-verification owed.

## Execution on approval (single card)

1. Re-verify remote HEAD = `365b6e74…` and no pending card for this
   scope (register + `permissions.list_pending`).
2. One `push-files` call with the 116 paths (raw bytes from the frozen
   local HEAD); `verify_tree.py` 100% blob comparison against
   `PUSH13_MANIFEST.txt`.
3. Record landed SHA, ancestry, and blob result in
   `PENDING_APPROVAL_REGISTER.md` and the checkpoint; verify `main`
   and `final-backend-integration` unchanged.
