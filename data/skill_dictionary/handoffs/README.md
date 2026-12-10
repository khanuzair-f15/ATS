# handoffs

## Purpose and responsibilities

Dictionary-side inputs handed to the T2 extraction workstream: boilerplate stoplist, negation cues, context rules and ambiguity dispositions.

## Files contained in this directory

- `boilerplate_stoplist.json` — EEO/benefits/company/process boilerplate phrases (seed).
- `negation_cues.json` — negation cue list with the no-evidence-inside-negation-scope contract.
- `context_rules.json` — context-rule neighbour lists and windows for `context_required` aliases.
- `ambiguity_dispositions.json` — watchlist dispositions, qualified forms and the alias stoplist.

## Subdirectories and their responsibilities

None.

## How the components work

Written by `scripts/skills/build_dictionary.py` from the CURATION_PLAN §3.2/§3.3 dispositions. T1 owns the dispositions and neighbour lists as data; T2 owns rule implementation, segmentation and negation-scope semantics.

## Dependencies and interfaces

Consumed by T2 extraction design and its unit tests per failure class.

## Configuration

None; versions are fields of each file.

## Usage, development and testing instructions

T2 reads these files at dictionary load; changes require a dictionary rebuild and version bump.

## Known limitations and maintenance information

Boilerplate seed is a starting list, not measured coverage; calibration false positives route here or to `context_required` in later versions.

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
