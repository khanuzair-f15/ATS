# 18 — E4: Tombstone Pressure Controls Audit (S-2 vs U-6 Option A)

**Assignment:** JI-PROMPT-2026-12-08-07 E4. Read-only audit of Phase 3
S-2 implementation-in-progress (worktree `repo-ji02-storage`, branch
HEAD `9b48df8` at audit time) + safeguards design §4 against approved
Option A only. No code changed.
**Mandatory skills read:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices (lock-deadlock-prevention,
monitor-vacuum-analyze applied below).
**Status words:** pass / fail / partial / measured / estimated /
not measured / blocked.

## 0. Verdict: **partial** — core Option A controls conform; 3 findings to close in Phase 3/4

Frozen caps, five bands, tightening scope, hard-cap pauses, the
never-delete rule, λ̂≥100 early review, growth projection, and the
reclaimed-vs-reusable labelling all conform in code. Three gaps:
**(F1)** no prune path for *expired* `closed_evicted` rows (design
§1063 requires prune after shed_stage=2) — the sub-budget can never
recover bytes at horizon expiry; **(F2)** the automatic-response
operations (reconcile/shed/evict) and the review-artifact sink have no
production caller yet — cadence wiring is Phase 3's remaining work;
**(F3)** Over-soft shedding is not incrementally more aggressive than
Pressure, and the artifact lacks an explicit shed-but-not-yet-reclaimed
byte figure (design §4.4). None of these relaxes an Option A boundary;
all three are completion items, not redesigns.

## 1. Conformance table (Option A clause → evidence)

| Option A clause | Implementation evidence | Verdict |
|---|---|---|
| Soft 24 MiB / hard 40 MiB frozen | `TOMBSTONE_SOFT_CAP_BYTES = 24*_MIB`, `TOMBSTONE_HARD_CAP_BYTES = 40*_MIB` (retention.py:222–223), freeze comment records U-6 resolution 2026-12-08 14:58 IST; `AdmissionConfig` defaults carry the same values | **pass** |
| Five bands | `PressureBand` NORMAL/WATCH/PRESSURE/OVER_SOFT/OVER_HARD; `pressure_band()` thresholds 0.50/0.75 of soft, ≥soft, >hard (2244–2254). Exactly 40 MiB → OVER_SOFT (design: over-hard is >40) | **pass** |
| Automatic = field-shedding + admission tightening only | Tightening: `pressure_tightening_factor` — Pressure ×0.75 unapproved only, Over-soft ×0.75 all (2257–2263), applied to source quota in `reserve_admission` (2695). Shedding: `shed_tombstone_fields` stage 1/2 (4128+). No other automatic response exists in the S-2 paths | **pass** (but see F2/F3) |
| Hard cap pauses eviction | Eviction checks band before run and per batch; OVER_HARD → `blocked_tombstone_budget`, zero evictions (1413–1417, 1461–1465) | **pass** |
| Hard cap pauses new-job admission; deferred writes still succeed | `ceiling = None` at OVER_HARD (2673–2674) → every new posting defers with reason; deferred tombstone charges are budget-visible but never block the deferred write itself (comment + flow 2725–2760) | **pass** |
| Unexpired `closed_evicted` never deleted | Only `DELETE FROM job_tombstone` in the module is `_PRUNE_DEFERRED_AUDIT_SQL` (kind=`quota_deferred`, terminal states, 30 d audit). Closed-evicted expiry is an `UPDATE … state='expired' WHERE expires_at <= now` (1632–1641) — no deletion path at any pressure | **pass** |
| 3-year horizon, never automatic | `TOMBSTONE_HORIZON_YEARS = 3`; `evaluate_pressure_transition` never mutates horizons; artifact decision block starts pending; T-S2-06 asserts this | **pass** |
| Early review at measured λ̂ ≥100/day | `U6_EARLY_REVIEW_LAMBDA_PER_DAY = 100`; λ̂ = trailing-30d `closed_evicted` creations ÷ 30 read from the DB (`tombstone_growth_metrics`); trigger `early_review_lambda` with 65% re-arm hysteresis | **pass** (edge note §3) |
| Growth monitoring + time-to-threshold projection | 7d vs 30d sudden-growth trigger (≥100/day and ≥2×); `_projected_days_to_cap` for soft (30 d window) and hard (90 d window), sustained + recent variants in artifact; all labelled estimated | **pass** (basis limits §3) |
| Reclaimed vs reusable distinction | `tombstone_storage_breakdown`: physical = `pg_total_relation_size` (measured), dead tuples labelled estimated, reusable/physically-reclaimed = `None`/`not measured`; `ShedReport.physically_reclaimed_bytes` stays `None`; shed savings labelled estimated maintenance-realised (99/52 B/row measured post-VACUUM-FULL basis) | **pass** (F3 residue) |
| Band-entry artifacts, hysteresis, monthly ≥Pressure, drift trigger | `evaluate_pressure_transition`: one artifact per genuine crossing, re-arm at 65% of threshold; `monthly_pressure` at ≥Pressure every 30 d; `drift_breach` always triggers. S-2 state persisted in `storage_budget_state.relation_bytes["_s2"]` | **pass** |
| Review artifact completeness (§4.5/T-S2-05) | Bytes+counts by kind×state×shed×age bucket (measured), eviction/repost rates (measured; rejoined split estimated with basis), days-to-hard under 4 scenarios (estimated), jobs displaced at 385/MiB Phase 0 basis (estimated), duplicate-cluster incidents `not measured` (honest), recommendation with accept/reject consequences | **pass** |
| Cap accounting basis | `pg_total_relation_size('job_tombstone')` — physical occupancy incl. indexes/TOAST/dead space, per design §4.2 | **pass** (measured) |
| Tests T-S2-01/03/05/06 + U-6 λ̂ | `tests/db/test_tombstone_pressure_db.py`: band crossings+hysteresis, hard-cap pause, artifact completeness, horizon immutability, λ̂ from realized growth. T-S2-02 shed-repost covered Phase 2 (`test_t_s5_06_shed_stage2_repost_new_canonical`) | **pass** (in-progress; Phase 3 not yet closed) |

## 2. Findings

### F1 — Expired `closed_evicted` rows are never pruned (**partial**, medium)
Design §1063: at expiry, "prune only after shed_stage=2, in batches,
counts in artifact". Code implements the expiry transition but no
prune: expired rows accumulate indefinitely and keep counting toward
`pg_total_relation_size`. Consequence: horizon expiry never returns
sub-budget headroom, so an over-hard state becomes absorbing even
after the 3-year horizon elapses (recovery would need manual action).
This binds only at ≥3-year operation or sustained high λ̂, so it is
not a Phase 3 blocker, but it must land before Phase 4 closure:
batched prune of `closed_evicted` rows with `state='expired' AND
shed_stage=2` (shed first if stage<2), counts surfaced in the review
artifact. Unexpired rows remain untouchable — the prune predicate
must be expiry-gated exactly as `_EXPIRE_CLOSED_EVICTED_SQL` is.

### F2 — Automatic-response cadence not yet wired (**partial**, Phase 3 completion item)
`reconcile_storage_budget`, `shed_tombstone_fields`, and eviction are
complete callable operations with DB tests, but no production caller
in `cloud/` or `scheduler/` invokes them yet (admission wiring is
live; Gate A scheduler policy is wired). The review artifact is built
and returned in `ReconciliationResult.artifact` but has no persistence
sink (design §4.5 expects an append-only record with the decision
appended). Phase 3 must name: who calls reconcile (cadence
`RECONCILE_CADENCE_S = 300` exists), who calls shed/evict and on what
trigger (band entry vs schedule), and where artifacts persist.
Until then "automatic" is true of the operations, not of the running
system — label Phase 3 S-2 accordingly in its close-out.

### F3 — Over-soft aggressiveness + shed-but-unreclaimed figure (**partial**, minor)
Design §4.3 Over-soft: "field-shed aggressively (all eligible
stages)". Code runs the same eligibility at Pressure and Over-soft
(stage-1 age 180 d at ≥Pressure; stage-2 cluster-dead or ≥730 d).
Both stages do run, so "all eligible" is defensible, but there is no
incremental Over-soft step; if Phase 3 intends one (e.g. stage-1 age
→ 90 d at Over-soft), it needs a named constant + test, not silent
drift. Separately, §4.4 requires the artifact to report
shed-but-not-yet-reclaimed bytes; the artifact reports dead tuples
(estimated) but no byte figure tying shed batches to unreclaimed
space. Add `est_reusable_bytes` accumulated from shed batch logs
(estimated) alongside the measured physical size.

## 3. Measured vs estimated discipline (checked)

- **Measured:** tombstone physical bytes (relation size), counts by
  kind×state×shed×age, trailing creation counts (λ̂ numerator),
  per-row costs 384.2/599.7 B/row and shed savings 99/52 B/row
  (Phase 2 W1, post-VACUUM-FULL), Phase 0 job marginals.
- **Estimated (labelled in code/artifact):** growth bytes/day
  (rate × per-row cost), all projections, tightening factor ×0.75,
  shed ages, sudden-growth/projected-window thresholds, jobs
  displaced, rejoined-repost split, dead-tuple counts.
- **Not measured (labelled):** hosted λ (extraction never run),
  reusable-within-relation bytes, physically reclaimed bytes per shed
  run, duplicate-cluster incidents, cluster-death rate.
- **λ≈115/day** appears only as a measured-cost scenario with the
  explicit "not measured hosted traffic" label (constants comment +
  artifact `breach_scenario_label`). **pass**.
- Projection basis limits (honest, conservative direction):
  growth/day is gross inflow — it ignores expiry outflow and shed
  savings, so projections fire *early*, never late. λ̂ divides by 30
  even with <30 d of history (dilutes early-life rate); the 7d
  sudden-growth trigger covers that window. `days_to_hard` scenario
  math is closed-only (deferred share excluded) — acceptable for a
  review artifact, stated basis required at Phase 4 freeze.

## 4. Residual risks carried (not deviations)

- Stage-2 age path (≥730 d) can shed `cluster_id` while the cluster
  still has live jobs — design §4.4 explicitly permits this; dedup
  safety rests on `content_hash` + origin identity, and duplicate-
  cluster incidence is **not measured**. Phase 4 must either measure
  it or record the accepted risk with the artifact counter live.
- Deferred inventory tail (13b §3): over-hard permits deferred
  writes while eviction pause stops quota-freeing; bounded only by
  denied live inventory. Surfacing exists (deferred-by-source×reason
  in artifact); no automatic bound by design.
- Shed is age-gated: at λ̂≥500/day Pressure arrives before any row is
  shed-eligible (13b §6) — admission tightening + review are the
  only effective responses there. Code matches design; recorded so
  Phase 4 does not misread shed as a fast-growth control.
- Cap accounting credits shed savings only after VACUUM
  FULL/REINDEX-class maintenance (U-09 cadence); autovacuum-only
  realised saving is **not measured**. F2's cadence wiring must
  bundle shed with maintenance or the λ̂=100 equilibrium breaches
  hard on the heap-only floor (≈42 MiB combined, 13b §4).

## 5. E4 disposition for Phase 3 close-out / Phase 4

1. F1 prune path + test (expired∧stage2 only; unexpired count
   unchanged assertion mirrors T-S2-03).
2. F2 cadence + artifact sink named and wired, or S-2 labelled
   "operations pass, automation partial" at Phase 3 gate.
3. F3 either implement Over-soft increment + unreclaimed figure, or
   record design-interpretation acceptance in the Phase 3 report.
4. No Option A boundary may move to close these: caps, horizon,
   never-delete, and tightening scope stay frozen.

Skipped (ponytail): no re-derivation of caps (13b stands), no new
measurement runs (audit is code+design inspection; DB tests cited as
written, Phase 3 owns their execution evidence), no B/C constant
review (M18/S5 are Phase 4 inputs, file 20).
Risk to know: audit is against worktree HEAD `9b48df8` mid-Phase-3;
concurrent Phase 3 commits after this audit need a delta check at
Phase 3 close-out.
