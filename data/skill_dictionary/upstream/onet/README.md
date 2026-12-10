# upstream/onet

## Purpose and responsibilities

O*NET Database 31.0 downloadable text files (Technology Skills). In 31.0 the Technology Skills file is named Software Skills.

## Files contained in this directory

- `db_31_0_text.zip` — pinned downloadable database package as fetched.
- `Software Skills.txt` — extracted Technology/Software Skills table (UTF-8 TSV).
- `Software Skills.txt.gz` — compressed copy of the extracted table.

## Subdirectories and their responsibilities

None.

## How the components work

Downloaded by `scripts/skills/download_upstream.py` from `https://www.onetcenter.org/dl_files/database/db_31_0_text.zip`; the build reads `Software Skills.txt` (columns: O*NET-SOC Code, Workplace Example, Element ID, Element Name, Hot Technology, In Demand).

## Dependencies and interfaces

USDOL/ETA O*NET data, CC BY 4.0. O*NET® is a trademark of USDOL/ETA. Downloadable database files only; no OnLine content.

## Configuration

None.

## Usage, development and testing instructions

Consumed by `scripts/skills/build_dictionary.py`. Distinct technologies are counted at build time from Workplace Example values.

## Known limitations and maintenance information

Occupation codes appear in the raw file as linkage keys only; no occupation concepts enter the dictionary.

## Change history

- 2026-12-08 — Created at Gate 2 workstream T1 (JI-PROMPT-2026-12-08-05).
