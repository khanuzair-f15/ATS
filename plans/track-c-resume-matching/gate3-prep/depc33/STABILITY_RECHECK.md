# DEP-C-33 stability re-check — λ < S_skill(1−f) with B Gate 4 measured f

**Track C, JI-PROMPT-2026-12-08-05/-07 (C7 unblock). Date: 2026-12-08.**
Inputs: B enrichment contract v1 (`gate4/CONTRACT_V1.md` 83cd2486) + REPORT.md
(disposable PG16, mechanics measured, change rates assumed); W3 M25 model
(simulation/estimated); Gate 1 freeze §8/§15–16. Model: `stability_model.py`
→ `stability_results.json` (reproducible, stdlib).

## 1. Definitions (reconciling two different "f"s)

W3's stability condition `λ < S_skill(1−f)` used **f = transient failure rate**.
B's DEP-C-33 delivery publishes **f_fresh = freshness stale fraction per cycle**
(share of enriched postings going stale). These are different quantities; the
re-check unifies them rather than substituting one for the other:

- **λ_new** — new skill-relevant postings arriving per cycle needing a detail fetch.
- **Freshness demand** — `f_fresh · N` re-fetches/cycle (N = enriched detail-board
  postings), with `f_fresh ≈ c + 1/W` (c = detail-change rate/cycle, W = expiry
  window in cycles; components approximately additive per B's table).
- **p_t** — transient failure rate; each success costs `1/(1−p_t)` fetches (B §6).
- **S_skill** — skill detail slots/run under the shared 20/run budget (D-5):
  joint pay+skill fetch ⇒ S_skill = gross slots; disjoint pay ⇒ gross·(1−p_pay).

**Unified stability condition:**
`λ_new + f_fresh·N < S_skill·(1−p_t)` ⇔ `λ_new < S_skill·(1−p_t) − f_fresh·N`.
The task-literal form `λ < S_skill(1−f)` is recovered with λ = total demand
(λ_new + f_fresh·N) and f = p_t. Skill-specific note: expiry-driven re-fetches
are pay-driven; a re-fetch returning an unchanged description costs a budget
slot but zero re-extraction (skip rule). Skill re-extraction demand is driven
by the change component c·N plus dictionary bumps; the shared slot budget is
what the unified condition prices.

**Input labels:** B freshness mechanics **measured** (steady f 0.159–0.202,
mean ≈0.183; cohort spike 0.302; change-only 0.05; expiry-only ≈1/W) under an
**assumed** 5%/cycle change rate (no real change-rate data exists; re-measure
post-beta, B contract §10). S_skill scenarios **simulation/estimated** (W3;
deadline-derived slots await B Gate 3 reserve, DEP-C-32). p_t 0.05 base
(B scenario), 0.10/0.20 W3 sensitivities. Listing boards (9/11 platforms)
need no detail fetches and are outside this condition entirely.

## 2. Verdict per regime (p_t = 0.05, λ_new = 5/cycle unless stated)

Maximum sustainable enriched board size `N_max = (S_skill(1−p_t) − λ_new)/f_fresh`:

| S_skill case | f=0.20 planning | f=0.30 spike | f=0.05 change-only | f=0.167 expiry W=6 | f=0.183 measured steady |
|---|---|---|---|---|---|
| joint gross 20 | 70 | 47 | 280 | 84 | 77 |
| joint deadline 16 | 51 | 34 | 204 | 61 | 56 |
| joint deadline 12 | 32 | 21 | 128 | 38 | 35 |
| joint deadline 8 | 13 | 9 | 52 | 16 | 14 |
| disjoint pay30 gross 20 (S=14) | 42 | 28 | 166 | 50 | 45 |
| disjoint pay30 gross 16 (S=11) | 27 | 18 | 109 | 33 | 30 |

At λ_new = 0 the joint-20 steady-state bound is N_max ≈ 104 — consistent with
B's modelled "~110 postings cannot sustain W=6 at budget 20" (B: budget ≥23 at
N=139; measured backlog growth 22→29 over cycles 9–14). Arrivals tighten every
bound: at λ_new = 5, **no S_skill case sustains freshness at N=500 under any
f case, and only change-only f=0.05 sustains N=250 (joint-20) / N=140
(joint-16, disjoint-14)**. The 0.30 cohort spike is transient (one cycle in
B's run; backlog absorbs it if steady state is stable — spike verdicts above
are worst-cycle, not steady-state failures).

**Change-rate sensitivity (the binding unknown):** at joint-20, λ_new=5,
stability at N=500 requires c ≤ 2.8%/cycle (≤1.66% with W3's λ≤0.7μ operating
margin); at N=250, c ≤ 5.6% (3.3% with margin); at N=140, c ≤ 10% (5.9%).
The assumed c=5% therefore decides the N=500 verdict; real c is unmeasured.

## 3. Freshness horizon H — finalization proposal (freeze H slot)

H cannot hold corpus-wide at W=6 under the 20/run budget. Proposed tiered H
(cycles; joint fetch, p_t=0.05, λ_new=5, c=5% assumed; W_min = N/(S(1−p_t)−λ_new−cN)):

| Enriched detail-board N | H (cycles) | Basis |
|---|---|---|
| N ≤ 70 | **6** | stable at planning f=0.20 (N_max=70) |
| 70 < N ≤ 110 | **13** | W_min=12.9 at N=110 |
| 110 < N ≤ 140 | **20** | W_min=20.0 at N=140 |
| 140 < N ≤ 250 | **39–167** (set per-board by formula; 39 at λ=0, 167 at λ=5) | W_min formula |
| N > 250 (incl. 500 shape) | **expiry disabled for skill purposes** (H=∞); change-driven re-fetch only, oldest-first | change-only demand 25/cycle > service 19 at N=500 under assumed c=5% |

With W3's 0.7 operating margin the tiers lengthen (N=50→W≈9, N=80→19,
N=110→39, N=140→108); the table above is the stability boundary, the margin
variant is the recommended freeze for pass/fail claims. B's contract default
freshness window (7 days, per-platform configurable) maps to cycles via each
platform's listing cadence; H is frozen in cycles here and converted per
platform at wiring. Deadline-derived S_skill < 20 (DEP-C-32 pending) lengthens
every tier by the same formula — H finalizes numerically only when S_skill
does; the formula and tier structure are the freeze.

**Consequences, stated honestly:**
- Convergence claims (M25) split by tier: initial-cohort coverage still
  converges under oldest-first (FIFO shield, W3 §5.4) in all tiers; *freshness*
  (bounded staleness lag) is guaranteed only in tiers 1–3. In the N>250 tier,
  under assumed c=5%, freshness lag is unbounded and coverage labels must say
  so ("skill data change-driven, freshness lag unbounded at assumed change
  rate; re-measure post-beta"). If real c ≤2.8%, the 500 tier becomes stable —
  the label carries the assumption.
- The few-second update objective is **not** downgraded: website refresh and
  database visibility remain seconds-scale quantities; detail-board freshness
  convergence is a cycles-scale quantity (polling cadence × queue wait), kept
  distinct per M22 vocabulary. Listing-board detection latency is unaffected.
- Skill-first / never-attempted-first ordering (W3 §5.3) is required so pay
  freshness tax never pre-empts first-pass skill coverage; expiry re-fetches
  queue behind change-driven and new-posting demand.

## 4. D-2 stability re-run conclusion

Freeze §8 assumed f ≤0.10 moderate / ≤0.20 stressed (W3 failure-f). B's
planning f_fresh=0.20 sits at the stressed bound and **supersedes the moderate
assumption for convergence claims**: moderate-regime stability now holds only
within the N ranges in §2. This is a material assumption change for M25
convergence/freshness claims and is disclosed here. **D-2 displacement
ceilings are unchanged**: they price bytes/job (dictionary, evidence, arrays,
indexes), which freshness does not alter; the full-coverage scenario remains
the ceiling basis (conservative — freshness-limited tiers retain *less*
current evidence, never more). Freshness enters M18 through the churn line:
re-fetch/rewrite rate ≤ demand rate above (change component drives skill-array
rewrites; expiry-only re-fetches rewrite nothing). No ceiling amendment and
no renewed D-2 approval is required; the tiered-H proposal in §3 is a new
product-visible decision for Uzair via the parent.

## 5. Gate 5 test additions implied

W3 C4 (joint fetch H=50) remains valid for its tier; add: tier-boundary tests
(N=70/W=6 stable; N=140/W=6 backlog-growth reported non-convergent with
capacity named; N=500 change-driven label assertion), spike-absorption test
(cohort expiry 0.30 one-cycle), and H-formula recomputation when DEP-C-32
lands S_skill. Bounds recomputed from formulas, never silently relaxed.
