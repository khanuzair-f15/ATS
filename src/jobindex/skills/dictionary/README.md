# dictionary

## Purpose and responsibilities

Dictionary loader and normalization reference implementation for the built skill-dictionary artefacts.

## Files contained in this directory

- `__init__.py` — package exports.
- `normalize.py` — normalization_version 1 reference implementation (`normalize_surface`).
- `loader.py` — artefact loader with manifest-hash verification; exposes skills, aliases and IDs.

## Subdirectories and their responsibilities

None.

## How the components work

The loader reads `data/skill_dictionary/build/dictionary_v<version>.json`, verifies its SHA-256 against `build_manifest.json`, checks int32 ID ranges, alias/skill coherence and normalization drift, then exposes lookup by normalized form. No database access.

## Dependencies and interfaces

Consumers: T2 extraction (imports `normalize_surface`), T3 matching prototypes, Gate 3 schema loader design.

## Configuration

None; dictionary and normalization versions are explicit arguments/fields.

## Usage, development and testing instructions

Test with `python -m pytest tests/skills/dictionary -m "not db"`.

## Known limitations and maintenance information

Repository artefacts are canonical in Gate 2; database loading arrives at Gate 3. A version with pending-review aliases must not activate (manifest verdict governs).

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
