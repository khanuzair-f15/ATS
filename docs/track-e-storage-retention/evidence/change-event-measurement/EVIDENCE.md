# Decision 3 measurement — retained `change_event` bytes/job under lifecycle churn (m_event)

**Date:** 2026-12-09. **Worktree:** `repo-ji02-storage` @ `9b0150d` (read-only; no commits).
**Harness:** disposable PG16.15 (`harness/pg16-fresh`, 127.0.0.1:55436), fresh DB
`jobindex_retention_disposable_change_event_20261209`, Alembic explicit
0024 → 0025 → 0026. DB dropped after measurement; harness left as found.
**Skills read:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices, @evidence_labelled_engineering_reports,
@integrated_state_verification.
**Status words:** pass / fail / partial / estimated / not measured / blocked.
**Question (E-R09 §2.4):** measure `m_event` — retained `change_event` B/job —
left unmeasured because the generator corpus had ≈empty `change_event`
(sensitivity −13,145 jobs @416 B/job).

## Verdicts

| Item | Verdict |
|---|---|
| Maintained bytes/event (two-point slope, VACUUM+REINDEX) | **measured: 363.2 B/event** (heap 185.4 + indexes 177.7 + TOAST 0) |
| As-generated (unmaintained) bytes/event slope | **measured: 532.3 B/event** |
| E-R01 unit cost 416 B/event | **partial** — inside the measured [363, 532] maintained↔raw band; conservative vs maintained slope by +14.5% |
| Events per content update (generic path, by kind) | **measured:** title 1, description 1, location 1, apply_url 1, **salary-only 0**, title+description 2 |
| Events per content update (Greenhouse path) | **measured:** salary-only **2** (salary_min+salary_max), title 1, description 1 |
| Birth / closure events | **measured:** 1 status event at birth; closure adds 2 (open→stale, stale→closed) |
| P2 unlink effect | **measured:** 1,600 occurrences pruned, 9,524 events unlinked, **0 events deleted**; transient +134 B/unlinked event heap growth (reusable space) |
| G7 P1 capture-and-delete effect | **measured:** 800 jobs evicted, 4,000 events deleted (5.0/job), tombstone capture sum 4,000 (exact); maintained reclaim 151.6 B/event immediate (index), remainder is heap free-space recycling |
| **m_event central** | **estimated: 2,143 B/job** (5.9 retained events/job × 363.2 B/event) |
| m_event range (low / high churn) | **estimated: 799 / 6,392 B/job** |
| Capacity @340 MiB, VA REINDEX peak-staging basis | **estimated: 60,631 jobs central** (82,576 low / 32,946 high), vs 105,219 at m_event=0 |
| Capacity with tombstone soft-cap 24 MiB also reserved | **estimated: 55,655 central** (75,798 low / 30,242 high) |

**Headline:** m_event is the largest open term in the E-R09 equation, and at
central churn it costs **−44,588 jobs (−42%)** against the 105,219 headline.
The freeze must not use headline capacities without an m_event reserve;
central planning value **2,143 B/job** (range 799–6,392).

## 1. Method

Real code paths throughout; only clock stamps were compressed (§5).

- **Seed + update + stale/close waves:** `ingest_listing` (generic
  multi-platform path, `src/jobindex/db/ingestion.py`) with an in-memory
  connector, 4 sources × 2,000 jobs = 8,000 jobs, deterministic seed
  20261128-style field generation. 15 weekly waves (simulated timeline,
  T0=2026-01-05; run `started_at` simulated).
- **Classes** (share, scheduled content updates, drop wave): stable
  (35%, 0, —), upd1 (15%, 1, —), upd3 (15%, 3, —), upd5 (10%, 5, —),
  longlived (5%, 9 effective, —), recent_closed (10%, 2, 11),
  eligible (10%, 1 effective before drop, 4). Update kinds rotate:
  title, description, salary, location, apply_url, title+description.
- **P2:** `prune_closed_job_occurrences` (real). **P1/G7:**
  `evict_closed_jobs` (real), approved sources = measurement sources
  (90 d horizon).
- **Greenhouse side sample:** `persist_greenhouse_posts`, 300 jobs,
  salary/title/description update waves (normalized-field emission).
- **Sizes:** `pg_relation_size` heap + sum of index sizes + TOAST,
  raw per wave; maintained points via VACUUM ANALYZE + REINDEX TABLE
  (AUTOCOMMIT) at wave 6 (29,909 events) and wave 14 (39,496 events) —
  two-point slope.
- VM was contended by sibling tracks during the run (load up to 8.5);
  no timing claim is made, storage sizes are contention-independent.

## 2. Raw numbers (measured)

### 2.1 Growth over churn rounds (simulated 7-day waves)

| Wave | Events | change_event total (raw B) | Status counts |
|---|---|---|---|
| 0 (seed) | 8,000 | 2,318,336 | open 8,000 |
| 1 | 13,196 | 4,579,328 | open 8,000 |
| 2 | 19,342 | 7,389,184 | open 8,000 |
| 3 | 20,803 | 7,970,816 | open 8,000 |
| 4 | 24,235 | 9,478,144 | stale 800 (eligible dropped) |
| 5 | 27,637 | 11,051,008 | stale 800 |
| 6 | 29,909 | 12,050,432 | stale 800 |
| 7 | 32,586 | 12,664,832 | stale 800 |
| 8 | 36,039 | 16,498,688 | **closed 800** (eligible) |
| 9 | 37,517 | 16,883,712 | closed 800 |
| 10 | 37,896 | 16,924,672 | closed 800 |
| 11 | 38,696 | 17,031,168 | stale 800 (recent dropped) |
| 12 | 39,496 | 17,154,048 | **closed 1,600** |
| 13–14 | 39,496 | 17,154,048 | closed 1,600 (no new updates scheduled) |

Churn-rate note: wave growth is front-loaded because the design schedules
updates in waves 1–10; it is a lifecycle shape, not a steady-state rate.
Steady-state inflow under the central scenario (U=3 updates per 45-day
lifetime, 1.5 events/update) at N=60,631: ≈42,442 events/week ≈ 15.4 MB/week
maintained (estimated arithmetic on measured unit costs).

### 2.2 Relation decomposition and slopes

| Point | Events | Heap B | Indexes B | TOAST B | Total B |
|---|---|---|---|---|---|
| Maintained @wave 6 | 29,909 | 5,357,568 | 5,292,032 | 0 | 10,690,560 |
| Maintained @wave 14 | 39,496 | 7,135,232 | 6,995,968 | 0 | 14,172,160 |
| **Maintained slope** | Δ9,587 | **185.4 B/ev** | **177.7 B/ev** | 0 | **363.2 B/ev** |
| Raw @wave 14 (pre-maintenance) | 39,496 | 7,135,232 | 9,977,856 | 0 | 17,154,048 |
| Raw slope (wave 6→12 raw totals) | Δ9,587 | — | — | 0 | **532.3 B/ev** |

Raw index bytes exceed maintained by 43% (page-split slack); the REINDEX
basis of the capacity equation (m=2,725.7) pairs with the maintained
363.2 B/event. The as-generated basis pairs with 532.3 B/event.

Per-field logical widths (`pg_column_size`, pre-retention): status
106.3 B (n=11,200), location_raw 135.0 (4,300), title 174.5 (9,204),
apply_urls 236.1 (4,928), description_hash 240.0 (9,864; 64-hex values).
No salary/company/posted_at events on the generic path in this run.

### 2.3 Retained events/job by class (pre-retention, measured)

True per-job distribution (recomputed per job; the `mean_ev` column in
`results.json` is join-weighted and superseded by this table):

| Class | Jobs | Events | Mean | p50 | p95 | Max |
|---|---|---|---|---|---|---|
| stable | 2,800 | 2,800 | 1.000 | 1 | 1 | 1 |
| upd1 | 1,200 | 3,600 | 3.000 | 3 | 5 | 5 |
| upd3 | 1,200 | 8,200 | 6.833 | 7 | 9 | 9 |
| upd5 | 800 | 8,476 | 10.595 | 11 | 13 | 13 |
| longlived | 400 | 6,896 | 17.240 | 16.5 | 20 | 20 |
| recent_closed | 800 | 5,524 | 6.905 | 7 | 9 | 9 |
| eligible | 800 | 4,000 | 5.000 | — | — | 7 |

Status transitions (measured): NULL→open 8,000; open→stale 1,600;
stale→closed 1,600. Closure therefore costs exactly 2 status events.

**Revert artifact (measured, corrected):** the generator rebuilds the
base posting on non-update waves, so each update is followed by a revert
event at the next wave (verified row-level: title change wave 1, revert
wave 2). Raw class means therefore count ≈2× the production cost of a
content change (change + revert). Production emission per update is the
change-wave emission only, derived per kind from the upd1 class and the
Greenhouse sample:

| Update kind | Generic path | Greenhouse path |
|---|---|---|
| title | 1 | 1 |
| description | 1 (description_hash) | 1 |
| salary-only | **0** (normalized salary updated silently) | **2** (salary_min, salary_max) |
| location | 1 | not sampled |
| apply_url | 1 | not sampled |
| title+description | 2 | 2 (inferred from parts) |

Finding: salary-only changes are invisible in `change_event` on the
generic path but audited on the Greenhouse path — an audit-coverage
asymmetry worth a Track B/E decision, independent of storage.

### 2.4 P2 and P1 effects (measured)

**P2** (`prune_closed_job_occurrences`, scan_complete, 11 batches):
occurrences 8,000 → 6,400 (1,600 pruned); events unlinked 9,524
(= eligible 4,000 + recent_closed 5,524, exact); events retained
39,496 → 39,496. Size: raw 17,154,048 → 17,563,648; maintained
14,172,160 → 15,450,112 (**+1,277,952 B, +134.2 B/unlinked event**).
The growth is heap dead-tuple space from the unlink UPDATEs (heap
7,135,232 → 8,503,296; VACUUM marks it reusable, only VACUUM FULL
shrinks). Steady-state cost of P2 unlinking is therefore ≈0 retained
bytes (events kept, space recycled by later inserts); the +134 B/event
is a transient high-water effect between heap compactions.

**P1/G7** (`evict_closed_jobs`, scan_complete, 9 batches, pressure
normal): eligible closed before run 800; evicted 800; tombstones
written 800; **events deleted 4,000 (5.0/evicted job)**; tombstone
`change_event_count` sum 4,000 (capture exact, G7 contract holds).
Size: maintained 15,450,112 → 14,843,904 (**−606,208 B = 151.6 B/event**
immediate reclaim, all index; heap unchanged at 8,503,296 — deleted
heap space enters the free-space map and is reused by new event
inserts). At steady state P1's storage effect is preventing retained
growth: without P1, every closed job keeps its events forever
(m_event denominator grows with cumulative closures, unbounded);
with P1, retained events are bounded by the live + within-horizon
population. Full 363.2 B/event reclaim materializes only via heap
compaction (VACUUM FULL) or reuse; reuse is the normal steady-state
mechanism, so the maintained slope remains the correct capacity term.
Note for E-R10: at central capacity `change_event` alone is ≈124 MiB;
VACUUM FULL on it needs ≈ that much workspace — plan REINDEX +
reuse, not VACUUM FULL, near budget (same conclusion class as E-R09
§3.4 for `job`).

**Post-retention retained state (measured):** 7,200 jobs, 35,496 events
= 4.93 events/job raw (revert-inflated); corrected for the revert
artifact: 1 + 1.94×1.0 + 2×0.111 = **3.17 events/job** (estimated from
measured per-kind emission) → 1,151 B/job → capacity 75,420. The
design mix (mean 1.94 updates/job) sits between the low and central
scenarios below.

## 3. m_event term (estimated from measured components)

Retained events/job at steady state:

```
E = 1 (birth) + U · e_upd + 2 · c
m_event = E · B_ev
```

- `e_upd` events/content-update: low 1.0 (generic path, single-field
  dominated, salary-heavy), central 1.5 (multi-field mix; Greenhouse
  salary events offset generic salary silence), high 2.0 (retention
  config's `EVENTS_PER_UPDATE` planning value).
- `U` mean content updates per retained job lifetime: low 1, central 3,
  high 8 (scenario assumptions — production U is **not measured**;
  hosted extraction is off, so no production churn data exists yet).
- `c` closed-but-within-horizon share of retained population: low 0.10,
  central 0.20, high 0.30 (horizon 90 d approved / 30 d unapproved;
  share depends on closure rate vs horizon — scenario assumption).
- `B_ev`: 363.2 B/event maintained (measured slope); raw-basis
  sensitivity at 532.3 B/event.

| Scenario | E (ev/job) | m_event (B/job) | Capacity @340 MiB | + tombstone 24 MiB | Raw-basis (532.3 B/ev) |
|---|---|---|---|---|---|
| Low churn | 2.2 | **799** | **82,576** | 75,798 | 75,052 |
| **Central** | 5.9 | **2,143** | **60,631** | 55,655 | 50,635 |
| High churn | 17.6 | **6,392** | **32,946** | 30,242 | 24,959 |

Capacity method (E-R09 §2.4 terms, reproduced exactly at m_event=0 →
105,219 and at 416 B/job → 92,074):
`N = (340 MiB − 9,846,755 − 9.28 MiB − 28.297 MiB − 0.633 MiB) /
(2,725.7 + 188.25 + m_event)`. Sensitivity: each retained event/job
costs ≈3,100 jobs of capacity near the central point
(≈360 jobs per MiB of fixed terms, unchanged).

Supersession: E-R09 §3.2's m_event sensitivity rows (416/832/1,248
B/job → 92,074/81,849/73,668) are superseded by the central 2,143
B/job row (60,631) for planning; the 416 B/job unit cost itself is
retained as a conservative per-event charge (measured maintained
363.2, raw 532.3) — the correction is in events/job (5.9 central,
not 1), not primarily in B/event. Freeze planning recommendation:
reserve m_event at **2,143 B/job central** with the high-churn
6,392 B/job as the bound, alongside T_tomb at the 24 MiB soft cap
(→ 55,655 central). Re-derive U and c from hosted telemetry once
extraction runs; until then both remain scenario assumptions.

## 4. What was not measured

- Production churn parameters (U, c, update-kind mix, job lifetime
  distribution): **not measured** — no hosted extraction data exists.
  Scenarios bound them; the per-kind emission table lets the parent
  re-derive E for any mix.
- Multi-occurrence jobs: this run is 1.0 occurrence/job vs the
  generator's 1.600 ratio embedded in m. Events attach to the
  updating occurrence; a job updated via two occurrences can emit
  per-occurrence events, so 1.6 occ/job could raise E for
  multi-source jobs. **Not measured** — E-R10's production-path
  corpus should include multi-occurrence updates.
- Greenhouse location/apply_url/posted_at/company event kinds:
  not sampled (title/description/salary sampled).
- PG17: not measured (PG16 only, per task).
- `fetch_run` growth from churn (F_ops term): events reference
  fetch_run rows; run-row retention cost is E-R09's F_ops, unchanged
  by this measurement.
- Repost/rejoin event emission (status open on rejoin): not exercised.

## 5. Method deviations and honesty notes

1. **Clock-stamp compression (simulated):** generic ingestion stamps
   `stale_since_at`/`closure_evidence_at` with real wall-clock
   (`persist_now = datetime.now(UTC)`), ignoring the `now` parameter
   for those stamps. Elapsed time was simulated by backdating only
   those stamps between waves (stale stamp → simulated stale wave
   −4 d; eligible closure stamp −120 d before eviction). All
   transitions, the closure view, P2 and P1 executed through real
   code. Side finding: closure requires a prior successful complete
   run started after `stale_since_at`, so closure lands one listing
   after the 72 h threshold in this path — real behaviour, recorded.
2. **Revert artifact (measured, corrected in §2.3/§3):** generator
   rebuilds base postings on non-update waves, doubling raw
   events/update (change + revert). Scenario math uses change-wave
   emission only.
3. **Synthetic content:** titles carry a unique requisition token and
   200 companies to keep dedup candidate sets corpus-realistic
   (single-company corpora make `_assign_dedup` quadratic and exact
   title repeats broke the canonical trigger in run 2 — recorded,
   fixed by content diversity, not by code change). Title lengths
   (~38 chars) and apply URLs (~65 chars) are realistic; description
   bodies affect only hash events (64-hex), as in production.
4. **Run history:** run 1 killed (dedup quadratic), run 2 failed at
   wave 0 (canonical trigger, exact-duplicate titles), run 3 failed
   at the wave-6 maintained point (VACUUM in transaction; waves 0–6
   committed), resume runs completed waves 7–14 + P2/P1/GH. All
   numbers above are from the final committed state; wave 0–6
   snapshots are from run 3's log (`run.log`), waves 7–14 from
   `resume2.log`. `results.json` carries the merged record; its
   `class_*_retention.mean_ev/p50/p95` fields are join-weighted and
   superseded by §2.3's per-job recomputation.
5. No repo code was modified; no commits made. Scripts:
   `measure_change_event.py`, `resume_measure.py`; raw record:
   `results.json`, `run.log`, `resume.log`, `resume2.log` (this dir).

Skipped (ponytail): PG17 repeat, multi-occurrence churn, and a
second seed — each changes E only through parameters the scenario
table already exposes. Risk to know: central capacity 60,631 rests
on assumed U=3/c=0.20; if production jobs average ≥8 updates, the
high-churn bound (32,946) governs and the 400 MiB budget forces
either shorter horizons, event pruning for live jobs, or a budget
decision — none of which this measurement authorizes.
