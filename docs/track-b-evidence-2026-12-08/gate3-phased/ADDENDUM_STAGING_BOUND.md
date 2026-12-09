# B37 — Global byte-aware staging concurrency bound

JI-PROMPT-2026-12-08-01; Uzair Decision 3 via Track E (2026-12-09).
Disposable PG16 @55478, chain to 0031. Hosted NOT measured.

## Design

Global (DB-enforced) envelope over all overlapping dispatches and
workers, enforced inside `stage_postings` under one transaction-
scoped advisory lock (`pg_advisory_xact_lock(hashtext(
'jobindex:staging_bound'))`, acquired before the generation row
lock; the persist path never takes it, so no lock cycle exists).

- **Envelope:** at most 3 concurrently admitted staged boards AND
  a 30 MiB global byte budget on effective charges.
- **Byte-aware charge:** per generation,
  `charge = max(count_est x 700 B, logical_bytes x 1.40) x 1.47`.
  700 B/posting and the 1.40 physical/logical ratio derive from
  B30 (physical peak 6.898 MiB @10,000 ≈ 723 B/posting; logical
  4.871 MiB). The 1.47 drain factor is B30's full-run transient
  (10.125 MiB) over its peak (6.898 MiB): the reservation prices
  the drain-phase physical peak up front. `count_est` uses
  `total_expected` when known (whole-board reservation), refined
  by actual staged payload sizes (`pg_column_size` + page JSON);
  unknown-size boards reserve a 10,000-posting default until
  pagination completes. A board >10,000 postings therefore
  consumes proportionally more budget (25k ≈ 24.5 MiB charge).
- **Drain accounting:** finalization and supersession delete
  staged rows, but deleted rows hold physical space until vacuum.
  The reservation converts to a drain charge (recomputed from
  actual payloads at finalization) for a provisional 300 s drain
  window (autovacuum horizon assumption, labelled provisional);
  drain charges count against the byte budget. Expired drains
  release lazily in the admission sweep. B30's 27.21 MiB
  rapid-cycle measurement stays visible: it is an observation
  under unbounded admission, not a bound this envelope claims;
  the enforced envelope is 30 MiB of charges (see measured
  physical peaks below for the charge↔physical relationship).
- **Idempotent reservations:** the charge is recomputed from the
  board estimate and stored on the generation row — retries,
  page replays and claim reclamation (resume reassigns the claim
  token, reservation carries over) never double-reserve.
- **Crash safety:** a crashed worker's reservation is held by its
  generation; dormant expiry (idle > 3600 s provisional TTL, plus
  a global cap of 8 idle active generations beyond the board
  envelope) supersedes it through the B30 cleanup path (staged
  payloads deleted, generation row retained as audit, reservation
  converts to drain charge, then releases at drain expiry).
- **Fairness:** initial admission is FIFO by first-deferral stamp
  (`admission_requested_at`); a younger board cannot jump an older
  waiting board. Admitted boards grow ahead of unadmitted ones;
  the oldest admitted board may grow past the envelope as a
  progress backstop (bounded by its own board transient), so two
  admitted boards cannot stall each other. A lone board larger
  than the envelope is admitted on an empty system (peak = its
  own transient, reported for E G5) — no permanent starvation.
- **Deferral semantics:** `StagingDeferred` with reason
  `concurrency-deferred` and a bounded 60 s retry cadence,
  surfaced through `IngestionResult.retry_after_seconds` —
  distinct from B36 oversized-pool blocking. No staging deletion
  occurs outside finalization/supersession (incl. dormant expiry,
  which follows supersession semantics).

Migration `0031_staging_bound` (provisional, down 0030): adds
`reserved_bytes`, `admission_requested_at`, `admission_deferrals`,
`drain_until`, `last_progress_at` + two partial indexes.
Up/down/re-up verified PG16.

## Verification

Unit/DB tests (`tests/db/test_staging_bound_db.py`, 8/8 PG16,
scaled budgets): board cap + byte budget; proportional charge for
a 250-board; FIFO (younger waiting board blocked behind older);
retry storm (10 concurrent attempts → one reservation, rows staged
once); crash/dormant reclaim (expire → superseded, rows deleted,
drain charge, then release); drain-phase charging (new board
deferred until drain expiry); lone oversized board progresses;
charge arithmetic. Existing staged suite 8/8 PG16 (no regression).
Ruff clean (1 pre-existing models finding); mypy clean on
staged.py (2 pre-existing Greenhouse union-attr errors untouched).

Full-scale bench (`staging_bound_bench.py` →
`staging_bound_results.json`): boards 3x10k + 25k + 5k created
0.3 s apart, staging+persisting concurrently with overlapping
drains; charges and physical sizes sampled every 0.5 s.

Results (612 samples over 480 s; bench drain window accelerated
to 20 s — policy constant, charging behaviour identical):

| Measure | Result |
|---|---|
| Admission order | b10k-a (2.1 s), b10k-b (3.3 s), b10k-c (4.5 s), b25k (435 s, 228 deferrals), b5k (437 s, 230 deferrals) — FIFO held: b5k did not jump b25k |
| Peak total charge | 29.44 MiB (budget 30 MiB); **0 samples over budget** |
| Peak boards | 3 |
| Peak staged physical (`pg_total_relation_size`) | **28.297 MiB** at t=408 s (3x10k fully staged, persisting) — inside the 29.44 MiB charge envelope (physical/charge 0.96); ≈12,100 jobs displaced transiently at 2,451 B/job |
| Drain overlap | 37 samples with drain+active charges coexisting; max drain charge during overlap 24.533 MiB (b25k supersession drain while b5k active); max total during overlap 29.44 MiB |
| b25k (>10k gating) | admitted only after the three 10k boards finalized and their drains expired; charge 24.533 MiB (proportional); then persist stopped `oversized_blocked` at n_pool=25,000 (B36 reserve bound, distinct from staging deferral) and was superseded (B36 disposition simulation), converting to drain charge |
| Crash reclaim | sweep expired 1 dormant generation → superseded, staged rows deleted, drain charge 9.813 MiB retained for the drain window |

Two bench runs preceded this one and are recorded honestly:
run 1 (300 s drain window) verified the same admission behaviour
(3x10k admitted at 29.4 MiB charges, b25k/b5k deferred behind
drain charges) but its crash epilogue staged without deferral
handling; run 2 exposed the B36 coupling — a persist-blocked
25k board holds its 24.5 MiB staging reservation (correct
accounting: payloads retained), so queued 10k boards wait behind
it under strict FIFO until supersession/expiry. Persist
deferrals now bump `last_progress_at` so an actively-retried
blocked generation is not dormant-expired; the reservation
holding is deliberate and bounded by supersession or claim
abandonment (dormant TTL), not a leak.

## For Track E G5

- Enforced staging envelope: ≤3 boards, ≤30 MiB effective
  charges (drain-inclusive pricing). Measured physical peak
  under the envelope: **28.297 MiB** (3x10k concurrent,
  ≈12,100 jobs displaced transiently) — use this measured peak
  as the G5 staging term, not the 30 MiB charge ceiling, and
  not B30's unbounded-admission observations (20.77 MiB 3x10k,
  27.21 MiB rapid-cycle) as bounds. A lone board larger than
  the envelope peaks at its own transient (25k ≈ 24.5 MiB
  charge; physical scales ~723 B/posting + drain churn).
- Drain window (300 s) and dormant TTL (3600 s) are provisional
  local values; hosted autovacuum cadence is NOT measured and
  both need hosted re-measurement before activation.
- Index high-water retention (B30) is unchanged by this bound;
  periodic REINDEX/VACUUM FULL remains an E ops item.

## Skipped / not checked

Hosted behaviour (not measured, per scope); PG17 spot (advisory
lock + relation-size mechanics engine-identical; recorded
honestly); multi-process worker contention beyond concurrent
asyncio tasks on separate sessions (the bound is DB-enforced, so
process count does not change semantics; contention timing at
hosted scale unmeasured).
