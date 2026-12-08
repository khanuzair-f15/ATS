# Gate 2B strict dispatch-spacing verification (JI-PROMPT-2026-12-08-01, Decision 4)

## Verdict summary

Reservation spacing does **not** prove strict HTTP transport spacing.
Admission slots were exact in every run, but actual server-received
HTTP gaps fell below the nominal 1.0 s strict spacing in **10 of 132
measured gaps (7 below nominal−5 ms)**, worst observed gap **0.9336 s**
(max shrink 66 ms). Violations concentrate in delayed-dispatch,
process-stall and simultaneous-wake-up conditions, but also occurred
once under plain 4-worker concurrency (PG17, 0.9409 s). A harness-level
candidate fix (enforce spacing + 30 ms margin) eliminated violations
in the delayed-dispatch scenario at a ~3% throughput cost on strict
domains; it is proposed with evidence, not implemented.

Three classifications are kept separate throughout, per M28:
**(a) database admission correctness**, **(b) measured HTTP dispatch
pacing**, **(c) residual distributed races**. No guaranteed maximum
race window is claimed from these measurements.

## Method

- Disposable local PostgreSQL 16.16 (port 55446) and 17.12 (55447),
  migrated to `0026_limiter`; worktree HEAD `31a6412`. Hosted NOT
  measured. VM load during runs 2.7–7.6 (recorded per run in
  `spacing_results.json`); runs are contended-cell measurements.
- Two loopback HTTP sinks (ports 18081/18082 = distinct hosts) record
  server-side receive timestamps (monotonic clock) — the primary
  transport evidence. A recording client transport timestamps send
  initiation (secondary).
- Strict domains: host + platform at rate 1.0 rps, burst 1,
  `min_spacing_s = 1.0` (plus one 0.1 rps / 10 s domain scenario);
  source domains non-binding (100 rps, concurrency 4) so the strict
  shared domains are the constraint under test. Requests go through
  the production `ConnectorContext` distributed path (manual redirect
  loop, tenacity retries, `public_read=True` where retries must
  engage, matching production connectors).
- Admission correctness is checked from `rate_reservation.dispatch_at`
  values of dispatched/completed reservations after each scenario.
- Violation = consecutive server-receive gap < nominal spacing
  (reported both raw and with a 5 ms tolerance).

## Per-scenario results

| Scenario | Runs | Sends | Min receive gap | Gaps < nominal | Admission slots min gap |
|---|---|---|---|---|---|
| 1 Concurrency 4w×5, strict 1 s | PG16 ×2, PG17 ×1 | 20 each | 1.0022 / 1.0034 / **0.9409** | 0 / 0 / 1 | 1.0000 all |
| 1b Concurrency 2w×2, strict 10 s | PG16 ×1 | 4 | 10.0028 | 0 | 10.0000 |
| 2 Delayed dispatch 0.5 s stall | PG16 ×1 | 9 | 0.9877 | 2 | 1.0000 |
| 2 Delayed dispatch 2.0 s stall | PG16 ×2, PG17 ×1 | 9 each | 0.9887 / **0.9336** / 0.9995 | 1 / 1 / 1 | 1.0000 all |
| 3 SIGSTOP 2.5 s mid-flight | PG16 ×2, PG17 ×1 | 6 each | 0.9893 / 0.9836 / 0.9998 | 1 each | ≥1.0000 |
| 4 Cooldown-release wake-up, 6w | PG16 ×2 | 12 each | 0.9752 / 1.0052 | 1 / 0 | 1.0000 |
| 5 Claim loss | PG16 ×1 | 2 (+1 suppressed) | 2.0074 | 0 | 2.0158 |
| 6 Retries 429 + 5xx | PG16 ×1 | 4 | 1.0046 | 0 | 1.0325 |
| 7 Redirects same/cross host | PG16 ×1 | 3 + 2 | 1.0347 (sink1), 4.098 (sink2) | 0 | 1.0066 |
| 2 + margin 30 ms (fix experiment) | PG16 ×1 | 9 | 1.0906 | 0 | 1.0300 |
| 2 + margin 100 ms (fix experiment) | PG16 ×1 | 9 | 1.1052 | 0 | 1.1000 |

Aggregate strict-1 s runs (excluding margin experiments and the 10 s
domain): 132 gaps, 10 below nominal, 7 below nominal−5 ms. Violating
gaps: 0.9336, 0.9409, 0.9752, 0.9836, 0.9877, 0.9887, 0.9893, 0.9956,
0.9995, 0.9998. Median gaps stayed 1.009–1.073 s.

## (a) Database admission correctness — PASS in all scenarios

- Reservation slot gaps never below nominal (min 1.0000 s at 1 s
  spacing, 10.0000 s at 10 s spacing) across concurrency, stalls,
  wake-ups, retries, redirects, claim loss.
- Delayed dispatch: stalled workers' reservations expired and
  re-reserved (readmits = 1 per worker in the 2.0 s scenario;
  admissions 4, dispatches 3 per worker) — the ordering-preserving
  late-dispatch rule and the `last_dispatch_at` spacing recheck both
  engaged; no slot was double-spent.
- Claim loss: `StaleWorker` raised, fenced worker sent nothing
  (sends stayed at baseline 1), reservation `cancelled`,
  `stale_fences = 1`; replacement worker dispatched normally.
- Retries: 429 set a shared cooldown (`cooldowns_set ≥ 1`); retry
  sends re-entered admission (4 sends for 2 logical requests).
- Redirects: same-host hop re-admitted (sink1 gaps 1.0347/1.0664);
  cross-host hop admitted against sink2's domain (sink2 gap 4.098 s
  from prior sink2 traffic).

## (b) Measured HTTP dispatch pacing — FAIL (strict spacing not held at transport)

Server-received gaps below nominal occurred in scenarios 1 (PG17
run), 2, 3 and 4. The shrink is bounded in these runs (≤66 ms) but
nonzero and recurring: 10/132 gaps. Scenarios 1b, 5, 6, 7 held
spacing in the runs measured. Plain concurrency held on PG16 (2 runs)
but not PG17 (1 run), so the failure is not confined to injected
faults.

## (c) Residual distributed race — mechanism identified

`_revalidate` stamps `last_dispatch_at = clock_timestamp()` and
commits; the HTTP send happens afterwards (acquire yields →
ConnectorContext logging/request build → httpx transport → socket).
Dispatch marks are therefore spaced ≥ nominal, but each worker's
mark-to-send latency differs (scheduling, GC, lock waits, VM
contention). Receive gap = mark gap + (next worker's mark-to-send
latency − previous worker's). Whenever a worker's send lags its mark
by more than the following worker's lag, the transport gap shrinks
below nominal — by up to the lag differential (66 ms observed here;
no maximum is guaranteed, and hosted jitter is not measured). Stalls
and wake-up bursts widen the lag differential, which is why scenarios
2–4 fail most often. This is a check-to-send race inherent to
marking dispatch in the database before the send; reservation spacing
alone cannot close it.

## Candidate fix (harness-level experiment, not implemented)

Enforce `min_spacing + margin` for strict domains. With margin
30 ms, the 2.0 s delayed-dispatch scenario produced min gap 1.0906 s,
0 violations (margin 100 ms: 1.1052 s, 0 violations). Cost: strict
domains run at spacing+margin (≈3% throughput loss at 30 ms on a 1 s
domain; the margin experiment also spaced admission slots by the
margin — a dispatch-only margin would need a small code change in
`_revalidate`'s spacing recheck and would keep slot throughput).
Margin sizing should come from measured mark-to-send lag
differentials at the target environment; 30 ms covered this cell's
observed 66 ms worst shrink only because slot spacing also grew —
a dispatch-only margin must exceed the lag differential, so ≥100 ms
is the safer starting point for 1 s domains, to be re-measured
hosted. Alternative considered: post-send anchoring (update
`last_dispatch_at` to the actual send timestamp after dispatch) —
closes the race more directly but adds a write per dispatch and
still leaves a window for a worker that stalls between send and
anchor update; not experimented here.

**Recommendation:** adopt a dispatch-spacing safety margin for
strict minimum-spacing domains (dispatch-only, in `_revalidate`),
sized from hosted mark-to-send measurements, and re-run this harness
hosted before claiming strict upstream spacing. Until then, strict
domains should be described as reservation-spaced with measured
transport shrink, not strict-spaced.

## Reproduction

```
# disposable PG16 on 55446 (su pguser; initdb/pg_ctl), createdb jobindex_b2s
JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex@127.0.0.1:55446/jobindex_b2s alembic upgrade 0026_limiter
JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex@127.0.0.1:55446/jobindex_b2s \
PYTHONPATH=<worktree>/src python spacing_harness.py            # all scenarios
python spacing_harness.py 2b 2m                               # delayed dispatch ± margin
```

## Skipped / not measured

- Hosted (Supabase/Vercel) transport spacing and mark-to-send lag —
  not measured; local margins do not transfer automatically.
- PG17 full matrix (only scenarios 1, 2b, 3 spot-checked).
- Post-send anchoring fix variant (proposed, not experimented).
- Multi-host clock skew (single VM; DB and clients share a clock —
  hosted multi-instance skew remains an additional race term).
- One discarded run: pg16_run2 scenario 2b initially ran without the
  delay hook (harness class-split bug, since fixed and rerun);
  excluded from `spacing_results.json` and noted there.
