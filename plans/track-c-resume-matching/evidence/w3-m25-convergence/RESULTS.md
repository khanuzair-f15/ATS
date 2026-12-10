# W3 — M25 Realistic Convergence Model: Results

**Track:** C (Resume Matching), **JI-PROMPT-2026-12-08-05**, workstream W3 (M25 realistic convergence model)
**Date:** 2026-12-08 (IST) · **Evidence labels:** every number in this document is **simulation / estimated** under the assumptions recorded beside it, except where explicitly labelled **measured** (inputs from prior disposable evidence) or **confirmed** (prompt text). Nothing here is measured production or hosted behaviour (Track B M29 evidence separation). No repo code was executed and no live requests were made; `model.py` is self-authored (Python stdlib, seeded, reproducible).

**Inputs read:** Track C amended prompt (M5, M10, M19, M25, D-5, Gate 5) and Track B -01 (M6 `rate_snapshot`/`derive_detail_budget`, M22 latency definitions, M24 multi-domain reservation mathematics, M26 enrichment freshness/invalidation, M27 durable staged persistence, M28 dispatch guarantees, M29 evidence separation, Gate 1A/1B and Gate 3/4 contracts).

---

## 1. Headline convergence bounds (M25 form)

Every bound below records its capacity and arrival assumptions, as M25 requires: effective skill slots/run `S_skill`, arrival rate `λ` (new + changed postings per run), transient failure rate `f`, and fairness policy. Board = 500-posting detail board (Breezy HR / SmartRecruiters shape) unless stated. `T100` = runs until every initial-cohort posting has succeeded at least once; `T_empty` = runs until the backlog (initial + arrivals) first reaches zero. Full definitions in §2.3.

| # | Bound statement (simulation/estimated) | S_skill | λ | f | Fairness |
|---|---|---|---|---|---|
| B1 | **Best case: T100 = T_empty = 25 runs** (controlled benchmark, M19/M25) | 20 | 0 | 0 | oldest-first |
| B2 | Listing board (9/11 platforms): **1 run** for 500 postings; 3 runs for 5,000 (CPU-bound, §3.2) | capacity 2,079/run | 0 | 0 | n/a |
| B3 | Sustained disjoint pay demand 30% of gross slots: **T100 = 36 runs** | 14 | 0 | 0 | oldest-first |
| B4 | Sustained disjoint pay demand 60%: **T100 = 63 runs** | 8 | 0 | 0 | oldest-first |
| B5 | Coordinated joint pay+skill fetch: **T100 = 25 runs** — initial-drain competition vanishes; pay freshness becomes a steady-state slot tax `N/H` (§5.3) | 20 | 0 | 0 | oldest-first, never-attempted first |
| B6 | Deadline-derived budgets: **32 / 42 / 63 runs** at 16 / 12 / 8 effective slots | 16/12/8 | 0 | 0 | oldest-first |
| B7 | Transient failures: **T_resolved median 27 / 29 / 34 runs** (p90 28 / 31 / 38) at f = 5% / 10% / 20% | 20 | 0 | .05/.10/.20 | oldest-first, backoff 1/2/4 |
| B8 | Arrivals λ=5: **initial cohort 25 runs; T_empty = 34 runs** (fluid 33.3) | 20 | 5 | 0 | oldest-first (FIFO) |
| B9 | Arrivals λ=20 = μ: **initial cohort 25 runs; T_empty does not converge** — backlog random-walks around ~500 | 20 | 20 | 0 | oldest-first |
| B10 | Arrivals λ=50 > μ: **initial cohort still 25 runs; backlog grows +29.8/run** (fluid +30) — system-level non-convergence, binding constraint = capacity | 20 | 50 | 0 | oldest-first |
| B11 | Moderate production shape (gross 16, pay 30% → 11, f=5%, λ=5): **T100 = 48, T_empty = 94 runs** (fluid 91.7) | 11 | 5 | .05 | oldest-first |
| B12 | Stressed production shape (gross 12, pay 30% → 8, f=10%, λ=5): **T100 = 70, T_empty = 229 runs** (fluid 227.3) | 8 | 5 | .10 | oldest-first |
| B13 | Stressed shape with λ=8 > μ=7.2: **unstable**, backlog slope +0.88/run (fluid +0.8); initial cohort still clears at 70 runs under FIFO | 8 | 8 | .10 | oldest-first |
| B14 | Source quota cap 5/run: **T100 = 100 runs**; follow-up cadence every 3rd run at 20 slots: **75 calendar runs** (25 scheduled runs) | 5 / 20÷3 | 0 | 0 | oldest-first |
| B15 | Dictionary bump on converged detail board: **+25 runs** best case; **+55 runs** to cohort T100 in production shape (pay 30%, f=10%, λ=5), +92 to empty. Listing board bump: **1 run** | 20 / 14 | 0 / 5 | 0 / .10 | oldest-first |
| B16 | Two 500-boards sharing platform quota 20/run, round-robin: **50 runs each**; strict priority: 25 / 50; strict priority with λ_A = quota: **board B starves** (no convergence); round-robin under same arrivals: **B = 50 runs** | 10 guaranteed (RR) | 0 / 20→A | 0 | RR vs strict |

**Stability condition (the M25 non-convergence criterion):** the backlog empties only if

```
λ  <  μ  =  S_skill × (1 − f)
```

with the generalisations in §6.1 (pay freshness tax and shared-quota sums). When `λ ≥ μ`, non-convergence is the reported result with capacity named as the binding constraint — exactly as M25 requires. Note the FIFO subtlety proved in §5.4: under oldest-first the *initial cohort* clears in `ceil(N/μ)` runs even when `λ ≥ μ`, because arrivals queue behind it; what fails is system-level emptiness and the waiting time of later arrivals, which grows without bound.

**Best-case vs production-shaped, in one line:** the 25-run figure is exact only at `S_skill=20, f=0, λ=0` with no pay contention; plausible production shapes land at **36–70 runs to initial-cohort coverage** and **94–229 runs to an empty backlog**, and near the stability boundary `T_empty` blows up hyperbolically (`N/(μ−λ)`), which is why Gate 5 must test production shapes, not the benchmark (§9).

---

## 2. Model definition

### 2.1 Per-posting state machine (M19)

States: `pending`, `success` (including `none_recognized`, terminal for the current `(description_hash, dict_version)`), `failed` (retryable; `attempt_count`, `next_retry_run`), `budget_deferred` (eligible but not attempted this run; counted per run), `unavailable` (no detail route — modelled as zero slots, §4 scenario `i_no_detail_route`), `outdated` (dictionary bump or description change → returns to `pending` for the new version), and `terminal_failed` (attempts exhausted at `MAX_ATTEMPTS = 5`, resolved and labelled, never retried until a re-eligibility trigger). Skip rule enforced exactly: a `success` posting for the current version pair consumes zero slots and zero attempts, so unchanged refreshes cost nothing (Gate 5 criterion "5 unchanged refreshes ⇒ 0 re-extractions" holds by construction and is asserted via counters).

Attempt discipline (M19 / Track B Gate 4): at most 1 attempt per posting per run; bounded total attempts (5 per listing version); exponential backoff in runs `min(2^(attempt−1), 4)` = 1, 2, 4, 4; deferred/failed postings (oldest first) take priority over new postings. Descriptions are transient, so a deferred posting is re-fetched on a later run — there is no offline extraction of disposed text, which is why dictionary bumps on detail boards cost a full re-convergence (§5.5).

### 2.2 Per-run slot derivation (D-5, M5, Track B M6/M24)

```
gross_slots  = min(20, deadline_slots, quota_slots)          # D-5 maximum 20
deadline_slots = floor(max(0, task_budget − listing_elapsed − persistence_reserve)
                       / per_call_cost)
per_call_cost  = pacing interval (1/rps) + HTTP latency + extraction (4.81 ms, measured)
skill_slots  = gross_slots − pay_slots_used                  # one shared counter (M5)
```

The persistence reserve is Track B's Gate-3 re-derived reserve; it is **not yet measured** (the current `1.5 + 0.008×postings` formula has no valid large-board operating point), so deadline slots enter this model as scenario inputs (8/12/16/20), not as measured quantities. Illustrative derivations (estimated): remaining budget 8 s at 0.65 s/call → 12 slots; at 0.5 s/call → 16 slots; a Figma-like 0.5 rps pacing (2 s/call) with 8 s remaining → 3 slots, the same order as the ~4/run derived budget observed in the -06 Figma benchmark (136/140 deferred) — consistency of magnitude, not a measurement claim. Extraction CPU (20 × 4.81 ms ≈ 96 ms/run) is negligible against pacing and reserve terms for detail boards; it binds only on listing boards (§3.2).

Pay competition is modelled two ways, because the answer depends on coordination (§5.3): **(i) sustained fraction** — pay consumes a fixed fraction of gross slots every run (the disjoint/pessimistic bound: pay-only boards, cross-board quota sharing, or uncoordinated queues); **(ii) explicit pay queue** with freshness expiry (Track B M26): a pay-enriched posting becomes re-eligible `H` runs after its fetch, in joint (one fetch satisfies skill + pay) and disjoint (separate fetches) variants.

### 2.3 Metrics and the meaning of "run"

One **run** = one extraction task execution for the source (scheduled refresh or bounded enrichment follow-up, Track B Gate 4). Arrivals enter at the start of a run and are eligible that run (±1 run sensitivity on all arrival bounds). Metrics:

- `T95/T99/T100` — first run by which 95%/99%/100% of the cohort has **succeeded at least once** for its current version (ever-succeeded semantics; the FIFO initial-cohort quantity).
- `T_resolved` — first run by which every cohort posting is `success` or `terminal_failed` (the honest completion metric when failures can exhaust attempts).
- `T_empty` — first run ending with zero backlog (simultaneous coverage incl. arrivals).
- `max wait` — maximum runs from cohort enqueue to first success.
- Backlog slope over the last 50 runs (divergence diagnostic; meaningful only for arrival scenarios that end non-empty).

Stochastic scenarios use 20 seeds (1–20); medians with p90/max are reported, plus the count of seeds reaching each milestone. Deterministic scenarios need one seed. Horizon 340 runs; stable-but-slow regimes run to `T_empty` or horizon.

### 2.4 Latency vocabulary (Track B M22)

Convergence bounds are stated in runs. Wall-clock translation (§8) keeps the five quantities distinct: *upstream polling frequency* and follow-up dispatch set the run cadence; *scheduler frequency* bounds how promptly follow-ups dispatch; *upstream detection latency* for a new posting includes its queue wait in runs × cadence; *database visibility latency* (commit → search-visible) is a separate small term, not modelled here (hosted behaviour **not measured**); *website refresh frequency* is irrelevant to coverage and is never substituted for detection latency.

---

## 3. Best-case reproduction and the listing board

### 3.1 Detail board best case — PASS

Scenario `a_best_case` (500 postings, 20 skill slots, f=0, λ=0, no pay contention): **T100 = T_empty = 25 runs**, 500 attempts, 0 failures — the M19/M25 controlled benchmark reproduced exactly (`ceil(500/20) = 25`). This validates the simulator's slot accounting and skip rule; it is a benchmark, never an unconditional guarantee.

### 3.2 Listing board — CPU-bound, 1 run at 500

9 of 11 implemented platforms carry descriptions in the listing (confirmed), so skill extraction needs no detail fetches; per-run capacity is set by extraction CPU against the deadline reserve: `capacity = floor((task_budget − reserve) / 4.81 ms)`. With task budget 15 s (Track B) and an illustrative 5 s reserve (estimated): capacity **2,079 postings/run** → 500 postings in **1 run**, 5,000 in 3 runs. Even a 10 s reserve gives 1,039/run → still 1 run at 500. Gate 5's listing criterion is therefore `ceil(500/capacity)` with capacity derived from measured `extraction_ms` and the Gate-3 reserve — the model supplies the formula, Gate 5 measures the inputs. The detail-board problem (Breezy HR, SmartRecruiters) is entirely a slot-scarcity problem, not a CPU problem.

---

## 4. Scenario results

Generated tables (seeded simulation) are reproduced verbatim in the Appendix; the reading of each scenario family follows.

### 4.1 Shared pay enrichment (b)

Sustained disjoint pay demand scales runs by `1/(1−p)`: 30% → 36 runs (`ceil(500/14)`), 60% → 63 runs (`ceil(500/8)`), exactly on the fluid bound. The explicit-queue variants split the story (§5.3): coordinated joint fetching restores 25 runs for the initial drain, while disjoint explicit queues reproduce the fractional bound (36). Freshness expiry with a short horizon under pay-first priority is a genuine hazard: `H=15, λ=5` leaves a growing skill backlog (slope +1.33/run, 173 postings at horizon) even though the initial cohort clears at 25 — changed postings starve behind the pay freshness queue. `H=50, λ=5` is stable (T_empty 34, same as no-pay λ=5, because never-attempted-first ordering shields the initial drain; the freshness tax binds in steady state, §6.1).

### 4.2 Deadline-derived budgets (c)

16/12/8 effective slots → 32/42/63 runs, each exactly `ceil(500/S)`. Deadline derivation is therefore a first-order convergence input: halving effective slots doubles convergence runs. Gate 5 must log the derivation (§9.3), because a silent reserve or pacing change moves the bound.

### 4.3 Transient failures (d)

Median T_resolved 27/29/34 runs at f=5%/10%/20% vs fluid `ceil(N/μ)` = 27/28/32: simulation runs +0/+1/+2 above the fluid bound at the median, with p90 at 28/31/38 (§5.2 explains the tail). At f=20%, 1 of 20 seeds never reaches T100 (a posting exhausts 5 attempts; per-posting exhaustion probability `f^5 = 0.032%`, any-of-500 ≈ 15% per board) — `T_resolved`, not `T100`, is the correct completion metric under failures. With 1% poison postings (permanently failing detail routes) at f=10%: T100 is unattainable by construction, T_resolved median 35 runs (p90 39) with median 4–5 terminal failures labelled — bounded attempts terminate honestly instead of consuming budget forever (Track B M26). Correlated outages (2 consecutive f=100% runs every 20, modelling 429/Retry-After cooldowns) at base f=5%: T100 median 30 runs, matching the effective-failure fluid bound (f_eff ≈ 14.5% → 30 runs) — correlation costs little beyond its mean-rate effect at this scale, but clustered backoff expiry is the mechanism to watch at larger outage fractions.

### 4.4 Arrivals (e)

λ=5: initial cohort 25 runs (FIFO shields it), T_empty 34 (fluid 33.3). λ=5 with f=10%: initial 29, T_empty 40 (fluid 38.5). λ=20 = μ: initial 25, T_empty never reached in horizon; backlog random-walks around ~505 with slope ≈ 0 — the boundary regime has no steady state and emptying time is heavy-tailed. λ=50: initial 25, backlog slope +29.8/run (fluid λ−μ = +30), 3,654 postings at horizon. The policy conclusion is sharp: **oldest-first converts arrival overload from a coverage failure into a latency failure** — the initial board still converges, but new postings' detection latency grows without bound. Any newest-first or listing-order policy would instead starve the initial tail (§6.3).

### 4.5 Combined production shapes (h)

Moderate (gross 16, pay 30% → S_skill 11, f=5%, λ=5, μ=10.45): T100 48 (fluid 48), T_empty 94 (fluid 91.7). Stressed (gross 12, pay 30% → 8, f=10%, λ=5, μ=7.2): T100 70 (fluid 70), T_empty 229 (fluid 227.3). Stressed with λ=8 > μ: unstable, slope +0.88 (fluid +0.8). The stressed regime sits close enough to the boundary that `T_empty` is hypersensitive: raising λ from 5 to 8 (μ=7.2) moves T_empty from 229 to ∞. Gate 1 must therefore freeze an operating margin (e.g. require λ ≤ 0.7μ under stated assumptions) rather than a point bound — proposed in §9.2.

### 4.6 Source restrictions (i)

Quota cap 5/run → 100 runs (exact). Follow-up cadence every 3rd run → 75 calendar runs = 25 scheduled runs: cadence caps multiply wall-clock convergence by `k` without changing scheduled-run bounds — the two must be reported separately (M22). No detail route (0 slots): no convergence, backlog 500, honestly labelled `unavailable`/non-converging under the M23 permission matrix — never silently counted as covered.

### 4.7 Dictionary bump (g)

Best case: bump at run 26 over the converged board re-converges at run 50 (**+25 runs**), because transient descriptions must be re-fetched — a bump on a detail board costs a full convergence cycle. Production shape (bump at run 80; pay 30%, f=10%, λ=5): cohort T100 at run 135 (**+55 runs**), T_empty at 172 (+92). During re-convergence, new matching sessions pinning the new dictionary version see coverage rebuild from 0 (outdated jobs excluded per M16/M19); sessions pinned to the retained old version are undisturbed (M16). Bump cadence is therefore a coverage-availability decision, not just a dictionary decision: bump frequency × re-convergence runs bounds the fraction of time detail-board coverage is partial. Listing boards re-converge in 1 run (descriptions ride the listing), so the bump cost is concentrated on Breezy HR / SmartRecruiters.

---

## 5. Analytical bounds vs simulation

### 5.1 Fluid bounds

With `μ = S_skill(1−f)` expected successes/run and backlog dynamics `B_{t+1} = max(0, B_t + λ − μ)`:

- No arrivals: `T100 ≈ ceil(N/μ)` (attempts bound; exact at f=0). The appendix sensitivity grid rounds fluid values `N/μ`; bound statements always use the ceiling form.
- With arrivals: `T_empty ≈ N/(μ−λ)` for `λ < μ` (solve `N + λT = μT`); infinite otherwise.
- Initial cohort under FIFO: `T100 ≈ ceil(N/μ)` **independent of λ** (arrivals queue behind).

### 5.2 Comparison and deviation explanation

| Case | Fluid/ceil bound | Simulated (median, p90) | Deviation |
|---|---|---|---|
| pay30 / pay60 / deadline 16/12/8 / quota5 | 36 / 63 / 32 / 42 / 63 / 100 | identical | 0 — deterministic, bound exact |
| f=5% (μ=19) | 27 | 27 (28) | 0 median; tail +1 |
| f=10% (μ=18) | 28 | 29 (31) | +1 median, +3 p90 |
| f=20% (μ=16) | 32 | 34 resolved (38) | +2 median, +6 p90 |
| λ=5 (μ=20) | T_empty 33.3 | 34 (35) | +0.7 — Poisson arrival variance + ceil |
| λ=5, f=10% (μ=18) | T_empty 38.5 | 40 (43) | +1.5 |
| moderate (μ=10.45, λ=5) | T100 48 / T_empty 91.7 | 48 (49) / 94 (97) | 0 / +2.3 |
| stressed (μ=7.2, λ=5) | T100 70 / T_empty 227.3 | 70 (72) / 229 (245) | 0 / +1.7 median, +18 p90 |
| outage (f_eff≈14.5%) | 30 | 30 (31) | 0 |

Deviations have three named causes, in order of importance:

1. **Geometric retry tail.** Total attempts to obtain N successes is negative-binomial (mean `N/(1−f)`, sd `√(Nf)/(1−f)`); the fluid bound prices the mean, but T100 waits for the *last* posting, whose retry chain (attempts spaced by backoff 1/2/4) extends beyond the mean-attempts run. The gap grows with f (+1/+3/+6 at p90 for f=5/10/20%) and is bounded by `(A_max−1)×backoff_max = 16` runs worst-case. Backoff idle time itself costs no throughput while backlog ≫ slots (other postings fill the slots) — it only stretches the tail.
2. **Arrival variance.** Poisson arrivals make `T_empty` a first-passage time; near the stability boundary its distribution widens sharply (stressed p90 +18 over fluid). The fluid bound is a median-scale estimate, not a p90 guarantee, whenever `μ−λ` is small.
3. **Terminal exhaustion.** At f=20%, T100 is unattainable in ~15% of boards (some posting exhausts 5 attempts); T_resolved (success or terminal) restores a finite bound and is the metric Gate 5 must assert.

The analytical bounds are therefore **validated as median-scale predictors** (within 0–2 runs at medians across all regimes) with a quantified tail correction: `T_p90 ≈ ceil(N/μ) + tail(f)`, `tail ≈ +1/+3/+6` runs at f=5/10/20% for S=20, scaling roughly with backoff depth. Gate 5 pass bounds in §9.2 are built from fluid + tail, not from the fluid bound alone.

### 5.3 Pay coordination changes the bound, not just the constant

Three pay regimes give three different bounds at the same gross budget, and Gate 1 must freeze which one the implementation realizes:

- **Disjoint/sustained** (pay fetches never satisfy skill needs): `S_skill = S_gross(1−p)`; T100 scales by `1/(1−p)` (36/63 runs at p=30/60%).
- **Coordinated joint** (one fetch satisfies both; never-attempted-first ordering): initial drain at full gross rate (25 runs); pay freshness expiry then imposes a **steady-state tax** of `N/H` slots/run that competes with arrivals and bump re-convergence, not with the initial drain.
- **Pay-first priority with short freshness horizon**: freshness re-fetches can starve changed postings (simulated: H=15 → skill backlog slope +1.33/run). Priority policy is a convergence decision: skill-first or never-attempted-first ordering prevents freshness from pre-empting first-pass coverage; pay freshness lag is then bounded by skill convergence time.

The M5 shared-counter contract is compatible with all three; the bound Gate 5 asserts must name the realized policy. The fractional scenarios (b1/b2) remain the safe planning bound until joint coordination is proven in implementation.

### 5.4 FIFO initial-cohort shield

Under oldest-first with stored-state eligibility, arrivals (new or changed) enqueue behind the initial cohort, so `T100(initial) = ceil(N/μ) + tail(f)` for any λ — simulated exactly (25 runs at λ=5/20/50; 70 at stressed λ=8). Changed postings re-enqueue at change time (back of queue); if Gate 1 instead retains original age for changes, changes jump ahead of new arrivals but the stability condition is unchanged (total λ still governs). What λ ≥ μ destroys is not initial coverage but **bounded detection latency for later postings**: a posting arriving at run t waits ≈ `B_t/μ` runs, and `B_t` grows linearly. Convergence claims must therefore always state which quantity converges: initial cohort, empty backlog, or bounded wait.

### 5.5 Bump cost identity

Detail-board bump re-convergence obeys the same bounds with `N` = live postings at bump and the prevailing `(S_skill, f, λ)`: best case +25, production shape +55 (cohort ≈ 700 live postings at μ=12.6 → fluid 56, simulated 55). There is no cheaper detail-board bump path while descriptions are transient and the skip rule keys on `(description_hash, dict_version)`; a Gate 1 optimization claiming unaffected postings would need description evidence that no longer exists, and is rejected by this model unless descriptions are retained (they are not, migration 0016).

---

## 6. Stability, starvation and fairness

### 6.1 Generalised stability conditions

- Single board, disjoint pay: `λ < S_gross(1−p)(1−f)`.
- Single board, joint pay with freshness horizon H: `λ + N/H < S_gross(1−f)` in steady state (freshness tax `N/H`; at N=500: H=50 → 10/run, H=15 → 33/run > gross 20, hence the simulated instability under pay-first priority).
- Shared platform quota Q across boards: `Σ_i λ_i < Q(1−f)` is necessary for system emptiness; per-board bounded wait additionally requires the allocation policy to guarantee board i a share `s_i` with `λ_i < s_i(1−f)`.
- Cadence cap every k-th run: replace S by `S/k` in calendar-run terms.

Operating margin recommendation: freeze Gate 5 regimes at `λ ≤ 0.7μ` for pass/fail bounds; regimes with `0.7μ < λ < μ` are reported as convergent-but-fragile (T_empty hypersensitive), and `λ ≥ μ` as non-convergent with capacity named.

### 6.2 Starvation bounds under oldest-first

- First attempt: posting at queue position k is first attempted within `ceil(k/S_skill)` runs when f=0 (exact; k=500, S=20 → 25). With failures, retries of older postings delay first attempts, bounded by the attempts bound below.
- Resolution (provable, adversarial): `T_resolve(k) ≤ ceil(k·A_max/S_skill) + (A_max−1)·backoff_max`. At k=500, S=20, A_max=5: **≤141 runs**; at S=8: ≤329 runs. These bounds are loose by design (they price every posting failing 4 times); expected resolution is the T100/T_resolved scale of §5.2. Their value is the guarantee shape: **finite for every posting, with no structural starvation**, provided eligibility consults stored state.
- Cross-source round-robin over quota Q with m backlogged boards guarantees each board `≥ floor(Q/m)` slots/run (work-conserving redistribution when a board drains), hence `T_board ≤ ceil(N_board/(floor(Q/m)(1−f))) + tail(f)`. Simulated: Q=20, m=2 → 50 runs each, exactly the bound.

### 6.3 Fairness findings (two-board contention)

- **Round-robin** is the only tested policy with a per-board guarantee independent of enqueue tie-breaks and arrival skew: symmetric 50/50; asymmetric (500 vs 100) finishes the small board at run 10 and the large at 30 (work-conserving: the large board inherits the small board's share after run 10); under λ_A = Q arrivals it still delivers B at 50 runs.
- **Proportional-to-backlog** matches round-robin symmetrically (50/50) but delays the small board asymmetrically (B at 30 vs round-robin's 10): proportional shares reward large backlogs, which is throughput-fair but latency-unfair to small boards.
- **Strict priority** gives A=25, B=50 with finite boards, but B's bound exists only while A's arrivals satisfy `λ_A < Q`; at `λ_A = Q` B receives zero slots indefinitely (simulated: B never converges, Jain service share 0.50). Strict priority across sources is therefore **rejected** for the shared quota domain; Track B Gate 4's per-source caps + interleaving correspond to the round-robin family.
- **Global FIFO** degenerates to strict priority under simultaneous enqueue (pid tie-break serves board A first: 25/50); with interleaved enqueue times it equalizes. A tie-break is not a fairness policy — global FIFO must not be claimed as cross-source fairness.
- **Jain's index over total service shares is insufficient evidence**: strict priority scores Jain 1.000 symmetrically (both boards eventually receive 500 services) while B waits twice as long. Gate 5 fairness assertions must use per-board T100 against the guaranteed-share bound and maximum wait, with Jain reported only as a secondary statistic.
- **Stored-state-blind listing order** (the pre-fix Track B §2.3 mechanism) never converges: 480 of 500 postings unattempted after 60 runs, the head 20 re-fetched every run. This reproduces the structural starvation M10/M19 exist to prevent and validates stored-state eligibility + oldest-first as load-bearing, not cosmetic.

Within-source oldest-first is similarly load-bearing: it is what makes the §6.2 bounds finite and gives the FIFO initial-cohort shield (§5.4).

---

## 7. Best-case vs production-shaped comparison

| Dimension | Best case (benchmark) | Production-shaped (this model) |
|---|---|---|
| Skill slots/run | 20 (all gross slots) | 8–14 after pay sharing and deadline derivation |
| Failure rate | 0 | 5–20% transient + poison postings + correlated outages |
| Arrivals | 0 | λ=5–50/run; stability boundary λ<μ governs |
| T100 (500 detail board) | 25 runs | 36–70 runs |
| T_empty | 25 runs | 34–229 runs; ∞ at/above boundary |
| Completion metric | T100 | T_resolved (terminal failures labelled) |
| Fairness | single board | quota sharing across boards; RR guarantee needed |
| Bump cost | +25 runs | +55 runs (detail); 1 run (listing) |
| Claim form | unconditional-looking | bound + recorded (S_skill, λ, f, fairness) per M25 |

The ratio is the message: production shapes cost **1.4×–2.8×** the benchmark to initial coverage and up to **9×** to an empty backlog, with a cliff at the stability boundary. Quoting 25 runs without its assumptions would overpromise by that factor.

---

## 8. Wall-clock translation (M22 quantities)

Runs convert to time through the run cadence, which is set by *upstream polling frequency* plus follow-up dispatch (*scheduler frequency*), not by website refresh:

- **Daily polling, no follow-ups:** 25 runs = 25 days (best case); stressed T_empty 229 days. This is why Track B Gate 4's immediate bounded follow-ups are load-bearing for convergence timelines.
- **Immediate follow-ups chained:** wall-clock floor is set by rate pacing: total detail calls ≈ `N/(1−f)`; at 0.5 rps, 500 calls ≈ 1,000 s (~17 min) of pacing; at 2 rps ≈ 250 s; plus per-run listing/reserve overhead × runs. Per-platform rps is a Track B Gate 1B / Track F publication-review input (**not measured** here); the pacing floor formula `T_wall ≥ calls/rps` is the transferable result.
- **Upstream detection latency** for a posting arriving on a converged board ≈ polling interval + queue wait (`B_t/μ` runs × cadence) + one extraction task duration. On an unconverged or unstable board the queue-wait term dominates and, at λ≥μ, grows without bound — the few-second update objective can hold for listing-board visibility while detail-board *coverage* convergence is a minutes-to-days quantity depending on cadence. Both statements are kept distinct per M22; the objective trade-off itself is Uzair's D6 decision at Track B Gate 1B, presented with these estimated constraints, not pre-decided here.
- **Database visibility latency** (commit → search-visible) adds after the converging run's commit and is outside this model (hosted **not measured**).

---

## 9. Gate 5 production-shaped test specification

Gate 5 (Track C §7) requires best-case **and** production-shaped convergence proofs with bounds stated under recorded capacity/arrival assumptions. The tests below implement that requirement; each maps to M19/M25 criteria, with pass bounds derived from this model. All tests run on disposable PG16 **and** PG17 with a synthetic/recording transport (Track B M29: no live upstream requests).

### 9.1 Test cases

| ID | Test (500-posting detail board unless stated) | Maps to | Pass bound (derived) |
|---|---|---|---|
| C1 | Best case: 20 slots, no failures, no arrivals | M19 benchmark, M25 labelling | T100 = 25 exactly; labelled best-case in report |
| C2 | Listing board, capacity from measured extraction_ms | M19, Gate 5 `ceil(500/capacity)` | T100 = ceil(500/capacity); capacity derivation logged |
| C3 | Shared pay, disjoint sustained 30% / 60% | M25 shared enrichment, M5 shared counter | T100 = 36 / 63 exactly; combined detail calls ≤ 20 every run |
| C4 | Joint pay+skill fetch, H=50, λ=5 | M25, Track B M26 freshness | T100 = 25; T_empty ≤ 38 (sim 34 + margin); pay re-eligibility after H proven |
| C5 | Deadline-derived budgets 16/12/8 via stubbed rate_snapshot + fake clock | M25 effective budgets, Track B M6 | T100 = 32/42/63; derivation inputs logged per run (§9.3) |
| C6 | Scripted transient failures: first attempt of every 10th posting fails (f=10% deterministic) | M25 transient failures, M19 attempt discipline | T_resolved ≤ 30 (550 attempts → 28 + backoff tail 2); ≤1 attempt/posting/run; no attempt before next_retry_at |
| C7 | Seeded-random failures f=10% and f=20% (fixed seeds in test) | M25 | T_resolved ≤ 34 (f=10%) / ≤ 44 (f=20%) = fluid + tail + margin (§9.2); attempts ≤ 5/posting |
| C8 | Poison postings 1% + f=10% | Track B M26 termination, M19 states | T_resolved ≤ 45; terminal failures labelled with reason; zero budget consumed by terminal postings after termination |
| C9 | Extractor throws on 100% of postings | M19 failure isolation | Ingestion/closure results identical to no-skill baseline; all postings failed/terminal, none success |
| C10 | Arrivals λ=5 (scripted), f=0 and f=10% | M25 arrival assumptions | Initial T100 = 25 / ≤31; T_empty ≤ 38 / ≤46; max wait ≤ T_empty |
| C11 | Arrivals λ=25 > μ=20 (scripted) | M25 non-convergence reporting | Initial T100 = 25 (FIFO shield); backlog slope within 5±1/run reported as non-convergent with capacity named; no false convergence claim |
| C12 | Two boards 500+500, shared quota 20, round-robin | M25 fairness, Track B Gate 4 caps | Each board T100 ≤ 52 (bound 50 + margin); per-board max wait ≤ 52; refresh tasks not starved (claim-order assertion) |
| C13 | Two boards, λ_A = 20 arrivals to A only, round-robin | M25 fairness under skew | Board B T100 ≤ 52 despite λ_A = Q |
| C14 | Dictionary bump on converged detail board (best + C3 production shape) | M19 outdated, M25, Gate 5 bump criterion | +25 runs best; ≤ +62 runs production shape (sim 55 + margin); outdated labelling; matching excludes outdated until re-extracted |
| C15 | Dictionary bump on listing board | M19/M25 | 1 run (or ceil(500/capacity)) |
| C16 | Five unchanged refreshes after convergence | M19 skip rule, Gate 5 | 0 re-extractions, 0 detail calls for skill purposes; counters prove it |
| C17 | Deadline exhaustion mid-run (budget cut after k postings) | M19 budget accounting, Track B M9/M27 | Exact deferral count = eligible − attempted; deferred converge next runs within C5 bound for reduced S; no partial skill state (persist stop leaves resumable state) |
| C18 | Source restriction: quota cap 5/run; cadence every 3rd run; no detail route | M25 source restrictions, M23 matrix | T100 = 100; 75 calendar runs with scheduled-run count 25 reported separately; no-route source: 0 detail calls, honest non-converging label |
| C19 | Correlated outage: 2 runs f=100% every 20, base f=5% (scripted) | M25 transient failures (correlated) | T_resolved ≤ 34 (sim 30 + margin); backoff respected across outage boundary |
| C20 | Budget accounting audit across C1–C19 | M19 counters, D-5 | Every run: combined detail calls ≤ 20; extraction_ms ≤ budget; attempted = succeeded + failed; eligible = attempted + deferred (+ backoff-waiting reconciled); per-posting deadline check instrumented |

### 9.2 Pass-bound derivation rule

Deterministic/scripted tests assert the exact fluid bound `ceil(N/S_skill)` (C1, C3, C5, C18) or the scripted-attempts bound `ceil(attempts_scripted/S_skill) + backoff_tail` (C6: 28 + 2). Seeded-random tests assert `fluid + tail(f) + margin`, where `tail(f)` is the §5.2 p90 correction (+1/+3/+6 runs at f=5/10/20%, S=20, scaled by `20/S_skill`) and margin = max(2 runs, 10%). Arrival tests assert T_empty against `N/(μ−λ)` + 15% (Poisson first-passage allowance), only in regimes with `λ ≤ 0.7μ`; regimes above that are reported, not pass/fail gated. Non-convergence tests (C11) pass by *correctly reporting* non-convergence with the binding constraint — a convergence claim there is a failure. Bounds are frozen in Gate 1 against this model; if implementation measurements (reserve, per-call cost, rps) move S_skill, bounds are recomputed from the formulas, never silently relaxed.

### 9.3 Instrumentation required

Per run, persisted or log-emitted with the execution record:

- Slot derivation: `task_budget_ms`, `listing_elapsed_ms`, `persistence_reserve_ms`, `per_call_cost_ms` (with pacing interval and rps source), `deadline_slots`, `quota_slots` per domain (source/host/platform), `gross_slots`, `pay_slots_used`, `skill_slots`, `rate_snapshot` version/age.
- Counters: `eligible_before`, `attempted`, `succeeded`, `failed_transient`, `failed_terminal`, `deferred_budget`, `backoff_waiting`, `backlog_end`, `oldest_pending_age_runs`, `extraction_ms_total`, `detail_calls_total` (skill + pay, asserted ≤ 20).
- Per posting (attempt metadata, M19): state transitions with run ids, `attempt_count`, `next_retry_at`, `last_error_class`, first-attempt and success run ids — sufficient to reconstruct max wait and starvation assertions without retaining description text or skill arrays.
- Reconciliation identities asserted in-test: `attempted = succeeded + failed_transient + failed_terminal`; `eligible_before = attempted + deferred_budget`; `backlog_end = backlog_start + arrivals − succeeded − terminal`.
- Fairness: per-board attempted/succeeded per run and per-board T100/max-wait at test end.

### 9.4 What Gate 5 must not claim

Best-case results labelled best-case everywhere (M25); no unconditional 25-run completion claim; hosted convergence **not measured** (disposable evidence only, M29); wall-clock claims name their M22 quantity and cadence assumption; λ≥μ regimes reported as non-convergent with capacity named.

---

## 10. Limitations and Gate 1 open inputs

1. **Persistence reserve not yet measured.** Deadline slots (8/12/16) are scenario inputs; Track B Gate 3's re-derived reserve and per-platform rps/quota domains (Gate 1B, Track F reviews) will move S_skill and every bound with it. Formulas, not constants, are the deliverable.
2. **Failure independence.** Base model assumes independent per-attempt failures; the outage scenario covers one correlated shape (periodic total outage). 429/Retry-After dynamics with shared cooldown propagation (Track B M28) may correlate failures across boards sharing a quota domain — not modelled; Gate 5 C19 is the minimum correlated test.
3. **Arrival process.** Poisson new+changed arrivals with 50% change share; real boards have bursty posting patterns and closure churn (closures shrink backlog — favourable, unmodelled). Change-age retention policy (re-enqueue at change vs retain age) is a Gate 1 freeze item; stability is unaffected, wait distribution shifts.
4. **Pay policy unresolved by design.** Joint vs disjoint and pay priority ordering change bounds materially (§5.3); Gate 1 must freeze the realized policy and freshness horizon H before Gate 5 bounds are final. Fractional bounds are the safe planning default until joint coordination is proven.
5. **Attempt parameters are model choices.** `MAX_ATTEMPTS=5`, backoff 1/2/4 runs, and the 20-seed stochastic base are stated assumptions for Gate 1 to freeze or amend; tail corrections scale with backoff depth.
6. **No closure/dedup/cluster effects.** Canonical replacement, cluster merge/split and Track E retention interactions (M17) affect which occurrences need extraction but not the slot arithmetic per occurrence; board N should be read as live occurrences needing detail fetches.
7. **Extraction CPU** uses the measured 4.81 ms/job (warm disposable); cold/hosted CPU is not measured and affects only the listing-board capacity formula's input.
8. **Single-source run cadence.** Multi-source scheduler contention for task slots (many sources due simultaneously) is Track B's claim-order domain; this model bounds per-source convergence given its runs, and §8 converts runs to time only under stated cadence assumptions.

---

## 11. Reproducibility

`python3 model.py` (stdlib only) regenerates `results.json` and `tables.md` deterministically: deterministic scenarios are seed-independent; stochastic scenarios use seeds 1–20 (`random.Random(seed)` per scenario run). Best-case self-check prints `PASS` only if T100 = 25. File integrity: `MANIFEST.sha256`.

---

## Appendix — generated tables (verbatim from `tables.md`)

## Scenario results: runs to milestones (500-posting detail board unless stated)

| Scenario | T95 | T99 | T100 success | T resolved | T empty | max wait (med) | terminal (med) | final backlog (med) | backlog slope/run (med) |
|---|---|---|---|---|---|---|---|---|---|
| a_best_case | 24 | 25 | 25 | 25 | 25 | 25 | 0 | 0 | 0.00 |
| b1_pay30 | 34 | 36 | 36 | 36 | 36 | 36 | 0 | 0 | 0.00 |
| b2_pay60 | 60 | 62 | 63 | 63 | 63 | 63 | 0 | 0 | -7.92 |
| b3_pay_explicit_joint | 24 | 25 | 25 | 25 | 25 | 25 | 0 | 0 | 0.00 |
| b3b_pay_joint_fresh15_lambda5 | 24 (p90 24, max 24) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | not converged | 25 | 0 | 173 | 1.33 |
| b3c_pay_joint_fresh50_lambda5 | 24 (p90 24, max 24) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 34 (p90 35, max 35) | 25 | 0 | 0 | 0.00 |
| b4_pay_explicit_disjoint | 34 | 36 | 36 | 36 | 36 | 36 | 0 | 0 | 0.00 |
| c_deadline_16 | 30 | 31 | 32 | 32 | 32 | 32 | 0 | 0 | 0.00 |
| c_deadline_12 | 40 | 42 | 42 | 42 | 42 | 42 | 0 | 0 | 0.00 |
| c_deadline_8 | 60 | 62 | 63 | 63 | 63 | 63 | 0 | 0 | -7.92 |
| d_fail_5 | 25 (p90 26, max 26) | 26 (p90 27, max 27) | 27 (p90 28, max 29) | 27 (p90 28, max 29) | 27 (p90 28, max 29) | 27 | 0 | 0 | 0.00 |
| d_fail_10 | 27 (p90 27, max 28) | 28 (p90 28, max 29) | 29 (p90 31, max 31) | 29 (p90 31, max 31) | 29 (p90 31, max 31) | 29 | 0 | 0 | 0.00 |
| d_fail_20 | 30 (p90 31, max 31) | 32 (p90 32, max 32) | 35 (p90 38, max 41) [19/20 seeds] | 34 (p90 38, max 41) | 34 (p90 38, max 41) | 34 | 0 | 0 | 0.00 |
| d_fail10_poison1 | 28 (p90 29, max 29) | 29 (p90 30, max 32) [15/20 seeds] | not converged | 35 (p90 39, max 41) | 35 (p90 39, max 41) | 30 | 4 | 0 | 0.00 |
| d_outage | 28 (p90 29, max 29) | 29 (p90 30, max 30) | 30 (p90 31, max 32) | 30 (p90 31, max 32) | 30 (p90 31, max 32) | 30 | 0 | 0 | 0.00 |
| e_lambda_5 | 24 (p90 24, max 24) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 34 (p90 35, max 35) | 25 | 0 | 0 | 0.00 |
| e_lambda_20 | 24 (p90 24, max 24) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | not converged | 25 | 0 | 504 | -0.01 |
| e_lambda_50 | 24 (p90 24, max 24) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | 25 (p90 25, max 25) | not converged | 25 | 0 | 3654 | 29.77 |
| e_lambda5_fail10 | 27 (p90 27, max 28) | 28 (p90 28, max 29) | 29 (p90 31, max 33) | 29 (p90 31, max 33) | 40 (p90 43, max 46) | 29 | 0 | 0 | 0.00 |
| g_bump_best | 49 | 50 | 50 | 50 | 50 | 24 | 0 | 0 | -9.80 |
| g_bump_production | 132 (p90 133, max 133) | 134 (p90 135, max 136) | 135 (p90 137, max 138) | 135 (p90 137, max 138) | 172 (p90 178, max 181) | 55 | 0 | 0 | -7.27 |
| h_moderate | 46 (p90 46, max 47) | 48 (p90 48, max 48) | 48 (p90 49, max 53) | 48 (p90 49, max 53) | 94 (p90 97, max 100) | 48 | 0 | 0 | -5.39 |
| h_stressed | 66 (p90 67, max 69) | 69 (p90 70, max 72) | 70 (p90 72, max 72) | 70 (p90 72, max 72) | 229 (p90 245, max 254) | 70 | 0 | 0 | -2.13 |
| h_stressed_lambda8 | 67 (p90 68, max 68) | 70 (p90 71, max 71) | 70 (p90 71, max 72) | 70 (p90 71, max 72) | not converged | 70 | 0 | 614 | 0.88 |
| i_quota5 | 95 | 99 | 100 | 100 | 100 | 100 | 0 | 0 | -5.00 |
| i_cadence3 | 72 | 75 | 75 | 75 | 75 | 75 | 0 | 0 | -6.94 |
| i_no_detail_route | not converged | not converged | not converged | not converged | not converged | 0 | 0 | 500 | 0.00 |
| f_listing_blind | not converged | not converged | not converged | not converged | not converged | 1 | 0 | 480 | 0.00 |

## Two-board fairness (shared quota 20/run)

| Scenario | boardA T100 | boardB T100 | Jain (service shares) |
|---|---|---|---|
| f_round_robin | 50 | 50 | 1.000 |
| f_proportional | 50 | 50 | 1.000 |
| f_strict_priority | 25 | 50 | 1.000 |
| f_global_fifo | 25 | 50 | 1.000 |
| f_asym_round_robin | 30 | 10 | 0.692 |
| f_asym_proportional | 30 | 30 | 0.692 |
| f_asym_strict_priority | 25 | 30 | 0.692 |
| f_strict_lambdaA | 25.0 | None | 0.500 |
| f_rr_lambdaA | 50.0 | 50.0 | 0.725 |

## Analytical cross-checks

| Case | S_skill | f | λ | μ=S(1−f) | ceil(N/μ) | fluid T_empty | NegBin p90 runs | stable |
|---|---|---|---|---|---|---|---|---|
| best | 20 | 0.0 | 0.0 | 20.00 | 25 | 25.0 | 25.0 | True |
| pay30 | 14 | 0.0 | 0.0 | 14.00 | 36 | 35.71 | 35.71 | True |
| pay60 | 8 | 0.0 | 0.0 | 8.00 | 63 | 62.5 | 62.5 | True |
| deadline16 | 16 | 0.0 | 0.0 | 16.00 | 32 | 31.25 | 31.25 | True |
| deadline12 | 12 | 0.0 | 0.0 | 12.00 | 42 | 41.67 | 41.67 | True |
| deadline8 | 8 | 0.0 | 0.0 | 8.00 | 63 | 62.5 | 62.5 | True |
| fail5 | 20 | 0.05 | 0.0 | 19.00 | 27 | 26.32 | 26.65 | True |
| fail10 | 20 | 0.1 | 0.0 | 18.00 | 28 | 27.78 | 28.28 | True |
| fail20 | 20 | 0.2 | 0.0 | 16.00 | 32 | 31.25 | 32.05 | True |
| lam5 | 20 | 0.0 | 5.0 | 20.00 | 25 | 33.33 | 25.0 | True |
| lam5_f10 | 20 | 0.1 | 5.0 | 18.00 | 28 | 38.46 | 28.28 | True |
| h_moderate | 11 | 0.05 | 5.0 | 10.45 | 48 | 91.74 | 48.46 | True |
| h_stressed | 8 | 0.1 | 5.0 | 7.20 | 70 | 227.27 | 70.7 | True |
| quota5 | 5 | 0.0 | 0.0 | 5.00 | 100 | 100.0 | 100.0 | True |

## Sensitivity: fluid runs-to-empty, N=500 (— = unstable, λ ≥ μ)

| S_skill | f | μ | λ=0 | λ=5 | λ=10 |
|---|---|---|---|---|---|
| 20 | 0% | 20.0 | 25 | 33 | 50 |
| 20 | 5% | 19.0 | 26 | 36 | 56 |
| 20 | 10% | 18.0 | 28 | 38 | 62 |
| 20 | 20% | 16.0 | 31 | 46 | 83 |
| 16 | 0% | 16.0 | 31 | 46 | 83 |
| 16 | 5% | 15.2 | 33 | 49 | 96 |
| 16 | 10% | 14.4 | 35 | 53 | 114 |
| 16 | 20% | 12.8 | 39 | 64 | 179 |
| 12 | 0% | 12.0 | 42 | 71 | 250 |
| 12 | 5% | 11.4 | 44 | 78 | 357 |
| 12 | 10% | 10.8 | 46 | 86 | 625 |
| 12 | 20% | 9.6 | 52 | 109 | — |
| 8 | 0% | 8.0 | 62 | 167 | — |
| 8 | 5% | 7.6 | 66 | 192 | — |
| 8 | 10% | 7.2 | 69 | 227 | — |
| 8 | 20% | 6.4 | 78 | 357 | — |
| 5 | 0% | 5.0 | 100 | — | — |
| 5 | 5% | 4.8 | 105 | — | — |
| 5 | 10% | 4.5 | 111 | — | — |
| 5 | 20% | 4.0 | 125 | — | — |

