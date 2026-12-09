# 30 — G5 S11 consumption (Track C S11 measured handoff, 2026-12-09)

Source: C `E_HANDOFF_DRAFT.md` (S11 measurement, disposable
PG16.16+PG17.12, schema SHA `87aed91e…`; hosted **not
measured**). Supersedes the Gate 3a S1 as-built figures
(16.727/26.422 MiB) for all S11 planning. E worktree
`repo-ji02-storage`; planning re-base committed with this file.
Status words per evidence-labelled reporting: pass / fail /
partial / estimated / not measured / blocked.

## 1. G5 criteria 1–8 statuses (D-E-25 criteria, updated)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Fixed overhead, normal + coexistence | **pass** (measured, disposable) | 0.625 MiB @2 epochs / 0.633 coexistence vs ≤8 MiB (12.8× margin); registry 0.492 MiB is the dominant component; full-ID-allocation projection ≈1.07 MiB (estimated) still passes. Gate 5 integrated re-measurement remains final authority |
| 2 | Marginal B/job at realized density | **partial** | Measured 196.12/196.28 B/job @5.911 skills/job (**pass**, thin: 3.7 B margin); W1 232.98 @8.494 (**fail**); crossing ≈6.18 skills/job. Realized admitted-corpus density is **not measured** — Gate 5 decides |
| 3 | All four D-2 displacement ceilings | **pass** (measured, disposable) | PASS at every measured regime×p×density; tightest W1 p=1: 7,062/7,472/6,286/10,223 vs 7,900/8,400/7,300/11,200 (D1 headroom 838 jobs). Gate 5 sustainable-capacity re-measurement final authority (D-2) |
| 4 | Independent 200 B/job limit | **partial** | Passes at 5.911 density, fails at W1 density regardless of displacement. VA delta-varint measures 188.25 @W1 (**pass**) but is **not adopted** — separate Uzair decision. Criterion fails if realized density >≈6.18 without VA (or VD/VB) adoption |
| 5 | Matching correctness / coverage / latency | **pass** (disposable scope) | M24 15/15 + 22/22; activation guard, fold fix, A2 retention trigger verified live; picker p95 96–284 ms measured (linear scan; indexed variant p95 59–76 ms). Hosted latency **not measured** |
| 6 | Artefact loading / integrity / runtime costs | **pass** (local measured); hosted **not measured** | Bundle 1.544 MiB gz9; cold load+verify 2.7–2.9 s dictionary (spawn→first lookup 3.2–4.2 s, contention-labelled); RSS +64–86 MiB; fail-closed by construction (SHA pin). Per-instance cold-start ≈3–4 s per version flip to budget at integration |
| 7 | Integrated limiter + staging + retention storage | **partial** | Limiter 9.28 MiB provisional (counted once); staging B30 physicals consumed (file 27 §7); S11 fixed/marginal now measured disposable. Integrated-schema measurement pending B37 + integration candidate |
| 8 | Global concurrency + dormant-generation bounds | **partial** | C pointer-flip single-txn semantics verified; dormant generations bounded (<0.05 MiB/10 generations beyond registry growth). B37 global byte-aware staging bound verification pending (D-E-24) |

**G5 verdict: partial.** Criteria 1/3/5/6 pass at disposable
scope; 2/4 hinge on realized density + the VA decision; 7/8
await B37 + integrated measurement. E-R06 guard stays armed.

## 2. Planning re-base executed (supersessions visible)

- `SKILL_PLANNING_BYTES_PER_JOB`: 251 (W1 projection) → **233**
  (ceil of C S11 measured W1 s(1) 232.98). The 251 figure was a
  projection; 233 is measured at the densest corpus C ran.
- `SKILL_PLANNING_FIXED_BYTES_CENTRAL`: 16.727 MiB →
  **0.625 MiB**; coexistence 26.422 → **0.633 MiB** (S11
  measured). Planning fixed no longer exceeds the D-2 ceiling.
- Admission marginal: 5,626 → **5,598**
  (ceil((2026+233+771+416)×1.55)+256). Current-schema marginal
  5,237 unchanged. Admission units 16/16 pass; Ruff clean.
- `SKILL_MEASURED` stays False: the freeze still requires
  Gate 5 realized density + final encoding decision (below).

## 3. Capacity recomputation (S11 measured inputs)

Method (stated for reproducibility): capacity =
(340 MiB usable − limiter 9.28 − staging scenario − skill
fixed 0.625) / (m + s(1)), p=1. m = 2,725.7 B/job
REINDEX-maintained / 3,400.0 as-generated (Phase 0 measured).
Staging scenarios from B30 (file 27 §7). All figures
**estimated** (arithmetic on measured inputs).

REINDEX-maintained, p=1:

| s(1) scenario | floor 1.297 | peak 6.898 | transient 10.19 | 3-board 20.77 |
|---|---|---|---|---|
| 196.28 (measured @5.911) | 117,992 | 115,982 | 114,800 | 111,004 |
| 232.98 (measured W1) | 116,528 | 114,543 | 113,376 | 109,627 |
| 188.25 (VA @W1, not adopted) | 118,317 | 116,301 | 115,117 | 111,310 |

As-generated, p=1: 196.28 → 95,868 / 94,235 / 93,275 /
90,191; 232.98 → 94,900 / 93,283 / 92,333 / 89,280; VA →
96,083 / 94,446 / 93,484 / 90,392 (same staging order).

Trigger job-equivalents (REINDEX; size thresholds T-S1 320 /
T-S2 360 MiB unchanged): at transient staging, 196.28 →
107,623 @320 / 121,978 @360; 232.98 → 106,288 / 120,465;
VA → 107,920 / 122,314. At 3-board staging: 103,827 /
118,181; 102,539 / 116,715; 104,113 / 118,507 respectively.

Reading: S11's fixed collapse (16.727 → 0.625 MiB) returns
≈5,800 jobs of capacity vs the §47 table at equal staging;
the marginal scenario now dominates the spread (≈1,400 jobs
between 196.28 and 232.98 at transient). Displacement
verdicts are C's measured set (§1 row 3), not re-derived
here; Gate 5 remains final authority.

## 4. Encoding decision for the freeze (recommendation → APPROVED)

**Status update (2026-12-09 19:20 IST, D-E-27, file 31):
VA delta-varint APPROVED by Uzair** under S11 + two-epoch.
The recommendation below is accepted; adoption is no longer
pending. Binding: full coverage, lossless decoding, scoring
correctness, ranking, security and historical-epoch
guarantees; all ceilings unchanged. C owes VA
implementation + physical-cost verification at both
densities (index overhead, update amplification, runtime)
+ M24 re-verification. G5 marginal criterion stays
**partial** until the final VA measured set is accepted;
planning stays 233 B/job until then. Freeze sequence: C VA
set → capacity recompute → E-R01 re-proof (§5) → B37
consumption → freeze only if every binding criterion
passes.

**Decide VA adoption before the §6.2 freeze.** The freeze
bakes s(1) into admission constants; freezing on the
un-encoded format while realized density is unknown risks a
post-freeze ceiling breach (criterion 4 fails above ≈6.18
skills/job) that would force either a coverage decision or a
re-freeze. VA (delta-varint, −44.7 B/job measured → 188.25
@W1) passes at both measured densities and widens every
displacement margin (W1 p=1 → 5,806/6,148/5,177/8,430).
VD (162.53) / VB (148.60) buy more margin at more change;
VC rejected by C. E recommendation: **adopt VA** (smallest
measured change that makes criterion 4 density-robust);
adoption itself is Uzair's decision with C owning the
encoding change + M24 re-verification. Until decided,
planning charges 233 (W1 un-encoded) — conservative either
way.

## 5. E-R01 re-proof preparation (procedure frozen, not executed)

Re-proof executes when: (a) VA decision lands, (b) C final
schema (S11 slim registry + chosen encoding) is on the
integration candidate, (c) B37 envelope verification lands.
Procedure (mirrors §44/§45 proof basis, final-schema inputs):

1. Fresh disposable PG16 + PG17 DBs at the integrated
   explicit-revision head; identity read back before any
   destructive step; NO_PROXY sanitized; PYTHONPATH frozen
   (`$PWD:$PWD/src`, §48 scope note).
2. Re-derive the admission marginal from measured slopes on
   the final schema: bulk slope at 10/100/1k/5k postings
   with skill rows populated at realized density (both
   5.911-class and W1-class corpora), change-event term,
   churn wave (events/update), staging-reservation overlap
   under B37 byte budget.
3. Concurrent proof: 6 workers × batches on one source
   (E-R01 §44 shape) + lock-timeout wave (§45 residual
   shape); acceptance: coverage ≥1.0× on every batch,
   drift ≤1 MiB tolerance, zero uncharged deferred rows
   beyond the bounded residual charge, ledger sum == budget
   counter.
4. Freeze constants only if 3 passes on both engines;
   record coverage ratios + drift per engine; any failure
   stops the freeze (stop-and-report, no threshold edits).
5. Re-run Gate C matrix + admission DB suites on the same
   candidate; collection re-measured in the frozen scope.

Acceptance thresholds are the existing ones (safety factor
re-derived if slopes move; drift 2/8 MiB levels and 1 MiB
tolerance unchanged unless re-measured otherwise). This
section is preparation only — **re-proof not done**.

## 6. What was not done / limits

- No Gate 5 realized-density measurement (C-owned, pending).
- VA/VD/VB not adopted; encoding decision is Uzair's.
  *(Superseded 2026-12-09 19:20 IST: VA approved, D-E-27;
  VD/VB remain unadopted. VA implementation + realized
  measurement pending C; G5 marginal criterion partial.)*
- B37 staging-bound verification pending (B-owned).
  *(Superseded 2026-12-09: B37 delivered + consumed, §7
  addendum below; D-E-28.)*
- Integrated-schema storage, hosted figures, W1–W17
  latency: **not measured**.
- No trigger freeze; E-R06 guard armed; G5 partial.
- DB admission suite re-run for the 233 re-base rides the
  next E verification batch (units 16/16 pass now; the DB
  test expectation was updated to 534,130 arithmetically —
  labelled **estimated** until the suite runs).

## 7. Addendum — B37 consumption (2026-12-09 19:29 IST, file 32)

B37 measured set consumed (B addendum read back directly;
disposable PG16; hosted + PG17 **not measured**): global
DB-enforced envelope ≤3 boards AND ≤30 MiB effective
charges; bench peak charge 29.44 MiB (0/612 over budget),
peak boards 3, peak staged **physical 28.297 MiB**; FIFO
held; crash reclaim pass (drain 9.813 MiB);
concurrency-deferred distinct from B36 oversized-blocked.

Criteria updates (supersede §1 rows 7/8): **#7 partial** —
staging component pass at disposable bounded scope;
integrated per-relation decomposition not measured.
**#8 partial** — pass at disposable PG16 scope (global
bound, dormant cap 8 + TTL 3600 s + drain conversion);
PG17/hosted not measured. All other rows unchanged.

Staging freeze term = **28.297 MiB** (supersedes the §3
20.77 MiB 3-board column for freeze math; B30 observations
remain visible as measurements, not bounds). Recomputed
capacity (REINDEX p=1 @340, estimated arithmetic):
108,303 @196.28 / 106,959 @232.98 / 108,601 VA-188.25
scenario; T-S2 headroom pass by construction; 5-board
sensitivity superseded (excess concurrency defers FIFO).
Residual (estimated): lone oversized board peaks at its
own transient — integrated re-measurement owed (file 32
§3). Ops: drain 300 s / TTL 3600 s hosted re-measurement
registered; index high-water trigger retained,
recalibration not measured (no B37 index split).
Migration: B37 → 0032 at B merge (central final 0033).
Remaining blockers: C VA set → E-R01 re-proof (§5,
unchanged, not executed) → integrated re-measurement →
freeze only if every binding criterion passes. Register:
D-E-28; checkpoint §50.

**Supersession (2026-12-09, E-R09, file 33):** §3's
capacity formula omitted the Phase 0 fixed
job-related overhead F_base (REINDEX 9,846,755 B;
as-gen 31,297,431 B). All §3 capacity and
trigger-equivalent figures are superseded by file 33
§3.1/§3.3 (VA REINDEX peak-sustainable 105,219;
trigger equivalents 98,022 @320 / 112,416 @360).
Criteria verdicts, the VA recommendation/approval
record, and the §5 E-R01 re-proof procedure stand.
