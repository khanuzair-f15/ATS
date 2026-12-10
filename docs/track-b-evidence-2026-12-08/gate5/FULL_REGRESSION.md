# Workstream F — Full Regression on Unified Candidate (2026-12-10)

Candidate under test: `d7960d77408fc84bdab7a6fdbfd4156917c2aea4` (B68).
Final candidate after Workstream F repairs: B72 `513862e` (+ this
evidence commit). All counts below are measured on the final
candidate unless labelled as an earlier diagnostic run.

Environment: disposable PG16.16 (port 55504) + PG17.12 (port 55505),
fresh databases, B chain to `0035_reconcile_sweep`, S1-mirrored
least-privilege grants, non-superuser `jobindex` app role
(CREATEROLE+ADMIN mirrors CI operator capability). Host load
throughout: loadavg 4.7–7.5 on 1.5 CPUs (sibling agents); timing
failures were re-run solo and classified with evidence, never
dismissed on retry-pass alone. Hosted NOT measured.

## Collection (measured directly, never summed)

- Total: **1,854** tests (`pytest tests --collect-only`)
- Offline (`-m "not db"`): 1,434
- DB-marked (`tests/db`): 420

## Results on final candidate

| Suite | Result |
|---|---|
| Offline (1,434) | **1,434 passed, 0 failed** (158 s) |
| DB PG16 (420) | 418 passed, 2 timing failures (both pass solo; see dispositions) |
| DB PG17 (420) | 418 passed, 2 timing failures (both pass solo) |
| Ruff (`src tests`) | clean |
| Mypy strict (`src`, 65 files) | clean |
| Secret scan (629 tracked files, 6 pattern classes) | clean — 10 candidate hits, all test-fixture literals (localhost disposable DSNs, URL-security fixture, cursor test secret) |
| Migration cycle | fresh install → 0035, downgrade → 0024, re-upgrade → 0035 PASS PG16+PG17 (0025 is Track E's, absent from B chain by design) |
| Schema parity | `test_schema_parity` 16/16; `test_index_parity_db` 3/3 both engines. `alembic check` is not applicable by design (raw-DDL migrations + E-owned tables in ORM metadata); parity is enforced by the dedicated tests |

Per-file DB counts (total / PG16 fails / PG17 fails; all fails are
the timing dispositions below): api_routes 11/0/0,
benchmark_generator 4/0/0, cloud_queue 18/0/0,
correctness_sweep 8/0/0, coverage_sync 17/0/0,
dedup_adversarial 17/0/0, dedup_conflict_free 5/0/0,
dedup_convergence 7/0/0, dedup_opa 14/0/0, diagnostics 6/0/0,
enrichment 11/0/0, greenhouse_ingestion 18/0/0, greenhouse_once
4/0/0, greenhouse_scale 1/0/0, greenhouse_sources 1/0/0,
index_parity 3/0/0, ingestion_generic 13/0/0, invariants 54/0/0,
migration_b63 3/0/0, monitoring 7/0/0, partition_reserve 5/1/0,
partitioned_dedup 5/0/1, perf_deadline 8/0/0, platform_seed 4/0/0,
publication_recording 7/0/0, rate_limiter 4/0/0, ratelimit
20/1/1, ratelimit_gate5 6/0/0, ratelimit_pollcap 5/0/0,
ratelimit_walopt 10/0/0, reconcile_sweep 4/0/0,
scheduler_fencing 7/0/0, search 37/0/0, staged 8/0/0,
staging_bound 8/0/0, storage_aware 25/0/0, storage_coord 8/0/0,
storage_lifecycle 4/0/0, strategy_worker 23/0/0.

## Defects found and repaired (all re-verified)

- **PERF-2026-12-10-10 (harness):** `test_perf_deadline` teardown
  predated staged generations and cross-source clusters:
  `ingest_generation.run_id` blocked `fetch_run` deletion, and
  clearing cluster memberships without deleting cross-source
  clusters aborted commits on the deferred canonical trigger (the
  known merged-job cluster constraint). `_cleanup_source` now
  deletes generations/staged rows, captures every touched cluster
  in a CTE, clears all memberships and deletes those clusters in
  the same transaction; covers cross-source occurrences,
  change-events and E reservations. Suite 8/8 both engines.
- **PERF-2026-12-10-11 (product):** staged segment persist never
  revalidated the task-queue claim — a claim steal during listing
  still committed jobs (fence_lost surfaced only at finalize).
  `_lock_generation` now locks running queue rows and fences on
  token mismatch (lock order: generation → task-queue → dedup
  advisory → job). Regression: `test_worker_fence_loss_rolls_back_only_that_task`.
- **PERF-2026-12-10-12 (product):** staged crash outcome was
  PARTIAL for zero-page/zero-found errors; now FAILURE, parity
  with the non-staged path. Regression:
  `test_worker_ingestion_crash_finalizes_failure_and_retries`.
- **PERF-2026-12-10-13 (product, vendored E module):**
  `_set_admission_timeouts` set the SUSET GUC `deadlock_timeout`;
  every admission call crashed for non-superuser app roles
  (hosted-faithful; prior superuser test roles masked it). SET
  removed (lock/statement timeouts are USERSET); deadlock abort
  40P01 classified with admission timeouts (fail-closed deferral).
  E to mirror in `retention.py` at integration. Storage suites
  45/45 PG16 post-fix; storage_aware/coord/lifecycle 37/37 in
  both final full runs.
- **Schema parity drift:** `docs/schema.md` §17–§20 now document
  `ingest_generation`, `ingest_staged_posting`,
  `storage_budget_state`, `storage_admission_reservation` plus
  `job.dedup_prefix`/`dedup_token_count`; `POST_S1_TABLES`
  extended. 16/16.
- **B63 invariants test** updated to head 0035; the B58 guarded FK
  is now proven by an in-test downgrade → E-seed → upgrade
  re-cycle (FK appears only when E's table precedes 0033).
- **Ruff/mypy:** 3 ruff findings and 6 strict-mypy errors fixed
  (greenhouse union-attr narrowing, SalaryPeriod import,
  `_admit` 5-tuple annotation, loop-binding, E501).

## Timing-failure dispositions (original failures preserved)

Full-run failures, each reproduced and solo-re-run:

- PG17 `test_deadline_rejection_consumes_nothing`: wall-clock
  4.73 s vs 2.5 s bound under suite contention; solo PASS.
  Classification: timing.
- PG17 `test_oversized_pool_blocking`: asyncpg commit
  TimeoutError (30 s command_timeout) under load; solo PASS.
  Classification: timing (B42-documented class).
- PG16 `test_restart_no_fresh_burst`: spacing elapsed 0.10 s vs
  ≥0.8 s assertion under contention; solo PASS. Classification:
  timing.
- PG16 `test_partitioned_progresses_25k_new_admission`:
  TimeoutError on 25k bulk commit; solo run 1 FAIL, solo run 2
  PASS (26.7 s) at loadavg 5.8. Classification: timing/contention
  with mechanism identified (bulk-commit command_timeout);
  functional assertions pass on completion. Controlled-load
  re-verification at the integration gate remains required.

Diagnostic runs (not final evidence): PG16 run 1 (91 failures —
missing S1 grants + non-fresh DB residue cascade) and run 2 (36
failures — the PERF-2026-12-10-13 SUSET defect) are preserved in
`wf-evidence/db_pg16.xml` / `db_pg16_r2.xml` (workspace evidence
dir) with root causes above.

## Remaining

- Timing-sensitive suites need controlled-load re-verification at
  the integration gate (host load 4.7–7.5 on 1.5 CPUs throughout).
- S1 guard unchanged (not modified; cumulative collection 420 DB
  tests measured here for the operator patch re-measure).
- Hosted verification outstanding (separately gated).
