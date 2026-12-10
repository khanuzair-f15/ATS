# DEP-C-33 recheck preservation push record (2026-12-09)

- Approval: Uzair 2026-12-09, hash-bound manifest SHA-256
  `fbf32cf131711ea479851acf32e95721d2d347fd4e6ad218152a7e39bd9bd1de`
  (manifest blob `9aa3e76cbb4a586dc0a916604dd83fb7e87d4caf`); superseded
  manifest `0b74b9cd…` not executed. Manifest hash re-verified exact
  before push.
- Snapshot: `857f4258ba5c58df81e8f7b9174148e26dcebd8f` (12 files) +
  manifest from `e8c6d6c9`; all 13 staged blobs verified equal to the
  manifest before push.
- Remote: branch `track-c/depc33-recheck` created from
  `track-c/resume-matching-05` @ `10e2ff58ecf943f3b3c4c9c0b40bad59fa7a6e14`
  (head+parent read back exact); push commit
  **`46cdf4e6ee980c41c3d7adc2a695b0d17f2e4cdc`** (parent `10e2ff58…`).
- Verification: **13/13 remote blobs exact** vs manifest; remote content
  readback of `PRESERVATION_CHECKPOINT_2026-12-08.md` (§12, 16/16, D1–D6
  markers found; content-derived blob SHA matches) and
  `gate3-prep/c1-determinism/DETERMINISM_FIX.md` (f491ecea, DO NOT
  ACTIVATE, PYTHONHASHSEED markers found; blob matches); fresh-checkout
  `test_build_determinism.py` 3 passed.
- Untouched: `final-backend-integration`
  `e17b5633cc5d720f7e91a4737274c40c62271520`, `main`
  `58ba693eab9ca00247d7d00be57c3cf749f409ac` (verified pre/post push).
- Sync record: adjacent to push source dir, 13 paths @ `46cdf4e6…`.
- Snapshot preserves file bytes, not local ancestry (local chain
  b022773 → … → e8c6d6c9 remains local; correspondence by blob equality).
- Labels preserved: canonical v1 = preserved artefact `3b9f3598…`;
  v2 candidate `f491ecea…` unapproved for adoption; dictionary DO NOT
  ACTIVATE; DEP-C-32 OPEN; stability change-rate assumed, S_skill
  estimated.
