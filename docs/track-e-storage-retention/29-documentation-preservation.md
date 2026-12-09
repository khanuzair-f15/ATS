# 29 — Documentation Preservation & GitHub-Only Recoverability

Date: 2026-12-09. Directive: Uzair 2026-12-09 18:19 IST (after push #7;
prepared in parallel, push #7 manifest untouched, this package not pushed —
awaiting its own approval). Skills: @ponytail, @karpathy-guidelines,
@evidence_labelled_engineering_reports (all read, none unavailable).

## 1. Inventory method

Remote tree read from the evidence cache
(`github-evidence-cache/trees/d585f250….json`, 419 files, push #6 landed
state) plus push #7's six frozen files (`875b482..ffd88d7`:
`IMPLEMENTATION_CHECKPOINT.md`, `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`,
`src/jobindex/db/retention.py`, `tests/db/test_retention_retry_bound.py`,
`tests/db/test_storage_admission_db.py`, `tests/test_admission_units.py`).
Remote head re-read via `list_commits` at preparation time: still
`d585f250…` — **push #7 had not landed yet**; this package's base is push
#7's landed SHA once read back.

## 2. What was already on GitHub (pass)

- Code: `src/jobindex/db/retention.py` + admission/scheduler/ingestion
  integration files (pushes #2–#6).
- Migrations: `0025_storage_retention.py`,
  `0026_fetch_run_deferred_overflow.py`, full chain 0001–0026.
- Tests: retention eviction/P2, storage schema, admission DB + units,
  tombstone pressure/rejoin, Gate C cross-system suite + fixture,
  controller units (push #7 adds the retry-bound regression test).
- Checkpoint `IMPLEMENTATION_CHECKPOINT.md` (§45 at push #6; §48 with
  push #7) and problem register
  `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`.
- Phase 1 raw evidence under `docs/track-e-evidence-2026-12-08/phase1/`.

## 3. What was missing (fail → this package)

Every narrative/evidence document lived only in the Muse workspace:
consolidation files 00–28 (incl. decision register 06, resume handoff 12,
Phase 4 gates 21, G7 packet 22, B14 rerun 23, Decision-4 report 24,
Phase 5 preparation 25, remaining findings 26, M18/B30 consumption 27,
decisions execution 28), the safeguards design, the cross-track
dependency register, and the approved -02 review. A GitHub-only clone
could rebuild and test the code but could not recover *why* any decision
was taken, what each gate measured, or how to resume.

## 4. Package prepared

`docs/track-e-storage-retention/` in worktree `repo-ji02-storage`, local
commit on top of `ffd88d7`: consolidation 00–29, `safeguards-design.md`,
`cross-track-dependency-register.md`,
`storage-retention-review-ji-prompt-2026-12-08-02.md`, `README.md` index
(document → gate/decision), `MANIFEST.txt` (path → git blob SHA).
Excluded: secrets (secret scan clean — only SQL placeholders and one
`<redacted>` token matched), temporary database directories, harness
data, raw logs beyond the phase-1 evidence already on the branch.

## 5. GitHub-only recoverability test (after this package lands)

A fresh clone of `ji-2026-12-08-02-storage-retention-e1` would contain:
complete E code and migrations; the full test suites (E-only collection
393 milestone reference; final integrated count re-measured at Phase 5
with the frozen `PYTHONPATH=$PWD:$PWD/src` scope); checkpoint §§40–48
with resume instructions (file 12 + checkpoint); permanent problem
register; decision register D-E-01…D-E-25; every gate report with its
evidence labels; the S11+2-epoch approval and G5 completion criteria.
**Verdict: pass** for code, schema, tests, decisions and resume
continuity.

Remaining gaps, honestly labelled:
- **partial** — harness *binaries/data* are not in git (by design);
  files 07/08 document how to rebuild the disposable PG16/PG17
  harnesses, and `docs/track-e-evidence-2026-12-08/phase1/verify_phase1.sh`
  is preserved.
- **not measured** — hosted state (revision 0021, 152 jobs) is not
  recoverable from git; it is recorded as text in the checkpoint and
  must be re-read from Supabase/Vercel at integration time.
- **partial** — cross-track source evidence owned by Tracks B/C/D/F
  (e.g. B30 addendum, C S1 measurement report) is referenced, not
  copied; each track preserves its own record on its own branch.
- **blocked (pending)** — G5 completion inputs (C Gate 5, B37) do not
  exist yet; nothing to preserve until they land.

## 6. Next action

On approval: one push-files call of `docs/track-e-storage-retention/`
onto `-e1` at push #7's landed SHA, then 100% `verify_tree.py`
verification against `MANIFEST.txt`. No closure, integration-readiness
or production-readiness claim: G5 remains partial, E-R06 stays armed.
