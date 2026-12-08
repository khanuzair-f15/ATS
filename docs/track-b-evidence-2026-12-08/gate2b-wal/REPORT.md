# Gate 2B WAL Investigation — Track B (JI-PROMPT-2026-12-08-01, Decision 2)

Uzair Decision 2 (2026-12-08): full-lifecycle WAL accepted as the
measurement basis; the proposed 4 KB/admission bound NOT approved
(measured 6.6–6.9 KB at 4 workers exceeds it). This report decomposes
the WAL, prices optimization candidates on equivalent workloads, and
proposes evidence-supported revised bounds. **The existing 600 B/slot
bound stands unmet and unrelaxed until Uzair accepts a revision.**
No product code was changed permanently; candidates were priced in
harness variants and verified against the limiter DB test suite.

Environment: disposable PostgreSQL 16.16 (:55444) + 17.12 (:55445),
loopback, fresh clusters, `pg_walinspect` + LSN deltas. VM load
3.9–15.2 across runs (contended, labelled per run). Hosted Supabase
WAL behaviour **not measured** (M29). Worktree
`track-b-limiter-01` at `31a6412`→`19fc158` (B8/B9 landed during the
investigation; baseline measurements use product methods, variants
re-derived against current code and re-verified).

## 1. Headline findings

1. **The 4-worker 6.6–6.9 KB figure is a high-rate contention
   artifact, not the production cost.** At 50 rps/domain with 4
   workers, 1.3–2.1 readmits occur per dispatch (grace
   `min(50 ms, 0.2/50)` = 4 ms; slots 20 ms apart; wake lateness
   under load crosses the next slot → expire + re-reserve). Each
   readmit wastes ≈2.0 KB. At production rates (5 rps, 4 workers)
   readmits are 1–2 per 100 dispatches and lifecycle WAL is
   **3,872 B baseline / 2,829 B advisory-optimized** (measured).
   At 0.5 rps (the Gate 1B default) slots are 2 s apart and the
   ordering rule makes expiry rarer still (estimated; 5 rps is the
   measured proxy).
2. **Where the WAL goes** (3-domain lifecycle, PG16, per dispatch,
   measured): heap HOT updates 894 B (10 row updates: admission
   3 domains + fairness counter + revalidation inflight ×3 +
   finish inflight ×3), B-tree inserts 858 B (reservation 4 indexes
   + waiter 2 indexes), **row-lock records 551 B** (10 lock records
   from three `SELECT … FOR UPDATE` domain locks + reservation
   lock), heap inserts 483 B (waiter + reservation), non-HOT
   updates 191 B (reservation state transitions), commit records
   139 B (4.1 txns/dispatch), prune/delete ≈121 B. Total
   **3,372 B** (PG16) / 3,447 B (PG17).
3. **Row locks are 16% of lifecycle WAL and 100% of poll WAL.**
   `SELECT … FOR UPDATE` writes a lock record per row (≈71 B).
   Fairness polls cost 213 B each (3 locks + commit) at 50 polls/s
   per waiting source ≈ 10.7 KB/s per waiter. Advisory locks
   (`pg_advisory_xact_lock`) write no WAL and remove this entirely.
4. **Rejections are not free today:** a deadline rejection costs
   776 B (waiter insert txn + aborted admission txn + cleanup
   delete txn). An optimistic unlocked pre-check rejects at ~0 B
   and is sound (concurrent admissions only move eligibility
   later).
5. **FPI/checkpoint effects are minor at steady state:** FPI share
   0.7% in a 20-dispatch batch after CHECKPOINT, 0% warm;
   lifecycle-after-checkpoint 3,369 B ≈ warm 3,370 B (small hot
   tables). `wal_compression=on` gave no benefit (3,648 vs 3,372 B,
   within noise; records are small and mostly non-FPI) — not a
   lever, and hosted setting is not ours to assume.
6. **Aggregate volume is modest** (estimated, §5): ≈31 MB/day at
   beta scale, ≈1.2 GB/day at 9,000 tenants baseline (≈0.9 GB/day
   optimized). The bound's purpose is overhead discipline, not
   survival.

## 2. Decomposition (measured, PG16; PG17 within ±10% unless noted)

Method: LSN deltas around isolated phases; statement groups in
their own transactions (LSN does not advance observably
mid-transaction via asyncpg), normalized batches (VACUUM+CHECKPOINT
before batch, warmup discarded, median of 3, autovacuum off for
decomposition only). Empty read-only txn = 0 B (no XID/commit
record); write-txn commit record ≈34 B.

### 2.1 Lifecycle phases (3 domains unless noted)

| Phase | PG16 B/call | PG17 B/call | Notes |
|---|---:|---:|---|
| Waiter insert txn | 389 | 438 | heap + 2 indexes + commit |
| Admission (waiter+txn), 1 domain | 1,289 | 1,456 | |
| Admission, 2 domains | 1,622 | 1,813 | ≈ +170–330 B/domain |
| Admission, 3 domains | 1,784 | 1,948 | |
| Admission, 4 domains | 1,986 | 2,154 | |
| Revalidation (dispatch verdict) | 571 | 571 | locks 213 + reservation update + inflight ×3 + commit |
| Revalidation (retry verdict) | 158 | 158 | locks + commit only; writes nothing else |
| Finish (completed) | 465 | 551 | lock-select 213 + inflight ×3 + reservation update |
| Finish (cancel) | 214 | 215 | lock-select + reservation update |
| Deadline rejection (full path) | 776 | 942 | waiter insert + aborted txn + cleanup delete |
| Fairness-wait poll | 213 | 213 | 3 lock records + commit |
| Cooldown note (2 domains) | 231 | 313 | one UPDATE txn |
| Cooldown note (3, shared) | 324 | 406 | |
| ensure_domains repeat (per task) | 465 | 548 | ON CONFLICT DO UPDATE rewrites 3 rows |
| Prune, populated (550 rows) | 52,584 total | — | ≈96 B/row; empty prune 0 B |
| Full lifecycle 1w (3 domains) | 3,372 | 3,447 | incl. prune amortized, 3 readmits/200 |
| Full lifecycle 4 domains 1w | 4,433 | 3,973 | |
| Full lifecycle 4w @50 rps | 7,014–7,310 | 7,268–7,940 | readmit-churn dominated (§1.1) |
| Full lifecycle 4w @5 rps | 3,872 | not run | readmits 2/100 |

### 2.2 Statement attribution (3-domain admission txn, PG16)

| Statement group | B (own txn) |
|---|---:|
| Lock select (3 rows FOR UPDATE) | 213 |
| Head checks ×3 (plain SELECT) | 0 |
| Domain update ×1 row | 145 |
| Domain updates ×3 (loop or batched — identical) | 348 |
| Fairness counter update (2nd update of source row) | 140 |
| Reservation insert | 771 (heap ≈334 incl. FPI 73; B-tree ≈478 across 4 indexes) |
| Waiter delete (net) | ≈104 |
| Reservation state transition (each) | ≈637 (pair 1,274; partial-index membership churn) |
| Inflight update ×3 domains (each) | ≈331 |

Reconciliation: statement sum ≈1,830 B vs measured admission
1,784 B (statement txns each carry their own commit record;
residual is page-state variance). Index maintenance is ≈55% of
the reservation insert and ≈25% of lifecycle WAL overall.
Transaction overhead: 4.1 write txns/dispatch × 34 B ≈ 139 B
(4%). Claim/fencing overhead: reservation insert 771 B +
fencing-token/state transitions ≈637 B ×2 + reservation lock
≈54 B ≈ 2.1 KB of the 3.37 KB lifecycle — fencing is the
dominant cost class, as mandated by M19/M24.

### 2.3 Gate 1A 460 B reconciliation (equivalent-workload statement)

Gate 1A's ~460 B counted **domain-state updates only** in a
prototype with no waiter row, no reservation row, no fairness
counter, no fencing, no revalidation/finish writes, and a single
transaction. On the same basis today: domain updates ×3 = 348 B +
commit 34 B ≈ 382 B (measured) — the prototype figure is
reproduced on its own basis. The lifecycle adds mandated Gate 2
features: waiter insert+delete ≈493 B, reservation insert 771 B,
state transitions ≈1,274 B, inflight updates ≈662 B, lock records
≈639 B (3 txns), counter 140 B, extra commits ≈102 B, prune
≈96 B. The 600 B bound was written against the prototype basis;
it cannot cover the mandated lifecycle. This is a basis error in
the bound, not a regression in the code.

### 2.4 Successful vs rejected costs

Successful lifecycle 3,372 B. Deadline rejection 776 B (23% of a
success, for zero dispatches). Fairness poll 213 B each (a source
waiting 2 s at 20 ms poll cadence burns ≈21 KB). Revalidation
retry 158 B each (5 ms sleep loop: 9 txns / 2,304 B to ride out a
300 ms concurrency block; 50 ms sleep: 5 txns / 1,696 B).

## 3. Optimization candidates (measured, equivalent workloads)

All deltas on the same bench; correctness = limiter DB suite
(19 tests; baseline 16 pass / 3 environment failures —
`httpx.InvalidURL` in redirect/3xx harness tests, present without
any variant).

| # | Candidate | Measured Δ | Correctness | Risk/notes |
|---|---|---|---|---|
| C1 | Advisory locks instead of `SELECT … FOR UPDATE` (all domain paths incl. cooldown; sorted key order; reservation row lock kept) | lifecycle 3,640→3,081 median (−15%); prod 4w 3,872→2,829 (−27%); recheck 2,872 vs 3,447 | 16/19 = baseline parity | Lock-order discipline must cover every domain-touching path (admission, revalidate, finish, cooldown, ensure upserts take row locks via INSERT…ON CONFLICT — ensure must also take advisory locks or be ordered before; prune touches reservations only). Hash collisions on `hashtextextended` only serialize unrelated domains briefly. |
| C2 | Fold fairness counter into source-row loop UPDATE | −140 B/admission (statement); lifecycle −683 in first run (noise-inflated), combined run below | 16/19 parity | None identified; strictly fewer writes. |
| C3 | Waiter insert inside admission txn (one commit) | lifecycle 3,337 vs 3,952 same-run baseline; combined C2+C3 3,275 | 16/19 parity | Poll retries re-enter txn; waiter row persists (ON CONFLICT DO NOTHING). |
| C4 | Unlocked fairness head pre-check (lock only when head) | poll 213→0 B | 16/19 parity | Pre-check is advisory; locked recheck remains authoritative. |
| C5 | Deadline pre-check before waiter insert | rejection 776→~0 B | 16/19 parity | Sound: eligibility only moves later under concurrency. |
| C6 | ensure_domains SELECT-compare (write only on change) | 465→0 B/task steady-state (conditional upsert alone: 213) | not suite-covered; logic trivial | Config changes still propagate on next task. |
| C7 | Drop `rate_reservation_source_idx` (unused by every query) | ≈−120 B/reservation insert (index share) | 16/19 parity with index dropped | None; no query filters by source_id. |
| C8 | Replace `dispatch_idx` with partial index on live states | plan-verified Index Scan; lifecycle Δ within noise, insert Δ ≈−60–90 B est. | plan verified | Smaller index; prune DELETE by created_at unaffected (seq/age scan on small table). |
| C9 | fillfactor=70 (HOT headroom) | no measurable Δ at bench scale (HOT already 99.9% on rate_domain; reservation state updates are non-HOT by partial-index design) | n/a | May matter at 10k-tenant page fullness; not evidenced — do not adopt on this evidence. |
| C10 | Retry sleep: spacing/concurrency-aware (50 ms floor) | 300 ms block: 2,304→1,696 B | behaviour-preserving | Slight dispatch latency increase ≤45 ms in retry path. |
| C11 | wal_compression=on | no benefit (within noise, slightly worse) | n/a | Hosted setting not controlled by us; rejected as a lever. |
| C12 | synchronous_commit=off | not measured | — | Rejected on durability grounds (pacing-state loss on crash = burst risk); not priced. |

Combined C1+C2+C7+C8 (advisory + folded counter + index trim):
lifecycle median **2,872 B** (recheck runs 3,171/2,871/2,872),
prod-rate 4w **2,829–2,902 B**. C3/C4/C5/C6/C10 remove the
contention/rejection/task-level overheads on top.

## 4. Decision 5 verifications (in scope)

- **Integrated 4-domain config:** PASS both majors — shared domain
  (2 rps) binds slot gaps at exactly 0.5 s; shared cooldown blocks
  dispatch (waited 2.01 s).
- **Admission-attempt accounting completeness:** PASS — LimiterStats
  reconciles exactly with DB ground truth (admissions = reservation
  rows = source admissions_total = dispatches = 30; waiters 0).
- **Migration up/down/re-up:** PASS PG16 + PG17 (alembic
  0026→0024→0026).
- **Fairness under contention:** PASS — 1 flooding + 3 small
  sources at 5 rps: all smalls complete by position 11–15 of 21;
  aging promotion verified separately (aged waiter with worse
  round-robin counter blocks a fresh admission until removed).
- **Pruning + restart safety:** PASS — prune deletes aged history,
  keeps live reservations; cluster restart preserves tokens/
  next_slot exactly, live reservation survives, next slot not
  before pre-restart slot (no fresh burst).
- **Full regression at integration gate:** deferred by design
  (Decision 5); DB collection 262 recorded, S1 guard 247 retained
  until the coordinated operator patch.

## 5. Aggregate projections (estimated)

Assumptions (Gate 1B model): tier mix hot/warm/cool/dormant
10/40/35/15 → 1.6 refreshes/tenant/day; ≈24.1 requests/refresh
(model-implied average); peak hour 3× daily average.

| Scale | Admissions/day | WAL/day baseline (3.37 KB) | WAL/day optimized (≈2.87 KB) | Peak WAL/s |
|---|---:|---:|---:|---:|
| Beta (~234 tenants) | ≈9,000 | ≈31 MB | ≈26 MB | ≈1 KB/s |
| 9,000 tenants | ≈347,000 | ≈1.18 GB | ≈0.99 GB | ≈41 KB/s baseline |
| Cap-bound ceiling (Σ platform caps ≈45/s) | — | — | — | ≈153 KB/s (≈13 GB/day, unreachable under tier demand) |

Per hot domain: 0.5 rps default ⇒ ≤1.7 KB/s; SmartRecruiters
documented 10 rps ⇒ ≤34 KB/s if saturated. All projections
estimated; hosted WAL/IO behaviour not measured.

## 6. Proposed revised bounds (for Uzair's decision)

The 600 B/slot bound is not achievable on the lifecycle basis
without dropping mandated fencing/fairness features; it stands
unmet until replaced. Proposed replacement, each bound measured
on the stated workload (disposable PG16+PG17, hosted not
measured):

1. **Lifecycle WAL ≤ 4.0 KB per successful dispatch** — 3-domain
   config, ≤4 workers, production rates (≤5 rps/domain).
   Evidence: baseline 3,872 B (4w@5rps), 3,372 B (1w). With
   C1+C2+C7+C8 adopted: **≤ 3.2 KB** (measured 2,829–2,902 B).
2. **Admission-attempt WAL ≤ 2.2 KB** (any rate; measured 1,784 B
   @3 domains incl. waiter insert). High-rate (50 rps) lifecycle
   reported informationally with readmit ratio; **readmits
   ≤ 0.05/dispatch at ≤5 rps** (measured 0.01–0.02).
3. **Rejection WAL ≤ 100 B** (requires C5; measured ~0 with
   pre-check, 776 without).
4. **Fairness poll WAL ≤ 50 B** (requires C4; measured 0 with
   pre-check, 213 without).
5. **Per-task provisioning ≤ 100 B** steady-state (requires C6;
   measured 0, currently 465).
6. **Aggregate projection bound (informational):** ≤2.5 GB/day at
   9,000-tenant modelled demand (estimated 1.18 GB baseline).

Adoption of C1–C8+C10 is a code change requiring its own
implementation milestone + Gate 2B re-validation; this report
prices them, it does not adopt them. Bounds 3–5 are only
achievable with their candidates adopted; bounds 1–2 hold on
current code at production rates.

## 7. Not measured / open

Hosted WAL, pooler, and checkpoint behaviour; WAL at
8–10k-tenant domain cardinality under live churn (storage
measured at Gate 2B; WAL/cardinality interaction estimated only);
synchronous_commit variants (rejected, §3 C12); slot-leasing WAL
(not implemented, separate selection); strategy-refresh path
(separate pacing mechanism, unchanged).

## Reproduction

```bash
# disposable clusters: PG16 :55444, PG17 :55445 (fresh, loopback)
alembic upgrade 0026_limiter   # + CREATE EXTENSION pg_walinspect
python wal_bench.py pg16 decomp|lifecycle|workers|fpi|candidates|candidates2|verify
python wal_bench.py pg17 decomp|lifecycle|workers|verify
python restart_test.py phaseA   # restart cluster, then phaseB
WAL_VARIANT=advisory pytest tests/db/test_ratelimit_db.py -p wal_variant_plugin
```

Raw results: `wal_results_*.json`, `aging_check.json`,
`restart_result.json` in this directory.
