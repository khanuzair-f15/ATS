# upstream/esco

## Purpose and responsibilities

ESCO v1.2.1 Skills & Competences pillar artefacts harvested from the official ESCO web-service API.

## Files contained in this directory

- `esco_skills_v1.2.1.jsonl.gz` — one JSON object per skill concept (English labels and links used by the build).
- `esco_concepts_v1.2.1.jsonl.gz` — hierarchy/group concepts walked from the skills and transversal-groups schemes.
- `esco_taxonomies_v1.2.1.json` — concept-scheme taxonomy records.

## Subdirectories and their responsibilities

None.

## How the components work

Harvested by `scripts/skills/download_upstream.py` via `https://ec.europa.eu/esco/api/search?type=skill&full=true` pagination plus concept/taxonomy walks. The portal CSV download requires an e-mailed link, so the official API route was used; v1.2.1 is the latest full version per the ESCO versions snapshot in `../provenance/licence_snapshots/`.

## Dependencies and interfaces

European Commission ESCO, CC BY 4.0 under Commission Decision 2011/833/EU. Occupation pillar not ingested; no ISCO codes or titles stored.

## Configuration

None.

## Usage, development and testing instructions

Consumed by `scripts/skills/build_dictionary.py`. Do not hand-edit; re-download instead.

## Known limitations and maintenance information

API serves the current dataset; pin evidence is the versions-page snapshot plus the recorded harvest total and hashes. Transversal concepts are present here as segregation audit evidence and are excluded by the build.

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
