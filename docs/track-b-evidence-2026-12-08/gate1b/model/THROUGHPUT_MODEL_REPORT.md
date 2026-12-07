# Gate 1B Throughput & Latency Model — Track E (JI-PROMPT-2026-12-08-01)

Deterministic model, seed 20261208. Script: `throughput_model.py`; raw results:
`model_results.json`. **Every number below is estimated** (modelled from the stated
bases) unless labelled measured/documented. Nothing here is hosted evidence (M29).
PostgreSQL coordination overhead (Track B, Gate 1A) enters only as a latency
sensitivity; it is never used to justify raising upstream quotas.

## Headline verdicts per M22 quantity

| Quantity | Verdict (estimated unless noted) | Basis |
|---|---|---|
| Website refresh frequency | **Can meet seconds-scale** — presentation-side; bounded by UI/cache refresh, not by polling. It displays the last committed state. | Definition (M22); no model constraint binds it. |
| Database visibility latency | **Seconds-scale after observation** — commit-bound. Disposable-CI PG16 Figma commit measured 9.677 ms initial / 0.684 ms refresh (S1 run 47900828363 evidence, disposable CI, not hosted). Visibility ≈ extraction+persist+commit after a poll observes a change; hosted value **not measured**. | Measured (disposable CI) + estimated composition. |
| Scheduler frequency | **Not binding** at modelled scales — dispatch cadence (20 s dispatch budget) is orders of magnitude faster than tier intervals; scheduler becomes binding only if claim throughput < demand, which the ρ analysis covers via stretch. | Estimated. |
| Upstream polling frequency | Tier-bound by design: hot 6 h, warm 12 h, cool 24 h, dormant 72 h (repo `TIER_SECONDS`, measured from code). Achieved frequency = tier frequency ÷ stretch when ρ>1. | Measured (code) + estimated stretch. |
| Upstream detection latency | **Cannot meet seconds-scale under any tier**: hot median 3.0 h / p95 5.7 h at stretch 1; warm median 6 h. Seconds-scale median detection (60 s) at 9,000 tenants would require ≈1,809 rps aggregate upstream (≈24.1 req/cycle avg) — infeasible and ToS-indefensible. Even a 5-minute median needs ≈362 rps at 9,000 tenants. | Estimated (uniform-arrival within interval). |

**Few-second objective disposition:** the objective is met for website refresh and
(post-observation) DB visibility; it is structurally unmet for upstream detection
latency while polling intervals are hours. This is a tier-policy fact, not a
limiter defect: no cap value changes it. Shortening hot-tier polling for a small
subset is the only lever, priced below.

## 0.5 rps platform-wide default — assessment (not approved as permanent policy)

Utilization ρ = modelled demand ÷ cap, worst platform, 9,000 tenants weighted
(top-10 platforms take 50%):

| Scenario | cap 0.25 | cap 0.5 | cap 1 | cap 2 | cap 5* |
|---|---|---|---|---|---|
| Base (30% enrichment-eligible, 5% retries) | ρ 0.88, 0 overloaded | **ρ 0.43, 0 overloaded** | ρ 0.33 (CSOD-bound) | ρ 0.25 | CSOD-bound |
| Figma-like eligibility (97% eligible) | ρ 2.75, 10 overloaded | **ρ 1.33, 11 overloaded** | ρ 1.03, 1 overloaded | ρ 0.76, 0 overloaded | CSOD-bound |
| Retry 20% (30% eligible) | ρ 1.05, 3 overloaded | ρ 0.51, 0 overloaded | — | — | — |
| No enrichment | ρ 0.05 | ρ 0.02 | — | — | — |

\* At cap 5, platforms with documented platform/host-scope caps run at their
documented cap (CSOD crawl-delay 10 s ⇒ 0.1 rps binds regardless of the default).

Findings:
1. **Listing traffic alone never binds**: no-enrichment ρ ≤0.05 even at 9,000
   tenants. **Enrichment demand is the binding constraint.** The 0.5 rps default
   is sustainable at 9,000 tenants iff the enrichment-eligible fraction stays near
   the 30% base case; at Figma-like 97% eligibility it overloads 11 platforms.
2. Sustainable tenants per platform at 0.5 rps (30% eligible, estimated): warm
   tier — board 40: 1,578; board 140: 466; board 300: 220; board 1,500: 44.
   Large-board platforms exhaust the cap with tens of tenants, not thousands.
3. Per-customer documented quotas (Jobvite 500/day/customer, Kula 200/min/key,
   JazzHR 240/min/account, Freshteam per-plan) bind the **source** domain and are
   satisfied by per-source pacing with wide margin; they must not be modelled as
   platform aggregates (an early model run did this and was corrected — see
   assumptions register A7).
4. Documented platform/host-scope caps override the default where tighter: CSOD
   0.1 rps (crawl-delay 10), Lever 1 rps spacing (crawl-delay 1), SmartRecruiters
   published 10 rps treated as aggregate until scope is verified. Personio
   (≤1 poll/board/15 min) and HireBridge (≤1/day) bind polling frequency directly.
5. Raising the default to 2 rps removes overloads even in the Figma-like case
   (ρ 0.76), but **no evidence in this model justifies raising upstream quotas**:
   the unpublished-aggregate platforms have no documented permission for 2 rps
   platform-wide. The defensible levers are enrichment-demand reduction
   (stored-state eligibility, freshness horizons — Gate 4/M26), tier assignment,
   and per-platform documented evidence (U-03), not a higher blanket cap.

## Fairness (estimated, fluid service simulation)

One platform at 0.5 rps, 1 large source (5,000 postings, 1,550 req/refresh) +
20 small (7 req each); makespan 3,380 s under every policy (work-conserving):

| Policy | Large completes | Small median | Small max |
|---|---|---|---|
| FIFO large-first | 3,100 s | 3,247 s | 3,380 s |
| FIFO small-first | 3,380 s | 147 s | 280 s |
| Round-robin (request-level) | 3,380 s | 275 s | 294 s |

FIFO with large-first claim order starves small sources for ~54 min while one large
board drains; round-robin/aging bounds small-source completion to ~5 min at a
9% cost to the large source. **Recommendation for Gate 1B/2: request-level
round-robin or aging-weighted claim order across sources within a platform domain,
plus per-source follow-up caps (Gate 4)** — fairness is a scheduling property, not
a cap property. Large boards are not starved by round-robin in completion time
(makespan identical); they are delayed only in *first-result* time, which staged
persistence (Gate 3) addresses separately.

## Assumptions register

- A1 Board sizes: lognormal median 40, σ=1.1, cap 10,000 — anchored to Figma 140
  (measured board), 1,500 synthetic (measured ingest), hosted 152 jobs/3 sources.
  Real tenant board distribution: **not measured** (no tenant acquisition yet).
- A2 Page size 100 (Lever/SmartRecruiters code, measured); 30% of boards
  single-request (assumed; Greenhouse/Ashby class).
- A3 Enrichment-eligible fraction: 30% base (assumed typical listing carries
  description), 97% Figma-like (measured: 136/140 deferred). Detail budget
  8×cap per 15 s task (from -06 measured 4 calls at 0.5 rps).
- A4 Tier mix base hot/warm/cool/dormant = 10/40/35/15 (assumed; ADR 0003 defines
  intervals, not mix). Hot-25 sensitivity included.
- A5 Tenant distribution: uniform and weighted (top-10 = 50%) across 78 platforms
  (assumed; Phase H has 3 hosted sources).
- A6 Retry allowance: demand ÷ (1−retry_rate), rates 0/5/20% (assumed; 429
  behaviour per platform not measured).
- A7 Quota scope correction: per-customer/key/account quotas bind source domain,
  not platform (documented scopes in quota table). SmartRecruiters scope unstated
  → aggregate (conservative). CSOD/Lever crawl-delays → host spacing.
- A8 Detection latency: upstream changes uniform within polling interval;
  stretch = ρ when ρ>1 (fluid approximation). Scheduler tick not modelled as
  binding (stated assumption).
- A9 Coordination overhead: excluded from demand; Gate 1A (Track B) measures it.
  If admission latency reaches ~100 ms, effective cap derates by <5% at 0.5 rps
  (sensitivity statement, estimated).

## Skipped / not measured

Hosted latency/throughput (not measured, M29); real tenant board-size and tier-mix
distributions (not measured — no acquired tenants); per-platform 429/backoff
behaviour (not measured); upstream change-arrival process (assumed uniform);
coordination overhead values pending Track B. Model output is estimated throughout
and must not be cited as measured capacity.
