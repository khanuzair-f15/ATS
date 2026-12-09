# Track E Phase 3 — Gates A–B (JI-PROMPT-2026-12-08-02 §6 Phase 3)

**Verdict: PASS** (S-2 automation wired via worker maintenance cadence; E4 findings F1–F3 closed in-phase; Gate C implementation sequenced to Phase 4 after joint review PASS WITH CHANGES).
Branch `ji-2026-12-08-02-storage-retention`, HEAD `94a249e`, 8 commits over `652bc22`, manifest 18 files +7,053/−197. Local commits only, no push (push #4 base `33240db2` on `-e1`). Checkpoint §43.
Evidence: `integration/evidence/storage-retention-2026-12-08/phase3/` (calibration). Harnesses: PG16 `pg16-phase3-resume` :55436 (16.16), PG17 `pg17-phase3-resume` :55437 (17.12), both left stopped. No hosted change; hosted stays 0021/152 jobs/extraction off.

## 1. S-1 admission accounting (Gate A) — pass

- `reserve_admission`: probes (no locks) → budget lock (position 1) → reservation insert (position 8); per-posting delta estimate; Gate A ceiling + per-source quota bind admitted bytes; deferred tombstone charges are budget-visible but never block the deferred write. Persist true-up is fenced (claim token, exactly-once); post-commit delta apply is idempotent via `delta_applied_at`; rollback releases. Strategy worker reserves in a savepoint of its execution transaction; real worker reserves in its own transaction after tx(1) commit.
- Fail-closed: stale accounting (>900 s) or counter drift (>1 MiB) defers new postings as `accounting_stale` (reservation still inserted charging deferred bytes); existing-job updates/closures/reopens never gated. Missing budget row / reserve timeout → fail-closed plan, no reservation. Counter corruption self-heals to the ledger sum but admission stays fail-closed for that run.
- Reconciliation (`reconcile_storage_budget`): epoch reset against `pg_database_size`, relation decomposition, drift levels (silent ≤2 MiB, warning 2–8, review >8 MiB or >2%), committed→reconciled absorption, active carry, reservation sweep/prune, tombstone expiry + deferred audit prune + expired closed_evicted prune (F1), pull-forward scheduling when freed>0, artifact on trigger.
- Cache-only admission forbidden: admission reads only the budget singleton + ledger; no cached counters admit.

### Measured S-1 constants (calibration gate)

Evidence `phase3/calibration.json` + `calibration_drift.json` (disposable PG16, DB `jobindex_retention_phase3_cal_20261208`):

| Constant | Value | Basis |
|---|---|---|
| Realized slope | 4,857.856 B/posting (job 3,964.928 + occurrence 602.112 + change_event 290.816), 2k→4k batch | measured |
| Estimate error (pre-calibration 3,625) | +34.0% | measured |
| `SAFETY_FACTOR` | 1.55 (was 1.25) | re-derived |
| `CHURN_ALLOWANCE_BYTES` | 256 (was 128); churn measured 1,849.344 B/update pre-VACUUM | measured |
| Marginal estimate | 4,592 B/posting = ceil((2026+771)*1.55)+256; deferred-only 1,186 B | derived |
| Deferred slope | 409.6 B/row small-batch; estimate kept 600 (Phase 2 W1: 599.7 @10k rows) | measured |
| Persist durations | 405.8 ms / 1,278.2 ms / 8,095.1 ms / 104,614.6 ms @10/100/1k/5k | measured |
| `RESERVATION_TTL_S` | 300 (was 180; ~3× largest local segment, 10× hosted 30 s ceiling) | re-derived |
| Drift detection | injected 3,547,136 B → drift 3,547,136 B, 0.0% error (clean run; first run superseded, see evidence README) | measured |
| Per-source count cost | 13.832 ms natural / 6.607 ms index-forced @13,110 jobs (Index Only Scans) | measured |
| Drift thresholds / 1 MiB tolerance | kept | measured basis |
| Hosted λ, hosted persist, production widths | not measured | — |

## 2. S-4 deferred reconsideration (Gate B) — pass

- Denied new postings write `quota_deferred` tombstones (reason global vs source by smaller headroom; quota snapshot recorded) and stay in the seen set. Reconsideration only on re-presentation in the accepted set — **supersession stated**: the parent task said "complete listing"; the approved design's operative rule admits re-presented deferred postings from the accepted set even in a partial segment, while completeness gates absence-based inferences only (vanish expiry, closures). Admission order: re-presented deferred oldest-first `(first_deferred_at, external_id)`, then brand-new listing order.
- Exactly-once: `job_origin_identity` uniqueness + fenced tombstone consume (`admitted_at` set once; re-presentation after admission is an update, T-S4-01 + concurrent-persist variant yields one job). Identity mismatches are never deferred (existing reject/raise semantics preserved).
- Vanish expiry: complete listing + absent + `last_seen_at < now - max(72h, 2×tier)` → `expired`, no fabricated closure evidence. Incomplete listings expire nothing. Tombstone alone never admits.
- Counters: `fetch_run.admission_deferred/deferred_admitted/deferred_expired` written at persist; results surface in worker task results.
- Contract-sensitive seams (B enrichment final at Gate 4; B5 landed `b9ba477`): admission ordering vs B staged persistence; enrichment follow-up eligibility for deferred postings; persist deadline vs reservation TTL (300 s); P2-pruned occurrence-recreate keeps existing mismatch semantics (flagged, not changed in Phase 3).

## 3. S-2 pressure operation — pass (U-6 Option A frozen)

- Caps frozen: soft 24 MiB / hard 40 MiB (Uzair 2026-12-08 14:58 IST); config overrides exist for tests only. Five bands (Normal/Watch 50%/Pressure 75%/Over-soft ≥soft/Over-hard >hard). Automatic responses = field-shedding + admission tightening only (Pressure ×0.75 unapproved, Over-soft ×0.75 all; estimated factor). Hard cap pauses eviction (`blocked_tombstone_budget`) and new-job admission; deferred writes still succeed.
- Growth monitoring: λ̂ (trailing-30d evictions/30, measured locally; hosted λ not measured), 7d sudden-growth (≥100/day and ≥2× 30d), projected days-to-soft (30 d window) / to-hard (90 d), early review at λ̂≥100/day, 65% re-arm hysteresis, monthly ≥Pressure, drift trigger. λ≈115/day labelled measured-cost scenario everywhere.
- Physical vs reusable: physical = `pg_total_relation_size` measured; shed savings estimated (99/52 B/row post-maintenance basis); `shed_unreclaimed.est_reusable_bytes` from shed batch logs (estimated); physically reclaimed = not measured until VACUUM FULL/REINDEX maintenance.
- E4 audit (18, at `9b48df8`) findings closed in-phase: **F1** expired `closed_evicted` prune (shed expired→stage 2, batched prune `state='expired' AND shed_stage=2`, counts in artifact/result; unexpired untouchable); **F2** maintenance cadence wired (`run_storage_maintenance` invoked per real dispatch, cadence-gated 300 s/Pressure+; artifacts persist append-only in `relation_bytes._s2.artifact_history` with pending decision slot — dedicated table needs a migration window, 0026 is B's); **F3** Over-soft increment (stage-1 90 d, stage-2 age path 365 d) + shed-unreclaimed figure in artifact.
- Scheduler Gate A: `enqueue_due_gated` band caps (throttle 10 hot/warm, restrict 5 + onboarding paused, pause 3 closure-confirming-first), tier stretch on deferral (estimated policy), ungated `enqueue_due` contract preserved.

## 4. Tests — pass

- New: 37 DB tests (admission 8, reconciliation 5, pressure 6 incl. F1/F2, quota 13, scheduler-gated 5) + 12 admission units. DB collection **339** (302 baseline +37).
- T-S1-01…10, T-S2-01/03/05/06 + U-6 λ̂, T-S4-01…09 + Greenhouse dispatch case, lock-order audit incl. `MERGED_LOCK_ORDER` subsequence. Real-commit fixtures where deferred triggers matter.
- PG16 fresh-DB affected+Phase 3 run: 170 passed / 2 failed; both failures rerun-pass on a fresh DB (schema seed-epoch state pollution; `test_s3_06_budget_stop_rule` flake flagged by E2/E3 on both engines — fake-clock hardening in Phase 4 list). Reconciliation 5/5 and pressure 6/6 on fresh DBs after cleanup hardening (join-form updates, batched deletes). PG17 fresh subset: 31/31 (schema, pressure, reconciliation, T-S1-01/05, T-S4-01×2). Schema parity 19/19. Ruff/Mypy clean (6 source files).
- Full `tests/db` run: 345 passed / 4 failed under shared-VM load 12–16. Disposition: lock-order failure was a mid-run edit race (rerun pass); reconciliation timeouts were cleanup statements on polluted DBs (fixed + fresh-DB pass); scale timing 64.8 s vs 60 s ceiling at HEAD vs **61.2 s at baseline `652bc22` under the same conditions** — contention, no E-introduced regression evidenced (E2/E3: quiet rerun required before any regression claim; S1 at integration is the timing authority; E5 timing flakes covered by S1).

## 5. Trigger calibration inputs (Phase 4 G5)

- Track C M18 still required: realized skill bytes/job (replaces interim 174–182 B/job + 3–6 MiB estimated), dictionary fixed overhead, growth at 8–10k tenants, promotion recompute amplification. `SKILL_BYTES_PER_JOB = 0` placeholder stands.
- DEP-E-S5 received + disposition accepted (Uzair 15:43 IST): limiter state beta 0.547 MiB measured; 8k tenants 7.44 MiB (2,294–2,861 jobs displaced); 10k 9.28 MiB (2,862–3,570) measured disposable; shared-host ~5.2 MiB estimated. **Provisional reservation 9.28 MiB @10k**; reconcile vs integrated measurements without double-counting limiter bytes already in measured DB consumption; projections account growth/index/expiration/cleanup/churn. Thresholds unchanged (400 MiB, T-S1 320, T-S2 360, tombstone 24/40, D-2 ceilings). B Gate 2 code `7648b3b`; B4-G2 preserved `02bec4d0`; B5 `b9ba477` (0026 RLS parity; PG17 + down_revision finalization at integration).
- Trigger constants not frozen by Phase 3 (`trigger_constants_frozen: False`).

## 6. Gate C + Phase 4 plan (files 15/19/20)

- Gate C joint review PASS WITH CHANGES (`15-gatec-joint-review.md`, SHA `6141d455…`); merged lock order codified in `MERGED_LOCK_ORDER`; storage fail-closed defers new postings (rate slot not refunded), updates/closures persist; dispatch is not proof of claim validity (M28) — fenced true-up kept. No Gate C code in Phase 3.
- Phase 4 gates (file 20): G1 constants freeze (labels frozen with values); G2 combined deadlock T-S1-10/T-S3-07 cross-system matrix (file 19, B5 hooks H1–H9; request hooks at G2 start; must pass before Gate C ships); G3 Gate C fencing integration (rate tables in reconciliation decomposition; claim-time storage read advisory-only); G4 retention invariants + F1 prune verification; G5 trigger finalization (M18-gated). Decision-4 items: 36-failure reconciliation **closed by E5** (`16-e5-baseline-failures.md`: pre-existing proven, zero E-introduced; sanitize NO_PROXY for local offline runs); combined deadlock test → G2; `test_s3_06_budget_stop_rule` fake-clock hardening (E2/E3); `change_event` capture-and-delete audit-history + authorization verification remains Phase 4.

## 7. Push #4 request

Manifest vs `652bc22`: 18 files, +7,053/−197, 8 commits (`0585880` core, `5b0cf3f` ingestion, `f4197b3` workers/scheduler, `05752b1` tests, `9b48df8` Gate C order, `4cf8a4f` E4 F1–F3, `5255f62` cleanup order, `94a249e` checkpoint §43). Secret scan clean. Requesting preservation push #4 onto `ji-2026-12-08-02-storage-retention-e1` (base `33240db2`). S1 guard operator patch cumulative 247→339 at Phase 5.

## 8. Resume checkpoint

Checkpoint §43 in `IMPLEMENTATION_CHECKPOINT.md`. Resume: branch HEAD `94a249e`; harnesses stopped (PG16 `harness/pg16-phase3-resume` :55436 via `~/workspace/pg16root` + `LD_LIBRARY_PATH` as `pguser`, socket `/tmp/tracke-pg16-run`; PG17 `harness/pg17-phase3-resume` :55437 via `/usr/lib/postgresql/17`, socket `/tmp/tracke-pg17-run`); Phase 4 entry criteria file 20 §0 (push #4 landed + blob-verified first).
