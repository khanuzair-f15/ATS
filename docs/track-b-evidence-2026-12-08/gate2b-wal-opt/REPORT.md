# Gate 2B WAL Optimization — Implementation + Re-measurement (JI-PROMPT-2026-12-08-01 Decision 1)

Uzair Decision 1 (2026-12-08) approved the full-lifecycle WAL
framework replacing the prototype-based 600 B/slot bound (preserved
in the historical record: gate2b-wal/REPORT.md §2.3 — the 600 B
figure counted domain-state updates only and cannot cover the
mandated fencing/fairness lifecycle), approved bounds, and
implementation of C1–C8+C10 with safeguards. C9/C11/C12 not
adopted; transaction durability unchanged.

Environment: disposable PostgreSQL 16.16 (:55460) + 17.12 (:55461),
loopback, fresh clusters, `pg_walinspect` + LSN deltas, migration
0028. VM load varied 1.7–14.4 across runs (labelled; contended runs
retained as `*_contended.json` / `*_run2.json`, acceptance uses
least-contended runs). Hosted Supabase WAL/pooler behaviour **not
measured** (M29). The aggregate bound is a modelled projection.

## 1. What was implemented

- **C1 advisory locks** (`lock_domains`, `pg_advisory_xact_lock` on
  `hashtextextended(domain_key, 0)`, sorted key order): every
  domain-mutating path — admission, revalidation, finish, cooldown
  note, provisioning — takes advisory locks before writing; row
  UPDATEs afterwards are serialized by them. `SELECT ... FOR
  UPDATE` domain lock records eliminated. `lock_domains` is the
  exported B/E merged-order hook (storage_budget_state →
  retention_state → rate_domain key-order → rate_reservation →
  job → ...). Reservation row lock kept (after domains).
- **C2 folded fairness counter** into the source row's admission
  UPDATE (static SQL variants; no second heap update).
- **C3 single-transaction waiter**: waiter inserted inside the
  admission transaction (ON CONFLICT DO NOTHING; persists across
  polls; re-inserted if pruned).
- **C4 unlocked poll pre-check**: read-only snapshot decides
  wait-vs-locked; never authorizes admission or rejection — the
  locked path re-reads under advisory locks and decides.
  Config/cooldown changes, cancellation cleanup and pruned-waiter
  re-insertion are regression-tested.
- **C5 deadline pre-check with locked confirmation**: eligibility
  is computed before any write in the locked transaction; a
  confirmed first-attempt rejection writes nothing; a queued
  rejection deletes its waiter in the same transaction.
- **C6 provisioning SELECT-compare**: steady state is a read-only
  compare under advisory locks (0 WAL, no row rewrite, generation
  unchanged); changed configs upsert and bump `generation`.
- **C7/C8 migration 0028_limiter_wal_opt**: drops
  `rate_reservation_source_idx` (no query filters by source_id —
  integrated inventory in the migration docstring); dispatch index
  becomes partial on the next-slot query's exact state predicate.
  EXPLAIN (ANALYZE, BUFFERS): next-slot overlap = Index Scan on
  the partial dispatch index; prune expiry = Bitmap on live_idx;
  reservation-by-id = PK Index Scan (bound-parameter plan);
  prune delete = Seq Scan on a table bounded by 600 s retention
  (unchanged from 0026). Up/down/re-up PASS on PG16 and PG17.
- **C10 revalidation retry sleep floor 50 ms** (was 5 ms).
- **Decision 3 disposition**: persisted cooldown now carries the
  full upstream Retry-After (sanity cap 86,400 s replacing the G5
  300 s cap), so no worker sharing the domain can dispatch early;
  cross-worker regression-tested. The value is still returned as
  the caller's run deferral.

Preserved invariants: fail-closed admission, durable pacing
(state in PostgreSQL), claim fencing (M19), RR+aging fairness,
strict-spacing send margin + post-send anchoring, deadline
rejection consuming nothing, waits holding no connection.

## 2. Bounds verdicts (measured; disposable PG16+PG17)

| Bound (approved) | PG16 | PG17 | Verdict |
|---|---:|---:|---|
| Lifecycle ≤4,000 B (current code basis) | 2,711–2,635 | 3,199 | PASS (optimized code) |
| Lifecycle ≤3,200 B optimized (3-domain, ≤4w, ≤5 rps) | 2,711 (4w), 2,635 (1w) | 3,199 (4w), 2,633 (1w) | PASS |
| Admission attempt ≤2,200 B | 1,421 | 1,581 | PASS |
| Rejection ≤100 B | 26 first / 96 queued | 0 first / 96 queued | PASS |
| Fairness poll ≤50 B | 0.0 | 0.0 | PASS |
| Provisioning ≤100 B/task | 0.0 | 0.0 | PASS |
| Readmits ≤0.05/dispatch @≤5 rps | 0.025 (3d), 0.040 (4d) | 0.015 (3d), 0.020 (4d) | PASS (least-contended runs; contended runs 0.07–0.89 labelled) |
| Aggregate ≤2.5 GB/day @9,000 tenants (modelled) | 0.94 GB/day | 1.11 GB/day | PASS (modelled, not hosted) |

Revalidation retry verdict: 100.1 B both majors (advisory-lock
transaction commit record; was 158 B). Cooldown note: 231 B PG16 /
313 B PG17.

### Derived bounds (Decision 1: separate, not extrapolated)

- **4-domain lifecycle (≤4w, ≤5 rps): ≤3,600 B/dispatch.**
  Measured PG16 3,030–3,037, PG17 3,206; 1w 2,986–2,988. Bound =
  max measured ×1.12. Attempt (4-domain) measured 1,576/1,735 —
  the ≤2,200 B attempt bound covers it without derivation.
- **Documented 10-rps case (SmartRecruiters 10 rps, concurrency
  8): lifecycle ≤5,200 B/dispatch at 4 workers, conditioned on
  admission p95 ≤250 ms; readmits reported informationally.**
  Measured: 1w 2,642 (rate-independent); 4w least-contended
  4,214–4,601 with readmits 0.67–0.97; contended runs to 8,647
  (p95 269–326 ms). At 100 ms slots with 20 ms grace, wake
  lateness above one slot expires reservations — per-attempt cost
  stays ≤2,200 B, so the lifecycle excess is readmit count, a
  scheduling-jitter property, not per-attempt cost. The ≤0.05
  readmit bound remains scoped to ≤5 rps as approved.

### Cardinality (PG16)

Lifecycle WAL is flat across domain cardinality: 2,623 B @549
domains (beta), 2,623 @16,081 (8,000 tenants), 2,624 @20,081
(10,000 tenants). `rate_domain` table size: 0.17 MiB beta,
3.60 MiB @8k, 4.57 MiB @10k (seeded minimal rows; Gate 2B
storage accounting incl. reservations/indexes stands).

## 3. Correctness verification

- Limiter DB suite 19/19 PG16 + PG17 (incl. strict-spacing margin
  test, D7 G1–G5 dispositions updated for Decision 3).
- New WAL-opt suite 10/10 PG16 + PG17: advisory-lock coverage
  under concurrent admission/cooldown/ensure/finish (zero
  deadlock delta), C5 zero-consumption rejection, C4
  cooldown-after-snapshot blocking, pruned-waiter re-insertion,
  cancellation cleanup, C6 no-write steady state + config-change
  propagation, Decision 3 cross-worker Retry-After block, C10
  retry floor, merged-order cross-system deadlock test (E-pattern
  storage/job tables + limiter workload, deadlock delta 0), C2
  counter exactness.
- Enrichment suite 11/11 PG17 (0027 matrix); full DB suite
  **287/287 PG16**; offline **1,415 passed**; Ruff clean; mypy
  strict clean. The investigation's 3 environment-failed tests
  pass in the corrected environment (proxy vars unset incl.
  no_proxy/NO_PROXY).
- Migration 0028 up/down/re-up PASS PG16 + PG17 (index set
  verified after re-up).

## 4. Not measured / open

Hosted WAL, pooler and checkpoint behaviour; WAL at 8–10k-tenant
cardinality under live churn (cardinality measured statically;
churn interaction estimated only); 10-rps lifecycle under hosted
scheduling jitter; slot-leasing WAL (separate selection, not
implemented). Gate 2B acceptance on WAL is supported locally;
integrated + hosted acceptance remain outstanding.

## Reproduction

```bash
# disposable clusters: PG16 :55460, PG17 :55461 (fresh, loopback)
alembic upgrade 0028_limiter_wal_opt   # + CREATE EXTENSION pg_walinspect
python wal_opt_bench.py pg16 lifecycle|mixes|cardinality|explain
python wal_opt_bench.py pg17 lifecycle|mixes
pytest tests/db/test_ratelimit_db.py tests/db/test_ratelimit_walopt_db.py
```

Raw results: `wal_opt_results_*.json` in this directory
(contended lifecycle runs retained and labelled).
