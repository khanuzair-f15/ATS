# 34 — VA final consumption + E-R01 re-proof (2026-12-09)

Track E, JI-PROMPT-2026-12-08-02, G5. Consumes Track C VA FINAL
handoff (`E_HANDOFF_FINAL.md` @ `49d9674`), E-R09 capacity
reconciliation (file 33), and Decisions 3+4 measurements
(file 36, checkpoint §54: retained change_event 363.2 B/event;
m_event central 2,143 B/job). Worktree
`repo-ji02-storage`, branch `ji-2026-12-08-02-storage-retention`;
local commits `4fa63f9` (VA re-base) + `9b0150d` (E-R01
correction #2). No push in this task. Hosted state untouched
(0021, 152 jobs, extraction off). Every figure below is labelled
pass / partial / estimated / not measured; disposable evidence
never reads as hosted acceptance.

## 1. G5 criteria 2 + 4 → pass (measured disposable)

C VA final set (disposable PG16+PG17, C commit `49d9674`):

- Fixed 0.625 MiB, coexistence 0.6328 MiB — pass (≤8 MiB).
- Marginal s(1) 159.42/159.25 B/job @5.911 skills/job,
  188.25/188.42 @W1 8.494 — pass (≤200 B/job both densities,
  both engines).
- Displacement PASS all four D-2 ceilings (W1 p=1
  5,806/6,148/5,177/8,430 vs 7,900/8,400/7,300/11,200).
- Lossless round-trip ~55k rows, union 0 mismatches/50k,
  ranking parity identical, 9/9 malformed rejected, M22/M23
  intact; latency parity (VA background-only); churn heap
  lower, WAL +2.2 MB @5.911 / −0.24 @W1 (mechanism not
  isolated — Gate 5 flag, C-owned).

G5 criterion 2 (marginal at realized density) and criterion 4
(independent 200 B/job): **pass on the measured disposable
set**, with the binding condition recorded in code and here:
**Gate 5 realized-density measurement on the admitted corpus
remains the final authority** (D-2). If Gate 5 s(1) exceeds
200 B/job or displacement breaches a ceiling, stop-and-report;
no silent relaxation. Criteria 1, 3, 5, 6 stand as recorded
in file 30 (pass disposable; hosted latency not measured).
Criteria 7 + 8 remain **partial** (E-R08 B-side integration +
E-R10 integrated re-measurement). G5 overall: **partial**.

## 2. Re-base (commit `4fa63f9`)

- `SKILL_PLANNING_BYTES_PER_JOB` 233 → **189** (ceil of C VA
  final W1 s(1) 188.42; 5.911-class 159.42 also passes).
  Fixed planning 0.625 MiB central / 0.633 MiB coexistence
  (conservative vs measured 0.6328).
- Admission marginal recomputed: 5,598 → **5,530** B/posting
  retained-basis (pre-correction-#2). Units 16/16.
- `SKILL_MEASURED` stays False; E-R06 guard armed. Guard
  wording now names Gate 5 / E-R08 / E-R10 as freeze blockers.

## 3. Capacity recompute (E-R09 §2.4 equation + §54 m_event)

Equation (file 33 §2.4, retained): `DB_size = F_base +
ΔF_schema + N·m + N·m_event + N·s(1) + F_skill + L_limiter +
T_tomb + S_staging + F_ops + Bloat`. Sustainable N* = largest
N with peak-state ≤340 MiB and peak + maintenance workspace
≤400 MiB. Inputs: F_base REINDEX 9,846,755 B / as-gen
31,297,431 B (measured, Phase 0); m 2,725.7 / 3,400.0
(measured); s(1) VA final 188.42 W1 (159.42 @5.911);
F_skill 0.633 MiB coexistence; L_limiter 9.28 MiB @10k
(provisional reservation); S_staging peak 28.297 MiB (B37,
bounded ≤3 boards; lone-board residual → E-R08, §53 E-side
landed, B integration pending); **m_event central 2,143
B/job (low 799 / high 6,392; §54 measured components,
scenario-estimated)**; ΔF_schema / F_ops not measured
(sensitivity 360 jobs/MiB REINDEX VA).

VA REINDEX peak capacities (file 36 §4 figures authoritative;
independent recompute agrees within 4 jobs):

| m_event scenario | T_tomb = 0 | T_tomb = 24 MiB (soft) |
|---|---:|---:|
| Low 799 | 82,576 | 75,798 |
| **Central 2,143** | **60,631** | **55,655** |
| High 6,392 | 32,946 | 30,242 |

**Planning posture: 55,655 jobs** (central m_event + 24 MiB
tombstone soft reserve) until hosted λ/churn measurement
replaces the scenario. As-generated central: 49,752 /
45,361 (recompute). Staging transient (10.19 MiB) central
+tomb24: 59,406; floor (1.297): 61,250 (recompute,
estimated). Trigger equivalents (REINDEX VA central
+tomb24, recompute): T-S1 320 MiB ≈ 51,504 jobs; T-S2
360 MiB ≈ 59,798 jobs. @5.911 marginal (159.42) central
+tomb24: 55,972 — density choice moves capacity <1% once
m_event binds; change_event policy is the capacity lever
(§54: Uzair decision pending; G7 P1 bounds growth at
eviction, P2 deletes 0).

Supersessions: 105,219 (file 33, m_event=0) and 108,601
(file 32) are superseded as planning figures. Maintenance
(§54, measured): per-index REINDEX CONCURRENTLY workspace
≈15 MiB, safe trigger 348 MiB unconditional (360 off-peak);
VACUUM FULL on `job` fails near budget (+108.87 MiB
workspace) — REINDEX path only. D-2 displacement verdicts
unaffected (C measured set governs).

Freeze recommendation (unchanged in form, updated in
numbers): Gate A ceilings sized on the planning posture
(T_tomb at 24 MiB soft + m_event at its E-R10/Gate-5
measured value); 400 MiB, T-S1 320, T-S2 360, tombstone
24/40 unchanged. **No constants frozen here.**

## 4. E-R01 re-proof (file 30 §5 procedure, executed)

Environment: disposable PG17.12 (harness 55437) + PG16.16
(harness 55436; binaries reinstalled after VM replacement —
16.16 vs earlier 16.15, recorded). Fresh DBs at explicit
0026 + C S11 skill components + VA delta
(`va_schema_delta.sql` SHA-256 `c0f6891e…`); dictionary v1
seeded `building`, registry 1..6309 (relation 417,792 B
@6,309 rows). Evidence:
`integration/evidence/storage-retention-2026-12-08/er01-reproof-va/`
(`reproof.py`, `setup.py`, `measure_transient.py`,
`reproof_pg17.json`, `reproof_pg16.json`, run1/run2
predecessor JSONs, `transient_pg5543*.json`, run logs).
VM loadavg at starts 2.8–5.7 (shared VM; contention
labelled, S1 remains timing authority).

Method notes (deviations from §5 text, recorded): Phase B
used one source per worker (the E-R01 contention mechanism
is the global budget serializer, preserved; one-source
complete listings would stale other workers' eligible jobs
mid-flight — production resolves via C's in-transaction
provenance hook, see §6 finding). Skill evidence populated
via extraction-shaped UPDATEs after persist (B enrichment
is async in production). Slope re-derivation: two-corpus
FULL-compacted retained slopes (C full-vs-base basis) +
raw slopes. Staging-reservation overlap (B37) not
re-executed — B37 bench stands (file 32); combined peak is
E-R10.

### 4.1 Phase A slopes (5,000 postings/corpus)

PG17 (stable across runs 1 and 3, byte-identical retained
slopes): base insert-only raw slope 5,041.36 B/posting
@5,000 (shape 27,033.6/6,389.76/5,185.54/5,041.36 at
10/100/1k/5k — Phase 3 bulk slope 4,927.488 reproduced
within 2.3%); base FULL-retained slope 1,844.84. Skill
delta retained (FULL): W1 240.84 B/job (127.8% of C
188.42), 5.911 204.80 (128.5% of C 159.42) — re-proof
population uses uniform-random skill IDs (upper-bound
encoding/GIN cost vs C's real dictionary distribution);
C's measured s(1) governs capacity. Coverage vs retained
slope: W1 3.804×, 5.911 3.871× (estimate 7,934). Coverage
vs Phase-3 bulk slope + VA s(1): 1.551×; vs real-path
slope 3,911.7 + VA: 1.935×. Raw (burst, no autovacuum
pacing) coverage: W1 0.953×, 5.911 1.047× — bulk-burst
transient bound, not the §5 batch criterion.

PG16 Phase A retained slopes were method-unstable across
two runs (FULL-compaction/reset-residue variance: run1
skill deltas 755/845, run2 W1 retained slope negative
artifact); raw coverage run2: W1 1.352×, 5.911 1.046×.
PG16 retained verdict rests on Phase B retained growth
(identical +6,242,304 B FULL delta to PG17) and the
slope-basis coverages above. Recorded as method limit,
not hidden.

Event-term basis (§54): retained change_event measured
363.2 B/event maintained; estimate charges 416 B/event
(inside band, conservative). Coverage recomputed on the
363.2 basis (marginal 7,852): PG17 Phase B raw 1.518×,
PG16 run2 raw 1.329× — verdicts unchanged. Code retains
416 (conservative superset; constant finalization at
freeze with the Gate 5 set).

### 4.2 Phase B concurrent proof (6 workers × 5 × 100)

| Run | Jobs | Σ est (B) | Raw growth | Cov raw | Cov retained | Drift (B) | Ledger |
|---|---:|---:|---:|---:|---:|---:|---|
| PG17 r1 (pre-corr, FULL-first method) | 3,000 | 16,587,300 | 16,203,776 | 1.024 | 2.657 | −9,984,548* | — |
| PG17 r2 (pre-corr) | 3,000 | 16,587,300 | 19,005,440 | 0.873 | 2.657 | +2,816,640 | 0 |
| PG17 r3 (corr #2) | 3,000 | 23,799,300 | 15,523,840 | **1.533** | **3.813** | −7,721,312 | 0 |
| PG16 r1 (corr #2) | 2,900+100 def | 23,176,670 | 25,198,592 | 0.920 | slope-basis 2.34 | +2,683,946 | 0 |
| PG16 r2 (corr #2) | 3,000 | 23,799,300 | 17,719,296 | **1.343** | **3.813** | −5,614,588 | 0 |

*r1 drift measured after VACUUM FULL (compaction counted
as negative drift) — method superseded by r2/r3 ordering
(reconcile before FULL); implied r1 drift ≈ −383,524 B.

Acceptance (§5): coverage ≥1.0× — pass PG17 r3 + PG16 r2
(raw and retained). Ledger == counter — pass every run
(counter_disagreement 0; active reservations 0 after
finalize). Zero uncharged deferred beyond bounded
residual — pass (Phase C; PG16 r1's 100 stale-deferred
rows were charged tombstones from S-1 fail-closed under
slow execution — designed behavior, exactly-once).
Drift: post-correction drift is negative (conservative
over-reservation) on both engines (−7.72 MB PG17,
−5.61 MB PG16); |drift| exceeds 1 MiB. Positive drift
(under-reservation, the E-R01 defect direction) ≤1 MiB:
pass. Raw-growth variance across identical workloads
(15.5–19.0 MB PG17; 17.7–25.2 MB PG16) exceeds the 1 MiB
band by itself — |drift|≤1 MiB is not achievable as an
epoch criterion at this scale; §44 accepted −5.58 MB
drift on the same basis. Interpretation recorded here
for the freeze decision: drift criterion = positive
drift ≤1 MiB; negative drift reported, reconcile
absorbs. Uzair/coordinator to confirm at freeze; no
threshold edited by this task.

PG16 r1 failure (raw 0.920, drift +2.68 MB) is recorded,
not discarded: loadavg 4.5–4.8, one batch hit S-1
accounting-stale fail-closed (100 charged deferred
tombstones, eventual-admission path intact), transient
dead-space accumulation ≈43 MB vs ≈9–12 MB in passing
runs (autovacuum/GIN-pending lag under contention).
Fail-closed behavior held: no uncharged rows, ledger
exact, no budget breach mechanism observed. E-R10's
production-paced combined run is the closure evidence
for transient behavior at scale.

### 4.3 Correction #2 (commit `9b0150d`)

PG17 r2 exposed transient under-reservation with VA skill
evidence populated (raw 0.873, drift +2.82 MB): extraction
UPDATE dead tuples consume physical budget until vacuum
and were uncharged. Measured skill-population raw cost:
PG17 2,592.77 B/job, PG16 2,383.87 (W1, n=2,000,
`measure_transient.py`); retained 189 already charged →
transient term **2,404 B/job** post-multiplier per new
posting (`SKILL_TRANSIENT_BYTES_PER_JOB`; PG16 transient
2,195 < 2,404, conservative both engines). Admission
marginal 5,530 → **7,934**. Safety factor 1.55, retained
charges, deferred charge 1,451 B, update charge 1,546 B
unchanged. Stale-transition transient measured ≈3,924
raw B/job (two UPDATEs, FULL-baseline basis — overstates
steady state; covered in aggregate by correction #2
headroom in passing runs; production-paced re-measurement
at E-R10).

### 4.4 Phase C timeout + E-R02 cap (both engines, identical)

Lock-timeout wave: reservation_id None, brand-new +
unknown identities overflow=True, zero new deferred rows
(seeded `known` row only) — pass (Decision-4 residual
closed on final schema). Cap interplay (cap 1,451×3,
quota override 1 B): 2 new rows recorded (seeded row
counts toward cap: 1+2 = 3 charges = cap), overflow 8,
deferred count 2; retry: rows unchanged 2, overflow 8 —
exactly-once, bounded, visible. Pass.

### 4.5 Phase D churn (500 updates)

Update charge 1,546 B/job coverage: PG17 raw 1.368 /
post-vacuum 1.293; PG16 raw 1.408 / post-vacuum 1.329.
Pass both engines.

### 4.6 Suites + collection (§5 step 5)

Separate 0026-only DBs: admission + D4 suites **17/17
PG17 and 17/17 PG16**; Gate C matrix **23/23 PG16**;
PG17 22/23 in-suite with X1 passing solo rerun
(contention/pollution class, PG16 reproof running in
parallel; recorded). Collection re-measured in frozen
scope (`PYTHONPATH=$PWD:$PWD/src`): **397** (includes
§53 lone-board tests; milestone reference only, Phase 5
re-measures on integrated tree). Units 16/16; Ruff clean.

**E-R01 verdict: pass with correction #2** (PG17 r3 +
PG16 r2 meet §5 acceptance on the positive-drift
reading; PG16 r1 contention failure recorded with
fail-closed behavior intact; drift interpretation and
transient-at-scale closure ride E-R10/freeze decision).

## 5. Freeze readiness

Not frozen. Remaining blockers, exactly:

1. **Uzair change_event policy decision** (§54) — or
   explicit acceptance of 55,655 planning capacity.
2. **E-R08 B-side integration** (§53 E side landed;
   B staging-side consumption + integrated verification
   pending).
3. **E-R10 integrated re-measurement** (file 25 §6.5):
   F_final/ΔF_schema, m_final, m_event realized,
   F_ops, T_tomb equilibrium basis, combined staging
   peak, maintenance cadence/workspace, lone-board
   peak, staging index split, production-paced transient
   (PG16 r1 failure mode closure).
4. **Gate 5 realized density** (C): final authority for
   s(1) ≤200 + displacement; VA WAL churn delta
   mechanism re-measurement.
5. **Integrated chain + Gate C rewiring + collection +
   S1** (Phase 5): central migration allocation,
   explicit-revision PG16/PG17 chain verification,
   cumulative operator patch, Uzair S1 dispatch.
6. Drift-criterion interpretation confirmation
   (positive-drift ≤1 MiB) at freeze.

E-R06 guard remains armed (`skill_measured` False).
Triggers provisional; 400 MiB / 320 / 360 / 24/40
unchanged.

## 6. Integration seam finding (for C, via coordinator)

Stale/closed status transitions violate
`ck_job_skill_eligible_implies_canonical_open` unless
`skill_match_eligible` clears in the same transaction as
the status change. The re-proof simulated C's provenance
hook (eligibility cleared before complete-listing
staleness); production integration must run the hook
inside the persist transaction (DEP-E-I7 canonical-change
hook) or the constraint blocks persist. Recorded for
Gate 3a/Phase 5 wiring; no E code change made here.

## 7. Limits

Disposable PG16.16/PG17.12 only; hosted quota, latency,
staging drain/TTL, λ, realized density: not measured.
Skill-ID population uniform-random (upper-bound encoding
cost; C s(1) governs). Phase A PG16 retained-slope
method unstable (recorded §4.1). B37 overlap not
re-executed (E-R10). Push #9 landed separately (parent);
commits `4fa63f9` + `9b0150d` are implementation scope
for the next preservation batch (push #10 candidate with
§52/§53/§54 docs).
