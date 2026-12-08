# Third-Party Notices

JobIndex's skill dictionary is a derived work built by JobIndex from the third-party
classifications listed below. JobIndex assigns its own immutable skill identifiers,
selects and curates entries, adapts labels, adds aliases, merges and splits concepts,
and computes corpus statistics (rarity weights) itself. Per-entry provenance —
upstream source, source version, upstream concept identifier, upstream label,
modification type and licence — is recorded in the dictionary's upstream mapping
table and summarised in the dictionary release notes for each dictionary version
(see "Changes" below).

## ESCO — European Skills, Competences, Qualifications and Occupations

This service uses the ESCO classification of the European Commission.

Skill labels and concepts in the JobIndex skill dictionary are derived in part from
**ESCO version 1.2.1**, published by the European Commission
(https://esco.ec.europa.eu). ESCO content owned by the European Union is licensed
under the Creative Commons Attribution 4.0 International (CC BY 4.0) licence
(https://creativecommons.org/licenses/by/4.0/), under Commission Decision
2011/833/EU on the reuse of Commission documents. See the ESCO copyright notice:
https://esco.ec.europa.eu/en/copyright-notice-esco-skills-competences

Changes made by JobIndex to ESCO material are indicated in "Changes" below and
recorded per entry in the dictionary's upstream mapping table. Use of ESCO material
does not imply endorsement by the European Commission.

Excluded from the JobIndex dictionary: the ESCO transversal skills hierarchy (which
is based in part on Bertelsmann Stiftung competence cards licensed CC BY-SA 4.0) is
not included; no ISCO-08 codes or titles are carried; ESCO occupation concepts are
not included. Only the ESCO Skills & Competences pillar is used as a seed source.

ESCO states that its skill hierarchy is partially based on O*NET and the Canadian
Skills and Knowledge Checklist; see the ESCO copyright notice.

## O*NET Database — Technology Skills

This page includes information from the O*NET 31.0 Database by the U.S. Department
of Labor, Employment and Training Administration (USDOL/ETA). Used under the
CC BY 4.0 license (https://creativecommons.org/licenses/by/4.0/). O*NET® is a
trademark of USDOL/ETA. JobIndex has modified all or some of this information.
USDOL/ETA has not approved, endorsed, or tested these modifications.

Technology skill entries in the JobIndex skill dictionary are derived in part from
the Technology Skills data in the downloadable O*NET 31.0 Database files
(https://www.onetcenter.org/license_db.html). Only downloadable database files were
used; no O*NET Career Exploration Tools content and no other O*NET website content
is included. In O*NET 31.0 the Technology Skills file is named Software Skills.

## Changes

JobIndex has modified the source material above as follows:

- **Selection:** only a curated subset of each source is included (technology and
  common cross-domain skills in dictionary version 1; later versions expand by
  documented waves).
- **Identifiers:** every skill carries a JobIndex-owned immutable identifier;
  upstream concept identifiers are retained only as provenance in the mapping table.
- **Labels:** some labels are adapted for display (capitalisation, disambiguation,
  shortening); the upstream label is preserved in the mapping table.
- **Merges and splits:** some upstream concepts are merged into one JobIndex skill
  or split into several; each case is recorded with its modification type.
- **Aliases:** JobIndex adds its own surface-form aliases (synonyms, abbreviations,
  spelling and punctuation variants) for matching; these are JobIndex curation, not
  upstream content.
- **Weights:** rarity weights are JobIndex-computed corpus statistics, not upstream
  data.
- **JobIndex-coined entries:** a small number of skills are coined by JobIndex with
  JobIndex-written labels and no upstream text; these are marked as JobIndex-original
  in the mapping table.

A per-version list of changes is published in the dictionary release notes
([data/skill_dictionary/build/RELEASE_NOTES_v1.md](data/skill_dictionary/build/RELEASE_NOTES_v1.md)),
and the complete per-entry change record is the upstream mapping in the dictionary
build artefact (`data/skill_dictionary/build/dictionary_v1.json`).

Dictionary version: 1 · ESCO version: 1.2.1 · O*NET Database version: 31.0 ·
Seed retrieved: 2026-12-08
