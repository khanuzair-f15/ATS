# 39 — G5 Gate-3a storage re-measure consumption (2026-12-10)

Checkpoint §56; register D-E-34. Source: Track C
`gate3a-authoring/STORAGE_REMEASURE.md` @ `69585f4`
(disposable PG16+PG17, migrated schema 0033+0034 on the
assembled integrated chain; rides C's next preservation
batch). E consumption only — no E code change; planning
charge unchanged (Decision 5). Rides push #11 (push #10
frozen at `f14dd74`).

## 1. C's re-measure (measured disposable, migrated schema)

Method: M18 measured-capacity-difference, DB-A at
`f06_mf1_publication_policy` vs DB-B at
`0034_c_skill_evidence`, identical 50,000-job corpora
(S11 generator verbatim, seed 20261209, 1.1 occ/job),
dictionary v11 active (= v1 skill set, introduced_in=11),
6,309 registry rows, 2 epochs, 100 approval records;
packed basis (VACUUM FULL + ANALYZE), matching S11/VA.
Evidence: `run_storage.py` +
`storage_results_pg16.json` / `storage_results_pg17.json`.

| Criterion | Ceiling | PG16 | PG17 | VA spec-schema | Verdict |
|---|---|---|---|---|---|
| Fixed, one dictionary | ≤8 MiB | 0.719 | 0.719 | 0.625 | **pass** |
| Fixed, two-dict coexistence | ≤8 MiB | 0.727 | 0.727 | 0.633 | **pass** |
| Marginal s(1) @5.911 | ≤200 B/job | 161.71 | 161.38 | 159.42 | **pass** |
| Marginal s(1) @W1 8.494 | ≤200 B/job | 170.72 | 170.56 | 188.42 | **pass** |
| Displacement @p=1, 5.911 | 7,900/8,400/7,300/11,200 | 5,072/5,374/4,534/7,374 | 5,063/5,364/4,526/7,361 | pass | **pass** |
| Displacement @p=1, W1 | 7,900/8,400/7,300/11,200 | 5,331/5,648/4,763/7,747 | 5,326/5,643/4,759/7,740 | pass | **pass** |

Labelled explanations (C): fixed 0.719 vs spec 0.625 =
empty GIN/stale indexes + `uq_publication_approval_record_seq`
shared-table deltas + 100 approval records (spec had an
empty approval table); registry 0.406 MiB unchanged.
W1 marginal 170.72 vs VA spec 188.42 = migrated
occurrence table never carried the int[] stage (VA final
shape directly) + real wide-tuple layout; GIN
byte-identical to S11 (1,253,376 B), densities replicate
exactly — tuple-layout delta, not corpus drift.

Honesty labels carried: bulk job-union remainder was a
direct UPDATE as owner (200-job sample via
`skill_recompute_write`, 200/200 both engines; codec
sample 50 round-trips); migration-defect fix `e680553`
landed after schema assembly but is shape-identical by
diff (trigger timing/function bodies only), so size
figures need no re-run; manifest/weights SHAs are
labelled synthetic pins (row bytes identical); approval
rows = 100 (scale assumption); activation-guard and
registry negative probes blocked as required; p=0/p=0.5
stages, epoch-publish cost, app-side bundle **not
measured** (S11/VA figures stand); hosted **not
measured**.

## 2. Capacity recompute (E-R09 equation, file 33 §2.4)

`N = (340·MiB − 9,846,755 − 9.28·MiB − 28.297·MiB − F_skill − T_tomb) / (2,725.7 + s + m_event + m_prefix)`

Controls reproduce exactly: 54,574 (s=188.25,
F=0.633, central, T24, prefix 100), 59,454 (T0), 55,224
(prefix 39.3). Gate-3a inputs: F_skill **0.727 MiB**
(coexistence, freeze basis), s **170.72 @W1** /
161.71 @5.911 (PG16; PG17 within 0.16 B/job).

| Scenario (central m_event 2,143, prefix 100) | T_tomb=0 | T_tomb=24 MiB |
|---|---|---|
| VA spec (188.25 / 0.633) — superseded | 59,454 | 54,574 |
| **Gate-3a W1 (170.72 / 0.727)** | **59,638** | **54,741** |
| Gate-3a 5.911 (161.71 / 0.727) | — | 54,837 |
| Gate-3a W1, prefix 39.3 measured | — | 55,396 |
| Gate-3a W1, m_event low 799 | — | 74,126 |
| Gate-3a W1, m_event high 6,392 | — | 29,967 |

All figures **estimated** (arithmetic on measured
inputs). Delta decomposition vs 54,574: s improvement
188.25→170.72 = **+186 jobs**; F_skill increase
0.633→0.727 MiB = **−19 jobs**; net **+167 jobs
(+0.31%)**. The skill term is 3.3% of the denominator —
the Gate-3a improvement is real but capacity-marginal
at central m_event; the change_event policy decision
(2,143 B/job) remains dominant by an order of magnitude.

Trigger equivalents (Gate-3a W1, central, T24):
T-S1 320 MiB ≈ **50,661** jobs; T-S2 360 MiB ≈
**58,822** (thresholds unchanged; maintenance trigger
348 MiB unchanged, file 36 §2).

## 3. Planning charge — retained at 189 B/job (Decision 5)

Uzair Decision 5 (2026-12-09 22:07 IST) retains the
conservative 189 B/job planning charge until final
integrated calibration. **No code change**: read back
`SKILL_PLANNING_BYTES_PER_JOB = 189`,
`SKILL_BYTES_PER_JOB = 0`, `SKILL_MEASURED = False`
(E-R06 guard armed). The Gate-3a improvement is
recorded as **headroom**, not spent:

- Charge-basis capacity (189, F=0.727): **54,547** —
  the floor the retained charge guarantees.
- Measured-basis posture: **54,741** (supersedes
  54,574). Admission charging 189 against a 170.72
  measured marginal is conservative by 18.28 B/job
  (≈0.95 MiB at planning N, estimated) — 194 jobs of
  unspent headroom.
- W1 margin to the independent 200 ceiling widens
  11.58 → **29.28 B/job**; 5.911 margin 38.29 B/job.
- Charge reduction is a freeze-time calibration
  decision (Gate 5 realized density is final authority,
  D-2), not taken here.

## 4. G5 criteria update (Decision 4 set, file 28)

| # | Criterion | Verdict |
|---|---|---|
| 1 | Fixed overhead normal + coexistence | **pass** — 0.719/0.727 MiB vs ≤8 (11.0× margin); migrated-schema measurement supersedes spec-schema 0.625/0.633 for planning |
| 2 | Marginal B/job at realized density | **pass, strengthened** — 170.72 @W1 on migrated schema (was 188.42 spec); Gate 5 realized density remains final authority |
| 3 | All four D-2 displacement ceilings | **pass** — tightest W1 PG16 5,331/5,648/4,763/7,747 vs 7,900/8,400/7,300/11,200 |
| 4 | Independent 200 B/job limit | **pass, strengthened** — margin 29.28 B/job @W1 (was 11.58) |
| 5 | Matching correctness/coverage/latency | **pass** local (unchanged); hosted latency **not measured** |
| 6 | Artefact loading/integrity/runtime | **pass** local (unchanged; app-side bundle not re-measured at 3a); hosted **not measured** |
| 7 | Integrated limiter+staging+retention storage | **partial** — E-R10 outstanding |
| 8 | Global concurrency + dormant-generation bounds | **partial** — integrated verification outstanding |

**G5 overall: partial.** No constants frozen; E-R06
armed. Freeze blockers unchanged: Uzair change_event
policy decision; E-R08 integrated verification; E-R10;
Gate 5 realized density; integrated chain + Gate C
rewiring + S1 (Phase 5); drift-interpretation
confirmation (file 34).

## 5. Seam X1–X14 on migrated schema (Phase 5 / Gate 3c note)

C re-proved the DEP-E-I7 seam matrix X1–X14 on the
migrated schema: **40/40 within 259/259** (PG16+PG17).
This supersedes the spec-schema 37/37 as the strongest
seam evidence, but it is still not integrated proof:
Gate 3c re-proves X1–X14 on the real persist path at
Phase 5 assembly (E duties unchanged: persist-tx
composition, triggers enabled, no
session_replication_role suppression; binding form =
same row write, file 34 §52 refinement). Recorded for
the Phase 5 plan (file 25); no E action now.

## 6. Status

- Gate-3a storage set consumed: **pass** (arithmetic
  controls exact; charge/guard read back unchanged).
- Planning posture: **54,741** jobs (estimated;
  central m_event + T_tomb 24 + prefix 100 bound,
  Gate-3a W1 marginals); charge-floor 54,547.
  Supersedes 54,574 (file 36 §3.3, D-E-33).
- Skipped: no E test run (arithmetic consumption of C
  evidence; no E code touched); no charge reduction
  (Decision 5); hosted not measured.
- Risk: Gate-3a corpora are S11-generator replicas
  (1.1 occ/job, packed basis) — real-corpus ratios move
  m and s; E-R10's final-head two-point slope remains
  the measurement that closes ΔF_schema/m_event/m_prefix
  jointly.
