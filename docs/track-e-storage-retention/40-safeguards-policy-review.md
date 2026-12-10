# 40 — Integration safeguards + change-event policy review (2026-12-10)

Authority: Uzair 2026-12-10 (§§55–56 acceptance + preservation
directive). Register: **D-E-35** (checkpoint §57). Local commits
only; rides push #11 (push #10 frozen at `f14dd74`).

## 0. Acceptance record (§§55–56)

Accepted as independently verified: `refresh_lone_footprint`
(PG16+PG17, file 38) and C's Gate 3a migrated-schema set
(fixed 0.719 MiB, coexistence 0.727 MiB, marginal 161.71 B/job
@5.911, 170.72 @W1, all four displacement ceilings pass;
file 39). Planning estimates: **54,741** jobs central
measured-input, **54,547** conservative charge-basis (189 B/job
charge retained until final integrated calibration). Neither
is a guaranteed production capacity. G5 partial; E-R06 armed.

Register corrections (this file): the change_event retention
policy **review** is recorded as approved (implementation of
any destructive history policy is **not** authorized), and the
positive-drift ≤1 MiB interpretation is recorded as **accepted**
(absolute-drift reliability checks and fail-closed safeguards
unchanged). Neither remains labelled as awaiting initial
approval; D-E-31/D-E-32 wording superseded accordingly (§5).

## 1. Safeguard 1 — refreshes cannot postpone full reconciliation (pass, disposable PG16+PG17)

**Defect shape closed.** `refresh_lone_footprint` advances
`measured_at` and the epoch — the same clock general admission
trusted for staleness. Repeated refreshes could therefore keep
admission "fresh" indefinitely while pressure evaluation,
tombstone pruning and the per-relation decomposition (all
full-reconcile duties) never ran.

**Mechanism.** Full-reconciliation evidence now carries its own
clock: `reconcile_storage_budget` stamps
`relation_bytes._full_reconcile {at, epoch}`; refreshes never
write that marker. `AdmissionConfig.full_reconcile_stale_after_s`
= 3600 s (12 missed 300 s cadences; estimated calibration gate).
At the bound:

- general admission (`reserve_admission`) fails closed
  (`accounting_stale` deferrals; updates/closures persist —
  the existing fail-closed shape);
- the lone path (`evaluate_lone_board`) fails closed
  (`accounting_stale`);
- the advisory band reads `accounting_stale`, degrading the
  scheduler to the PAUSE shape (closure-confirming runs still
  enqueue);
- reconciliation itself is never gated by its own staleness.

The snapshot exposes `full_reconcile_at` / `full_reconcile_age_s`
so B reads both clocks from one contract. Bootstrap fallback:
pre-§57 budget rows have no marker; their reconcile age is
measured from `measured_at` until the first full reconciliation
stamps the marker (the fallback never applies once stamped).

**Verification (pass).** `test_refresh_cannot_postpone_full_reconciliation`
(PG16.16 + PG17.12, fresh DBs @0026): marker aged 7200 s →
refresh freshens the lone clock but reconcile age stays 7200 →
lone admission defers `accounting_stale`; second refresh at
+600 s → age 7800, still deferred; full reconciliation stamps
age 0 → admission resumes. Unit: bound-exact admissibility and
missing-evidence-is-stale.

## 2. Safeguard 2 — reservations conserved across epoch resets (pass, disposable PG16+PG17)

Active reservations (admission, lone-board, storage-operation)
are carried across epoch resets exactly once: committed bytes
absorb into the measured resident size, active charges carry at
their estimate, and the reserved counter is recomputed from
ledger + active operation bytes at every reset (refresh and
full reconcile alike). Partially allocated state (committed
reservation whose delta micro-transaction has not run) counts
at estimate until absorbed — the pre-existing ledger rule,
unchanged. Crash-reclaimed reservations (expiry sweep) return
their bytes exactly once: the sweep removes the entry and
decrements the counter in the same transaction, on every
reserve/refresh/reconcile path (the sweep now covers operation
reservations too).

**Verification (pass).** `test_reservations_conserved_across_epoch_resets`:
lone 25k + 10 MiB operation charges survive a refresh reset
and a reconcile reset with outstanding and counter exact
(drift 0); past the 300 s TTL the lone charge sweeps exactly
once (release afterwards is a counter no-op); operation
release returns the counter to 0. `test_operation_expiry_returns_bytes_exactly_once`:
expired operation bytes return once; double release is fenced.

## 3. Safeguard 3 — combined-operations budget coordination (pass, disposable PG16+PG17)

`reserve_storage_operation` / `release_storage_operation`
charge storage operations through the same budget ledger as
admission and staging (budget lock position 1; charges in
`relation_bytes._op_reservations`, counted in `reserved_bytes`,
snapshot outstanding, and the drift expectation — so the
counter stays exact with operations in flight). Limits:
growth operations (prefix-index backfill) check the 340 MiB
usable budget; maintenance workspace (`reindex_maintenance`,
W ≈ 15 MiB measured basis, file 36 §2.1) borrows against the
400 MiB hard budget and is returned by reclamation. Pricing
helpers: `MAINTENANCE_WORKSPACE_BYTES`,
`prefix_backfill_transient_bytes(jobs)` (435 B/job, B55
estimated). Operation reservations carry a TTL (default
3600 s) as the crash backstop and survive epoch resets (§2).

**Verification (pass).** `test_combined_operations_cannot_jointly_exceed_budget`:
at 300 MiB resident, a 54,741-job backfill transient
(23,812,335 B) admits; staging a 25k board then defers
`storage_headroom` (individually affordable, jointly over
usable); maintenance W admits against hard; a second backfill
defers with no charge; releasing the backfill restores staging
headroom; counter exact throughout, ending at 0.

**Suite totals (pass):** safeguards 4/4 + lone-board 8/8 +
storage-admission 10/10 = **22/22 PG16 and 22/22 PG17**;
admission units 25/25; Ruff + Mypy clean; DB collection
**405** (401 + 4 new; scope `PYTHONPATH=$PWD:$PWD/src`,
NO_PROXY sanitized). Disposable DBs `jobindex_s57_pg16/pg17`
dropped after verification; harnesses stopped. Hosted not
measured.

## 4. E-R10 named checks (folded into file 25 §6.5)

The three safeguards enter E-R10 as named integrated checks
(no standalone re-audits):

- **E-R10-S1** refresh/reconcile clock separation under
  production-paced cadence: refreshes at lone-path frequency
  for ≥2 reconcile bounds with reconciliation suppressed →
  admission must fail closed at the bound; decomposition age
  reported separately from measurement age.
- **E-R10-S2** epoch-reset conservation under concurrent
  staging drain + crash reclaim: outstanding == ledger +
  operations at every reset; no double-count, no lost charge.
- **E-R10-S3** combined peak: staging drain + backfill
  transient + REINDEX workspace concurrently at near-T-S2
  resident size → combined accounted never exceeds hard
  budget; deferrals distinct and progress eventual.

## 5. Change-event retention policy review (analysis only — no implementation authorized)

Basis (file 36, measured): 363.2 B/event maintained
(heap 185.4 + indexes 177.7); emission birth 1, closure +2,
1 per changed field; retained events/job stable 1.0 → upd3
6.83 → upd5 10.60 → long-lived 17.24; central scenario
E = 1 + U·e_upd + 2c = 5.9 (U=3, e_upd=1.5, c=0.20 assumed;
hosted churn not measured). Capacity equation (files 33/39):
N = 281,338,606 / (2,996.42 + m_event) at T_tomb 24 MiB,
prefix 100, s 170.72. All policy figures below are
**estimated** arithmetic on those measured components; each
policy needs its own measurement before adoption.

| Policy | m_event (B/job) | N (jobs) | Δ vs 54,741 | Audit consequence |
|---|---|---|---|---|
| Status quo (central) | 2,143 | 54,741 | — | Full fine-grained history for live jobs |
| 1a Lossless: idempotent-index hash + field coding (~300 B/ev) | 1,770 | 59,025 | +4,284 | None (lossless); hash-collision semantics to verify |
| 1b Lossless, fuller diet (~285 B/ev) | 1,682 | 60,141 | +5,400 | None |
| 2 Bounded history Ku=3 update events retained | 1,598 | 61,233 | +6,492 | Intermediate states beyond newest 3 lost for live jobs |
| 2 Bounded Ku=2 | 1,235 | 66,489 | +11,748 | As above, tighter |
| 3 Time-based 90 d (lifetime 180 d assumed) | 1,326 | 65,093 | +10,352 | Pre-window history lost; lifetime-sensitive |
| 3 Time-based 90 d (lifetime 365 d) | 911 | 71,992 | +17,251 | As above |
| 4 Compaction (snapshot + deltas, E≈3.0) | 1,090 | 68,853 | +14,112 | Current state reconstructable; pre-snapshot sequence lost |
| 4 Compaction (E≈2.5) | 908 | 72,056 | +17,315 | As above |
| 5 Hybrid: lossless 300 + Ku=3 | 1,320 | 65,178 | +10,437 | Bounded loss only |
| 5 Hybrid: lossless 285 + compaction E≈2.5 | 712 | 75,854 | +21,113 | Snapshot-bounded loss |

**Policy notes.**

1. **Lossless optimization.** `change_event` carries 4 indexes
   (pkey, `fetch_run_id`, job-time, and the unique idempotent
   index on `(occurrence_id, field, new_value, fetch_run_id)` —
   `new_value` text inside the index is the expensive term).
   Hashing `new_value` in the idempotent index and coding
   `field` as a smallint are lossless for storage; the
   idempotency semantics under hash collision must be verified
   (collision ⇒ false duplicate suppression; use a 256-bit hash
   to keep the risk negligible, verified by test). Estimated
   saving 63–78 B/event (17–22%). No audit loss; no G7
   interaction. This is the only policy family that needs no
   history-policy decision — only an implementation approval
   and a measurement run.
2. **Bounded histories.** Retain birth + closure + newest Ku
   content events per job; older content events deleted (or
   shed in stages). Binds hardest where bytes concentrate:
   long-lived jobs (17.24 → ≤8 retained at cap 8). Loses
   intermediate states for live jobs — extends the G7-accepted
   loss class from evicted jobs to live jobs; requires a new
   policy decision. Deletion must respect the P2 unlink
   contract (occurrence FK) and never touch closure evidence.
3. **Time-based retention.** Delete live-job events older than
   T (birth/closure retained). Yield is lifetime-sensitive
   (the dominant uncertainty is hosted job lifetime, not
   measured); long-lived jobs keep a rolling window, so
   retained bytes scale with churn rate × T, not lifetime.
   Same decision class as (2).
4. **Compaction.** Periodically replace a job's event chain
   with one state-snapshot event (full current field set) plus
   subsequent deltas. Preserves current-state reconstruction
   and post-snapshot history; loses the pre-snapshot sequence.
   Snapshot event is larger than a delta event (priced inside
   E≈2.5–3.0 as event-equivalents — estimated, needs
   measurement of snapshot width). Operationally heavier
   (compaction job on the S-3 controller pattern).
5. **Hybrid.** Lossless diet first (no decision), then
   compaction for long-lived jobs + a generous bound (Ku=4–6)
   as backstop. Largest capacity recovery per unit of audit
   loss: pre-snapshot sequences for long-lived jobs only.

**Recommendation.** Adopt in two steps: (i) lossless
optimization measurement + implementation approval (recovers
≈4.3–5.4k jobs, zero audit loss); (ii) a single policy
decision on the hybrid (compaction for long-lived jobs +
bounded backstop), priced at ≈75.9k central capacity
(+21.1k) with audit loss confined to pre-snapshot sequences
of long-lived live jobs. If Uzair prefers no live-job history
loss at all, the planning capacity stays 54,741 central
(29,966 at high churn) and the lossless step alone applies.
No destructive implementation is authorized by this review;
the generic-vs-Greenhouse salary-emission asymmetry (file 36
§1.2) should be decided with the same policy pass, since
emission width feeds every figure above.

## 6. Register corrections applied

- D-E-31: "confirmation owed at freeze" → positive-drift
  ≤1 MiB interpretation **accepted** (Uzair 2026-12-10);
  absolute-drift reliability checks (counter drift >1 MiB
  fail-closed, drift_level review >8 MiB/>2%) unchanged.
- D-E-32: "policy decision pending" → policy **review
  approved and executed** (this file §5); implementation of
  any destructive policy remains unauthorized pending
  Uzair's policy decision on §5's recommendation.
- D-E-35 (new): §§55–56 acceptance + safeguards + this review.

## 7. Skipped / not measured

Hosted cadence adherence for the 3600 s bound (estimated
gate); production-paced combined peak (E-R10-S3); policy
measurements (all §5 figures estimated on file 36
components); PG17 change_event repeat (file 36 §6 stands).
Gate C matrix re-run not repeated (no new lock positions —
operation reservations take budget lock position 1 only;
rides E-R10/Phase 5).
