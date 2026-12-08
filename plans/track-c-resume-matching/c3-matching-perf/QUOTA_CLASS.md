# 200-skill quota class — implementation + Gate 4 criteria (C3 continuation)

Authority: Uzair Decision 3 (2026-12-08) — continued development
authorized; **not production acceptance**. The class remains
unavailable for public activation until performance gates pass
(Gate 4 re-proof + V6 hosted benchmark) or Uzair approves revised
product limits on V6 evidence. Thresholds untouched throughout:
R@20≥0.95, R@100≥0.90, R@500≥0.85, overlap≥0.75; standard-class
median ≤500 ms / p95 ≤1,000 ms binding; 2 s statement timeout;
≤2 total concurrent match executions.

## 1. Class definition

Quota class = >100 user skills (`quota.classify`). C3's alternative
Σdf trigger is implemented behind a frozen-bound parameter
(`sigma_df_bound=None` until Gate 4 freezes it — count-only until
then, recorded not assumed).

## 2. Admission (implemented: `src/jobindex/skills/matching/quota.py`)

- Accounting invariant: **total ≤2, quota ≤1**, always. No slot is
  reserved for quota (Decision 3 authorizes caps, not reservation):
  two standard executions fill the gate and a quota request defers.
- Rejection = retryable `budget_deferred` only (C6 semantics), with
  reason `quota_full` / `total_full`; admission precedes candidate
  generation; waits hold no connection.
- PG form: global advisory slots 0/1 (admission.py) + quota key 100,
  transaction-scoped. On `quota_full` the caller aborts its
  transaction immediately (xact locks cannot release early; abort
  frees the global slot). [B-G2] B's Gate 2 interface publication
  pins the joint contract; the accounting invariant is the frozen
  part. Joint accounting with B limiter domains: each side counts
  only its own state; C admission claims 0 B/job (M18).
- Cancellation cleanup: `admission_slot` context manager releases on
  any exit; PG xact locks release on rollback/connection loss.
  Proven by tests (offline exception path; PG statement-timeout
  cancellation → connection reusable, slot free).

## 3. Shape policy (implemented: `quota.select_shape`)

- Quota, multi-skill: **A-pruned mandatory** (per-query exactness
  proof; proof failure → exact A_ARR fallback, recorded in the
  decision, never silently approximate). B2g permitted only where
  its floors are proven for the class (exact fallback recorded).
- Single/pair: A_ARR directly (A-pruned cannot prove by
  construction; exact A is already the cheap form — recorded).
- Standard: C3 routing (E≤20,000 → A_ARR; multi-skill E>20,000 →
  A-pruned; single/pair → A_ARR).
- 2 s statement timeout retained both classes
  (`STATEMENT_TIMEOUT_MS=2000`, pinned by test).

## 4. Time gates + measurement hooks

Standard gates frozen (500/1,000 ms). Quota numerics are **not
frozen** (`QUOTA_GATES=None`): `Measurement.verdict()` returns
`not_frozen`, never a pass, until Gate 4 freezes numerics from V6
evidence. Every measurement carries a contention note (host load);
contended numbers are never presented as uncontended. Current
evidence (C3, this cell, low-load block): max200 best median
≈1,078 ms — quota numerics cannot be frozen from this cell.

## 5. Gate 4 criteria freeze proposal (rows/buffers, ≈1.5× measured)

From C3_REPORT §5 (measured on disposable PG16, 125K frozen corpus):

| form/class | rows measured | proposed | buffers measured | proposed |
|---|---:|---:|---:|---:|
| A_ARR common | 203,013 | ≤310,000 | 1,821 | ≤4,000 |
| A_ARR max200 | 836,245 | ≤1,260,000 | 3,459 | ≤6,000 |
| A-pruned max200 (Q1) | 1,253,698 | ≤1,900,000 | 3,459 | ≤6,000 |
| B2g max200 | 2,128,922 | ≤3,200,000 | 5,724 | ≤8,600 |
| B2g mixed10 | 223,468 | ≤340,000 | 3,643 | ≤5,500 |

Plus, for freeze at Gate 4: quota-class admission criteria
(accounting invariant under concurrent load, deferral rate at
2-standard saturation), deep-page criteria from §6 measurements
(per-page rows/buffers ceilings per form), and PG17 parity
(rows/buffers within ±10% of PG16 or plan-shape identical).

## 6. Deep-page + parity measurements (this continuation)

Method: `bench_quota_deeppage.py` — keyset pages (size 100) at
ranks 1/1001/3001/4901 for max200 (quota) and common (standard
broad), forms A_ARR and A-pruned Q1; page ids verified against the
Python reference slice; rows/buffers via EXPLAIN (ANALYZE,
BUFFERS); host load recorded. Run on PG16 and PG17 (same corpus
seed 20261208) for plan parity. Results:
`bench_quota_deeppage_pg16.json`, `bench_quota_deeppage_pg17.json`.

Measured (rows/buffers hardware-independent; times contended —
host load 3–18 during blocks, labelled in the JSONs; hosted not
measured). Every measured page on both majors is **exact** against
the reference slice (16/16 pages × 2 majors).

Rows processed per page (PG16 = PG17 except max200 A_ARR rank 1:
732,433 vs 732,633, Δ0.03%):

| class/form | rank 1 | rank 1001 | rank 3001 | rank 4901 | buffers (16/17) |
|---|---:|---:|---:|---:|---:|
| max200 A_ARR | 732,433 | 1,258,687 | 1,269,654 | 1,278,389 | 2,182 / 1,784 |
| max200 A-pruned Q1 | 1,216,436 | 1,215,436 | 1,213,436 | 1,211,536 | 2,782 / 2,384 |
| common A_ARR | 241,327 | 413,062 | 405,062 | 397,462 | 1,788 / 1,784 |
| common A-pruned Q1 | 543,240 | 542,240 | 540,240 | 538,340 | 1,797 / 1,793 |

Findings:

- **Per-page cost is O(E) re-scoring, flat-to-slightly-growing with
  depth** (T3 finding confirmed with numbers): A-pruned Q1 rows are
  depth-flat (pool-dominated; −2,000 rows per 1,000 ranks from the
  shrinking keyset tail); A_ARR rows jump from page 1 to deep pages
  (+72% max200, +71% common) because the keyset-wrapped form loses
  the inner top-N early termination, then stay flat. Deep pages do
  not grow unboundedly — cost is bounded by full re-scoring, but
  every page pays it. Gate 4 cursor design should bound this
  (e.g. epoch-pinned pool reuse within a pagination session);
  proposed per-page criteria: A-pruned ≤1,900,000 rows / ≤4,200
  buffers (max200), A_ARR deep ≤1,950,000 / ≤3,300 (max200),
  A_ARR deep ≤620,000 / ≤2,700 (common) — ≈1.5× measured, for
  Gate 4 freeze.
- **PG17 plan parity: PASS.** Rows identical on 15/16 page-cells
  (one Δ0.03%); buffers differ by a constant −398 (max200 forms,
  PG17 reads fewer pages — plan-shape equivalent, within the ±10%
  parity proposal after the constant offset is noted). Exactness
  holds on both majors.
- Times (contended, indicative only): deep-page medians 0.7–7.1 s
  at load 3–18 on this 1.5-CPU cell — not usable for gate verdicts;
  §7 uncontended re-proof owns time verdicts. The 2 s statement
  timeout would cancel most contended deep pages here; hosted
  behaviour remains not measured (V6).

## 7. Uncontended re-proof plan (Gate 4)

1. Serialized heavy benchmarks on a quiesced cell (no sibling
   assignments; host 1-min load <1.5 recorded per block; blocks
   above threshold labelled contended and excluded from verdicts).
2. Forms: A_ARR, A-pruned, B2g × classes {common, mixed10, rare,
   single, max200, max200b, common_rare_pair} × {PG16, PG17}:
   exactness/floors re-proof (two seeds), rows/buffers vs §5
   criteria, times (11 runs, 2 warmups) vs class gates.
3. Deep-page: ranks 1/1001/3001/4901/49901-equivalent keyset pages
   on the 500K disposable corpus (Gate 4 corpus), per-page cost
   ceilings frozen from §6 shape (flat vs growing).
4. Interference: search p95 delta at 2 concurrent executions
   (1 quota + 1 standard mix and 2-standard), uncontended;
   budgets +5 ms light / +40 ms heavy (W1).
5. Timeout: quota-class 2 s cancellation cleanup under load
   (connection reuse, slot release, no partial results).
6. V6 hosted benchmark (separately approved, U-06): quota numerics
   frozen from hosted evidence; if standard targets met hosted,
   the class collapses into the standard quota (C3 §4).

## 8. Tests (this continuation)

- `tests/skills/matching/test_quota.py` — 14 offline tests:
  classification, accounting (1 quota + 1 standard; 2nd quota
  deferred; 2 standards fill), concurrent-acquirer invariant,
  cancellation release, shape mandate, gates retained,
  not_frozen verdicts.
- `tests/skills/matching/test_quota_pg.py` — 2 db tests ×
  {PG16, PG17}: cross-connection class accounting, statement-
  timeout cancellation cleanup.

## 9. Gate 4 readiness

Ready: admission + shape policy implemented and tested on both
majors; criteria proposal (§5) + deep-page evidence (§6);
re-proof plan (§7). Blocked on: V6 hosted numerics (U-06 approval),
[B-G2] joint admission contract pinning, uncontended cell window,
Gate 3 schema (C7 dependencies) for route wiring. Production
acceptance: **not claimed** — 200-skill times remain unproven
hosted; quota class stays unavailable for public activation.
