# Critical review set — definition and composition

## Set definition (verified against dictionary v1 artefacts)

The 467-alias critical set is the union of four classes:

1. `context_required` aliases (227),
2. `exact_case_sensitive` aliases (2),
3. aliases of cross-source-merged skills (51 skills, 224 aliases),
4. aliases of JobIndex-coined skills (20 skills, 22 aliases).

Union size computed from `data/skill_dictionary/build/dictionary_v1.json`:
**467** (overlaps: 6 context_required∩merge, 1 context_required∩coined,
1 exact∩merge). This matches the Gate 2 figure exactly; no alias was added
or removed by judgement.

## Per-alias evidence carried in `critical_aliases_467.json`

Surface form + normalized form; skill id/label; critical classes; match
mode; context rule reference; ambiguity class (watchlist product-context /
tech-neighbour, qualified-form base, multi-skill form, single-skill form);
all skill ids sharing the form (Q6); slash-compound flag; alias source/type;
v1 review status; skill source class; concept key; full provenance from
`mappings` (source, version, upstream label/concept id, licence,
modification type, segregation flag, curation decision note); frequency
basis statement; count of synthetic postings containing the form
(synthetic only — 427 of 467 forms occur in 0 of 1,295 synthetic postings,
so synthetic frequency must not drive dispositions).

## Composition (measured)

- Ambiguity classes: single-skill form 246; multi-skill form 200;
  qualified-form base 10; product-context 6; tech-neighbour 5.
- 208 aliases share their normalized form with ≥1 other skill (Q6 context
  surface). 8 aliases are slash-compounds.

## Named findings reviewers must disposition explicitly

1. **Python dual skill (Q6).** Form `python` maps to two skills:
   1967 `Python` (O*NET, jobindex_curated canonical) and 5534
   `Python (computer programming)` (ESCO alt-label synonym). Both are
   `context_required` / tech-neighbour. This pair is the one ambiguous
   merge deliberately not merged in v1 (`ambiguous_merges_not_merged: 1`).
   Reviewers choose: merge into one skill, keep both under the
   ambiguous-form rule, or retire one alias — with evidence.
2. **Slash-compounds (8 in set; 34 dictionary-wide).** Gate 2 integration
   finding: normalization keeps slash-compound forms whole, so ngram
   emission needs the compound split (e.g. `C/C++`, `AS/400 Database`).
   Reviewers disposition each compound: keep whole, add split aliases, or
   context_required.
3. **Tech-neighbour rule scope.** Gate 2 finding: the rule should accept
   any co-occurring technology skill, not only listed neighbours.
   Reviewers confirm per-alias whether the current neighbour list is
   sufficient or the widened rule is required; rule change itself is a
   dictionary-v2 implementation item, not a review disposition.
4. **Exact-case-sensitive pair (2).** `Go` and `R` emit only in exact
   case with neighbours; their lowercase forms are stoplisted (below).

## Stoplist forms (7) — `stoplist_forms_7.json`

`c`, `go`, `hr`, `it`, `pm`, `r`, `us` never emit as bare forms (single
letters and initialism collisions). Reviewers confirm each stoplist
decision and that the qualified replacements (`c programming`,
`r programming`, spelled-out initialisms) exist and are correctly moded.
Stoplist confirmation is part of the critical review, not optional.
