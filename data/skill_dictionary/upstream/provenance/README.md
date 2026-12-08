# upstream/provenance

## Purpose and responsibilities

Download provenance records (W5 template) and licence snapshots for the pinned upstream artefacts.

## Files contained in this directory

- `download_provenance.json` — machine-readable provenance: URLs, dates, byte sizes, SHA-256 per file.
- `ESCO_PROVENANCE.md` — ESCO v1.2.1 provenance record.
- `ONET_PROVENANCE.md` — O*NET 31.0 provenance record.

## Subdirectories and their responsibilities

- `licence_snapshots/` — retrieved licence/notice pages with hashes.

## How the components work

Written by `scripts/skills/download_upstream.py` at download time; the Markdown records restate the JSON for reviewers.

## Dependencies and interfaces

Supports the M4/§6 licence checklist in `THIRD-PARTY-NOTICES.md`.

## Configuration

None.

## Usage, development and testing instructions

Verify by recomputing SHA-256 of the upstream files and comparing with `download_provenance.json`.

## Known limitations and maintenance information

Provenance proves what was fetched, not licence interpretation; licence texts are the snapshots plus the linked CC BY 4.0 deed.

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
