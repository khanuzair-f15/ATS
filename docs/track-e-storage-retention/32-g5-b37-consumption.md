# 32 — G5 B37 consumption (Track B B37 handoff, 2026-12-09 19:29 IST)

Source: B `ADDENDUM_STAGING_BOUND.md` (B37, disposable PG16
@55478, chain to provisional 0031; hosted **not measured**;
PG17 spot **not measured**). Read directly from the B
worktree; every figure below verified against it. E worktree
`repo-ji02-storage` @ `4a9cab7` at consumption start; local
commit only, no push. Status words: pass / fail / partial /
estimated / not measured / blocked.

## 1. B37 measured set (consumed)

- **Envelope (DB-enforced, global):** ≤3 concurrently admitted
  staged boards AND ≤30 MiB effective charges, enforced in
  `stage_postings` under one transaction-scoped advisory lock
  across all overlapping dispatches/workers. **Pass**
  (disposable PG16).
- **Charge:** `max(count_est × 700 B, logical_bytes × 1.40) ×
  1.47` drain factor (B30-derived: 723 B/posting physical,
  1.40 physical/logical, drain 10.125/6.898). >10k boards
  consume proportionally: 25k board charge **24.533 MiB**
  measured. Unknown-size boards reserve a 10,000-posting
  default until pagination completes.
- **Bench** (3×10k + 25k + 5k, 0.3 s apart, overlapping
  staging/persist/drains; 612 samples / 480 s; bench drain
  window accelerated to 20 s — charging behaviour identical,
  physical vacuum timing not thereby measured): peak total
  charge **29.44 MiB** (0 samples over the 30 MiB budget),
  peak boards **3**, peak staged **physical 28.297 MiB**
  (`pg_total_relation_size`, t=408 s; physical/charge 0.96;
  ≈12,100 jobs displaced transiently at B's 2,451 B/job).
- **Drain overlap:** 37 samples with drain+active charges
  coexisting; max drain charge during overlap 24.533 MiB;
  max total during overlap 29.44 MiB. Drain charges count
  against the budget for a provisional 300 s window.
- **Fairness:** FIFO held — b5k (230 deferrals) did not jump
  b25k (228 deferrals); admission order b10k-a/b/c → b25k →
  b5k. **Pass** (bench scope).
- **Crash reclaim:** sweep expired 1 dormant generation →
  superseded, staged rows deleted, drain charge **9.813 MiB**
  retained for the drain window, then release. **Pass**
  (bench + DB tests 8/8 PG16).
- **Deferral semantics:** `concurrency-deferred` (60 s bounded
  retry) distinct from B36 `oversized_blocked` — the 25k
  board's persist stop was B36's reserve bound, not a staging
  deferral; its 24.5 MiB reservation holding while blocked is
  deliberate, bounded by supersession/dormant TTL, not a leak
  (B run-2 finding, recorded).
- **Provisional constants:** drain window 300 s, dormant TTL
  3600 s (+ global cap 8 idle active generations beyond the
  board envelope). Hosted autovacuum cadence **not
  measured**; both need hosted re-measurement (ops item, §4).
- **Not measured:** hosted behaviour; PG17 spot (B records
  advisory-lock/relation-size mechanics as engine-identical —
  an assertion, not a measurement); multi-process contention
  timing beyond concurrent asyncio sessions; lone-board
  physical peak above 25k postings (see §3 residual).

## 2. G5 criteria 7/8 update (D-E-25 criteria; checkpoint §50, D-E-28)

| # | Criterion | Status after B37 | Basis |
|---|---|---|---|
| 7 | Integrated limiter + staging + retention storage | **partial** — staging component **pass** (disposable, bounded); integrated candidate **not measured** | Staging now bounded + measured under the envelope (28.297 MiB physical peak); limiter 9.28 MiB provisional counted once (DEP-E-S5, distinct relations — no double-count); retention terms measured in E phases. The integrated-schema per-relation decomposition (§6.3 step 7) still executes only on the integration candidate |
| 8 | Global concurrency + aggregate dormant-generation bounds | **partial** — **pass** at disposable PG16 scope; PG17/hosted **not measured** | DB-enforced global envelope (not per-worker): 0/612 samples over budget, peak boards 3, FIFO held, crash reclaim pass, dormant bound = TTL 3600 s + cap 8 idle generations + drain-charge conversion. Provisional drain/TTL constants and PG17/hosted scope keep the criterion partial |

All other criteria unchanged from file 30 §1 (1 pass,
2 partial, 3 pass, 4 partial, 5 pass disposable,
6 pass local / hosted not measured). **G5 verdict: partial.**
E-R06 guard stays armed; no trigger freeze.

**Staging freeze term (supersession visible):** the freeze
arithmetic now charges the **measured bounded physical peak
28.297 MiB**. Superseded for freeze math: B30's 20.77 MiB
3-board observation and 27.21 MiB rapid-cycle figure — both
were unbounded-admission observations, never bounds (B37
states this explicitly); they remain visible in file 27 §7
as measurements. The 30 MiB charge ceiling is **not** the
freeze term (B37: use the measured physical peak); charge
headroom at bench peak was 0.56 MiB, physical sat 1.143 MiB
below the charge peak.

## 3. Capacity recomputation with the bounded staging term

Method unchanged (file 30 §3): capacity =
(340 MiB usable − limiter 9.28 − staging − skill fixed
0.625) / (m + s(1)), p=1; m = 2,725.7 REINDEX-maintained /
3,400.0 as-generated B/job (Phase 0 measured). All figures
**estimated** (arithmetic on measured inputs). VA 188.25 is
C's measured encoding delta; the final VA Gate 5 set is not
yet accepted (D-E-27), so the VA column is a scenario, not
an acceptance result.

REINDEX-maintained, p=1, staging = **28.297 MiB bounded
peak**:

| s(1) scenario | Capacity @340 usable | vs 20.77 unbounded row (file 30) |
|---|---|---|
| 196.28 (measured @5.911) | **108,303** | −2,701 |
| 232.98 (measured W1) | **106,959** | −2,668 |
| 188.25 (VA @W1 scenario) | **108,601** | −2,709 |

As-generated, p=1, bounded staging: 87,996 / 87,107 /
88,193 (same s(1) order).

Trigger job-equivalents (REINDEX; size thresholds T-S1
320 / T-S2 360 MiB unchanged): @320 MiB → 101,125 /
99,871 / 101,404; @360 MiB → 115,480 / 114,047 / 115,798.

**Headroom vs T-S2 (pass, estimated arithmetic):** the
bounded peak is charged inside the 340 MiB usable basis, so
at sustainable capacity the modelled total (retained +
limiter + staging peak + skill fixed) is 340 MiB by
construction — 20 MiB below T-S2 (360) and 60 MiB below the
400 MiB hard budget. The previous 5-board sensitivity
(34.62 MiB estimated, 5.38 MiB spare, partial) is
**superseded**: offered concurrency beyond the envelope now
defers (FIFO) instead of staging — bench evidence: 5 boards
offered, peak boards 3, 0 over-budget samples. S-1 admission
keys on measured DB size, so staging bytes are already
inside the size signal; the freeze term reserves room for
them, it does not add a second charge (no double-count:
limiter = rate relations only; staging relations distinct;
tombstone 24/40 MiB sub-budget separate; floor 1.297 MiB is
a subset of peak pages, never charged alongside the peak).

**Residual — lone oversized board (estimated, not
measured):** a lone board larger than the envelope is
admitted on an empty system and peaks at its own transient;
28.297 MiB does not bound it. At B's measured ≈723
B/posting physical + 1.47 drain pricing, a hypothetical
50k-posting lone board estimates ≈34.5 MiB staged physical
and ≈50.7 MiB drain-priced transient (**estimated**,
scaled from B30/B37 measured ratios; no such board was
benched). The 25k bench board (24.533 MiB charge) stayed
inside the envelope. Integrated re-measurement must either
bench the largest in-scope board class or record the
B36-oversized disposition boundary as the operative bound;
until then the freeze term carries this named residual.

## 4. Ops items (registered; nothing executed hosted)

1. **Drain window 300 s / dormant TTL 3600 s — hosted
   re-measurement registered.** Both are provisional local
   values tied to an autovacuum-horizon assumption; the
   bench's 20 s accelerated drain validates charging
   behaviour, not physical vacuum timing. Closes by hosted
   measurement at the hosted-adoption prompt (autovacuum
   cadence + relation-size decay after drain deletes);
   constants re-derived if hosted cadence differs. Blocks:
   activation, not the disposable-scope freeze arithmetic.
2. **Index high-water maintenance — trigger retained,
   recalibration not measured.** B37 leaves B30's index
   high-water retention unchanged (+0.851 MiB per 10k
   cycle; 5.51 MiB after 4 abandonment cycles) and reports
   no index/heap split for the 28.297 MiB bench peak, so B
   data does **not** support a numeric recalibration of the
   existing trigger (>2× single-cycle floor ≈2.4 MiB @10k
   scale, approved maintenance only). Registered instead:
   record staging index bytes separately at integrated
   re-measurement and recalibrate the trigger from that
   split. Generation-row retention (64 KiB floor) and
   dormant-source payloads (≤1 board/source via B
   supersession) remain E ops scope as before. No hosted
   REINDEX/VACUUM FULL authorized.
3. **Dormant aggregate bound (design + bench):** idle
   generations capped at 8 beyond the board envelope, TTL
   3600 s, expiry converts reservation → drain charge →
   release; crash-reclaim measured (9.813 MiB drain charge,
   1 generation). Aggregate dormant physical bytes are
   bounded by the envelope + drain charges by construction;
   a multi-generation dormant stress at integrated scale is
   **not measured**.

## 5. Migration allocation note (B37 → 0032 at B merge)

B37's migration is provisional `0031_staging_bound`
(down 0030) in the B staging-bound worktree; B36's
`0031_partitioned_dedup_proto` holds provisional 0031 in
the B limiter worktree — a real collision (both files read
back this session). At B merge, B37 renumbers to
**`0032_staging_bound`** (down_revision → B36's 0031).
Central final allocation (E 0026 first, file 25 §2.2 rule):
the B block grows from five to seven migrations — finals
0027 limiter, 0028 enrichment, 0029 cluster fix, 0030 WAL
opt, 0031 staged ingestion, **0032 B36 partitioned dedup,
0033 B37 staging bound**; D/F/C blocks shift +2 from the
previous table (D 0034/0035, F 0036/0037 + mf4 0038, C
0039/0040, subject to the existing conditional skips).
File 25 §2.2 table updated; the allocation rule, not the
numbers, is binding; no unilateral renumbering before
central allocation. B37 up/down/re-up verified PG16 by B;
PG17 chain verification rides §2.3 V1 on the integrated
candidate (**not measured**).

## 6. Remaining G5 blockers (complete list)

1. **C VA measured set** (D-E-27): VA implementation +
   physical-cost verification at both densities + M24
   re-verification; G5 marginal criterion (#2/#4) partial
   until accepted. Gate 5 realized density is final
   authority for the 200 B/job ceiling.
2. **E-R01 re-proof** (file 30 §5 procedure, frozen): runs
   on the final schema (VA encoding + B37 envelope) on
   PG16+PG17; acceptance coverage ≥1.0× both engines.
   Not executed.
3. **Integrated re-measurement:** per-relation storage
   decomposition at final head (criterion 7 closure),
   Gate C matrix rewired to integrated B code, final
   migration chain V1 (incl. B36/B37 renumbered chain on
   PG17), lone-oversized-board peak (§3 residual),
   staging index split for ops-trigger recalibration,
   collection re-measure in frozen PYTHONPATH scope.
4. **Hosted scope (not measured, activation-gated):**
   drain/TTL re-measurement, hosted quota accounting,
   W1–W17 latency. None blocks the disposable-scope freeze
   arithmetic; all block activation claims.

Freeze sequence unchanged: C VA set → capacity recompute
(this file's bounded-staging table is the staging input) →
E-R01 re-proof → §6.2 freeze only if every binding
criterion passes. B37 consumption (this file) completes
the staging input; it does not by itself close G5.

## 7. What was not done

- No E code change (S-1 already keys on measured DB size;
  B37 is B-owned code, consumed as measurement).
- No new E measurement run; B37 figures consumed as-is
  after read-back against the B addendum.
- No trigger freeze; E-R06 guard armed; G5 partial.
- No push (push #9 manifest scope extended in its note
  only; issue remains separately approved).
- Hosted figures, PG17 B37 spot, integrated candidate:
  **not measured**.

**Supersession (2026-12-09, E-R09, file 33):** §3's
capacity arithmetic omitted the Phase 0 fixed
job-related overhead F_base. Corrected REINDEX
peak-sustainable capacities: **105,219 VA scenario**
(was 108,601), 104,930 @196.28, 103,628 @232.98;
trigger equivalents VA 98,022 @320 / 112,416 @360.
B37 measured set, criteria verdicts, staging freeze
term, and displacement cross-checks in this file
stand; only the capacity/trigger arithmetic is
superseded (file 33 §3, D-E-29, checkpoint §51).

Skipped: independent E re-bench of the B37 envelope (B's
612-sample bench + 8/8 DB tests are the measured basis;
E re-running them would duplicate, not verify). Risk to
know: the 28.297 MiB freeze term is a bench peak under a
20 s accelerated drain window on PG16 — integrated and
hosted peaks may differ; the lone-oversized-board residual
(§3) is estimated, and if the largest real board exceeds
~28k postings its transient, not 28.297 MiB, governs.
