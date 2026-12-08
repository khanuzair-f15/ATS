# Resourcing decision packet — dictionary second-reviewer review

Decision owner: Uzair. Preparation is complete; the review itself needs
two independent human reviewers. Nothing here represents AI review as
human review. Dictionary stays **DO NOT ACTIVATE** until the activation
gate (`../licensing/`) passes.

## Measured basis (what is actually known)

- Review population (measured): 32,361 pending aliases — ngram 31,477,
  token 655, context_required 227, exact_case_sensitive 2. Critical set
  467 (union, verified); routine pending = 31,894.
- Gate 2 pilot (measured, agent — not human throughput): automated
  pre-checks 0.453 s over 200 skills; agent adjudication 16 s for pilot
  exceptions. These numbers measure tooling speed only.
- Human per-alias review time: **not measured**. The Gate 2 estimate of
  34–69 h for the QA-sample path is refined below with an explicit
  per-alias model; all hour figures are **estimated** until a timed human
  pilot replaces them.

## Per-alias timing model (estimated, to be calibrated)

| Alias class | Minutes/alias/reviewer (est.) | Basis |
|---|---:|---|
| context_required / multi-skill | 4–7 | rule + neighbours + sharing-skill check |
| cross-source merge | 3–5 | verify ESCO≡O*NET concept identity |
| coined | 3–5 | gap + provenance verification |
| exact_case_sensitive | 2–3 | case rule confirmation |
| routine ngram/token | 1–2 | label-vs-skill spot verification |

Adjudication overhead (estimated): 10–20% disagreement on critical set ×
~10 min ≈ +8–16 h. Protocol overhead (batching, κ computation, v2
rebuild inputs): +4–8 h.

**Calibration step (recommended before committing):** timed pilot —
both reviewers disposition the same 50 critical aliases; measured
minutes/alias replaces the model; packet figures re-issued. Cost ≈
2 × 50 × 5 min ≈ 8 h worst case, inside every option below.

## Options

### Option A — Critical set only (467 + 7 stoplist), double-reviewed

- Effort (estimated): 467 × 2 reviewers × 3–5 min ≈ **47–78 reviewer-hours**
  + adjudication ≈ **55–94 h total** (≈28–47 h per reviewer).
- Outcome: critical aliases activation-grade. Routine 31,894 aliases stay
  pending ⇒ activation verdict stays DO NOT ACTIVATE unless combined
  with a routine disposition policy (Option B/C). Dictionary v2 can ship
  critical-only fixes (python merge decision, slash splits) as a
  reviewed delta.
- Consequence: unblocks v2 design decisions; does not by itself permit
  activation.

### Option B — Critical double review + stratified routine QA sample

- Sample: 600 routine aliases (strata: match mode × alias source),
  double-reviewed at 1–2 min ≈ **+20–40 h** over Option A
  (total ≈ **75–134 h**).
- Statistics: κ on the sample measures reviewer agreement for routine
  aliases; defect count bounds the routine defect rate — 0 defects in
  600 ⇒ 95% upper bound ≈0.5% (rule of three); 1,500-sample variant
  (≈ +50–100 h) ⇒ ≈0.2%.
- Outcome requires an explicit policy choice at activation:
  **B1 bulk-accept** routine aliases if the measured defect bound meets
  a pre-set threshold (threshold frozen before sampling; residual risk
  recorded and accepted by Uzair), or **B2 drop-unreviewed** (v2 keeps
  only reviewed aliases — measured cost: only 189 of 6,309 skills have a
  single-reviewed alias today, so B2 guts coverage and is not
  recommended).
- Consequence: activation possible under B1 with quantified residual
  risk; B1 is a risk acceptance, not a proof of correctness.

### Option C — Full double review of all 32,361 pending aliases

- Effort (estimated): 32,361 × 2 × 1–2 min ≈ **1,080–2,160 reviewer-hours**
  (≈27–54 weeks for one reviewer pair at 40 h/week combined ≈ 540–1,080 h
  each). Not feasible as a single-reviewer-pair task; would need a
  reviewer team and batching infrastructure.
- Outcome: strongest activation basis; no sampling risk.
- Consequence: activation delayed by months; recommended only if B1
  residual risk is unacceptable.

## Recommendation (preparation team's, decision remains Uzair's)

Timed 50-alias pilot → Option B (600-sample, B1 threshold frozen before
sampling, e.g. defect upper bound ≤1% and κ ≥ 0.60) → activation gate
per licensing checklist. Option A alone if activation timing is not yet
needed; Option C only on explicit risk rejection of B1.

## What approval unblocks

Reviewer assignment (two named independent reviewers + adjudicator),
batch generation from `critical_aliases_467.json`, disposition capture
per schema, κ reporting per class, dictionary v2 rebuild inputs.
No activation, extraction, or publication follows from this approval
alone.
