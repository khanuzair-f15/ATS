# C2 pilot protocol — timed 50-critical-alias human pilot (FROZEN)

Status: preparation complete; human execution **not started**. Dictionary
v1 remains **DO NOT ACTIVATE**. No AI or subagent adjudication is
represented as independent human review anywhere in this pack.

Decision basis: Uzair Decision 1 (2026-12-08) — timed 50-critical-alias
human pilot, then conditional Option B1. Parent protocol:
`../reviewer-protocol/REVIEWER_PROTOCOL.md` (disposition taxonomy,
evidence requirements, ambiguity rules, κ < 0.60 ⇒ not measured). This
document freezes everything pilot-specific; changes after the freeze
commit require a new freeze version with the original retained on record.

## Frozen selection (executed by `pilot_selection.py`)

- Seed: `C2-PILOT-20261208-v1`. Selection key:
  SHA-256(`seed|skill_id|surface_form_normalized|match_mode`), ascending
  within stratum. Re-running the script reproduces `pilot_50.json`
  byte-identically (SHA-256
  `eb8daa702af88a325f6e084cdecbbaed97805a2794227504ec905b319c6bf311`).
- Primary critical class by precedence: `exact_case_sensitive` >
  `context_required` > `cross_source_merge` > `jobindex_coined`
  (population 2 / 227 / 217 / 21 of 467).
- Allocation (50): exact_case_sensitive 2 (certainty, 2/2);
  context_required 22 (python dual-skill pair — skill 1967 + 5534 —
  certainty, + 20 sampled); cross_source_merge 21 (slash-compound
  substratum 3 of 8, + 18 sampled); jobindex_coined 5.
- Batches: 5 × 10, stratified round-robin by primary class. R1 and R2
  receive the same batch composition in different batch order and
  different within-batch order (seeded per reviewer).
- Stoplist module: the 7 stoplist forms (`c, go, hr, it, pm, r, us`)
  reviewed by both reviewers as module `PILOT-Rx-S`, timed separately.
- Reviewer packs (`pilot_pack_R1.json`, `pilot_pack_R2.json`) are
  blinded: `review_status_v1`, `reviewer_*` and `adjudication` fields
  are stripped (no Gate 2 single-review leakage); neither pack reveals
  the other reviewer's progress or dispositions.

## Timing instrumentation (frozen)

One `timing_record.schema.json` record per alias per reviewer, captured
at disposition time: `started_utc`, `ended_utc`, `active_seconds`,
`interruptions_seconds`, batch id, primary class. One alias at a time;
breaks recorded as interruptions, never hidden in active time. Timing
capture must not display the other reviewer's state. Dispositions use
`../reviewer-protocol/disposition_record.schema.json` unchanged.

## Statistics (frozen; computed by `review_stats.py`)

- Cohen's κ, 5-way (accept / reject / context_required / stoplist /
  escalate), pre-adjudication, overall and per primary class, plus raw
  agreement, confusion counts, adjudication rate. Per-class κ is
  indicative only where class n < 30 (all pilot classes; the pilot
  gate is the overall κ).
- Timing: median / p95 / mean minutes per alias per primary class and
  overall, per reviewer and pooled.

## Pilot success criteria (frozen)

The pilot succeeds as a calibration + protocol gate iff **all** hold:

1. Completion: 50/50 schema-valid dispositions from each reviewer, plus
   7/7 stoplist-module dispositions each; timing records for ≥48/50
   aliases per reviewer.
2. Agreement: overall κ ≥ 0.60. κ < 0.60 ⇒ pilot not measured for
   agreement: protocol clarification, then a fresh pilot subset drawn
   under a new freeze version (pilot dispositions do not count).
3. Adjudication rate ≤ 25% overall; above that, protocol review before
   full batches (per parent protocol).
4. Timing calibration delivered: measured median/p95 minutes per class
   replace the estimated model for the critical set; the resourcing
   packet figures are re-issued from measured pilot timing. (Routine
   alias timing remains estimated until the 600-sample phase measures
   it; the pilot covers critical classes only.)
5. Blinding integrity: zero breaches (reviewer attestation in the
   confirmation checklist; any breach voids the affected batch).

## Counting rule (frozen)

Pilot dispositions (50 aliases + 7 stoplist forms) count toward the
467-alias double review **iff** no material protocol change follows the
pilot. Material = any change to disposition taxonomy or evidence
requirements. Non-material clarifications (wording that does not change
disposition semantics) require adjudicator + Uzair sign-off recorded in
the pilot report. On a material change, the pilot 50 are re-reviewed
fresh in the full batches; pilot data is retained as calibration only.

## Sequence

1. Uzair confirms two independent human reviewers + adjudicator
   (`REVIEWER_CONFIRMATION_CHECKLIST.md` signed). Pilot does not start
   before this.
2. R1/R2 complete packs independently; adjudicator resolves
   disagreements (`ADJUDICATOR_INSTRUCTIONS.md`).
3. Pilot report: κ, adjudication rate, measured timing, re-issued
   workload estimate, counting-rule determination.
4. Conditional Option B1 path proceeds per `SAMPLE600_DESIGN_FROZEN.md`;
   B1 bulk acceptance remains a separate recorded residual-risk
   decision after human evidence exists
   (`B1_RESIDUAL_RISK_DECISION_TEMPLATE.md`).

Human review does not block independent backend implementation,
synthetic verification, or preservation work.
