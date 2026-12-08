# C3 — Matching performance report (JI-PROMPT-2026-12-08-07 / C3)

**Environment (measured):** disposable PostgreSQL 16.16, harness
127.0.0.1:55436, fresh database `trackc_c3_20261208`,
`shared_buffers=128MB` (harness default; W1 used 256MB),
`work_mem=16MB`, `max_parallel_workers_per_gather` 2 (4 in the focused
timing block). Corpus: frozen 125,000-job synthetic (seed 20261208,
112,448 eligible), accepted `idf1000_ln_v1` weights, 3% NULL `sort_at`.
Host: 4 vCPUs visible, 1.5 shared CPUs (cell). Hosted: **not measured**.

**Contention (measured, recorded per block):** host load ranged
15.9 → 1.0 (1-min) across runs; sibling assignments C2/C4/C5/C6 active.
Rows/buffers are hardware-independent and their verdicts stand. Times
are labelled with the load at measurement; the focused timing block
(`bench_timing_focus.json`) ran at the lowest loads observed
(1-min ≈1–5). No contended number is presented as uncontended; hosted
performance remains **not measured** (V6 decides production acceptance).

**Thresholds (untouched):** R@20≥0.95, R@100≥0.90, R@500≥0.85,
capped-sequence overlap≥0.75; median ≤500 ms, p95 ≤1,000 ms binding;
2 s statement timeout; ≤2 concurrent match executions.

## 1. Shape A exactness at broader candidate sets — PASS (measured)

PG Shape A (W1 single-pass form `A_W1`, and the weight-array form
`A_ARR`) reproduces the Python uncapped reference prefix **exactly**
(`exact_prefix=True`, sequence overlap 1.000) on all 12 classes —
W1 five (common, mixed10, rare, single, max200) plus broader sets
(common5 E=34,005; common20 E=37,792; mixed20 E=12,447; rare10
E=1,113; single_rare E=112; max200b E=89,972; common_rare_pair
E=28,308) — in both PG runs (`bench_c3_results.json`,
`bench_pruned_results.json`, `bench_timing_focus.json`). Python-level
exactness on two seeds is asserted in `test_shapes_b2g.py`
(19 tests passed incl. existing shape suite).

## 2. M21 rows defect fix — PASS (measured)

Adopting the W1 single-pass plan form (GIN bitmap → unnest of the
intarray intersection → weights join → HashAggregate `sum(weight)`
GROUP BY id → top-N sort) fixes the T3 rows defect. Rows processed
(Σ Actual Rows × Actual Loops) vs frozen Gate 1 criteria:

| class | E | A_W1 rows | criterion | verdict | A_T3 rows (defect form) | buffers A_W1 | criterion |
|---|---:|---:|---|---|---:|---:|---|
| common | 32,167 | 432,165 | ≤500,000 | **pass** | 658,662 (fail) | 1,821 | ≤4,000 pass |
| mixed10 | 8,943 | 91,499 | ≤130,000 | **pass** | 145,484 (fail) | 1,862 | ≤4,000 pass |
| rare | 336 | 3,709 | ≤6,000 | **pass** | 5,726 | 330 | ≤700 pass |
| single | 28,214 | 263,933 | ≤350,000 | **pass** | 433,218 (fail) | 1,796 | ≤4,000 pass |
| max200 | 103,230 | 2,051,333 | B mandatory | n/a | 2,938,037 | 3,459 | ≤6,000 pass |

Frozen Shape B rows: common 201,515 vs ≤200,000 **fail (marginal,
+0.8%)**; mixed10 83,168 pass; rare 4,718 pass; single 139,650 pass;
max200 609,675 ≤750,000 pass. The common-B marginal rows failure is
recorded, not waived; B2g/A-pruned supersede B for broad classes
(§3–4) and need Gate 4 rows criteria of their own (proposed §5).

`A_ARR` (weight-array subscript sum, no weights join) cuts rows
further (common 203,013; max200 836,245; single 151,077) and is exact;
it is the cheapest exact scoring form measured.

## 3. Pre-rank designs vs accepted floors (measured, Python + PG)

Frozen Shape B **fails** mixed10 (ovl 0.605, R@500 0.818), max200
(0.609), mixed20 (0.472, R@500 0.940), common_rare_pair (0.803 but
R@500 0.848 <0.85) on the frozen corpus; consistent on seed 20261209.
Stratified per-skill quota **fails broadly** (ovl 0.03–0.50 on broad
classes) — rejected.

**Shape B2g** (implemented in `shapes.py`): overlap-count pre-rank to
width 20,000 ∪ rare-skill holders (df<2% of N) top-5,000 by rare
matched weight, exact rescore, cap 5,000. **Passes every accepted
floor on all 12 classes, both seeds** (Python: ovl 1.000 everywhere;
PG: exact prefix on all classes). Width sensitivity: W=10,000 fails
only common_rare_pair; W=30,000 passes all — the rare guard is what
closes the pair class at W=20,000.

**A-pruned** (exact branch-and-bound): score the overlap-top-20,000
pool; bound = ⌊10000·O_excl·w_max/user_w⌋; bound < S5 (5,000th
score) proves the exact Shape A prefix. Proof holds at W=20,000 on
every E>20,000 multi-skill class, both seeds (max200: bound 301 <
S5 324; max200b: 231 < 284; common20: 1,492 < 2,003). Single-skill
and common_rare_pair cannot prove (bound ≥ S5 by construction) and
fall back to full A — route those directly to A_ARR/A_W1.

**Routing rule (measured basis):** E≤20,000 → A_ARR/A_W1 (exact,
cheap); multi-skill E>20,000 → A-pruned (exact, proof per query,
fallback A); single/pair → A_ARR. B2g is the conditional alternative
where an approximate-but-floor-passing shape is preferred over the
proof fallback; both need Gate 4/5 re-proof before production use.

## 4. 200-skill worst case — NOT RESOLVED on this cell; quota class proposed

Times (focused block, lowest loads observed; 11 runs; load recorded
in `bench_timing_focus.json`):

| class/form | workers | median ms | p95 ms | min ms |
|---|---|---:|---:|---:|
| max200 a_arr | 4 | 1,086 | 1,479 | 990 |
| max200 b_wide | 4 | 1,078 | 1,275 | 985 |
| max200 a_pruned | 2 | 2,591 | 2,820 | 1,918 |
| max200b a_pruned | 2 | 794 | 1,361 | 715 |
| max200b a_arr | 2 | 1,133 | 1,632 | 643 |
| common a_arr | 2 | 137 | 185 | 114 |
| single a_w1 | 4 | 98 | 161 | 95 |

Every non-200 class meets median ≤500 / p95 ≤1,000 ms in the
low-load block (common, single, mixed10, pair, common5/20, rare*).
The 200-skill classes do not: best measured max200 median ≈1,078 ms
(b_wide, w4) and min ≈985 ms — roughly 2× the median target on this
1.5-shared-CPU cell, and max200 A_W1 under a 2 s statement timeout
**does not complete** (cancelled cleanly, connection reusable —
measured). Parallel workers 4 help a_arr/b_wide (~2×) but do not
close the gap here. Hosted compute differs; this cell cannot prove
or disprove hosted acceptance — V6 remains the production gate.

**Quota-class proposal (decision required; thresholds not relaxed
unilaterally):** queries with >100 user skills (or Σdf(user skills)
above a Gate-4-frozen bound) form a separate match quota class:
≤1 concurrent execution (within the ≤2 global bound), A-pruned/B2g
form mandatory, 2 s statement timeout retained, `bounded: true`
semantics unchanged, and class-specific time numerics frozen at
Gate 4 from the V6 hosted benchmark (proposal: median ≤1,000 ms,
p95 ≤2,000 ms for this class only). If hosted V6 shows the standard
targets met, the class collapses back into the standard quota.
Alternative if the quota class is rejected: cap standard-class user
skills at 100 (product decision; 200-skill queries return a
documented quota error).

## 5. Proposed Gate 4 criteria for new forms (for freeze, ≈1.5× measured)

| form/class | rows (measured) | proposed criterion | buffers (measured) | proposed |
|---|---:|---:|---:|---:|
| A_ARR common | 203,013 | ≤310,000 | 1,821 | ≤4,000 |
| A_ARR max200 | 836,245 | ≤1,260,000 | 3,459 | ≤6,000 |
| A-pruned max200 (Q1) | 1,253,698 | ≤1,900,000 | 3,459 | ≤6,000 |
| B2g max200 | 2,128,922 | ≤3,200,000 | 5,724 | ≤8,600 |
| B2g mixed10 | 223,468 | ≤340,000 | 3,643 | ≤5,500 |

B2g rows exceed A_W1 on broad classes (pre-rank + pool rescore +
rare aggregate); A-pruned/A_ARR are preferred where exactness is
required. B2g rare-class rows (37,423) come from the rare-holder
aggregate over all rare holders — route E≤20,000 to A instead (§3).

## 6. Interference + timeout (measured, contended label)

Light-search p95: baseline 1.38 ms → 3.00 ms with 2 concurrent
match executions (delta +1.62 ms, within the +5 ms light budget) at
load 8.8 — indicative only, re-measure uncontended at Gate 4/5.
Timeout: max200 A_W1 at 2 s cancelled, connection reusable, no
leak (measured). Per-page cost remains O(E) (T3 finding stands;
A-pruned deep pages re-run Q1 — Gate 4 cursor design must bound
this, e.g. epoch-pinned pool materialization is out of scope here).

## Verdicts

- (1) Shape A exactness broader sets: **PASS** (PG = Python reference, 12 classes).
- (2) 200-skill: stronger pre-rank delivered (B2g floors pass; A-pruned exact) but time targets **not met on this cell** → quota-class proposal above; hosted **not measured**.
- (3) M21 rows defect: **fixed** — W1 plan form passes all frozen A rows criteria; B common marginal rows fail recorded.
- (4) Broad candidate sets (E≥25,000: common, single, common5, common20, max200, max200b, pair): recall/sequence re-proven — B2g and A-pruned exact/pass; frozen B fails mixed10/max200/mixed20/pair.
- Outstanding production acceptance (not passed): 200-skill time targets (quota decision), hosted V6, Gate 4 criteria freeze for new forms, uncontended interference re-proof.

## Evidence

`proto_results.json`, `proto_guarded_results.json`,
`proto_pruned_results.json`, `bench_c3_results.json`,
`bench_pruned_results.json`, `bench_timing_focus.json` in this
folder; tests `tests/skills/matching/test_shapes_b2g.py`
(19 passed with existing shape suite); Ruff clean on src/tests,
Mypy strict clean on `shapes.py`.
