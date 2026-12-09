# 26 — Track E Remaining Findings Execution (2026-12-09)

**Authority:** Uzair directive 2026-12-09 15:08 IST, findings 1–6 (push #6
approved separately, executing in parallel; this work is local commits on
top of `875b482`, no push).
**Skills read:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices, @evidence_labelled_engineering_reports,
@integrated_state_verification.
**Status words:** pass / fail / partial / estimated / not measured / blocked.
**Commits:** `85f588f` (E-R07 fix + tests + register), `adcbdc3`
(checkpoint §46). Collection **393** (391 + 2, measured collect-only).
Phase 5 preparation updated: file 25 SHA `ec964b63…`.

## Finding 1 — E-R07 persistent-lock retry loop: FIXED (pass)

**Defect (verified by reproduction, measured).** In
`evict_closed_jobs` and `shed_tombstone_fields`, a lock/statement-timeout
batch rolls back, decrements `seq` (persisted `batch_seq` not consumed)
and calls `controller.observe(rows_selected=0, timed_out=True)`. The
zero-row guard in `observe` never seeds the EWMA, so the predictive
`should_stop` (elapsed + predicted > budget) can never fire, and the
decremented `seq` means `max_batches` never binds. Under persistent lock
contention the run retries past its budget and its 900 s claim lease
without bound, growing `report.batches` indefinitely.
`prune_closed_job_occurrences` shared the prediction-only stop rule
(bounded there only because its timeout path usually carries a selection
that seeds the EWMA).

**Reproduction (pre-fix, disposable PG16 :55436 @0026):** candidate
closed job past horizon; occurrence row held `FOR UPDATE` by a second
transaction (candidate selection via SKIP LOCKED succeeds, the plain
`FOR UPDATE` dependent lock times out every batch). Pre-fix run with
`budget_s=2.0`, `lock_timeout_ms=150` did **not terminate within 8 s**
(asyncio timeout) — defect reproduced. Note: holding the *job* row lock
does not reproduce it (SKIP LOCKED skips the candidate and the scan
completes); the timeout path needs a dependent-row lock.

**Fix (`85f588f`, `src/jobindex/db/retention.py`):**
- Hard runtime stop in all three batch loops: elapsed ≥ budget ends the
  run (`reschedule=True`, `stop_reason="budget_exhausted"`), independent
  of EWMA seeding.
- Bounded retry: `MAX_CONSECUTIVE_TIMEOUTS = 5` consecutive timed-out
  batches end the run (`stop_reason="consecutive_lock_timeouts"`);
  a successful batch resets the counter. Constant is a calibration gate
  (re-derive from hosted lock-wait measurements).
- `max_batches` counts attempts (evict/shed), so rolled-back batches
  cannot defeat it; `seq` decrement retained (persisted `batch_seq`
  continuity).
- `stop_reason` added to `PruneReport`/`EvictReport`/`ShedReport`
  (`budget_exhausted` / `consecutive_lock_timeouts` / `max_batches`).

**Atomicity preserved (measured):** rolled-back batches delete nothing,
write no tombstone, consume no persisted `batch_seq`; claim released on
every stop path; cursor advances only post-commit (unchanged); after the
lock clears, a fresh run evicts the same job (regression test).

**Verification (disposable PG16, NO_PROXY sanitized, PYTHONPATH pinned):**
- New `tests/db/test_retention_retry_bound.py`: **2/2 pass** (bounded
  stop under persistent lock with atomicity + resume assertions; hard
  budget stop with unseeded controller).
- Affected suites: retention_p2 + eviction + tombstone_pressure +
  controller units **44/44 pass**; g4 invariants + d4 E-R01/G7/E-R02 +
  deferred boundedness + tombstone rejoin **32/32 pass**.
- Ruff clean; Mypy clean (`retention.py`).
- PG17: **not measured** for this change (fix is engine-independent
  control flow; PG17 re-verification rides Phase 5 V3). Label: pass on
  PG16, PG17 not measured.
- Registered: `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md` E-R07 entry
  (+ E-R01/02/03/05 CLOSED dispositions per §45; E-R06 open by design);
  checkpoint §46.

## Finding 2 — Phase 5 preparation updated (pass)

File 25 updated (SHA `ec964b63…`, 691 lines): §0 ground truth now
`875b482` + §46 commits, collection 391→393, Decision-4 verdicts row,
**G7 PASS**, **E-R02 ratified complete**, E-R07 fixed; §1.1 E consumption
at push #6 landing; §1.2 spine shifted (E §45/§46 taken; C §39→§47,
D→§48, Phase 5→§49 recommended); §7 limits L8/L9/L16 closed, L17/L18
added; §8 resume expectations refreshed. No repo copy of file 25 exists
(grep-verified); the consolidation file is the single copy.

## Finding 3 — Deferred-overflow migration slot (recommendation recorded)

**Recommendation:** E `0026_fetch_run_deferred_overflow` at final slot
**0026, immediately after 0025**, subject to central allocation.
Basis (measured): `down_revision="0025_storage_retention"` already;
Decision-4 proof ran explicit 0024→0025→0026 on PG16+PG17; single-counter
E-R02 safeguard migration in E's own landing block.
**Reconciled dependent numbering** (file 25 §2.2; coordinator confirms;
no file renumbered unilaterally): B block +1 → 0027_limiter (down 0026),
0028_enrichment, 0029_cluster_canonical_fix, 0030_limiter_wal_opt,
0031_staged_ingestion; D coverage → 0032 (+0033 Wave 1b if separate);
F M-F1/M-F2 → 0034/0035 (+0036 mf4); C schema → 0036/0037 at Gate 3a.
References to reconcile at allocation: Gate C fixture chain, schema
parity, `migrations/README.md`, `docs/schema.md`, S1 workflow migration
step, F `0026_scheduler_secret` provisional, D coverage revision.
Label: recommendation pass (recorded); final numbers not measured until
allocation executes.

## Finding 4 — Gate C matrix into final S1 (recorded)

Recorded in file 25 §3.3 + checkpoint §46: the **complete** 23-row Gate C
matrix enters final S1 verification after rewiring to the integrated
repository's own code and final migration chain (procedure §3.2:
fixture builds from candidate `migrations/`, package import replaces
file-path load, full matrix re-run both engines, deadlock delta 0).
Inclusion is the default; exclusion requires a recorded coordinator
decision. Decision-4's 23/23 both engines vs B14 `4bf5cd04` remains
cross-worktree-candidate evidence until V2 runs on integrated B code.
Label: pass (directive recorded); integrated run not measured.

## Finding 5 — G5 inputs registered; G5 stays partial

Registered in file 25 §6.3 + checkpoint §46:
- **M18 eight-field set** (C Gate 3a): not measured.
- **B Phase D staging physicals:** logical transient peak **6.84 MiB
  @10,000 postings** (B-measured, logical only); physical allocation,
  reusable space after finalization deletes, abandoned-generation
  growth, concurrent peaks + budget-admission behaviour, jobs displaced
  — **not measured**, pending B delivery. B pairs reserve coefficient
  0.001 (approved, 12 s ceiling) noted.
- **Consumption procedure (no double-counting):** final-head
  per-relation decomposition counts each relation once; 9.28 MiB
  DEP-E-S5 reservation covers rate tables only; staging peak as peak
  term, reusable floor as floor term, never both for the same bytes;
  abandoned-generation bound additive with cleanup-cadence basis.
  Thresholds unchanged (400 MiB, T-S1 320, T-S2 360, tombstone 24/40,
  D-2 ceilings). G5 verdict: **partial** until M18 + B physicals land
  and §6.2 executes.

## Finding 6 — Independent work continued; limits stand

All six findings executed without waiting on other tracks. Outstanding
limits (unchanged labels): hosted quota accounting **not measured**;
W1–W17 latency **not measured**; final integrated migration chain
**not measured**; Gate C on integrated B code **not measured**;
integrated collection **not measured** (E-only 393 measured); S1 at
candidate SHA **not measured**; M18 **not measured**; B staging
physicals **not measured**; E-R07 PG17 **not measured**. No Track E
closure, integration-readiness, or production-readiness claim. Hosted
untouched (0021, 152 jobs, extraction off). §46 commits await the next
verified milestone push (push #6 covers `875b482`).

Skipped (ponytail): no PG17 run for E-R07 (control-flow fix; rides V3);
no renumbering of any migration file (central allocation owns it); no
new stop-reason plumbing into persisted batch logs (report-level only).
Risk to know: `MAX_CONSECUTIVE_TIMEOUTS=5` is a calibration gate — under
hosted contention patterns it may stop runs earlier than optimal;
reschedule semantics make that safe (later run resumes), and the
constant re-derives from hosted lock-wait data at adoption.
