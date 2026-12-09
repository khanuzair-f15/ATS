# DEP-C-32 disposition + numeric H finalization (Track C C7)

**Date:** 2026-12-09. **Authority:** Uzair directive 2026-12-09 §6 sequence +
confirmation (DEP-C-32 local disposition accepted; reserve params fixed:
pairs coefficient 0.001, max reserve 12 s, task budget 15 s).
**Model:** `h_finalization_model.py` → `h_finalization_results.json`
(stdlib, reproducible). Successor to `gate3-prep/depc33/STABILITY_RECHECK.md`
(DEP-C-33 re-check); that document's tier *structure* is retained, its
S_skill scenarios are superseded by the derivation below.

## 1. DEP-C-32 disposition record

- **B input:** approved reserve
  `R = 1.25 × (1.0 + 0.0045·S + 0.00047·N + T·(0.005 + 0.0000006·N + 0.001·pairs))`,
  `pairs = N/distinct_titles`; S ≤ 500 adaptive; 12 s ceiling; 15 s task
  budget; subsequent-operations reserve 3.0 s. B25 locally supports the
  reserve contract (worst measured/reserve 0.65; Phase D re-validation:
  duplicates-10,000 max segment 8.12 s within ceiling+budget).
- **Disposition: LOCALLY SUPPORTED for the reserve contract.** Evidence
  class: disposable PG16.16/PG17.12, synthetic boards, fresh-subprocess
  segment invocations (index cost charged per invocation).
- **Retained verification (not waived):** integrated Step 6 verification
  against actual staged transactions in the integrated candidate;
  hosted re-measurement before activation; skewed-distribution
  (pairs) verification at integration — `pairs` is **estimated**
  (fitted 0.00086/pair, rounded up to 0.001); real title-skew
  distributions are unmeasured.
- **C consumption:** S_skill derivation (§2) + H finalization (§3) +
  stability re-run (§4). Gate 3 budget/freshness finalization is
  unblocked on the DEP-C-32 axis at the locally-supported level;
  Gate 5 re-proves on the integrated candidate (M25 production-shaped
  convergence + reserve re-check with measured c).

## 2. S_skill derivation (explicit, labelled)

**Shape (headline): B enrichment contract v1 follow-up architecture.**
Per listing cycle, a source executes sequential `enrichment_followup`
invocations (per-source claim exclusion serializes them). Each
invocation attempts a batch of 20 postings; its detail slots come from
the production `derive_detail_budget` token simulation (ported
verbatim): deadline 15 s, per-call allowance 1.0 s, reserve holdback
`R(N_pool, S=20, T=20, pairs) + 3.0` subsequent; invocation duration =
last detail finish + R + 3.0. The limiter token bucket (rate r,
burst = max(1, 2r), the `context.py` rule) persists across
invocations in the cycle. `S_skill = min(20, slots within cycle
window)` — 20 is the D-5 hard cap per source per listing run.

**Assumptions (labelled):** cycle windows {60, 300, 900, 3600} s
(per-platform cadence is a wiring input — **assumed**); rates
{0.5 provisional default pending U-03, 1, 2, 5} rps; N_pool = pool
cardinality scenarios {140…10,000}; pairs {1, 2, 10, 100, 200}
(**estimated**); batch T=S=20 (all-touched worst per batch);
listing-traffic limiter sharing modelled as admissions-at-cycle-start
sensitivity (0 in headline; contract v1: no separate quota).

**Results (modelled from approved inputs; mechanics measured B-side):**

| Case | S_skill |
|---|---|
| Cycle ≥ 300 s, any rate ≥ 0.5, N_pool ≤ 10,000, pairs ≤ 200 | **20 (cap-bound)** |
| Cycle 60 s, rate ≥ 1 | 20 (N_pool ≤ 5,000); 16 (N_pool 10,000) |
| Cycle 60 s, rate 0.5 | 16 (N_pool ≤ 500); 12 (1,500–5,000); 8 (10,000) |
| Pairs skew @300 s | S_skill stays 20; invocation count grows (pairs 200, 0.5 rps: 20 invocations, ≈290 s of the 300 s window — tight; skew-verified at integration) |
| Legacy single-invocation shape (detail inside listing invocation) | 0–6 — **cannot sustain λ=5 at N_pool ≥ 1,500**; contract v1's follow-up architecture is load-bearing, not optional |

Per-invocation slots (N_pool 5,000, pairs 1): R_batch = 4.525 s;
0.5 rps → 3 slots/invocation × 7 invocations; ≥1 rps → 7 × 3.
Initial drain at S_skill=20: N=500 cohort = 25 cycles (matches W3's
25-run best case, now deadline-derived rather than assumed).

**Headline S_skill = 20** for cycles ≥ 300 s (or ≥ 60 s at rate ≥ 1),
joint pay+skill fetch. Disjoint-pay30 sensitivity: S_skill = 14.

## 3. Finalized tiered H (claims basis: 0.7 operating margin)

Service at S_skill=20: `20×0.95 = 19.0`/cycle boundary;
`0.7×19 = 13.3`/cycle claims. With λ_new=5, c=5% (assumed):
claims budget for expiry `= 13.3 − 5 − 0.05N = 8.3 − 0.05N`;
`W_claims(N) = ceil(N / (8.3 − 0.05N))`.

| Tier | Enriched detail-board N | H = W (cycles) | Claim strength |
|---|---|---|---|
| T1 | N ≤ 38 | **6** | margin-backed |
| T2 | 39–71 | **15** | margin-backed |
| T3 | 72–110 | **40** | margin-backed |
| T4 | 111–140 | **108** | margin-backed |
| T5 | 141–165 | formula `ceil(N/(8.3−0.05N))` (188 @150) | margin-exhausted; label fragile |
| T6 | 166–280 | boundary formula `ceil(N/(14−0.05N))` (167 @250) | boundary only, **no margin claim** |
| T7 | N > 280 | **expiry disabled** (change-driven, oldest-first) | unbounded-lag label at assumed c=5% |

Boundary (no-margin) reference: N_max = 70 @ planning f=0.20
(95 @ λ=0); margin N_max = 41.5. Spike f=0.30: boundary N_max = 47
(transient, absorbable). Change-only: 280 boundary / 166 margin.
Tight-cadence sensitivity (60 s cycle, 0.5 rps, S_skill=12):
claims tiers collapse (W=6 only N ≤ 13; margin ceiling N < 60) —
**headline tiers require cycle ≥ 300 s at 0.5 rps, or rate ≥ 1 rps
at 60 s**; cadence/rate are wiring inputs recorded per platform.

H is frozen in cycles; conversion to wall-clock uses each platform's
listing cadence (B contract default freshness window 7 days maps
through cadence at wiring). Disabling expiry (T7) does not bypass
stale-evidence/provenance/dictionary-version correctness: change-
driven re-fetch, hash-freshness contribution rule and epoch
invalidation apply unchanged; only the expiry *trigger* is off, and
coverage labels must state the unbounded-lag assumption (real
c ≤ 2.8%/cycle @500 boundary / ≤1.66% margin would re-tier; c is
unmeasured until post-beta).

## 4. Stability / convergence re-run verdicts

Unified condition `λ_new + f_fresh·N < S_skill(1−p_t)` at finalized
S_skill=20 (cycle ≥300 s): **stable within T1–T4 claims tiers;
boundary-stable to N=280 (change-only) / N=70 (planning f);
N=500 unsustainable at assumed c=5% under every f case** (needs
c ≤ 2.8% boundary). Initial-cohort coverage converges in all tiers
(oldest-first FIFO shield); *freshness* (bounded staleness) is
guaranteed only T1–T4 (margin) / T1–T6 (boundary). Cohort-spike
f=0.30 is a one-cycle transient absorbed by backlog when steady
state is stable. Pairs-skew sensitivity: S_skill stays cap-bound at
300 s cycles across pairs ≤ 200, but worker-seconds per cycle grow
≈4× (20 invocations @pairs200/0.5 rps) — integrated verification
must confirm worker capacity + real skew (retained, §1).
Listing-inline boards remain outside the condition entirely.
The few-second objective is untouched: website refresh / DB
visibility stay seconds-scale; detail-board freshness is
cycles-scale and labelled distinctly. D-2 ceilings unchanged
(freshness enters M18 via the churn line only).

## 5. Gate 5 re-proof obligations carried forward

Tier-boundary tests (T1 W=6 stable; T4/T5 boundary; T7 label
assertion), spike-absorption, H recomputation if integrated S_skill
differs, production-shaped convergence (shared pay enrichment,
deadline budgets, source restrictions, transient failures, fairness),
real-c re-measurement post-beta, pairs-skew verification on real
title distributions. Bounds recomputed from formulas, never relaxed.
