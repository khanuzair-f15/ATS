# upstream

## Purpose and responsibilities

Pinned third-party source artefacts for the skill dictionary build, kept byte-faithful to the official downloads with full provenance.

## Files contained in this directory

- `README.md` — this file.
- `WIP_PRESERVATION_NOTE_2026-12-08.md` — coordinator WIP preservation note from the earlier checkpoint; superseded for T1 status by the completed provenance records and Gate 2 T1 report (kept as preservation history).

## Subdirectories and their responsibilities

- `esco/` — ESCO v1.2.1 Skills-pillar harvest (official API).
- `onet/` — O*NET Database 31.0 downloadable text files.
- `provenance/` — download provenance records and licence snapshots.

## How the components work

Written by `scripts/skills/download_upstream.py`; read by `scripts/skills/build_dictionary.py`. Nothing here is hand-edited.

## Dependencies and interfaces

Official sources only: ec.europa.eu ESCO API and onetcenter.org. Licences CC BY 4.0 (ESCO transversal hierarchy CC BY-SA 4.0 is excluded at build ingest, never from this raw record).

## Configuration

None.

## Usage, development and testing instructions

Re-run `python scripts/skills/download_upstream.py` to refresh; hashes in `provenance/download_provenance.json` must then be re-recorded.

## Known limitations and maintenance information

Raw artefacts are inputs, not the dictionary; segregation classification happens in the build, so transversal concepts present here never reach the built dictionary (gate Q1/Q4).

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
