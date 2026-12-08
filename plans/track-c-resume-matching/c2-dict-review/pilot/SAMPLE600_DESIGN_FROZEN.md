# 600-alias routine sample design — FROZEN pre-sampling

Status: design frozen by this document + `sample600_design.py`. The
draw itself is a later recorded step (after reviewer confirmation and
the pilot). No sample has been drawn. Dictionary v1 remains
**DO NOT ACTIVATE**. Decision basis: Uzair Decision 1 (2026-12-08),
conditional Option B1.

## Amendment v2 (2026-12-09, pre-draw; v1 retained below)

Basis: Uzair directive 2026-12-09 §4. No sample has been drawn and
no defect data exists, so this amendment changes the frozen rule
before any outcome is observed; it cannot manufacture a result.
Changes, exhaustively:

1. **Population named and reconciled** (`SAMPLE600_POPULATION_
   RECONCILIATION.md`): the sampling population is the *pending
   routine aliases* (non-critical aliases lacking double review).
   Definition, N = 32,109, and population-list SHA-256 are unchanged
   from v1; entire-routine and pending-routine counts coincide today
   only because zero routine aliases are double-reviewed.
2. **Defect-rate gate replaced** (Gate 1 below): the v1 pooled
   Clopper–Pearson gate is superseded by a design-weighted
   Korn–Graubard 95% UCB with variance floored at the homogeneity
   design variance. Reason: under this stratified design (token
   strata oversampled ~6×), the pooled proportion is a biased
   estimator of the population defect rate; simulated validation
   (`sample600_method_validation.py`, 20,000 reps/scenario) shows
   pooled CP coverage of 94.24% in an anti-conservative scenario
   and a 0.00% pass rate at true P = 0.984% in a conservative one,
   while the v2 bound holds coverage ≥ 96.7% in all nine scenarios.
   The 1% ceiling itself is unchanged.
3. **Reporting**: pooled CP UCB is still reported, labelled
   reported-only; it no longer gates.

Unchanged: population definition and hash, strata, allocation,
seed, draw method, defect definition, Gates 2–4, anti-manufacturing
rules, B1 eligibility structure. The pilot counting rule is
unaffected (see reconciliation document).

## Population (frozen)

The **pending routine aliases**: all dictionary v1 aliases with
`review_status` ∈ {`auto_generated_pending`, `single_reviewed`}
(i.e. lacking double review), excluding the 467 critical aliases
(identity: `skill_id` + `surface_form_normalized` + `match_mode`),
from artefact `dictionary_v1.json` SHA-256
`3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e`
(verified by the design script before any draw). Reconciliation of
entire-routine vs pending-routine counts:
`SAMPLE600_POPULATION_RECONCILIATION.md`.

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
measurable (≥30 support). Unequal inclusion probabilities make any
unweighted (pooled) defect proportion a biased estimator of the
population defect rate; Gate 1 (v2) therefore uses the
design-weighted estimator. (v1 text claimed the pooled gate was
"conservative if token aliases are riskier" — true in that direction
only; it is anti-conservative when token aliases are cleaner. See
Amendment v2.)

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

1. **Defect-rate gate (v2; supersedes v1 pooled rule)**: one-sided
   design-weighted 95% upper confidence bound on the population
   defect rate ≤ **1%**, computed by `review_stats.py
   stratified-ucb` exactly as frozen here:
   - Stratum weights W_h = N_h/N from the artefact-pinned strata
     above; sampling fractions f_h = n_h/N_h; stratum defect rates
     p̂_h = x_h/n_h from adjudicated outcomes.
   - Estimate p̂ = Σ W_h·p̂_h. Design variance
     V̂ = Σ W_h²(1−f_h)·p̂_h(1−p̂_h)/(n_h−1), floored at the
     homogeneity design variance p̂(1−p̂)/n_eff0 with
     n_eff0 = 1/Σ(W_h²(1−f_h)/n_h) = 555.7 (design effect 1.08):
     V_used = max(V̂, p̂(1−p̂)/n_eff0). The floor caps the effective
     sample size at n_eff0 — precision beyond the homogeneity design
     is not claimed from observed defect concentration.
   - Korn–Graubard bound: n_eff = p̂(1−p̂)/V_used (n_eff0 if
     p̂ = 0), x_eff = p̂·n_eff, UCB = 95th percentile of
     Beta(x_eff+1, n_eff−x_eff). Gate passes iff UCB ≤ 0.01.
   - Boundary behaviour (computed by the frozen code): 0 defects →
     UCB 0.538% pass; 1 defect in ngram|esco → 0.904% pass;
     2 defects in ngram|esco → 1.202% fail; 1+1 in the two ngram
     strata → 1.113% fail; 2 defects confined to token|esco →
     0.611% pass on this gate (stratum estimate 6.06% > 2% still
     triggers Gate 3 expansion). Defect location matters because
     population weights differ by ~120× across strata.
   - Method validation (simulated, `sample600_method_validation.py`,
     20,000 hypergeometric reps/scenario at true P ∈ [0.30%, 1.12%]
     across homogeneous and concentrated-heterogeneity scenarios):
     v2 bound coverage ≥ 96.7% in every scenario; v1 pooled CP
     coverage fell to 94.24% (NGRAM-HIGH P = 1.115%, pooled bias
     −0.111pp) and its pass rate collapsed to 0.00% at P = 0.984%
     when oversampled token strata were dirty (bias +2.446pp).
     Unfloored Korn–Graubard undercovered (84–92%) in concentrated
     scenarios; the variance floor is what restores coverage.
   - Superseded v1 rule (retained for the record, no longer gates):
     pooled Clopper–Pearson UCB ≤ 1% (passes iff total defects ≤ 1:
     0 → 0.498%, 1 → 0.788%, 2 → 1.046%). It is still computed and
     reported alongside, labelled reported-only.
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
agreement, adjudication rate. Overall: stratified estimate,
design-weighted UCB (Gate 1), pooled CP upper bound (reported
only), overall κ. Insufficient-support cases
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
