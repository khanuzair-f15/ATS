# c4-extraction

## Purpose and responsibilities

Evidence and tooling for Track C assignment C4 (extraction accuracy
& state handling, JI-PROMPT-2026-12-08-07 under -05): dictionary-v2
engine behaviours behind the version flag, extraction-state
re-eligibility hardening, per-token ambiguity reporting, and the
M26 fresh synthetic partition. Synthetic only (M23: 0 permitted
real classes); all accuracy evidence is simulated.

## Files contained in this directory

- `C4_EVIDENCE.md` — design decisions, v1→v2 behaviour table,
  measured verification results, known limits, reproduction
  commands.
- `generate_fresh_partition.py` — deterministic regeneration of
  `tests/skills/fixtures/synthetic_v2/` (seed 20261209).
- `README.md` — this file.

## Subdirectories and their responsibilities

None.

## How the components work

Implementation lives in `src/jobindex/skills/extraction/`
(`dictionary.py`, `engine.py`, `state.py`, `harness.py`,
`synthetic.py`); tests in `tests/skills/extraction/test_c4_*.py`;
fixtures in `tests/skills/fixtures/synthetic_v2/`. Dictionary v1
artefacts and v1 engine behaviour are unchanged and
regression-pinned.

## Dependencies and interfaces

Gate 2 T1/T2 artefacts (dictionary v1, synthetic v1 fixtures) are
consumed read-only. No database, ingestion, or hosted dependency.

## Configuration

Dictionary version selects engine behaviour (`EngineConfig` /
`AliasIndex.dictionary_version`); thresholds remain
`v1-accepted-2026-12-08`.

## Usage, development and testing instructions

See `C4_EVIDENCE.md` (Reproduction).

## Known limitations and maintenance information

Launch V1 not measured; watchlist ambiguity tokens not measured on
synthetic support; dictionary activation blocked. Details in
`C4_EVIDENCE.md`.

## Change history

- 2026-12-08 — Created (C4): v2 behaviours, state hardening,
  per-token reporting, fresh partition evidence.
