# Acceptance matrix — JI-PROMPT-2026-12-11-02 (INT-09)

Categories: PASS / FAIL / PARTIAL / BLOCKED / NOT RUN / NOT MEASURED.
Evidence scopes kept distinct: local integrated-disposable (this
matrix) ≠ CI (S1 dispatched 2026-12-12: DB 880/880 x2 both legs,
offline FAILED 15F/2E — CI-2026-12-12-02/03/04 fixed locally,
closure = S1 rerun green) ≠ hosted (0021, untouched).
Candidate head at matrix freeze: see checkpoint §67. Migration
head 0049_c_epoch_manager. DB collection 878 (re-measured,
db-node-ids-final.txt); total collection 5,502.

| # | Requirement | Verdict | Evidence |
|---|---|---|---|
| 1 | INT-01 input freeze + baselines | PASS | INT-01 manifest; 9/9 remote HEADs read back exact |
| 2 | Migration chain 0025-0049 explicit revisions | PASS | fresh→0049, →0045→0049, base cycle PG16; →0049 PG17 (INT-07) |
| 3 | B77 quarantine (0046) cross-worker + restart | PASS | 9/9 PG16+PG17 (INT-02/03, re-run INT-04 merge, INT-07 suite) |
| 4 | B↔E fencing/storage vs §66 constants | PASS | Step 2 E3/E4/E5 preserved; seam re-proof INT-04; DB suite INT-07 |
| 5 | V3.2 re-pin + diff | PASS | INT-05: §7/§2A byte-identical, pin ad028552 |
| 6 | D M1-M20 (excl. M15/M17 cells) | PASS | INT-05 75/75 PG16, 101/101 PG17 combined |
| 7 | M15 B77 quarantine cells | PASS | INT-07 M15 cells at 0049 (persist/never-shorten/malformed) |
| 8 | M17 hosted spacing | NOT MEASURED | hosted gated; S1/hosted evidence required |
| 9 | §7.2 66-connector traces | PASS | INT-05: one dispatch/send ×65, Comeet token-blocked |
| 10 | PERF-02/03/04 + C-3 @0.85 | PASS | INT-05 PG16 81/81; PG17 80/81 + solo pass (B35 class) |
| 11 | ERR-D-2026-208 send-path bypass | PASS (fixed) | INT-05 regression suite 75 nodes |
| 12 | ERR-183 ingest ≤60s | PARTIAL | quiet PG16 scale pass INT-08; contended reps 68.9-75.7s INT-05; closes only on S1 CI |
| 13 | C slice integration | PASS | INT-04 slice table; merge 0048/0049 verified |
| 14 | DEP-E-I7 seam X1-X14 | PASS | 38/38 PG16+PG17 at 0049 (INT-04 merge) |
| 15 | RM-C-G5-01 serving path | PARTIAL | evidence measured (INT-04 Task C); adoption = Uzair decision; view path fails buffers, V2 fails common buffers, V2+V4 fails rare buffers (1,664>700) |
| 16 | RM-C-G5-02 Shape-B bound | PARTIAL | open gate, criteria unchanged |
| 17 | Density-12 storage sensitivity | PARTIAL | 215.22 >200 at 12.013 (above realized basis); guard fail-closed >≈9.43 |
| 18 | Matching latency (max200) | PARTIAL | shape-A max100/200 fail median/p95 targets on all variants (INT-04) |
| 19 | Dictionary v1 activation / C2 review | BLOCKED | DO NOT ACTIVATE; reviewers unconfirmed |
| 20 | F roles/RLS/grants (SEC-01/02/03) | PASS | INT-06 130/130, INT-06b 159/159 probes; zero non-RLS app tables |
| 21 | Publication/revocation/kill-switch/nonce | PASS | INT-06 suites 123+123, INT-07 full suite |
| 22 | DB suites PG16 (878) | PARTIAL | 877/878 full-run; partition 25k timing fail full-run, pass quiet rerun (B35 class, S1 authority) |
| 23 | DB suites PG17 (878) | PARTIAL | 877/878 full-run; same timing cell pass quiet rerun |
| 24 | Offline suite | PASS | 4,543 passed / 9 skipped (integrated halves in int05 DB suite) |
| 25 | Ruff/mypy | PASS | clean (INT-08) |
| 26 | 125K W1 storage/latency basis | PASS (measured) | INT-04 Task C W1 125K; §66 freeze stands |
| 27 | 500K workload | NOT MEASURED | existing plan gates 500K to S4/hosted stage; not run under -02 local scope |
| 28 | S1 CI PG16+PG17 | FAIL | 2026-12-12 run on 9f78dce4: DB 880/880 x2 both legs (CI-01 closed); offline 15F/2E/4514P/21S (dictionary provisioning + embedded-IP + skips, CI-02/03/04 fixed locally, clean-checkout rehearsal §69); rerun = Uzair, not yet dispatched |
| 29 | Hosted acceptance (SEC-08 etc.) | BLOCKED | hosted set separately gated; zero hosted contact |
| 30 | Preservation (candidate branch) | PARTIAL | package prepared INT-09; push awaits fresh approval |
| 31 | G6-PUSH (C set) | BLOCKED | manifest 26dbf07a… 132 files prepared; approval separate |

Readiness: implementation COMPLETE (local); integration COMPLETE
(local integrated-disposable); CI acceptance FAILED (DB proven; offline fixes local, rerun pending); hosted
readiness NOT MEASURED; production readiness NO.
