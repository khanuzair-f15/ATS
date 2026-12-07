# tests/skills

## Purpose and responsibilities

Offline tests for Track C skills components (dictionary, extraction, matching).

## Files contained in this directory

- `README.md` — this file.

## Subdirectories and their responsibilities

- `dictionary/` — normalization, ID registry, build-gate and loader tests (Gate 2 T1).

## How the components work

Pytest suites run without a database (`-m "not db"`); synthetic fixtures only in Gate 2.

## Dependencies and interfaces

Depends on `src/jobindex/skills/` and the built artefacts under `data/skill_dictionary/build/`.

## Configuration

Pytest configuration lives in `pyproject.toml`.

## Usage, development and testing instructions

Run `python -m pytest tests/skills -m "not db"`.

## Known limitations and maintenance information

Gate tests read the built v1 artefact; rebuild the dictionary before running them after curation changes.

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
