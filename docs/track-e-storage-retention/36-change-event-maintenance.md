# 36 — Decisions 3+4: retained change_event measurement + maintenance feasibility (2026-12-09)

Authority: Uzair Decisions 3+4, 2026-12-09 22:07 IST.
Register: **D-E-32** (checkpoint §54; originally cited as
D-E-30 in commit `2b0d535` — renumbered in push #10
preparation, file 37, because register D-E-30 is E-R08).
E-R09
(file 33) left two terms open: `m_event` (retained
change_event B/job, not measured) and `W` (maintenance
workspace, not measured). Both are now measured on
disposable PG16. **Stop-and-report headline: sustainable
capacity is materially smaller than the E-R09 headline.**
At the central churn scenario, VA REINDEX peak capacity is
**60,631 jobs** (55,655 with tombstones reserved at the
24 MiB soft cap), not 105,219 — a −42% correction driven
by retained change_event growth (5.9 events/job central),
not by B/event. No policy change is made or authorized by
this file; the trade-off decision is Uzair's (§5).

Evidence:
- `integration/evidence/storage-retention-2026-12-08/change-event-measurement/EVIDENCE.md`
  (+ results.json, scripts, logs)
- `integration/evidence/storage-retention-2026-12-08/maintenance-feasibility/EVIDENCE.md`
  (+ results.json, measure.py, log)

## 1. Retained change_event (Decision 3) — pass (measured, disposable PG16 @0026)

Method: 8,000 jobs, 15 weekly churn waves through real
ingestion/retention code paths (generic + Greenhouse),
classes: stable, upd1/upd3/upd5, long-lived,
recently-closed, eligible-evicted. Clock compression via
backdating `stale_since_at`/`closure_evidence_at` only;
all transitions, view, P2, P1 ran real code. Disposable
DB dropped after identity-verified measurement.

### 1.1 Bytes per retained event — measured

| Basis | B/event | Decomposition |
|---|---|---|
| Maintained (two-point slope) | **363.2** | heap 185.4 + indexes 177.7 + TOAST 0 |
| As-generated slope | 532.3 | — |
| E-R01 unit cost (prior) | 416 | inside the band (+14.5% vs maintained) |

### 1.2 Emission per lifecycle event — measured

- Birth: 1 status event. Closure: +2 (open→stale,
  stale→closed).
- Per content update (generic path): title / description /
  location / apply_url = 1 event each; **salary-only = 0**
  (normalized salary updated silently).
- Greenhouse path: salary-only = **2** (salary_min+max).
  **Audit-coverage asymmetry flagged** — generic-path
  salary changes leave no change_event; Greenhouse salary
  changes leave two. B/E decision owed; no change made.
- Closure lands one listing after the 72 h threshold
  (view needs a prior successful run after `stale_since`)
  — recorded, behaviour unchanged.

### 1.3 Retained events/job by class — measured

| Class | Retained events/job |
|---|---|
| stable | 1.0 |
| upd1 | 3.0 |
| upd3 | 6.83 |
| upd5 | 10.60 |
| long-lived | 17.24 |
| recently closed | 6.91 |
| eligible (raw) | 5.0 (includes a measured generator revert artifact; scenario math uses change-wave emission only) |

### 1.4 P2 and G7/P1 effects — measured

- P2: 1,600 occurrences pruned, 9,524 events unlinked,
  0 deleted; +134 B/unlinked event transient heap growth
  (reusable space; steady-state ≈0). P2 does not reduce
  retained event bytes — by design (unlink-and-retain).
- G7 P1: 800 evicted, 4,000 events deleted (5.0/job),
  tombstone capture sum exactly 4,000; immediate
  maintained reclaim 151.6 B/event (index portion),
  remainder via heap free-space reuse. P1's steady-state
  effect is **bounding retained growth** at the eviction
  horizon, not instant physical return.
- At central capacity, change_event ≈124 MiB — VACUUM
  FULL on it will not fit near budget (see §2); plan
  REINDEX + reuse.

### 1.5 m_event term — measured components, scenario parameters assumed

Scenario parameters U (updates/lifetime) and c
(closed-retained share) are **assumptions, not measured**
— no hosted churn data exists. The per-kind emission
table (§1.2) re-derives E for any mix.

| Scenario | U / e_upd / c | Events/job | m_event (B/job) |
|---|---|---|---|
| Low churn | — | ≈2.2 | **799** |
| Central | U=3, e_upd=1.5, c=0.20 | 5.9 | **2,143** |
| High churn | — | ≈17.6 | **6,392** |

Not measured: multi-occurrence updates (run is 1.0
occ/job vs generator 1.6 — could raise E), PG17 repeat,
repost emission. Label: components **measured**;
scenario E **estimated** on stated assumptions.

## 2. Maintenance feasibility (Decision 4) — pass (measured, disposable PG16.16)

Setup: Phase 0 125k corpus cloned, migrated 0024→0025→
0026 stepwise, churned to exactly 105,219 live jobs
(19,781 evictions + 94,500 non-HOT title updates + 120k
occurrence updates, autovacuum off on hot tables).
Bloated DB **496.06 MiB** (job indexes 67.33→147.91 MiB;
134k/148k dead tuples) — the unmaintained trajectory
breaches 400 MiB well before 105k, confirming E-R09's
oscillation note. Test DB dropped; template untouched.

### 2.1 REINDEX CONCURRENTLY — pass (measured)

- **Workspace = maintained index size, exactly** (sampled
  peak delta matched rebuilt size in all 4 cases).
  Largest: `occurrence_identity` 29.62→11.85 MiB,
  workspace **11.85 MiB** (≈14.1 MiB estimated at 1.6
  occ/job). W for the equation: **≈15 MiB** (largest
  index, conservative round-up).
- Durations 1.8–7.5 s; concurrent read/write probe:
  0 errors, worst op 780 ms. Four indexes reclaimed
  57.03 MiB of DB size. Only the 4 largest of 24 indexes
  reindexed (recorded scope).

### 2.2 VACUUM (non-FULL) — pass (measured)

83.7 s; dead tuples →0; DB size unchanged
(496.06→496.07 MiB — reusable, not returned); reuse wave
of 20k updates grew DB only +0.99 MiB.

### 2.3 VACUUM FULL job — fail near budget (measured)

Workspace peak **+108.87 MiB**, probe blocked 30.6 s
(ACCESS EXCLUSIVE). Confirms E-R09 §3.4: VACUUM FULL of
`job` is not the maintenance path near the ceiling;
per-index REINDEX CONCURRENTLY is.

### 2.4 Regrowth + safe trigger — partial/estimated

- Regrowth **+8.40 MiB per simulated day-equivalent
  round** (5% touch, steady-state round 2;
  index-dominated). Label: **partial** (simulated touch
  rate).
- Safe trigger **348 MiB** unconditional
  (= 400 − 15 W − 27.0 staging swing − 10 margin);
  T-S2 360 MiB is safe if maintenance is off-peak-only
  (staging at floor). Label: **estimated**.
- Cadence: REINDEX largest indexes at trigger or ≥1.5×
  maintained index size — ≈ every 4 simulated days at 5%
  daily touch, scaling inversely with touch rate.
  REINDEX-maintained capacity is therefore conditional on
  this cadence being executed (operator-run; hosted
  execution not authorized).

### 2.5 Supabase compatibility — partial (assessment only; hosted not measured)

Feasible **only** via operator direct/session-mode
connection as `postgres` (table owner; PG16 ownership
requirement for REINDEX). Blocked via app roles
(`search_reader`/`search_limiter`/`anon`/`authenticated`
lack privilege per 0021/0022/0025 records) and via
Supavisor transaction mode (CONCURRENTLY cannot run in a
transaction block). Operator session should set
`statement_timeout=0` + bounded `lock_timeout`. Hosted
maintenance execution remains unauthorized.

## 3. Consumed into the E-R09 equation (§2.4)

Updated term inventory (changes only):

| Term | Was (file 33) | Now | Label |
|---|---|---|---|
| m_event | 0 headline; not measured | **2,143 central** (799 low / 6,392 high) | components measured; scenario estimated |
| W | not measured | **≈15 MiB** (largest index) | measured (11.85) + estimated scale-up |
| Bloat growth rate | not measured | +8.40 MiB/sim-day @5% touch | partial (simulated) |
| Maintenance trigger | — | 348 MiB unconditional; 360 off-peak | estimated |

### 3.1 Final capacity table (VA 188.25, REINDEX, peak staging 28.297, @340 usable)

`N = (340·MiB − 9,846,755 − 9.28·MiB − 28.297·MiB − 0.633·MiB − T_tomb) / (2,725.7 + 188.25 + m_event)`

| m_event scenario | T_tomb=0 | T_tomb=24 MiB (soft reserve) |
|---|---|---|
| 0 (E-R09 headline, superseded) | 105,219 | 96,583 |
| Low 799 | 82,576 | 75,798 |
| **Central 2,143** | **60,631** | **55,655** |
| High 6,392 | 32,946 | 30,242 |

Arithmetic verified independently (reproduces E-R09
105,219 @0 and 92,074 @416 as controls). All figures
**estimated** (arithmetic on measured inputs). The
105,219 figure is superseded as a planning capacity; it
remains the m_event=0 bound of the same equation.

### 3.2 Freeze posture (recommendation, not adoption)

Reserve m_event **2,143 B/job central** (6,392 bound) +
T_tomb 24 MiB → plan on **55,655 jobs** until hosted
telemetry replaces the U/c assumptions. Trigger
equivalents must be re-derived from this table at freeze;
T-S1/T-S2 size thresholds (320/360 MiB) are unchanged —
maintenance trigger 348 MiB sits between them, so
maintenance is due before T-S2 pressure actions.

### 3.3 Prefix-index term m_prefix (addendum 2026-12-10, file 38)

B55 measured the dedup prefix-index steady cost at
**39.3 B/job @100k** (synthetic short titles, disposable);
**~100 B/job retained as planning bound** pending
real-title measurement at E-R10. Backfill transient
~435 B/job until maintenance (≈23.1 MiB at planning N,
estimated) — batched inside maintenance accounting, run
at or before the 348 MiB trigger (transient + W≈15 MiB
fits the 52 MiB headroom there, estimated).

Recompute with m_prefix in the denominator
(`2,725.7 + 188.25 + m_event + m_prefix`), central
m_event 2,143: T_tomb=24 MiB → **55,224** @39.3 /
**54,574** @100 bound (T_tomb=0 → 60,162 / 59,454). All
**estimated**. Planning posture superseded: **54,574**
(§3.2's 55,655 was the m_prefix=0 figure). The change_event
policy decision remains dominant (2,143 vs ≤100 B/job).

### 3.4 Gate-3a marginals (addendum 2026-12-10, file 39)

C's migrated-schema re-measure (0033+0034): F_skill
0.727 MiB coexistence, s 170.72 @W1 / 161.71 @5.911
(pass; W1 margin to 200 widens to 29.28 B/job).
Recompute (central, prefix 100): T_tomb=24 MiB ->
**54,741** (T0 59,638); delta vs §3.3: s +186 jobs,
F -19, net +167 (+0.31%, estimated). Charge retained
189 B/job (Decision 5): charge-floor 54,547; the
improvement is headroom, not spent. Planning posture
superseded: **54,741** (§3.3's 54,574 used VA spec
marginals). Trigger equivalents: T-S1 ~50,661,
T-S2 ~58,822. Full consumption: file 39 (D-E-34).

## 4. Stop-and-report (Decision 3 instruction)

Sustainable capacity at central churn is **materially
smaller** than every prior headline: 60,631 vs 105,219
(−42%), and 55,655 with the tombstone soft reserve. If
production jobs average ≥8 updates/lifetime, the
high-churn bound (32,946) governs. The binding driver is
retained change_event accumulation under the current
audit-retention policy (P2 retains; only P1 eviction
deletes, past the horizon). Options exist — retention
horizon for change_event on live jobs, event compaction/
summarization, horizon shortening, budget change — but
**none is authorized or adopted here**; each is a policy
decision for Uzair with audit-history consequences (G7
already accepted fine-grained history loss only for
evicted jobs). Until decided, planning capacity is
55,655 (central + tombstone reserve), and G5 constants
must not freeze on m_event=0 arithmetic.

## 5. Remaining G5 blockers after this file

1. Uzair policy decision on change_event retention vs
   capacity (§4) — or acceptance of 55,655 planning
   capacity under current policy.
2. E-R01 re-proof on final VA schema (executing; must use
   m_event-aware reservation accounting — change_event
   term 416 B/event basis superseded by 363.2 maintained
   slope for retained-growth charging; E-R01 agent
   notified via checkpoint §54).
3. E-R08 B-side integration + E-R10 integrated
   re-measurement (final-head two-point slope absorbs
   ΔF_schema/m_event/F_ops; combined-peak run; PG17).
4. Gate 5 realized density (D-2 final authority).

G5 remains **partial**; E-R06 armed; no freeze, no
closure or production-readiness claim. Hosted untouched;
no hosted maintenance executed.

## 6. Skipped / not measured

PG17 repeats (both measurements), multi-occurrence churn
(1.6 occ/job), second seed, repost emission, remaining
20 indexes' REINDEX, hosted everything. Each moves E or
W only through parameters the tables expose; E-R10
re-measures at final head.
