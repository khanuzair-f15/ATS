# Checkpoint §33 draft (patch-ready)

Target: `plans/track-c-resume-matching/PRESERVATION_CHECKPOINT_2026-12-08.md`,
append after §32. Coordinator is single writer for the checkpoint;
this draft is the exact proposed text.

---

## 33. Gate 5 integration verification — X3 + X4 + end-to-end (2026-12-10)

Gate 5 integration verification executed on branch
`track-c/overnight-gate5int` (base `55c6503`, merged overnight
tree). Full record: `c7-gate3-entry/gate5-int/GATE5_INTEGRATION_REPORT.md`.
Local commits only, no push; hosted untouched. Disposable
PG16 :55591 / PG17 :55592, synthetic data only (M23 0 classes);
cell contended throughout (load ≈3.9–4.8 on 1.5 CPUs) —
contended timing labelled, never upgraded.

**B pin V3→V3.1, remotely verified:** §2 byte-identical
V3→V3.1 (15,011 B; §2A 8,365 B incl. heading — PIN-01), so the
§22 alignment carries unchanged. B60–B74 preservation landed
(B75 `a5c406e`); C verified via read path: remote
`2fbe74374f4b26faf20f02a79f96c0ebac798dea`, contracts blob
`7b2a55df…` hashes to pinned SHA-256 `9747214c…`. B matrix
46 rows: 31 PASS local / 11 PARTIAL / 1 BLOCKED (B35 timing) /
3 NOT MEASURED. B53 `R_part` adoption still PENDING Uzair — C
does not adopt. **RM-C-G5I-01:** C's assembled chain lagged B
head (stopped at 0032; B limiter needs 0034 `last_poll_at`) —
Gate 5 assembly extended to B `0035_reconcile_sweep` (V3 §8
order); Step 6 assembly inherits it, C 0035 renumber duty
stands.

**X3 PASS (13/13 both engines):** production-shaped M25
convergence — shared 20/run budget never exceeded (38 runs),
restricted board fail-closed until grant (drain run 19),
transient failures re-eligible (poison stays
`unavailable_retryable`, attempts unconsumed), deadline-
exhaustion defers cleanly, repeated refresh skips current
(0 detail calls), fairness no starvation (max wait 35 runs).
Tiers: T1 drained exactly at W=6, T4/T5 inside frozen W, T7
unbounded-lag label confirmed (overload 28>19 → 8 unserved/run,
no partial writes); steady-state staleness 1 run at demand
12 ≤ claims 13.3. DEP-C-32 segment re-proof PASS (S=500
recomputed, elapsed ≤ reserve 5.82 ≤ 12; oversized 19,000
blocked with backoff); DEP-C-33 planning value retained
(sustainable c≈1.7%/cycle measured; post-beta re-measurement
open).

**X4 PASS (9/9 both engines):** integrated admission
conformance on one stack — B limiter rejection consumes
nothing, cooldown blocks then admits, concurrency cap holds
across instances; extraction deferral preserves attempts and
recovers; match admission races admit exactly 2 standard /
1 quota (advisory slots, no double-admission); quota-within-
total saturation correct; **C admission = 0 B/job** (100
admissions: limiter rows/sizes delta 0); HTTP saturation →
503 `MATCH_ADMISSION_FULL` + Retry-After, epoch unchanged.

**End-to-end PASS (15/15 both engines):** ingestion →
normalization → extraction hook → VA occurrence → canonical
union → epoch publish → POST /api/match → keyset walk exact
vs uncapped reference (274/817/467/239), R@20/100/500 =
overlap = 1.000 vs frozen floors (synthetic corpus);
mid-walk publish pinned to epoch 1 (877/877); revocation
closes presence + weights same-tx per 0035 (rollback
restores; committed → 503/400 restart semantics; republish
df_docker 239→149 = exactly E2's contribution); dictionary
bump: flip closes serving (sentinel 200), artefact-missing
defers fail-closed (E2E-10b), re-extract converges
(v2_success=1164, retired SQL fenced), v2 walk 403/403,
cursor retirement 503→400 `MATCH_CURSOR_DICT_RETIRED`.

**RM-C-G5I-02 FIXED (product defect):** dict-bump
re-extraction crashed when existing evidence contained a
skill retired in the new version — `_with_record` snapshot
diverged from the staged fenced write and autoflush persisted
`skill_dict_version=2` against stale evidence (registry fence
rejection, whole persist tx failed). Fix: snapshot mirrors
the staged write exactly (`worker.py`); regression unit test
+ E2E-11/12/13. **RM-C-G5I-03 OPEN:** greenhouse-scale ingest
ceiling 63.7 s vs 60 s under cell contention (identical on
pre-Gate-5 chain; §32/ERR-183 precedent; bound unchanged;
controlled-load re-verification at integration gate).

**V1:** fresh-partition protocol (seed 20261210) — simulated
P=R=1.0 on 532 held-out, leakage 0; watchlist tokens
not_measured (support 9–11 < 30); **production V1 NOT
MEASURED** (no permitted real data; never substituted).

**Regression repeat (integrated chain):** offline 1,895/0/1/
303 (baseline 1,894 + 1 regression test); DB A 264/265 both
engines (1 = RM-C-G5I-03 ceiling), B 17/17, C 21/21; Gate 3c
40/40 both; M24 matrix 121/121 both. Ruff clean (src/tests);
mypy strict clean on changed product file.

**M24 mapping: X3 PARTIAL→PASS, X4 PARTIAL→PASS; counts
PASS 41 / PARTIAL 0 / NOT-RUN 0 — overall M24 PASS at local
integrated-disposable scope.** Activation-phase items remain
BLOCKED_APPROVAL (§30): kill-switch live re-proof,
production-secret vectors, salt rotation drill, epoch-manager
automation proof (harness resolutions are manual M22 §4.2),
Gate 4 worker proof, integrated definer re-verification after
0035 lands, dictionary activation, hosted V1/V6, B53
adoption, B35 controlled-load run, C7 125K + D-2 (Step 6).
Dictionary DO NOT ACTIVATE; Gate 4 activation disabled.
Integration accepted: no. Production ready: no.
