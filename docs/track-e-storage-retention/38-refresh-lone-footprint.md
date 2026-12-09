# 38 — refresh_lone_footprint (B55 cadence resolution) + prefix-index term

Date: 2026-12-10. Track E, JI-PROMPT-2026-12-08-02.
Checkpoint §55; register D-E-33. Local commits only; rides
push #11 (push #10 manifest frozen at `f14dd74`).

## 1. Problem

E-R08 (file 35, §53) set the lone-path snapshot staleness
bound at 120 s (provisional B48 bound) while full S-1
reconciliation runs on a 300 s cadence. Between
reconciliations the lone path would fail closed on age
alone — safe, but it makes lone-board admission depend on
reconcile timing rather than on storage reality. B55
(Track B, `34dc000`) resolved the cadence without relaxing
freshness: on an `accounting_stale` deferral B triggers an
E-owned on-demand refresh and retries once. This file
records E's implementation of that entry point.

## 2. Implementation — pass (disposable scope)

`refresh_lone_footprint(context, *, now=None)` in
`src/jobindex/db/retention.py` (commit `26cdd06`):

- Budget lock first (Gate C merged-order position 1), then
  the expiry sweep — identical lock discipline to
  `reserve_lone_board` and `reconcile_storage_budget`. No
  new lock positions; Gate C matrix re-run not required
  (rides E-R10/Phase 5 as before).
- Coalescing: a caller that finds the snapshot already
  fresh for the lone bound (age ≤120 s) **and** reliable
  (counter drift ≤1 MiB) returns it without re-measuring.
  Callers serialize on the budget lock, so at most one
  genuine refresh runs per staleness window.
- Genuine re-measurement (never a timestamp touch):
  `pg_database_size(current_database())`; committed
  reservations absorbed into the measured resident size
  (state → `reconciled`); active reservations carried to
  the new epoch; reserved counter recomputed from the
  ledger; physical drift (`measured − accounted_before`)
  recorded in `drift_bytes`/`drift_at`. This is the
  epoch-reset core of `reconcile_storage_budget`.
- Deliberately **not** done by a refresh: pressure
  evaluation, artifacts, pruning, deferred reconsideration
  scheduling, and the `relation_bytes` per-relation
  decomposition. `_UPDATE_BUDGET_REFRESHED_SQL` leaves
  `relation_bytes` untouched so a stale decomposition is
  never presented as current-epoch evidence; the full
  reconciliation remains the decomposition's owner.
- Fail closed: missing budget singleton → `None`; lock or
  statement timeout (2 s / 5 s admission timeouts) →
  `None`. No fabricated freshness; nothing is written on
  the failure paths beyond the expiry sweep on the
  already-fresh path.
- Return: the post-refresh `StorageFootprintSnapshot`
  (counter drift 0 by construction — the counter is
  recomputed from ledger rows, not asserted).

B's integration shape (B55): reserve → on
`accounting_stale`, call `refresh_lone_footprint` once →
retry reserve once. `None` from refresh keeps the
deferral. The 120 s bound is unchanged.

## 3. Verification — pass (disposable PG16.16 + PG17.12 @0026)

Fresh disposable databases (`jobindex_refresh_pg16`,
`jobindex_refresh_pg17`) migrated by explicit revision to
`0026_fetch_run_deferred_overflow` (read back from
`alembic_version` on both engines). Harness note: the VM
replacement had again removed `/usr/lib/postgresql`;
PG16.16 binaries were restored from the PGDG pool into
`~/workspace/pg16root` (persisted, mirroring `pg17root`)
and both harness clusters restarted on their unchanged
data directories (identity read back: data_directory +
port + version before any write).

New tests in `tests/db/test_lone_board_admission_db.py`
(4; collection 397 → **401**):

| Test | Proves |
|---|---|
| `test_refresh_lone_footprint_stale_then_admit` | 300 s-aged snapshot defers `accounting_stale`; refresh re-measures (resident = real `pg_database_size`, not the seeded cache), epoch 1→2, `relation_bytes` untouched; retry admits; second refresh in-window coalesces (epoch unchanged) |
| `test_refresh_lone_footprint_coalesces_concurrent_callers` | 4 concurrent refreshes → exactly one epoch bump; all callers observe identical epoch/`measured_at` |
| `test_refresh_lone_footprint_absorbs_committed_no_double_count` | committed reservation → `reconciled` (epoch 1), active carried to epoch 2; counter and outstanding = active charge only; accounted = resident + active |
| `test_refresh_lone_footprint_fail_closed_missing_row_and_timeout` | missing singleton → `None` + reserve stays `accounting_stale`; forced measurement timeout (pg_sleep vs 100 ms statement timeout) → `None`, epoch/`measured_at`/bytes unchanged |

Results: lone-board file **8/8 PG16, 8/8 PG17** (4 prior +
4 new). Affected suites PG16: `test_storage_admission_db.py`
+ `test_admission_units.py` **31/31**. Ruff clean; Mypy
clean on `retention.py`. Disposable databases dropped
after the runs; harnesses left stopped.

Not measured: hosted behavior (no hosted execution
authorized); refresh latency under production contention
(the 2 s lock timeout bounds it fail-closed by design;
E-R10 production-paced run is the measurement point).

## 4. B55 prefix-index term — recorded, recompute shown

B55 measured (Track B, disposable): dedup prefix-index
steady cost **39.3 B/job @100k** on synthetic short titles;
**~100 B/job retained as the planning bound** pending
real-title measurement. Backfill: 80.3 s/100k contended
(partial, contended) with a **~435 B/job row-version
transient** until maintenance reclaims it.

Recorded as named term **m_prefix** in the E-R09 equation
(file 36 §3.3). Recompute (central m_event 2,143,
T_tomb 24 MiB, VA 188.25, REINDEX):

| m_prefix | N (T_tomb=0) | N (T_tomb=24 MiB) |
|---|---|---|
| 0 (file 36 posture) | 60,631 | 55,655 |
| 39.3 measured (synthetic) | 60,162 | 55,224 |
| **100 planning bound** | **59,454** | **54,574** |

All figures **estimated** (arithmetic on measured inputs;
39.3 B/job is measured on synthetic titles, not production
titles). Planning posture superseded: **54,574 jobs**
(central + tombstone reserve + prefix bound), Δ −1,081
(−1.9%) vs 55,655. E-R10 re-measures m_prefix on
real-title corpora; the bound is replaced by the measured
value at freeze.

Backfill transient: 435 B/job × 54,574 ≈ **23.1 MiB**
(estimated). Maintenance-scheduling constraint: backfill
must be batched inside E maintenance accounting so
transient + REINDEX workspace (W ≈15 MiB, §54) fit the
headroom at the maintenance trigger — at 348 MiB trigger,
headroom to 400 MiB is 52 MiB ≥ 38.1 MiB combined
(estimated fit); at 360 MiB it is 40 MiB, a bare fit.
Backfill therefore runs at or before the 348 MiB trigger,
never as an unbatched operation near T-S2. Selective
indexing for oversized employers stays a research outcome
if partitioned dedup activates (B55); not adopted here.

## 5. Status

- refresh_lone_footprint: **pass** (disposable PG16+PG17).
  E-R08 cadence residual from file 35 §4 closed on the E
  side; B55 already consumes the contract B-side.
- E-R08 remains **open** pending integrated verification
  (E-R10 / Phase 5), unchanged.
- Capacity planning posture: **54,574** (estimated;
  supersedes 55,655). Uzair's change_event policy decision
  remains the dominant term either way (m_event 2,143 vs
  m_prefix ≤100).
- G5 partial; E-R06 armed; hosted not measured; no
  closure claim. Push #11 carries this milestone
  (retention.py + tests + §§55 records + file 38).
