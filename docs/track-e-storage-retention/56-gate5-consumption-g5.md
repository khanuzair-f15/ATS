# 56 — G5 consumption of C Gate 5 handoff: density-guarded storage freeze

**Date:** 2026-12-11. **Candidate:** `repo-integration-candidate`
(local HEAD `5f93b86`; code tree = preserved `78f52bdb` /
`cb674a54` plus this file's commits). **Input:** Track C
`E_HANDOFF_GATE5.md` + `GATE5_PERF_STORAGE_REPORT.md` +
`gate5_results_pg16/17.json` (worktree `track-c-gate5perf`,
disposable PG16.16+PG17.12, migrated schema on the integrated
chain; hosted **not measured**). **Freeze prerequisites on the
candidate (file 52):** E-R01 pass, E-R08 pass, E-R09 equation
pass, E-R10 pass (combined peak 134.03 MiB < 400 MiB), drift
pass, retained-event basis pass, maintenance pass. **Skills
read:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices,
@evidence_labelled_engineering_reports,
@integrated_state_verification.
**Status words:** pass / fail / partial / estimated /
not measured / blocked.

## 1. The density question, settled from binding text

**Question:** does the 200 B/job ceiling bind at every density,
or at realized density?

**Answer: at realized density — pass (guarded freeze, §3).**

Binding text, verbatim substance:

- D-E-25 (Uzair, Decision 4): criterion 2 is "marginal B/job
  **at realized density**"; criterion 4 is the "independent
  200 B/job limit"; "**realized >200 fails (4) regardless**"
  (file 06, D-E-25; file 30 §1 criterion 4: "Criterion fails
  if **realized density** >≈6.18 without VA adoption").
- D-2 (D-E-14): Gate 5 admitted-corpus realized density is the
  final authority for the marginal ceiling; stop-and-report on
  breach.
- C Gate 5 (RM-C-G5-03): "the ceiling binds only if realized
  admitted-corpus density exceeds ≈10.2."

Density 12.013 skills/job (s(1)=215.22/216.01, **fail** vs 200)
is a **sensitivity density above every realized-density basis
Gate 5 measured** (5.916 measured, W1 8.497 projection basis).
It therefore does not fail criteria 2/4 as written. Hosted
admitted-corpus density is **not measured** (extraction off,
152 hosted jobs), so the freeze is supportable only with a
density guard that keeps the charge valid as density moves and
fails closed before the ceiling can be breached silently (§3).
The 1.63 B/job headroom under the prior 189 charge is **not
spent**; the frozen charge rises to 194 (§3).

## 2. Per-criterion verdicts (D-E-25 eight criteria)

| # | Criterion | Verdict | Evidence (Gate 5 handoff unless noted) |
|---|---|---|---|
| 1 | Fixed overhead, normal + coexistence | **pass** | 0.711 MiB / 0.719 MiB vs ≤8 MiB (11.3× margin), both engines. Registry ≈80 B/ID cumulative; full 11,952-ID projection ≈1.1 MiB (estimated) still passes |
| 2 | Marginal B/job at realized density | **pass (guarded)** | s(1)=163.84 worst @5.916; 187.37/182.26 @W1 8.497; packed worst 193.92 — all ≤200 at realized densities. Hosted density not measured → density guard (§3) is a freeze condition |
| 3 | All four D-2 displacement ceilings | **pass** | All regimes × p∈{0,0.5,1} pass; tightest W1 p=1: 5,804/6,147/5,180/8,425 vs 7,900/8,400/7,300/11,200 |
| 4 | Independent 200 B/job limit | **pass (guarded)** | Binds at realized density (D-E-25, §1). Packed W1 worst 193.92 ≤200 (margin 6.08). Sensitivity 12.013 fails (215.22) but is above realized basis; guard fails closed at ≈9.43 packed-basis density |
| 5 | Matching correctness / coverage / latency | **partial** | Correctness **pass** (shape A ≡ Python reference, determinism, VA round-trip, recompute-restore). Coverage **pass** (shape A exact default; B conditional). Latency **partial**: as-migrated `security_barrier` view path **fails** W1 rows/buffers (RM-C-G5-01); V2 direct path passes rows, fails buffers on common classes; V4 narrow table measured as buffers remediation. Adoption is a Step 6 / Uzair serving decision (§5) |
| 6 | Artefact loading / integrity / runtime | **pass** (local) | Bundle 1.544 MiB gz9; cold load+verify→first lookup median 638 ms raw (contention-labelled); SHA-pin fail-closed. Hosted/Vercel cold start **not measured** |
| 7 | Integrated limiter + staging + retention storage | **pass** | Candidate E-R10 (file 52): combined peak 134.03 MiB < 400 MiB; limiter 9.28 MiB counted once; C E-R10 terms reconciled in §4 without material change |
| 8 | Global concurrency + dormant-generation bounds | **pass** | ≤2 concurrent match executions (advisory locks, measured immediate rejection of 3rd); pointer flips single-transaction; dormant cost bounded to {current, predecessor} artefacts + ≈200 B/epoch audit rows + registry growth (≈80 B/ID) |

**Seam DEP-E-I7:** X1–X14 38/38 both engines on the Gate 5
basis; candidate real-persist-path re-proof already pass
(file 52). **Pass.**

**G5 overall: partial** — solely on criterion 5 latency
adoption (§5). All storage criteria (1–4, 7, 8) pass; the
storage freeze below is therefore executed, and G5 completion
awaits the serving-path decision. No storage constant depends
on that decision except under V4 adoption, which would reopen
criteria 2/7 measurement (§5).

## 3. Freeze executed: final constants + density guard

Implemented in `src/jobindex/db/retention.py` (this commit):

- `SKILL_MEASURED=True`, `SKILL_BYTES_PER_JOB=194`
  (= ceil of packed W1 worst 193.92; eligibility-basis worst
  187.37 recorded). `SKILL_PLANNING_BYTES_PER_JOB=194`.
  The prior 189 charge and its 1.63 B/job headroom are
  superseded, not spent: the packed basis exceeded 189 by
  4.92 B/job (RM-C-G5-04), so the frozen charge covers the
  binding measured worst.
- Fixed: central `int(0.711 MiB)`, coexistence
  `int(0.719 MiB)` (Gate 5 measured; supersedes 0.625/0.633).
- Admission marginal: 7,934 → **7,941 B/posting**
  (ceil((2026+194+771+416)×1.55)+256+2,404). The +5 B/job
  charge increase only raises E-R01 coverage; file 52's E4
  proof at 7,934 remains valid as a lower bound.
- **Density guard:** `skill_density_charge_bytes(d)` =
  max(194, ceil(120.48 + 8.43·d)) — C's three-density fit
  (slope 8.43 B/job per skill/job; s(1)=200 at ≈10.21 on the
  eligibility basis) shifted to the packed basis (+6.55 B/job
  at W1). `AdmissionConfig.skill_density_per_job` defaults to
  the W1 basis 8.497 (densest realized-density basis measured;
  hosted density not measured). Effective charge escalates
  with measured density: 194 @≤8.497, 197 @9.0, 200 @9.43,
  201 @9.44. Above ≈9.43 skills/job the conditioned charge
  exceeds the D-2 ceiling and
  `assert_trigger_constants_freezable` raises (fail-closed
  stop-and-decide; new skill population must not be admitted
  under a breached ceiling pending Uzair's decision on the
  RM-C-G5-03 options, §5).
- **E-R06 disarmed via the intended mechanism:**
  `assert_trigger_constants_freezable()` passes on the frozen
  measured set; `trigger_constants_frozen=True` in the status
  snapshot. The guard re-arms automatically: any config with
  measured density above the cap, bytes >200, or fixed >8 MiB
  raises. Trigger constants T-S1 320 MiB / T-S2 360 MiB /
  tombstone 24/40 MiB are unchanged (no threshold relaxed).

**Boundary verification (pass, this session):** unit suite
`tests/test_admission_units.py` 28/28 (incl. new
`test_skill_density_guard_boundaries`: floor at 5.916/8.497,
197 @9.0, 200 @9.43, 201 @9.44, 222 @12.013, guard raises at
12.013, passes at 8.497); DB suites
`test_storage_admission_db.py` + `test_lone_board_admission_db.py`
20/20 PG16.16 and 20/20 PG17.12 on fresh disposable databases
migrated explicitly to `0045_c_epoch_suspect_atomicity`
(harnesses pg16-fresh:55436 / pg17-fresh:55437, read back);
Ruff + Mypy clean. One constant-tracking assertion updated
(527,310 → 528,085) to the frozen 194 charge — strengthened,
not weakened. Environment: NO_PROXY sanitized; superuser test
role for schema administration only (admission paths verified
non-superuser in §60/file 45; unchanged by this freeze).

## 4. Capacity + combined-peak reconciliation

Authoritative equation (files 33/36/42), delta-anchored at the
file 42 central (core 2,725.7 + skill s + m_event 1,884 +
prefix 100 B/job; fixed terms unchanged except skill fixed):

| Basis | s(1) | Skill fixed | Capacity (jobs) | Label |
|---|---|---|---|---|
| 189-charge basis (file 42) | 189 | 0.625 MiB | **57,649** | estimated (standing) |
| Gate 5 measured W1 | 187.37 | 0.711 MiB | 57,650 | estimated (+1: the 1.63 B/job headroom is offset by +0.086 MiB fixed — not spent) |
| Frozen 194 charge | 194 | 0.711 MiB | 57,572 | estimated (−77 vs standing; conservative freeze basis) |
| Gate 5 @5.916 density | 163.84 | 0.711 MiB | 57,928 | estimated |
| Conservative E-R11 scenario | — | — | **53,464** | estimated (Uzair Decision 3; 194-basis ≈53,409) |

Low/high churn (file 42): 76,061 / 32,654 on the 189 basis;
Gate 5 inputs move these by <0.2% (estimated). **Planning
posture: 57,649 central estimated stands; 53,464 remains the
conservative planning scenario.** Neither is guaranteed
production capacity; hosted density/churn not measured.

**Combined peak with C's E-R10 terms (estimated
reconciliation; no re-run — terms immaterial):** file 52 peak
134.03 MiB @40,875 jobs. C terms: epoch publish ≈2.4 KB WAL
(negligible); GIN churn REINDEX workspace ≈ GIN size
(4.57 MiB @125K) + post-restore GIN growth +1.09 MiB @125K;
dictionary-flip stale-mark WAL 560 MB @125K is WAL throughput,
not `pg_database_size` growth. Scaled to capacity:
134.03 × 57,649/40,875 ≈ 189.0 MiB + 4.57 + 1.09 ≈ **194.7 MiB
< 400 MiB** (estimated). The 266 MiB headroom absorbs the C
terms without re-measurement; E-R10 verdict unchanged
(**pass**). A concurrent-scripts combined run remains
available at Step 6 if Uzair wants measured (not estimated)
confirmation.

## 5. Decision packet (only items needing Uzair)

1. **Criterion 5 serving path (RM-C-G5-01)** — G5 completion
   blocker. Options priced by C: (a) V2 only (rows pass,
   buffers fail on common classes); (b) V2+V4 move (buffers
   pass with rare kept on V2; storage net must re-verify —
   V4 as copy adds 140.71 B/job, as move nets against current
   `job.skill_ids` heap + job GIN 4,538,368 B @125K; adoption
   reopens criteria 2/7 measurement and the frozen charge);
   (c) V2 + buffers-criteria amendment; (d) V3 barrier removal
   (F-owned). C recommends (b) measured at Step 6. Until
   decided, the as-migrated view path fails W1 rows/buffers —
   matching must not activate on it.
2. **RM-C-G5-03 density options** — dormant unless hosted
   realized density exceeds ≈9.43 (guard trip). Priced:
   (a) displacement re-derivation at measured s (capacity
   ≈57,324 estimated at s=215.22 — but criterion 4 still
   fails; curing it needs a D-2 ceiling amendment, Uzair-only);
   (b) drop occ evidence for low-value occurrences (saving in
   C report §1 decomposition; correctness cost: union
   recompute loses those occurrences); (c) narrower union
   encoding (unmeasured design change). No action unless the
   guard trips; hosted density measurement at extraction
   activation is the tripwire input.
3. **Dictionary activation** remains blocked (DO NOT ACTIVATE;
   reviewers unconfirmed) — unchanged, separate decision.

## 6. Status

- G5 storage freeze: **pass** — constants frozen, E-R06
  disarmed via guard mechanism, density guard fail-closed.
- G5 overall: **partial** (criterion 5 latency adoption only).
- E-R06: disarmed (re-arms automatically on guard breach).
- Capacity posture: 57,649 central estimated; 53,464
  conservative scenario stands.
- Hosted: not measured (density, latency, cold start).
- Preservation: rides next batch (local commits only).
- Skipped: combined-peak re-run with C scripts (terms
  immaterial vs 266 MiB headroom; arithmetic labelled
  estimated); full regression (affected suites only —
  admission units + admission/lone DB suites both engines).
