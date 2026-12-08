# 600-sample population reconciliation (freeze v2 companion)

Status: preparation only. No sample drawn, no human review started.
Dictionary v1 remains **DO NOT ACTIVATE**. Basis: Uzair directive
2026-12-09 §4 (reconcile entire routine population vs pending routine
aliases; freeze the sampling population before any draw; verify the
confidence-bound method against the stratified design). All counts
below are measured from artefact `dictionary_v1.json` SHA-256
`3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e`
(recomputed 2026-12-09; `sample600_design.py` re-run reproduces
N = 32,109 and population-list SHA-256
`d08697108d3bd93acd79a459db9b2187153c5cd650f42f5e5c08d7e0a3a8b003`).

## Measured population counts

Alias identity: (`skill_id`, `surface_form_normalized`, `match_mode`).
Critical set: the 467 aliases in `critical_aliases_467.json`.
`review_status` in the v1 artefact takes exactly two values:
`auto_generated_pending` (never reviewed) and `single_reviewed`
(one review on record). No alias is double-reviewed in v1.

| Population | Definition | Count |
|---|---|---:|
| All v1 aliases | every alias in the artefact | 32,576 |
| — `auto_generated_pending` | never reviewed | 32,361 |
| — `single_reviewed` | one review on record | 215 |
| Critical set | 467 critical aliases | 467 |
| — critical, pending | | 440 |
| — critical, single-reviewed | | 27 |
| **Entire routine population** | all non-critical aliases | **32,109** |
| — routine, pending | | 31,921 |
| — routine, single-reviewed | | 188 |
| **Pending routine aliases** | non-critical aliases lacking double review (`review_status` ∈ {pending, single_reviewed}) | **32,109** |
| Double-reviewed routine aliases | | 0 |

Single-reviewed aliases by stratum (all 215 are `jobindex_curated`):
routine — ngram|jobindex_curated 174, token|jobindex_curated 14;
critical — ngram|jobindex_curated 23, token|jobindex_curated 4
(27 critical single-reviewed in total). Routine strata (entire routine = pending routine,
see below): ngram|esco_alt_label 25,488 (0 single-reviewed);
ngram|jobindex_curated 6,010 (174); token|esco_alt_label 208 (0);
token|jobindex_curated 403 (14).

## Reconciliation

1. **Entire routine (32,109) and pending routine (32,109) coincide
   numerically today** — because zero routine aliases are
   double-reviewed in v1, every routine alias lacks double review.
   The definitions are nevertheless distinct, and they diverge the
   moment any routine alias completes double review (e.g. the 600
   sampled aliases themselves, once reviewed). The sampling
   population must therefore be defined by the *pending* criterion,
   not by "all routine aliases", so the frozen definition stays
   correct as review progresses.
2. **The resourcing packet's 31,894 matches no coherent population.**
   31,894 = 32,109 − 215: it subtracted all 215 single-reviewed
   aliases from the routine count, including the 27 that are
   critical (double subtraction), and it treated single review as
   review-complete. Single review is not double review: the 188
   single-reviewed routine aliases still lack the second independent
   review that B1 bulk acceptance would waive, so they belong in the
   population B1 covers. Strictly-pending routine aliases number
   31,921, which is also not 31,894. The v1 freeze disclosure
   (32,109 corrects 31,894) stands; this document records why.
3. **B1 coverage.** B1 bulk acceptance, if ever approved, waives
   individual double review for pending routine aliases. The 600
   sampled aliases receive actual double review; B1 would cover the
   remaining 31,509 unsampled pending routine aliases on the sample
   evidence. At the 1% gate ceiling the residual exposure is
   ≈ 321 defective aliases in expectation terms (UCB × 32,109) —
   unchanged from the B1 template.

## Frozen sampling population (v2, unchanged from v1)

**Pending routine aliases**: dictionary v1 aliases with
`review_status` ∈ {`auto_generated_pending`, `single_reviewed`},
excluding the 467 critical aliases, from artefact
`3b9f3598…`. N = 32,109; population-list SHA-256 `d0869710…`.
This is exactly the v1 freeze definition; v2 changes only the name
("pending routine aliases", previously described as aliases lacking
double review outside the critical set) and records this
reconciliation. Population, strata, allocation, seed, and draw
method are unchanged, so the population-list hash is unchanged.

## Pilot counting rule — confirmed unaffected

The pilot covers 50 critical aliases + 7 stoplist forms only
(verified: pilot_50 identities are a subset of the critical 467).
The counting rule in `PILOT_PROTOCOL.md` governs whether pilot
dispositions count toward the 467-alias double review; it does not
touch the routine population. Sample-600 population membership is
pinned to v1 artefact statuses and excludes critical aliases by
identity, so pilot outcomes cannot move any alias into or out of
the sampling population. The v2 statistical amendment likewise does
not affect the pilot (pilot gates are κ/timing/completion, not the
defect-rate UCB). Counting rule stands as frozen.

## Statistical method verdict (summary; full text in freeze v2)

The v1 defect gate (pooled Clopper–Pearson on total defects) is
**not design-valid** for this stratified design: token strata are
oversampled ~6× relative to population share (11.5% of sample vs
1.9% of population), so the pooled proportion is a biased estimator
of the population defect rate whenever stratum rates differ
(bias = Σ (n_h/n − W_h)·P_h; coefficients −0.1088 / +0.0128 /
+0.0485 / +0.0474). Measured direction (simulated,
`sample600_method_validation.py`, 20,000 reps/scenario): pooled CP
is severely conservative when oversampled strata are dirtier
(TOKEN-HIGH: bias +2.446pp, pass rate 0.00% at true P = 0.984%)
and anti-conservative when oversampled strata are cleaner
(NGRAM-HIGH P = 1.115%: bias −0.111pp, UCB coverage 94.24% < 95%).
Freeze v2 replaces the gate with a design-weighted
Korn–Graubard bound with variance floored at the homogeneity
design variance; simulated coverage ≥ 96.7% in all nine scenarios.
No sample has been drawn, so this amendment precedes the draw and
manufactures nothing retrospectively.
