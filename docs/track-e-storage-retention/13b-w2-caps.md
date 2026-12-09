# 13b — W2: S-2 Tombstone Sub-Budget Cap Re-Derivation (Track E Phase 2)

**Prompt:** JI-PROMPT-2026-12-08-02 Phase 2, workstream W2 (S-2 cap
re-derivation from W1 measured per-row costs; constants comments; no
eviction implementation — that is W3).
**Worktree/branch:** `~/workspace/jobindex-q22/repo-ji02-storage`,
`ji-2026-12-08-02-storage-retention` @ `11fbeaa` (0025 landed).
**Inputs:** W1 deliverable 13a §4 (measured per-row costs);
SAFEGUARDS_DESIGN §4 (S-2), §6.4/§7.3 (deferred lifecycle); Phase 0
anatomy (file 10) marginal job costs.
**Mandatory skills:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices — all read before work; none
unavailable.
**Status words:** pass / fail / partial / measured / estimated /
assumed (scenario input, not measured) / not measured / blocked.
**Environment:** arithmetic only — no database run in W2. Every number
below is arithmetic on W1/Phase 0 measured inputs plus stated scenario
assumptions; λ itself is **not measured** (extraction has never run
hosted; hosted corpus is 152 jobs).

## 0. Verdict: STOP-AND-REPORT (caps not frozen)

**The calibration gate triggers.** Materiality prong 1 — *hard cap
would need >40 MiB at λ≤250* — is met on the measured basis:

- At λ=250/day the 3-year equilibrium is **78.6 MiB closed-only**
  (normal shedding, maintained basis) and **87.1 MiB combined** with
  the central `quota_deferred` share — 2.0–2.2× the 40 MiB hard cap.
  Containing λ=250/3yr would need a hard cap of ≈88 MiB (25.9% of
  usable budget), not 40 MiB.
- At λ=100/day the equilibrium is 31.4 MiB closed-only shed-adjusted
  but **40.1 MiB unshed** and ≈42 MiB combined on the heap-only
  (no index-rebuild maintenance) floor — i.e. λ=100 fits under the
  hard cap *only if* field-shedding plus VACUUM FULL/REINDEX-class
  maintenance actually realise the measured savings.
- The hard-cap breach threshold is **λ≈115/day combined central**
  (127/day closed-only maintained; 100/day unshed) — not the design's
  λ≥500/day. The design's U-6 premise ("3-year horizon unaffordable
  at λ≥500") is superseded: on measured costs it is unaffordable
  above roughly λ≈100–127/day.

Materiality prong 2 (soft cap unreachable) does **not** trigger: the
soft cap is reached at equilibrium for λ≥69/day combined (≥76/day
closed-only). Below that the equilibrium sits in Normal/Watch, which
is the correct no-pressure state, not a dead trigger.

Per the gate rule the caps are **not silently frozen**. §7 tables four
options with consequences. **W2 recommendation: Option A** — keep
24/40 MiB as *trigger* caps (values unchanged, so W3 implements
against them provisionally), move the U-6 early-review trigger to a
measured trailing-30d eviction rate λ̂ ≥100/day, and let the
cap-vs-horizon decision be taken at the first Pressure-band review
when λ̂ is measured rather than assumed. Constants comments are
updated to the measured basis with the pending-decision state named
(§8); no cap value changes in this workstream.

## 1. Inputs and method

Measured inputs (W1, disposable PG16, 10,000 representative rows/kind,
VACUUM ANALYZE; shed savings after VACUUM FULL — 13a §4):

| Input | Value | Label |
|---|---|---|
| `closed_evicted` all-in | 384.2 B/row (heap 256.4, index 124.5) | measured |
| `quota_deferred` all-in | 599.7 B/row (heap 430.9, index 168.8) | measured |
| Shed stage 1 saving | 99.1 B/row (heap 21.3; remainder index rebuild) | measured |
| Shed stage 2 saving | 51.6 B/row (incremental after stage 1) | measured |
| Job marginal cost | 3,400.0 B/job as-generated; 2,725.7 REINDEX-maintained | measured (Phase 0) |
| Budget | 400 MiB hard; 340 MiB planning-usable | approved direction |

Derived row costs (estimated arithmetic on measured inputs):
unshed 384.2; stage-1-shed 285.1; stage-2-shed 233.5 B/row.

**Maintenance caveat (load-bearing).** The 99.1/51.6 B/row savings were
measured after VACUUM FULL; stage-1 heap saving alone is 21.3 B/row,
the rest is index rebuild. Cap accounting reads
`pg_total_relation_size`, which does not credit shed savings until
maintenance shrinks heap+indexes. Two bases are carried throughout:
*maintained* (VACUUM FULL/REINDEX cadence realises full savings) and
*heap-only floor* (stage-1 21.3 B/row, stage-2 heap saving assumed 0
— stage-2 heap/index split was not measured in W1). The truth under
autovacuum-only operation lies between; where it lies is **not
measured**.

**Equilibrium model (closed_evicted).** Constant inflow λ/day
(assumed scenario), horizon H=1,095 days (3×365), expiry at H. In
equilibrium ages are uniform on [0,H], so average cost is the
age-weighted mean. Normal shed ages (design §4.4 / constants):
stage 1 ≥365d, stage 2 ≥730d (cluster-dead stage 2 earlier —
cluster-death rate not measured; age-only is the conservative bound).
Average cost: unshed 384.2; normal shed **300.9**; pressure shed
(stage-1 age 180d) **284.2**; instant-full-shed floor 233.5 B/row.
Equilibrium bytes = λ × H × avg. Growth-phase times-to-band are the
piecewise integral of the same age structure (before expiry begins,
bytes grow monotonically to equilibrium).

λ interpretation (estimated): λ is the eviction rate, which in corpus
equilibrium ≈ admission rate ≈ corpus turnover. λ=100/250/500/1,000
per day implies mean job lifetime ≈1,000/400/200/100 days on a
100K corpus. All five scenarios are scale-up futures, not current
state.

## 2. closed_evicted scenarios (λ ∈ {50,100,250,500,1000})

Equilibrium at 3-year horizon, closed-only (estimated arithmetic on
measured costs; λ assumed):

| λ/day | Rows at eq. | Unshed | Normal shed | Pressure shed | Full-shed floor | Band at eq. (normal shed) |
|---|---|---|---|---|---|---|
| 50 | 54,750 | 20.1 MiB | 15.7 MiB | 14.8 MiB | 12.2 MiB | Watch (12–18) |
| 100 | 109,500 | 40.1 MiB | 31.4 MiB | 29.7 MiB | 24.4 MiB | Over soft (24–40) |
| 250 | 273,750 | 100.3 MiB | 78.6 MiB | 74.2 MiB | 61.0 MiB | Over hard (>40) |
| 500 | 547,500 | 200.6 MiB | 157.1 MiB | 148.4 MiB | 121.9 MiB | Over hard |
| 1,000 | 1,095,000 | 401.2 MiB | 314.3 MiB | 296.8 MiB | 243.8 MiB | Over hard (≈ whole budget unshed) |

"Over hard" equilibria are counterfactual: the hard cap pauses
eviction at 40 MiB, so the equilibrium is never reached — the system
enters the pause state at the times below and closed jobs accumulate
as full job rows instead (§4).

Time from empty to each band threshold, closed-only, normal shed ages
(estimated; days):

| λ/day | Watch 12 MiB | Pressure 18 MiB | Soft 24 MiB | Hard 40 MiB | Soft→hard transit |
|---|---|---|---|---|---|
| 50 | 762 | never (eq. 15.7) | never | never | — |
| 100 | 328 | 536 | 762 | never (eq. 31.4) | — |
| 250 | 132 | 197 | 263 | 462 (≈526 with pressure shed ages, estimated upper bound) | 199 |
| 500 | 66 | 99 | 132 | 219 (≈232 pressure-shed bound) | 87 |
| 1,000 | 33 | 50 | 66 | 110 | 44 |

Equilibrium breach thresholds (λ at which equilibrium = cap,
closed-only): soft 24 MiB at λ=76 (normal shed) / 60 (unshed);
hard 40 MiB at λ=127 (normal shed) / 135 (pressure shed) / 164
(full-shed floor) / 100 (unshed). Heap-only floor: hard breach at
λ≈104.

**Shed effect on equilibrium (measured-basis):** normal shedding cuts
equilibrium by 21.7% vs unshed (300.9 vs 384.2 B/row average);
pressure ages add a further 5.6% (284.2). Even the theoretical
full-shed floor (every row at 233.5 B from birth — impossible, shed
is age-gated) leaves λ=250 at 61.0 MiB > 40 MiB. **Shedding alone
cannot make λ≥250/3yr fit under a 40 MiB hard cap** (estimated,
floor-proof).

## 3. quota_deferred model (separate dynamics)

Deferred rows differ structurally (design §6.4/§7.3): active until
admission or expiry; expiry is `last_seen_at + 30d`, *refreshed on
every re-presentation*; terminal rows (admitted/expired) are retained
30d audit then pruned. Deferral inflow δ/day counts *new* deferred
identities (re-deferrals update the same row). By Little's law,
equilibrium count = δ × (mean active residence R + 30d audit);
bytes = count × 599.7 B (measured). R and δ are **not measured** —
scenarios only:

| δ/day | R+30 = 37d (R=7) | 60d (R=30, central) | 120d (R=90, adverse) |
|---|---|---|---|
| 10 | 0.2 MiB | 0.3 MiB | 0.7 MiB |
| 50 | 1.1 MiB | 1.7 MiB | 3.4 MiB |
| 100 | 2.1 MiB | 3.4 MiB | 6.9 MiB |
| 250 | 5.3 MiB | 8.6 MiB | 17.2 MiB |
| 500 | 10.6 MiB | 17.2 MiB | 34.3 MiB |
| 1,000 | 21.2 MiB | 34.3 MiB | 68.6 MiB |

Stated assumptions bounding δ (estimated): δ≈0 while the corpus is
below Gate A/quota ceilings, except per-source quota bursts and
`accounting_stale` fail-closed episodes. At the budget ceiling,
steady-state admissions are bounded by eviction-freed bytes, so
throughput through the deferred state is ≤λ; δ=λ (every admission
passes through deferral) is the churn upper bound used for the
central combined case. R is set by pull-forward (1h, estimated) plus
source refresh cadence plus wait-for-freed-quota; R=30d central is an
assumption, not a measurement.

**Inventory-bounded tail (not measured, named risk).** A posting that
stays live upstream while its source's quota binds refreshes
`expires_at` indefinitely — its deferred row is bounded by upstream
live inventory, not by the 30d horizon. Deferred bytes can therefore
exceed the churn scenarios above if denied live inventory is large.
Design §4.3 permits deferred writes over the hard cap (safety valve),
and the over-hard eviction pause stops quota-freeing, which can grow
deferred inventory further — a feedback loop bounded only by denied
live inventory and by vanished-posting expiry. No automatic bound
exists in the current design; the §4.5 review artifact's
deferred-by-source×reason counts are the surfacing mechanism. This
tail is a reason the hard cap must be read as an eviction-pause
trigger, not a total-tombstone ceiling.

## 4. Combined equilibrium and 400 MiB budget context

Combined central case (closed normal-shed + deferred δ=λ, R+30=60d;
deferred share 9.8% of combined at every λ — estimated):

| λ/day | Closed | Deferred | Combined | Band | t_soft / t_hard combined (est.) |
|---|---|---|---|---|---|
| 50 | 15.7 MiB | 1.7 MiB | 17.4 MiB | Watch | never / never (Watch at 630d) |
| 100 | 31.4 MiB | 3.4 MiB | 34.9 MiB | Over soft | 630d / never |
| 250 | 78.6 MiB | 8.6 MiB | 87.1 MiB | Over hard | 169d / 344d |
| 500 | 157.1 MiB | 17.2 MiB | 174.3 MiB | Over hard | 52d / 125d |
| 1,000 | 314.3 MiB | 34.3 MiB | 348.6 MiB | Over hard | 26d / 43d |

Combined times assume deferred bytes ramp linearly to equilibrium
over 60d (estimated). Combined hard-breach threshold: λ≈115/day
central; λ≈104/day adverse-deferred (R+30=120d); λ≈121/day with
pressure shed ages. Adverse-deferred λ=100 combined equilibrium is
38.3 MiB — under hard, but with <2 MiB margin; heap-only-floor
λ=100 combined is ≈42 MiB — over hard. λ=100 sustainability is
therefore *conditional on maintained shed savings*, a maintenance
obligation, not a given.

**Displacement (measured Phase 0 marginals).** One MiB of tombstones
displaces 308 jobs as-generated (3,400 B/job) or 385 jobs
REINDEX-maintained (2,725.7 B/job):

| Tombstone bytes | Jobs displaced (as-gen / REINDEX) | Share of 340 usable | Share of 400 hard |
|---|---|---|---|
| 24 MiB (soft) | 7,402 / 9,233 | 7.1% | 6.0% |
| 40 MiB (hard) | 12,336 / 15,388 | 11.8% | 10.0% |
| 88 MiB (λ250 containment) | 27,140 / 33,854 | 25.9% | 22.0% |
| 175 MiB (λ500 containment) | 53,971 / 67,322 | 51.5% | 43.8% |

Context: Phase 0 capacity at 400 MiB is ≈114,200 jobs as-generated /
≈150,300 REINDEX (measured inputs, fixed overhead included). The
hard cap at 40 MiB keeps tombstones at 11.8% of usable budget —
the design's "corpus keeps ≥88% of usable" criterion holds exactly,
because the criterion is MiB-based and per-row cost changes row
counts, not shares. Row capacity at measured costs: soft cap holds
65,502 unshed closed / 83,626 shed-mix / 41,964 deferred rows; hard
cap 109,170 / 139,377 / 69,940.

**Pause cost honesty.** Over-hard eviction pause is not free: closed
jobs then accumulate at 3,400 B/job instead of 384.2 B/tombstone —
8.8× faster. At λ=250 a 30-day pause adds ≈24.3 MiB of job rows to
avoid ≈2.7 MiB of tombstones (estimated). The pause buys closure
evidence preservation; it must be short, which is why the review
must be triggered well before hard-cap arrival (Watch at λ=250
arrives day 52 combined — the decision point exists ~10 months
before the pause).

## 5. Cap re-derivation

Caps serve two distinct purposes, and the measured basis treats them
differently:

1. **As share-of-budget triggers** (design §4.2 derivation: soft =
   7.1% usable, hard = 11.8% usable, corpus ≥88%): re-derivation
   reproduces **24/40 MiB unchanged**. Measured per-row costs do not
   enter this derivation. Warning-time check on measured basis:
   soft→hard transit is 199d at λ=250, 87d at λ=500, 44d at λ=1,000
   (closed-only; 175/73/17d combined) — adequate at λ≤500, tight at
   λ=1,000, where Watch→hard is 77d closed-only. Soft at 60% of hard
   remains a reasonable trigger ratio.
2. **As horizon containers** (caps hold the 3-year equilibrium
   without pausing eviction): fails above λ≈115–127/day. Containment
   at λ=250 needs hard ≈88 MiB; at λ=500, ≈175 MiB (51.5% of usable
   — corpus-destroying, rejected by the design's own share criterion).

The design never claimed containment at λ≥500 (equilibrium 183 MiB
at the 350 B planning estimate); measured costs move the containment
failure threshold from λ≈500 down to λ≈115–127 and make λ=100
maintenance-conditional. That threshold movement is the material
change, and under the gate rule as written (hard cap would need
>40 MiB at λ≤250) it is a stop-and-report, even though the
trigger-share derivation still yields 24/40. Both facts are reported;
the choice between them is Uzair's (§7).

## 6. U-6 early-review trigger (revised, measured basis)

**Superseded:** design/register U-6 premise "3-year horizon
unaffordable at λ≥500/day (estimated)".

**Revised threshold (estimated arithmetic on measured costs):** the
3-year horizon breaches the 40 MiB hard cap at equilibrium when the
sustained eviction rate exceeds:

- λ ≈ **115/day** — combined central (deferred δ=λ, R+30=60d, maintained shed)
- λ ≈ **127/day** — closed-only, maintained normal shed
- λ ≈ **100/day** — unshed / heap-only maintenance floor

**U-6 trigger (proposed, pending Option decision):** mandatory early
retention review when the measured trailing-30d eviction rate
λ̂ ≥ **100/day** (the conservative heap-floor threshold), or when the
§4.5 artifact projects <180 days to hard cap at current rates,
whichever fires first. λ̂ is read from `retention_batch_log` /
tombstone creation counts at reconciliation (§4.5 already specifies
trailing-30d eviction rate). At λ=100 the trigger fires while the
system is in Pressure (combined t18=409d, t24=630d, hard never
reached on maintained basis) — the review tables horizon options
with repost-rate evidence before any pause risk. The trigger value
is recorded as `U6_EARLY_REVIEW_LAMBDA_PER_DAY = 100` in the
constants module, marked pending the §7 decision.

**Pressure-band responses with measured reclaim** (bands unchanged;
responses per design §4.3, reclaim now measured-basis):

| Band | Response | Measured reclaim / effect |
|---|---|---|
| Watch 12–18 MiB | Review artifact on entry | — (surfacing only) |
| Pressure 18–24 MiB | Stage-1 shed at ≥180d (lowered from 365d); unapproved-source quota ×0.75 (estimated factor, no measured basis to re-derive); artifact on entry + monthly | At band entry: λ=100 → 18,500 incremental rows, **1.75 MiB** maintained (0.38 MiB heap floor); λ=250 → 4,250 rows, **0.40 MiB** (0.09 floor); λ≥500 → **≈0** — population is younger than 180d when the band is reached. Equilibrium effect: avg 300.9→284.2 B/row (−5.6%; λ=100 eq. 31.4→29.7 MiB) |
| Over soft 24–40 MiB | Aggressive shed (all eligible stages incl. cluster-dead stage 2); tightening extends to approved sources ×0.75 (estimated); eviction continues; horizon options tabled | Stage-2 incremental 51.6 B/row maintained on eligible rows; cluster-dead frequency not measured, so total reclaim at this band is **not measured** — bounded by the full-shed floor (§2) |
| Over hard >40 MiB | Eviction pauses (`blocked_tombstone_budget`); new-job admission pauses; deferred writes permitted; mandatory blocking review | Pause accumulation 8.8× tombstone rate (§4) — review latency is the cost driver |

Two operational consequences the responses must absorb:

- **Shed is age-gated, so it cannot answer fast growth.** At λ≥500
  the Pressure band arrives before any row is shed-eligible; the
  only effective responses there are admission tightening and the
  review itself. Shed-first policies (§7D) move eligibility earlier
  but hit the 233.5 B/row floor.
- **Reclaim is maintenance-realised, not shed-realised.** Cap
  accounting (`pg_total_relation_size`) credits the 99.1/51.6 B/row
  only after VACUUM FULL/REINDEX-class maintenance (U-09 cadence).
  Shed batches must be bundled with maintenance, and the review
  artifact must report shed-but-not-reclaimed bytes separately
  (design §4.4 already requires this). Without maintenance, λ=100
  breaches hard at equilibrium (≈42 MiB combined heap-floor).

## 7. Options for Uzair (stop-and-report)

**Option A — Keep 24/40 as trigger caps; U-6 at λ̂≥100; decide
horizon at first Pressure review. (W2 recommendation.)**
Caps frozen as triggers once accepted; 3-year horizon stands until
measured λ̂ and repost-rate evidence price the trade-off. At λ=250:
Watch day 52, Pressure day 103, soft day 169, hard day 344
(combined, estimated) — ~10 months of review runway before any
pause. Consequence: if λ̂ settles >115/day and the review does not
act, eviction pauses and closed jobs accumulate at 8.8× rate until
it does. Corpus share ≥88% usable preserved. No decision is forced
today, when λ is unmeasured; the decision is forced by measurement,
early.

**Option B — Raise caps to contain λ=250/3yr: soft ≈53 MiB, hard
≈88 MiB** (soft kept at 60% of hard). Contains λ≤250 combined
equilibrium (87.1 MiB) without pause. Consequence: tombstones take
25.9% of usable budget at hard cap, displacing ≈27,100 jobs
as-generated (≈33,900 REINDEX) — corpus share falls to ~74% of
usable, breaching the design's ≥88% criterion; λ=500 still breaches
(174 MiB), so the raise buys one λ doubling and the same decision
returns. Band thresholds and displacement reporting rescale.

**Option C — Shorten the tombstone horizon (caps stay 24/40).**
Max horizon fitting under hard 40 MiB (closed-only, normal shed,
estimated): λ=100 → 3yr fits (max ≈4.0yr); λ=250 → ≈1.26yr (462d);
λ=500 → ≈0.60yr (218d); λ=1,000 → ≈0.30yr. Combined with central
deferred share the maxima shrink by roughly the deferred offset
(e.g. λ=250/1yr combined = 42.0 MiB, still marginally over hard;
180d → 25.1 MiB). Consequence: repost-dedup window shrinks;
duplicate-cluster risk on late reposts rises. Repost rate by age
bucket is **not measured**, so the value loss is currently unpriced
— Option A exists precisely to measure it before choosing C.
Note: horizons ≤365d forfeit shed savings (rows expire before/at
stage-1 age), so C and D are substitutes, not additive.

**Option D — Shed-first policy (caps and horizon stay).** Stage-1
age 90d, stage-2 at cluster-dead (already allowed at any age) with
age backstop 365d: average 258.9 B/row; λ=250 equilibrium 67.6 MiB
closed (76.2 combined) — still over hard. The full-shed floor
(233.5 B/row) caps the benefit: λ=250 cannot go below 61.0 MiB
closed. Consequence: D alone never contains λ≥250/3yr; it raises
the hard-breach threshold from λ≈127 to ≈148 (closed-only) and
widens the stage-2 repost-cluster risk window if age-only stage 2
replaces the cluster-dead condition (design §4.4's safety argument
depends on cluster-death; age-only stage 2 at 365d breaks it).
Useful only as a complement to A/C, priced by cluster-death rates
that are not yet measured.

Options are not mutually exclusive over time: A now, with C and/or D
adopted at the U-6 review on measured repost evidence, is the
sequenced path W2 recommends. B is the only option that changes cap
values; it is also the only one that spends corpus share before λ
is measured.

## 8. Constants change (this workstream)

`src/jobindex/db/retention.py`, S-2 section only — **comments and
one new trigger constant; no cap value changes** (values remain
24/40 MiB provisionally for W3, explicitly not frozen):

- S-2 cap comment rewritten to measured basis: row capacities at
  384.2/599.7 B/row and shed-mix average, displacement at Phase 0
  marginals, equilibrium breach thresholds, stop-and-report state
  with pointer to this file §0/§7.
- Shed comment extended: maintained vs heap-only reclaim bases,
  maintenance-realisation requirement, age-gating limit at λ≥500.
- New `U6_EARLY_REVIEW_LAMBDA_PER_DAY = 100` with basis comment
  (heap-floor hard-breach threshold; pending §7 decision).
- Narrow commit `7e72f1c` on `ji-2026-12-08-02-storage-retention`
  (1 file, comments + one constant); no push (Phase 5 queue owns
  preservation). Verification: ruff clean, mypy strict clean,
  `test_schema_parity.py` + `test_retention_controller.py` 34 passed,
  constant values asserted unchanged. Note: the first edit was
  overwritten once by parallel work in the shared worktree before
  commit; it was re-applied and committed immediately, and the
  committed diff was verified to contain only the W2 change. W3 must
  not change the S-2 cap constants; if Uzair selects Option B, the
  cap change is a separate reviewed edit.

## 9. Not measured / risks

- λ (eviction rate) and δ/R (deferred inflow/residence): not
  measured — extraction has never run hosted. All equilibria are
  scenario arithmetic, labelled estimated/assumed above.
- Production row widths vs W1 representative synthetic rows (16-char
  external ids, ~130 B quota_snapshot): production widths may differ;
  capacities are upper bounds if production rows are wider.
- Stage-2 heap/index saving split; autovacuum-only realised shed
  saving between the maintained and heap-only bases: not measured.
- Cluster-death rate (stage-2 eligibility frequency) and repost rate
  by age bucket (horizon value): not measured; §4.5 artifact is the
  measurement vehicle.
- Deferred inventory-bounded tail (§3): size not measured; feedback
  under over-hard pause is a design-level risk for the review, with
  deferred-by-source counts as the surfacing metric.
- Admission-tightening factor ×0.75: estimated, unchanged — no
  measured basis exists to re-derive it in W2.

Skipped (ponytail): no cap value change, no band/threshold redesign,
no per-kind relation sizing (one relation, kind split by count —
design §4.2), no new database measurement (W1 costs reused; a
heap/index stage-2 split measurement is a Phase 3 calibration item,
not a W2 blocker).
