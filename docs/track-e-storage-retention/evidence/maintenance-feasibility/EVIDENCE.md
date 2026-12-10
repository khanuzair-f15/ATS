# Maintenance feasibility at ~105k scale — Track E Decision 4

**Date:** 2026-12-09. **Worktree:** `repo-ji02-storage` @ `9b0150d`
(local only, no commits). **Environment:** disposable PG16.16
(`harness/pg16-fresh`, port 55436, socket `/tmp/tracke-pg16-run`),
`NO_PROXY` sanitized; sibling E-R01 reproof DB active on the same
cluster during parts of the run (timings partial for acceptance).
**Status words:** pass / fail / partial / estimated / not measured /
blocked. **Artifacts:** `measure.py`, `results.json`, `measure.log`
in this directory. Test DB `jobindex_maint_feas_20261209` dropped
after the run (verified §7).

## 1. Method

- Corpus: clone (`CREATE DATABASE … TEMPLATE`) of the Phase 0
  125,000-job corpus (generator seed 20261128, @0024), migrated
  stepwise **0024 → 0025 → 0026** (explicit revisions, read back
  `0026_fetch_run_deferred_overflow`). Baseline DB 323.22 MiB,
  125,000 jobs / 180,199 occurrences. Label: measured.
- Churn round 1 (bloat creation): evict 19,781 unclustered jobs
  (125,000 → **105,219**, the E-R09 corrected VA capacity) with
  their occurrences; 3 update waves × 31,500 jobs on `title`
  (indexed → non-HOT, dead index entries in trgm/GIN/tsvector
  indexes); 2 waves × 60,000 occurrences on `source_url`.
  Autovacuum disabled on `job`/`job_occurrence` during churn so
  bloat is present to measure (production autovacuum would clear
  heap dead tuples continuously; index bloat from non-HOT updates
  is not autovacuum-reclaimed the same way — see §4 caveat).
  Eviction ran in `session_replication_role=replica` for the
  synthetic delete only (per-row FK checks on the unindexed
  `merged_into_job_id` self-FK made the guarded delete O(n²),
  >12 min without completing; the eviction set is FK-safe by
  construction and dead-tuple outcome is identical). Labelled
  deviation; bloat numbers unaffected.
- Measurements: `pg_database_size` + per-relation/per-index sizes
  + `n_dead_tup` at each stage; `pg_stat_database.temp_bytes`
  deltas; DB-size sampled every 0.5 s during maintenance for peak
  transient; concurrent read/write probe (SELECT + single-row
  UPDATE loop) during each maintenance operation.

## 2. Bloat state at 105,219 jobs — measured

| Stage | DB MiB | job dead | occ dead |
|---|---|---|---|
| Baseline 125k @0026 | 323.22 | — | — |
| Bloated 105,219 | **496.06** | 134,062 | 148,449 |
| After VACUUM | 496.07 | 0 | 0 |
| After reuse wave (20k updates) | 497.06 | 20,000 | 0 |
| Pre-REINDEX | 497.41 | 50,000 | 10,000 |
| After 4× REINDEX CONCURRENTLY | 440.38 | 50,000 | 10,149 |
| Regrowth round 1 | 444.91 | 55,260 | 19,749 |
| Regrowth round 2 | 453.31 | 60,520 | 29,349 |
| After VACUUM FULL job | 307.64 | (stale stats) | 29,350 |

Growth is index-dominated: `job` indexes 67.33 → 147.91 MiB,
`job_occurrence` indexes 49.16 → 97.65 MiB (heap sizes unchanged
at 131.58 / 106.66 MiB — update versions fit existing free
space). The unmaintained trajectory at this churn intensity
breaches the 400 MiB hard budget well before 105k live jobs —
confirming E-R09's oscillation note: the 105,219 REINDEX-basis
capacity is sustainable only under a maintenance cadence.
Churn intensity here (94,500 non-HOT job updates ≈ 0.9/job) is
simulated, not a production measurement. Label: measured sizes,
simulated intensity.

## 3. VACUUM (non-FULL) — pass (reusable, not returned)

- Duration 83.7 s (both tables), temp_bytes delta 0.
- DB size 496.06 → 496.07 MiB: **nothing returned to the OS**
  (no end-of-table truncation available). Dead tuples 134,062 /
  148,449 → 0.
- Reuse proof: a subsequent 20,000-update wave grew the DB by
  only +0.99 MiB (freed space reused in place).
- Verdict: VACUUM makes bloat space reusable but does not shrink
  `pg_database_size`; it cannot by itself restore budget
  headroom. Index bloat is untouched by VACUUM.

## 4. REINDEX CONCURRENTLY (largest indexes) — pass

| Index | Before MiB | After MiB | Peak transient MiB | Duration s | temp MiB | Probe max ms | Probe errors |
|---|---|---|---|---|---|---|---|
| occurrence_identity | 29.62 | 11.85 | +11.85 | 3.1 | 10.44 | 779.9 | 0 |
| job_keyword_location_trgm | 21.31 | 6.38 | +6.38 | 7.5 | 0 | 183.8 | 0 |
| job_origin_identity | 20.82 | 8.78 | +8.78 | 1.8 | 7.73 | 165.1 | 0 |
| job_location_trgm | 16.49 | 4.23 | +4.23 | 7.2 | 0 | 245.7 | 0 |

- **Workspace = new (maintained) index size, exactly**: sampled
  DB peak minus pre-REINDEX size equals the rebuilt index size
  in all four cases (old + new coexist until swap). Workspace
  does **not** scale with bloat degree — only with live index
  size. Largest workspace at this scale: **11.85 MiB**
  (occurrence_identity @141,750 occurrences ≈ 87.7 B/occurrence;
  at E-R09's 1.6 occ/job ratio ≈ 14.1 MiB estimated).
- Physical reclamation: 4 indexes shrank 88.24 → 31.24 MiB;
  DB 497.41 → 440.38 MiB (−57.03 MiB, matches index shrink).
  Bloated/maintained ratios 2.5×–3.9×.
- Lock impact: probe reads+writes completed throughout, 0
  errors; worst single probe op 780 ms (contention with
  validation scans, not blocking). REINDEX CONCURRENTLY's
  ShareUpdateExclusiveLock is compatible with DML — measured.
- temp_bytes spill (sort) up to 10.44 MiB: filesystem pressure
  outside `pg_database_size`; the 400 MiB budget is DB-size
  based (E-R09), so spill does not consume budget headroom but
  must fit instance disk.
- Remaining indexes (24 total on the two tables) were not
  reindexed; full-maintenance size is estimated §6. Label:
  pass for the four largest; partial for the full set.

## 5. VACUUM FULL job — fail near budget (confirms E-R09 §3.4)

- Workspace peak **+108.87 MiB** sampled (new heap+indexes copy
  coexists), duration 30.1 s, temp_bytes 27.8 MiB.
- Lock impact: probe blocked for the full duration (1 op,
  30,624 ms) — ACCESS EXCLUSIVE, measured.
- Result: DB 453.31 → 307.64 MiB (job heap 131.58 → 55.98 MiB).
- Verdict: workspace ≈ maintained relation total (108.85 MiB
  here; E-R09 estimated ≈167 MiB at full 1.6 occ/job ratios —
  same order). Near the 400 MiB ceiling VACUUM FULL does not
  fit alongside staging peak; it must not be the maintenance
  plan. Per-index REINDEX CONCURRENTLY is the feasible path.

## 6. Post-maintenance regrowth + safe trigger derivation

Simulated churn round = 5,260 job title updates (5% touch) +
8,000 occurrence updates + 1,600 non-live occurrence deletes,
labelled one simulated day-equivalent at a 5% daily touch rate:

- Round 1: +4.53 MiB (partially absorbed by vacuumed free space)
- Round 2: **+8.40 MiB** (steady-state; ≈80 B/job/sim-day)
- Index regrowth dominates (job indexes 114.5 → 128.9 MiB over
  two rounds; heap flat). With production autovacuum on, heap
  dead space recycles continuously, but non-HOT index bloat
  accumulates until REINDEX — the cadence driver. Label:
  simulated rate, measured bytes.

Fully-maintained size at 105,219 (estimated): after VACUUM FULL
job (307.64 MiB) minus residual occurrence-index bloat
(79.88 MiB measured vs ≈38 MiB maintained at 138,550 occ,
scaled from baseline) ≈ **266 MiB**; consistent with the
Phase 0 REINDEX slope (282.9 MiB at 1.6 occ/job; this corpus
ran 1.32 occ/job after eviction).

**Trigger derivation** (hard ceiling 400 MiB; W = largest-index
workspace 15 MiB planning value = 14.1 estimated at 1.6 occ/job
rounded up; staging swing = peak 28.297 − floor 1.297 = 27.0
MiB if maintenance coincides with a staging peak; limiter
9.28 MiB is inside DB size already and needs no separate term;
safety margin 10 MiB):

- Unconditional trigger: 400 − 15 − 27.0 − 10 = **348 MiB**.
- With off-peak-only maintenance (staging at floor enforced):
  400 − 15 − 10 = 375 MiB, so **T-S2 360 MiB** binds first and
  is safe (40 MiB headroom ≥ W + margin).
- Cadence condition: run REINDEX CONCURRENTLY on the largest
  indexes when DB size ≥ trigger **or** any top index exceeds
  ~1.5× its maintained size, whichever first. At the simulated
  5% daily touch (≈8.4 MiB/day steady regrowth), post-maintenance
  size with staging at floor ≈313 MiB reaches 348 MiB in ≈4
  simulated days; cadence scales inversely with touch rate
  (≈2 days at 10%/day, ≈8 days at 2.5%/day). Admission (S-1)
  already keys on actual DB size, so a missed cadence degrades
  capacity (deferral/eviction) rather than breaching 400 MiB —
  provided the trigger leaves W headroom, which 348 MiB does.

## 7. Supabase compatibility — assessment (hosted not measured)

From repo records (migrations 0021/0022/0025) + Supabase skill
docs; **no hosted execution**:

- **Privilege**: PG16 REINDEX requires owning the index/table
  (PG17+ adds the MAINTAIN privilege alternative). Supabase
  tables created by migrations are owned by the `postgres`
  role; the operator connecting as `postgres` can REINDEX
  CONCURRENTLY. App roles cannot: `search_reader` is
  read-only column-granted and explicitly REVOKEd on
  0021/0022/0025 tables; `search_limiter` holds DML on the
  rate bucket only; `anon`/`authenticated` are revoked.
  Maintenance is an operator action, never an app-path action.
- **Pooler**: REINDEX CONCURRENTLY cannot run inside a
  transaction block. Supavisor transaction mode (port 6543)
  wraps statements transactionally and does not support
  CONCURRENTLY operations; use the direct connection or
  session mode (port 5432), single statement, autocommit.
  The app's NullPool per-request connections are not a
  maintenance route.
- **Timeouts**: API roles carry statement timeouts (PostgREST
  path); a direct `postgres` session should still set
  `statement_timeout=0` and a bounded `lock_timeout` with
  retry explicitly. Local durations were 1.8–7.5 s per index;
  hosted durations are not measured.
- **Scheduling**: pg_cron is available on Supabase for the
  cadence job (adoption needs separate approval; not assessed
  beyond availability).
- Verdict: **feasible via operator direct connection as
  `postgres`**; blocked via app roles / transaction pooler.
  Label: assessment — hosted execution not measured, per the
  no-live-Supabase rule.

## 8. Verdicts

| Question | Verdict |
|---|---|
| Per-index REINDEX CONCURRENTLY workspace at 105k | **pass** — max 11.85 MiB measured (= maintained index size); fits headroom at trigger |
| Lock impact of REINDEX CONCURRENTLY | **pass** — 0 probe errors, worst op 780 ms |
| VACUUM reclamation | **pass** — reusable in place, 0 returned to OS |
| VACUUM FULL near budget | **fail** — +108.87 MiB workspace, 30.6 s full block; not the plan |
| Regrowth rate | **partial** — 8.40 MiB/sim-day at 5% touch (simulated rate) |
| Safe trigger | **estimated** — 348 MiB unconditional; T-S2 360 MiB with off-peak condition |
| Supabase compatibility | **partial** — feasible as `postgres` via direct/session connection; hosted not measured |

Cleanup: test DB `jobindex_maint_feas_20261209` dropped after
measurement; template `jobindex_benchmark_disposable` untouched.
Skipped: full 24-index REINDEX sweep (4 largest measured;
workspace rule — new index size — is size-proportional and the
largest bounds the rest); PG17 repeat (task scoped PG16);
hosted Supabase execution (prohibited). Risk: regrowth cadence
rests on the simulated 5% touch rate — production touch rate
remains unmeasured and moves the cadence linearly.
