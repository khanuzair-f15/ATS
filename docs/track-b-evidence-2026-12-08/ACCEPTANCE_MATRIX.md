# Track B acceptance matrix (overnight directive §11)

JI-PROMPT-2026-12-08-01. Final candidate under assessment: B73
`3492041` on `ji-2026-12-08-01-gate5` (unified candidate B68
`d7960d77` + Workstream F repairs B69–B72 + full-regression evidence
B73; B74 final packaging records this update). Full regression on the
final candidate: 1,854 tests collected (1,434 offline + 420 DB);
offline 1,434/1,434; DB PG16 418/420 + PG17 418/420 with 4 timing
failures solo-passed and dispositioned (see B69 row). Remote verified baselines: B1–B50 @ `3bb9c3a7…`,
B51–B62 @ `734b22b9…` (32/32; stale-migration deletions blocked,
§39.68). Gate 0 pin `e17b5633…`; `main` untouched.

**Verdict vocabulary (only these):** PASS / FAIL / PARTIAL / BLOCKED /
NOT RUN / NOT MEASURED. A requirement needing hosted verification
stays open even when the local implementation passes; the
**Classification** column states the strongest level actually
evidenced (local / integrated / hosted). Hosted production throughout:
revision 0021, 152 jobs, extraction off — **nothing hosted is measured
in Track B**.

## Summary counts

| Verdict | Count |
|---|---|
| PASS (local) | 31 |
| PARTIAL | 11 |
| BLOCKED | 1 |
| NOT MEASURED (hosted criteria) | 3 |
| FAIL | 0 |
| NOT RUN | 0 |

Counts are per requirement row below (46 rows). "PASS (local)" never
implies integrated or hosted acceptance; every such row names its
remaining integrated/hosted requirement. These classifications are
requirement-row verdicts, distinct from individual test results:
the 0 FAIL classification coexists with four retained regression
timing failures recorded in the affected rows' evidence
(TRACK_B_FINAL_REPORT.md §11). Post-acceptance dispositions
B76 (PERF-2026-12-10-14) and B77 (PERF-2026-12-10-15) are recorded
in the final report and the handoff PERF register; matrix
classifications are unchanged (Uzair Decision 4, 2026-12-10).

## Matrix

| ID | Requirement / criterion | Status | PG | Evidence | Candidate | Failure history (original → repair → re-verification) | Class | Remaining blocker / owner |
|---|---|---|---|---|---|---|---|---|
| PERF-2026-12-07-06 | Distributed limiter: concurrent workers never exceed upstream quotas; Gate 2B bounds (WAL, spacing, storage, fairness) | PARTIAL | 16+17 | `gate2b-wal-opt/REPORT.md`, `gate2b-spacing/`, `gate5/CORRECTNESS_SWEEP.md` | B68 | WAL 6.6–6.9 KB contention artifact → C1–C8+C10 → lifecycle 2,635–3,199 B ≤3,200 PASS local; spacing transport FAIL (worst 0.9336 s) → margin+anchoring → 0 violations PG16+PG17; B65 -01/-02/-03 defects fixed | local | Integrated Step 6 + hosted re-measurement (spacing/WAL/pooler) — coordinator / activation phase |
| PERF-2026-12-07-07 | Mandatory persistence fits 15 s task budget on large boards (12 s reserve ceiling, 64 MB) | PARTIAL | 16+17 | `gate3-phased/REPORT.md`, `ADDENDUM_MEMORY_TIMING.md`, `ADDENDUM_PARTITION_RESERVE.md` | B68 | Reserve failed duplicate-dense (17.23 s) → pairs term 0.001 approved → max 8.12 s; finalize memory 74.5 MB >64 → column-light closure (B33) → 33.2/28.5 MB; full-invocation wall max 4.11 s local; oversized pools >18,298 block explicitly (B36) | local | Integrated verification + hosted re-measurement; oversized-pool relief gated on future B53 adoption (approved 2026-12-10 as experimental research only; adoption NOT approved) — Uzair |
| PERF-2026-12-07-08 | Deferred-enrichment convergence / no starvation | PARTIAL | 16+17 | `gate4/REPORT.md`, `gate5/CORRECTNESS_SWEEP.md` | B68 | FIFO gradient 6.3→12.5 s was the mechanism → RR+aging bounds wait 5.5–7.7 s; aged-tier unbounded wait (PERF-2026-12-10-05) → aged FIFO fix | local | Integrated Step 6 conformance + hosted verification — coordinator |
| PERF-2026-12-08-01 | Dedup bottleneck root cause + repair (V3fix, recall 1.0, no caps) | PASS | 16+17 | `gate3-profiling/REPORT.md`, `gate3-opa/REPORT.md` | B68 | Whole-board ORM + 4× tokenization verified → V3fix 13–40×, partition == brute-force reference; peak 21.26 MB @10k | local | Integrated verification (Step 6) — coordinator |
| PERF-2026-12-08-02 | Canonical-trigger commit abort on mid-transaction flips | PASS | 16+17 | `gate3-opa/REPORT.md`, `step6-perf-rerun/` | B68 | Stale `NEW.canonical_job_id` abort reproduced → 0028 deferred re-read (B15) + union completeness (B24) + concurrent-flip lock/re-expand (B29) + `_apply_partition` collision fix (B54); D harness PASS both engines | local | D integrated re-run G6 — Track D |
| PERF-2026-12-08-03 | Cross-cluster steal without union (UniqueViolation + orphan) | PASS | 16+17 | `gate3-opa/REPORT.md`, `ADDENDUM_ADVERSARIAL.md` | B68 | Steal reproduced → atomic union (B15/B24) + per-company advisory lock (B29); harness 03b PASS; organic case = threshold-scope (0.75/0.80 < 0.85, contract behaviour) | local | D integrated re-run G7 with corrected harness expectation — Track D |
| PERF-2026-12-08-04 | Greenhouse path dedup + closure equivalence | PASS | 16+17 | `gate3-phased/REPORT.md`, `gate5/CORRECTNESS_SWEEP.md` | B68 | Greenhouse left `cluster_id` NULL → shared `_assign_dedup` (B19); closure path lacked C-4 guard (PERF-2026-12-10-04) → identical guard semantics + equivalence tests both directions (B65) | local | D integrated re-run G8 — Track D |
| PERF-2026-12-10-01 | Crash-orphaned dispatched reservation leaks inflight slot | PASS | 16+17 | `gate5/CORRECTNESS_SWEEP.md` | B68 | Reproduced pre-fix → DISPATCH_TTL_S=120 expiry in prune + cap-blocked revalidation → regression PASS | local | Integrated verification — coordinator |
| PERF-2026-12-10-02 | Revalidation dispatches before `dispatch_at` under clock skew | PASS | 16+17 | `gate5/CORRECTNESS_SWEEP.md` | B68 | Reproduced → DB-authoritative early check + DB-derived retry sleep (fixed-floor grace overshoot observed + corrected) | local | Integrated verification — coordinator |
| PERF-2026-12-10-03 | 429 cooldown inside strict-spacing margin hold does not stop send | PASS | 16+17 | `gate5/CORRECTNESS_SWEEP.md` | B68 | Reproduced → post-hold cooldown recheck + abort/re-reserve; sub-ms residual race (M28, no maximum window claimed) | local | Integrated verification; hosted race window unmeasurable locally — activation phase |
| PERF-2026-12-10-04 | Greenhouse closure lacks C-4 mass-closure guard | PASS | 16+17 | `gate5/CORRECTNESS_SWEEP.md` | B68 | Closed 25/30 where generic defers → identical guard semantics; equivalence both directions | local | D integrated re-run G8 — Track D |
| PERF-2026-12-10-05 | Enrichment aged tier unbounded wait under churn | PASS | 16+17 | `gate5/CORRECTNESS_SWEEP.md` | B68 | Lifetime-admissions ordering → aged tier FIFO by `created_at`, fresh tier RR unchanged | local | Integrated verification — coordinator |
| PERF-2026-12-10-06 | Storage-coord suite false pass (missing `e_s1_tables` fixture) | PASS | 16+17 | `gate3-phased/ADDENDUM_STORAGE_LIFECYCLE.md` | B68 | Suite-order-dependent pass → fixture pinned via pytestmark; standalone PG17 8/8 | local | Integrated verification — coordinator |
| PERF-2026-12-10-07 | Multi-board growth deadlock (Phase B token gap) | PASS | 16+17 | `gate3-phased/ADDENDUM_STORAGE_LIFECYCLE.md` | B68 | Oldest-growth backstop deadlocked → Phase B reserves for admitted+growth+aggregate breach, Phase C re-verifies oldest; regression FAIL→PASS | local | Integrated verification — coordinator |
| PERF-2026-12-10-08 | Expired lone reservation wedges board in `accounting_stale` | PASS | 16+17 | `gate3-phased/ADDENDUM_STORAGE_LIFECYCLE.md` | B68 | 300 s TTL expiry revalidated forever → live rows revalidate, non-live fresh reserve; FAIL→PASS | local | Integrated verification; hosted TTL vs staging duration — activation phase |
| PERF-2026-12-10-09 | Snapshot resident double-counts staged bytes (E D-E-37 parity) | PASS | 16+17 | `gate3-phased/ADDENDUM_STORAGE_LIFECYCLE.md` | B68 | Lone 100k wedged at 98,000 (DB 188 MiB) → resident excludes staging relations per E S-1; stages fully post-fix (111.0 MiB physical vs 162.42 charges) | local | E confirmation of identical semantics in canonical `retention.py` — Track E; integrated verification |
| PERF-2026-12-10-10 | `test_perf_deadline` teardown predated staged generations/cross-source clusters (harness) | PASS | 16+17 | `gate5/FULL_REGRESSION.md` | B73 `3492041` | Teardown blocked `fetch_run` deletion / aborted commits on deferred canonical trigger → `_cleanup_source` CTE cleanup (generations, staged rows, touched clusters, cross-source occurrences, E reservations); suite 8/8 both engines | local | Integrated verification — coordinator |
| PERF-2026-12-10-11 | Staged segment persist never revalidated task-queue claim (claim steal still committed jobs) | PASS | 16+17 | `gate5/FULL_REGRESSION.md` | B73 `3492041` | Reproduced → `_lock_generation` locks running queue rows, fences on token mismatch (generation → task-queue → dedup advisory → job); regression `test_worker_fence_loss_rolls_back_only_that_task` PASS | local | Integrated verification — coordinator |
| PERF-2026-12-10-12 | Staged crash outcome PARTIAL for zero-page/zero-found errors (non-staged parity gap) | PASS | 16+17 | `gate5/FULL_REGRESSION.md` | B73 `3492041` | Reproduced → FAILURE outcome parity (`pages_fetched==0 and found==0`); regression `test_worker_ingestion_crash_finalizes_failure_and_retries` PASS | local | Integrated verification — coordinator |
| PERF-2026-12-10-13 | Admission timeouts set SUSET `deadlock_timeout` GUC — every admission crashed for non-superuser app roles (vendored E module) | PASS | 16+17 | `gate5/FULL_REGRESSION.md` | B73 `3492041` | Hosted-faithful reproduction (superuser test roles had masked it) → SET removed (USERSET lock/statement timeouts bound admission); 40P01 classified with admission timeouts (fail-closed deferral); storage suites 45/45 PG16, 37/37 both final runs | local | E mirrors fix in canonical `retention.py` at integration — Track E; integrated verification |
| Gate 1B | Option 1A architecture selection + safeguards (domains, atomic admission, pacing, fencing, fairness) | PASS | 16+17 | `gate1b/GATE1B_SELECTION_2026-12-08.md`, `GATE5_CONTRACTS_V3.md` §1 | B68 | Selection approved 2026-12-08 with safeguards; all encoded; slot leasing not used | local | Integrated + hosted re-measurement — coordinator |
| Gate 2B WAL | Approved WAL bounds (lifecycle ≤3,200 B; attempt ≤2,200; rejection ≤100; poll ≤50; aggregate ≤2.5 GB/day modelled) | PASS | 16+17 | `gate2b-wal-opt/REPORT.md` | B68 | 600 B prototype basis invalid → revised framework approved with safeguards → measured lifecycle 2,635–3,199 B; 4-domain ≤3,600 (3,030–3,206); 10-rps ≤5,200 @p95≤250 ms | local | Integrated + hosted re-measurement before final acceptance — activation phase |
| Gate 2B spacing | Strict-spacing transport guarantee (receive gaps ≥ nominal) | PASS | 16+17 | `gate2b-spacing/ADDENDUM_FIX.md` | B68 | 10/132 gaps below 1.0 s (worst 0.9336 s) → send margin + post-send anchoring → 0 violations PG16+PG17 | local | Hosted re-measurement; no maximum race window claimed (M28) — activation phase |
| Gate 2B storage | Limiter storage reservation (DEP-E-S5: 9.28 MiB provisional @10k; beta 0.547 MiB) | PASS | 16+17 | `gate2b-wal-opt/REPORT.md` | B68 | 1 MiB target-scale infeasible → measured 5.2–9.28 MiB → reservation accepted by Uzair; `rate_domain` 4.57 MiB @10k | local | Integrated re-measurement at realistic cardinality — coordinator |
| Gate 3 reserve | Approved reserve `R = 1.25×(1.0 + 0.0045S + 0.00047N + T(0.005 + 0.0000006N + 0.001·pairs))`, 12 s ceiling, S≤500 adaptive | PASS | 16+17 | `gate3-phased/ADDENDUM_B24_BENCH.md` | B68 | Base reserve failed duplicate-dense → pairs 0.001 approved → worst measured/reserve 0.65; S≈230–250 @10k | local | Integrated segment re-proof (DEP-C-32); hosted coefficient re-measurement — coordinator |
| Gate 3 memory | 64 MB incremental segment/finalize memory target | PASS | 16+17 | `gate3-phased/ADDENDUM_MEMORY_TIMING.md` | B68 | Finalize 74.5 MB (ORM materialization) → column-light closure (B33) → 33.2/28.5 MB; matched baseline 67 MB | local | Hosted runtime re-measurement (incl. native allocations) — activation phase |
| Gate 4 | Enrichment contract + implementation (six-state, 20/run, M26, f=0.20 planning) | PASS | 16+17 | `gate4/REPORT.md`, `GATE5_CONTRACTS_V3.md` §5 | B68 | Figma-like converged 8 cycles, 0 budget violations; conformance 11/11 B-side; aged-tier fix B65 | local | Integrated conformance + hosted verification — coordinator |
| Gate 5 contract | Versioned contracts published, five-way separation, §2.6 matrix | PASS | — | `GATE5_CONTRACTS_V3.md` | B70 (this) | V1 → V2 (B59) → V3 (B70) supersessions, each banner-marked; consumers pin V3 | local | Consumer pin updates (C/D/E/F) — parent/coordinator |
| B53 R_part | Partitioned reserve formula + envelope (flag OFF) | PARTIAL | 16+17 | `gate3-phased/ADDENDUM_PARTITION_RESERVE.md` | B68 | B36 N_eff exceedances 1.47×/22.8 s → frontier-closure estimate + fitted R_part: CPU 130/131, in-envelope 123/123; single-posting 5,001-node closure blocks explicitly; universal liveness NOT claimed | local (experimental) | **Approved 2026-12-10 as preserved experimental research only; permanent adoption NOT approved** (prerequisites in GATE5 V3.2 §2B/§4B); envelope limits (F≤3,680; 50% multiplicity, ~2,000-node components outside); hosted re-measurement |
| B60 poll caps | Poll caps govern poll initiations only (0034_poll_anchor) | PASS | 16+17 | `gate2b/POLLCAP_SEMANTICS.md` | B68 | Pre-B60 floor deferred every request by full interval (multi-page listings could not complete) → poll-token semantics; pollcap 5/5 PG16, 11/11 PG17 spot | local | Integrated verification — coordinator |
| B61 sweep | Reconciliation sweep job + pricing + batch-sizing requirement | PARTIAL | 16+17 | `gate3-opa/ADDENDUM_SWEEP_PRICING.md` | B68 | Bounded checkpointed sweep; kill-resume + concurrency + steady-state verified; WAL 24.4–38.2 KB/cluster | local | Batch sizing per-company at integration (500-cluster batches exceed 15 s); hosted sweep NOT authorized — coordinator |
| DEP-C-32 | Reserve/timeout basis for Track C (adaptive sizing contract) | PARTIAL | 16+17 | `GATE5_CONTRACTS_V3.md` §2 | B68 | Pairs coefficient approved; ceiling addendum dispositioned (fixed-500 not an approved mode; adaptive sizing governs); C aligned to §2 contract | local | Segment-level re-proof at Step 6/Gate 5; SEC-18 timeout finalization needs hosted rollback — coordinator/F |
| DEP-C-33 | Enrichment change-rate planning value f = 0.20 | PARTIAL | 16+17 | `gate4/REPORT.md` | B68 | Mechanics measured (f≈0.18 steady / 0.30 spike); change rates assumed, not measured | local (estimated) | Re-measure post-beta with real change rates — Track C / activation phase |
| SEC-11 input | Limiter security inputs for Track F (fencing, cooldown, privilege posture) | PARTIAL | 16+17 | `GATE5_CONTRACTS_V3.md` §1/§8, `gate5/MIGRATION_VERIFICATION.md` | B68 | Gate 2B local acceptance supported; privilege matrix identical both role orders; F bootstrap grant verified functional | local | Integrated + hosted verification — Track F |
| SEC-18 input | Timeout derivation (14.5 s local basis, rollback headroom) | PARTIAL | 16+17 | `gate3-phased/ADDENDUM_MEMORY_TIMING.md` | B68 | Local: abort by ≈14.65 s (rollback 0.6–1.7 ms; finalize-failure 0.337 s); F accepted as locally verified | local | Hosted rollback re-measurement before final — Track F / activation phase |
| E-R08 (B-side) | Storage-aware lone-board admission vs 400 MiB contract | PASS | 16+17 | `gate3-phased/ADDENDUM_STORAGE_AWARE.md`, `ADDENDUM_STORAGE_LIFECYCLE.md` | B68 | Bypassable at E-cap corpus (~445 MiB @100k) → Option (a) S-1 admission (340 usable); B64 -07/-08/-09 lifecycle fixes; 41/41 PG16, 33/33 PG17 (B49) | local | E-R10 + integrated verification; E canonical-semantics confirmation — Track E |
| Migration chain | 0026–0035 up/down/re-up, parity, RLS, triggers, privileges both role orders | PASS | 16+17 | `gate5/MIGRATION_VERIFICATION.md` | B68 | 0027/0030 unguarded revokes found+fixed; B63 full matrix PASS both engines; B67 chain to 0035 PASS | local | Central allocation renumbering at integration; hosted migration NOT authorized — coordinator |
| Lock order | Merged Gate C lock order, per-path sequences, no cycles | PASS | 16+17 | `GATE5_CONTRACTS_V3.md` §8 | B68 | E B14 deadlock re-verification 10/10 both engines; B49 lock-order audit; B55 Phase A/B/C; B61 sweep order verified vs concurrent ingestion | local | Integrated cross-system deadlock re-proof (§1C.7) — coordinator |
| Remote chain integrity | Remote tree is a runnable migration chain | PASS | — | checkpoint §39.74 | remote `2fbe7437` | Stale deletions landed (c981a814, 2fbe7437); verify_tree 53/53 @ae287a7a and @2fbe7437; stale files ABSENT; 0033/0034/0035 present | remote | None |
| B35 timing | Conflict-free dedup cost within reserve under controlled load | BLOCKED | 16 | `gate3-opa/ADDENDUM_CONFLICT_FREE.md` | B68 | Ratios 1.52–1.63 under VM contention (pre-merge reproduced, functional PASS); uncontended run not yet obtained | local | Controlled-load integrated run (§2C.3) — coordinator |
| B69 regression | Full unified-candidate regression (offline + DB PG16/PG17, same SHA) | PASS | 16+17 | `gate5/FULL_REGRESSION.md` | B73 `3492041` | Collection 1,854 (1,434 offline + 420 DB, measured directly); offline 1,434/1,434; DB 418/420 PG16 + 418/420 PG17 — 4 timing failures (deadline-rejection wall-clock, oversized-pool commit timeout, restart-burst spacing, partitioned-25k bulk-commit timeout) each solo-passed with mechanism recorded under loadavg 4.7–7.5 on 1.5 CPUs; ruff + strict mypy + secret scan clean; migration cycle + parity PASS both engines | local (timing caveat) | Controlled-load re-verification of timing suites at integration gate — coordinator |
| Hosted spacing/WAL/storage | Hosted limiter re-measurement set | NOT MEASURED | — | — | — | Never measured hosted (local disposable only) | hosted | Activation phase — Uzair-gated |
| Hosted reserve/memory | Hosted reserve coefficients, p95, memory, rollback | NOT MEASURED | — | — | — | Local bases recorded; hosted values unknown | hosted | Activation phase — Uzair-gated |
| Hosted extraction | Extraction activation / publication approvals | NOT MEASURED | — | — | — | Extraction off; zero publication approvals throughout | hosted | Separate authorization — Uzair |
| ERR-D-2026-183 | D contention wall-clock flakes (greenhouse ×2, bamboohr ×1) | PARTIAL | — | D register (Track D) | — | Locally assessed host variance, not a regression (B guard 383) | local | Integrated CI disposition — coordinator |
| note_rate_limited cap | Uncapped return vs 86,400 s persisted cooldown cap | PARTIAL | 16+17 | `gate5/CORRECTNESS_SWEEP.md` | B68 | Recorded by B65 as policy decision not taken | local | Policy decision — Uzair/coordinator |

## Reading rules

- PASS rows are local disposable-PG verdicts against the named
  candidate; the **Remaining blocker** column is part of the verdict.
- PARTIAL rows have a named, evidence-supported remainder; none is
  upgraded by an isolated retry.
- BLOCKED rows name the exact unblock action and owner.
- NOT MEASURED rows are hosted criteria with no local substitute;
  they are not failures of the local implementation and not passes.
