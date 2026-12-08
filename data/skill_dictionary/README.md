# skill_dictionary

## Purpose and responsibilities

Repository-canonical skill dictionary for Track C resume matching
(JI-PROMPT-2026-12-08-05, Gate 2 workstream T1): pinned upstream
artefacts, the built versioned dictionary with immutable JobIndex int32
IDs, segregation (licence) verification, curation evidence and extractor
handoffs. No database access; Gate 3 loads these artefacts into the
schema frozen at Gate 1.

## Files contained in this directory

- `README.md` — this file.
- `NORMALIZATION_SPEC.md` — frozen alias normalization spec
  (normalization_version 1), implemented by
  `src/jobindex/skills/dictionary/normalize.py` and imported by T2.

## Subdirectories and their responsibilities

- `upstream/` — pinned ESCO v1.2.1 and O*NET 31.0 artefacts plus
  download provenance and licence snapshots.
- `build/` — built dictionary artefact, append-only ID registry, build
  manifest with Q1–Q6 gate results, release notes.
- `handoffs/` — T2 extractor inputs: boilerplate stoplist, negation
  cues, context rules, ambiguity dispositions.
- `credits/` — accessible attribution text for the dictionary.
- `curation/` — timed 200-skill pilot queue, report, adjudication
  decisions and the deferred O*NET wave-2 list.

## How the components work

`scripts/skills/download_upstream.py` fetches the pinned upstreams and
records provenance. `scripts/skills/build_dictionary.py` classifies
segregation (transversal CC BY-SA and ISCO-derived concepts excluded as
audit rows), applies wave-1 curation, generates aliases with ambiguity
dispositions, allocates immutable IDs and runs gates Q1–Q6.
`scripts/skills/pilot_curation.py` runs the timed 200-skill pilot.
`src/jobindex/skills/dictionary/loader.py` loads the artefact and
verifies the manifest hash.

Frequency basis: no permitted real calibration captures exist yet (M23:
0 classes permitted), so wave-1 frequency uses dictionary-internal
signals through a seeded synthetic corpus, labelled as such everywhere.
Synthetic frequencies are not real-corpus evidence.

## Dependencies and interfaces

- ESCO v1.2.1 Skills pillar (CC BY 4.0; transversal hierarchy CC BY-SA
  excluded) and O*NET Database 31.0 Software Skills (CC BY 4.0) — see
  `THIRD-PARTY-NOTICES.md` at the repository root.
- Consumers: T2 extraction engine (aliases, handoffs, normalization),
  T3 matching prototypes (IDs, labels), Gate 3 schema loader.

## Configuration

None. Dictionary version and normalization version are explicit in the
artefacts and build manifest.

## Usage, development and testing instructions

- Download: `python scripts/skills/download_upstream.py`
- Build: `python scripts/skills/build_dictionary.py`
- Pilot: `python scripts/skills/pilot_curation.py`
- Tests: `python -m pytest tests/skills/dictionary -m "not db"`

## Known limitations and maintenance information

- A dictionary version with pending-review aliases in included skills
  must not activate; the build manifest states the pending count and
  activation verdict.
- ESCO file download via the portal requires an e-mailed link; the
  official ESCO API route was used for v1.2.1 (see provenance record).
- Wave-1 frequency thresholds are synthetic-basis and must be
  re-frozen against the W2 calibration split once M23-permitted
  captures exist.

## Change history

- 2026-12-08 — Tree created at Gate 2 T1: upstream downloads, wave-1
  build, pilot, handoffs, credits (JI-PROMPT-2026-12-08-05).
