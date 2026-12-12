# scripts/skills

## Purpose and responsibilities

Dictionary build tooling for Gate 2 workstream T1: upstream download, dictionary build with Q1–Q6 gates, and the timed curation pilot.

## Files contained in this directory

- `download_upstream.py` — fetch pinned ESCO v1.2.1 (official API) and O*NET 31.0 files; write provenance and licence snapshots.
- `build_dictionary.py` — segregation classification, wave-1 curation, alias generation, ID allocation, gates, manifest and handoffs.
- `provision_dictionary_v1.py` — materialize canonical dictionary v1 from preserved gz.b64 wrapper, hash-verified fail-closed (clean-checkout/CI provisioning; not activation).
- `pilot_curation.py` — timed 200-skill pilot checks and review queue.

## Subdirectories and their responsibilities

None.

## How the components work

Stdlib-only Python scripts run from the repository root. The build imports the normalization reference implementation from `src/jobindex/skills/dictionary/`. No database access anywhere in this folder.

## Dependencies and interfaces

Inputs under `data/skill_dictionary/upstream/`; outputs under `data/skill_dictionary/build/`, `handoffs/` and `curation/`.

## Configuration

Build constants (synthetic corpus seed/size, frequency thresholds) are at the top of `build_dictionary.py` and recorded in the build manifest.

## Usage, development and testing instructions

Run in order: download, build, pilot, rebuild. Verify with `python -m pytest tests/skills/dictionary -m "not db"`, Ruff and Mypy on `src/jobindex/skills/dictionary`.

## Known limitations and maintenance information

Frequency basis is dictionary-internal + synthetic (M23); thresholds must be re-frozen against real calibration data when permitted captures exist.

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
