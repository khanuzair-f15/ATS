# Safeguards Design S-1…S-5 — JI-PROMPT-2026-12-08-02 (Track E)

**Status: DESIGN ONLY.** No code, migration file, or database mutation was produced by this
workstream. SQL below is sketch-level design inside this document. Implementation begins only
after Gate 0 passes (post-operator SHA pinned, fresh S1 PostgreSQL 16/17 green) per §8 of the
approved prompt record.

**Prompt:** JI-PROMPT-2026-12-08-02 as amended, Option A, -02 storage schema landing first;
U-10a–e defaults accepted (approved 90d / unapproved 30d closed horizon; +509 promotion
result-set change gated on W1–W17 rerun; tombstones 3 years then field-shed; tombstone-only
quota deferral, hot 2× / warm 1× / cool 0.5× / dormant 0.25×; queue/log 30d, `fetch_run`
per stale-dependency rule); P2 bundled with the U-09 maintenance rehearsal.

**Sources:** approved prompt record
`workspace/goals/jobindex-q22-q23-cloud-experiments/files/jobindex-storage-retention-review-2026-12-08.md`
(§3 corrections 1–13, §6 phases 0–5, §8 safeguards S-1…S-6); Track D2 investigation
`workspace/jobindex-q22/integration/evidence/phase-h-preservation-2026-12-07/track-d/storage-retention/STORAGE_RETENTION_REPORT.md`;
codebase `workspace/jobindex-q22/repo-integration` at local revision 0024 (read-only inspection).

**Skills invoked and followed:** @ponytail (read), @karpathy-guidelines (read), @supabase
(read), @supabase_postgres_best_practices (read) plus references `lock-short-transactions`,
`lock-deadlock-prevention`, `lock-skip-locked`, `lock-advisory`, `monitor-vacuum-analyze`,
`data-batch-inserts`, `schema-constraints`, `query-partial-indexes` (all read). No skill was
unavailable. Skills inform this design; they do not expand its scope.

**Evidence labels:** every number is **measured** (Track D2, disposable PG 16.15, synthetic
seed family 20261128), **estimated** (arithmetic on measured inputs, basis stated), or
**not measured**. Synthetic row widths understate production width, so every capacity derived
from them is an upper bound (D2 §header).

---

## 0. Invariants this design must preserve

1. **Incomplete extraction closes nothing.** Absence-based transitions (stale, close, deferred
   expiry, vanish) run only on provably complete listings, exactly as
   `ingest_listing`/`job_closure_candidates` enforce today.
2. **Deny-by-default publication unchanged.** Tombstones and reservations never make a job
   visible; visibility still requires approved origin + eligible live occurrence
   (`db/search.py` predicate untouched). Eviction only removes rows; promotion re-checks the
   same predicate by construction.
3. **Filtering, ordering, pagination stay in PostgreSQL.** Admission ordering, eviction
   candidate selection, and deferred reconsideration are SQL `ORDER BY` + keyset cursors, never
   application-side sorting of unbounded sets.
4. **Pooling/runtime defaults unchanged.** NullPool, pre-ping ON, read retries 0. Consequence
   for this design: no session-level state is ever held across transactions — no session
   advisory locks, no temp tables, no `SET` without `LOCAL`. Only row locks and
   transaction-scoped advisory locks (`pg_advisory_xact_lock`) are used, so the design is
   safe under transaction-mode pooling as well.
5. **No transaction spans HTTP.** Admission, persist, eviction, and reconciliation transactions
   begin after fetch/detail phases, matching the existing persist-phase discipline
   (PERF-2026-12-07-02).
6. **Fail closed on destructive or budgetary steps.** Unavailable accounting defers admissions;
   it never admits. Destructive steps require explicit disposable-target identity in the
   implementation phases (correction 2).

## 1. Measured basis (Track D2) and derived constants

| Quantity | Value | Label |
|---|---|---|
| Budget / planning usable | 400 MiB hard / 340 MiB usable (15% headroom) | approved direction |
| Fixed overhead planning value | 15 MiB (VM-measured 8.42 MiB; hosted floor ~15–20 MB at G1) | measured, conservative value kept |
| 125K corpus size | 435.56 MiB (125,000 jobs, 199,991 occurrences, 1.600 occ/job) | measured — FAIL vs 400 MiB |
| Average cost | 3,654 B/job | measured |
| Marginal cost | 3,259.7 B/job (two-point slope); ≈2,040 B/occurrence-equivalent | measured |
| Occurrence marginal | 771 B/occurrence | measured |
| Job-row marginal excl. occurrences | 3,259.7 − 1.600×771 ≈ 2,026 B/job | estimated (arithmetic on measured) |
| Displacement rates | 322 jobs/MiB as-generated; 405 REINDEX-maintained; 429 with Q27 drops; 481 churned-maintained | measured basis, rates estimated |
| Tombstone cost | 287 B/row all-in (heap+PK+cluster index; 11,803 rows = 3,391,488 B) | measured |
| P1 marginal reclaim (compacted) | ≈1,002 B/job evicted | measured |
| Unbatched eviction delete | 11,803 rows in 33.5 min ⇒ ≈170 ms/row | measured (VM, deferred triggers/FK checks) |
| DELETE space return | 0 B to OS until VACUUM FULL (P2: −33.98 MiB after VACUUM FULL) | measured |
| Gate A bands | ≤320 normal; 320–340 throttle; 340–360 restrict; >360 pause | D2 §4 design, triggers T-S1/T-S2 |
| Worker bounds (code) | invocation budget 20 s (`DEFAULT_TIME_BUDGET_SECONDS`), lease TTL 900 s, hosted maxDuration 30 s | measured from code |
| Skill storage reserve | 174–182 B/job + 3–6 MiB fixed (Track C corrected interim) | estimated; supersedes 161 B/job planning figure (161 remains the measured -03 basis) |

Derived admission constants (all **estimated**, to be calibrated in Phase 3 from reconciliation
drift — see S-1.6):

- `EST_JOB_ROW_BYTES = 2,026`, `EST_OCC_BYTES = 771` (measured marginals above).
- `SAFETY_FACTOR = 1.25` on new-row bytes (covers production row-width understatement and
  index growth variance; synthetic widths are upper-bound capacities, so the factor errs
  toward deferral).
- `CHURN_ALLOWANCE_BYTES = 128` per accepted posting (dead-tuple/index churn from updates to
  existing rows; no measured basis yet — first calibration target).
- Per-new-posting admission cost ≈ (2,026 + 771) × 1.25 + 128 ≈ **3,624 B** estimated.
- `SKILL_BYTES_PER_JOB = 0` until the -05 schema lands; then set from the Track C M18 realized
  measurement (interim planning 174–182 B/job estimated). Never double-counted with the
  161 B/job measured basis (correction 9, S-6).

## 2. Shared schema for migration 0025 (single storage-owned migration, S-6)

One migration creates all storage-owned tables below, plus `fetch_run` admission counters.
ORM models land with it and definition-level parity tests are extended (Track A pattern;
migration-built definitions authoritative). Downgrade drops the new tables and columns
(disposable-phase reversibility). Security posture mirrors migrations 0021/0022: RLS enabled
with no policies, all privileges revoked from PUBLIC and from `anon`/`authenticated`/
`search_reader` where those roles exist; no Data API exposure. Tombstone rows carry posting
identifiers and hashes only — no description text, no personal data — but are treated as
deny-by-default regardless.

| Table | Purpose | Safeguard |
|---|---|---|
| `storage_budget_state` | Singleton accounting state: reconciled size, epoch, reserved counter | S-1 |
| `storage_admission_reservation` | Reservation ledger for in-flight admission bytes | S-1 |
| `job_tombstone` | Both tombstone kinds, kind-explicit (S-5) | S-2, S-4, S-5 |
| `retention_state` | Singleton eviction-run claim + adaptive controller state + cursor | S-3 |
| `retention_batch_log` | Per-batch telemetry (30d ops retention, U-10e) | S-3 |
| `fetch_run` columns | `admission_deferred`, `deferred_admitted`, `deferred_expired` int counters | S-4 |

### 2.1 Global lock ordering (deadlock prevention)

Every transaction in this design acquires locks in this order and no other
(`lock-deadlock-prevention`):

1. `storage_budget_state` singleton row (`FOR UPDATE`)
2. `retention_state` singleton row (`FOR UPDATE`)
3. `job` rows, `ORDER BY id`
4. `job_cluster` rows, `ORDER BY id`
5. `job_occurrence` rows, `ORDER BY id`
6. `change_event` rows, `ORDER BY id`
7. `job_tombstone` rows, `ORDER BY (origin_source_id, origin_external_id, kind)`
8. `storage_admission_reservation` rows, `ORDER BY id`

Existing ingestion already locks `job`/`job_occurrence` rows `FOR UPDATE` in `load_existing`
before any new table is touched, which is consistent with positions 3–5; the new writes in
the persist transaction (tombstone upserts, reservation true-up) sit at 7–8, after them.
Admission and reconciliation transactions touch only positions 1 and 8 (admission) or 1
(reconciliation), so they cannot deadlock against persist or eviction transactions that hold
3–7 but never wait on 1 while holding them — persist never locks position 1. Eviction batch
transactions lock position 2 first (claim/cursor), then 3–7. This ordering is a named test
obligation (T-S1-10, T-S3-07).

### 2.2 Transaction discipline

- Admission, true-up, release, reconciliation, and eviction-batch transactions are short,
  contain no HTTP and no application think-time (`lock-short-transactions`).
- `SET LOCAL lock_timeout` and `SET LOCAL statement_timeout` are set per transaction type
  (values per safeguard below; all estimated, calibrated in Phase 3).
- Batch writes use multi-row `INSERT … VALUES` / `INSERT … SELECT` (tombstone writes,
  reservation inserts) rather than row-by-row statements (`data-batch-inserts`).
- Constraints are named and kind-conditional where required (`schema-constraints`); partial
  indexes match the exact query predicates (`query-partial-indexes`).

---

## 3. S-1 — Concurrency-safe admission accounting

### 3.1 Problem

Gate A (D2 §4) reads a cached size signal refreshed every few minutes. Under concurrent
workers that signal is stale in two ways: (a) committed growth since the last refresh is
invisible to the cache, and (b) in-flight persists (reserved, not yet committed) are invisible
to `pg_database_size` accounting decisions made by other workers. Two workers can therefore
both observe the same headroom and both admit large boards, overshooting the budget by the
sum of their concurrent admissions. S-1 replaces "cache as authority" with a transactional
reservation ledger: the cache becomes the reconciliation input, the ledger is the admission
authority.

### 3.2 Schema sketch

```sql
CREATE TABLE public.storage_budget_state (
    id               smallint PRIMARY KEY CHECK (id = 1),
    epoch            bigint  NOT NULL DEFAULT 1 CHECK (epoch >= 1),
    measured_db_bytes bigint NOT NULL CHECK (measured_db_bytes >= 0),
    measured_at      timestamptz NOT NULL,
    relation_bytes   jsonb   NOT NULL DEFAULT '{}'::jsonb,  -- per-relation pg_total_relation_size at reconcile
    reserved_bytes   bigint  NOT NULL DEFAULT 0 CHECK (reserved_bytes >= 0),
    drift_bytes      bigint  NOT NULL DEFAULT 0,            -- last reconciliation drift (measured - accounted)
    drift_at         timestamptz,
    updated_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.storage_admission_reservation (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id             uuid NOT NULL REFERENCES public.source(id) ON DELETE RESTRICT,
    fetch_run_id          uuid REFERENCES public.fetch_run(id) ON DELETE SET NULL,
    worker_id             text NOT NULL,
    claim_token           text,  -- queue fencing token; true-up/release must match it
    state                 text NOT NULL CHECK (state IN
                            ('active','committed','released','expired','reconciled')),
    epoch                 bigint NOT NULL CHECK (epoch >= 1),
    est_new_jobs          integer NOT NULL CHECK (est_new_jobs >= 0),
    est_new_occurrences   integer NOT NULL CHECK (est_new_occurrences >= 0),
    est_deferred          integer NOT NULL DEFAULT 0 CHECK (est_deferred >= 0),
    est_bytes             bigint  NOT NULL CHECK (est_bytes >= 0),
    actual_new_jobs       integer CHECK (actual_new_jobs >= 0),
    actual_new_occurrences integer CHECK (actual_new_occurrences >= 0),
    actual_bytes          bigint  CHECK (actual_bytes >= 0),
    created_at            timestamptz NOT NULL DEFAULT now(),
    expires_at            timestamptz NOT NULL,
    committed_at          timestamptz,
    delta_applied_at      timestamptz,  -- post-commit reserved_bytes delta applied (§3.4 step 2)
    released_at           timestamptz,
    CHECK (expires_at > created_at),
    CHECK ((state = 'committed') = (committed_at IS NOT NULL)),
    CHECK (state <> 'committed' OR actual_bytes IS NOT NULL)
);
CREATE INDEX reservation_active_expiry
    ON public.storage_admission_reservation (expires_at)
    WHERE state = 'active';
CREATE INDEX reservation_source_state
    ON public.storage_admission_reservation (source_id, state);
CREATE INDEX reservation_epoch_state
    ON public.storage_admission_reservation (epoch, state);
```

Design choices, ponytail-minimal:

- **Singleton budget row as the serialization point.** Admission decisions are per persist
  invocation (one per listing segment), not per posting, so a single-row `FOR UPDATE` lock
  held for milliseconds is the smallest correct serializer. No advisory-lock machinery, no
  serializable-retry loop (rejected in §3.8).
- **`reserved_bytes` is a maintained counter on the singleton**, updated in the same
  transaction as every reservation state change, and self-healed at reconciliation
  (recomputed as the sum over live reservations). The counter makes the admission read O(1);
  the ledger rows remain the auditable truth the counter is verified against.
- **Bigint identity PK** for the ledger (ops table, queue precedent), uuid FKs to domain rows.
- **Epochs** separate "bytes already inside the last measured size" from "bytes charged since
  that measurement" (§3.4).

### 3.3 Accounting model

```
accounted_bytes = measured_db_bytes                       -- at epoch start (reconciled)
                + Σ actual_bytes  (committed, this epoch) -- trued-up admissions
                + Σ est_bytes     (active,    this epoch) -- in-flight admissions
                = measured_db_bytes + reserved_bytes      -- maintained-counter form
```

`reserved_bytes` therefore means "charged bytes not yet absorbed into a measurement". At
reconciliation the epoch increments, `measured_db_bytes` becomes the freshly measured
`pg_database_size`, committed reservations of the old epoch become `reconciled`, and
`reserved_bytes` is recomputed from still-active reservations (carried into the new epoch).
An active reservation whose persist partially extended physical files before the measurement
may be double-counted until it trues up or expires; the error is conservative (overstates
accounted bytes, defers earlier), bounded by the reservation TTL, and quantified as drift at
the next reconciliation. This is stated, not hidden.

Per-source retained accounting (Gate B quota) is computed at admission time from indexed
counts — `job` by `origin_source_id` (prefix of `job_origin_identity`) and `job_occurrence`
by `source_id` (prefix of `occurrence_source_stale`) — plus that source's active/committed
reservations this epoch. No per-source counter table: one less drift surface (ponytail).
Count cost at 125K scale is an index scan per admission; measured in Phase 3 (T-S1-08).

### 3.4 Atomic admission flow

Runs once per persist invocation, after fetch/detail phases, before `load_existing` takes its
`FOR UPDATE` locks. It is its own short transaction; the persist transaction that follows is
unchanged in shape.

**Step 0 — existence probe (no locks, read-only).** Two indexed probes classify the accepted
postings: existing jobs via `job_origin_identity (origin_source_id, origin_external_id)` and
existing occurrences via `occurrence_identity (source_id, external_id)`, each
`WHERE … AND external_id = ANY($1)`. This yields `est_new_jobs`, `est_new_occurrences`
(new jobs ≤ new occurrences; P2-pruned closed jobs re-present as new occurrences on existing
jobs). The probe is a snapshot read; same-source concurrent persists cannot occur through the
queue path (partial unique index `serverless_task_one_live_per_source` + claim fencing), and
cross-source races only affect the estimate, which the safety factor absorbs. The persist
transaction's `load_existing` remains the correctness authority for what is actually new.

**Step 1 — reserve (short transaction, lock position 1 then 8).**

```sql
BEGIN;
SET LOCAL lock_timeout = '2s';        -- estimated; timeout => fail closed (§3.7)
SET LOCAL statement_timeout = '5s';   -- estimated
SELECT * FROM storage_budget_state WHERE id = 1 FOR UPDATE;
-- lazy expiry sweep (bounded, partial-index driven):
UPDATE storage_admission_reservation
   SET state = 'expired', released_at = now()
 WHERE state = 'active' AND expires_at <= now();
-- (reserved_bytes decremented by the swept sum in the same statement batch)
-- fail-closed checks (§3.7): measured_at age, counter sanity
-- compute accounted_bytes, Gate A band, source quota headroom
-- decide admit_new (see §3.5), insert reservation:
INSERT INTO storage_admission_reservation (...) VALUES (...);
UPDATE storage_budget_state
   SET reserved_bytes = reserved_bytes + :est_bytes, updated_at = now()
 WHERE id = 1;
COMMIT;
```

`est_bytes = ceil((est_new_jobs_admitted × 2,026 + est_new_occurrences_admitted × 771
+ est_deferred × 287) × 1.25) + accepted_count × 128` (estimated; constants §1). Deferred
postings are charged their tombstone cost so deferral itself is budget-visible.

**Step 2 — persist (existing transaction, extended).** `load_existing` and the per-posting
loop run as today, with two changes: (a) postings beyond the admitted set write/update a
`quota_deferred` tombstone instead of a job row (S-4/S-5), in admission order (§5.3);
(b) before commit, the reservation is trued up in the same transaction:

```sql
UPDATE storage_admission_reservation
   SET state = 'committed', committed_at = now(),
       actual_new_jobs = :n, actual_new_occurrences = :m,
       actual_bytes = :actual_bytes
 WHERE id = :reservation_id AND state = 'active' AND claim_token = :claim_token;
-- rowcount must be 1; then apply the delta:
UPDATE storage_budget_state
   SET reserved_bytes = reserved_bytes + (:actual_bytes - :est_bytes), updated_at = now()
 WHERE id = 1;
```

Lock-ordering constraint on true-up: applying the `reserved_bytes` delta inside the persist
transaction would lock position 1 (`storage_budget_state`) while holding job locks
(position 3), inverting §2.1. True-up is therefore split: the persist transaction updates
only the reservation row (position 8, fenced, exactly-once) and records `actual_bytes`; the
`reserved_bytes` delta is applied by a **post-commit micro-transaction** (position 1 then 8,
milliseconds). Between persist commit and the micro-transaction, `reserved_bytes` still
carries the estimate — the conservative direction — and the micro-transaction is idempotent
(guarded by `state='committed' AND delta_applied_at IS NULL`). If the worker dies between
commit and micro-transaction, reconciliation recomputes `reserved_bytes` from the ledger and
self-heals (§3.6). Exactly-once true-up is enforced by the fenced `state='active'`
transition; a second attempt matches zero rows and is reported, not applied.

**Step 3 — release on failure.** Any persist failure path (rollback, deadline abort) releases
the reservation in a fenced micro-transaction (`state='released'`, counter decremented by
`est_bytes`). If the worker dies before releasing, expiry (§3.6) is the backstop. A rolled-back
persist leaves no job rows, so releasing the full estimate is correct.

### 3.5 Admission decision (budget ceiling × source quota)

Inputs under the budget-row lock: `accounted_bytes`, Gate A band derived from
`accounted_bytes` (not the raw cache), source retained estimate
(`source_jobs × 2,026 + source_occurrences × 771`, estimated), source in-flight reservations,
source quota = base share × tier multiplier (hot 2× / warm 1× / cool 0.5× / dormant 0.25×,
U-10d approved; base share = usable 340 MiB ÷ weighted source count — computed at
reconciliation and stored in `relation_bytes`-adjacent config? No: base share is derived in
code from the validated-source count read at admission; the formula and its inputs are
recorded in the reservation's `quota_snapshot` via the deferred tombstone, S-5).

Decision rules:

- **New-job ceiling by band** (accounted bytes): normal (≤320 MiB) and throttle
  (320–340 MiB): admit while `accounted + est ≤ 340 MiB` (usable planning budget).
  Restrict (340–360 MiB): hot-tier sources only, ceiling 360 MiB; other tiers defer all new.
  Pause (>360 MiB): no new-job admissions for any tier.
- **Source quota:** admit while `source_retained_est + source_inflight + admitted_est ≤
  source_quota_bytes`. Whichever binds first (global ceiling or source quota) sets
  `admit_new`; the remainder defer with reason `global_budget` or `source_quota` recorded
  per posting (S-5 `deferred_reason`).
- **Updates, reopens, stale and closure transitions are never gated.** They persist in every
  band including pause: blocking them would break completeness semantics (a complete listing
  must be able to close jobs — closures are what eventually free space via P1). Their churn
  is charged through the allowance and true-up, so accounted bytes stay honest.
- **Closure-confirming runs keep Gate A priority** (D2 §4 Gate C ordering): the scheduler
  band logic (enqueue limits 25→10→5, tier deferral) is unchanged in shape but reads
  `accounted_bytes`; claim-time deferral above 360 MiB remains specified-but-not-implemented
  until the -01 limiter disposition (correction 8). S-1 implements the ledger and Gates A–B
  inputs; it does not implement Gate C.

Admission order within the admitted set is defined in S-4 (§6.3): re-presented deferred
identities oldest-first, then brand-new postings in listing order. The reservation records
counts; the persist loop applies the order.

### 3.6 Reservation expiry and reconciliation

- **TTL:** `expires_at = created_at + 180 s` (estimated: 6× the 30 s hosted invocation
  ceiling; persist begins at reservation and commits inside one invocation). Phase 3
  re-derives TTL from measured persist durations; TTL must exceed max observed persist
  duration by ≥3× or it is raised. No heartbeat: persist is a single bounded transaction.
- **Expiry paths:** lazy sweep inside every admission transaction (bounded by the partial
  index), plus the reconciliation job sweeps globally. Expired reservations decrement
  `reserved_bytes` by `est_bytes` in the same transaction as the state change.
- **Reconciliation job** (the Gate A size-cache job, cadence "every few minutes" per D2;
  design cadence 5 min estimated): short transaction, lock position 1; compute
  `pg_database_size(current_database())` and `pg_total_relation_size` for `job`,
  `job_occurrence`, `job_cluster`, `job_tombstone`, `storage_admission_reservation`,
  `serverless_task_queue`, `serverless_execution_log`, `fetch_run`, `change_event`
  (everything else = remainder, includes fixed overhead). Compute
  `drift_bytes = measured − accounted_before_reset`. Then: epoch++, store measured values and
  `relation_bytes`, mark old-epoch committed reservations `reconciled`, carry active
  reservations forward, recompute `reserved_bytes` from the ledger (self-healing), record
  drift. Reconciled/released/expired reservation rows are pruned after 30 days (U-10e).
- **Drift thresholds** (estimated, calibrated in Phase 3): |drift| ≤ 2 MiB — silent reset.
  2–8 MiB — reset + warning in the batch artifact. >8 MiB or >2% of accounted — reset +
  retention-review trigger (S-2 artifact) + mandatory recalibration review of
  `SAFETY_FACTOR`/`CHURN_ALLOWANCE_BYTES` against the per-relation drift decomposition
  (job vs occurrence vs tombstone drift identifies which marginal is wrong). Drift is
  reported with sign; persistent positive drift (measured > accounted) means estimates are
  low and the safety factor rises before the next admission window relies on it.

### 3.7 Fail-closed bounds

Admission denies new jobs (defers them as `quota_deferred` with reason `accounting_stale`)
when any of these holds at reserve time:

- `storage_budget_state` row missing, or `measured_at` older than **900 s** (estimated bound;
  3× the 5-minute reconcile cadence).
- `reserved_bytes` disagrees with the ledger sum (active est + committed actual, this epoch)
  by more than **1 MiB** (estimated) — counter corruption or a missed delta; reconciliation
  self-heals, admission waits for it.
- Lock timeout acquiring the budget row, or statement timeout in the admission transaction.
- `accounted_bytes` computation yields a negative or non-finite value (defensive; impossible
  scenarios are not otherwise handled, per karpathy-guidelines — this one guards money-like
  state and is kept).

Fail-closed never blocks updates/closures (§3.5) and never fails the fetch run: the run
completes its listing, persists updates/closures, defers new postings, and surfaces
`accounting_stale` in its result (S-4 surfacing). Deferral under fail-closed is visible and
recoverable by reconsideration; silent admission under unknown accounting is the failure mode
being excluded.

### 3.8 Alternatives rejected

- **Cache-only Gate A (D2 original design).** Rejected: concurrent overshoot is unbounded —
  10 workers × 5,000 new postings × 3,624 B ≈ 173 MiB estimated overshoot inside one cache
  interval. The cache remains as reconciliation input and scheduler signal, not authority.
- **Advisory lock around the whole persist transaction.** Rejected: serializes all ingestion
  behind the longest persist (load_existing + dedup), collapses throughput, and session-level
  advisory locks are unsafe under NullPool/transaction pooling (invariant 4). The singleton
  row lock is held for milliseconds around the decision only.
- **Per-source counters without a global ledger.** Rejected: the binding constraint is the
  global 400 MiB; quota sums drift with tier mix and source count, and in-flight global bytes
  stay unbounded.
- **SERIALIZABLE admission without the row lock.** Rejected: contention becomes serialization
  failures needing a retry loop around a money-like decision; the row lock gives the same
  guarantee with one short wait and no retry semantics to get wrong.
- **`pg_database_size` read inside each admission transaction as the authority.** Rejected:
  physical size includes dead space, excludes uncommitted in-flight growth, and concurrent
  transactions read the same value — the race survives. Physical size is the reconciliation
  truth, not the admission truth.

### 3.9 Test obligations (S-1)

| ID | Test | Pass criteria |
|---|---|---|
| T-S1-01 | Concurrent admission race: 8 workers, headroom fits exactly K new postings | Total admitted ≤ K; remainder deferred with reasons; `accounted_bytes` never exceeds the band ceiling at any commit; zero deadlocks (`pg_stat_database.deadlocks` unchanged) |
| T-S1-02 | Reservation expiry: reserve, kill worker before persist | After TTL + sweep, `reserved_bytes` returns to pre-reservation value; next admission succeeds; reservation state `expired` |
| T-S1-03 | Fail-closed stale accounting: age `measured_at` beyond 900 s | Zero new admissions; updates/closures from a complete listing still persist; run result flags `accounting_stale`; deferred rows carry reason `accounting_stale` |
| T-S1-04 | Reconciliation drift: inject unaccounted growth (direct inserts bypassing ledger, disposable DB) | Drift detected with correct sign/magnitude (±10% estimated tolerance); threshold behaviour per §3.6; epoch reset; counter self-heals to ledger sum |
| T-S1-05 | True-up exactly once: attempt double true-up and double delta application | Second attempts match zero rows / are no-ops; `reserved_bytes` reflects exactly one delta |
| T-S1-06 | Same-source serialization: two reservations for one source back-to-back | Second decision observes the first's reserved bytes in both global and source accounting |
| T-S1-07 | Persist rollback: force persist transaction abort after reserve | Reservation released (or expired); no phantom accounted bytes after sweep; no job rows from the aborted persist |
| T-S1-08 | Quota vs budget binding: source quota binds first in one case, global ceiling first in another | Deferred reasons correct per posting; per-source count cost measured and recorded (feeds §3.3 note) |
| T-S1-09 | Pause-band closure bypass: accounted >360 MiB, complete listing with closures + new postings | Closures persist; new postings deferred; an incomplete listing in the same band closes nothing (invariant 1) |
| T-S1-10 | Lock ordering: concurrent admission + eviction batch + reconciliation + persist | Zero deadlocks; no transaction waits on position 1 while holding positions 3–7 (verified by lock-order audit of the SQL paths + deadlock counter) |

**Risks / not measured (S-1):** production B/job (synthetic widths understate — safety factor
is the mitigation, recalibrated from drift); persist-duration distribution (TTL basis);
per-source count cost at 500K scale; hosted quota accounting (whether Supabase counts
WAL/backups against 400 MiB) remains **not measured** and is a hosted-adoption prerequisite,
not an S-1 blocker.

---

## 4. S-2 — Dedicated tombstone sub-budget with pressure-based retention review

### 4.1 Why a sub-budget

Tombstones are 8.1× cheaper than job rows (287 B vs 2,329 B measured) but they accumulate
without the equilibrium cap that bounds the job corpus: in steady state, tombstone count =
closed-eviction rate × tombstone horizon. At an eviction rate of 500/day (estimated from
λ=500 inflow, §2 equilibrium table), a 3-year horizon accumulates ≈547,500 tombstones ≈
150 MiB at the measured 287 B/row (183 MiB at the 350 B/row planning estimate) — over a
third of the whole budget. At 1,000/day: ≈1.1M tombstones ≈ 300 MiB measured-basis
(365 MiB estimated), unaffordable at any job-corpus size. The sub-budget makes this visible
early and forces the horizon decision with evidence instead of at the wall.

### 4.2 Proposed sub-budget (number with arithmetic)

- **Soft cap: 24 MiB. Hard cap: 40 MiB.** (Estimated sizing; re-measured in Phase 2 when the
  S-5 schema's true per-row cost is known.)
- Basis: 287 B/row measured (D2 schema: heap+PK+cluster index). The S-5 schema adds kind/state
  columns and partial indexes; planning cost **350 B/row estimated** until Phase 2 measures.
  - Soft cap holds 24 MiB ÷ 287 ≈ 87,700 tombstones (measured basis) or ≈71,900 at
    350 B/row estimated.
  - Hard cap holds ≈146,000 (measured basis) or ≈119,800 estimated.
  - Displacement honesty: 24 MiB of tombstones displaces 24 × 405 ≈ 9,720 jobs at the
    REINDEX-maintained rate (measured rate); 40 MiB displaces ≈16,200 jobs. Reported this way
    in every review artifact (correction 9 discipline).
  - Soft cap = 7.1% of usable 340 MiB; hard cap = 11.8%. The job corpus keeps ≥88% of usable
    budget in all states.
- Fixed-count scenarios: 125,000 tombstones = 34.2 MiB at the measured 287 B/row
  (41.7 MiB at 350 B/row estimated) — already above the soft cap; 500,000 tombstones =
  136.9 MiB measured-basis (166.9 MiB estimated) — 34% of the entire 400 MiB budget, which is
  why no fixed-count target is proposed and the caps above are byte-based with review gates.
- Scenarios (estimated, eviction rate = λ, 3-year horizon, 350 B/row):
  λ=100/day → equilibrium ≈109,500 tombstones ≈ 36.5 MiB — crosses soft cap, review at
  ~2 years. λ=500/day → soft cap reached in ≈144 days. λ=1,000/day → ≈72 days. Field-shedding
  (§4.4) extends these by roughly 1.5× estimated. Conclusion the review must face: at
  λ ≥ 500/day the 3-year horizon is not sustainable inside 400 MiB; the sub-budget surfaces
  that in months, with repost-rate evidence to price the trade-off.
- The sub-budget is **dynamic** in one bounded sense: caps are re-derived at each retention
  review from measured B/row and measured eviction/repost rates, and any cap change is part
  of the review decision (reported before adoption). Caps never auto-expand.

Accounting: tombstone bytes = `pg_total_relation_size('job_tombstone')` at reconciliation
(S-1), split by kind for counts (`kind, state` index, S-5); bytes by kind are estimated from
count × measured B/row per kind until per-kind relation sizing is justified (ponytail: one
relation, kind split by count is sufficient for pressure decisions).

### 4.3 Pressure thresholds and responses

Thresholds on tombstone bytes vs soft cap, evaluated at each reconciliation:

| Band | Range | Automatic responses (pre-approved) | Reported before adoption |
|---|---|---|---|
| Normal | <50% (<12 MiB) | none | — |
| Watch | 50–75% (12–18 MiB) | retention-review artifact on band entry | — |
| Pressure | 75–100% (18–24 MiB) | field-shed eligible rows (§4.4); admission tightening: unapproved-source quota multipliers ×0.75 (estimated factor), approved sources unchanged; review artifact on entry and monthly while in band | — |
| Over soft | 100%–hard (24–40 MiB) | field-shed aggressively (all eligible stages); admission tightening extends to approved sources ×0.75 estimated; eviction continues (tombstone writes still permitted) | horizon shortening options tabled with evidence (§4.5) — Uzair decision |
| Over hard | >40 MiB | **eviction pauses** (batches skip, run reports `blocked_tombstone_budget`); new-job admission pauses (Gate A pause semantics); `quota_deferred` writes still permitted (they are the safety valve, bounded by S-4 expiry) | retention review is mandatory and blocking for eviction resumption |

Hard rules, no exceptions:

- **Unexpired `closed_evicted` tombstones are never deleted to meet the sub-budget** — not
  automatically, not under hard-cap pressure. The pressure valve is pausing eviction (closed
  jobs stay as job rows: storage grows, correctness and closure evidence preserved), never
  destroying unexpired closure history.
- **Horizon shortening is never automatic.** Shortening the closed horizon (90d/30d) or the
  tombstone horizon (3 years) changes product-visible history and repost-dedup behaviour; it
  is adopted only through a retention review decision.
- Band entry artifacts use hysteresis (re-arm at 65% of the threshold that fired, estimated)
  so oscillation around a threshold emits one artifact per genuine crossing.

### 4.4 Field-shedding procedure

Shedding drops payload fields in stages; identity and kind are never shed. Batched like
eviction (S-3 controller reused, same bounds), each batch one transaction, telemetry logged.

- **Stage 1** (automatic at age ≥12 months estimated, or on Pressure band entry for rows
  ≥6 months): `description_hash := NULL`, `shed_stage := 1`, `shed_at := now()`.
  Estimated saving 40–60 B/row (32 B hash + tuple/index overhead) — **estimated**, measured
  in Phase 2.
- **Stage 2** (automatic when the referenced cluster has no live jobs — no `job` row with
  `cluster_id = tombstone.cluster_id` and status open/stale — or at age ≥24 months):
  `cluster_id := NULL`, `shed_stage := 2`. A repost after stage 2 forms a new cluster; dedup
  correctness is preserved because no live cluster member exists to duplicate against, and
  `content_hash` + identity still prevent a duplicate job row for the same origin posting.
  Estimated saving 20–30 B/row.
- `content_hash`, `closure_evidence_kind/at`, `was_canonical`, `first_seen_at` are never shed:
  they are the closure-evidence and dedup payload the tombstone exists to keep.
- Shed rows reclaim space only after VACUUM (measured DELETE behaviour); shedding is bundled
  into the U-09 maintenance rehearsal cadence so reclaim is realized, and the review artifact
  reports shed-but-not-yet-reclaimed bytes separately (dead tuples from
  `pg_stat_user_tables`, `monitor-vacuum-analyze`).

### 4.5 Retention-review artifact

Generated on band entry (Watch and above), monthly while ≥Pressure, and on S-1 drift breach.
Contents (complete-set obligation, T-S2-05):

- Tombstone bytes and counts by kind × state × shed_stage × age bucket (0–90d, 90–365d,
  1–2y, 2–3y, >3y), read back from the database at generation time.
- Measured eviction rate (tombstones/day, trailing 30d) and repost rate (tombstone hits/day:
  reposts that matched a `closed_evicted` row), split by whether the hit rejoined a live
  cluster — the value evidence for horizon length.
- Projected days to hard cap at current rates (estimated, basis stated) under: current
  horizons; tombstone horizon 1y; 180d; with/without stage-1/2 shedding.
- Duplicate-cluster incidents attributable to expired/shed tombstones in the period
  (measured count from dedup audit; zero is a valid measured value, absence of measurement
  is labelled not measured).
- Jobs-displaced arithmetic for each option (MiB × 405 jobs/MiB REINDEX-maintained,
  measured rate; restated if maintenance regime changes).
- Recommendation with accept/reject consequences; the decision taken and by whom is appended
  to the artifact (append-only record).

### 4.6 Alternatives rejected

- **No sub-budget; tombstones share the global budget silently.** Rejected: §4.1 arithmetic —
  tombstone growth is unbounded by the job equilibrium and would crowd out the corpus
  invisibly until the global wall.
- **Fixed tombstone count cap with oldest-first deletion.** Rejected: deletes unexpired
  closure evidence by age alone, violating the S-2 hard rule; byte-based caps with review
  preserve the evidence decision for Uzair.
- **Partitioning `job_tombstone` by month now.** Rejected (ponytail): partition pruning helps
  expiry deletes at scale, but counts here (≤ ~150K rows at hard cap) do not justify it;
  revisit only if the review raises caps materially (`schema-partitioning` not needed yet).
- **Archiving tombstones to object storage.** Rejected for this prompt (D2 §7 skip): adds a
  second system and a rejoin-latency path; revisit only if >1-year history becomes a product
  requirement.

### 4.7 Test obligations (S-2)

| ID | Test | Pass criteria |
|---|---|---|
| T-S2-01 | Threshold crossings: drive tombstone bytes across 50/75/100% bands (disposable, synthetic rows) | Exactly one artifact per genuine crossing; hysteresis prevents re-fire until re-arm; automatic responses match §4.3 per band |
| T-S2-02 | Field-shed correctness: shed stage 1/2 rows, then repost | Stage-1 repost rejoins live cluster (cluster_id intact); stage-2 repost (dead cluster) creates exactly one canonical, no duplicate visible job; closure evidence fields unchanged by shedding |
| T-S2-03 | Hard-cap behaviour: exceed 40 MiB | Eviction batches skip with `blocked_tombstone_budget`; count of unexpired `closed_evicted` rows unchanged (zero deletions); new-job admission paused; deferred writes still succeed |
| T-S2-04 | Sub-budget accounting accuracy | Reported tombstone bytes match `pg_total_relation_size` within S-1 drift tolerance; per-kind counts sum to total (complete-set) |
| T-S2-05 | Review artifact completeness | All §4.5 fields present; every number read back or labelled estimated/not measured; jobs-displaced arithmetic recomputes correctly |
| T-S2-06 | Horizon-shortening is not automatic: simulate sustained Pressure | No horizon value changes without a recorded review decision; automatic responses limited to §4.3 pre-approved set |

**Risks / not measured (S-2):** true S-5 per-row cost and shed savings (Phase 2 measures);
repost rate at production λ (not measured — extraction has never run hosted); eviction-rate
equilibrium assumes closures track inflow (estimated).

---

## 5. S-3 — Adaptive eviction batch sizing

### 5.1 Context and constraints

P1 eviction (D2 §3) is a multi-step procedure per batch: materialize canonical promotions,
demote evicted canonicals, promote survivors, clear `merged_into_job_id` on evicted rows,
delete fully-evicted clusters / `change_event` / occurrences / jobs in FK RESTRICT order,
write tombstones. The unbatched 11,803-row delete took 33.5 min measured (≈170 ms/row
estimated linear) — a 500-row batch at that rate is ≈85 s estimated, far beyond the 20 s
invocation budget. Fixed batch sizes are therefore wrong in both directions: too slow under
contention, too timid when idle. S-3 makes batch size a controlled variable targeting
**duration and lock contention**, inside bounded invocations, resumable at any interruption.

The same controller drives P2 occurrence pruning batches and S-2 field-shed batches (same
bounds, separate cursors), so Phase 1 (P2) exercises it before P1 depends on it.

### 5.2 Run model: claimed, fenced, resumable

- Eviction runs as a queue task (`task_kind='retention_evict'`) claimed through the existing
  queue machinery (claim fencing by `claim_token`, lease TTL 900 s, stale reclaim). One live
  eviction run at a time: enforced by the `retention_state` singleton claim below, since
  queue liveness is per-source and eviction is global.
- `retention_state` (singleton): `run_id`, `claim_token`, `claimed_at`, `lease_until`,
  `cursor_closure_at`, `cursor_id`, `batch_size`, `ewma_ms_per_row`, `pause_ms`,
  `consecutive_clean`, `run_started_at`, `horizon_approved_days`, `horizon_unapproved_days`
  (snapshotted at run start so a mid-run policy change cannot shift the sweep), `updated_at`.
  Schema sketch (P2 pruning and S-2 shedding reuse the same tables with their own
  `task_kind` values and cursors keyed by `(task_kind)` — one row per kind, PK `task_kind`):

```sql
CREATE TABLE public.retention_state (
    task_kind              text PRIMARY KEY
                           CHECK (task_kind IN ('p1_evict','p2_prune','tombstone_shed')),
    run_id                 uuid,
    claim_token            text,
    claimed_at             timestamptz,
    lease_until            timestamptz,
    cursor_at              timestamptz,   -- keyset cursor: (closure_evidence_at, id) for p1_evict
    cursor_id              uuid,
    batch_size             integer NOT NULL DEFAULT 50  CHECK (batch_size BETWEEN 25 AND 1000),
    ewma_ms_per_row        double precision CHECK (ewma_ms_per_row > 0),
    pause_ms               integer NOT NULL DEFAULT 250 CHECK (pause_ms BETWEEN 100 AND 30000),
    consecutive_clean      integer NOT NULL DEFAULT 0 CHECK (consecutive_clean >= 0),
    batch_seq              bigint  NOT NULL DEFAULT 0 CHECK (batch_seq >= 0),
    horizon_approved_days  integer CHECK (horizon_approved_days > 0),
    horizon_unapproved_days integer CHECK (horizon_unapproved_days > 0),
    run_started_at         timestamptz,
    updated_at             timestamptz NOT NULL DEFAULT now(),
    CHECK ((run_id IS NULL) = (claim_token IS NULL))
);

CREATE TABLE public.retention_batch_log (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_kind           text NOT NULL,
    run_id              uuid NOT NULL,
    batch_seq           bigint NOT NULL CHECK (batch_seq >= 0),
    cursor_before_at    timestamptz, cursor_before_id uuid,
    cursor_after_at     timestamptz, cursor_after_id  uuid,
    batch_size_before   integer NOT NULL, batch_size_after integer NOT NULL,
    rows_selected       integer NOT NULL DEFAULT 0,
    rows_locked         integer NOT NULL DEFAULT 0,
    skipped_locked      integer NOT NULL DEFAULT 0,
    skipped_reopened    integer NOT NULL DEFAULT 0,
    evicted             integer NOT NULL DEFAULT 0,
    promotions          integer NOT NULL DEFAULT 0,
    tombstones_written  integer NOT NULL DEFAULT 0,
    clusters_deleted    integer NOT NULL DEFAULT 0,
    duration_ms         integer NOT NULL CHECK (duration_ms >= 0),
    lock_wait_ms        integer NOT NULL DEFAULT 0,
    lock_timeouts       integer NOT NULL DEFAULT 0,
    pause_ms            integer NOT NULL DEFAULT 0,
    ewma_ms_per_row     double precision,
    est_bytes_reclaimed bigint  NOT NULL DEFAULT 0,
    dead_tuples_job     bigint,
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, batch_seq)
);
CREATE INDEX retention_batch_log_run ON public.retention_batch_log (run_id, batch_seq);
```
- Claim: short transaction, `UPDATE retention_state SET run_id=…, claim_token=…,
  lease_until=now()+900s WHERE id=1 AND (lease_until IS NULL OR lease_until < now())`;
  zero rows ⇒ another runner holds it, invocation exits cleanly. Each batch transaction
  re-verifies `claim_token` and extends the lease; a lost lease aborts the run without
  further batches (fencing, mirroring `cloud/queue.py`).
- Candidate selection per batch (keyset, in PostgreSQL):

```sql
SELECT j.id, j.closure_evidence_at
  FROM job j JOIN source s ON s.id = j.origin_source_id
 WHERE j.status = 'closed'
   AND j.closure_evidence_at < now() - (CASE WHEN <approved(s)>
        THEN interval '90 days' ELSE interval '30 days' END)
   AND (j.closure_evidence_at, j.id) > (:cursor_at, :cursor_id)
 ORDER BY j.closure_evidence_at, j.id
 LIMIT :batch_size
 FOR UPDATE OF j SKIP LOCKED;
```

  `<approved(s)>` is the publication-approval predicate from the 0022 recording mechanism
  (approval state, never `source.enabled` — correction in D2 §3). `SKIP LOCKED`
  (`lock-skip-locked`) means eviction never waits behind an ingestion persist holding job
  locks; skipped rows are counted and picked up by the next run's fresh sweep (cursor is
  per-run progress, runs are idempotent full sweeps).
- Batch transaction (lock order §2.1: retention_state → jobs by id → clusters by id →
  occurrences → change_events → tombstones): verify claim, select+lock candidates, re-check
  eligibility under lock (a concurrent reopen sets `status='open'` — such rows are skipped
  and counted `skipped_reopened`; closure evidence fields re-read, never trusted from the
  pre-lock snapshot), materialize promotions, demote, promote, clear `merged_into_job_id`,
  insert tombstones (`INSERT … SELECT`, multi-row), delete in FK order, advance cursor to
  the last selected `(closure_evidence_at, id)`, write the `retention_batch_log` row —
  all atomically. A crash rolls back batch and cursor together; resume re-reads the cursor
  and continues exactly where the last commit stopped.
- Invocation stop rule: before starting a batch, stop if
  `remaining_budget < predicted_batch_ms × 1.5 + finalize_reserve` where
  `predicted_batch_ms = batch_size × ewma_ms_per_row` and `finalize_reserve = 2 s` estimated
  (task finalize + lease release). On stop, the task is rescheduled (`next_claim_at`) with
  the cursor persisted; the run completes when a sweep selects zero candidates, at which
  point the run writes its summary (totals, invariant sweep results) and releases the claim.
  On disposable rehearsal the budget parameter may be raised (maintenance-window mode); the
  controller logic is identical.

### 5.3 Controller algorithm

State per run (persisted in `retention_state`, updated inside each batch transaction):
`batch_size` (init 50 estimated — at ≈170 ms/row measured-unbatched rate this is ≈8.5 s
estimated, inside one invocation with margin; the controller corrects from measurement),
bounds **[25, 1000]**, `target_ms = 2,000` estimated (≈10% of the 20 s invocation, ~8
batches per invocation), `pause_ms` init 250 estimated, bounds [100, 30,000].

Per batch, measure: `duration_ms` (monotonic), `rows_evicted`, lock contention:
`lock_wait_ms` = sum over the batch of own-backend lock wait sampled from
`pg_stat_activity`/`pg_locks` (ungranted locks held by `pg_backend_pid()` sampled at batch
start/mid/end; plus count of other backends in `wait_event_type='Lock'` on
`job`/`job_occurrence`/`job_cluster`/`change_event` at batch end). Sampling is approximate
by nature — it is a control signal, labelled estimated in telemetry, never an accounting
input. `SET LOCAL lock_timeout='2s'` and `SET LOCAL statement_timeout` = remaining invocation
budget (estimated values) bound every batch.

Update rules (evaluated after each batch):

- **Shrink fast:** if `lock_timeout` fired, or `duration_ms > target_ms × 1.5`, or
  `lock_wait_ms > 500`: `batch_size := max(25, batch_size ÷ 2)`;
  `pause_ms := min(30,000, pause_ms × 2)`; `consecutive_clean := 0`.
- **Grow slow:** else if `duration_ms < target_ms × 0.5` and `lock_wait_ms < 100`:
  `consecutive_clean += 1`; if `consecutive_clean ≥ 2`:
  `batch_size := min(1000, ceil(batch_size × 1.5))`; `pause_ms := max(100, pause_ms ÷ 2)`;
  `consecutive_clean := 0`.
- **Hold:** otherwise size and pause unchanged, `consecutive_clean := 0` unless clean.
- **EWMA:** `ewma_ms_per_row := 0.7 × ewma + 0.3 × (duration_ms / max(rows_selected,1))`
  (α=0.3 estimated), seeded from the first batch.
- **Inter-batch pause:** sleep `pause_ms` between batches (outside any transaction) so
  search and ingestion interleave; pause counts against the invocation budget in the stop
  rule.

Promotion-heavy batches (many canonical evictions) cost more per row; the EWMA absorbs this
without a special case (ponytail: one controller, measured inputs).

### 5.4 Telemetry

One `retention_batch_log` row per batch, written inside the batch transaction:
`run_id, batch_seq, cursor_before_at/id, cursor_after_at/id, batch_size_before/after,
rows_selected, rows_locked, skipped_locked, skipped_reopened, evicted, promotions,
tombstones_written, clusters_deleted, duration_ms, lock_wait_ms, lock_timeouts, pause_ms,
ewma_ms_per_row, est_bytes_reclaimed` (evicted × 1,002 B compacted marginal measured —
labelled estimated; realized reclaim only after VACUUM, reported separately by the
maintenance rehearsal), `dead_tuples_job` sampled from `pg_stat_user_tables.n_dead_tup`
(`monitor-vacuum-analyze`). Run summary aggregates the log; the log is retained 30 days
(U-10e). Eviction never runs VACUUM FULL itself; autovacuum state (`last_autovacuum`) is
snapshotted per run so dead-tuple growth is visible to the U-09 maintenance decision.

### 5.5 Alternatives rejected

- **Fixed 500–1,000-row batches (D2 candidate).** Rejected as the sole mechanism: at the
  measured unbatched rate a 500-row batch is ≈85 s estimated — it cannot fit a bounded
  invocation, and under search contention it would hold locks far longer. 1,000 remains the
  controller's ceiling, reached only when measurements justify it.
- **Time-based batches only (delete until deadline).** Rejected: a single statement's
  duration is not interruptible mid-batch without rollback waste; row-count batches with
  duration feedback give bounded rollback cost.
- **Eviction inside the ingestion persist transaction.** Rejected: couples eviction lock
  duration to ingestion, breaks the persist deadline reserve, and mixes two failure domains.
- **External scheduler/cron-only eviction with no queue claim.** Rejected: loses claim
  fencing and lease reclaim that the queue already provides; a crashed runner would need a
  second recovery mechanism.

### 5.6 Test obligations (S-3)

| ID | Test | Pass criteria |
|---|---|---|
| T-S3-01 | Adaptation under concurrent load: eviction + synthetic search workload + held `FOR UPDATE` locks on candidate rows | Batch size shrinks ≥1 step while contention injected; recovers (grows) after release; search workload completes with zero errors; lock waits bounded (no batch exceeds lock_timeout without rollback) |
| T-S3-02 | Bound enforcement: drive controller with extreme durations (stubbed measurements) | `batch_size` never leaves [25,1000]; `pause_ms` never leaves [100,30000]; growth requires 2 consecutive clean batches |
| T-S3-03 | Resume after interruption: kill runner mid-run (after ≥1 committed batch, and separately mid-batch) | Resumed run evicts exactly the eligible set: total evicted = eligible count, zero duplicate tombstones (PK), cursor monotonic, mid-batch kill leaves zero partial evictions |
| T-S3-04 | Reopen race: reopen a candidate job concurrently with its batch | Job remains `open` with live occurrence; counted `skipped_reopened`; no tombstone written for it |
| T-S3-05 | Lock-timeout path: hold a conflicting lock beyond `lock_timeout` | Batch rolls back cleanly (zero partial deletes), size halved, pause doubled, run continues and later evicts the row |
| T-S3-06 | Invocation budget: run with 20 s budget against a large eligible set | No batch starts when the stop rule forbids it; invocation finalizes inside budget; task rescheduled with cursor persisted |
| T-S3-07 | Deadlock freedom: concurrent eviction + ingestion persist + reconciliation | `pg_stat_database.deadlocks` unchanged across the run |
| T-S3-08 | Promotion invariants per batch (D2 procedure): canonical promotions across batches | After every batch: zero clusters without canonical, zero multi-canonical, zero dangling `merged_into` (complete-set sweep, as D2 Stage 2) |

**Risks / not measured (S-3):** per-row eviction cost at production row widths and on hosted
compute (VM-measured ≈170 ms/row is the only basis); lock-wait sampling fidelity;
promotion-heavy batch cost distribution; autovacuum behaviour under sustained eviction on
hosted Supabase (not measured, hosted-adoption gate).

---

## 6. S-4 — Verified deferred-posting reconsideration and eventual admission

### 6.1 Lifecycle state machine

A `quota_deferred` tombstone (kind defined in S-5) moves through:

```
            defer (S-1 admission denial)
  (none) ───────────────────────────────► deferred (state='active')
                                              │  re-presented + admitted (S-1 grant)
                                              ├──────────────────────► admitted (terminal for this row)
                                              │  vanish rule (§6.4) or horizon expiry
                                              └──────────────────────► expired (terminal; pruned after audit retention)
```

- **deferred:** identity known, no job row exists, posting was seen in a listing but not
  admitted. Fields: `first_deferred_at`, `last_seen_at`, `last_seen_run_id`, `seen_count`,
  `deferred_reason`, `quota_snapshot`, `content_hash`, `description_hash` (nullable),
  `expires_at`.
- **admitted:** a job row was created from a re-presentation. `admitted_job_id`,
  `admitted_at` set exactly once. The row is retained 30 days (estimated audit retention,
  U-10e-aligned) then pruned; pruning an admitted deferred row loses nothing (the job row
  and, later, its `closed_evicted` tombstone carry the lifecycle).
- **expired:** the posting vanished upstream or the horizon elapsed without admission. No job
  is fabricated, no closure is fabricated (it was never a job). Row pruned after the same
  30-day audit retention. `quota_deferred` rows **may** be deleted on expiry automatically —
  unlike unexpired `closed_evicted` rows (S-2 hard rule), they hold no closure evidence.

Re-deferral: a deferred identity re-presented while quota still denies stays `deferred`;
`last_seen_at`/`seen_count` update, `expires_at` extends (§6.4), `deferred_reason` and
`quota_snapshot` refresh to the latest denial. If the same identity is admitted, later
closes, and is evicted, that lifecycle is carried by a separate `closed_evicted` row (S-5
two-row model) — the deferred row's history is never rewritten into closure evidence.

### 6.2 Re-presentation rule (the admission trigger)

Admission is evaluated **only** when the posting is present in the accepted set of a persist
invocation for its source. A tombstone alone never fabricates a job row: descriptions are
transient (migration 0016), so the content needed to create a correct job row exists only at
re-presentation. This mirrors reopen semantics for existing jobs (reappearance in a listing
sets OPEN with fresh content) and keeps dedup honest — admission runs the normal normalize →
hash → `_assign_dedup` path on fresh content, with the `closed_evicted` cluster hint applied
when one exists (S-5).

Completeness nuance: re-presentation in a **partial** listing segment still admits (the
posting was actually seen; new postings persist incrementally today). Completeness gates only
absence-based inferences: vanish/expiry (§6.4) and closures (invariant 1). A deferred identity
absent from a partial segment learns nothing and changes nothing.

### 6.3 Quota-freeing triggers and admission order

Reconsideration happens on three triggers; only the first can admit:

1. **Re-presentation (admits):** every persist invocation for the source re-evaluates its
   deferred identities present in the accepted set, inside the S-1 admission decision.
2. **Quota-freeing events (schedules):** an eviction batch commit that frees retained bytes,
   a reconciliation epoch reset that frees accounted bytes, or a source quota increase sets
   the source's `next_due_at := LEAST(next_due_at, now() + 1 hour)` (estimated pull-forward)
   when the source has active deferred rows — the scheduler then re-presents the board
   sooner through the normal path. No direct admission occurs here (no content available).
3. **Reconciliation (schedules):** same pull-forward when drift correction frees headroom.

**Admission order** inside a persist invocation (deterministic, in PostgreSQL ordering where
a set is materialized):

1. Existing-job updates and reopens (never gated, §3.5).
2. Re-presented deferred identities, **oldest-first** by `(first_deferred_at,
   origin_external_id)`.
3. Brand-new postings in listing order.

**Fairness:** within a source, oldest-first is strict. Across sources, strict global FIFO is
not claimed: admission is per-source persist, bounded by per-source quotas (hot 2× / warm 1×
/ cool 0.5× / dormant 0.25× of base share) so no source can consume global headroom beyond
its share, and scheduler tier ordering bounds how often each source re-presents. The fairness
guarantee tested (T-S4-06) is quota-bounded fairness with oldest-first inside each source —
stated honestly rather than overclaimed as global FIFO. Starvation bound: a deferred identity
whose source refreshes at its tier cadence is reconsidered at every refresh; pull-forward
trigger 2 bounds the wait after quota frees to ≈1 hour + one refresh (estimated).

**Exactly-once admission:** job creation uses the existing `job_origin_identity` unique
constraint (`INSERT … ON CONFLICT DO NOTHING RETURNING` semantics in the persist loop's
fresh-job path) and the tombstone transition is fenced:
`UPDATE job_tombstone SET state='admitted', admitted_job_id=…, admitted_at=now()
WHERE origin_source_id=… AND origin_external_id=… AND kind='quota_deferred'
AND state='active'` — rowcount must be 1, inside the persist transaction (lock position 7).
A concurrent duplicate persist for the same source is already excluded by queue liveness +
claim fencing; the constraint pair makes exactly-once hold even if that assumption is
violated (T-S4-01 tests with direct concurrent transactions).

### 6.4 Expiry: vanish rule and horizon

- **Horizon:** `expires_at = last_seen_at + 30 days` (estimated; aligned with U-10e ops
  retention and source-refresh cadence — a posting unseen for 30 days across multiple
  refreshes is gone or the source is dormant; either way the dedup value of the deferred row
  is spent). Each re-presentation refreshes `last_seen_at` and extends `expires_at`.
- **Vanish rule (earlier expiry):** a deferred identity absent from a **complete** listing
  for its source, where `last_seen_at` is older than `max(72 hours, 2 × source refresh
  interval)` (estimated; mirrors the closure view's 72 h + later-complete-run discipline),
  transitions to `expired` during that listing's persist. Absence from incomplete listings
  never expires anything. The 72 h floor prevents a single anomalous complete listing from
  expiring fresh deferrals.
- Expiry writes no job, no closure evidence, no change_event against a job (none exists);
  the run result counts it (`deferred_expired`).

### 6.5 Surfacing and metrics

- `IngestionResult` gains `admission_deferred`, `deferred_admitted`, `deferred_expired`
  counts and an `accounting_stale` flag; `fetch_run` gains matching int columns
  (`admission_deferred`, `deferred_admitted`, `deferred_expired`, default 0 — mirrors the
  existing `jobs_*` counter pattern, queryable without parsing execution-log JSON).
- Batch artifacts list sources with active deferrals and their oldest deferred age (D2 Gate A
  "never silently reduce coverage" rule).
- Standing metrics (SQL over `job_tombstone` + `fetch_run`, computed at reconciliation):
  deferred current by source × reason; deferred age p95; admissions-from-deferred per day;
  expiry/vanish counts; deferral rate (deferred ÷ found) per source. A source whose deferral
  rate stays high while its quota binds is the signal for the S-2 review's quota discussion.

### 6.6 Alternatives rejected

- **Admit from tombstone content on quota-free (no re-presentation).** Rejected: descriptions
  are transient; the tombstone holds hashes, not content. Fabricating a job from hashes
  would create a row that never passed normalize/dedup on real content.
- **Drop deferred postings silently (no tombstone).** Rejected by U-10d approval: dedup
  cross-checks against published duplicates depend on knowing the identity was seen;
  silent drops also make coverage loss invisible.
- **Global FIFO admission queue across sources.** Rejected (ponytail): requires a global
  admission scheduler decoupled from per-source persist, contradicting the content-availability
  constraint; quota-bounded fairness achieves the bound that matters (no source starves
  another beyond its share).
- **Expire deferred rows on first complete-listing absence.** Rejected: one anomalous listing
  would expire fresh deferrals; the 72 h + refresh-interval floor mirrors the proven closure
  discipline.

### 6.7 Test obligations (S-4)

| ID | Test | Pass criteria |
|---|---|---|
| T-S4-01 | Deferred → quota frees → admitted exactly once: fill quota, defer, evict to free, re-present in a complete listing; repeat re-presentation; also run two concurrent persist transactions directly | Exactly one job row; tombstone `admitted` once with `admitted_job_id` set; second re-presentation is an update, not a duplicate; concurrent attempt yields one job (constraint + fenced transition) |
| T-S4-02 | Deferred → vanishes → expires: defer, then complete listings without the posting past the vanish rule | State `expired`; zero job rows ever created for the identity; zero closure evidence fabricated; `deferred_expired` counted |
| T-S4-03 | Incomplete listing absence: defer, then partial segments without the posting | Still `deferred`; `last_seen_at` unchanged; no expiry |
| T-S4-04 | Tombstone alone never admits: free quota, do not re-present | No job created; source `next_due_at` pulled forward per trigger 2; admission occurs only at next re-presentation |
| T-S4-05 | Oldest-first: three deferred identities, headroom for one | Oldest `first_deferred_at` admitted; other two remain deferred with refreshed snapshots |
| T-S4-06 | Cross-source fairness: two sources at quota, global headroom frees | Neither source exceeds its quota share; each source's oldest deferred admitted first within its share |
| T-S4-07 | Content changed on re-presentation | Admitted with the new `content_hash`; dedup assigns cluster per fresh content; tombstone hashes updated at admission |
| T-S4-08 | Deferred repost of an evicted identity: `closed_evicted` row exists, re-presentation denied, later admitted | Denial writes/updates only the `quota_deferred` row; admission rejoins the surviving cluster via the `closed_evicted` hint; exactly one canonical in cluster |
| T-S4-09 | Fail-closed deferral recovery: defer under `accounting_stale`, accounting recovers | Deferred rows carry reason `accounting_stale`; admitted on re-presentation after recovery without operator action |

**Risks / not measured (S-4):** refresh-interval distribution per tier at production scale
(vanish-rule basis); deferral rates under real λ (not measured); pull-forward cadence effect
on upstream rate limits (bounded by existing per-source `rate_limit_rps` and the -01 limiter
disposition — Gate C interaction, correction 8).

---

## 7. S-5 — Tombstone kinds schema (`closed_evicted` vs `quota_deferred`)

### 7.1 Two-row model

One `job_tombstone` row per `(origin_source_id, origin_external_id, kind)`. An identity may
hold both rows simultaneously (evicted history + pending re-admission); kinds are never merged
into one row and never share lifecycle fields. This is the schema-level enforcement of S-5:
conflation requires deliberately querying across kinds, and every query in §7.4 names its kind.

Kind lifecycles:

- **`closed_evicted`** — was a job row; written atomically inside the eviction batch
  transaction (S-3) at the moment the job is deleted. Carries closure evidence and cluster
  history. On repost admission it transitions to `state='admitted'` (consumed:
  `admitted_job_id`/`admitted_at` set) and is retained for audit until its horizon; if that
  job later closes and is evicted again, the row is **updated** with the new closure evidence
  (upsert on PK) and returns to `state='active'` with a fresh 3-year `expires_at`.
- **`quota_deferred`** — never a job row; written at admission denial (S-1/S-4). Carries
  deferral reason and quota snapshot. Transitions per §6.1 only.

### 7.2 Schema sketch

```sql
CREATE TABLE public.job_tombstone (
    origin_source_id    uuid NOT NULL REFERENCES public.source(id) ON DELETE RESTRICT,
    origin_external_id  text NOT NULL,
    kind                text NOT NULL CHECK (kind IN ('closed_evicted','quota_deferred')),
    state               text NOT NULL DEFAULT 'active'
                        CHECK (state IN ('active','admitted','expired')),
    content_hash        bytea NOT NULL,
    description_hash    bytea,
    cluster_id          uuid,            -- deliberately no FK: cluster may be deleted; value is historical
    was_canonical       boolean,
    closure_evidence_kind closure_evidence,  -- existing enum type (models.ClosureEvidence)
    closure_evidence_at timestamptz,
    first_seen_at       timestamptz,     -- closed_evicted: the job's first_seen_at
    change_event_count  integer CHECK (change_event_count >= 0),
    last_change_at      timestamptz,
    first_deferred_at   timestamptz,     -- quota_deferred only
    last_seen_at        timestamptz,     -- quota_deferred only
    last_seen_run_id    uuid REFERENCES public.fetch_run(id) ON DELETE SET NULL,
    seen_count          integer NOT NULL DEFAULT 0 CHECK (seen_count >= 0),
    deferred_reason     text CHECK (deferred_reason IN
                          ('source_quota','global_budget','accounting_stale')),
    quota_snapshot      jsonb,
    admitted_job_id     uuid,            -- deliberately no FK: historical link survives later eviction
    admitted_at         timestamptz,
    expires_at          timestamptz NOT NULL,
    shed_stage          smallint NOT NULL DEFAULT 0 CHECK (shed_stage IN (0,1,2)),
    shed_at             timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (origin_source_id, origin_external_id, kind),
    CHECK (expires_at > created_at),
    CHECK ((state = 'admitted') = (admitted_at IS NOT NULL)),
    -- kind-conditional integrity (named constraints in the real migration):
    CHECK (kind <> 'closed_evicted' OR (
        closure_evidence_kind IS NOT NULL AND closure_evidence_at IS NOT NULL
        AND was_canonical IS NOT NULL AND first_seen_at IS NOT NULL
        AND deferred_reason IS NULL AND first_deferred_at IS NULL
        AND last_seen_at IS NULL AND quota_snapshot IS NULL)),
    CHECK (kind <> 'quota_deferred' OR (
        closure_evidence_kind IS NULL AND closure_evidence_at IS NULL
        AND was_canonical IS NULL AND change_event_count IS NULL
        AND deferred_reason IS NOT NULL AND first_deferred_at IS NOT NULL
        AND last_seen_at IS NOT NULL AND shed_stage = 0)),
    CHECK (shed_stage <> 1 OR description_hash IS NULL),
    CHECK (shed_stage <> 2 OR cluster_id IS NULL)
);
CREATE INDEX tombstone_deferred_queue
    ON public.job_tombstone (origin_source_id, first_deferred_at)
    WHERE kind = 'quota_deferred' AND state = 'active';
CREATE INDEX tombstone_expiry
    ON public.job_tombstone (expires_at)
    WHERE state = 'active';
CREATE INDEX tombstone_cluster
    ON public.job_tombstone (cluster_id)
    WHERE kind = 'closed_evicted' AND cluster_id IS NOT NULL;
CREATE INDEX tombstone_kind_state
    ON public.job_tombstone (kind, state);
```

Choices, with reasons:

- **PK includes `kind`** — the two-row model; identity+kind lookups are PK lookups (ingestion
  unknown-identity path probes `closed_evicted` for rejoin and `quota_deferred` for
  admission state in one indexed query with `kind IN (…)` or two PK probes).
- **Text + CHECK for `kind`/`state`/`deferred_reason`** (mirrored by Python `StrEnum`s),
  following the 0021 ops-table precedent rather than new PG enum types: the kind set may grow
  (e.g. a future manual-archive kind) without `ALTER TYPE` migration choreography.
  `closure_evidence_kind` reuses the existing `closure_evidence` enum type so tombstone
  evidence values are identical to job evidence values by construction.
- **No FK on `cluster_id` / `admitted_job_id`:** both are historical references whose targets
  may legitimately be deleted (fully-evicted clusters are deleted in the same eviction batch;
  admitted jobs may later be evicted). An FK would either block those deletes or SET NULL
  away the rejoin history. The values are validated at write time inside the eviction/admission
  transactions.
- **Partial indexes match exact predicates** (`query-partial-indexes`): deferred queue
  (oldest-first per source), active expiry sweep, live-cluster rejoin/shed scan. No
  `content_hash` index initially (ponytail): dedup operates on job rows via `_assign_dedup`;
  the tombstone contributes identity + cluster hint, not content search. Add only if a Phase 2
  test demonstrates a need.
- **Shed consistency is constraint-enforced** (stage ⇒ field null), so a shed row can never
  silently regain a field.

### 7.3 Per-kind horizons and pressure handling

| | `closed_evicted` | `quota_deferred` |
|---|---|---|
| Horizon | `closure_evidence_at + 3 years` (U-10c approved) | `last_seen_at + 30 days` estimated, refreshed on re-presentation; vanish rule may expire earlier (§6.4) |
| Field-shedding | Stage 1 ≥12 mo, stage 2 cluster-dead or ≥24 mo (S-2 §4.4) | Never shed (short-lived; `shed_stage=0` enforced) |
| At expiry | State → `expired`; prune only after shed_stage=2, in batches, counts in artifact; pressure may accelerate shedding, never expiry deletion of unexpired rows | State → `expired`; pruned automatically after 30-day audit retention |
| Sub-budget pressure | Counts toward S-2 caps; hard cap pauses eviction, never deletes unexpired rows | Counts toward S-2 bytes; writes remain permitted over hard cap (safety valve, §4.3) |
| Repost behaviour | Admission rejoins surviving cluster via `cluster_id`, restores `first_seen_at` continuity on the new job row (job's `first_seen_at` = tombstone's, preserving age semantics), row → `admitted` | Admission creates the job via normal path; row → `admitted`; no cluster hint from this row |

### 7.4 Queries that must never conflate kinds

Each of these names its kind predicate explicitly; a query without a kind predicate over
`job_tombstone` is a review defect:

1. **Repost rejoin lookup** — `closed_evicted` only (cluster hint, `first_seen_at` restore).
2. **Admission-state lookup** — `quota_deferred` only (deferred → admitted transition).
3. **Deferred reconsideration queue** — `quota_deferred AND state='active'` only.
4. **Expiry sweeps** — separate statements per kind with per-kind horizon predicates; the
   `quota_deferred` sweep must not touch `closed_evicted` rows for the same identity.
5. **Pressure accounting** — bytes total across kinds, but counts, horizons, and responses
   per kind (S-2); a combined count is never used for a horizon decision.
6. **Eviction candidate selection** — reads `job` only; tombstones are never candidates.
7. **Closure candidacy** — `job_closure_candidates` reads jobs/occurrences/fetch_runs only;
   tombstones never create or satisfy closure evidence.
8. **Dedup (`_assign_dedup`)** — operates on job rows; the tombstone cluster hint is applied
   at job creation from the `closed_evicted` row only, before dedup assignment, and dedup
   may still merge the new job into a different cluster on content evidence (hint is a
   starting point, content wins — D2 Stage 3 semantics).
9. **Metrics** — per kind × state; cross-kind sums only where the metric is explicitly a
   storage total.

### 7.5 Alternatives rejected

- **Single row per identity with a kind column that transitions.** Rejected: a reposted
  evicted identity under quota denial would need closure evidence and deferral state in one
  row — exactly the conflation S-5 forbids; kind-conditional checks become state-machine
  spaghetti and expiry of the deferral would threaten closure history.
- **Separate tables per kind.** Rejected (ponytail): duplicates identity/hash/audit columns
  and forces UNIONs for storage accounting; one table with kind-conditional constraints gives
  the same separation with one migration surface. Revisit only if per-kind column sets diverge
  materially.
- **FK from `cluster_id` to `job_cluster`.** Rejected: blocks fully-evicted cluster deletion
  or destroys rejoin history via SET NULL (§7.2).
- **Storing deferred postings as job rows with a `deferred` status.** Rejected: pollutes every
  job-table invariant (liveness triggers require live occurrences for open jobs; visibility,
  dedup, and closure machinery would all need deferred-aware branches) and charges full job
  cost for unadmitted postings — the opposite of admission control.

### 7.6 Test obligations (S-5)

| ID | Test | Pass criteria |
|---|---|---|
| T-S5-01 | Kind-conditional constraint negatives: insert `closed_evicted` without closure evidence; `quota_deferred` with closure evidence; `quota_deferred` with `shed_stage=1`; admitted state without `admitted_at` | Every insert rejected by its named constraint; valid counterparts accepted |
| T-S5-02 | No cluster hint from deferred row: repost identity holding only a `quota_deferred` row | Job created without tombstone cluster assignment; dedup proceeds on content alone; exactly one canonical |
| T-S5-03 | Dual-row identity: `closed_evicted` + `quota_deferred` rows coexist; admit | Admission consumes deferred row (→admitted) and rejoins via closed_evicted hint; closed_evicted row →admitted with same `admitted_job_id`; kinds' fields never cross-written |
| T-S5-04 | Kind-scoped expiry: expire `quota_deferred` row for an identity holding both kinds | `closed_evicted` row byte-identical before/after (complete-row compare) |
| T-S5-05 | Complete-set accounting: counts by kind × state vs total; bytes vs relation size | Per-kind counts sum to total; no row lacks a kind/state; shed-stage/field consistency holds for every row (sweep, not sample) |
| T-S5-06 | Shed-stage-2 repost: evicted identity, cluster fully evicted and shed, repost | Job admitted as new cluster canonical; no duplicate visible job; `first_seen_at` continuity preserved from tombstone |
| T-S5-07 | Re-eviction upsert: admitted repost closes and is evicted again | Single `closed_evicted` row (PK upsert) with new closure evidence and fresh 3-year expiry; no duplicate row |
| T-S5-08 | Conflation negatives: run §7.4 queries against a mixed-kind fixture | Each query returns only its kind's rows; removing the kind predicate in a test double is caught by the fixture (queries are kind-predicated in code review + these tests) |

**Risks / not measured (S-5):** true per-row cost with S-5 columns/indexes (Phase 2 measures;
S-2 caps re-derived then); `first_seen_at` restore interaction with `job_first_seen_guard`
trigger — the guard's exact semantics must be re-read at implementation and the restore path
tested against it (named here so Phase 2 cannot miss it); enum-type reuse for
`closure_evidence_kind` requires the migration to reference the existing type created in
0001-era migrations — verified at migration authoring, not assumed.

---

## 8. Cross-safeguard test matrix and phase mapping

| Obligation | Phase | Gate it feeds |
|---|---|---|
| T-S3-01…08 (controller, P2 batches first) | Phase 1 (P2) | P2 gate: invariants + per-batch timing |
| T-S5-01…08, T-S2-02/04 (schema, shed, rejoin) | Phase 2 (tombstone+P1) | P1 gate with W1–W17 rerun + closure-lifecycle test (correction 12) |
| T-S1-01…10, T-S4-01…09, T-S2-01/03/05/06 | Phase 3 (admission) | Admission gate: quota-deferral end-to-end on disposable DB |
| T-S1-10 + T-S3-07 (deadlock freedom, combined) | Phase 4 | Verification gate |
| Drift calibration (T-S1-04 thresholds, TTL re-derivation, S-2 cap re-derivation from measured B/row) | Phases 2–3 | Constants frozen only from measured values; estimated values in this design are starting points, not acceptance values |

All tests run on disposable PostgreSQL 16 (17 in S1 CI), with complete-set invariant sweeps
(clusters without canonical = 0, multi-canonical = 0, orphan occurrences = 0, dangling
`merged_into` = 0, tombstone kind/state completeness) after every destructive step —
helper-level passes never upgrade an integrated claim.

## 9. Migration 0025 checklist (for the implementing workstream)

1. Create `storage_budget_state` (seed singleton: `measured_db_bytes` computed in-migration
   via `pg_database_size`, `measured_at=now()`, epoch 1), `storage_admission_reservation`
   (incl. `delta_applied_at timestamptz` for the §3.4 post-commit delta), `job_tombstone`,
   `retention_state` (seed singleton, unclaimed), `retention_batch_log`.
2. Add `fetch_run.admission_deferred/deferred_admitted/deferred_expired` int columns,
   `NOT NULL DEFAULT 0`, with non-negative checks.
3. Indexes exactly as sketched; RLS enabled with no policies on all new tables; revokes per
   0021/0022 pattern.
4. ORM models + definition-level parity tests extended to every new table/column/index/
   constraint; upgrade/downgrade/re-upgrade verified on disposable PG16; DB-test collection
   re-measured (S1 guard via operator route, S-6).
5. Constants (`EST_*`, `SAFETY_FACTOR`, thresholds, TTLs) live in one module
   (`db/storage_budget.py` or equivalent) with the measured/estimated basis in comments;
   no threshold is scattered across call sites.

## 10. Skipped / not checked, and risks

Skipped (ponytail): partitioning, object-storage archive, per-kind byte metering beyond
count×B/row, global FIFO admission queue, `content_hash` tombstone index — each named with
its revisit trigger in its section. Gate C claim-time deferral is specified only (correction
8; -01 owns the limiter disposition). Hosted adoption, hosted quota accounting, and hosted
compute behaviour are out of scope and **not measured**.

Not checked by this design workstream: live database behaviour of any sketch (no DB was
touched); `job_first_seen_guard` trigger interaction with `first_seen_at` restore (flagged
in §7.6 for Phase 2); `_assign_dedup` internal ordering vs tombstone hint application point
(must be pinned at implementation against the sequenced ingestion change sets, S-6);
Supabase hosted limits/pricing (re-verify at hosted-adoption time per @supabase).

Principal risks: (1) synthetic-width understatement makes every estimated constant
optimistic — mitigated by the safety factor and drift recalibration, but Phase 3 calibration
is a hard gate, not a formality; (2) the 3-year tombstone horizon is unaffordable at
λ ≥ 500/day inside 400 MiB (estimated) — S-2 surfaces this early, but the horizon decision
will likely need revisiting with real repost-rate evidence; (3) eviction per-row cost on
hosted compute is not measured — the S-3 controller adapts to whatever it measures, but
invocation-budget feasibility on hosted remains a hosted-adoption gate; (4) admission
accounting adds a serialization point per persist invocation — measured contention is a
Phase 3 obligation (T-S1-01/08), and if the singleton lock ever measurably throttles
ingestion, the recorded fallback is per-source reservation shards with a global counter
reconciled at epoch reset (rejected now as premature complexity).
