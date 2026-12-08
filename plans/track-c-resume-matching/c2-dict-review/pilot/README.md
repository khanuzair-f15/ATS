# C2 pilot pack — timed human pilot + frozen 600-sample design

Preparation only. Human execution has not started; no disposition in
this folder is a review outcome, and no AI adjudication is represented
as independent human review. Dictionary v1 remains **DO NOT ACTIVATE**.

Decision basis: Uzair Decision 1 (2026-12-08) — timed 50-critical-alias
human pilot → conditional Option B1.

## Contents

| File | Purpose |
|---|---|
| `PILOT_PROTOCOL.md` | Frozen pilot parameters, success criteria, counting rule |
| `pilot_selection.py` | Deterministic selection (seed `C2-PILOT-20261208-v1`); regenerates the three JSON artefacts byte-identically |
| `pilot_50.json` | The frozen 50-alias pilot set (SHA-256 `eb8daa70…`) |
| `pilot_pack_R1.json` / `pilot_pack_R2.json` | Blinded per-reviewer packs (5×10 batches + stoplist module) |
| `REVIEWER_INSTRUCTIONS.md` | R1/R2 working instructions |
| `ADJUDICATOR_INSTRUCTIONS.md` | Adjudication workflow + reporting duties |
| `timing_record.schema.json` | Per-alias timing capture schema |
| `review_stats.py` | κ / Clopper–Pearson UCB / timing computation (stdlib only) |
| `REVIEWER_CONFIRMATION_CHECKLIST.md` | Independence + availability confirmation (Uzair fills names) |
| `SAMPLE600_DESIGN_FROZEN.md` | Frozen 600-alias routine sample design (pre-sampling) |
| `sample600_design.py` | Population verification + allocation; `--draw` executes the frozen draw later |
| `B1_RESIDUAL_RISK_DECISION_TEMPLATE.md` | Separate recorded B1 decision, signed only after human evidence |

## Next action

Uzair confirms two independent human reviewers + adjudicator
(checklist) → pilot runs → pilot report (κ, measured timing, counting
rule) → 600-sample draw → sample review → B1 residual-risk decision.
