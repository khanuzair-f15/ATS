# Track D — Remaining 67 Platform Connectors (JI-PROMPT-2026-12-08-03)

Preservation record on dedicated branch `ji-2026-12-08-03-remaining67`,
created from pin `e17b5633cc5d720f7e91a4737274c40c62271520` (Gate 0 pass,
S1 run 47900828363 green, DB guard 247, migration 0024). Pushed 2026-12-08
under Uzair's Incremental Work Preservation Directive. This branch is NOT
integrated into `final-backend-integration`; integration remains separately
gated (acceptance A1–A24, coverage migration, operator guard patch, S1).

## Contents

- `REVIEW_JI_PROMPT_2026_12_08_03.md` — the reconciled prompt review
  (§§1–21): inventory, waves, feasibility, dependencies, acceptance
  A1–A24, mandatory corrections M1′–M11, decisions U-D1…U-D7 (U-D6
  resolved: D-2 Option A), final prompt §12, approval record §18,
  frozen DEP-C-16 contract v1 (§§19–20).
- `RECOVERY_CHECKPOINT.md` — resume record: branch/SHA identities,
  completed/partial/blocked work, exact unverified list, migration
  reservations, resume instructions.
- `evidence/` — D1 inventory, D2 waves/feasibility, D3 cross-track
  dependencies, D4 testing/ownership (each evidence-labelled).

## Verified vs unverified (read this before trusting any claim)

Verified (evidence in `evidence/`): Gate 0 baseline; inventory 11
implemented / 67 outstanding; wave mapping; dependency protocols;
Step 0 commit (S1 workflow at pin blob).

Unverified WIP in this branch's code changes: A21–A24 shared security
infrastructure (`connectors/context.py`, `connectors/parsing.py`, routing
edits in the 11 existing connectors, tests `test_shared_security.py` +
updated context/ratelimit/retry tests). Code and tests are present; **no
verification run has been reported** — treat as not measured. A1–A20 are
unverified for all 15 Wave 1a platforms (no connector implementations
exist yet). Nothing here is CI-verified; S1 was not dispatched for this
preservation push.

## Resume

Follow `RECOVERY_CHECKPOINT.md` §Resume instructions. Migration 0025 is
reserved for Track E; Track D coverage migrations are centrally allocated
at the integrated head. Hosted mutations, extraction/publication
activation, `main` changes and deployments are not authorized.
