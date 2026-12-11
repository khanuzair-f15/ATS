# INT-01 — Frozen integration input manifest (JI-PROMPT-2026-12-11-02)

Frozen 2026-12-11 by master coordinator. Labels: pass/fail/partial/
estimated/not measured/blocked.

## Candidate identity (pass)
- Worktree: repo-integration-candidate, branch
  integration-candidate-2026-12-10, local HEAD 9a4f44d (clean),
  remote 78f52bdb (read back 2026-12-11 via list_commits).
- Unpreserved delta: 7d277f5 (G5 freeze) + 9a4f44d (§66).
- Migration head at freeze: 0045_c_epoch_suspect_atomicity.
- Assembly E→B→D→F→C + Step 2 verification: preserved (§§63-64),
  not repeated. G5 freeze §66 preserved (194 B/job, density guard
  fail-closed >≈9.43, E-R06 disarmed; criterion 5 partial on
  RM-C-G5-01 only).

## Remote baselines read back 2026-12-11 (all pass)
main 58ba693eab9c; final-backend-integration e17b5633cc5d;
A e736244cd1c4; B d659d0510931; C 257bd70b0001; D 6749b3e611a6;
E e5fb1490b022; F c740adbc7083; candidate 78f52bdbdab3.

## Delta inputs
- B77: commit 53acebf (PERF-2026-12-10-15); target revision
  0046_retry_after_quarantine (down 0045). Candidate quarantine
  absence: measured (0 files) at review.
- B contracts: V3.2 @d659d051 (pin ad028552); candidate V3.1 pin
  superseded; diff recorded by INT-05.
- C: f88ff0b / track-c-final 4cdaf6c, manifest 90fe396a, push set
  226 vs 257bd70b. Slice diff only.
- D: 207-entry register @6749b3e6 (local a597c5c).
- F: c740adbc + candidate 0039-0042, 158c1d5, 820b513.

## Worktrees (explicit ownership)
int-b77 (INT-02/03), int-c (INT-04), int-d (INT-05), int-f
(INT-06), all ji11-02-* branches from 9a4f44d. Coordinator owns
candidate assembly, checkpoint §67+, registers, matrix (INT-07..09).

## Boundaries
No GitHub writes without fresh approval via parent; no workflow
edits/S1 dispatch/hosted/activations/frontend/deployment. Guard
776 obsolete; re-measure at INT-09. No mandatory skills (amendment 3).
