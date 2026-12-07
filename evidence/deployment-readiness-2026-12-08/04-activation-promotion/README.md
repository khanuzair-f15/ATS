# 04 — Activation & promotion preparation (Track F, JI-PROMPT-2026-12-08-04)

Decision packs for the activation gates. Pack only: no hosted
benchmark execution, extraction activation or promotion is
authorized or performed here.

- `BENCHMARK_PACK.md` — hosted benchmark execution pack (WS5 §7
  W1–W17, disposable-first) with the U-06 gating options priced,
  plus the matching-workload interface Track C supplies at its
  Gate 1 (DEP-C-19 / DEP-F-02) — interface defined now, workloads
  land with Track C's spec.
- `ACTIVATION_GATES.md` — extraction activation checklist gated on:
  Track B limiter disposition (aggregate requests across permitted
  workers within authorized source limits; per-source acceptance
  never bypasses upstream restrictions), Track B persistence-deadline
  and deferred-enrichment dispositions, Track E storage gate
  (approved capacity policy, monitoring, retention safeguards,
  emergency-stop within the 400 MiB budget; provisional thresholds
  not finalized here).
- `PROMOTION_DECISION_SHEET.md` — Route A/B, guard retire/restore,
  production env matrix, CRON-secret options, domain/SSO options,
  monitoring minimum, branch protection and S4 route — each with
  accept/reject consequences.
- `GATE_A_SUPERSESSION.md` — G-A blocked → pass (S1 47900828363, pin established); G-F refined by WS-C register.
