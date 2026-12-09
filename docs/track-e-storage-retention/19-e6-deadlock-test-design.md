# 19 — E6: Joint Claim-Fencing Verification Design (Cross-System Deadlock + Fencing Matrix)

**Assignment:** JI-PROMPT-2026-12-08-07 E6. Implementable test spec
for Gate C verification, built from `15-gatec-joint-review.md`
(PASS WITH CHANGES). No code changed in either worktree; B5 supplies
the harness hooks named in §5.
**Mandatory skills read:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices (`lock-deadlock-prevention`,
`lock-short-transactions`, `lock-skip-locked` applied).
**Status words:** pass / fail / partial / measured / estimated /
not measured / blocked. Everything here is a *design* until executed;
no result below is claimed.

## 1. Contract under test (from file 15, codified in E `MERGED_LOCK_ORDER`)

**Phase order per run (no nested holding):** rate admission → fetch
(no locks held) → storage reserve → persist → finalize. Claim-time
storage band read is advisory only; authoritative reserve is
post-fetch.

**Merged global lock order** for any transaction touching both
systems:

```
storage_budget_state → retention_state → rate_domain (domain_key order)
→ rate_reservation → job → job_cluster → job_occurrence
→ change_event → job_tombstone → storage_admission_reservation
```

E positions 1–2, 3–8 preserved; B's domains-before-reservation order
preserved verbatim; rate tables before job rows (the only plausible
cycle: persist waiting on a rate slot while holding job locks that
B's revalidation path needs).

**Invariants the matrix must prove:**
- I1 Zero deadlocks across all concurrent mixes (`pg_stat_database.deadlocks` delta = 0).
- I2 No transaction waits on `storage_budget_state` while holding job/tombstone locks.
- I3 Exactly-once admission per identity under claim races (`job_origin_identity` unique; fenced true-up applies once).
- I4 A stale worker never persists, never double-counts storage, never refunds/consumes a rate slot twice.
- I5 Storage fail-closed defers (never drops): every denial leaves a `quota_deferred` tombstone; closures/updates still persist; consumed rate slot not refunded.
- I6 No orphan reservations on either side after kill/fence/rollback (TTL + sweep + finalize obligations).

## 2. Test environment (entry criteria)

- Disposable PG16 (E harness `pg16-fresh`, port 55436) **and** PG17
  (55437) — both engines, per Phase 2 parity discipline.
- Integrated schema: explicit-revision upgrade 0024 → 0025 →
  0026_limiter (B's down_revision fixed at integration, file 15
  change 1; RLS/revoke parity change 2 applied). Bare
  `alembic upgrade head` forbidden (retired 0018 terminal).
- Real-commit fixtures (`db_session_commit` pattern): deferred
  triggers and lock waits only manifest across real commits.
- One shared session factory per worker task (NullPool semantics:
  no connection held across the rate-wait sleep — assert via
  `pg_stat_activity` sampling, §4 X7).
- Deterministic interleavings via B5 hooks (§5), not sleeps: every
  race below names the exact hold point. Sleep-based races are
  rejected as flaky evidence (file 15 Q6 flake lesson).
- Baseline counters captured before each test: `pg_stat_database`
  deadlocks, `storage_budget_state.reserved_bytes` vs ledger sum,
  rate reservation state counts, tombstone counts by kind×state.

## 3. Deadlock matrix (extends T-S1-10/T-S3-07 to rate tables)

Each test: N concurrent tasks, barrier-synchronized start, run to
completion or bounded iterations, then assert I1 + the named
invariant. Deadlock assertion is the `deadlocks` counter delta plus
zero `40P01`/`55P03` escapes beyond declared lock-timeout handling.

| ID | Concurrent mix | Hold points / interleaving | Asserts |
|---|---|---|---|
| X1 | 8× full runs (rate admit → fetch stub → storage reserve → persist) on overlapping domains + same source | All reach storage reserve simultaneously (hook H1 release) | I1, I3; admitted ≤ headroom K; remainder deferred with reasons; accounted ≤ ceiling at every commit |
| X2 | Persist (holding job locks pos 3–7) × rate revalidation needing task-claim read | Persist paused mid-transaction after job locks (H5); revalidator runs | I1, I2; revalidation completes or times out cleanly; no wait-on-pos-1 while holding 3–7 (lock-wait graph sample, §4) |
| X3 | Eviction batch (pos 2→3–7) × persist × reconciliation (pos 1→8) | Eviction paused after cluster locks; reconcile starts | I1; eviction either completes or claim-fences out; reconciliation epoch advances exactly once |
| X4 | Two persists, same cluster, opposite posting order | Both lock rejoin clusters (`lock_rejoin_clusters` ORDER BY id) | I1; exactly one canonical survives; rejoin decided before insert |
| X5 | Rate admission storm (multi-domain, reversed domain sets) × storage reserve storm | Domain keys presented in opposite orders | I1; B's sorted-key lock order holds under E load; zero violations (B's spacing oracle reused) |
| X6 | Shed batch (cluster locks pos 4 → tombstone pos 7) × repost persist rejoining same cluster | Shed paused after `_SHED_LOCK_CLUSTERS_SQL`; repost arrives | I1; repost either rejoins pre-shed cluster or forms exactly one new canonical (T-S2-02 semantics under concurrency) |
| X7 | Rate wait (connection-free sleep) × storage reserve + reconcile | Worker parked in acquire wait (H2); reserve+reconcile run | I1; `pg_stat_activity` shows no idle-in-transaction connection for the parked worker; reserve not blocked by the wait |
| X8 | Claim-time advisory band read × reserve transaction | Advisory reader loops while reserves commit | I1, I2; advisory read never blocks reserve (no FOR UPDATE); band values monotonic-consistent per read |

**Lock-wait graph evidence (I2):** during X2/X3, sample
`pg_locks`/`pg_stat_activity` (`wait_event_type='Lock'`) at 10 ms
intervals; assert no backend waits on `storage_budget_state` while
holding locks on `job`/`job_tombstone`. A static SQL-path audit
(every `FOR UPDATE` site mapped to merged-order position) accompanies
the runtime evidence — runtime alone cannot prove absence.

## 4. Claim-ownership / stale-worker / admission-race matrix

| ID | Scenario | Mechanism | Asserts |
|---|---|---|---|
| C1 | Claim stolen between rate dispatch and storage reserve | H3 steals `serverless_task_queue.claim_token` after dispatch, before reserve | New owner re-fetches and persists; stale worker's reserve either never runs or true-up matches 0 rows; identity admitted exactly once (I3); stale worker never retried (`stale_worker` honored) |
| C2 | Claim stolen between storage reserve and persist commit | H3 at H5 hold point | Fenced true-up 0 rows, reported not applied; caller releases via finalize(committed=False); reserved_bytes returns to pre-reserve value; no partial tombstones from rolled-back persist |
| C3 | Worker killed after reserve, before persist | Task cancellation at H5 | Reservation expires via 300 s TTL + sweep; next admission succeeds; no phantom accounted bytes (I6) |
| C4 | Worker killed after rate admit, before dispatch | Cancellation at H2 | Rate reservation cancelled/expired per B semantics; slot waste is conservative (rate only slows); storage untouched |
| C5 | Storage fail-closed mid-run (stale epoch >900 s / drift >1 MiB injected) | Corrupt `measured_at`/counter via test SQL | New postings defer `accounting_stale` with tombstones; updates+closures persist; rate slot consumed, not refunded; run surfaces `accounting_stale`; B does not record a limiter failure (I5) |
| C6 | Two workers, same source, same listing (duplicate claim delivery) | Both pass rate admit (distinct slots), race reserve | Exactly-once per identity (I3); second run takes update path via `load_existing`; storage charged once; `fetch_run` counters consistent |
| C7 | Deferred identity re-presented while original worker still holds claim | S-4 reconsideration scheduled during in-flight run | Admission order oldest-first preserved; no double admission; deferred→admitted transition exactly once with `fetch_run` counters |
| C8 | M28 residual race: claim changes between B's plain-SELECT revalidation and dispatch | H3 timed into the SELECT→dispatch window (H4) | E does **not** treat dispatch as claim-valid proof: persist-time fencing (C1/C2 asserts) is the backstop; test documents the residual window size (measured) rather than asserting it away |
| C9 | Reconciliation epoch rollover concurrent with in-flight reserves | Reconcile during X1 | Active reservations carried to new epoch (`_CARRY_ACTIVE_SQL`); committed true-ups land exactly once across the rollover; ledger sum = counter after |
| C10 | Over-hard tombstone band during joint run | Preload tombstones >40 MiB (synthetic) | Rate dispatch still occurs; storage reserve defers all new postings; eviction paused; deferred writes succeed; no deadlock with scheduler PAUSE shape |

## 5. B harness hooks required from B5 (exact list)

B5 implements these in B's test harness (no production API change
unless named); E tests consume them. Each hook must be deterministic
(asyncio.Event/barrier), never sleep-tuned.

- **H1 — Post-admit barrier:** event fired after `_admit` returns a
  permit, before the wait/dispatch loop; test can hold N workers
  there and release together. (X1, X5)
- **H2 — Wait-park signal:** event when `acquire` enters the
  connection-free sleep, plus a release override so the test controls
  dispatch timing without real spacing waits. (X7, C4)
- **H3 — Claim-steal helper:** `steal_claim(task_id)` updating
  `serverless_task_queue.claim_token`/`claimed_by` in a committed
  transaction, callable at any hold point; returns the new token.
  (C1, C2, C8)
- **H4 — Revalidation window probe:** hook between `_revalidate`'s
  claim SELECT and its reservation UPDATE, to land H3 inside the M28
  window deterministically. If B5 prefers, an equivalent
  instrumented `_revalidate` variant in tests only. (C8)
- **H5 — E-side persist hold (E supplies):** test-only pause inside
  persist after job locks, before tombstone true-up; B tests may
  reuse it for X2/X6. Listed here so B5 does not duplicate it.
- **H6 — Reservation state reader:** `rate_reservation` rows by
  task/state (id, state, dispatch_at) readable post-test for I4/I6
  assertions; B's `snapshot()` is insufficient (aggregate only).
- **H7 — Domain fixture factory:** `DomainConfig` sets with
  controllable rate/burst/spacing/concurrency incl. overlapping
  multi-domain URLs and tenant-specific hosts; extends existing
  `limiter_env` fixture to accept E's session factory + integrated
  schema. (X1, X5)
- **H8 — Clock control:** B uses `datetime.now(UTC)` directly;
  provide a monkeypatchable clock (module-level callable) or
  config-level TTL/spacing compression so C3/C4 expiry paths run in
  seconds, not 300 s. Test-only seam acceptable.
- **H9 — Spacing oracle reuse:** expose B's zero-violation checker
  (dispatch timestamps vs domain caps) as an importable assertion
  for X5, so E does not reimplement rate semantics.

**E supplies symmetrically:** integrated-schema fixture (0025+0026
explicit-revision), storage reserve/finalize drivers, tombstone
preload helpers (synthetic bytes to band thresholds), fail-closed
injection (stale `measured_at`, counter corruption), lock-wait
sampler, complete-set invariant sweep (canonical/orphan/tombstone
kind-state) run after every test.

## 6. Pass criteria and evidence rules

- All X/C tests green on PG16 **and** PG17; deadlock delta = 0 in
  every test; invariant sweep clean after every test.
- Contended runs on the shared VM are labelled contended, never
  acceptance (JI-PROMPT-2026-12-08-07 resource rule): timing asserts
  use ordering/fencing outcomes, not wall-clock thresholds, wherever
  possible; any duration assert carries its contention label.
- Flake policy: a timing flake is re-run isolated once (file 15 Q6
  precedent) and recorded; a second failure is a defect, not a flake.
- C8's residual window is reported measured (window duration,
  frequency under load) — Gate C ships with the window documented,
  E fencing as backstop, per file 15 Q1.
- Evidence pack per test: deadlock counter before/after, lock-wait
  samples (X2/X3), reservation ledger reconciliation, tombstone
  kind×state counts, rate-oracle verdict. Helper-level passes never
  upgrade the integrated claim.

## 7. Sequencing

1. B5 hooks H1–H9 land (B5 already carries file 15 changes 1–2
   locally; hooks ride its preservation).
2. E implements X1–X8 + C1–C10 against integrated schema on E
   harness (extends existing T-S1-10 test at
   `test_storage_admission_db.py:556`, which covers E-only mixes).
3. Joint run + evidence pack → Gate C implementation gate (file 20
   G3). Gate C claim SQL may not ship before this matrix passes.

Skipped (ponytail): no Gate C claim-SQL design here (implementation,
gated on this matrix); no B Gate 3 staged-persistence tests (Step 2
unapproved — seam only, file 15 Q3); no hosted verification (not
measured by construction).
Risk to know: X2's I2 assertion depends on lock-wait sampling
density; the static SQL-path audit is the load-bearing half — if
sampling misses a transient wait, the audit must still catch the
ordering violation by construction.
