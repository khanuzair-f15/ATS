# Gate 4 — enrichment contract verification report (JI-PROMPT-2026-12-08-01, B5)

Environment: disposable PostgreSQL 16.16, port 55449, synthetic fixtures
only, no live requests. VM load during runs 6.2–15.8 (contended;
wall-clock figures carry that label). Hosted behaviour NOT MEASURED.
Pacing scaled to 5 rps per source so runs finish in minutes; 0.5 rps
figures are modelled from measured fetch counts and labelled modelled.
Prototype pacing is per-source-domain; platform-domain shared pacing is
covered by the Gate 1A/2 limiter evidence, not re-measured here —
claim-order fairness is what scenario B exercises.

Contract: CONTRACT_V1.md (same directory). Harness: gate4_proto.py.
Raw results: gate4_results.json.

## Scenario A — Figma-like convergence (MEASURED, scaled)

140 postings, 136 needs_detail (97%), budget 20 fetches/cycle, 5 rps,
5% transient / 1% permanent failures, 4 workers.

- Converged (all enriched or terminal) in **8 cycles**; budget lower
  bound is ⌈136/20⌉ = 7 — retries cost exactly one extra cycle.
- 144 fetches total; 8 transient events; 1 permanent terminal;
  attempts histogram {1:128, 2:8} (+4 never-needed).
- **Budget violations: 0** (budget decremented atomically at claim;
  an earlier harness version that decremented at slot time drove
  budget to −1 and wedged — fixed and re-run; the contract's §4
  accounting rule is claim-time decrement).
- Wall 29.2 s ≈ pacing bound 144/5 = 28.8 s (measured, contended VM).
- Modelled at 0.5 rps platform rate: 288 s of pacing if cycles run
  back-to-back; under production refresh tiers (hot 6 h) convergence
  is 8 listing cycles ≈ 48 h wall (modelled, tier-dependent). The
  cycle count, not pacing, is the binding convergence metric.

## Scenario B — starvation: RR+aging vs FIFO-large-first (MEASURED, scaled)

1 large source (136 needs) + 5 small sources (12 needs each), same
platform, budget 20/cycle each.

| Claim order | Small-source max wait | Small-source avg wait | Large max wait | Cycles |
|---|---|---|---|---|
| RR + aging (contract §5) | 5.5–7.7 s | 3.0–3.7 s | 31.6 s | 8 |
| FIFO large-first | 6.3 → 12.5 s (grows with source rank) | 4.9 → 11.3 s | 38.6 s | 8 |

Both converge in 8 cycles (budget-bound), but FIFO makes small-source
wait grow monotonically with queue position — the starvation gradient
PERF-2026-12-07-08 names. RR+aging bounds small-source wait
independently of the large board's size, as §5's sketch predicts.
Zero budget violations in both.

## Scenario C — freshness, closures, f measurement (MEASURED mechanics, ASSUMED change rates)

After convergence (cycle 8), per cycle: 5% of enriched postings get a
detail-only change, postings enriched ≥6 cycles ago expire, 2% close.

- **f (stale fraction per cycle):** cycle 8 spike **0.302** (the
  bulk-enriched cohort from cycles 1–2 expires together); steady state
  cycles 9–13 **0.159–0.202** (mean ≈0.183); cycle 14: 0.073 (cohort
  passed).
- **Backlog finding:** stale inflow ≈20–22/cycle vs budget 20/cycle
  minus retry overhead → λ marginally exceeds μ_eff; stale backlog
  grows 22 → 29 over cycles 9–14. At these rates the 20/run budget
  does **not** sustain freshness for a 139-posting enriched board.
  Required budget (modelled from measured inflow):
  ≥ ⌈f·N·(1 + p_t/(1−p_t))⌉ ≈ **23/cycle**, or freshness window
  ≥8 cycles at budget 20.
- Closures: 13 postings closed by cycle 14; pending follow-ups
  cancelled; no fetches after closure (claim predicate excludes
  `closed`).
- Re-enrichment works through the same idempotent task path
  (new revision keys); no duplicate-fetch loops observed.

## Scenario D — retry convergence at 20% transient failure (MEASURED, scaled)

- Converged in **13 cycles** (vs 8 at 5%); 177 fetches (retry overhead
  1.30× vs 136 base; geometric model 1/(1−0.2)=1.25 — measured
  overhead consistent).
- 41 transient events; attempts histogram {1:104, 2:25, 3:5, 4:2};
  **1 posting exhausted max attempts (4)** → permanent terminal, as
  contracted. No unbounded retry path exists.
- Convergence condition (contract §6) verified in the λ<μ_eff regime;
  scenario C demonstrates the λ≥μ_eff boundary behaviour (visible
  backlog growth, listing budget intact, no silent divergence).

## DEP-C-33 inputs — freshness fraction f (for Track C)

Measured mechanics under stated assumptions; change rates are
assumptions, not measurements (no real change-rate data exists yet):

| Assumption set | f (steady) | Notes |
|---|---|---|
| 5% detail-change/cycle, no expiry | 0.05 | change-only |
| Expiry window W cycles, no changes | ≈1/W (0.167 @ W=6) | cohort spikes up to ~2× steady |
| 5% change + W=6 expiry (scenario C) | **≈0.18** (0.16–0.20) | spike 0.30 on cohort expiry |
| 5% change + W=8 expiry | ≈0.17 (modelled) | sustainable at budget 20, N≈140 |

Recommended planning value for C's stability check λ < S_skill(1−f):
**f = 0.20** with the cohort-spike caveat. f must be re-measured on
real change rates post-beta (contract §10 open item).

## DEP-C-32 context — per-run budget inputs (reserve stays Gate 3 Step 2)

- The 20/run budget (D-5) is the binding convergence constraint, not
  pacing: cycles-to-converge = ⌈needs × retry_overhead / 20⌉.
- Sustainability condition per source: budget ≥ f·N_enriched·(1 +
  p_t/(1−p_t)). At f=0.18, N=139, p_t=0.05 → ≥23. Sources whose
  enriched board exceeds ~110 postings cannot sustain W=6 freshness
  at budget 20 (modelled from measured inflow).
- Reserve derivation should therefore treat enrichment fetches as
  budget-capped at 20/run/source with retry overhead factor
  1/(1−p_t) — inputs for the Gate 3 Step 2 operating point, not a
  reserve decision here.

## Contract conformance (prototype level)

Verified by prototype: idempotent enqueue (unique key), budget cap
with claim-time accounting, RR+aging starvation bound, bounded retries
→ permanent terminal, freshness triggers (change + expiry) with
re-enrichment, closure cancels work, convergence in finite cycles
under λ<μ_eff. Not verified here (production wiring / Gate 5):
claim fencing under real worker loss, limiter cooldown interaction,
hosted pacing, PG17 matrix. PERF-2026-12-07-08 design closure is
supported; code/CI closure awaits integrated conformance tests
(CONTRACT_V1 §9).

## Reproduction

```
# disposable PG16 cluster on 55449 (initdb as pguser; see harness header)
~/workspace/jobindex-q22/venv/bin/python gate4_proto.py   # writes gate4_results.json
```
Seed 20261208 fixed. Cluster dropped after runs; 0 test databases remain.
