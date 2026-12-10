# Gate 3 preservation push record (2026-12-10)

- **Approval:** Uzair hash-bound approval 2026-12-10 (86 files; manifest SHA-256
  `72390e8b7288c0ce36c9ce2ca636f34d638af9bef549641be913975c694fc2a4`;
  snapshot HEAD `3617a65b2124619712109759a98bf7c7f9aa21ca`).
- **Destination:** `track-c/c7-gate3-entry`; expected remote parent
  `a6b8dcc6c23aad22fb0abf520a046c129ef5595d` (re-verified via `call-read-tool`
  `list_commits` immediately before the push; no drift).
- **Landed:** remote HEAD `257bd70b000130a05b1eb99a0da8eed925840b66`
  (one `push-files` call, fresh-consent card approved in-call;
  `permissions.list_pending` empty before issuing — no duplicate card).
- **Package verification (pre-push):** 85/85 payload files byte-exact vs the
  frozen snapshot (SHA-256 + git blob SHA-1 + byte counts, all UTF-8);
  manifest file SHA-256 `72390e8b…` confirmed; total 1,797,347 bytes;
  secret scan re-check clean (role names only, no credentials).
- **Post-push verification:** `verify_tree.py` @ `257bd70b…` —
  **86/86 matched, 0 missing, 0 mismatch** (tree 725 files, 123 read calls,
  cache `trees/257bd70b….json`). Tree delta vs base `a6b8dcc6…`:
  74 added, 11 changed, 1 identical re-push, 0 removed. Ancestry:
  `257bd70b…` is the direct successor of `a6b8dcc6…`.
- **Checkpoint read-back:** remote blob `bc66c120727665dd63f15024165bc6e23d46b03b`
  (= manifest blob; SHA-256 `acfb5a47…`, 99,533 B); §25 present
  (Gate 3b full M24 matrix, 121/121). The snapshot records F's fold
  countersignature as **pending at 3b review**; F countersigned after the
  snapshot froze — the countersignature record rides the next batch (§26+).
- **Heads unchanged:** main `58ba693eab9ca00247d7d00be57c3cf749f409ac`,
  final-backend-integration `e17b5633cc5d720f7e91a4737274c40c62271520`
  (verified after the push via read path).
- **Register:** outcome recorded in
  `github-evidence-cache/PENDING_APPROVAL_REGISTER.md` (2026-12-10 ~16:44 IST row).
- **Caveat:** blob equality proves bytes, not correctness. GitHub-only recovery
  now covers VA + §17–§25 + Gate 3a + Gate 3b; Gate 3c/4/5 overnight work
  rides the next consolidated batch.
