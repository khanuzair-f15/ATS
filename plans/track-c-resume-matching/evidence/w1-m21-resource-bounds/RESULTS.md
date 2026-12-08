# W1 Results — M21 Computational Bounds (disposable PG16 local; hosted not measured)

## 1. Setup recap

Scratch PG 16.15 cluster, `shared_buffers=256MB`, `work_mem=16MB`,
`max_parallel_workers_per_gather=2`, port 55441. Corpus: 125,000 jobs,
112,618 eligible, mean 8.52 skills/job, universe 14,000 (seed 20261208;
see README). Scoring (M16): `score=floor(10000·matched_w/user_w)`, guard
`skill_count<5 ⇒ score=floor(score·skill_count/5)`, order
`final_score DESC, sort_at DESC, id ASC`, cap 5,000, `bounded=true iff E>5000`.

**Rows processed** = Σ (actual rows × loops) over all plan nodes
(EXPLAIN ANALYZE JSON). **Rows scored** = candidates entering full scoring
(shape A: E; shape B: min(E,5000)). **Buffers** = shared hit + shared read
at the top node (all warm: read=0 in every run; temp written=0).
Times are medians of 5 runs on a contended 1.5-CPU cell (load avg 5–10);
treat them as upper-bound local indications, not hosted expectations.

Primary scoring implementation (both shapes): candidates via partial GIN
`&&`, `matched_w` from intarray intersection `skill_ids & user_ids`
unnested and joined to `weights`, grouped per job. A naive per-row
correlated-subquery variant was also measured and rejected (§7).

## 2. Resource table per class × shape (measured)

| class | E | shape | rows processed | rows removed | rows scored | buffers | exec ms (median / max) |
|---|---:|---|---:|---:|---:|---:|---:|
| common {1,2,3} | 31,622 | A score-all | 328,471 | 0 | 31,622 | 1,895 | 1,201 / 2,561 |
| common | 31,622 | B pre-rank | 169,882 | 0 | 5,000 | 1,898 | 391 / 595 |
| mixed10 | 8,925 | A | 82,092 | 0 | 8,925 | 1,939 | 295 / 665 |
| mixed10 | 8,925 | B | 72,799 | 0 | 5,000 | 1,942 | 403 / 652 |
| rare | 317 | A | 3,184 | 0 | 317 | 327 | 14 / 90 |
| rare | 317 | B | 3,818 | 0 | 317 | 330 | 57 / 69 |
| single {1} | 27,787 | A | 232,306 | 0 | 27,787 | 1,871 | 845 / 1,305 |
| single | 27,787 | B | 128,371 | 0 | 5,000 | 1,874 | 813 / 1,020 |
| max200 | 103,157 | A | 1,366,549 | 0 | 103,157 | 3,536 | 14,587 / 15,680 |
| max200 | 103,157 | B | 500,650 | 0 | 5,000 | 3,539 | 5,608 / 8,494 |

Plan shape (all classes, both shapes): Bitmap Index Scan on the partial
GIN → Bitmap Heap Scan (exact blocks; heap ≈1,850 blocks for common) →
intersection unnest (64,362 exploded rows for common A; 368,598 for
max200 A) → weights join → aggregate → top-N heapsort → Limit. No seq
scans, no temp spills, `Rows Removed by Filter = 0` everywhere (the GIN
recheck is exact for `&&`; eligibility predicates ride the partial-index
predicate + recheck). Full plans in `explain/`.

Findings:

1. **The result bound does not bound resources (M21's core point, measured).**
   Shape A scores all E candidates: rows processed ≈ 9–13× E (exploded
   intersection rows dominate), up to 1.37M rows / 103K scored for max200.
2. **Buffers are nearly shape-invariant** (≈1.9K for common/mixed/single,
   3.5K for max200): both shapes must visit every candidate heap page via
   the GIN bitmap. Pre-ranking saves CPU (scoring work), not I/O. Buffer
   cost is driven by E and heap scatter, not by the cap.
3. **Planner misestimate:** the planner estimates 1,131 rows for the common
   `&&` predicate vs 31,622 actual (28× low), so no parallel plan is
   chosen. Gate 1 must not assume parallel execution; if parallelism is
   wanted it needs an explicit mechanism (e.g. `parallel_workers` table
   setting) proven by plan evidence at Gate 4.
4. **max200 breaches the 2 s statement timeout in this environment under
   both shapes** (A ≈14.6 s, B ≈5.6 s median; even the fastest B run was
   4.8 s). Common A (1.2 s median, 2.6 s max under contention) has
   inadequate headroom. On an uncontended host these times will fall
   (investigation measured 97 ms common warm), but M21 criteria must be
   set so the timeout is a backstop, not the normal path — see §8.
5. Shape B's saving is real where E ≫ 5,000 and scoring dominates
   (common: −48% rows processed, −67% time; max200: −63% rows, −62%
   time) and **negative where E is small** (rare: +20% rows, 4× time;
   mixed10: −11% rows but +37% time — the pre-rank sort + second scoring
   pass costs more than it saves at E≈9K).

## 3. Recall of shape B vs uncapped reference (measured; M26 definitions)

Uncapped reference = shape A without LIMIT. `Recall@K = |TopK_B ∩
TopK_ref| / min(K,E)`. Complete capped-sequence overlap = |B's 5,000 ∩
reference's first 5,000| / min(5000,E).

| class | E | R@20 | R@100 | R@500 | seq overlap | B Top-20 exact | A prefix exact |
|---|---:|---:|---:|---:|---:|---|---|
| common | 31,622 | 1.000 | 1.000 | 1.000 | 0.844 | yes | yes |
| mixed10 | 8,925 | 1.000 | 1.000 | **0.870** | 0.604 | yes | yes |
| rare | 317 | 1.000 | 1.000 | 1.000 | 1.000 | yes | yes |
| single | 27,787 | 1.000 | 1.000 | 1.000 | 0.802 | yes | yes |
| max200 | 103,157 | 1.000 | 1.000 | 1.000 | 0.659 | yes | yes |

Against the proposed M26 thresholds (R@20 ≥0.95, R@100 ≥0.90, R@500
≥0.85): shape B **passes on this corpus**, but mixed10 R@500 = 0.870
clears 0.85 by only 0.02 — inside distribution noise. The complete
capped sequence diverges far more than Top-K recall suggests: only
60–84% of B's 5,000 belong to the reference's first 5,000. Pages beyond
~500 under B are materially different results, not just reordered ones.
M26's criterion set does not bound this; Gate 1 should decide explicitly
whether deep-page divergence is acceptable product behaviour or needs a
sequence-overlap floor (recommendation in §8).

Why B's Top-K is perfect here: overlap-count pre-rank correlates strongly
with weighted score at the head (full/near-full matches dominate), and
ties break identically (`sort_at DESC, id ASC`). The divergence grows
with rank depth as count-vs-weight ordering separates. This is
distribution-dependent: a corpus where high-weight rare skills matter
more at the head would degrade B's R@20 first. Gate 4 must re-measure on
the integrated corpus; B must not be frozen on this synthetic evidence
alone.

`bounded` flag: correct in all classes (true iff E>5,000; rare E=317 →
false, and B≡A there: recall 1.0, sequence 1.0, as required when
E≤5,000). Shape A capped output equals the uncapped prefix exactly in
all classes (proves no unordered LIMIT). Determinism: 20 identical
common-A requests → 1 distinct SHA-256 of the id sequence.

## 4. Keyset deep-page cost (measured)

Common class, shape A: first page (LIMIT 20) = 318,511 rows processed,
1,145 ms median; deep page after rank 4,000 (keyset predicate on
`(final_score, sort_at, id)`) = 314,510 rows processed, 2,222 ms median,
same 1,895 buffers. **Keyset pagination does not make match pages cheap:**
every page re-generates and re-scores all 31,622 candidates because the
score is computed, not indexed. Page cost is O(E), not O(page) — the
data-pagination discipline still applies (no OFFSET blow-up, no
duplicates for unchanged jobs), but M21 resource criteria must budget
per-page cost ≈ full-query cost for every page of a capped sequence.
This also means a 250-page walk of a capped sequence costs ~250× the
single-query resources; the `match:{client}` quota must account for
page walks, not just first pages.

## 5. Timeout, cancellation and connection cleanup (measured)

Method: single persistent psql session (`timeout_session.out`) +
FIFO-held session inspected from a second connection
(`timeout_fifo_session.out`). Worst-case query = common shape A.

- Baseline (no timeout): count=31,622 in 734 ms.
- `BEGIN; SET LOCAL statement_timeout='50ms'` → query cancelled with
  `ERROR: canceling statement due to statement timeout`; **no partial
  result** (the `SHOULD_NOT_APPEAR` row never printed).
- After `ROLLBACK` on the **same connection**: `SELECT 1` OK;
  `current_setting('statement_timeout') = 0` (**SET LOCAL did not leak**);
  normal candidate-count query returned 31,622.
- Second-connection inspection while the session sat idle after rollback:
  `state=idle, xact_start=NULL` — **no open transaction, connection
  returned clean**.
- `SET LOCAL statement_timeout='2s'`: worst case completed (31,622) in
  960 ms — inside the contract timeout on this run.
- Reuse cycles: 3× (cancel at 50 ms → rollback → `SELECT 42` +
  timeout-setting check) all clean.
- NullPool pattern: every script execution above ran on a fresh
  connection with immediate successful queries (local simulation of
  NullPool + pre-ping; a cancelled statement cannot poison a connection
  that is discarded, and the reused-connection cycles prove the pooler
  leg's requirement locally). Hosted pooler behaviour **not measured**.

Verdict: **PASS** — forced cancellation mid-scoring returns the contract
error, leaves no partial result, no open transaction, no leaked
`SET LOCAL`, and the same connection serves the next query correctly.

## 6. Score correctness spot-checks (measured, hand-verified)

Weights: w1=2399 (df 27,787), w2=2694 (df 20,693), w3=2959 (df 15,882);
user_w({1,2,3})=8,052. (`score_checks.txt`)

- Job 42, skills {1,2,3,4}, count 4, full match: raw 10,000 → guard
  ⌊10000·4/5⌋ = **8,000** ✓ (boundary below 5).
- Job 79, skills {1,2,3,4,5}, count 5, full match: **10,000** ✓
  (boundary at 5, no scaling).
- Zero-df: corpus min df = 3, so a synthetic dictionary row (skill
  14001, w=12,630, df=0) was inserted in a transaction: user {1,14001}
  → user_w=15,029 (zero-df skill counts in user_w ✓); job matching only
  skill 1 scores ⌊10000·2399/15029⌋ = **1,596** = hand computation ✓.
  Rolled back; row absent afterwards.
- Prepared statement (`PREPARE m(int[])`, 6 EXECUTEs of common A):
  completed, last EXECUTE 874 ms — no generic-plan pathology observed
  locally (plan remains GIN bitmap; per conn-prepared-statements, named
  prepared statements still need session-mode/unnamed discipline under
  transaction pooling in production).

## 7. Rejected implementation pattern (measured)

Per-row correlated scoring subqueries (`bench.py`,
`bench_results_naive.json`): common A = 1,976 ms median, **194,972
buffers** (103× the primary implementation) from per-candidate weights
index probes (SubPlan loops=6,074, 34,854 buffers in one subplan);
max200 A = 16,429 ms, 1,108,730 buffers. Semantically identical results,
resource-unacceptable. Gate 1 should name the intersection-join scoring
form (or equivalent single-pass aggregation) as the required
implementation pattern and forbid per-candidate correlated subqueries in
the match path. A weights-array-subscript variant was also tried and was
worse (common 3,955 ms; per-query `array_agg` + detoast) — rejected.

## 8. Search interference (measured, pgbench; proxies)

Search proxies (tsvector-free): light = indexed `ORDER BY sort_at DESC,
id ASC LIMIT 20`; heavy = same + GIN overlap filter {21,45,90}. Baseline
20 s single-client; load = 4 (and separately 2) concurrent clients looping
common shape A (avg match latency under load: 3.32 s @4 clients, 2.32 s
@2 clients — concurrency inflates match latency itself ~3×).

| search | condition | n | p50 ms | p95 ms | p99 ms | p95 Δ vs base |
|---|---|---:|---:|---:|---:|---:|
| light | baseline | 24,702 | 0.294 | 1.590 | 6.064 | — |
| light | +2 match clients | 5,518 | 0.327 | 3.961 | 49.628 | +2.37 ms (×2.5) |
| light | +4 match clients | 3,528 | 0.487 | 9.679 | 58.401 | +8.09 ms (×6.1) |
| heavy | baseline | 6,163 | 1.215 | 9.406 | 47.229 | — |
| heavy | +2 match clients | 1,455 | 1.922 | 45.999 | 64.982 | +36.6 ms (×4.9) |
| heavy | +4 match clients | 1,076 | 4.013 | 61.375 | 76.901 | +52.0 ms (×6.5) |

Interpretation: p50 degrades modestly (light +0.19 ms @4 clients); p95/p99
degrade sharply because match queries are long CPU-bound statements on a
1.5-CPU cell — search tail latency is scheduler/queueing-bound. Absolute
values are environment-specific (baseline p95 already noisy under cell
contention), but the multiplier structure is the transferable signal:
unbounded match concurrency taxes search tail latency ~5–6× at 4
concurrent worst-case matches. The `match:{client}` quota + a global
match-concurrency bound are therefore load-bearing, not decorative.

Proposed interference budget for Gate 1 (to be re-measured at Gate 4/5 on
the integrated corpus and at V6 hosted): at the quota-bounded match
concurrency (recommend ≤2 concurrent match executions per instance until
V6 evidence exists), search-proxy p95 degradation ≤ +5 ms (light) and
≤ +40 ms (heavy), p50 degradation ≤ +1 ms. Measured @2 clients: light
+2.37 ms ✓, heavy +36.6 ms ✓ (inside, with little headroom); @4 clients
both budgets fail. If Gate 4 cannot meet the budget at 2 concurrent
matches, the concurrency bound drops to 1 or shape B becomes mandatory
for E>5,000 classes (B's common-class CPU is ~⅓ of A's).

## 9. Recommended Gate 1 numeric resource-bound criteria

Criteria are stated per class on the disposable 125K production-shape
corpus, evidenced by `EXPLAIN (ANALYZE, BUFFERS)`. Rows/buffers bounds
carry ~1.5× headroom over measured values to absorb production row-width
growth; time bounds are expressed against the 2 s statement timeout with
a re-measurement duty (this cell's contention inflates times several-fold;
Gate 4 freezes the time numbers on the integrated corpus, Gate 5/V6
re-proves hosted). A criterion breach at Gate 4/5 is a defect to explain,
not a tuning suggestion.

| class | max rows scored | max rows processed | max buffers (hit+read) | time budget (Gate 4 freeze) |
|---|---:|---:|---:|---|
| common (E≈31.6K) | 5,000 (B) / 31,622 (A) | ≤200,000 (B) / ≤500,000 (A) | ≤4,000 | ≤500 ms median, ≤1,000 ms p95 |
| mixed10 (E≈8.9K) | ≤8,925 | ≤130,000 | ≤4,000 | ≤400 ms median |
| rare (E≤500) | ≤500 | ≤6,000 | ≤700 | ≤100 ms median |
| single (E≈27.8K) | 5,000 (B) / 27,787 (A) | ≤200,000 (B) / ≤350,000 (A) | ≤4,000 | ≤500 ms median |
| max200 (E≈103K) | 5,000 (B mandatory) | ≤750,000 | ≤6,000 | ≤1,000 ms median, hard ≤2,000 ms |

Cross-cutting criteria:

1. **Result vs resource bounds stated separately everywhere** (M21): cap
   5,000 bounds returned rows only; the table above bounds resources.
2. **Per-page budget:** every keyset page (first and deep) must satisfy
   the same rows/buffers/time bounds as the first page (§4: page cost is
   O(E)); quota accounting charges per page.
3. **Timeout headroom:** median execution ≤25% of the 2 s timeout and
   p95 ≤50% per class at Gate 4; a class whose p95 exceeds 50% must
   adopt shape B (or a stronger bound) before Gate 5. Cancellation
   behaviour per §5 is a Gate 4 contract test (forced 50 ms timeout:
   contract error, no partial result, idle connection, no SET LOCAL
   leak, next query unaffected).
4. **Interference budget:** §8 budgets at the frozen match-concurrency
   bound (≤2 concurrent match executions until V6).
5. **Implementation pattern:** single-pass intersection scoring only;
   per-candidate correlated subqueries forbidden (§7). Plan evidence
   must show partial-GIN Bitmap Index Scan, zero seq scans on `jobs`,
   zero temp spills at `work_mem=16MB`.
6. **Recall (M26, unchanged thresholds):** R@20 ≥0.95, R@100 ≥0.90,
   R@500 ≥0.85 with min(K,E) denominators, re-measured at Gate 4/5.
   **Addition proposed:** complete capped-sequence overlap reported
   alongside, with a Gate 1 decision on a floor (measured here:
   0.60–0.84). Recommendation: floor 0.75 for classes where B is used,
   or explicit product acceptance that results beyond rank ~500 under B
   are a different (bounded) result set — never silently presented as
   the uncapped ranking's continuation.
7. **Planner assumption ban:** criteria must pass under the planner's
   actual (misestimating) plans; any reliance on parallel execution
   requires plan evidence, not settings.

## 10. Shape decision: (a) stands as default; (b) justified conditionally

**Recommendation: shape (a) score-all-then-cap remains the default;
shape (b) is justified only where it buys a material resource reduction
inside the recall thresholds — on this evidence: common and max200
classes (E ≥ ~25K), and it is required for max200-class queries to have
any chance inside the 2 s timeout.**

Justification:

- B passes M26 Top-K thresholds on this corpus (all classes), with
  mixed10 R@500=0.870 uncomfortably close to the 0.85 floor and
  capped-sequence overlap as low as 0.604. That is not a margin on
  which to make B the universal default.
- B's resource saving is material exactly where A is dangerous:
  common −67% time / −48% rows processed; max200 −62% / −63%. Where E
  is small (rare, mixed10) B is neutral-to-worse and adds a second
  ordering to maintain and test.
- Even B does not rescue max200 inside 2 s in this contended
  environment (5.6 s median). Gate 1 therefore needs, in addition to B
  for large-E classes, at least one of: (i) re-measurement on
  uncontended/integrated hardware proving ≤1 s median (the
  investigation's 97 ms common suggests large headroom exists on a
  quieter host — but that is **not measured** for max200); (ii) a
  stronger pre-rank (e.g. pre-rank cap below 5,000 with recall
  re-proof, or weight-aware pre-score); (iii) an explicit Gate 1
  decision that 200-skill requests are served bounded-and-slower under
  a separate quota class, still inside the 2 s timeout via (i)/(ii).
  What Gate 1 must not do is freeze shape A for max200 on the
  assumption that the 5,000 cap bounds its cost — §2 measures that it
  does not (103,157 scored, 1.37M rows processed).
- Decision rule proposed for Gate 1 freeze: **E ≤ 5,000 → shape A
  (B≡A anyway). 5,000 < E < 25,000 → shape A, subject to the §9 time
  headroom criterion. E ≥ 25,000 → shape B permitted (and required if
  A's p95 breaches the headroom criterion), subject to M26 recall +
  sequence-overlap floor re-proven at Gate 4/5.** E is known only after
  candidate generation; the implementation can count candidates during
  the bitmap scan phase and branch — Gate 4 must prove the branch
  itself is deterministic (same E ⇒ same shape ⇒ same sequence) and
  that `bounded`/metadata never leaks which shape ran beyond the
  contract's own semantics.

## 11. Limitations

Synthetic distribution (nested-commons approximation); disposable local
only on a contended 1.5-CPU cell (times inflated, hosted/cold **not
measured**); production rows are wider (buffers will grow); search
proxies are tsvector-free; pooler leg is local simulation only. Every
number above is labelled disposable-PG16-local and must be re-measured
at Gate 4 (contract), Gate 5 (integrated) and V6 (hosted) before any
launch claim (M7/M21).
