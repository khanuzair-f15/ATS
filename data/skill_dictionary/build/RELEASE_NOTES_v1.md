# Skill dictionary release notes — version 1

Built: 2026-12-08 00:15 UTC (measured, `build_manifest.json`) ·
Dictionary version: 1 · Normalization version: 1 ·
ESCO: 1.2.1 · O*NET Database: 31.0

**Activation verdict: DO NOT ACTIVATE.** All build gates pass, but
32,361 aliases in included skills remain `auto_generated_pending`
(measured). A version with pending-review aliases in included skills
must not activate. See `../curation/PILOT_REPORT.md` for the review
queues and effort estimates.

## Contents (measured)

| Measure | Value |
|---|---:|
| Skills total | 6,309 |
| — ESCO-derived (`cc_by_4_0`) | 4,040 |
| — O*NET-derived (`onet_cc_by_4_0`) | 2,198 |
| — Cross-source merged (`cc_by_4_0+onet_cc_by_4_0`) | 51 |
| — JobIndex-coined (`jobindex_original`) | 20 |
| Aliases total | 32,576 |
| — ngram | 31,674 |
| — token | 673 |
| — context_required | 227 |
| — exact_case_sensitive | 2 |
| Aliases pending review | 32,361 |
| Aliases single-reviewed | 215 |
| Aliases double-reviewed | 0 |
| Upstream mapping rows (incl. segregation audit rows) | 6,828 |
| Stoplist forms | 7 |
| ID registry entries issued | 11,952 |

Artefact hashes (measured, from `build_manifest.json`):
`dictionary_v1.json` SHA-256
`3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e`
(21,661,302 bytes); `id_registry.json` SHA-256
`dabc05461676b589e5b17bcb6d7aa774d0c972a4392c6eca6b1098536e6f8d8e`
(2,558,410 bytes). The loader verifies the dictionary hash against the
manifest before exposing skills or aliases.

## Build gates Q1–Q6 (measured)

| Gate | Result | Meaning |
|---|---:|---|
| Q1 | 0 | Share-alike/segregated content behind visible skills |
| Q2 | 0 | Visible skills lacking an included provenance row under an allowed licence |
| Q3 | 0 | Included mappings pointing outside the visible skill set |
| Q4 | 454 | Transversal skills excluded (audit count; must be > 0) |
| Q5 | 0 | ISCO-derived content included |
| Q6 | 0 | Multi-skill normalized forms with any row not `context_required` |

`gates_pass: true` (measured).

## Sources and selection (measured)

- ESCO v1.2.1 Skills pillar harvested via the official ESCO API:
  13,485 skills. Segregation flagged 454 transversal (CC BY-SA,
  excluded) and 14 by the ISCO label screen (excluded), leaving 12,958
  candidates. Wave 1 includes 4,091 ESCO skills: all 553 ICT-branch
  candidates (ISCED-F 06 subtree plus S-group computer/ICT concepts;
  exact branch URIs in `build_manifest.json`), all 51 cross-source
  merge counterparts, and cross-domain skills meeting the synthetic
  frequency threshold (df ≥ 5).
- O*NET Database 31.0 Software Skills: 8,753 distinct technologies.
  Wave 1 includes 2,652 (≥2 occupation linkages OR Hot Technology OR
  In Demand); 6,101 are deferred to wave 2
  (`../curation/deferred_onet_wave2.json`); 403 generic category
  phrases were excluded after pilot adjudication.
- Cross-source merges: 51 (unique normalized-label matches between an
  ESCO preferred/alternative label and an O*NET technology name; one
  JobIndex ID with two mapping rows). One ambiguous multi-match was
  not merged.
- JobIndex-coined skills: 20, covering the transversal gap with
  JobIndex-original wording (CURATION_PLAN option (b)). No ESCO
  transversal text was reproduced and no ISCO-derived content is
  included; per-skill provenance is recorded in the mapping rows.

## Frequency basis (honest labelling)

No permitted real calibration captures exist yet (M23: 0 classes
permitted), so wave-1 frequency selection uses dictionary-internal
signals through a seeded synthetic corpus (3,000 synthetic postings,
seed 20261208). Synthetic frequencies are **not** real-corpus evidence
and must be re-frozen against the W2 calibration split once
M23-permitted captures exist. ICT-branch inclusion does not use a
synthetic df gate (branch membership is the technology-scope
criterion); the synthetic threshold applies to the cross-domain track
only.

## Changes made to source material (CC BY indication)

JobIndex has modified the ESCO and O*NET source material as follows;
per-entry detail is in the upstream mapping rows of
`dictionary_v1.json` (source, source version, upstream concept ID,
upstream label, hierarchy path, modification type, licence):

- **Selection:** only the wave-1 subsets above are included; excluded
  and deferred concepts are recorded as audit/deferred rows, not
  silently dropped.
- **Identifiers:** every skill carries a JobIndex-owned immutable
  int32 ID from the append-only registry; upstream concept IDs are
  provenance only.
- **Labels:** display labels are upstream preferred labels, with
  disambiguation suffixes (for example "(computer programming)",
  trailing "software") stripped into a base alias form for matching;
  the upstream label is preserved in the mapping row.
- **Merges:** 51 ESCO↔O*NET concept pairs merged into single skills.
- **Aliases:** JobIndex adds surface forms for matching — ESCO
  alternative labels (25,847 alias rows), curated abbreviations,
  version forms (for example `python 3`, `c++17`), qualified forms for
  ambiguous names, hyphen and -ization/-isation variants. Alias
  match modes follow the CURATION_PLAN §3.2 ambiguity dispositions
  (bare `go`/`c`/`r` stoplisted; `Go`/`R` exact-case-sensitive;
  java/javascript token-boundary disjoint; watchlist names
  context-required).
- **Normalization:** alias keys use normalization_version 1
  (`../NORMALIZATION_SPEC.md`): Unicode NFKC, case-fold,
  hyphen/underscore → space, punctuation table preserving `c++`, `c#`
  and `.net` as single tokens.

Attribution: `THIRD-PARTY-NOTICES.md` (repository root) and
`../credits/CREDITS.md`. This service uses the ESCO classification of
the European Commission. O*NET® is a trademark of USDOL/ETA.

## Known limitations

- **Not activatable** (above). Double review by a second independent
  reviewer is outstanding for 467 aliases in the double-review union
  plus 7 stoplist forms; routine-alias QA sampling is outstanding.
- Transversal classification is hierarchy-based (transversal scheme,
  transversal reuse level, or transversal hierarchy ancestry).
  `broaderSkill` ancestry alone does not flag a skill, because most
  occupation-specific skills sit under generic transversal parents
  without belonging to the transversal hierarchy; the classification
  evidence per concept is the mapping row's `upstream_hierarchy_path`.
- The ISCO screen is label-based (occupation-title suffix patterns);
  no ISCO reference data was ingested by design, so the screen cannot
  detect ISCO-derived wording that does not match those patterns.
  Q5 = 0 is measured against this screen, not against an ISCO
  reference corpus.
- ESCO was harvested through the official API because the portal file
  download requires an e-mailed link; stored records are trimmed to
  English labels and build-consumed link types (see
  `../upstream/provenance/ESCO_PROVENANCE.md`).
- The ID registry in this artefact is the first published allocation.
  During development the registry was restarted before any report,
  commit or consumer existed (defective partial harvest, then
  over-broad transversal propagation, then pre-tuning thresholds);
  no consumer ever saw the earlier IDs. From this artefact onward the
  registry is append-only: IDs are never reused or renumbered, and
  IDs of skills later excluded remain issued.
- Hosted behaviour is not measured; no hosted system was accessed.
  Storage figures are local file bytes.

## Verification

Offline tests (`python -m pytest tests/skills/dictionary -m "not db"`),
Ruff and Mypy results are recorded in the Gate 2 T1 report to the
Track C coordinator. The loader (`src/jobindex/skills/dictionary/`)
verifies the manifest SHA-256, int32 ID range, and alias
normalization drift before exposing the dictionary.
