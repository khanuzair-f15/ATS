# Checkpoint §13 preservation push record (2026-12-09)

- Approval: Uzair 2026-12-09, hash-bound manifest SHA-256 `d3036fa39c0603564c3f24913a8d8835986817241ca9f3baa2a6f8fb7221b572`
- Snapshot: `1c233d9d24e69ce9a24d559090ea40af2e7e15f2`; manifest blob `cac75fa8…`
- Remote: `track-c/depc33-recheck` @ **`307aba081cb1f8ac6abb4383af87c496d1cd83f4`** (parent `46cdf4e6…`, read back pre/post push)
- Push: one push-files call (fresh-consent card approved in-call; register entry in github-evidence-cache/PENDING_APPROVAL_REGISTER.md)
- Verification (JI-PROMPT-2026-12-09-01): verify_tree.py bulk **2/2 matched, 0 missing, 0 mismatch** (590 files walked, 102 read calls, cache `trees/307aba08….json`); checkpoint readback byte-identical (blob `b45fa5d0…`, SHA-256 `9c44c4fc…`, §13.1–13.4 markers present); secret scan 0 credential hits (sole grep match = manifest's own scan-description line)
- Untouched: main `58ba693e…`, final-backend-integration `e17b5633…` (list_commits pre/post)
- Snapshot preserves bytes, not local ancestry. This record is local-only.
