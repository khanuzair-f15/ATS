# Register delta — Gate 5 integration (patch-ready)

Coordinator is single writer for shared registers/checkpoint.
Each entry below is the exact proposed patch text with its
target. Evidence: `GATE5_INTEGRATION_REPORT.md` (this
directory), `results_pg16.json`, `results_pg17.json`.

## 1. DEP-C-32 (B contract pin + segment re-proof)

- Pin: V3 → **V3.1**, SHA-256
  `9747214c309f498817e72c2d64baba13b0dff94f61f91b53cef85b711a6ddc03`,
  B74 `42da6a6` / candidate B73 `3492041`, **remotely verified
  @ `2fbe74374f4b26faf20f02a79f96c0ebac798dea`** (blob
  `7b2a55df…`, read-path hash-verified 2026-12-10). §2
  byte-identical V3→V3.1 (15,011 B; PIN-01) — no sizing drift,
  §22 alignment unchanged.
- Segment re-proof: **PASS (local)** — X3-09 (S=500 =
  `choose_segment_size` recomputed; elapsed 5.14 s PG16 /
  2.52 s PG17 ≤ reserve 5.82 s ≤ 12 s; starved segment
  `budget_deferred`) + X3-10 (oversized 19,000 →
  `oversized_pool_reserve` + backoff). Pairs coefficient
  0.001 unchanged (approved). Remaining: hosted coefficient
  re-measurement at activation (unchanged).
- B matrix alignment: 46 rows — 31 PASS local / 11 PARTIAL /
  1 BLOCKED (B35) / 3 NOT MEASURED (B75). B53 `R_part`
  adoption PENDING Uzair; C does not adopt (unchanged).

## 2. DEP-C-33 (change-rate f / churn c)

- Status: PARTIAL retained. Gate 5 measurement (synthetic,
  shared-20 wiring): sustainable churn c≈1.7%/cycle (demand
  12/run ≤ claims 13.3, staleness 1 run, X3-12); c=5% is the
  overload-labelled regime (X3-13). Planning 0.20 retained;
  post-beta re-measurement on real boards remains the open
  duty (no real boards in Gate 5 scope).

## 3. M24 mapping (41 IDs)

- X3: PARTIAL → **PASS** (X3-01…13, PG16+PG17; production-
  shaped M25 remainder covered: shared budget, deadline
  budgets, source restrictions, transient failures, fairness,
  large board, repeated refresh, deadline exhaustion;
  dictionary-bump convergence via E2E-11).
- X4: PARTIAL → **PASS** (X4-00…08, PG16+PG17; integrated
  admission conformance vs B live limiter; C admission
  0 B/job verified).
- Other 39 IDs: PASS re-proven (matrix repeat 121/121 both
  engines on integrated chain).
- **Counts: PASS 41 · PARTIAL 0 · NOT-RUN 0. Overall M24
  PASS at local integrated-disposable scope.** Activation-
  phase items stay BLOCKED_APPROVAL (kill-switch live
  re-proof QF-11(b); production-secret vectors; salt rotation
  drill; epoch-manager automation proof; Gate 4 worker proof;
  integrated definer re-verification after 0035 lands;
  dictionary activation; hosted V1/V6; B53 adoption; B35
  controlled-load run; C7 125K + D-2 realized-density —
  Step 6).

## 4. New problem IDs

- **RM-C-G5I-01** — C assembled chain lagged B head (0032 vs
  0035; B limiter needs 0034 `last_poll_at`). FIXED in Gate 5
  assembly (chain extended, F mf2 relinked in copy). Status:
  CLOSED (local); Step 6 assembly inherits extension; C 0035
  renumber after B `0035_reconcile_sweep` with lineage
  re-verification.
- **RM-C-G5I-02** — dict-bump re-extraction breaks on retired
  skills in existing evidence (`_with_record` snapshot
  divergence → autoflush persists `skill_dict_version` ahead
  of write-back → registry fence rejects → persist tx fails).
  FIXED (`src/jobindex/skills/worker.py`: snapshot mirrors
  staged write) + regression test
  `test_with_record_mirrors_staged_write_pins` + E2E-11/12/13
  both engines. Status: FIXED + VERIFIED.
- **RM-C-G5I-03** — greenhouse-scale ingest wall-clock ceiling
  (63.7 s vs 60 s) under cell contention; identical on
  pre-Gate-5 chain; functional assertions pass; bound
  unchanged. Status: OPEN — controlled-load re-verification
  at integration gate (joins B35/ERR-183). Segment A reported
  264/265 both engines with this single labelled failure.

## 5. Counts (exact, Gate 5 run)

- Gate 5 harness: **41/41 PASS PG16, 41/41 PASS PG17**
  (PIN-01; V1-01…04; X3-01…13; X4-00…08; E2E-01…14+10b).
- Offline: 1,895 passed / 0 failed / 1 skipped / 303
  deselected (merged baseline 1,894; +1 regression test).
- DB: A 264/265 (RM-C-G5I-03), B 17/17, C 21/21 — both
  engines. Gate 3c 40/40 both. Matrix 121/121 both.
- V1: simulated P=R=1.0 (held-out 532, seed 20261210);
  production V1 NOT MEASURED; watchlist not_measured.

## 6. Standing boundaries (unchanged)

Dictionary DO NOT ACTIVATE (production); Gate 4 activation
disabled; hosted revision 0021 untouched, extraction off;
quota numerics `not_frozen`; V6 hosted benchmark remains the
production gate; integration accepted: no; production ready:
no. No push from this branch (local commits only).
