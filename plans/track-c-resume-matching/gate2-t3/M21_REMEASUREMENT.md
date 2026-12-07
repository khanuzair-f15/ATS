# M21 re-measurement (T3 work item 5) — contended cell; rows/buffers measured

**Environment (measured):** disposable PostgreSQL 16.15, Track E harness
cluster `pg16-fresh` on 127.0.0.1:55436, fresh database
`trackc_t3_matching_20261208`, `shared_buffers=128MB` (harness default;
W1 used 256MB), session `work_mem=16MB`,
`max_parallel_workers_per_gather=2`. Corpus: frozen 125,000-job
synthetic (seed 20261208, 112,448 eligible of 125,000), accepted `idf1000_ln_v1`
weights, single-floor scoring, `sort_at DESC NULLS LAST` (3% NULL —
W1 had none). Hosted: **not measured**.

**Contention (measured):** host load average was 17.04 / 10.53 / 7.38 at
start, 18.71 after corpus load, 16.61 at end (4 vCPUs visible; sibling
tracks active throughout). This is **more contended than W1's cell**
(load 5-10). Consequences, applied strictly:

- **Rows processed and buffers are hardware-independent: measured,
  verdicts below stand.**
- **All times are contended upper bounds. Time verdicts against the
  binding targets (median ≤500 ms, p95 ≤1,000 ms) are NOT MEASURED**
  by this run. No contended number is presented as uncontended.
- **The 200-skill worst case remains UNRESOLVED.**

## Rows / buffers vs frozen criteria (measured)

Criteria: Gate 1 freeze section 5 (≈1.5x headroom over W1). Rows
processed = Σ (Actual Rows × Actual Loops) over all plan nodes (W1
definition). Buffers = shared hit+read at top node; temp written = 0 in
every run.

| class | E | shape | rows proc (measured) | rows criterion | verdict | buffers | buffers criterion | verdict |
|---|---:|---|---:|---|---|---:|---|---|
| common | 32,167 | A | 658,662 | ≤500,000 | **FAIL** | 1,821 | ≤4,000 | pass |
| common | 32,167 | B | 226,515 | ≤200,000 | **FAIL** | 1,821 | ≤4,000 | pass |
| mixed10 | 8,943 | A | 145,484 | ≤130,000 | **FAIL** | 1,862 | ≤4,000 | pass |
| mixed10 | 8,943 | B | 108,168 | ≤130,000 | pass | 1,862 | ≤4,000 | pass |
| rare | 336 | A | 5,726 | ≤6,000 | pass | 330 | ≤700 | pass |
| rare | 336 | B | 6,398 | ≤6,000 | **FAIL** (marginal) | 330 | ≤700 | pass |
| single | 28,214 | A | 433,218 | ≤350,000 | **FAIL** | 1,796 | ≤4,000 | pass |
| single | 28,214 | B | 164,650 | ≤200,000 | pass | 1,796 | ≤4,000 | pass |
| max200 | 103,230 | A | 2,938,037 | B mandatory | n/a | 3,459 | ≤6,000 | pass |
| max200 | 103,230 | B | 634,675 | ≤750,000 | pass | 3,459 | ≤6,000 | pass |

**Why rows exceed W1's measurements (defect in this run's SQL form, not
in the criteria):** W1 measured common-A at 328,471 rows processed with
its intersection-join formulation. This run's `JOIN LATERAL unnest(...)
GROUP BY` formulation produces a plan with roughly 2x the counted rows
(per-candidate lateral loops dominate the Σ rows×loops metric), while
buffers match W1 closely (1,821 vs 1,895) — the I/O footprint is the
same; the counted CPU-side row flow is plan-shape-dependent. Gate 4
must adopt W1's measured plan form (or prove an equal-or-better rows
count) before claiming the rows criteria; the criteria themselves are
not relaxed. Shape B's rows saving is confirmed directionally (common
−66%, max200 −78% vs A in this formulation).

Rows scored: A = E per class; B = min(E, 5,000) (5,000 for all bounded
classes, 336 for rare) — matches the frozen definitions.

## Times (contended — reported, not verdicted)

Median / p95 of 5 runs after 1 warmup, load 17-19 throughout:

| class | A median ms | A p95 ms | B median ms | B p95 ms |
|---|---:|---:|---:|---:|
| common | 2,695 | 2,991 | 813 | 1,687 |
| mixed10 | 542 | 891 | 454 | 1,476 |
| rare | 49 | 77 | 5 | 12 |
| single | 1,909 | 2,882 | 849 | 1,111 |
| max200 | 17,125 | 19,349 | 7,561 | 9,425 |

Run-to-run spread is large (e.g. common B: 303-1,687 ms), confirming
scheduler-bound measurement. Against the binding targets these numbers
prove nothing in either direction: **time criteria NOT MEASURED**.
max200 breaches the 2 s timeout under both shapes in this environment,
exactly as W1 found; the 200-skill case stays **UNRESOLVED** pending an
uncontended re-run (plan below) or a stronger pre-rank.

## Deep-page cost (measured)

Common shape A, keyset page after rank 4,000 (predicate from
`keyset.keyset_predicate`): 644,702 rows processed, 1,821 buffers,
2,323 ms contended — vs first page 658,662 rows / 1,821 buffers.
Confirms W1: **per-page cost ≈ full-query cost O(E)**; the per-page
budget rule stands.

## Timeout cancellation + cleanup (measured, PASS)

max200 shape A under `SET LOCAL statement_timeout='50ms'` in a
transaction: cancelled with statement-timeout error, no partial result;
same connection immediately reusable (`SELECT 42` OK);
`statement_timeout` back to `0` after the transaction (no SET LOCAL
leak); zero non-idle backends on the database afterwards; zero advisory
locks in `pg_locks`. Mirrors W1 section 5 on this formulation.

## Admission overhead (measured)

`try_acquire_pg` (two try-locks worst case path measured as
acquire-first-slot): median 0.24 ms, p95 1.11 ms, n=50, contended cell.
Lock-manager overhead is negligible against the 500 ms median target;
M18 storage remains 0 tables / 0 bytes (see `ADMISSION_DESIGN.md`).

## Search non-interference (contended — NOT MEASURED verdict)

Light search proxy (`ORDER BY sort_at DESC NULLS LAST, id ASC LIMIT 20`
over eligible rows, indexed), 200 iterations: baseline p95 3.68 ms;
with 2 concurrent admitted match executions (common shape A loop) p95
53.0 ms; delta **+49.3 ms**. The baseline itself is contention-inflated
(W1 baseline p95 was 1.59 ms) and sibling-track load (16.6) cannot be
separated from the two match workers' effect on this cell, so the
interference budget (+5 ms light) is **not measured** by this run —
neither passed nor failed. The raw delta is recorded for Gate 4/5
comparison and must be re-measured uncontended before any claim.

## Shape metrics on the frozen corpus (measured, Python reference)

Accepted thresholds: R@20 ≥0.95, R@100 ≥0.90, R@500 ≥0.85, overlap
≥0.75. Shape A equals the uncapped reference prefix exactly in every
class (**pass**). Shape B:

| class | E | R@20 | R@100 | R@500 | seq overlap | B verdict |
|---|---:|---:|---:|---:|---:|---|
| common | 32,167 | 1.000 | 1.000 | 1.000 | 0.854 | **pass** |
| mixed10 | 8,943 | 1.000 | 1.000 | **0.818** | **0.605** | **FAIL** (R@500 + overlap) |
| rare | 336 | 1.000 | 1.000 | 1.000 | 1.000 | **pass** (B≡A) |
| single | 28,214 | 1.000 | 1.000 | 1.000 | 0.802 | **pass** |
| max200 | 103,230 | 1.000 | 1.000 | 1.000 | **0.609** | **FAIL** (overlap) |

Notes: single 0.802 passes the 0.75 floor (accepted correction
confirmed). mixed10 R@500 = 0.818 **fails** here although W1 measured
0.870 — the difference is the weight formula (accepted
`floor(1000·ln)+1` vs W1's `round(1000·ln)+1000`) plus 3% NULL
`sort_at` tie-break movement; W1's 0.02 margin was inside distribution
noise, as W1 itself warned. Thresholds are unchanged; shape B remains
conditional and is **not** justified for mixed10/max200 classes on this
evidence. Top-20 is exact for B in every class.

## Re-measurement plan (what an uncontended pass requires)

1. Quiet cell or dedicated window: load average < 1 per core sustained;
   record load before/during/after as here.
2. Adopt W1's exact intersection-join SQL form; verify rows processed
   returns to W1-class values (common A ≈328K) before timing.
3. `shared_buffers=256MB` to mirror W1; 5+ runs after warmup; report
   median/p95 per class against ≤500 / ≤1,000 ms; max200 must pass
   median ≤1,000 ms and hard ≤2,000 ms to resolve.
4. Interference: pgbench-style search proxies (light + heavy) at 0/2/4
   match executions; verdicts against +5 ms / +40 ms p95 budgets.
5. Repeat on PG17 for the rows/buffers table (plan-shape parity).
6. Gate 4 freezes time numerics from that run; Gate 5/V6 re-prove
   integrated/hosted. Until then: **200-skill UNRESOLVED, time
   criteria NOT MEASURED, interference NOT MEASURED.**
