# codebase-map — Workstream D evidence (JI-PROMPT-2026-12-08-02)

Read-only codebase touchpoint map and disposable-harness readiness assessment for the storage-retention implementation (Track E), produced pre-Gate-0 under the approved prompt's parallel-workstream structure. No code, database, branch, or worktree was modified by this workstream.

## Contents

- `CODEBASE_MAP.md` — the deliverable: file:line touchpoints for every -02 phase (models, scheduler, queue, worker, both ingestion paths, closure view/triggers, search visibility, Alembic, tests, Ruff/Mypy), per-phase create/modify/test/README plans with ponytail reuse decisions, harness readiness (PG16 blocked in the current VM until binaries are restored; collection re-measured at 247), worktree plan with collision check (pass), D2-claim verification against `15754f5` (all pass), shared-file collision matrix for -01/-03/-05, risks, and skipped/not-checked items.

## How to use

Implementation phases start from §2 of `CODEBASE_MAP.md` after Gate 0 passes (post-operator SHA pinned, S1 PG16/17 green). Phase 0 must first restore the disposable PG16 harness (§4) and add `q26_deployment_125k` to the test-DSN protected set. Line numbers are at local HEAD `42d1d16`; re-verify ingestion mid-file references after -01 lands its persist changes.
