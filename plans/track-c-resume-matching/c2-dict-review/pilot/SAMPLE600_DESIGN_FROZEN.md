# 600-alias routine sample design — FROZEN pre-sampling

Status: design frozen by this document + `sample600_design.py`. The
draw itself is a later recorded step (after reviewer confirmation and
the pilot). No sample has been drawn. Dictionary v1 remains
**DO NOT ACTIVATE**. Decision basis: Uzair Decision 1 (2026-12-08),
conditional Option B1.

## Population (frozen)

All dictionary v1 aliases with `review_status` ∈
{`auto_generated_pending`, `single_reviewed`}, excluding the 467
critical aliases (identity: `skill_id` + `surface_form_normalized` +
`match_mode`), from artefact `dictionary_v1.json` SHA-256
`3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e`
(verified by the design script before any draw).

- Population N = **32,109**; population-list SHA-256
  `d08697108d3bd93acd79a459db9b2187153c5cd650f42f5e5c08d7e0a3a8b003`.
- Disclosure: the resourcing packet's "routine pending = 31,894"
  treated all 467 critical aliases as pending; 27 critical aliases are
  in fact `single_reviewed`. The frozen population above (32,109)
  corrects that arithmetic and matches the B1 question — aliases
  lacking double review outside the critical set.

## Strata and allocation (frozen)

Strata: `match_mode` × `alias_source`. Allocation: minimum 30 per
stratum, remainder proportional to stratum population (computed by
`sample600_design.py`; n = 600):

| Stratum | Population | Allocation |
|---|---:|---:|
| ngram \| esco_alt_label | 25,488 | 411 |
| ngram \| jobindex_curated | 6,010 | 120 |
| token \| jobindex_curated | 403 | 36 |
| token \| esco_alt_label | 208 | 33 |

Token strata are deliberately oversampled relative to population share
(1.9% of population, 11.5% of sample) so per-stratum agreement is
measurable (≥30 support); the pooled defect gate below is therefore
conservative if token aliases are riskier than ngram aliases, and the
stratified estimate is reported alongside.

## Draw (frozen method, executed later)

Seed `C2-SAMPLE600-20261208-v1`; within-stratum order by
SHA-256(`seed|skill_id|surface_form_normalized|match_mode`) ascending;
take the allocation count. No replacements, no substitutions, no
re-draws. The draw output (`sample600_draw.json`) is committed with its
SHA-256 before reviewer packs are generated. Reviewer packs follow
the pilot blinding rules (strip review status + prior dispositions;
per-reviewer seeded order; batches ≤100).

## Defect definition (frozen)

An alias is **defective** iff its final adjudicated disposition is
`reject`, `context_required`, or `stoplist`, or it remains
`escalate`-unresolved at sample close. `accept` is non-defective.
**Critical defect**: adjudicated `reject` (wrong skill, non-skill
phrase, upstream label error). Pre-adjudication disagreements are not
defects; only adjudicated outcomes count.

## Gates (frozen; all must pass for B1 eligibility)

1. **Defect-rate gate**: one-sided 95% Clopper–Pearson upper bound on
   the pooled defect proportion ≤ **1%**. At n=600 this passes iff
   total defects ≤ 1 (0 defects → UCB 0.498%; 1 → 0.788%; 2 → 1.046%
   fail; computed exactly by `review_stats.py ucb`). The stratified
   defect estimate Σ W_h·(x_h/n_h) is reported with the gate result.
2. **Agreement gate**: overall Cohen's κ (5-way, pre-adjudication)
   ≥ **0.60**. Per-stratum κ reported for every stratum (all have
   n ≥ 30); any stratum with κ < 0.60 is **not measured**: its
   dispositions do not count, the stratum returns for protocol
   clarification and a fresh sample under a new freeze version, and
   B1 eligibility is suspended until that stratum passes.
3. **Critical-defect rule**: every critical defect is resolved
   (alias retired/corrected in the v2 build inputs with the
   disposition as evidence) regardless of the rate gate. Any stratum
   whose defect point estimate exceeds 2% triggers expanded review of
   that stratum (fresh frozen expansion design) even if the pooled
   gate passes.
4. **Disagreement rule**: all reviewer disagreements are adjudicated;
   unresolved escalations count as defects (above) and are listed
   with owners in the sample report.

## Reporting (frozen)

Per-stratum: n, defects, critical defects, defect rate, κ, raw
agreement, adjudication rate. Overall: pooled defects, CP upper
bound, stratified estimate, overall κ. Insufficient-support cases
(any stratum falling below 30 completed double reviews, e.g. through
reviewer withdrawal) are reported as not measured for that stratum —
never backfilled by pooling or substitution.

## Anti-manufacturing rules (frozen)

- Population, strata, allocation, seed, defect definition, and gates
  are frozen by this document's commit, which precedes the draw.
- No retrospective change to population or method to manufacture a
  passing result. Any change creates a new freeze version; the
  original sample and its results remain on record and are reported
  alongside.
- Aliases are never removed from the sample because they look
  defective; reviewer `escalate` is handled by adjudication, not
  replacement.
- Thresholds are not re-set after seeing defect counts. A failed gate
  is a failed gate: options are expanded review, protocol
  clarification + fresh sample, or Option C — decided by Uzair on the
  recorded evidence.

## B1 bulk acceptance

Passing every gate makes B1 *eligible*, not automatic. Bulk acceptance
of the routine population requires the separate recorded residual-risk
decision in `B1_RESIDUAL_RISK_DECISION_TEMPLATE.md`, taken after the
human review evidence exists. Activation additionally requires the
critical-set double review complete and the licensing checklist gate.
