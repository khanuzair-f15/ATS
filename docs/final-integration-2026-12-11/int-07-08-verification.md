# INT-07/08 combined verification (JI-PROMPT-2026-12-11-02)

Candidate: integration-candidate-2026-12-10 @9ec37a2 (pre-INT-09
docs). Migration head 0049. Collection: tests/db 878
(db-node-ids-final.txt), total 5,502. Engines: PG16.4/PG17.5
Zonky disposable loopback (system PG16.16 pre-restart runs noted);
executing DSN postgres superuser for suites, search_reader LOGIN
provisioned per CI WS-A pattern; NO_PROXY sanitized incl. lowercase
no_proxy unset (INT-02-ENV-01). Loadavg recorded per run.

## Chain (pass)
fresh→0049, downgrade→0045, re-upgrade→0049: pass PG16+PG17.
Full base cycle (upgrade 0049 → downgrade base → upgrade 0049):
pass PG16.

## DB suites
- PG16 run 1 (pre-provisioning): 816/878 — 62 failures root-caused
  to harness (search_reader NOLOGIN in fresh cluster) + 1 test
  posture pin (0025 zero-policy vs 0047 decision). Fixed:
  provisioning + test aligned to 0047 deny-by-grant (stronger
  assertions). Targeted subsets 55/55.
- PG16 run 2: 875/878; 3 failures fixed (M15 test expectation vs
  fail-closed admission; nonce fixed-value collision → uuid;
  e_ harness tables in RLS catalog scope). int05 75/75.
- PG16 run 3 (fresh DB): 877/878; partition 25k timing fail
  (TimeoutError under load), quiet rerun pass 42s. PARTIAL (B35
  class; S1 timing authority).
- PG17: 877/878; same timing cell, quiet rerun pass 41s. PARTIAL.
- One PG17 run lost to /tmp tmpfs exhaustion (512M) + VM restart
  (INT-02-ENV-02 class); clusters rebuilt on workspace disk;
  evidence above is from rebuilt clusters. No product change.

## Offline (pass)
4,543 passed / 9 skipped / 950 deselected. Skips = integrated-only
halves executed in int05 DB suite + 1 smoke DSN unset.

## INT-08 (pass/partial)
Ruff clean, mypy clean (162 files). ERR-183: greenhouse scale
suite pass quiet PG16 (loadavg 0.63-1.16); INT-05 contended reps
68.89s PG17 / 75.69s PG16 retained. ERR-183 stays PARTIAL-open;
closes only on S1 CI evidence. 125K W1 measured INT-04. 500K not
measured (S4/hosted stage).

## Defects this phase
SEC-2026-12-11-01 fixed (INT-06); SEC-2026-12-11-02 closed local
(INT-06b 0047); SEC-2026-12-11-03 controlled; ERR-D-2026-208 fixed
(INT-05); INT-02-ENV-01/02 environment; INT-07 harness provisioning
+ 3 test-isolation fixes. No thresholds weakened, no tests removed.
