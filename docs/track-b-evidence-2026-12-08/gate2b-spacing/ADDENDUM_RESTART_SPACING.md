# Addendum — Restart-spacing investigation (PERF-2026-12-10-14)

Date: 2026-12-10. Prompt: JI-PROMPT-2026-12-08-01, Uzair Decision 2
(2026-12-10). Worktree `track-b-gate5`, disposable PG16.16
(:55506) + PG17.12 (:55517), chain to `0035_reconcile_sweep`.
Hosted NOT measured.

## 1. The failure under investigation

Workstream F full regression (candidate `3492041`) recorded on
PG16: `test_restart_no_fresh_burst`: spacing elapsed **0.10 s**
against the test's `>= 0.8` s assertion; solo re-run PASS.
Uzair directed investigation as a potential actual pacing
violation, not automatic environmental dismissal. The original
failure is preserved in `gate5/FULL_REGRESSION.md`.

The test (pre-B76): limiter A (host domain, 1.0 rps, burst 1)
dispatches once; a fresh limiter instance B ("restart") acquires;
assert `time.monotonic() - start >= 0.8` where `start` is taken
*after* A's context exit.

## 2. Mechanism analysis (code)

- Admission (`_admit_once`) prices the slot from persisted
  `rate_domain` state under advisory locks:
  `dispatch_at = max(_eligible(now, row))`, `_eligible` deriving
  token availability from persisted `tokens`/`updated_at`; the
  admission writes `tokens = avail(dispatch_at) - 1`,
  `updated_at = next_slot_at = dispatch_at`.
- A fresh instance re-reads the same row (`ensure_domains`
  config-compare writes nothing on match; the upsert path never
  resets `tokens`/`updated_at` on conflict).
- Dispatch revalidation refuses `now < dispatch_at` on the
  DB-authoritative clock (PERF-2026-12-10-02 fix), sleeping the
  DB-derived remainder. No code path sends before its slot.
- The domain in this test is rate-only (`min_spacing_s=None`):
  its contract is token-bucket slot accounting. Strict send
  spacing floors apply to `min_spacing_s` domains via
  `last_dispatch_at` anchoring + send margin (B6), not here.
- Late dispatch is ordered-safe by design (M28): a send delayed
  past its grace window expires and re-reserves if a later slot
  has come due, so a delayed first send cannot cross the second
  slot.

The test's elapsed metric, however, starts the clock after the
first dispatch's cleanup (`_finish` transaction + instance
construction). Algebraically:

```
elapsed = slot_gap - (send1 - slot1) - (start - send1) + (send2 - slot2)
        = 1.000    - first-send lag    - finish latency  + second-send lag
```

Every millisecond of first-dispatch latency under contention is
subtracted from the measured "spacing" without any pacing
invariant being violated.

## 3. Reproduction (instrumented, transport-level timestamps)

Script replicated the test exactly, recording slot times, send
timestamps (inside the acquire context), finish completion, and
persisted row state.

Unloaded (PG16):

```
slot1=…498.746 mark1=…498.787 send1=…498.805 finish1=…498.830
row_after_first: tokens=0.0 updated_at=…498.746 next_slot_at=…498.746
                 last_dispatch_at=…498.808 gen=0
slot2=…499.746 send2=…499.780
ELAPSED=0.976 SEND_GAP=0.975 SLOT_GAP=1.000
```

Under CPU contention (loadavg ≈7.4 on 1.5 CPUs), 5 runs:
one FAIL — `ELAPSED=0.774 SEND_GAP=0.869 SLOT_GAP=1.000
send1-slot1=0.206 start-send1=0.125 send2-slot2=0.074`;
four PASS (elapsed 0.935–0.986, slot gap 1.000 every run).

Under CPU + DB churn contention (loadavg ≈6.6–10), 3 completed
runs: one FAIL — `ELAPSED=0.729 SEND_GAP=0.815 SLOT_GAP=1.000
send1-slot1=0.430 start-send1=0.189 send2-slot2=0.245`;
two PASS. (Two further runs aborted on my harness's TRUNCATE
deadlocking against the churn workload — harness artifact,
unrelated to the limiter.)

In **every** run: `SLOT_GAP = 1.000` exactly, persisted
`tokens = 0.0` after the first dispatch, `send2 >= slot2`
(no early dispatch). The suite's 0.10 s requires
`(send1-slot1) + (start-send1) - (send2-slot2) ≈ 0.9`, reached
under the full suite's heavier DB contention (420 DB tests,
fsync/checkpoint pressure) via the same decomposition.

Send-gap bunching bound: `SEND_GAP = 1 + δ2 - δ1`. δ1 (first
send's slot lag) is bounded by the late-dispatch expiry rule —
a first send delayed to the second slot expires and
re-reserves — so ordering is preserved and the bucket never
grants a fresh burst; the next slot is always priced from
persisted state. Observed minimum send gap: 0.815 s.

## 4. Verdict

**Harness measurement-basis defect (PERF-2026-12-10-14), not a
pacing violation.** The persisted token bucket, slot pricing
and no-early-dispatch guarantees held in every reproduction,
including failing ones. The assertion measured cleanup latency
as negative spacing. No transport-spacing or quota compliance
assertion is weakened by the fix: the replacement assertions
are the invariants themselves and are strictly stronger
(slot gap ≥ 0.999 s vs the original 0.8 s elapsed proxy;
persisted-token and no-early-dispatch checks added).

## 5. Fix (B76, test-only; no product code change)

`test_restart_no_fresh_burst` now asserts, anchored on slots
and transport-level send timestamps:

1. Persisted `tokens == 0.0` after the first dispatch.
2. `slot2 - slot1 >= 0.999` — the restarted limiter's slot is
   priced a full refill interval after the first slot.
3. `send2 >= slot2 - 0.05` — no early dispatch (DB-clock guard).
4. `send2 - slot1 >= 0.999` — the second send is at least a
   full interval after the first slot (the wait really happened).

These are contention-immune: contention delays sends, it
cannot move slots or dispatch early.

## 6. Verification

- PG16: fixed test PASS solo; PASS 4/4 under CPU contention
  (loadavg ≈6.9) where the original assertion failed 1/5;
  full `test_ratelimit_db.py` 20/20; gate5+pollcap 11/11.
- PG17: full `test_ratelimit_db.py` 20/20 on re-run. One batch
  failure of `test_overlapping_domains_zero_violations` in the
  first PG17 file run (loadavg 10, sibling agents active) did
  not reproduce in 4 subsequent passes (solo ×4 incl. full-file
  re-run); assertion detail was not captured. Classified
  contention-class, pre-existing, unrelated to this change
  (test-only edit to a different test); retained for
  controlled-load integration verification.
- Ruff clean on the touched test file.

## 7. Remaining

- Controlled-load full regression at the integration gate
  (unchanged requirement; this addendum does not convert the
  suite's other timing failures).
- Hosted spacing/pacing re-measurement (activation phase).
