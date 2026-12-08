# build

## Purpose and responsibilities

Built skill-dictionary artefacts: the versioned dictionary, the append-only ID registry, the build manifest with Q1–Q6 gate results, and release notes.

## Files contained in this directory

- `dictionary_v1.json` — skills, aliases, upstream mappings (including segregation audit rows), stoplist, counts, gates.
- `id_registry.json` — append-only int32 ID allocation registry with per-ID provenance.
- `build_manifest.json` — artefact SHA-256s, counts, gate results, activation verdict, frequency-basis labelling.
- `RELEASE_NOTES_v1.md` — per-version change indication (CC BY changes record).

## Subdirectories and their responsibilities

None.

## How the components work

Produced by `scripts/skills/build_dictionary.py`. IDs are allocated append-only from `id_registry.json` (max issued + 1) and never reused; the loader verifies `dictionary_v1.json` against the manifest hash before exposing skills/aliases.

## Dependencies and interfaces

Consumers: `src/jobindex/skills/dictionary/loader.py`, T2 extraction, T3 matching prototypes, Gate 3 schema loader.

## Configuration

None; `dict_version` and `normalization_version` are fields of the artefacts.

## Usage, development and testing instructions

Rebuild with `python scripts/skills/build_dictionary.py`; verify with `python -m pytest tests/skills/dictionary -m "not db"`.

## Known limitations and maintenance information

v1 is not activatable while pending-review aliases remain in included skills (see manifest activation verdict). Storage figures for these artefacts are file bytes, not hosted measurements.

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
