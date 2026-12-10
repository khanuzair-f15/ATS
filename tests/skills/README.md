# tests/skills

## Purpose and responsibilities

Offline tests for Track C skills components (dictionary, extraction, matching).

## Files contained in this directory

- `README.md` — this file.
- `test_dictionary_extraction_integration.py` — T1 dictionary → T2 extraction integration over the real built dictionary v1 (Gate 2 coordinator test; asserts the DO NOT ACTIVATE review guard).
- `test_occurrence_codec.py` — VA delta-varint codec round-trip, strict-rejection and reference-parity tests (Gate 3 VA workstream 1).
- `test_va_ranking_parity.py` — VA differential test: job unions via direct int[] vs occurrence encode→decode→union give identical Shape A scores/orderings (Gate 3 VA workstream 1).

## Subdirectories and their responsibilities

- `dictionary/` — normalization, ID registry, build-gate and loader tests (Gate 2 T1).
- `extraction/` — extraction engine, state machine, and V1 harness tests (Gate 2 T2).
- `matching/` — cursor codec, keyset, IDF, shapes, and admission tests (Gate 2 T3).
- `fixtures/` — synthetic labelled sets and split manifests (Gate 2 T2).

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
- 2026-12-08 — Coordinator added extraction/matching/fixtures entries at T2/T3 verification.
- 2026-12-09 — VA workstream 1: occurrence codec + VA ranking parity tests added.
