# 53 — S1 dispatch package (prepared, NOT dispatched)

Status: prepared (operator gate; Uzair dispatches S1).

## Candidate identity

- Branch: `integration-candidate-2026-12-10` (local candidate
  worktree `repo-integration-candidate`).
- Assembly head: `c742d41`; verification commits `67cbb0f`
  (fixes), `c73e12f` (checkpoint/docs), `134e69a` (ruff+mypy
  clean), `2f9bbbd` (dedup skip-unchanged),
  `bb3a57ee3bf921cb9e72859a09de508324ac1ff7` (integrated-schema
  test adaptations; local candidate head at package update).
  S1 must run against the exact preserved SHA, never a moving
  branch — re-record here if further verified commits land
  before preservation.
- Migration head: `0045_c_epoch_suspect_atomicity` (explicit
  revision; bare `upgrade head` forbidden — retired terminal
  `0018_task_e_eligibility_flag` remains in the raw graph).
- GATE5_CONTRACTS_V3.1 pinned (SHA-256 `9747214c…ddc03`).

## Guard count

- Measured on candidate: `tests/db` collection = **776**
  (2026-12-10, `PYTHONPATH=$PWD:$PWD/src`, NO_PROXY sanitized).
- Workflow `.github/workflows/s1-postgresql-verification.yml`
  still carries `EXPECTED_DB_TEST_COUNT: "247"`.
- Operator patch (single cumulative patch, with SEC-14 + WS-A
  role step per Track F): set `EXPECTED_DB_TEST_COUNT` to `776`.
  Re-measure at the exact dispatch SHA before patching; if the
  count differs, use the re-measured value and record it here.

## Operator instructions

1. Confirm the dispatch SHA equals the preserved candidate SHA
   recorded above (blob-verified preservation first).
2. Apply the operator patch (guard 776 + SEC-14 + WS-A role step)
   on the dispatch branch only; no workflow change to `main`
   without its own approval.
3. Dispatch S1 (PostgreSQL 16 + 17) once. Do not dispatch S4
   full mode or diagnostic-50000 (separate approval required).
4. Record run ID, per-engine DB test counts, migration cycle,
   index parity, security and readiness results in file 52.
5. ERR-183 (Track D ingest 64.6–77.4 s vs 60 s under load) closes
   only on this integrated CI evidence; never weaken the 60 s
   assertion.

## Preconditions recorded

- Gate C 23/23 PG16+PG17 on candidate: pass (file 52).
- Full DB suites, offline suite, E3/E4/E5, DEP-E-I7: see file 52
  for current labels; S1 dispatch remains Uzair's decision
  regardless of local results.
- Hosted baseline untouched (revision 0021, 152 jobs, extraction
  off, zero publication approvals).
