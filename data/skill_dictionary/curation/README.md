# curation

## Purpose and responsibilities

Wave-1 curation evidence: the timed 200-skill pilot (CURATION_PLAN §6), its review queue and adjudication decisions.

## Files contained in this directory

- `pilot_queue.json` — first 200 wave-1 skills with aliases and automated-check flags.
- `pilot_report.json` — pilot timing, flag counts and extrapolated effort model inputs.
- `pilot_decisions.json` — adjudication decisions consumed by the build (excluded generics, reviewed concept keys).
- `PILOT_REPORT.md` — human-readable pilot report with measured/estimated labelling.
- `deferred_onet_wave2.json` — 6,101 O*NET technologies deferred to wave 2 by the wave-1 scope criterion (written by the build).

## Subdirectories and their responsibilities

None.

## How the components work

`scripts/skills/pilot_curation.py` produces the queue and timing; adjudication decisions are recorded in `pilot_decisions.json` and applied on rebuild. Agent single review is recorded honestly; double review by a second independent reviewer remains outstanding for context/merge/coined aliases.

## Dependencies and interfaces

Consumed by `scripts/skills/build_dictionary.py` (review statuses, generic exclusions).

## Configuration

None.

## Usage, development and testing instructions

Run `python scripts/skills/pilot_curation.py` after a build; then rebuild to apply decisions.

## Known limitations and maintenance information

Pilot rates calibrate the effort model; they are agent-workflow timings, not human-curator measurements.

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
