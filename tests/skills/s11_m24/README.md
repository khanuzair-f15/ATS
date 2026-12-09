# tests/skills/s11_m24

## Purpose and responsibilities

S11 M24 extension proofs (workstream C, C2 follow-up): artefact-
residency proofs 1-6, the exactly-2-epoch retention proofs (a)-(d),
A2 classification proofs (e)-(f), and A4 STOP-1/2/3 re-verification
proofs, against workstream A's `src/jobindex/skills/artifacts/`
implementation and spec schema. Disposable PG16/PG17 only; hosted
not measured.

## Files contained in this directory

- `README.md` — this file.
- `conftest.py` — bundle fixtures (synthetic reviewed v11/v12 + real
  v1/v2), disposable-DSN guard, `PgPointerStore` fixture.
- `bundles.py` — bundle/weights builders in A's formats. Real v2 is
  the determinism candidate `f491ecea…`, UNAPPROVED test fixture only.
- `pgstore.py` — A's `PointerStore` protocol over disposable PG
  (flips are single transactions; epoch state via A's
  `skill_epoch_cursor_state`; pointer reads carry PG-pinned
  counts/gates + `version_pointer`/`epoch_records` per A4).
- `test_artifact_loader.py` — offline proofs: loader fail-closed
  matrix (proof 3 loader half), artefact-input purity and
  restricted-extraction hash invariance (proof 5 offline half).
- `test_m24_pg.py` — db-marked proofs 1-6 + retention a-f + STOP-1/2/3.

## How the components work

Offline tests run anywhere (`-m "not db"`). PG proofs need
`JOBINDEX_DATABASE_URL` pointing at a fresh disposable database with
A's `s11/design/s11_schema.sql` applied, plus staged fixtures
(`plans/.../s11/m24/stage_fixtures.py`). `run_proofs.py` in the plans
directory boots both engines end to end and also re-runs the
gate3a-s1 baseline subset (22/22) as a regression.

## Dependencies and interfaces

Depends on `jobindex.skills.artifacts` (A), `jobindex.skills.matching`
(cursor/idf), `jobindex.skills.extraction` (state machine), and the
staged real artefacts under the S11 scratch fixtures directory.

## Configuration

`S11_M24_FIXTURE_DIR` overrides the staged-fixture location
(default `~/workspace/jobindex-q22/s11m24-scratch/fixtures`).

## Usage, development and testing instructions

Run `plans/track-c-resume-matching/c7-gate3-entry/s11/m24/run_proofs.py`
with the project venv python. Results land in `results_pg16.json` /
`results_pg17.json` beside it; verdicts in `M24_S11_REPORT.md`.

## Known limitations and maintenance information

Synthetic v11/v12 dictionaries are reviewed fixtures for flip
mechanics; the real v1/v2 artefacts remain DO NOT ACTIVATE and are
used for loader/skew/guard proofs only. Findings F-S11-2/F-S11-3
were closed by A4; proofs 1b/6 assert the fixed (refusal/fold)
behaviour as closure evidence in the report.

## Change history

- 2026-12-09 — Created at S11 workstream C (JI-PROMPT-2026-12-08-05 C7);
  integrated against A (811a4d9) and A2 (2a914fb).
- 2026-12-09 — C2 follow-up after A4 (fe7dd6a): pinned-count pointer
  reads, F-S11-2/3 closure proofs, STOP-1/2/3 re-verification.
