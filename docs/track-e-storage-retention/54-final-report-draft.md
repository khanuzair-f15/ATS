# 54 — Final report (A–G) — integration candidate session

Verdict: **IMPLEMENTATION COMPLETE / INTEGRATION PENDING**

## A. Implementation list

- Integration candidate assembled E→B→D→F→C on branch
  `integration-candidate-2026-12-10` (merges `c7c0fc6`,
  `8c1a368`, `6e80292`, `d036785`, `00338d9`), migration
  allocation §3.2 executed (`c742d41`, head
  `0045_c_epoch_suspect_atomicity`, B77 excluded with §3.3
  variant recorded), GATE5_CONTRACTS_V3.1 pinned.
- Step 2 verification fixes (file 52 §2, commits `67cbb0f`,
  `134e69a`, `2f9bbbd`, `bb3a57e`, `158c1d5`, `820b513`,
  `492d882`): auth-before-session ordering with
  `_extract_auth_gate`; search URL-policy import; publication
  fold tenant derivation; connector locals; Gate C rewired to
  integrated chain/code; downgrade role-drop guards; ruff+mypy
  clean (55 lint errors, duplicate `record_seq`); dedup
  skip-unchanged write phase; integrated-schema test
  adaptations (staging-table ownership, D-E-37 budget
  markers, B63 head, W117 approval records); privilege
  hardening completion (default-ACL materialization, skill
  function revokes, search_reader `tenant_status` grant);
  suite freshness isolation; isolation-fixture pool pre-ping.
- Track E overnight milestones retained (file 46): lossless
  change-event diet, E-R11 emission consistency, D-E-37
  resident semantics, D-E-38 SUSET fix, safeguards §57.
  Event-history policy unchanged.

## B. Verification

- Chain upgrade/downgrade/re-upgrade PG16+PG17: pass
  (re-verified after privilege fixes via Gate C schema build
  + RLS/revoke parity).
- Gate C 23/23 PG16+PG17, zero unexplained deadlocks: pass.
- DEP-E-I7 persist-path re-proof PG16+PG17: pass.
- E3 E-R08 integrated matrix: pass both engines.
- E4 E-R01 production-paced re-proof: pass both engines on
  retained + steady-state basis (retained coverage 4.23x,
  ledger == counter, exactly-once; wave-1 instant drift
  recorded as transient peak bloat; 0.920x contention failure
  not reproduced and not erased).
- E5 E-R10: pass both engines (retained marginal
  1,918.77 B/job @40k, 218.37 B/event post-diet, combined
  peak ≤134.03 MiB < 400 MiB, errors []).
- DB suites (776): PG16 775 pass / 1 contended timing fail
  (passes quiet) / 10 teardown errors (fixed, walopt 11/11);
  PG17 773 pass / 3 contended timing fails (all pass quiet).
- Offline: 4,503 passed / 0 failed / 10 skipped.
- Ruff + mypy: clean. Collection re-measured: 5,345 total /
  776 DB (never summed).
- Hosted: not measured (baseline 0021 untouched).

## C. Final capacity equation and capacities

- Admission marginal 7,934 B/posting; measured retained
  marginal 1,918.77 B/job @40k (job 1,089.95 incl. W1 skill
  GIN, occurrence 596.79 @1.0, event 232.04 @1.0); central
  age-mix event term 8.6 ev/job × 218.37 = 1,875 B/job ≈
  prior m_event 1,884; skill planning charge 189 B/job
  retained (Gate 5 pending); limiter 9.28 MiB, tombstone
  24 MiB, maintenance W ≈15 MiB unchanged.
- Central capacity 57,649 jobs estimated; conservative
  sensitivity 53,464 retained as planning basis until Gate 5
  realized density lands. Peak-bloat headroom (E4 wave-1
  instant drift ~20 MiB at 3k scale; free space 12.8-15.2 MiB
  at 6k) carried as workspace term, bounded by reconcile +
  autovacuum cadence; combined peak at 40k = 134 MiB.
- G5 partial; E-R06 armed; no constants frozen.

## D. Error register

- E-R08: closed on integrated acceptance (E3 pass).
- E-R01: closed on production-paced re-proof (E4 pass;
  0.920x run preserved in record).
- E-R10: closed (E5 pass). E-R11: fixed. E-R06: armed
  (Gate 5 handoff blocker).
- Candidate defects: file 52 §2 items 1-10 + privilege
  completion, all fixed and re-verified.
- ERR-183 (Track D): open pending integrated CI (S1).
- Contended timing failures (chain-skew reserve, Gate C X3,
  partition timeout, greenhouse 60 s): pass quiet; S1 is
  timing authority.

## E. Preservation pushes

- Push #13 landed `e5fb1490` (116/116, file 48).
- Candidate local head: see file 55 (preservation package:
  1,620 files vs pin `e17b5633`, manifest SHA-256 recorded
  there). GitHub preservation push: one push-files card for
  Uzair's approval; blob verification via verify_tree.py
  after landing. No remote merge/protected-branch change.

## F. Genuine blockers

- C Gate 5 eight-field handoff not available (file 50 §5):
  G5 freeze blocked; 189 B/job retained.
- S1 dispatch: Uzair operator gate (file 53; guard 776).
- Hosted set (SEC-08, backup, hosted migrations, SSL,
  benchmark, promotion, extraction): separate approvals.
- B53 adoption, B77 inclusion: Uzair decisions.

## G. Final verdict

IMPLEMENTATION COMPLETE / INTEGRATION PENDING — candidate
implementation and Step 2 verification are complete locally;
integration (S1 dispatch, preservation landing, hosted
acceptance, Gate 5 freeze) remains pending Uzair's gates.
