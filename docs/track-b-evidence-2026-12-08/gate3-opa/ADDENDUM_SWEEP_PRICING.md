# B54 reconciliation sweep — bounded-batch pricing (B61)

JI-PROMPT-2026-12-08-01, Uzair closeout item 4 (2026-12-10).
Disposable PG16 (port 55496, chain to 0034) + PG17 spot (55499);
hosted NOT measured. **No hosted sweep is authorized** — this is
the integration preparation plan and its measured price.

## The job (implemented)

`src/jobindex/db/reconcile_sweep.py` + migration
`0034_reconcile_sweep` (provisional numbering; final ids at
central allocation):

- **Bounded batches**: one transaction per batch of
  `batch_clusters` (default 500) stale-version clusters
  (`dedup_version <> 'phase-h-v2-conflict-free'`), selected by
  keyset cursor on cluster id (no OFFSET), one representative per
  cluster reconciled through the ordinary `_assign_dedup` seam.
- **Durable checkpoint**: singleton `dedup_reconcile_sweep` row;
  cursor + `clusters_done`/`batches_done` advance in the same
  transaction as the batch's dedup writes. A killed sweep resumes
  exactly after the last committed batch.
- **Claim fencing**: `claim_sweep` installs a token (takeover
  only when the owner's heartbeat is stale, default 120 s); every
  batch re-verifies the token under the checkpoint row lock — a
  superseded worker aborts with `SweepFenced`.
- **Lock order**: checkpoint row (sweep-private) →
  `dedup:<company>` advisory locks (sorted) → job rows → cluster
  rows (merged Gate C order inside `_assign_dedup`). No other
  path takes the checkpoint row, so no cycle forms with
  ingestion.
- **Idempotence**: reconciled clusters carry the current version
  and are never re-selected; a completed re-run selects 0.
- **Deadline behaviour**: `run_sweep` checks its deadline
  between batches, never mid-batch. At integration the caller
  sizes `batch_clusters` with the approved persistence reserve
  (pool cardinality dominates batch cost — see below) and runs
  the sweep as a fenced worker task under its own activation
  approval.

Tests (`tests/db/test_reconcile_sweep_db.py`, 4 tests): batch
bounding + atomic cursor advancement, claim fencing (live owner
blocks takeover; stale owner fenced out), resume + idempotent
completion, concurrent same-company ingestion. PG16 4/4, PG17
4/4; migration 0034 up/down/re-up PASS on PG17. Regressions:
sweep + convergence + conflict-free suites 16/16 PG16.

## Pricing (one-off sweep, forged pre-amendment pools)

Bench `sweep_pricing_b61.py` (B54 seed: companies of 200 jobs,
40 title groups × 5 postings, one forged conflicting cluster per
group). Results `sweep_pricing_b61_results_55496.json` (PG16),
`..._55499.json` (PG17 spot). Wall times are contended (sibling
agents on 1.5 CPUs; loadavg recorded per run) — WAL and storage
bytes are load-independent. Post-sweep partition equals the
from-scratch conflict-free reference at every pool (0 conflicting
pairs remaining).

| Pool | Forged clusters | Batches | Total s (loadavg 1m) | Batch s median/p95/max | Total WAL | WAL/cluster | Storage transient | Jobs displaced* |
|---|---|---|---|---|---|---|---|---|
| 10k PG16 | 2,000 | 5 | 296.2 (14.1) | 73.4 / 77.6 / 79.0 | 48.9 MB | 24.4 KB | 3.58 MiB | 1,531 |
| 50k PG16 | 10,000 | 21 | 2,009.8 (8.2) | 101.1 / 119.6 / 120.9 | 381.7 MB | 38.2 KB | 4.31 MiB | 1,845 |
| 100k PG16 | 20,000 | 41 | 1,939.8 (5.7) | 49.3 / 61.9 / 71.9 | 760.3 MB | 38.0 KB | 8.57 MiB | 3,667 |
| 10k PG17 spot | 2,000 | 5 | 45.8 (4.7) | 11.1 / 11.2 / 12.3 | 45.4 MB | 22.7 KB | 8.60 MiB | 3,680 |

\* Transient = max sampled `pg_database_size` during the sweep
minus pre-sweep size (dead-tuple/index growth before vacuum);
jobs displaced at B30's measured 2,451 B/job. Final delta equals
the transient in these runs (no vacuum between sampling points);
the space is reusable after vacuum, not retained growth.

Reading the table:

- **WAL per cluster 22.7–38.2 KB** (B54 measured 22–33 KB; the
  checkpointed job adds one small checkpoint-row update per
  batch — negligible). One-off sweep WAL at 100k jobs ≈760 MB —
  a real hosted disk/WAL scheduling cost, not recurring.
- **Batch wall time is pool-fetch dominated**: a 500-cluster
  batch touches up to ~500 companies' 200-job pools (reps are
  ordered by cluster id, spread across companies), so batch cost
  scales with touched pool cardinality, not cluster count alone.
  Integration batch sizing must use reserve accounting
  (`choose_segment_size` inputs), exactly as B54 warned for
  dominant employers. Uncontended batch cost (PG17 spot, loadavg
  4.7): 11.1 s median for 500 clusters over 200-job pools —
  still above a 15 s invocation budget once fetch/validation
  overheads are added, so hosted batches will be smaller than
  500 clusters or sized per-company. Re-measure uncontended at
  integration before sizing hosted batches.
- **Memory**: sweep-only incremental RSS, sampled per batch in a
  fresh process (PG17 spot): **25.7 MB** at 10k. PG16 pool runs
  used process-lifetime VmHWM minus pre-sweep RSS (27.4 / 65.3 /
  177.2 MB at 10k/50k/100k) — an upper bound contaminated by
  seed-phase Python structures in the same process; the
  per-batch-sampled figure is the sweep-attributable one.
  Steady-state sweeps (below) sampled 0–6.9 MB incremental.
  Memory is bounded by touched pool cardinality (column-light
  pool fetch), not corpus size.
- **Storage transient is small** (≤8.6 MiB at 100k, ≈3.7k jobs
  displaced transiently): the sweep rewrites job/cluster rows in
  place; dead tuples are vacuum-reusable. No staging payloads.

## Kill-resume (50k)

Sweep subprocess SIGKILLed after durably committing 3 batches
(300 clusters). New owner claimed (stale-heartbeat takeover),
resumed from the durable cursor, completed the remaining 9,700
clusters in 255.2 s (21 batches). Post-resume partition equals
the from-scratch reference (30,000 groups, 0 conflicts); a final
re-run selected **0 clusters** — no double-processing effects.
(The in-flight batch at kill time rolled back atomically with
its cursor advancement, by construction.)

## Concurrent ingestion (10k)

Sweep (batch 500) racing 40 live dedup touches on the same
companies: both completed (83.4 s wall, contended), sweep
reconciled 1,999 clusters (one cluster reconciled by a touch
first — closure overlap, correctly not double-counted), final
partition equals the reference. The per-company advisory lock
serializes sweep batches against persist-path dedup; no deadlock
observed (test-suite concurrent case also passes PG16+PG17).

## Recurring backstop steady state (50k)

After a full sweep, re-forging a fraction of title groups to
pre-amendment state and re-running the sweep:

| Stale fraction | Clusters | Sweep s | WAL | WAL/cluster | RSS incr. |
|---|---|---|---|---|---|
| 0% | 0 | 0.089 | 8.0 KB | — | 0.0 MB |
| 1% | 100 | 3.775 | 2.12 MB | 21.2 KB | 6.9 MB |
| 10% | 1,000 | 43.952 | 22.96 MB | 23.0 KB | 0.2 MB |

Steady-state cost tracks churn (stale clusters), not corpus
size: a no-op backstop run is one indexed probe (8 KB WAL,
<0.1 s). A daily backstop at 1% churn on a 50k corpus costs
~2 MB WAL/day — negligible against the limiter WAL budget.

## Integration preparation plan (retained)

1. **One-off at Step 6** (B54 Option C): after B migrations land
   (0034 renumbered at central allocation), before S1 dispatch,
   run the sweep as a fenced worker task against the integrated
   candidate; verify partition == reference on the integrated
   corpus (G6/G7 conflict-freedom cases then measure the amended
   policy, not a mix). Hosted corpus today is 152 jobs — seconds;
   the price model above governs 8–10k-tenant scale.
2. **Recurring backstop** (Option B): schedule `run_sweep` with
   reserve-sized batches and a per-invocation deadline; cadence
   daily is ample at measured churn costs. Re-run after any
   backup restore that could reintroduce pre-amendment data.
3. **Batch sizing**: size by touched pool cardinality via the
   approved reserve, not a fixed cluster count; dominant
   employers (single-company pools ≥10k) need per-company
   batches. Re-measure uncontended batch cost at integration.
4. **Activation**: hosted execution needs its own approval +
   hosted re-measurement (wall time under the 15 s budget, WAL
   rate against hosted disk). Until then touch-driven
   reconciliation remains the only active mechanism.

## Skipped / not checked

- Hosted sweep cost and hosted batch sizing (not measured, per
  scope; integration re-measurement required).
- PG17 full pricing matrix (10k spot only; mechanics are
  engine-identical SQL, PG16 costs bound the plan).
- Sweep interaction with staged generations in flight (sweep
  touches persisted jobs only; staged postings reconcile at
  their own persist touch — integration verification item,
  unchanged from B54).
- Batch p95 at n≤3 batches is not meaningful (reported medians
  and maxima used instead).
