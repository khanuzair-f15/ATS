# tests/skills/dictionary

## Purpose and responsibilities

Offline tests for the skill dictionary: normalization, ID registry invariants, Q1–Q6 build gates and loader manifest verification.

## Files contained in this directory

- `test_dictionary_normalize.py` — normalization spec v1 incl. c++/c#/.net preservation.
- `test_id_registry.py` — append-only int32 registry invariants.
- `test_loader_and_gates.py` — loader hash verification, lookup, Q1–Q6 artefact checks, watchlist dispositions.

## Subdirectories and their responsibilities

None.

## How the components work

Tests load the real built artefact from `data/skill_dictionary/build/` and re-derive gate results independently of the build script.

## Dependencies and interfaces

Depends on `src/jobindex/skills/dictionary/` and the v1 build artefacts.

## Configuration

None.

## Usage, development and testing instructions

Run `python -m pytest tests/skills/dictionary -m "not db"`.

## Known limitations and maintenance information

Tests prove artefact-level gates, not hosted behaviour; hosted verification is Gate 5/F scope.

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
