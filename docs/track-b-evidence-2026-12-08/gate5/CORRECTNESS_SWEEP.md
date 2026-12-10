# Workstream B — Correctness Review Sweep (B65)

**Date:** 2026-12-10 · **Prompt:** JI-PROMPT-2026-12-08-01, overnight
directive §6 · **Base:** `track-b/gate2-limiter-2026-12-08` lineage,
worktree `track-b-gate5` @ `de1dd84` (B63) + B65 changes.
**Environments:** disposable PG16.15 (`:55521`) + PG17.12 (`:55561`),
chain to `0033_lone_reservation_token`. Hosted NOT measured.
**Load note:** sibling workstreams held loadavg ≈18 on 1.5 CPUs
during verification; two pre-existing timing tests fail under this
load on unmodified code too (proven by stash re-run, §4).

Method: code review of every §6 area against current code + existing
tests, then targeted adversarial tests
(`tests/db/test_correctness_sweep_db.py`, 8 tests) for the gaps.
Each defect below was reproduced pre-fix, root-caused, fixed with
the smallest change, and re-verified. Permanent IDs
`PERF-2026-12-10-NN`.

## 1. Defects found and fixed

### PERF-2026-12-10-01 — Crash-orphaned dispatched reservation leaks its concurrency slot forever

`_revalidate` increments `rate_domain.inflight`; only
`_finish(dispatched=True)` decrements it. `prune()` expired only
`reserved` rows. A worker crashing between dispatch and finish left
the reservation `dispatched` and the slot consumed permanently —
for `max_concurrency=1` source domains, every later revalidation
returned `retry` until deadline: the source was permanently
blocked. Reproduced: second acquire raised `DeadlineExceeded`
with `inflight=1` leaked.

**Fix:** `DISPATCH_TTL_S = 120` (dispatches are bounded by the 15 s
task budget). `_expire_stale_dispatched` expires dispatched
reservations older than the TTL and returns their slots
(`GREATEST(inflight-n, 0)`); called from `prune()` (global) and
from the cap-blocked revalidation path (overlapping domains, then
rows re-read). A merely-slow worker past the TTL loses only slot
accounting; its `_finish` floors at 0 and no-ops. Regression:
`test_dispatched_crash_inflight_heals`.

### PERF-2026-12-10-02 — Revalidation could dispatch before `dispatch_at` under app/DB clock skew

`acquire()` sleeps on the app clock until `dispatch_at`;
`_revalidate` checked expiry, claim, cooldown, spacing and
concurrency but never `now >= dispatch_at`. An app clock ahead of
the DB woke early and dispatched before its slot — token-bucket
bunching (min-spacing domains were protected by the spacing
check). Reproduced by direct early revalidation returning
`dispatch`.

**Fix:** DB-authoritative check `now < dispatch_at → retry`, with
the retry sleep set to the DB-derived remainder (a duration, so
skew cannot distort it; the fixed 50 ms floor could overshoot the
≤50 ms grace window and force expiry churn — observed 18 readmits
in `test_overlapping_domains_zero_violations` before the precise
sleep, 3 under load after). Regression:
`test_revalidate_no_early_dispatch`.

### PERF-2026-12-10-03 — 429 cooldown landing inside the strict-spacing margin hold did not stop the send

Dispatch is marked, then the send is held up to 0.25 s for the
spacing margin. A cooldown recorded by another worker during that
hold was never re-checked: the send proceeded inside a known
upstream cooldown. Reproduced with poll-synchronized cooldown
landing inside the hold.

**Fix:** after the hold, `_cooldown_active` re-checks the permit's
domains; if cooled, `_abort_dispatch` expires the reservation,
returns the inflight slot, and `acquire` re-reserves (admission
then prices the cooldown). Residual race: a cooldown committing
after the re-check but before the send (sub-millisecond window,
M28 — no guaranteed maximum race window is claimed). Regression:
`test_cooldown_during_margin_hold_blocks_send`.

### PERF-2026-12-10-04 — Greenhouse closure path lacked the C-4 mass-closure guard

Generic `_evaluate_closures`: when closable jobs exceed
`max(10, ceil(0.5 × live_before))`, only absences confirmed by a
previous consecutive complete run close; the rest stay STALE.
`persist_greenhouse_posts` closed every `job_closure_candidates`
member immediately. Reproduced: 25 candidates of 30 live, prior
complete run before `stale_since_at` → Greenhouse closed 25,
generic semantics defer all 25. (Completeness gating itself was
equivalent: persist runs only on `listing_complete`, and the view
requires stale >72 h + a confirming complete run.)

**Fix:** identical guard in the Greenhouse path (`live_before`
counted before absences are applied; same threshold, same
`prev_complete_at > stale_since_at` confirmation rule).
Equivalence evidence: `test_greenhouse_mass_closure_guard_defers_unconfirmed`
(0 closed) and `test_greenhouse_mass_closure_guard_allows_confirmed`
(25 closed when a prior run confirms). This closes the PERF-04
"closure equivalence verification" remainder at local level;
D's integrated Step 6 re-run (G8) remains.

### PERF-2026-12-10-05 — Enrichment aged tier ordered by lifetime admissions: unbounded wait under churn

`_CLAIM_SQL` ordered aged tasks by `admissions_total` before
`created_at`. A low-counter source's continuously-produced aged
tasks indefinitely preceded an older task from a high-counter
source; the wait was bounded only by the lifetime counter gap
(reproduced: quiet task unclaimed after 30 rounds against a
1000-admission gap). Real coupling (each fetch increments the
counter) bounds it in practice, but the bound grows with system
age.

**Fix:** within the aged tier, oldest first (`created_at` ASC via
CASE); fresh tasks keep round-robin by `admissions_total`. Wait
for an aged task is now bounded by the number of older aged
tasks. Regression: `test_enrichment_claim_bounded_under_churn`
(quiet task claimed at index ≤3). The limiter's `_HEAD_CHECK_SQL`
retains admissions-first within its aged tier: limiter waiters
are deadline-bounded (rejected consuming nothing), so the harm
is bounded; recorded as reviewed, not changed.

## 2. Areas reviewed with no new defect (evidence)

| Area | Verdict | Basis |
|---|---|---|
| Limiter admission (atomic multi-domain, M24) | PASS (local) | `_admit_once` deadline-check-before-write; existing suite 40/41 + gate5 6/6; 2 load flakes pre-existing (§4) |
| Transport spacing | PASS (local) | B6 margin+anchoring; `test_strict_spacing_*`; PERF-10-02/03 fixes above |
| Shared cooldowns | PASS (local) | full Retry-After persisted (86,400 s sanity cap); `test_long_retry_after_shared_domain_composition` + new `test_waiter_sleeping_when_cooldown_lands` |
| Retry handling | PASS (local) | tenacity retries re-enter `_do_request_distributed` → re-admission per attempt; `test_retry_re_admits_and_429_cooldown` |
| Redirect host attribution | PASS (local) | per-hop `acquire(current_url)`; 429 attributed to hop host; cross-origin credential strip (hostname-based; same-host different-port keeps credentials — noted, hostname is the attribution unit in `host_of` for default ports); `test_redirect_hop_re_admits_new_host`, `test_public_read_3xx_passthrough_and_cross_origin_rules` |
| Claim fencing | PASS (local) | limiter `StaleWorker` on claim loss at revalidation; staged `_lock_generation` (state + token + latest-generation); `test_stale_worker_fencing`, `test_interruption_continuation_and_fencing` |
| Persistent pacing | PASS (local) | `next_slot_at`/`last_dispatch_at` persisted; `test_restart_no_fresh_burst` (load-flaky assertion origin, §4) |
| Fairness/aging (limiter) | PASS (local) | total-order head check (no cross-domain deadlock: same order on every domain); `test_round_robin_fairness` |
| Adaptive sizing | PASS (local) | `choose_segment_size` largest-feasible search, T=S conservative, fail-closed `None`; pairs = 1/(1−density) ≡ N/distinct; B20/B25 benchmarks |
| Staged persistence | PASS (local) | atomic segment+checkpoint (SIGKILL-verified B19); new `test_concurrent_same_token_segments_no_duplicates` |
| Generation fencing | PASS (local) | superseded generations fenced; B30 cleanup; `test_superseded_generation_staged_rows_cleaned` |
| Idempotent retries | PASS (local) | segment state filter + checkpoint; continuation test |
| Complete-generation closure proof | PASS (local) | proof = pagination_complete ∧ pending=0 ∧ blocked_reason IS NULL ∧ seen+rejected=total_expected; `test_incomplete_generation_never_closes` |
| Canonical integrity | PASS (local) | 0028 deferred trigger; B54 `_apply_partition` collision fix; convergence 7/7 PG16+PG17 |
| Conflict-free dedup | PASS (local) | B35 partition; 0.85 retained; adversarial + convergence suites |
| Greenhouse closure equivalence | PASS (local, post-fix) | PERF-10-04; dedup shared `_assign_dedup`; completeness gate equivalent; G8 integrated re-run remains |
| Enrichment convergence | PASS (local, post-fix) | PERF-10-05; 11/11 conformance; budget-stop attempts unchanged |
| Oversized-pool liveness | PARTIAL | B36 blocking + explicit coverage limitation verified; partitioned relief gated on B53 reserve (flag OFF) — single-component oversized closure limitation returns with B53 |
| Storage admission | PASS (local) | B37 envelope + B49/B55 E S-1 contract, lock order 1→4, cadence refresh; storage suites |
| Abandoned-generation reclamation | PASS (local) | B30 supersession cleanup + B55 20-deferral/3,600 s sweep; `test_superseded_generation_staged_rows_cleaned`, storage-coord suite |

## 3. Verification runs (B65)

- Sweep suite: **8/8 PG16** (`test_correctness_sweep_db.py`).
- Regressions PG16: ratelimit+gate5+walopt+provisioning 49 passed,
  2 failed (both pre-existing load flakes, §4); greenhouse +
  enrichment + staged + ingestion-generic **50/50**.
- PG17 spot: see §5.
- Ruff clean on touched files; mypy: only the 2 pre-existing
  Greenhouse union-attr errors.

## 4. Pre-existing load flakes (not B65 regressions)

Loadavg ≈18 on 1.5 CPUs (sibling overnight workstreams).
`test_overlapping_domains_zero_violations` (admissions 11–26 vs 8:
wake lateness >1 s crosses the next slot → expiry/readmit cascade)
and `test_restart_no_fresh_burst` (elapsed 0.689 s vs ≥0.8 s: the
first acquire consumes ≥0.11 s under load; slot spacing itself is
preserved) both fail identically with B65 changes stashed.
Disposition: re-verify at the integration gate under controlled
load (consistent with B29/B42/B44 records). No assertion weakened.

## 5. PG17 spot

Sweep suite **8/8 PG17.12** (`:55561`, chain to 0033) plus
enrichment claim-order + ratelimit gate5 spot 14/15 in the first
combined run — the single failure was the margin-hold test's
cooldown landing after the recheck under load (the inherent M28
race, not the defect); the test is now validity-gated on DB
timestamps and passes on both engines.

## 6. Remaining blockers / integrated+hosted remainders

- PERF-2026-12-07-06/07/08 closures still require integrated
  Step 6 + hosted re-measurement (unchanged).
- PERF-2026-12-08-02/-03/-04: D's integrated re-runs G6/G7/G8.
- Oversized single-component liveness: B53 decision packet.
- `note_rate_limited` returns the uncapped Retry-After for caller
  deferral while persistence caps at 86,400 s (Decision 3 sanity
  cap): a >1-day upstream Retry-After would let other workers
  dispatch after 1 day. Recorded PARTIAL; changing the cap is a
  policy decision, not taken here.
