# E-R08 — Lone oversized-board admission vs the 400 MiB contract (B43)

JI-PROMPT-2026-12-08-01; Uzair via Track E (2026-12-09).
Disposable PG16 @55480, chain to 0031. Bench `er08_bench.py` →
`er08_results.json`. Hosted NOT measured. No code change in B43;
this is a verification + boundary report. No envelope or ceiling
change is adopted.

## Question

B37 admits a lone board larger than the 30 MiB staging envelope
on an empty staging system, and lets the oldest admitted board
grow past the envelope (progress backstop). Can either path
bypass the overall 400 MiB safety contract?

## Verdict (summary)

- **Envelope:** yes, by design. Lone admission exceeds the
  30 MiB charge envelope for boards >30,570 postings (charge
  boundary), and the growth backstop exceeds it for
  underestimated boards. Measured exceedances below.
- **400 MiB contract:** not bypassed at the measured corpus
  (~103 MiB resident delta), but **bypassable in accounting
  terms**: staging admission never consults resident corpus or
  DB size (`_admit_staging` checks charges only; the storage-
  admission seam gates persist-time new postings, not staging).
  If the resident corpus sits at Track E's cap implied by the
  G5 staging term (400 − 9.28 limiter − 28.297 staging =
  362.4 MiB), a lone board above ~40k postings pushes the total
  past 400 MiB. Supported-size boundary and alternatives below;
  relief requires Uzair/E decision — none adopted here.
- **Processing boundary (today):** boards whose same-company
  pool exceeds ~18,298 stage safely but cannot persist
  (reserve-infeasible; B36/B42 partitioned-dedup relief
  pending). All tasked classes (25k–100k) are in that regime:
  staging is bounded and reclaimable, persistence is explicitly
  blocked, nothing overruns.

## S1 — Lone classes on empty system

Charge = max(count×700 B, logical×1.40)×1.47 (1,029 B/posting).
Physical staged peak ≈ 769–773 B/posting (heap+indexes);
DB transient ≈ 770–778 B/posting (persist never runs, so no
drain-down update churn; the 1.47 drain factor in the charge is
conservative for this path, physical/charge ≈ 0.75).

| Board | Charge MiB | vs 30 MiB envelope | Staged physical peak MiB | DB peak MiB (empty baseline 9.8) | WAL during staging MiB | Persist |
|---|---|---|---|---|---|---|
| 25,000 | 24.533 | −5.467 (inside) | 18.438 | 28.108 | 20.665 | deferred (n_pool 25,000; reserve 15.97 s) |
| 40,000 | 39.253 | **+9.253** | 29.406 | 39.085 | 33.103 | deferred (24.79 s) |
| 60,000 | 58.880 | **+28.880** | 44.102 | 53.804 | 50.171 | deferred (36.56 s) |
| 100,000 | 98.234 | **+68.234** | 73.328 | 83.124 | 83.656 | deferred (60.09 s) |

Persist deferral is explicit per invocation
(`no feasible segment fits reserve/deadline/memory`, n_pool and
reserve_s reported). Finding: the blocked reason is
invocation-level only — the generation row persists no blocked
flag/reason (state stays `staging`, reservation held,
`last_progress_at` bumped so dormant expiry does not reclaim an
actively-retried blocked generation). Disposition remains
supersession or claim abandonment (dormant TTL), as B37 recorded.

Retries/crashes on the oversized path (every class):
- Page replay: 0 rows added, charge unchanged (idempotent).
- 5-way concurrent replay storm: all succeed, single charge
  (no double-reservation).
- Crash (idle past dormant TTL): sweep supersedes, staged rows
  deleted, reservation converts to drain charge at full value
  (e.g. 98.234 MiB at 100k), releases after drain expiry.
  Reservations are bounded at one charge per generation.
- Post-vacuum: heap truncates to 0; staged **indexes retain a
  high-water mark** sized by the largest board ever staged
  (25k→3.398, 40k→5.352, 60k→7.992, 100k→13.203 MiB). This
  retained index space is inside the measured peaks above, but
  persists after drain release until REINDEX (Track E ops item,
  B30/B37).

WAL generated during staging (83.656 MiB at 100k) is recycled
disk outside `pg_database_size`; hosted disk accounting must
carry WAL separately (not measured hosted).

## S2 — Drain overlap

- 10k board finalizes (59 segments); drain charge 9.813 MiB
  live, staged physical 9.180 MiB retained pre-vacuum.
- 40k board's first admission attempt during the drain:
  **deferred** (`concurrency-deferred`) — the lone-board
  exception does not fire while any drain charge is live.
- After drain expiry (simulated elapse, labelled), 40k stages
  with A's dead rows still unvacuumed: staged physical peak
  29.633 MiB (vs 29.406 MiB for 40k alone — heap reuse makes
  the overlap cost ≈0.23 MiB here), DB 67.444 MiB including A's
  resident jobs (job table 17.305 MiB). Persist deferred
  (pool 40k).
- Superseding the 40k board converts its reservation to a
  39.253 MiB drain charge; a 5k board defers behind it, then
  stages and finalizes (13 segments) after drain expiry.
  Safe deferral and eventual progress verified.

## S3 — Unknown-size boards

- **Declared 5k, delivers 40k (alone):** charge refinement
  tracks actuals exactly at every 5k checkpoint
  (4.907 → 9.813 → 14.720 → 19.627 → 24.533 → 29.440 →
  34.347 → 39.253 MiB); growth past the envelope proceeds via
  the oldest-admitted backstop with zero deferrals; final
  exceedance +9.253 MiB. Persist explicitly blocked
  (n_pool 40,000). No overrun beyond the board's own transient.
  Note `total_expected` remains 5,000 on the generation, so
  the complete-generation proof (seen == total_expected) would
  also fail closed at finalization — incomplete-generation
  closure protection intact.
- **Declared 5k→40k with a 10k competitor admitted:** mid-state
  charges 14.720 MiB (2 boards). A grows to 40k; total charge
  reaches **49.067 MiB (+19.067 over envelope)** — the backstop
  is the exceedance mechanism. Staged physical at grown point
  33.680 MiB (A 40k + B 5k rows), DB 43.546 MiB — physical
  stays ≈0.69× charges. B's growth attempt while A is
  oversized: **deferred** (B is not the oldest admitted).
  After A is superseded and its drain expires, B completes
  staging and finalizes (56 segments). Eventual progress
  verified; the envelope exceedance is bounded by the growing
  board's own charge + already-admitted charges.
- **Unknown total (None), delivers 25k:** initial reservation
  is the 10k default (9.813 MiB); charge grows with seen count
  past 10k (14.720 @15k, 19.627 @20k, 24.533 @25k). Persist
  blocked explicitly. Underestimation is caught by refinement
  in all modes; admission re-evaluates every page.

## S4 — Resident corpus + 100k lone board

Corpus seeded by finalizing four 10k boards (distinct
companies): DB 112.608 MiB total (delta 102.812 MiB over the
9.796 MiB empty baseline; job 57.617 + occurrence 24.547 MiB;
staged index high-water 2.555 MiB retained from corpus cycles).

100k lone board staged against the corpus (0 deferrals):

| Measure | Value |
|---|---|
| Charge | 98.626 MiB (+68.626 over envelope) |
| Peak staged physical | 73.398 MiB (heap 60.109 + indexes 13.289) |
| Peak DB size | **183.452 MiB** |
| Transient delta over corpus | 70.844 MiB (742.9 B/posting DB delta) |
| Headroom vs 400 MiB after 9.28 MiB limiter reservation | **207.268 MiB** |
| Persist | deferred (n_pool 100,000; reserve 60.09 s) |
| Post-supersede drain (pre-vacuum) | DB unchanged 183.452 MiB (rows deleted, space retained) |
| Post-vacuum | DB 123.319 MiB; staged heap 0; index high-water 13.266 MiB retained |

Global accounting at measured corpus: resident 112.608 +
staging transient 70.844 + limiter reservation 9.28 =
192.732 MiB ≤ 400 — **inside contract with 207.268 MiB
headroom**. Index high-water (13.266 MiB) is inside the
transient peak, not additive.

## Supported-size boundary

Two distinct boundaries; the binding one today is processing:

1. **Processing boundary: pool ≤ ~18,298** (1.25×(1+0.00047N)=12;
   B36). Above it, boards stage and block explicitly; they do
   not persist or finalize until partitioned-dedup relief
   (B42) lands. All S1 classes exceed it.
2. **Storage boundary (lone staging transient):**
   N_max(corpus) = (400 − corpus − 9.28) MiB / 742.9 B
   (measured DB-delta B/posting; S1 empty-system transient
   770 B/posting is the conservative figure — boundary values
   below use 742.9 and would shrink ~4% at 770):

   | Resident corpus (total DB) | N_max lone board |
   |---|---|
   | 112.6 MiB (measured) | ~392,500 |
   | 320 MiB (T-S1 region) | ~99,800 |
   | 362.4 MiB (E cap implied by 28.297 staging term) | **~40,000** |

   At the E-cap corpus, a 60k lone board (transient ≈44.2 MiB
   at 770 B/posting) totals ≈362.4 + 44.2 + 9.28 ≈ 415.9 MiB
   **> 400**; 100k totals ≈445 MiB. Admission performs no
   resident-corpus check, so this exceedance is reachable
   whenever corpus growth (gated at persist time by E storage
   admission) fills to its cap while a >40k board stages.
   The 30 MiB envelope does not bound this path; the G5
   staging term (28.297 MiB) does not cover lone transients
   above ~38k postings.

## Alternatives (reported, not adopted)

1. **Storage-aware lone cap (smallest change):** admit a lone
   oversized board only if its charge fits
   400 − measured resident footprint − 9.28 − margin;
   otherwise defer with an explicit storage-blocked reason
   (distinct from concurrency deferral) and bounded cadence.
   Needs a resident-footprint source of truth shared with
   Track E (storage_budget_state) and a margin decision.
2. **Partitioned staging tranches:** stage+persist in
   envelope-bounded tranches, deleting staged rows between
   tranches. Only reduces the peak if tranches persist — which
   requires B42 partitioned dedup for pools >18,298. Staging-
   only tranches do not reduce the peak.
3. **E-side accounting alignment:** G5 staging term becomes
   max(28.297 envelope peak, lone-transient cap) and the
   corpus cap drops accordingly; or E pre-staging admission
   (already coordinated in Decision 4) prices the lone board
   before staging begins.

No silent ceiling increase: envelope (30 MiB), reserve ceiling
(12 s), and budget (400 MiB) are unchanged by B43.

## Incidents

VM restart interrupted run 1 during S1-100k staging; PG crash
recovery completed (8054 buffers), partial scenario discarded,
bench resumed from checkpointed results (S1 25k/40k/60k from
run 1; all other scenarios from the resumed run, same code and
chain). Drain-window elapse in S2/S4 was simulated by updating
`drain_until` (policy constant; charging behaviour identical,
labelled). Regression suites: `test_staging_bound_db.py` +
`test_staged_db.py` 16/16 PG16 after truncating bench residue
(first run 15/16 — the S4 superseded generation's live drain
charge polluted the board-cap test; test-isolation artefact,
not a code regression; B43 changes no code).

## Skipped / not checked

Hosted behaviour (not measured, per scope); PG17 spot
(advisory-lock + relation-size mechanics engine-identical,
recorded honestly); multi-process contention beyond concurrent
asyncio sessions; boards >100k (boundary is arithmetic from
measured B/posting, labelled estimated); drain churn for a
persistable oversized board (none exists until B42 — the
1.47× B30 drain factor remains the planning figure for that
future path); WAL disk footprint on hosted storage.
