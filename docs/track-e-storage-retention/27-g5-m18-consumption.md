# 27 — G5 M18 Consumption: Measured Re-Base, Capacity Arithmetic, Storage-Decision Table

**Date:** 2026-12-09. **Authority:** Track C Gate 3a S1 handoff
(2026-12-09 15:35 IST); JI-PROMPT-2026-12-08-02 Phase 4 G5 + D-2
Option A (Uzair, 2026-12-08 02:15 IST). **Source measured set:**
`S1_MEASUREMENT_REPORT.md` §8 (Track C, `track-c/c7-gate3-entry`
@ `1d8036a` local; disposable PG16.16 + PG17.12, both engines
agree; hosted **not measured**). Read directly from the C
worktree this session — handoff figures verified against §8.
**Skills read:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices,
@evidence_labelled_engineering_reports,
@integrated_state_verification.
**Status words:** pass / fail / partial / estimated / not measured /
blocked. **G5 verdict after this consumption: partial** — inputs
re-based on measured values; trigger freeze remains blocked on
Uzair's storage decision (stop-and-report triggered). B staging
physicals landed 2026-12-09 (B30) and are consumed in §7
addendum — that blocker is closed; the storage decision and
Gate 5 remain. No freeze, no closure claim.

## 1. Measured set consumed (C S1 §8, labels preserved)

| Field | Value | Label |
|---|---|---|
| Fixed, one dictionary (5 epochs) | **16.727 MiB** (alias 6.203, dictionary 4.906 incl. trigram index 3.305, mapping 2.867, weights 2.609, misc 0.140) | measured |
| Fixed, two-dictionary coexistence | **26.422 MiB** (+9.695) | measured sizes, coexistence **simulated** by v1 re-issue (v2 candidate ~2% larger, unapproved) |
| Schema-only fixed | 0.195 MiB | measured |
| Marginal s(0) / s(0.5) / s(1) | 62.1 / 129.1 (linear) / **196.12–196.77 B/job** at mean 6.03 skills/job, 52.8% eligible | measured (s(0.5) interpolated) |
| Marginal at W1 density (8.52 skills/job) | ≈251 B/job | **projection** (labelled by C; would fail ≤200) |
| GIN | 942,080 B @26,390 eligible (≈35.7 B/eligible job); churn +88.7% per 6,000-union update wave; REINDEX workspace ≈ index size | measured |
| Epoch retention | 0.522 MiB/epoch/dictionary | measured |
| Displacement @p=1 (as-built) | 10,418 / 11,079 / 10,069 / 14,528 vs ceilings 7,900 / 8,400 / 7,300 / 11,200 | **fail all** (corpus-shrink planning method; Gate 5 final authority) |
| Stop-and-report | **triggered** (fixed 16.727 > 8 MiB) | measured |

## 2. Re-base executed (supersessions, visible)

- **Superseded:** planning allowance 182 B/job + fixed warnings
  10.91/13.06 MiB (estimated, C5) — in code
  (`retention.py` SKILL_PLANNING_*), checkpoint §47, register
  D-E-22, file 25 §6.
- **Replacement (planning inputs only):** per-job planning
  **251 B/job** (W1-density projection — conservative reserve
  charge; measured s(1) 196.77 max recorded alongside); fixed
  planning **16.727 MiB central / 26.422 MiB coexistence**
  (measured as-built). Admission marginal 5,519 → **5,626
  B/posting** (measured-formula recomputation; coverage
  assertions strengthened, not weakened).
- **E-R06 guard stays armed:** `SKILL_MEASURED=False`;
  `assert_trigger_constants_freezable()` raises (post-decision
  set unselected; as-built fixed breaches D-2). Guard message
  updated to name the pending storage decision. `trigger_constants_frozen`
  remains False everywhere.
- **Verification (this session):** admission units 16/16 pass;
  `test_storage_admission_db.py` 10/10 pass on fresh disposable
  PG16 @ explicit 0026 (`g5m18_16`, harness :55436); Ruff/Mypy
  clean on changed files. Label: measured (local disposable).

## 3. Capacity arithmetic per Uzair option

Method (E Phase 0 measured inputs, corpus-shrink planning —
Gate 5 measured capacity difference remains final authority):
capacity N = (340 MiB usable − F_job − fixed_skill) / (m + s(p));
displacement = N(no matching) − N(option). Bases: as-generated
m=3,400.0 B/job, F=31.30 MiB; REINDEX-maintained m=2,725.7,
F=9.84 MiB. This formula reproduces C §4 exactly on the shared
bases (marg@340 10,069; REINDEX@340 14,528; marg@400 11,079) —
cross-checked, label: measured inputs, planning arithmetic.

### 3.1 Retained-job capacity @340 MiB usable (jobs)

| Option (fixed) | As-gen p=1 | As-gen p=0.5 | REINDEX p=1 | REINDEX p=0.5 | Label |
|---|---|---|---|---|---|
| No matching (baseline) | 95,205 | 95,205 | 127,012 | 127,012 | measured inputs |
| Status quo as-built (16.727) | 85,135 | 86,752 | 112,484 | 115,124 | measured fixed |
| Status quo coexistence (26.422) | 82,308 | 83,871 | 109,005 | 111,563 | simulated coexistence |
| **S11 artefact-residency (≈2.8)** | **89,196** | 90,890 | **117,482** | 120,240 | estimated fixed (C §7) |
| S11 + 2-epoch weights (≈1.25) | 89,648 | 91,350 | 118,038 | 120,809 | estimated fixed |
| S11 coexistence (≈5.4 = 2.8 + 2nd weights stack) | 88,438 | 90,117 | 116,549 | 119,285 | estimated fixed |
| S8-stack (≈7.87) | 87,718 | 89,383 | 115,663 | 118,378 | estimated fixed (C §7) |
| S3+S5 (9.511, reference) | 87,239 | 88,896 | 115,074 | 117,775 | measured components |

### 3.2 Displacement vs D-2 ceilings (D1 7,900 / marg@400 8,400 / marg@340 7,300 / REINDEX@340 11,200)

| Option | p=1 verdicts | p=0.5 verdicts | Label |
|---|---|---|---|
| Status quo (16.727) | **fail all** (10,418/11,079/10,069/14,528) | **fail all** (8,566/9,130/8,453/11,888) | measured (C §4) |
| Status quo coexistence (26.422) | fail all (marg@340 12,896; REINDEX 18,008) | fail all (11,334/15,449) | simulated + planning |
| **S11 (≈2.8)** | **pass all** (6,622/7,018/6,009/9,530) | pass all (marg@340 4,315; REINDEX 6,773) | estimated fixed |
| S11 + 2-epoch (≈1.25) | pass all (6,199/6,566/5,557/8,974) | pass all | estimated fixed |
| S11 coexistence (≈5.4) | pass all (marg@340 6,767; REINDEX 10,463) | pass all | estimated |
| S8-stack (≈7.87) | **fail** marg@340 (7,487 > 7,300) + REINDEX (11,350 > 11,200); fixed 7.87 ≤ 8 pass by 0.13 MiB only | pass all (5,821/8,635; S3+S5 p=0.5 pass bounds it) | estimated fixed |
| S4 ceiling amendment (16.727 kept) | fail unless ceilings move to ≥10,418/11,079/10,069/14,528 **and** fixed ceiling ≥16.727 (26.422 coexistence) | fail unless ceilings ≥8,566/9,130/8,453/11,888 | decision, not measurement |

**W1-density sensitivity (projection, s(1)≈251):** S11 p=1
fails marg@340 (7,349 > 7,300) and REINDEX (11,696 > 11,200);
S11+2-epoch p=1 passes both barely (6,904 / 11,150); S8-stack
p=1 fails (8,805 / 13,482), p=0.5 passes (6,511 / 9,762).
Label: projection — Gate 5 realized density on the admitted
corpus decides; no option's p=1 pass is density-proof except
S11+2-epoch, and that margin is thin (50 jobs on REINDEX).

### 3.3 Trigger thresholds T-S1 320 / T-S2 360 MiB

Thresholds are DB-size triggers and **do not move** under any
option (S-1 admission keys on measured `pg_database_size`);
what moves is the job-count equivalent. REINDEX basis, p=1,
including limiter reservation 9.28 MiB + staging logical peak
6.84 MiB as size terms — **superseded by §7 addendum**
(B30 measured physicals: full-run transient 10.19 MiB /
3-board concurrent 20.77 MiB; recomputed equivalents in §7.3):

| Option | Jobs at T-S1 (320) | Jobs at T-S2 (360) |
|---|---|---|
| No matching | 113,117 | 128,505 |
| Status quo (16.727) | 99,521 | 113,877 |
| S11 (2.8) | 104,520 | 118,875 |
| S8-stack (7.87) | 102,700 | 117,055 |

Headroom above T-S2 (40 MiB to the 400 budget) must absorb:
GIN REINDEX workspace ≈ index size (estimated ≈2.2 MiB at 125K
jobs / 52.8% eligible — scales with eligible corpus), epoch
publish transient (0.522 MiB/epoch retained; publish adds one
epoch before retention trim), staging concurrent peak
(**measured** B30: 20.77 MiB @3 boards — §7.4 headroom
verdict), tombstone growth to the 40 MiB
hard cap. Under S11 the GIN/epoch terms shrink or stay; under
status quo they are unchanged but start 13.9 MiB closer to the
ceiling. Gate A job-count ceilings re-derive at freeze from the
selected option's row — not before (E-R06).

## 4. Accounting without double-counting

- **Skill fixed** counted once: dictionary/alias/mapping/weights
  relation bytes (status quo/S8) **or** DB-resident weights +
  version row (S11). Under S11 the artefact bytes live outside
  the database and are **not** charged to the 400 MiB DB budget;
  artefact distribution/storage cost is a separate (small)
  operational term, not DB capacity.
- **Skill marginal** s(p) already includes the job GIN
  (≈35.7 B/eligible job inside the measured slope) — GIN is
  never added again as a separate marginal term; only its
  REINDEX workspace enters §3.3 headroom.
- **Limiter 9.28 MiB** (DEP-E-S5, accepted) covers rate tables
  only; replaced by the final-head per-relation decomposition
  at integration (file 25 §2.3 step 7) — reservation and
  measured rate bytes are the same bytes, counted once.
- **B staging** — superseded by §7 (B30 measured): physical
  peak 6.898 MiB @10k staged, full-run transient 10.19 MiB
  pre-vacuum, 3-board concurrent 20.77 MiB, retained index
  floor 1.297 MiB post-vacuum. Peak and reusable-floor are
  never both charged for the same bytes (§7.5 double-count
  check).
- **Tombstone 24/40 MiB** is a sub-budget **inside** the 400 MiB
  (0025 tables are part of measured DB size at final head).
  Reserving the full 40 MiB hard cap in a capacity scenario is
  a conservative bound, shown separately: REINDEX p=1 with
  limiter + staging-logical + tombstone-hard all reserved —
  S11 capacity 97,342 (displacement 8,081 vs the equally
  reserved no-matching base 105,423); status quo 92,344
  (13,079). Label: scenario arithmetic, not a ceiling verdict
  (D-2 ceilings bind on the §3.2 basis).

## 5. Recommendation (decision-ready; adoption is Uzair's)

**S11 artefact-residency (with 2-epoch weights retention) is
the only option that keeps every D-2 ceiling binding-feasible
at p=1** on measured density, and the only one that stays
feasible under the W1-density projection (barely). It also
passes fixed with margin (1.25–2.8 vs 8 MiB) and survives
coexistence (≈5.4 estimated). Cost (C §7, accepted as stated):
DB-side alias audit/review queries move to artefact tooling;
activation guard reads manifest counts pinned by
`build_manifest_sha256`; two-key approvals stay in DB; M22
historical-epoch security unaffected (weights/epochs stay in
DB). E adds: S11 keeps the skill fixed term out of the
admission hot path's relation set, so S-1 reconciliation
decomposition stays smaller — no E contract change needed.

- **S8-stack + p≤0.5** is feasible only by capping coverage at
  half the corpus (product-visible trade) and its fixed pass
  margin is 0.13 MiB — the unapproved v2 dictionary (+~2%)
  or one extra retained epoch erases it. Not recommended as
  the primary path.
- **S4 ceiling amendment** keeps the as-built schema but
  requires Uzair to raise every ceiling (fixed ≥16.727/26.422;
  displacement ≥14,528 REINDEX) and accepts ~10–14.5K fewer
  retained jobs at p=1 than no-matching. Available as a
  product decision; E does not recommend it while S11 exists.
- **Status quo without amendment: fail** — stop-and-report
  stands; dependent schema implementation stays stopped (C).

**Final displacement re-derivation is explicitly pending
Uzair's storage decision**, then Gate 5 realized measurement
(identical datasets/revisions/maintenance, D-2). G5 remains
**partial** until: (1) Uzair selects S11 / S8-stack+S4 /
S4; (2) C implements the selected residency and Gate 5
measures realized s(p) + fixed on the admitted corpus;
(3) ~~B staging physicals land~~ **landed (B30, §7)**;
(4) E re-runs file 25 §6.2 steps 2–7 (load measured
values, guard pass, E-R01 coverage re-proof, freeze).
Until then planning inputs in §2 bind capacity paths and
no trigger constant freezes.

## 6. What was not done / limits

- No hosted measurement (hosted quota, realized density,
  hosted λ: **not measured**).
- No C schema implementation (stopped per stop-and-report);
  no E trigger freeze; no migration authored for skill schema.
- B staging physicals: **measured** (B30, §7) — PG16 only,
  hosted not measured, PG17 sizes not run (B-recorded).
- S11/S8 fixed figures are C §7 **estimates** from measured
  components, not built schemas; S11 coexistence ≈5.4 MiB is
  E arithmetic on C components (estimated).
- Displacement uses corpus-shrink planning; Gate 5 measured
  sustainable-capacity difference is final authority (D-2).

Skipped (ponytail): no new measurement harness (C S1 set
consumed as-is); no capacity-path code beyond the constant
re-base. Risk to know: the W1-density projection makes even
S11's p=1 pass thin — if Gate 5 realized density lands at
W1 levels, S11+2-epoch is the minimum viable posture and
coverage p may still need a product decision.

## 7. Addendum — B30 staging physicals consumed (2026-12-09)

**Source:** Track B `ADDENDUM_STAGING_STORAGE.md` (B30,
2026-12-09; disposable PG16.16 @55470, chain to 0030,
10,000-posting synthetic boards; hosted **not measured**;
PG17 sizes not run — B-recorded). Read directly from the B
worktree this session; figures below verified against it.
**Supersession:** the 6.84 MiB logical placeholder (§3.3, §4,
§6, checkpoint §47, file 25 §6.3/L17) is replaced by the
measured physical terms in §7.1. What stays valid: every
§3.2 D-2 displacement verdict (staging is option-independent,
§7.2) and the §5 recommendation (**unchanged**, §7.6).

### 7.1 Measured physical terms (B30, labels preserved)

| Term | Value | Label |
|---|---|---|
| Single-board staging peak @10k | **6.898 MiB** (heap 5.586 + indexes 1.219 + generation 64 KiB) | measured |
| Logical payload @10k | 4.871 MiB (511 B/row); physical/logical 1.40× | measured |
| Full-run transient (pre-vacuum, incl. drain dead versions) | **10.19 MiB** (staged_total 10.125 + generation 0.0625) | measured |
| Concurrent peak, 3×10k boards | **20.77 MiB** (linear: 3 × 6.9) | measured |
| Retained after finalize + VACUUM | 1.297 MiB (index floor; heap → 0, fully reusable) | measured |
| Index high-water growth | 1.219 → 2.070 MiB per delete/reinsert cycle (**+0.851 MiB/cycle** @10k); 5.51 MiB after 4 abandonment cycles (≈+1.07 MiB/cycle incl. abandonment churn); plain VACUUM does not shrink indexes; REINDEX/VACUUM FULL resets to ~1.2 MiB | measured |
| Abandoned-generation orphans | pre-fix unbounded (10k rows/cycle retained); **fixed in B30** (transactional supersession delete + regression test); post-fix bounded 1 board/source; dormant-source payload retained until next run supersedes or E retention reclaims | measured (fix verified by B) |
| Storage-admission deferral | bounded **pass**: staged rows held exactly 10,000 across 5 closed-admission segments; drain resumes on reopen | measured |
| Jobs displaced (B basis 2,451 B/job) | peak 2,951 / transient 4,359 / 3-board 8,887 / floor 555 | measured basis |
| Jobs displaced (E REINDEX m+s(1)=2,922.5 B/job) | peak 2,475 / transient 3,656 / 3-board 7,452 / floor 465 | planning arithmetic on measured bytes |

B's 6.84 MiB was a logical estimate; the measured physical
peak 6.90 MiB is numerically close but compositionally
different (true logical 4.87 MiB + 40% tuple/index overhead).
The governing terms for E arithmetic are the **full-run
transient** (single board) and the **concurrent peak** —
the staging peak alone understates a full run by 3.29 MiB.

### 7.2 Concurrency assumption for trigger math

No proven scheduler concurrency bound exists in the E tree:
pg_cron is the single dispatcher and one-live-task-per-source
is enforced, but dispatch batch size is 5 (`DEFAULT_BATCH_SIZE`)
and overlapping worker invocations are not proven impossible.
**Assumption adopted:** trigger/headroom math uses the
**measured 3-board concurrent peak (20.77 MiB)** as the
planning concurrency; a 5-board sensitivity (34.62 MiB,
linear extrapolation — **estimated**) is carried in §7.4.
If integration proves an effective bound of 1 concurrent
staged board, the single-board full-run transient (10.19 MiB)
governs instead — the §7.3 table carries both so the freeze
step can select without re-derivation. B finding (operating
envelope, Uzair decision, not E's): same-company pool
≳19,318 defers staged progress permanently under the approved
12 s reserve; deferred generations retain their payloads
(bounded 1 board/source) while deferred — E retention must
treat long-deferred staging as reclaimable only via B's
supersession path, never by direct staging-table deletes
outside B's contract.

### 7.3 Recomputed capacity rows (staging peak included)

Method: §3.1 bases unchanged (REINDEX m=2,725.7, F=9.84;
s(1)=196.77); limiter 9.28 MiB and the staging term are
subtracted as size terms from the 340 MiB usable budget.
Capacity @340 MiB usable, REINDEX p=1 (jobs):

| Option | + floor 1.297 (steady) | + peak 6.898 | + transient 10.19 | + 3-board 20.77 |
|---|---|---|---|---|
| No matching | 122,943 | 120,788 | 119,522 | 115,452 |
| Status quo (16.727) | 108,689 | 106,679 | 105,498 | 101,702 |
| **S11 (≈2.8)** | **113,687** | **111,677** | **110,496** | **106,700** |
| S11 + 2-epoch (≈1.25) | 114,243 | 112,233 | 111,052 | 107,256 |

Label: measured inputs, planning arithmetic. The floor
column is the steady-state retained capacity (heap fully
reused post-VACUUM, measured); peak/transient/concurrent
columns are transient capacity while boards are in flight —
admission sees them through measured `pg_database_size`
(S-1), so no separate charge is needed in code; they bind
only the headroom check (§7.4) and Gate A job-count
equivalents.

**Displacement verdicts (§3.2) unchanged:** staging and
limiter terms are identical in the no-matching base and in
every option row, so D-2 displacement on the binding basis
does not move (corpus-shrink second-order effect only:
including both terms in both rows would *reduce* S11
REINDEX displacement 9,530 → ≈9,050 — scenario arithmetic,
not a ceiling verdict, per §4). S11/S11+2-epoch still pass
all ceilings @p=1; status quo still fails all; S8-stack
unchanged. As-generated basis spot-check (transient term):
S11 displacement 5,696 vs marg@340 ceiling 7,300 — pass,
consistent with §3.2.

T-S1/T-S2 job-count equivalents (REINDEX p=1, limiter +
staging term included; anchored to §3.3, delta −1,202 jobs
for transient, −4,998 for 3-board):

| Option | T-S1 transient | T-S2 transient | T-S1 3-board | T-S2 3-board |
|---|---|---|---|---|
| No matching | 111,915 | 127,303 | 108,119 | 123,507 |
| Status quo | 98,319 | 112,675 | 94,523 | 108,879 |
| S11 | 103,318 | 117,673 | 99,522 | 113,877 |
| S11 + 2-epoch | 103,874 | 118,229 | 100,078 | 114,433 |

Size thresholds T-S1 320 / T-S2 360 MiB **do not move**
(unchanged from §3.3); only job equivalents move, by
−1,202/−4,998 jobs vs the placeholder rows.

### 7.4 Headroom verdict (T-S2 → 400 MiB = 40 MiB)

Terms that must fit above T-S2: staging concurrent peak,
GIN REINDEX workspace (≈2.2 MiB estimated @125K/52.8%
eligible), epoch publish transient (0.522 MiB retained +
one publish epoch), tombstone growth toward the 40 MiB hard
cap (sub-budget inside 400; pressure bands pause eviction
before the cap binds capacity).

- 3-board staging 20.77 MiB leaves 19.23 MiB of the 40 MiB
  headroom — GIN workspace + epoch terms (≈2.7 MiB) fit
  with ≈16.5 MiB spare. **Pass (measured staging term).**
- 5-board sensitivity 34.62 MiB (estimated) leaves 5.38 MiB
  — GIN + epoch terms fit with ≈2.7 MiB spare, but any
  simultaneous tombstone growth toward hard cap would
  pressure admission into fail-closed deferral (correct
  S-1 behaviour, product-visible as deferred new postings).
  **Partial** — this is why the concurrency bound matters:
  proving ≤3 concurrent staged boards (or accepting
  deferral under 5-board bursts) is an integration input to
  the freeze, recorded in file 25 §6.3.
- Single-board transient 10.19 MiB: headroom ample
  (29.81 MiB spare before other terms). **Pass.**

### 7.5 Double-count check (explicit)

- **Limiter 9.28 MiB** (DEP-E-S5) covers `rate_domain` /
  `rate_reservation` relation bytes only. Staging relations
  (`ingest_staged_posting`, `ingest_generation`) are distinct
  relations (B30: "not double-counted against the 9.28 MiB
  limiter reservation"). At final head both provisional terms
  are replaced by the per-relation decomposition (file 25
  §2.3 step 7) — each relation counted exactly once.
- **Tombstone 24/40 MiB** is a sub-budget **inside** the
  400 MiB over `job_tombstone` bytes; staging bytes are not
  tombstone bytes and are never charged to the sub-budget.
  The §4 conservative scenario (limiter + staging +
  tombstone-hard all reserved) re-derives with the transient
  term: S11 capacity 110,496 − 40 MiB hard-cap reserve
  (≈14,350 jobs) ≈ 96,146 vs equally-reserved base ≈105,172
  — scenario arithmetic only, D-2 ceilings still bind on
  §3.2.
- **Peak vs floor:** the 1.297 MiB retained floor is a
  subset of the peak bytes (same index pages, retained);
  §7.3 charges one or the other per column, never both.
  Heap reuse is exact (run-2 heap peak = run-1, measured),
  so no growth term applies to heap across cycles.
- **Skill terms:** staging payloads are pre-normalization
  board payloads, not skill rows; s(p) charges only admitted
  jobs. No overlap with §4 skill accounting.

### 7.6 Verdicts after B30 consumption

- **Recommendation unchanged:** S11 (+2-epoch weights)
  remains the only option keeping all D-2 ceilings
  binding-feasible @p=1; staging physicals do not alter any
  §3.2 verdict (option-independent terms).
- **G5 verdict: still partial** — B30 closes the staging
  blocker; remaining blockers are (1) Uzair's storage
  decision, (2) C post-decision implementation + Gate 5
  realized measurement, (3) concurrency-bound proof (≤3
  boards) or accepted 5-board deferral posture at freeze.
  E-R06 guard stays armed; no trigger constant freezes.
- **E ops items registered** (checkpoint §47 addendum,
  file 25 §6.3): (a) periodic REINDEX (CONCURRENTLY where
  supported) / VACUUM FULL for staging indexes under
  approved maintenance only — growth +0.851 MiB per 10k
  cycle, unbounded without it (5.51 MiB after 4 abandonment
  cycles; ~+1.07 MiB/cycle under abandonment churn);
  suggested trigger: reindex when staging index bytes exceed
  2× the single-cycle floor (≈2.4 MiB @10k scale, scaled by
  board size) — calibration at integration, not a frozen
  constant; (b) generation-row retention (64 KiB floor,
  grows with generation count) joins E retention scope at
  integration; (c) dormant-source staged payloads bounded
  1 board/source — reclaimed via B supersession on next run
  or E retention pass under B's contract.
- **Not measured:** hosted staging behaviour, PG17 staging
  sizes, >3-board concurrency, board sizes >10k (linear
  scaling assumed from 3×10k — estimated beyond 10k/board).

Skipped (ponytail): no new E measurement (B30 consumed
as-is); no admission-code change (S-1 already keys on
measured DB size). Risk to know: if integration cannot
bound concurrent staged boards ≤3, 5-board bursts consume
nearly all T-S2 headroom and new-posting deferrals become
routine near the ceiling — a product-visible posture Uzair
should accept explicitly or bound by scheduler design.

## 8. Addendum — S11 measured set consumed (2026-12-09)

Supersession: the §1–§5 as-built figures (fixed 16.727/26.422
MiB, planning 251 B/job projection) are superseded for S11
planning by C's S11 measurement (file 30): fixed 0.625/0.633
MiB **pass**, s(1) 196.28 @5.911 **pass thin** / 232.98 @W1
**fail**, displacement **pass** all measured points.
Planning re-based to 233 B/job + S11 fixed; admission
marginal 5,598. Capacity recomputed in file 30 §3
(REINDEX transient: 114,800 @196.28 / 113,376 @232.98 /
115,117 VA). G5 remains partial: realized density + VA
decision + B37 + integrated measurement outstanding; E-R06
guard armed. The §3 option table's S11 rows are superseded
by file 30 §3; its status-quo/S8/S4 analysis stands as the
decision record.
