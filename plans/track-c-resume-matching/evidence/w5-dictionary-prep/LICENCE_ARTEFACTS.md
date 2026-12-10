# Licence Artefacts — Gate 1 Drafts (W5)

**Prompt:** JI-PROMPT-2026-12-08-05 · **Decision:** D-3 (ESCO v1.2.1 + O*NET technology
skills seed, licence-verified) · **Requirements:** M4, §6 licence acceptance items (a)–(e)
**Status:** DRAFT for Gate 1 freeze. Placeholders in `<angle brackets>` are filled from
the download provenance record at Gate 2. No dictionary data has been downloaded.

Evidence reporting, not legal advice. Licence facts per prompt §2.4, re-confirmed
2026-12-08 against the official pages cited there (see README.md in this folder).

---

## 1. NOTICE / THIRD-PARTY-NOTICES draft

Proposed repository location: `THIRD-PARTY-NOTICES.md` at repository root, with a
pointer from `README.md` (§2 below) and from the dictionary folder README (M20).
The text between the horizontal rules is the draft file content.

---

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

## O*NET Database — Technology Skills

This page includes information from the O*NET <31.0> Database by the U.S. Department
of Labor, Employment and Training Administration (USDOL/ETA). Used under the
CC BY 4.0 license (https://creativecommons.org/licenses/by/4.0/). O*NET® is a
trademark of USDOL/ETA. JobIndex has modified all or some of this information.
USDOL/ETA has not approved, endorsed, or tested these modifications.

Technology skill entries in the JobIndex skill dictionary are derived in part from
the Technology Skills data in the downloadable O*NET <31.0> Database files
(https://www.onetcenter.org/license_db.html). Only downloadable database files were
used; no O*NET Career Exploration Tools content and no other O*NET website content
is included.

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
<release-notes link>, and the complete per-entry change record is the upstream
mapping table summary <changes-list link>.

Dictionary version: <N> · ESCO version: 1.2.1 · O*NET Database version: <31.0> ·
Seed retrieved: <YYYY-MM-DD>

---

### 1.1 Drafting notes (not part of the file)

- The O*NET block follows the official modified-use structure verbatim, with
  "JobIndex" substituted for "[Your name or company]" and the version number filled
  at download (O*NET requires the version in attribution; 31.0 is current at
  2026-12-08 and is the expected pin per D-3(b), recorded finally in the provenance
  record).
- The ESCO service acknowledgement sentence is included per §6(a). Its verification
  limit (Handbook-sourced, not on the copyright-notice page itself) is recorded in
  this folder's README.md and prompt §2.4.
- "Changes" satisfies the CC BY 4.0 "indicate if changes were made" element for both
  sources and O*NET's recommendation of a changes-list link. The two link targets
  are Gate 1/product decisions (see §6 open items): repository release notes are
  available immediately; a public changes page is a product-surface decision.
- Trademark discipline (internal rule for all JobIndex copy): "O*NET" is used as an
  adjective with a generic noun ("O*NET data", "O*NET Database"), never as a noun or
  verb, never possessive or plural; the ® symbol is shown at first prominent use;
  no O*NET logo is used (no logo grant).
- ESCO's own attribution chain: the ESCO copyright notice states the ESCO skill
  hierarchy is partially based on O*NET and the Canadian Skills and Knowledge
  Checklist. JobIndex takes ESCO material from the European Commission under
  CC BY 4.0; the notice above credits ESCO as the source. Whether to add a
  transparency sentence naming ESCO's stated bases is a Gate 1 decision (draft
  sentence available: "ESCO states that its skill hierarchy is partially based on
  O*NET and the Canadian Skills and Knowledge Checklist; see the ESCO copyright
  notice.").

## 2. README credits block draft

For the repository `README.md` (credits/acknowledgements section) and the dictionary
folder README. Short form; full text lives in `THIRD-PARTY-NOTICES.md`.

> ## Skill dictionary credits
>
> The JobIndex skill dictionary is derived from **ESCO v1.2.1** (European
> Commission; CC BY 4.0) and the **O*NET <31.0> Database** Technology Skills data
> (U.S. Department of Labor, Employment and Training Administration (USDOL/ETA);
> CC BY 4.0), with JobIndex selection, identifier assignment, label adaptation,
> merging/splitting and alias curation. This service uses the ESCO classification
> of the European Commission. O*NET® is a trademark of USDOL/ETA. USDOL/ETA has
> not approved, endorsed, or tested these modifications. Full attribution, licence
> links and change records: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## 3. Product credits-page placement specification

Minimum per §6(a): a product credits page. This specification freezes the minimum;
anything beyond it is a named Gate 1 / product decision.

### 3.1 Placement (minimum)

1. A dedicated credits page (suggested route `/credits`) containing the full §1
   attribution blocks, licence links, version pins and the changes-list link.
2. A site-footer link ("Credits" or "Data credits") on every page, so the credits
   page is reachable in one click from anywhere, including the matching UI.
3. A "Skill data credits" link adjacent to the skill picker and to match results
   (the surfaces that present dictionary-derived content), reaching the credits page
   in one click.
4. The credits page is linked from the public API documentation for
   `GET /api/skills` and `POST /api/match`.
5. Attribution is never carried only inside terms-of-service text.

### 3.2 Content and maintenance

- Single source of truth: the credits page is generated from (or checked against)
  `THIRD-PARTY-NOTICES.md` at each dictionary release; the two must not drift.
- The page shows the current `dict_version`, ESCO version and O*NET version, and a
  "last updated" date tied to the dictionary release.
- The changes-list link points to the current dictionary release notes (public
  target decided at Gate 1/product stage; until a public page exists, the link
  target is the repository release-notes file for the private phase).
- Machine-readable attribution (Gate 1 decision, recommended): the dictionary
  version endpoint (O3) returns `credits` fields — source names, versions, licence
  identifiers and the credits-page URL — so API consumers inherit correct
  attribution.

### 3.3 Decisions left to Gate 1 / product (not silently adopted)

- Footer-only vs footer + matching-UI link prominence (minimum above includes both;
  reducing to footer-only would fall below this draft's minimum and needs Uzair's
  explicit acceptance).
- Whether the ESCO service acknowledgement sentence also appears on the matching
  UI surface itself, beyond the credits page.
- Public changes-list target (product page vs repository file) once the product is
  public.

## 4. Release-notes change-indication template

One entry per `dict_version`, published with the dictionary build artefact. This is
the CC BY "changes indicated" record at version granularity; the mapping table is
the per-entry record.

```markdown
## Skill dictionary v<N> — <YYYY-MM-DD>

- Upstream pins: ESCO 1.2.1 (retrieved <date>, provenance record <id>);
  O*NET Database <31.0> Technology Skills (retrieved <date>, provenance record <id>).
- Skills: <X> active (<A> added, <R> retired, <M> merged into successors;
  full ID lists in build artefact <link>).
- Aliases: <Y> active surface forms (<B> added, <C> retired).
- Modifications this version: <selection changes / label adaptations / merges /
  splits / alias additions — counts per modification_type, mirroring the mapping
  table>.
- Segregation verification: share-alike / ISCO-derived entries in this version: 0
  (verification queries Q1–Q5, SCHEMA_DRAFT.md §7; run <date>, result <pass/fail>).
- Weights: rarity weights recomputed as weights_epoch <E> over <J> eligible jobs
  (formula <formula_version>); previous epoch <status>.
- Convergence: occurrences on older dictionary versions re-extract on normal
  refresh under the M19 skip rule; estimated convergence <bound under stated
  assumptions> (M25).
- Attribution: THIRD-PARTY-NOTICES.md updated to v<N> pins; credits page
  regenerated <date>.
```

## 5. Download provenance record template

Created at authorized download time (Gate 2), one record per source dataset.
Template only — nothing has been downloaded.

```markdown
# Download provenance record — <ESCO v1.2.1 | O*NET Database 31.0>

- Source: <European Commission (ESCO) | USDOL/ETA via O*NET Resource Center>
- Dataset: <ESCO Skills & Competences pillar download | O*NET Database downloadable
  files — Technology Skills>
- Version pinned: <1.2.1 | 31.0>
- Download URL(s): <exact URL per file>
- Downloaded: <YYYY-MM-DD HH:MM UTC> by <operator/agent>
- Files (name, bytes, SHA-256):
  - <file> — <bytes> — <sha256>
- Licence snapshot: licence page <URL>, retrieved <date>, saved snapshot
  <repo path>, snapshot SHA-256 <hash>; licence: CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/)
- Scope confirmation: <ESCO: Skills pillar only; transversal hierarchy and
  occupation pillar excluded at ingest | O*NET: downloadable database files only;
  no OnLine scraping; no Career Exploration Tools content>
- Developer registration: <O*NET: skipped — optional, D-3(e) | ESCO: n/a>
- Stored at: <repo path / artefact location>
- Consumed by: dictionary build <build id / dict_version>, build manifest SHA-256
  <hash>
- Verification: file hashes re-checked <date>; record checked by <name>
```

## 6. M4 / §6(a)–(e) compliance checklist (Gate 1-ready)

| Requirement | Draft artefact | Status |
|---|---|---|
| M4: NOTICE/THIRD-PARTY-NOTICES with both attribution texts, versions, licence links | §1 draft (both blocks, CC BY 4.0 links, version pins) | Draft ready; version/date placeholders fill at Gate 2 |
| M4: README credits | §2 draft block | Draft ready |
| M4 + §6(a): product credits placement decision (credits page minimum) | §3 specification | Minimum specified; prominence decisions open for Gate 1 |
| M4: mapping-table provenance fields (source, source version, upstream concept id, upstream label, JobIndex int32 id, modification type, licence) | SCHEMA_DRAFT.md `skill_upstream_mapping` | Draft ready |
| M4 + §6(b): version pins (ESCO v1.2.1; O*NET pinned at download, 31.0 current) | §1, §5 template | Pins recorded; O*NET finalised at download |
| M4: download provenance record at authorized download time | §5 template | Template ready; created in Gate 2 |
| M4: release-notes change indication | §4 template | Draft ready |
| §6(c): transversal CC BY-SA subset excluded | §1 exclusion statement; SCHEMA_DRAFT.md segregation flag + verification queries; CURATION_PLAN.md §5 | Draft ready |
| §6(d): no ISCO-08 codes/titles carried | §1 exclusion statement; schema carries no ISCO code column | Draft ready |
| §6(e): O*NET developer registration skipped | §5 template field | Recorded |
| O*NET recommendation: changes-list link | §1 "Changes" + §3.2 | Draft ready; public target open |
| CC BY 4.0: licence link provided | §1, §2, §3 | Draft ready; repo licence-text snapshot is an open Gate 1 item |

## 7. Open items for Gate 1

1. Credits placement prominence beyond the §3.1 minimum (footer + matching-UI
   links drafted; any reduction needs explicit acceptance).
2. ESCO service acknowledgement on the matching UI surface vs credits page only.
3. ESCO attribution-chain transparency sentence (O*NET / Canadian glossary bases)
   in or out of the NOTICE.
4. Licence-text archiving: link-only (drafted) vs full CC BY 4.0 text snapshot in
   the repository (recommended for audit durability; snapshot hash then recorded in
   the provenance record).
5. Public changes-list link target (product page vs repository file) and its
   ownership (Track F/product surface).
6. Machine-readable `credits` fields on the dictionary version endpoint (O3).
