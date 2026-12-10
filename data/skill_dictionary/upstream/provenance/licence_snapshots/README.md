# licence_snapshots

## Purpose and responsibilities

Retrieved snapshots of the licence and version pages governing the pinned upstreams, kept for audit durability.

## Files contained in this directory

- `esco_copyright_notice.html` — ESCO Skills & Competences copyright notice.
- `esco_versions.html` — ESCO versions page (v1.2.1 latest full version evidence).
- `onet_license_db.html` — O*NET Database Content License (31.0).
- `cc_by_4.0_legalcode.html` — CC BY 4.0 legal code.

## Subdirectories and their responsibilities

None.

## How the components work

Fetched by `scripts/skills/download_upstream.py`; URLs, byte sizes and SHA-256 are in `../download_provenance.json`.

## Dependencies and interfaces

Reference only; the operative attribution text is `THIRD-PARTY-NOTICES.md`.

## Configuration

None.

## Usage, development and testing instructions

Read directly; refresh only with a new upstream download.

## Known limitations and maintenance information

Snapshots are point-in-time retrievals (2026-12-08 IST); upstream pages may change afterwards.

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
