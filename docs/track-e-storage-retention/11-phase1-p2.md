# Phase 1 — P2 implementation + U-09 rehearsal (JI-PROMPT-2026-12-08-02 §6 Phase 1)

**Coordinator:** Track E Phase 1. **Pin:** `e17b5633cc5d720f7e91a4737274c40c62271520`. **Branch:** local `ji-2026-12-08-02-storage-retention` (worktree `repo-ji02-storage`); remote preservation branch `ji-2026-12-08-02-storage-retention-e1`, push #1 base **`cad1a35d`** — push #2 snapshots onto that branch via Track A's serialized queue.
**Environment:** disposable PG16 harness (`harness/pg16-fresh`; PG 16.16 after post-restart reinstall, Phase 0 used 16.15) + PG17.12 harness. No hosted access. Status words: pass / fail / partial / estimated / not measured / blocked.
**Mandatory skills:** @ponytail, @karpathy-guidelines, @supabase, @supabase_postgres_best_practices read and followed (all available).

## 1. Phase 1 verdicts

| Gate item | Verdict |
|---|---|
| S-3 adaptive batch controller (shared module) | **pass** |
| P2 closed-job non-live occurrence pruning, invariants preserved | **pass** |
| T-S3-01…08 tests (real-commit fixtures) | **pass** |
| U-09 rehearsal: reclaim decomposition + per-batch timing | **pass** |
| Verification (affected suites, collection, Ruff/Mypy) | **pass** |
| Phase 1 gate | **pass** — push #2 may proceed via queue |

## 2. Implementation (schema-free; commits `2ba189e`, `d427f7d`, `1e31084`, `56ea0e3`)

`src/jobindex/db/retention.py` (497 lines):

- `BatchController`: init 50, bounds [25, 1000], target 2,000 ms, pause 250 ms bounds [100, 30000], EWMA α=0.3; shrink-fast (timeout / duration >1.5×target / lock_wait >500 ms → halve, pause ×2), grow-slow (×1.5 after 2 consecutive clean batches). Constants are **estimated** calibration gates, commented in code.
- `prune_closed_job_occurrences`: keyset batches over `(last_seen_at, id)`; occurrence selection `FOR UPDATE SKIP LOCKED`, parent job rows locked `FOR UPDATE` by id; DELETE rechecks `status='closed'` AND `NOT is_live` (reopen-race safe); cursor advances only after commit (crash ⇒ batch+cursor roll back together; resume re-derives from remaining eligible rows — exactly-once via eligibility); duration measured **including COMMIT** (deferred triggers); budget stop rule `elapsed + ewma×batch_size > budget`; per-batch telemetry in the returned report (Phase 1 is schema-free — `retention_state`/`retention_batch_log` persistence lands with 0025 in Phase 2).
- `invariant_sweep`: visible_core, open_canonical, closure_candidates, clusters_without_canonical, multi_canonical, orphan_occurrences, dangling_merged_into, closed_with_live, eligible_remaining.

**Deviation requiring Phase 2 ratification:** `change_event.occurrence_id` is unlinked (set NULL) for the deletable set before DELETE — FK RESTRICT makes bare occurrence deletes fail on real data (D2's synthetic seed had no occurrence-linked events). Job-level audit is preserved; occurrence-level linkage for pruned rows is thinned. Telemetry records `change_events_unlinked`. Other deviations (EWMA skipped on zero-row timeout batches; `lock_wait_ms` approximated from Lock-waiting backend count, labelled estimated; lock order occurrence-then-job with `deadlock_timeout > lock_timeout` mitigation, T-S3-07 measured zero deadlocks; stop rule without §5.2 finalize reserve) are recorded in checkpoint §41 / workstream A report.

## 3. Tests

| Suite | Result | Label |
|---|---|---|
| Offline controller tests (T-S3-02) | 15/15 | pass |
| DB retention tests (T-S3-01, 03–08 + core P2) | 11/11 (run twice in A; again in B2 verification) | pass |
| PG16 verification (retention + invariants + search) | 102 passed | pass |
| PG17 retention tests | 11 passed | pass |
| DB collection | 247 → **258** (+11) | measured |
| Ruff / Mypy strict on new files | clean | pass |

T-S3 outcomes: adaptation shrinks under held locks and recovers; bounds never violated; resume prunes exactly the eligible set with zero partial deletes on mid-batch rollback; reopened job survives (`skipped_reopened ≥ 1`); timeout rolls back, halves 50→25, doubles pause, later prunes; budget stop rule holds; deadlocks unchanged under concurrent writer; per-batch sweep zero canonical/orphan/dangling violations with visible_core and closure_candidates unchanged. Core P2: only closed-job non-live occurrences pruned; stale/open non-live and live rows kept.

**Guard note:** measured collection is now **258**; the S1 `EXPECTED_DB_TEST_COUNT` operator patch 247→258 is owed at Phase 5 (cumulative operator patch per push cycle). Workflow files were not edited.

## 4. U-09 rehearsal (disposable PG16, 125K, seed 20261128)

Evidence: `evidence/storage-retention-2026-12-08/phase1/` (`phase1_summary.md` SHA `c08f9af4…`, `runA2_results.json` `7f6e71b7…`, `runB_results.json` `72bf717f…`).

Both runs pruned **19,792/19,792** eligible, 0 skipped, 0 timeouts; invariant sweeps identical pre/post (eligible 19,792→0; visible_core 69,822; all canonical/orphan counts 0). Label: **pass**.

### 4.1 Reclaim decomposition

| Step | Maintained clone (A2) | As-generated (B) | Label |
|---|---|---|---|
| DELETE | 0 B returned | 0 B returned | pass (measured) |
| VACUUM (ANALYZE) | 0 B (dead tuples 7,061→0) | 0 B | pass (measured) |
| VACUUM FULL `job_occurrence` | −11,681,792 B (−11.141 MiB; 590.2 B/row) | −35,446,784 B (−33.805 MiB; 1,791 B/row incl. index-bloat removal); DB −33.055 MiB | pass (measured) |
| REINDEX DATABASE (B) | — | −82,698,240 B (job-index bloat) | pass (measured) |

D2 comparison: eligible set reproduced exactly (19,792); VACUUM FULL −33.805 MiB vs D2 −33.98 MiB (0.5% — **pass**). Phase 0 comparison: as-generated 434.93 vs 435.15 MiB (**pass**); post-REINDEX 322.83 MiB @180,199 occurrences vs Phase 0 334.32 MiB @199,991 (**pass**, delta = pruned footprint). 125K as-generated still **fail**s the 400 MiB budget — P2 alone is insufficient, as D2 found.

### 4.2 Per-batch timing (closes D2's not-measured batched timing)

| Run | Batches | Wall | Duration min/median/max | EWMA final |
|---|---|---|---|---|
| A2 maintained | 31 | 16.131 s | 193 / 428 / 654 ms | 0.5073 ms/row |
| B as-generated | 31 | 24.741 s | 285 / 540 / 1,580 ms | 0.8522 ms/row |

Identical growth trajectory 50→1000 (ceiling at batch 17), zero lock waits/shrinks. Batched wall is ~31–47× D2's 525 ms unbatched delete, with a bounded per-transaction footprint — labelled **partial** for cross-run comparison (operations differ; low-load VM). **Calibration:** the 2,000 ms target never binds at P2 row cost (0.475–0.839 ms/row, ~200–360× cheaper than the ~170 ms/row P1 rate init-50 was sized for); **MAX 1000 is the binding constraint**. Recommendation: keep the shared constants (P1 needs the conservative init); a P2-only MAX raise needs contended measurement first. `EST_OCC_BYTES=771` sits between realized bases (590 maintained / 1,791 as-generated) — kept as an estimate, labelled by basis.

### 4.3 Recovery record

The first rehearsal attempt was killed by a VM restart drain: Run A's numeric JSON was overwritten by a script merge defect (logs + clone DB survived; Phase 0 state preserved in `jobindex_retention_phase1_p0backup`), Run B's generator hit a 3600 s script cap at ~100k jobs. B2 recovered from recorded state: reran A from the p0backup clone with per-run JSON persistence, regenerated B without the cap (240 s at low load), reinstalled PG 16.16/17.12, and ran the PG16 harness on port 55442 after the fail-closed identity guard caught sibling occupancy of 55436. Two latent `verify_phase1.sh` bugs fixed. Label: **pass** (recovery), timings **partial** for cross-run comparison.

## 5. Capacity wording (D-2, U-2 closed)

Uzair accepted D-2 Option A ceilings **7,900 / 8,400 / 7,300 / 11,200**, ≤200 B/job + ≤8 MiB fixed. **Track C's corpus-shrink model governs for band purposes**; E's reserve/marginal displacement estimator (7,322–8,542) is disclosed-biased and **superseded for band purposes** (retained only as a labelled Phase 0 measurement). The interim reserve (174–182 B/job + 3–6 MiB, estimated) stands until C's M18 realized measurement; trigger finalization still waits for M18 + Track B Gate 2B. Phase 1 is displacement-independent and unaffected.

## 6. Resume checkpoint

- **Branch / HEAD:** local `ji-2026-12-08-02-storage-retention` @ **`56ea0e3`** (worktree `~/workspace/jobindex-q22/repo-ji02-storage`).
- **Remote preservation:** branch `ji-2026-12-08-02-storage-retention-e1`; push #1 landed **`cad1a35d`** (Phase 0 snapshot). Push #2 base = `cad1a35d`; last verified shared remote baseline pin `e17b5633…` (S1 run 47900828363).
- **Manifest vs `547c495`** (5 files, +1566/−1): `IMPLEMENTATION_CHECKPOINT.md` (+65, §41), `src/jobindex/db/README.md` (+4/−1 tree), `src/jobindex/db/retention.py` (+497), `tests/db/test_retention_p2.py` (+832), `tests/test_retention_controller.py` (+169). Commits: `2ba189e` implementation, `d427f7d` tests, `1e31084` README, `56ea0e3` checkpoint §41.
- **Completed tasks:** Gate 0 closeout + pin (file 09), Phase 0 anatomy (file 10, §40), Phase 1 S-3 controller + P2 + T-S3-01…08 + U-09 rehearsal + verification (§41, this file).
- **Test results:** §3 above; collection **258** measured.
- **Migration dependencies:** 0025 reserved to Track E (Phase 2), `down_revision = "0024_s7_coverage"`, explicit-revision verification; 0025 carries `storage_budget_state`, `storage_admission_reservation`, `job_tombstone`, `retention_state`, `retention_batch_log` + 3 `fetch_run` counters (design §9 checklist). Ingestion order -02 → -01 → -05 → -03.
- **Remaining tasks:** Phase 2 (0025 + P1 eviction + tombstone lookup + W1–W17 rerun gating U-10b + `job_first_seen_guard` re-test + S-2 cap re-derivation); Phase 3 (Gates A–B, S-1 accounting, S-2 pressure, S-4 reconsideration; Gate C after Track B disposition); Phase 4 verification (41 named tests complete, T-S1-10+T-S3-07 combined deadlock test); Phase 5 preservation push via queue + guard operator patch 247→258 (cumulative). Hosted adoption remains a separate prompt.
- **Unresolved defects / flags:** `change_event` unlink deviation needs explicit Phase 2 ratification; lock-order inversion vs design §2.1 to re-confirm when P1 joins (T-S3-07 zero deadlocks measured); stop-rule finalize reserve (§5.2) reconciles at Phase 2 queue integration; U-6 horizon pressure not triggered (λ not measured; S-2 bands surface it in Phase 3).
- **Required approvals:** Phase 5 push via Track A queue (push #2 now, Phase 5 later); S1 guard operator patch (Uzair's manual workflow push route); Phase 2 starts on brief extension of the approved -02 scope; hosted adoption separate.
- **Exact resume instructions:** work in `repo-ji02-storage` on branch `ji-2026-12-08-02-storage-retention` @ `56ea0e3`; start PG16 harness from `harness/pg16-fresh` (check port occupancy first — 55436 may be sibling-held; identity-guard `data_directory` before any write; socket dir `/tmp/tracke-pg16-run`); PG17 `harness/pg17-fresh` on 55437; evidence in `evidence/storage-retention-2026-12-08/phase1/`; run tests with `PYTHONPATH=$PWD/src:$PWD`, proxies unset, venv `~/workspace/jobindex-q22/venv/bin/python`; Phase 2 authoring follows safeguards design §9 with explicit-revision upgrade/downgrade/re-upgrade on PG16+PG17.

Skipped/not checked: hosted anything (prohibited); production λ/L and contended-load batch timing (**not measured** — rehearsal was low-load); P2-only MAX-1000 raise (needs contended measurement). Risk: `EST_OCC_BYTES` and controller constants are calibrated on synthetic low-load data; Phase 2 re-derivation gates remain binding.
