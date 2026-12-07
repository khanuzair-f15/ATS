# Revalidation checklist — final integrated release candidate

Amendment 3 (JI-PROMPT-2026-12-08-04): readiness revalidates
against the exact approved final release candidate (RC) after
sibling-track integration. Nothing below is optional for an
activation claim; items marked *carry* may carry over only with
the stated condition.

## Baseline identity

- [ ] RC SHA pinned; tree diff vs `e17b5633…` enumerated (every
  changed path owned by a named track/prompt).
- [ ] S1 green at RC (both legs, guard re-measured at RC
  collection; S4 route per promotion sheet P-7).
- [ ] Migration lineage at RC: explicit-revision verification,
  applied set exactly the intended head on disposable PG16+PG17
  (retired 0018 terminal acknowledged).

## Security register (SEC-01…35)

- [ ] Every finding's revalidation trigger checked against RC
  code (file:line re-read; verdicts re-issued, never inherited
  silently).
- [ ] SEC-26/27 wiring: kill-switch rows 1–3 re-run on the wired
  app with no overrides (WS-D pending check 1) — pass required.
- [ ] SEC-28 synthetic denylist, SEC-29/30 (F-KS-04/05)
  enforcement proven by test.
- [ ] SEC-08 cron-secret GUC removed/rotated; reader-role
  negative test (42501) on the replacement mechanism.
- [ ] SEC-11 limiter: Track B aggregate-rate proof consumed
  (G-B1 evidence per disposition type).
- [ ] Dependency re-scan at RC (pip-audit + lockfile state
  SEC-13); Actions pinning re-checked (SEC-14).
- [ ] Resume-data privacy (SEC-34): Track C integrated checks —
  skill-evidence exposure, de-publish removal from matching,
  M22 epoch/cursor behaviours under kill-switch (QF-11b).

## Hosted-schema pack

- [ ] Pack S0 contract re-verified against RC schema (counts,
  MD5 procedure, privilege assertions incl. new tables from
  B/E/C migrations; DEP-C-20 skill/epoch re-proof).
- [ ] Simulation re-run at RC migration set (clone rehearsal);
  deliberate-failure cases still stop.
- [ ] Quota accounting measured (addendum route) before any
  hosted-adoption decision.

## Publication & activation

- [ ] M23 re-acknowledgement per class with cited evidence;
  Gate 3 scope = acknowledged classes only.
- [ ] Per-source U-03 evidence (P2/P4) current at RC.
- [ ] Storage gate: Track E S-1 accounting tests + monitoring
  (0025 size signal) + emergency-stop tested.
- [ ] Benchmark: Stage 0 rehearsal at RC, then hosted run under
  U-06 decision; W4-COLD closure measured, not assumed;
  matching M-W1…M-W5 filled from Track C Gate 1 spec and run.
- [ ] TLS: leg 2 closed on §5.3 evidence or signed acceptance
  recorded; leg 1 DSN assertion (SEC-03) in place.
- [ ] B4 probe executed in Preview (or acceptance recorded).

## Carry-over (conditional)

- *Carry:* WS-A registry/renumbering record (historical).
- *Carry:* G5/G7 hosted evidence for unchanged hosted state —
  void the moment any hosted change lands; S0 re-measures.
- *Carry:* WS-D caches/concurrent-extraction passes only if the
  policy-loading path is unchanged at RC; wiring changes void
  them (re-run).
