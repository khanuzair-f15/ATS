# Track E Phase 1 — U-09 rehearsal + verification summary (B2 recovery)

**Prompt:** JI-PROMPT-2026-12-08-02 §6 Phase 1 (P2 + S-3 controller + U-09 rehearsal).
**Workstream:** B2 recovery of workstream B (killed by VM-restart drain mid-run).
**Repo:** `~/workspace/jobindex-q22/repo-ji02-storage` @ `1e31084` (unchanged by B2; no repo edits).
**Environment:** disposable PG16 harness `harness/pg16-fresh`, 127.0.0.1:**55442** (deviation §1);
PG17 harness `harness/pg17-fresh`, 127.0.0.1:55437. No hosted access.
**Status words:** pass / fail / partial / estimated / not measured / blocked.
**Evidence:** `runA2_results.json`, `runB_results.json`, logs in this directory (SHA-256 §9).

## 1. Recovery state and deviations

| Item | Result | Label |
|---|---|---|
| Workstream B Run A numeric results | Lost (shared `u09_results.json` overwritten by stage-B fresh dict). Recovered by rerun A2 on a fresh clone of `jobindex_retention_phase1_p0backup`; cross-checked against surviving `u09m` DB (post-VF 253,967,383 B vs A2 post-VF 253,959,191 B, Δ 8,192 B = 1 page) | pass (recovered) |
| Persistence fix | `u09_rehearsal.py` rewritten: each run writes only its own JSON (`runA2_results.json` / `runB_results.json`), dumped after every step; no cross-invocation merge. Original preserved as `u09_rehearsal_orig.py.bak` | pass |
| Generator 3600 s cap | Removed: generator launched as background subprocess, polled every 30 s, 14,400 s safety deadline. Regeneration completed in 240.0 s (interrupted run: 100k/125k jobs at 3,577 s under heavy sibling load — load difference, see §5 note) | pass |
| PG binaries after VM restart | Absent (`/usr/lib/postgresql/` gone). PG16 reinstalled: **16.16**-0ubuntu0.24.04.1 (Phase 0 measured on 16.15; same-major binary-compatible, data dirs opened cleanly after crash recovery). PG17 reinstalled via PGDG: **17.12**-1.pgdg24.04+1 (same as S9). PGDG fetch used an isolated apt lists dir (`/tmp/apt-lists`) because a sibling `apt-get update` held the main lists lock; sibling process untouched | pass with deviation (16.16 vs 16.15) |
| PG16 port | 55436 occupied post-restart by sibling cluster `pg16-data` (started 21:54 UTC). Fail-closed identity check caught the foreign cluster (password prompt; our `pg_ctl` bind failure logged, data intact). Harness started on **55442**; scripts patched; `data_directory` guard unchanged and remains the primary identity anchor. Sibling clusters (55436/55438/55441) untouched | pass with deviation |
| `verify_phase1.sh` latent bugs (script had never run) | (1) guard combined DO block + `CREATE DATABASE` in one `-c` string → "cannot run inside a transaction block"; split into two `-c` calls. (2) `search_limiter` created only inside the `search_reader` IF block; split per-role. Both fixed in place, identity semantics preserved | pass (fixed) |
| Pre-drop Run B DB state | `jobindex_benchmark_disposable`: 0 jobs / 0 occurrences @ `0024_s7_coverage` (interrupted generator transaction rolled back; 389 MB dead space) → dropped + recreated guarded | pass |
| `p0backup` integrity | 125,000 jobs / 199,991 occurrences / 19,792 eligible / 265,583,639 B — exactly Phase 0 VACUUM-FULL-maintained size | pass |

## 2. Reclaim decomposition (measured)

Sizes are `pg_database_size` / `pg_total_relation_size('job_occurrence')` bytes. Eligible P2 set in
both runs: **19,792** rows (non-live occurrences of closed jobs). Pruned: **19,792 / 19,792**,
0 skipped-locked, 0 skipped-reopened, 0 lock timeouts, scan complete, no reschedule — **pass** both runs.

### Run A2 — maintained clone (`u09m2` ← `p0backup`, VACUUM-FULL-maintained basis)

| Point | DB bytes | DB MiB | occ_total B | occ_heap B | occ_indexes B | occ rows |
|---|---|---|---|---|---|---|
| pre | 265,583,639 | 253.28 | 130,228,224 | 74,391,552 | 55,828,480 | 199,991 |
| post-DELETE | 265,583,639 | 253.28 | 130,228,224 | 74,391,552 | 55,828,480 | 180,199 |
| post-VACUUM | 265,640,983 | 253.33 | 130,277,376 | 74,391,552 | 55,828,480 | 180,199 |
| post-VACUUM FULL | 253,959,191 | 242.19 | 118,595,584 | 67,043,328 | 51,544,064 | 180,199 |

| Step | Δ DB B (MiB) | Δ occ_total B (MiB) | Δ occ_heap | Δ occ_indexes | Label |
|---|---|---|---|---|---|
| DELETE | 0 (0.000) | 0 (0.000) | 0 | 0 | pass (measured: 0 B returned) |
| VACUUM (ANALYZE), 2.932 s | +57,344 (+0.055) | +49,152 (+0.047) | 0 | 0 | pass (no shrink; catalog/stats growth) |
| VACUUM FULL, 4.891 s | −11,681,792 (−11.141) | −11,681,792 (−11.141) | −7,348,224 | −4,284,416 | pass |
| **Total pre→final** | **−11,624,448 (−11.086)** | −11,632,640 (−11.094) | −7,348,224 | −4,284,416 | pass |

Realized VF reclaim: **590.2 B/row** (heap 371.3 + indexes 216.5). `est_bytes_reclaimed`
(19,792 × 771 = 15,259,632 B, estimated) overstates maintained-basis realized reclaim by 1.31×
(realized/estimated = 0.766) — **estimated** constant, see §6.

### Run B — as-generated regeneration (`jobindex_benchmark_disposable`, seed 20261128, @0024)

Post-generation counts 125,000 / 199,991 / 14,977 clusters / 157 sources — identical to Phase 0/D2: **pass**.

| Point | DB bytes | DB MiB | occ_total B | occ_heap B | occ_indexes B | job_indexes B | occ rows | n_dead |
|---|---|---|---|---|---|---|---|---|
| pre | 456,055,831 | 434.93 | 154,042,368 | 74,563,584 | 79,429,632 | 151,994,368 | 199,991 | 0 |
| post-DELETE | 455,580,695 | 434.48 | 154,050,560 | 74,563,584 | 79,429,632 | 151,994,368 | 180,199 | 7,061 |
| post-VACUUM | 455,875,607 | 434.76 | 154,050,560 | 74,563,584 | 79,429,632 | 152,289,280 | 180,199 | 0 |
| post-VACUUM FULL | 421,215,255 | 401.70 | 118,603,776 | 67,051,520 | 51,544,064 | 153,075,712 | 180,199 | 0 |
| post-REINDEX | 338,517,015 | 322.83 | 118,603,776 | 67,051,520 | 51,544,064 | 70,598,656 | 180,199 | 0 |

| Step | Δ DB B (MiB) | Δ occ_total B (MiB) | Δ occ_heap | Δ occ_indexes | Δ job_indexes | Label |
|---|---|---|---|---|---|---|
| DELETE | −475,136 (−0.453) | +8,192 (+0.008) | 0 | 0 | 0 | pass (occurrence returns 0 B; DB-level −0.45 MiB is non-occurrence page release) |
| VACUUM (ANALYZE), 10.092 s | +294,912 (+0.281) | 0 (0.000) | 0 | 0 | +294,912 | pass (dead tuples 7,061→0, no file shrink) |
| VACUUM FULL, 5.463 s | −34,660,352 (−33.055) | −35,446,784 (−33.805) | −7,512,064 | −27,885,568 | +786,432 | pass (job-index growth during window is background catalog activity, not occurrence reclaim) |
| REINDEX DATABASE, 11.736 s | −82,698,240 (−78.867) | 0 | 0 | 0 | −82,477,056 | pass (all reclaim is job-index bloat; occurrence already VF-rebuilt) |
| **Total pre→final** | **−117,538,816 (−112.094)** | −35,438,592 (−33.797) | −7,512,064 | −27,885,568 | −81,395,712 | pass |

Realized VF reclaim (as-generated basis): **1,791.0 B/row** occ_total (heap 379.6 + indexes 1,408.9).
The index component is mostly as-generated index-bloat removal, not per-row cost — do not use as a
marginal row cost (**partial** for capacity inference; maintained-basis 590.2 B/row is the cleaner
per-row figure, heap components agree: 371 vs 380 B/row).

**Decomposition verdict (both runs):** DELETE returns 0 B from `job_occurrence`; plain VACUUM returns
0 B (reclaims dead tuples for reuse only); VACUUM FULL is the sole occurrence-space return step.
Matches D2's "0 B to OS until VACUUM FULL" — **pass**.

## 3. Per-batch timing (measured, budget 600 s, default controller)

| Metric | Run A2 (maintained) | Run B (as-generated) |
|---|---|---|
| Batches | 31 | 31 |
| Wall (incl. pauses) | 16.131 s | 24.741 s |
| Σ batch durations / Σ pauses | 12,726 ms / 3,300 ms | 21,361 ms / 3,300 ms |
| Duration min / median / mean / max | 193 / 428 / 410.5 / 654 ms | 285 / 540 / 689.1 / 1,580 ms |
| ms/row median (per-batch) | 0.6524 | 1.1176 |
| EWMA ms/row final (α=0.3) | 0.5073 | 0.8522 |
| Size-1000 batches: n / median / min / max | 15 / 475 / 390 / 654 ms | 15 / 839 / 465 / 1,580 ms |
| Lock waits (max backends / max ms) | 0 / 0 | 0 / 0 |
| Timeouts / shrinks | 0 / 0 | 0 / 0 |
| Final controller state | size 1000, pause 100 ms, EWMA 0.5073 | size 1000, pause 100 ms, EWMA 0.8522 |

Batch-size trajectory (identical both runs, deterministic growth path):
`50,50,75,75,113,113,170,170,255,255,383,383,575,575,863,863,1000×15` — ceiling reached at batch 17.
Ramp (16 batches <1000): 4,968 rows in 7,064 ms (A2) / 9,340 ms (B) incl. pauses.
EWMA trajectory A2: 9.742 → 0.507 (monotone decay after batch 1); B: 17.365 → 0.852 (late rise to
1.362 at batch 27 under as-generated index maintenance, then decay). Full per-batch arrays in JSONs.

Median duration by batch size (ms / ms-per-row): A2 — 50: 384/7.68, 255: 231/0.91, 575: 409/0.71,
863: 549.5/0.64, 1000: 475/0.475. B — 50: 654.5/13.09, 255: 312.5/1.23, 575: 473/0.82,
863: 495.5/0.57, 1000: 839/0.839. Fixed per-batch overhead (≈200–650 ms: window select + locks +
deletable recheck + commit with deferred triggers) dominates small batches; per-row cost falls
~16× from size 50 to size 1000 (A2). Label: **pass** (measured).

20 s invocation projection (replay of measured durations+pauses with the stop rule; **estimated**):
A2 cold controller completes all 19,792 rows in one 20 s invocation (16.0 s); B completes 14,968
rows (26 batches) then correctly reschedules. Steady-state at size 1000: ≈34,800 rows/20 s (A2
rate) / ≈21,300 rows/20 s (B rate), estimated.

## 4. Invariant sweeps (measured, complete-set)

Both runs, pre / post-DELETE / post-VACUUM FULL (B also post-REINDEX) — identical:

| Invariant | pre | post-DELETE | post-VF | post-REINDEX (B) |
|---|---|---|---|---|
| visible_core / open_canonical | 69,822 / 69,822 | 69,822 / 69,822 | 69,822 / 69,822 | 69,822 / 69,822 |
| closure_candidates | 0 | 0 | 0 | 0 |
| clusters_without_canonical | 0 | 0 | 0 | 0 |
| multi_canonical_clusters | 0 | 0 | 0 | 0 |
| orphan_occurrences | 0 | 0 | 0 | 0 |
| dangling_merged_into | 0 | 0 | 0 | 0 |
| closed_with_live_occurrence | 0 | 0 | 0 | 0 |
| eligible_p2_remaining | 19,792 | 0 | 0 | 0 |

P2 changed no job/cluster/canonical state; eligible set fully drained. **Pass.**
Status mix (both runs, pre): open-canonical 69,822; open-noncanonical 17,484; stale-canonical
20,193; stale-noncanonical 5,048; closed-canonical 10,017; closed-noncanonical 2,436 — identical
to Phase 0/D2. **Pass.**

## 5. Comparisons

**D2 (19,792 rows; 525 ms unbatched; −33.98 MiB after VACUUM FULL):**

| Quantity | D2 | B2 measured | Verdict |
|---|---|---|---|
| P2 eligible rows | 19,792 | 19,792 (both runs) | pass (same set reproduced) |
| VF reclaim, as-generated | −33.98 MiB | occ_total −33.805 MiB; DB −33.055 MiB (Run B) | pass (within 0.5% on occurrence basis; DB basis differs by concurrent job-index growth +0.75 MiB) |
| DELETE space return | 0 B | 0 B occurrence (both runs) | pass |
| Unbatched delete time | 525 ms | not re-measured (B2 ran batched only): batched Σ durations 12.7 s (A2) / 21.4 s (B), wall 16.1 / 24.7 s | partial — batched wall is ~31–47× the D2 unbatched figure, but the operations differ: 31 transactions each paying window-select + row locks + eligibility recheck + commit-time deferred-trigger firing, vs one statement. Per-transaction lock footprint is bounded (max batch 0.65 s / 1.58 s, ≤1,000 occurrence rows + parents) instead of 19,792 rows in one transaction. D2's batched timing (previously not measured) is now measured: median batch 428 ms (maintained) / 540 ms (as-generated) |

Load caveat (**partial** for cross-run timing): B2 timings were measured under low sibling load
(generator 240 s vs 3,577 s in the interrupted run; original Run A prune took 231 s vs A2's 16.1 s).
Absolute durations are low-load measurements; controller *behavior* (growth path, no shrink, ceiling
binding) is load-robust, but hosted/contended durations remain **not measured**.

**Phase 0 (435.15 MiB as-generated; REINDEX 334.32 MiB; VF-maintained 253.28 MiB):**

| Quantity | Phase 0 | B2 Run B | Verdict |
|---|---|---|---|
| As-generated DB | 456,293,399 B (435.15 MiB) | 456,055,831 B (434.93 MiB), Δ −237,568 B | pass (counts identical; 0.05% size variance) |
| REINDEX-maintained DB | 350,559,255 B (334.32 MiB) @199,991 occ | 338,517,015 B (322.83 MiB) @180,199 occ | pass (Δ −12,042,240 B ≈ 19,792 pruned rows × ~608 B maintained density) |
| VF-maintained DB | 265,583,639 B (253.28 MiB) | A2 pre 265,583,639 B (clone-exact) | pass |
| 400 MiB budget, as-generated 125K | fail (435.15) | fail (434.93) | fail stands |
| 400 MiB budget, REINDEX-maintained 125K post-P2 | — | 322.83 MiB ≤ 340 usable | pass on maintained basis (post-prune corpus) |

## 6. Controller calibration recommendation

Design constants (SAFEGUARDS §5.3, all **estimated** gates): init 50, bounds [25, 1000],
target 2,000 ms, pause init 250 ms [100, 30,000], α=0.3. Init 50 was sized from the P1 eviction
rate (≈170 ms/row unbatched ⇒ 50 rows ≈ 8.5 s).

Measured P2 reality: per-row cost at size 1000 is 0.475 ms/row (A2) / 0.839 ms/row (B) — ~200–360×
cheaper than the P1 rate the init was sized for. Consequences, both runs:

- Target 2,000 ms never binds: max batch 654 ms (A2) / 1,580 ms (B), both below even the grow
  threshold (1,000 ms) at ceiling size; predicted next-batch at ceiling = 507 ms / 852 ms.
- **MAX 1000 is the binding constraint**, reached deterministically at batch 17; the controller
  would grow further if allowed. No shrink, timeout, or lock-wait event occurred (lock signal
  **not measured** under contention — zero other lock-waiting backends in both runs).
- Ramp cost is small: 16 batches / 4,968 rows / ~7–9 s incl. pauses to reach steady state.

Recommendation (**estimated** until Phase 3/4 contended measurements):

1. Keep shared constants unchanged for now — P1 eviction (170 ms/row class) still needs the
   conservative init; Phase 1 evidence does not justify changing P1-facing bounds. **Pass** as
   calibration input, not as a constants change.
2. For P2-only invocations, the ceiling — not the target — limits throughput: at measured rates a
   20 s invocation drains ~21k–35k P2 rows (estimated). If P2 backlog drain speed matters, raise
   MAX for P2 runs (e.g. 2,000–4,000, predicted 1.0–3.4 s/batch at B rate — still inside target
   headroom) or seed the controller at 500+ for P2. Either change needs its own measured
   contended run before adoption; do not adopt from low-load data alone.
3. `EST_OCC_BYTES = 771` (estimated): realized VF reclaim was 590 B/row maintained / 1,791 B/row
   as-generated (bloat-inflated). Keep 771 as the planning estimate (it sits between the two
   realized bases and matches the D2 marginal), but label realized reclaim by basis in Phase 2+
   telemetry; a single constant cannot represent both bases.
4. Lock-contention branches (shrink on lock_wait > 500 ms, timeout handling) remain
   **not measured** by rehearsal — covered by unit tests T-S3-01…08 (verification §7), contended
   integration evidence still owed in Phase 4.

## 7. Verification results

| Check | Result | Label |
|---|---|---|
| PG16 `test_retention_p2.py` + `test_invariants.py` + `test_search.py` (fresh DB @0024, S1-mirrored roles) | **102 passed**, 1 warning (SQLAlchemy deprecation in test_search), 26.31 s, exit 0 (`verify_pg16.log`) | pass |
| PG17 `test_retention_p2.py` (fresh DB @0024 on 55437, harness idle — 0 client backends before start; Track D not using it) | **11 passed**, 8.74 s, exit 0 (`verify_pg17.log`) | pass |
| DB test collection re-measured | **258 collected**, 0 errors (`collect_db_phase1.log`) = 247 (S1 guard at pin) + 11 Phase 1 retention tests. S1 guard operator patch 247→258 owed at Phase 5 (workflow file, Uzair manual push) | pass (guard patch pending, by design) |
| Ruff 0.17.6 (`retention.py`, `test_retention_p2.py`, `test_dsn_guard.py`) | All checks passed | pass |
| Mypy 2.4.1 (`src/jobindex/db/retention.py`) | Success, no issues | pass |
| Full DB suite (258) execution | Targeted files only, per Phase 1 scope; full-suite run waits for Phase 5 S1 dispatch | not measured (by design) |
| Hosted anything | Untouched (hosted stays 0021 / 152 jobs / extraction off) | pass |

## 8. Database states left behind

Both harnesses **stopped** (`pg_isready` no response on 55442/55437; sibling clusters
55436/55438/55441 still listening, untouched). Databases retained on the stopped clusters:

PG16 (`harness/pg16-fresh`, port 55442 when started):

| Database | Bytes | State |
|---|---|---|
| `jobindex_benchmark_disposable` | 338,517,015 | Run B final: post-REINDEX, 180,199 occ, eligible 0 |
| `jobindex_retention_phase1_u09m2` | 253,959,191 | Run A2 final: post-VF, eligible 0 |
| `jobindex_retention_phase1_u09m` | 253,967,383 | Original Run A final (preserved, untouched by B2) |
| `jobindex_retention_phase1_p0backup` | 265,583,639 | Phase 0 maintained state (preserved) |
| `jobindex_retention_phase1_verify` | 10,173,463 | PG16 verify DB @0024 (test residue) |
| `jobindex_benchmark_disposable_smoke`, `jobindex_retention_gate0_rm19`, `jobindex_retention_phase1_tests`, `jobindex_ji03_ingestion_test`, `wave1a_mig_test` | 36,938,255 / 9,150,991 / 9,986,575 / 10,494,479 / 8,888,847 | Pre-existing / sibling DBs, untouched |

PG17 (`harness/pg17-fresh`, port 55437 when started): `jobindex_retention_phase1_verify17`
9,950,899 B (verify residue), `jobindex_retention_phase0_pg17` 9,429,519 B (pre-existing, untouched).

Protected set: `q26_deployment_125k` / `trackd2_*` never targeted (absent from these clusters);
every DROP/CREATE/VACUUM FULL/REINDEX ran under the fail-closed identity guard
(`current_database` + port + `data_directory` + server_version major). **Pass.**

## 9. Evidence inventory (SHA-256)

Computed at summary close; see report accompanying this file for the summary's own hash.

- `runA2_results.json` — Run A2 full telemetry + decomposition
- `runB_results.json` — Run B full telemetry + decomposition + setup record
- `u09_runA2.log`, `u09_runB3.log`, `gen_125k_phase1_b3.log`, `dist_125k_phase1_b3.json`, `alembic_125k_phase1_b3.log`
- `verify_pg16.log`, `verify_pg17.log`, `alembic_verify_pg16.log`, `alembic_verify_pg17.log`
- `collect_db_phase1.log`, `ruff_phase1.log`, `mypy_phase1.log`
- `u09_rehearsal.py` (B2 recovery edition), `u09_rehearsal_orig.py.bak` (interrupted original),
  `verify_phase1.sh` (B2-fixed)
- Pre-recovery artifacts preserved: `u09_results.json`, `u09_runA.log`, `u09_runB.log`,
  `u09_runB2.log`, `gen_125k_phase1.log`, `dist_125k_phase1.json`, `alembic_125k_phase1.log`

## 10. Phase 1 gate verdicts

| Gate item | Verdict |
|---|---|
| P2 prunes exactly the eligible set, invariants intact (both bases) | **pass** |
| Reclaim decomposition DELETE vs VACUUM vs VACUUM FULL (+REINDEX) | **pass** (DELETE 0 B, VACUUM 0 B, VF sole return) |
| Batched timing (D2 gap closed) | **pass** (low-load label §5) |
| Controller behavior vs design constants | **pass** as calibration evidence; constants change **not measured** under contention |
| D2 / Phase 0 numeric reproduction | **pass** |
| PG16 targeted verification (retention+invariants+search) | **pass** (102/102) |
| PG17 retention bonus | **pass** (11/11) |
| Collection re-measured + Ruff/Mypy | **pass** (258; clean) |
| Contended lock behavior, hosted rates, full-suite S1 | **not measured** (Phase 4/5 by design) |

Phase 1 (P2 + U-09) verification is complete; E push #2 may proceed via the Track A queue
(collection 247→258 guard operator patch required at Phase 5).
