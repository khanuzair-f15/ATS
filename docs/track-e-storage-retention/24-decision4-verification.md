# 24 — Track E Decision-4 Verification & Closeout

**Prompt:** JI-PROMPT-2026-12-08-02, Decision-4 (Uzair, 2026-12-08 14:58 IST: "record
the audit-history implications of P1 change_event capture-and-delete and verify its
authorization before any permanent adoption", plus the Phase 4 residual items).
**Branch:** `ji-2026-12-08-02-storage-retention`, worktree
`~/workspace/jobindex-q22/repo-ji02-storage`. **Status words:** pass / fail /
partial / measured / estimated / not measured / blocked. Every claim carries its
label; a result keeps its word every time it appears.
**Mandatory skills read before this work:** @ponytail, @karpathy-guidelines,
@supabase, @supabase_postgres_best_practices.
**Hosted state throughout:** revision 0021, 152 jobs, extraction off — untouched.
Hosted quota accounting and W1–W17 latency remain **not measured**.

## 0. Verdict summary

| Task | Item | Verdict | Label |
|---|---|---|---|
| 1 | Gate C full 23-row matrix vs preserved B14 `4bf5cd04` | **pass** — 23/23 PG16 + 23/23 PG17, deadlock delta 0 every row | measured |
| 2 | Cross-suite state pollution (2 in-suite victims) | **pass** — 3 root causes fixed test-side; victims pass in-suite, incl. second consecutive run on one DB | measured |
| 3 | E-R01 residual (lock-timeout deferred writes) | **pass** — hole closed; 0 new rows per timeout wave; charge recalibrated 930→1,451 B, capacity 28,906 | measured |
| 4 | G7 `change_event` capture-and-delete | **pass** — Uzair Option 1 authorized 2026-12-09; scope/atomicity/rejoin verified | measured |
| 5 | E-R02 ratification checklist (8 safeguards) | **pass** — 8/8, 3 fixed in this task; ratified wording recorded | measured |
| 6 | Phase 5 preparation | **pass** (document) — file `25-phase5-preparation.md` | measured |
| — | Post-integration proof at rebased HEAD (this file §7) | see §7 | measured |
| — | Decision-4 | **closed** | — |

Local commits (no push in this task; consolidated push #6 per
JI-PROMPT-2026-12-09-01 batching): `de79556` (Task 3), `d479c02` (Task 4),
`f58960c` (Task 5), `e58bcc7` + `ac5650d` (Task 2, rebased onto `f58960c` with
zero file overlap — verified), `d4033fb` + `6e2da04` (post-integration proof
fixes, §7), §45 checkpoint commit (§8). Push #5 landed remote
`0d278116` on `ji-2026-12-08-02-storage-retention-e1` (coordinator record;
re-verify remote HEAD before push #6 assembly).

## 1. Task 1 — Gate C matrix vs preserved B14 (measured)

Full 23-row Gate C matrix (`tests/db/test_gatec_cross_system_db.py`: X1–X8 +
C1–C10 + G3×2 + static audit + E-R05 hole repro) run against the **preserved**
B14 candidate `4bf5cd04`, not a moving worktree:

- **23/23 PG16** (61.04 s) and **23/23 PG17** (45.10 s); deadlock delta **0** in
  every row. Label: measured.
- Candidate identity bulk-verified via `verify_tree.py` **4/4**: ratelimit blob
  `ec206874`, B 0026 `7e903ff6`, B 0027 `bfbbae0d` exact; WAL trim content-equal
  modulo renumber. Label: measured.
- Rows newly measured vs B14 (beyond the 8-row re-run set X1,X2,X5,X7,C1,C2,C4,C8
  from file 23): X3, X4, X6, X8, C3, C5, C6, C7, C9, G3×2, static audit, E-R05
  hole repro. Zero divergence from the `0ec4497` run. Label: measured.
- Consequence: G2 stands against preserved B14; the file-25 §3.2 full-matrix
  re-run on **integrated** B code remains owed at Phase 5 (candidate identity
  changes at integration). Label: not measured (integrated tree).

## 2. Task 2 — Cross-suite state pollution (measured)

Reproduction (PG16 fresh @0025, normal collection order): solo both victims
pass; full `tests/db` **361 passed / 3 failed** of 364 (third failure was a
sibling Task-3 WIP test, later committed in `de79556`).

**Root causes (bisect-proven with a budget-singleton probe after each file):**

1. **Budget singleton (epoch/drift).** `test_perf_deadline.py` drives
   `worker.run_real_dispatch`, which calls `run_storage_maintenance` per
   dispatch; maintenance reconciles when `measured_at` age >
   `RECONCILE_CADENCE_S=300`. In-suite the seed ages past 300 s, so the first
   worker-path test reconciles seed bytes (9,501,719) against churned physical
   (~73 MB): epoch 1→2, drift ≈63.6 MB. Per-file snapshot/restore only covers
   tests calling reconciliation directly, so the mutation leaked to
   `test_budget_state_seed`. Production cadence self-heal is correct; the
   defect is test isolation.
2. **T-S1-04 injection.** Fixed 3000-row injection filled free space left by
   earlier insert/delete churn: relation growth 0.57 MiB in-suite vs >2 MiB on
   virgin relations. Physical free-space reuse, not state leakage.
3. **Platform leakage (second-run class).** A second consecutive run on one DB
   failed 7 tests: `tombstone_rejoin`/`deferred_boundedness` delete sources but
   never the `fakeats` platform; `retention_eviction`'s platform delete is
   FK-blocked because append-only publication approval records pin their
   platform (platform seed 79≠78; benchmark generator registry guard aborts at
   80; downstream claim pollution from the aborted generator's partial seed).

**Fix (test-side only; no production code, no assertion weakened, no skips;
ruff clean):** autouse `_isolate_storage_singletons` fixture in
`tests/db/conftest.py` snapshots `storage_budget_state` + `retention_state` +
platform keys + reservation ids before each DB test and restores them after
(deleting test-created reservations and unreferenced test-created platforms);
T-S1-04 inserts 3000-row batches until relation growth > max(4 MiB, 4% of
accounted), cap 40 batches with a loud stall assert, original `>2 MiB` assert
preserved; `retention_eviction` seeds sources on registry platform `greenhouse`
with unique tenant keys so approval records pin a seed row.

**Proof (pre-integration, @0025):** PG16 pass 1 fresh DB **365/1** — sole
failure `test_greenhouse_scale` ingest 96.9 s vs 60 s ceiling under load
11.8–18.5 with all correctness asserts green; solo rerun 1 passed → contention
flake, not pollution. PG16 pass 2, second consecutive run on the same DB:
**366/0**; post-run probe epoch=1, 0 reservations. PG17 affected suites (17
files): **133/0**. Gate C 23/23 both engines. Post-integration proof at the
rebased HEAD: §7. Label: measured. Residual (noted, not fixed):
`retention_batch_log` rows are not snapshot-restored (no seed assertion
observes them); the fixture prevents new pollution but does not retroactively
clean a previously polluted DB — proof DBs were fresh.

## 3. Task 3 — E-R01 residual (measured)

**Hole located.** Two fail-closed paths exist. (a) In-transaction stale/drift
fail-closed creates a reservation and charges deferred rows — not the residual.
(b) The lock-timeout/missing-budget path returns `_fail_closed_plan` with
`reservation_id=None`: probed brand-new identities already overflowed, but
`AdmissionPlan.decision_for` returned `overflow=False` for identities absent
from the reserve probe, so `record_deferred_posting` wrote **new, uncapped,
uncharged** tombstone rows on that path.

**Fix (minimal, calibration scope).** `decision_for` fail-closed unknown branch
now returns `overflow=True` (counted, no row). No batch-size bound needed: the
timeout path writes zero new rows.

**Quantification (measured, disposable PG16, real ingestion path, n=3,000
reserve-written deferred rows):** deferred row **936.0 B logical**
(`pg_column_size`; `quota_snapshot` 702 B avg), **1,119.6 B/row physical**
(`pg_total_relation_size` delta incl. indexes; heap 1,024 B/row). Pre-fix
worst case per timeout batch: unknown identities (≤ accepted batch size) ×
1,119.6 B uncharged and accumulating. Post-fix: **0 new rows per timeout batch**
(proven over 3 consecutive timeout waves × 20 brand-new identities; row count
and `reserved_bytes` constant). The E-R02 record cap therefore bounds total
stock on every path: capacity **28,906 rows** × 1,119.6 B ≈ **30.9 MiB
physical < 40 MiB hard cap < 400 MiB budget**. Refresh churn 1,097.7 B/refresh
pre-VACUUM (one dead tuple per refresh); post-VACUUM wave growth ≤100 B/row
(dead-space reuse proven). Reconciliation absorbs physical growth into
`measured_db_bytes` within the 900 s stale window.

**Charge recalibration (also E-R02 safeguard 7):** Phase 4 charge 930 B
understated measured physical growth by ~17% (snapshot grew since the 776 B
Phase 4 measurement). `EST_TOMBSTONE_DEFERRED_BYTES` 600→936 (measured logical)
→ charge **1,451 B** (covers physical with ~30% margin). Finite capacity
supersedes Phase 4's 45,100 → **28,906 rows**. Deferred-only reservation charge
1,186→1,707 B; admitted marginal 5,519 B unchanged. Tests pinning
930/1,186/2,790 updated. Tests: `test_d4_timeout_fail_closed_writes_no_new_deferred_rows`,
`test_d4_consecutive_timeouts_bounded`, `test_d4_deferred_physical_within_charge_and_cap`
— 3 passed; affected suites 53 passed. Label: measured (disposable PG16);
hosted not measured.

## 4. Task 4 — G7 capture-and-delete: PASS (measured)

**Uzair's authorization (Option 1, 2026-12-09), scope verbatim** as recorded in
`src/jobindex/db/README.md` (commit `d479c02`):

> P1 `change_event` capture-and-delete (G7, authorized by Uzair 2026-12-09,
> Option 1 — permanent policy adoption, not hosted execution): when P1 evicts a
> job, the batch first captures identity/closure evidence into the
> `closed_evicted` tombstone (`content_hash`, `description_hash`, `cluster_id`,
> `was_canonical`, `closure_evidence_kind/at`, `first_seen_at`,
> `change_event_count`, `last_change_at`) and then deletes the job's
> `change_event` rows, occurrences and the job itself in the same transaction
> as the batch log and cursor update — capture and delete are atomic, so a
> timed-out or rolled-back batch leaves both the events and the job intact.
> Scope is strictly eligible closed jobs past the source-tiered retention
> horizon (approved 90 d / unapproved 30 d, rechecked under lock at delete
> time); live, stale-unconfirmed and recently-closed jobs are never captured.
> Eviction metadata and batch accounting (`retention_batch_log`: evicted,
> tombstones_written, change_events_deleted, est_bytes_reclaimed) are
> preserved, and repost-rejoin continuity is unchanged (a reposted identity
> rejoins via its tombstone with the original `first_seen_at`). P2 occurrence
> pruning keeps its unlink-and-retain behavior for surviving jobs
> (`occurrence_id` set NULL, event rows retained); capture-and-delete applies
> only where the job row itself is deleted, because `change_event.job_id` is
> RESTRICT NOT NULL and unlinking cannot unblock a job delete. **Audit
> reconstruction limitations (accepted under G7):** after capture-and-delete,
> the per-field change history of an evicted job is not reconstructible — only
> the aggregate `change_event_count` and `last_change_at` survive, so
> field-level before/after values, per-event `fetch_run` attribution and the
> event sequence are permanently lost for evicted jobs; closure reasoning
> survives only as `closure_evidence_kind/at`; and once a tombstone itself
> expires/sheds past its horizon, even the aggregate counts are gone.
> Reconstruction of an evicted job's audit trail therefore requires
> pre-eviction exports or backups, which this policy does not provide.

**Verification:** `_EVICT_WINDOW_SQL` + `_RECHECK_ELIGIBLE_SQL` require
`status='closed'` and `closure_evidence_at` past the source-tiered horizon
(90 d approved / 30 d unapproved), rechecked under lock; the `job` CHECK forbids
closed without closure evidence. New negative test
`test_d4_g7_capture_delete_only_eligible_closed_past_horizon`: live,
stale-unconfirmed and recently-closed (5 d) jobs keep job+occurrence+events
intact; only the 40 d-closed job is captured (tombstone `change_event_count=3`,
`last_change_at`, closure kind/at, `first_seen_at`, hashes populated), events
deleted, batch log records evicted=1/tombstones_written=1. Atomicity test
`test_d4_g7_capture_delete_atomic_on_lock_timeout`: a held `change_event` row
lock → repeated 300 ms lock-timeout batches leave job/events intact with no
tombstone; after release the job evicts whole. Repost-rejoin green
(`test_tombstone_rejoin.py`); P2 unlink-and-retain untouched
(`test_retention_p2.py`, `change_events_unlinked` asserted); P1 delete path
unchanged. Counts: eviction+P2+rejoin 37 passed; new G7 tests 2 passed. Label:
measured. Observation (not a G7 blocker): against a persistently held lock with
unseeded EWMA the eviction run retries timed-out batches without a budget stop;
atomicity holds throughout — candidate hardening for a later prompt.

## 5. Task 5 — E-R02 ratification: 8/8 PASS (measured)

| # | Safeguard | Verdict | Evidence |
|---|---|---|---|
| 1 | Metrics distinguish fetched/admitted/updated/durably-deferred/overflow-counted | **pass (fixed)** | `fetch_run.deferred_overflow` column added (migration `0026_fetch_run_deferred_overflow`, provisional numbering; downgrade/upgrade cycle verified), persisted by generic + Greenhouse paths. `test_d4_er02_metrics_distinguish_and_overflow_never_indexed`: found 4 / new 0 / updated 1 / deferred 1 / overflow 2 in result and `fetch_run` row |
| 2 | Overflow never counted indexed | **pass** | Same test: no Job rows for overflow identities; `jobs_new=0` |
| 3 | Overflow never closure evidence | **pass** | Same test: complete listing absent overflow identities → `jobs_closed=0`, `deferred_expired=0`, no closed change events; overflow keys stay in seen set |
| 4 | Retries/reclamation no double-count | **pass** | `test_d4_er02_overflow_exactly_once_bounded_and_visible`: finalize retry keeps presentations=3 (fenced `delta_applied_at`); reconcile carries block forward unchanged; recovery admits exactly once without recounting. `test_t_s1_05_true_up_exactly_once`, `test_e_r02_resumption_drains_oldest_first_exactly_once` green |
| 5 | Overflow accounting bounded | **pass** | Same test: block key set fixed (5 keys), `by_reason` ⊆ 3-value reason enum, JSON <512 B — O(1) storage |
| 6 | Coverage limitations visible in monitoring + deployment evidence | **pass (fixed)** | Artifact `deferred_overflow` block gains `coverage_limitation` field; per-run `fetch_run.deferred_overflow` durable; README records ratified semantics. Test asserts artifact presentations=3 + limitation text |
| 7 | Record cap conservative vs measured physical growth | **pass (fixed)** | Charge recalibrated 930→1,451 B (Task 3); `test_d4_deferred_physical_within_charge_and_cap`: measured physical/row ≤ charge, capacity×physical ≤40 MiB |
| 8 | Logical cap ≠ physical cap claim | **pass** | Artifact `physical_limitation` field + `storage_space.physically_reclaimed_bytes = {value: null, label: not measured}` asserted; README physical-reclamation limitation recorded |

**Ratified wording (Uzair, 2026-12-09)** as recorded in
`src/jobindex/db/README.md` (commit `f58960c`):

> Ratified semantics (Uzair, 2026-12-09): denied new postings produce a durable
> deferred identity record where capacity permits; otherwise explicit,
> exactly-once overflow accounting (durable per-run `fetch_run.deferred_overflow`
> counter, migration 0026 provisional; exactly-once cumulative counter in
> `relation_bytes._deferred_overflow` on the reservation path; artifact block
> with coverage/physical limitation fields). Overflowed identities are never
> indexed and never closure evidence; one that vanishes before re-presentation
> is counted but individually unrecoverable, and coverage is incomplete while
> overflow presentations > 0 (visible in the artifact block). Overflow
> accounting storage is O(1) (one counter + bounded per-reason map). Refreshes
> of recorded rows always succeed; persist never fails on overflow;
> retries/reclamation never double-count (fenced `delta_applied_at`,
> reconciliation carries the block forward). **Physical-reclamation
> limitation:** the record cap is a logical estimated-bytes bound, not a
> physical reclaim claim — DELETE/VACUUM create reusable space only, and
> physical exit past the hard cap may require approved VACUUM FULL/REINDEX-class
> maintenance measured before/after; no hosted destructive maintenance is
> authorized by this policy.

Cumulative-accounting note: the budget-state `_deferred_overflow` block counts
reservation-path overflow exactly once at finalize; timeout-path overflow (no
reservation) is durable per-run on `fetch_run.deferred_overflow`, so the
all-paths cumulative is the `fetch_run` sum. Both surfaces are bounded and
visible. Label: measured.

## 6. Task 6 — Phase 5 preparation

File `25-phase5-preparation.md` (same directory) is the Phase 5 execution
procedure: integration candidate assembly sequence (E→B→D→F→C consumption,
checkpoint §37→§45 merge incl. the B/C §39 collision resolution, register merge
on `db3c325f…`, shared-file ownership), migration central allocation after 0025,
Gate C rewiring to integrated B code + S1 inclusion decision, collection
re-measure + cumulative operator patch, verification gates V1–V10 ending in
Uzair's S1 dispatch, G5/M18 consumption path, limits register L1–L16, resume
commands. It prepares Phase 5; it executes nothing and authorizes no push,
dispatch, or hosted step. Label: measured (document).

## 7. Post-integration proof at rebased HEAD (measured)

Environment: disposable PG16 16.16 :55436 + PG17 17.12 :55437 (harness
`pg16-fresh`/`pg17-fresh`, workspace-extracted binaries, loopback only);
`NO_PROXY=localhost,127.0.0.1`, proxies unset, `PYTHONPATH` pinned to this
worktree. Fresh DBs `d4post16`/`d4post17` built at explicit revisions
`0024_s7_coverage → 0025_storage_retention → 0026_fetch_run_deferred_overflow`
(each step read back from `alembic_version`); `search_reader` provisioned;
platform seed 78 on both. HEAD under test: `ac5650d` + fix commits `d4033fb`
and `6e2da04` (below). Load during runs 1.1–6.7 (shared VM with sibling
tracks active, labelled).

**Collection:** `tests/db` collect-only = **391** (384 at `cd69059` + 7 new
`test_d4_er01_g7_er02_db.py` nodes; Gate C file = 23 of the 391). Label:
measured.

**PG16 full `tests/db`** (368 nodes; Gate C file excluded — it runs against
its own integrated-schema DBs, below). First run **367 passed / 1 failed**
(635.31 s): both pollution victims (`test_budget_state_seed`,
`test_t_s1_04_drift_detected_and_epoch_reset`) passed in-suite and
`test_greenhouse_scale` passed in-suite; the sole failure was a Task-5
fixture lag found by this proof — `test_fetch_run_counter_constraints`
expected only the three 0025 checks; 0026 adds
`ck_fetch_run_deferred_overflow_nonnegative` (the model `CheckConstraint` was
already declared and ORM parity green — the test's literal expected set was
stale). Fixed in `d4033fb` (expected set names all four; no assertion
weakened); schema file + T-S1-04 re-run: **17 passed**. The second consecutive
run then exposed a cleanup-timeout cascade (361/7, later 362/6): T-S1-04's
`_cleanup` hit the 30 s client command timeout on the twice-churned DB,
leaving its 12,000 injected open jobs + `recon_*` source behind; six
downstream global-count tests failed on the leftover (`visible_core`
12001/12003, dispatch counts 2≠1, W117), and one search test additionally hit
a harness artifact (`llvmjit.so` cannot load `libLLVM-17.so.1` in the
workspace-extracted PG16 binaries — triggered only at the polluted DB's query
cost). Fix (`6e2da04`): every `_cleanup` statement ctid-batched (250-row,
progress-guaranteed selects), `ANALYZE` before cleanup, whole per-source
cleanup retries after rollback on timeout (one transaction throughout —
per-batch commits trip the deferred open-job trigger, verified); proof DBs
run with `jit=off` (extracted-binary artifact removed, disclosed). Final
proof on a rebuilt fresh `d4post16`, two consecutive full runs: **pass A
368 passed / 0 failed** (469.46 s), **pass B (second consecutive, same DB)
368 passed / 0 failed** (486.07 s) — victims and `greenhouse_scale` green
in-suite in both. (One intermediate attempt under sibling contention showed
the known `greenhouse_scale` timing flake — first ingest 61.3 s vs the 60 s
ceiling with correctness asserts green; classified contention, and the final
A/B pair is fully green including that test. Two VM replacements interrupted
earlier attempts mid-run; a duplicated concurrent run on one DB caused one
54-failure artifact run, root-caused and discarded — none of those runs is
cited as evidence.) Label: measured.

**PG17 affected suites** (storage admission, reconciliation + crash, retention
eviction + P2, quota deferral, tombstone pressure + rejoin, deferred
boundedness, d4 E-R01/G7/E-R02, storage schema, G4 lifecycle — 12 files on
`d4post17`): **112 passed / 0 failed** (105.91 s final re-run; 193.91 s first run). Label: measured.

**Gate C full 23** (`retention.py` changed post-matrix in `de79556`/`f58960c`,
so the matrix re-ran in full): first attempt on the pre-Decision-4 test chain
failed 17/6 with `UndefinedColumnError: fetch_run.deferred_overflow` — the
test chain predated E's 0026 while the integrated ORM requires its column.
Fixture updated in `d4033fb` to chain B `0026_limiter` on
`0026_fetch_run_deferred_overflow` (the §8 allocation shape; downgrade/
re-upgrade cycle + RLS/revoke parity re-verified per build, both engines).
Rebuilt `e_gatec_pg16`/`e_gatec_pg17`, then: **23/23 PG16** (29.35 s final re-run; 76.59 s first run) and
**23/23 PG17** (22.50 s final re-run; 60.74 s first run) vs the B14 worktree candidate (`c27acdc` B14
milestone tree; preserved-identity evidence §1). Label: measured.

**Offline:** admission units + schema parity **35 passed**. Ruff on the three
`d4033fb` files: 10 pre-existing findings before and after (0 new). Label:
measured.

Logs: `/tmp/d4post_pg16_passA.log`, `/tmp/d4post_pg16_passB.log`,
`/tmp/d4post_pg17_affected.log`, `/tmp/d4post_gatec16.log`,
`/tmp/d4post_gatec17.log` (earlier attempts' logs were lost to VM
replacements; their counts are recorded above from captured output); DB
build `~/workspace/jobindex-q22/d4-post-build.py`.

## 8. Migration allocation note

E's overflow migration `0026_fetch_run_deferred_overflow` is **provisional**
(revision id unique; number collides with Track B's provisional 0026 and Track
D's provisional 0026). Recommendation: allocate it the slot **immediately after
0025** at central allocation (it extends E's own 0025 `fetch_run` counters and
was verified chained 0025→0026 locally); the B block (0026–0030) then shifts
+1. Central allocation (coordinator, per file 25 §2) confirms the final number;
renumbering re-verification (explicit-revision PG16+PG17 chain, file 25 §2.3)
is mandatory. Label: recommendation — final number not measured until
allocation executes.

## 9. Outstanding limits (not upgraded by this closeout)

- **G5 / M18: partial.** Trigger constants stay unfrozen
  (`trigger_constants_frozen=False`, E-R06 guard enforced) until C's eight-field
  measured M18 set lands (file 25 §6). Interim planning allowance 182 B/job
  stands, labelled estimated.
- **Hosted quota accounting (incl. WAL/backups): not measured.** Hosted stays
  0021/152 jobs/extraction off; hosted adoption is a separate prompt.
- **W1–W17 latency acceptance: not measured** (correctness pass measured; S4
  needs its own approval, not dispatched).
- **Final migration chain + S1 at integrated SHA: pending** (Phase 5, file 25
  V1/V9). E-only collection at this HEAD: §7; the integrated collection is
  re-measured at freeze, never summed.
- **Gate C on integrated B code: not measured** (measured vs candidates
  `0ec4497` and preserved B14 `4bf5cd04`; file 25 §3.2).
- Eviction retry loop against a persistently held lock has no budget stop while
  EWMA is unseeded (atomicity unaffected) — hardening candidate, not
  Decision-4 scope.
- WAL ≤2.5 GB/day remains modelled, not measured.

## 10. Push #6 handoff

Manifest: `/tmp/d4-push6-manifest.txt` — **19 files** (path + blob SHA per
file, `git diff --name-only cd69059..875b482`; secret scan 0 matches for
`ghp_`/`github_pat_`/`AKIA`/`PRIVATE KEY`/credentialed `postgres://` URLs). **No push performed by this task.** Push #6 goes through the
coordinated queue: re-verify remote HEAD (`0d278116` expected), reconcile
sibling landings, one push-files call, 100% blob verification via
`verify_tree.py`, per JI-PROMPT-2026-12-09-01.

## 11. Evidence index

- `/tmp/d4-er01-g7-er02-results.md` — Tasks 3+4+5 raw results (commits
  `de79556`, `d479c02`, `f58960c`).
- `/tmp/d4-pollution-results.md` — Task 2 reproduction/fix/proof (commits
  `e58bcc7`, `ac5650d` after rebase); logs `/tmp/d4poll_*.log`.
- Task 1 matrix evidence: coordinator handoff (§1 numbers); B14 identity via
  `verify_tree.py` 4/4.
- Post-integration logs: §7.
- Files 22 (G7 packet), 23 (B14 rerun), 25 (Phase 5 preparation) in this
  directory; checkpoint §44 (Phase 4) + §45 (this closeout) in the repo.
