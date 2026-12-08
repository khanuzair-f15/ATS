# B1 residual-risk decision — TEMPLATE (separate recorded decision)

This template is completed and signed only after the human review
evidence exists (critical-set double review + 600-alias sample report).
Until then it records nothing and authorizes nothing. Dictionary v1
remains DO NOT ACTIVATE; B1 bulk acceptance is a risk acceptance, not a
proof of correctness.

## Evidence summary (filled from the sample report)

| Item | Value |
|---|---|
| Sample design freeze | `SAMPLE600_DESIGN_FROZEN.md` @ commit ______ |
| Draw artefact | `sample600_draw.json` SHA-256 ______ |
| Population N / sample n | 32,109 / 600 |
| Total defects (adjudicated) | ______ |
| Critical defects (reject) | ______ (all resolved: Y/N ______) |
| Design-weighted 95% UCB (freeze v2, Korn–Graubard floored) | ______ % (gate ≤1%: PASS/FAIL) |
| Stratified defect estimate | ______ % |
| Pooled 95% Clopper–Pearson UCB (reported only, not the gate) | ______ % |
| Overall κ (5-way, pre-adjudication) | ______ (gate ≥0.60: PASS/FAIL) |
| Per-stratum κ / defect rates | attached: ______ |
| Strata not measured (κ<0.60 or support<30) | ______ |
| Critical-set double review | 467+7 complete: Y/N; κ per class: ______ |
| Adjudication rate / unresolved escalations | ______ |

## Residual risk statement (filled at decision time)

At the measured upper bound, bulk-accepting the routine population
accepts an expected defective-alias count of up to
______ (UCB × 32,109; at the 1% gate ceiling ≈ 321 aliases).
Defective routine aliases that survive into v2 can cause false skill
extractions (precision loss) or missed skills (recall loss) on real
postings; magnitude on real corpora is **not measured** (M23: no
permitted real captures yet; synthetic results are simulated).
Mitigations in force at decision time: critical-set double review
complete; critical defects resolved; v2 rebuild gates Q1–Q6;
activation gate per licensing checklist; post-activation monitoring
plan: ______.

## Decision (one box, signed)

- [ ] **Accept B1**: bulk-accept routine aliases not individually
      double-reviewed, on the evidence above. Residual risk as stated
      is accepted by the signer.
- [ ] **Reject B1**: routine aliases require expanded review /
      Option C / drop-unreviewed, per attached direction.
- [ ] **Defer**: decision postponed pending ______ (named evidence).

| Role | Name | Signature | Date |
|---|---|---|---|
| Decision owner (Uzair) | | | |
| Review evidence presented by | | | |

A rejected or deferred B1 leaves the dictionary DO NOT ACTIVATE for
routine aliases; critical-set fixes may still ship as a reviewed v2
delta under the licensing checklist.
