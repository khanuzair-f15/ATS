# skills

## Purpose and responsibilities

Track C resume-matching backend components: the versioned skill dictionary
(build artefacts and loader), the pure skill-extraction engine, and
schema-free matching prototypes (cursor codec, IDF weights, scoring shapes,
admission bound). Persistent schema, provenance storage, and ingestion
integration arrive at Gate 3+ under JI-PROMPT-2026-12-08-05 and are not
implemented here yet.

## Files contained in this directory

- `__init__.py` — package marker and scope statement.
- `occurrence_codec.py` — VA delta-varint codec for occurrence skill
  evidence (`job_occurrence.skill_ids_enc` bytea; strict encode/decode,
  NULL vs empty-bytea semantics documented in the module).
- `README.md` — this file.

## Subdirectories and their responsibilities

- `dictionary/` — dictionary build outputs, ID registry, loader, licence
  provenance (Gate 2 workstream T1).
- `extraction/` — pure extraction engine, extraction-state machine, V1
  metric harness inputs (Gate 2 workstream T2).
- `matching/` — cursor codec, IDF weights, scoring-shape reference
  implementations, admission-bound prototype (Gate 2 workstream T3).

## How the components work

The dictionary build (offline, from pinned ESCO v1.2.1 + O*NET 31.0
artefacts) produces versioned dictionary data with immutable JobIndex
int32 IDs. The extraction engine is a pure function from description text
to skill evidence under a pinned dictionary version. Matching prototypes
implement the Gate 1 frozen contract (integer scoring, HMAC cursors with
per-session salt, admission bound) against synthetic corpora until Gate 3
schema and Gate 4 API work land.

## Dependencies and interfaces

- Dictionary artefacts under `data/skill_dictionary/` (repository-canonical).
- No database access in Gate 2 code paths; disposable PostgreSQL only for
  benchmark prototypes.
- Boundaries: no real description capture/derivation/retention without
  documented M23 permission; synthetic fixtures only in Gate 2 tests.

## Configuration

None yet. Dictionary version selection is explicit in code/artefacts.

## Usage, development and testing instructions

Run offline tests with `python -m pytest tests/skills -m "not db"`.
Dictionary build commands are documented in `data/skill_dictionary/README.md`.

## Known limitations and maintenance information

- Wave-1 dictionary curation review status is recorded per artefact;
  a dictionary version with pending-review aliases in included skills must
  not activate.
- Hosted behaviour is not measured; all Gate 2 numbers are disposable or
  synthetic and labelled as such.

## Change history

- 2026-12-08 — Package created at Gate 2 launch (JI-PROMPT-2026-12-08-05,
  Gate 1 accepted: V1/matching accepted; D-2 bands under revision).
- 2026-12-09 — VA workstream 1: `occurrence_codec.py` added (delta-varint
  occurrence evidence codec; schema delta under
  `plans/track-c-resume-matching/c7-gate3-entry/va/schema/`).
