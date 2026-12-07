# Gate 1B — Architecture selection (JI-PROMPT-2026-12-08-01)

Lead selection from Gate 1A evidence + corrected domain table + throughput
model. Status: **presented for Uzair's Gate 1B approval**; Gate 2 implementation
starts only on approval. All hosted quantities **not measured** (M29).

## Evidence base

- Gate 1A prototypes/benchmarks: `gate1a/REPORT.md` (`f4002386…`) — 11/11
  correctness pass on disposable PG16.15 + PG17.12; per-request vs leasing
  matrix measured locally.
- Domain table (corrected): `gate1b/quota_domain_evidence.md` (`21280589…`) —
  hostname verified 71/78; quota-domain verified 43, assumed 34; numeric quota
  **not measured 61/78**; 17 routes NOT ACTIVATABLE.
- Throughput model: `gate1b/model/THROUGHPUT_MODEL_REPORT.md` (`d4ca9455…`) —
  all outputs estimated; enrichment binds, listing never binds.

## Selection 1 — Quota domains (M17)

Default domain set per platform: **source + host + platform** (73 platforms),
plus **shared** where a shared operator/IP core is evidenced (Comeet,
ApplicantPro, iSolvedHire class), **source + host** for self-hosted
(WP Job Manager, eJobSite). Keys: source = source_id; host = normalized API
host; platform = platform_id; shared = operator/shared-core id. Platform-wide
sitemap fetches are platform-domain requests. Regional hosts (Lever EU,
UltiPro ×3, Paradox EU, Personio.de, SAP families, Workday wdN) stay separate
host domains under one platform domain until evidence splits the platform
quota. Constraint types enforced distinctly: pacing (min spacing), burst
(bucket), concurrency ceiling, daily/window quota, polling-frequency
(scheduler-side min interval, not a limiter admission). Per-customer quotas
(Jobvite 500/day, Kula/key, JazzHR/account) bind the **source** domain.

## Selection 2 — Numeric caps (initial operating defaults, not permanent policy)

- Documented/verified caps govern where they exist (CSOD 10 s spacing; Lever
  1 s spacing; SmartRecruiters 10 rps + 8 concurrent applied at platform+host
  while scope is unstated; JazzHR 240/min keyed + feed once/day/account;
  Personio ≤1 poll/15 min/board; HireBridge ≤1/day as polling constraint,
  flagged inferred pending U-03).
- Undocumented platforms: **initial default 0.5 rps at platform+host domains,
  concurrency 1 per source**. This is an initial operating default pending
  U-03 vendor evidence — explicitly not permanent policy. Review triggers:
  U-03 evidence, Gate 2B measured admissions, hosted benchmark. The throughput
  model shows 0.5 rps sustainable at 9,000 tenants only near 30% enrichment
  eligibility (ρ 0.43 estimated); the binding lever is enrichment demand
  (Gate 4/M26), not cap increases. PostgreSQL benchmarks never justify raising
  upstream quotas (binding note, domain table).
- 17 NOT ACTIVATABLE routes receive no caps and no activation path until their
  blocker (auth/robots/blocked) clears through its own decision.

## Selection 3 — Coordination mechanism (M23/M24/M28)

**Per-request reservations** (Gate 1A option a): atomic multi-domain admission
computing one mutually eligible dispatch time; every domain's pacing state
updated to that common time per its semantics in one transaction; deadline
rejection consumes nothing; state persistent across worker/invocation
boundaries (M14); dispatch grace `min(50 ms, 0.2/max_rate)`, expiry →
re-reserve (M16/M28); waits hold no connection (M18/C10).
Measured basis (local disposable PG): zero slot violations / early dispatches
under overlapping domains (5/2/1 rps), no fresh burst after pool restart
(next slot 0.83–0.94 s at 1 rps), WAL ~180 B/slot (1 domain) / ~460 B
(3 domains), hot-domain ceiling 77–142 admissions/s — ≥15× headroom at
5 rps/domain with 16 adversarial workers. At JobIndex caps (≤0.5 rps default;
max documented 10 rps) admissions stay ≤10/s per domain, far below the
ceiling; leasing's ~3.5× throughput advantage buys nothing here and its
correctness surface (invalidation-at-revalidation, ≤k−1 waste, unrecallable
dispatches) is larger. **Leasing is the measured fallback**, triggered only if
a domain sustains >50 admissions/s (re-checked at Gate 2B with measured
admissions); if adopted: k≤5, generation invalidation mandatory, revalidation
≤1 s priced at Gate 2B.

## Selection 4 — Fairness

Request-level **round-robin/aging claim order** across sources within a
domain (model: small-source median completion 275 s vs 3,247 s FIFO
large-first, estimated), plus per-source follow-up caps at Gate 4. Claim
exclusion (M5) and fencing (M19) unchanged; Gate C joint claim set with
Track E sequences after Gate 2 fencing (DEP-E-I4/I5).

## Numeric bounds Gate 2B must validate (local disposable PG16+17)

- Zero slot violations and zero early dispatches across the M16/M24/M28
  correctness suite (overlapping domains, concurrency, rejection,
  cancellation, delayed dispatch, stale-worker fencing).
- Admission p95 ≤250 ms at ≤4 workers/domain (local; hosted not measured —
  reported as a stated gap, never inferred).
- WAL ≤600 B/slot at 3 domains; limiter state ≤1 MiB pruned, reported in MiB
  and jobs displaced at 400 MiB (DEP-E-S5).
- Observed dispatch pacing reported separately from slot correctness; no
  guaranteed maximum race window claimed (M28).
- PG16 + PG17 correctness both pass (M20).

## D6 — Few-second objective disposition (product decision)

Per M22 quantities (model, estimated): website refresh frequency and database
visibility latency can meet seconds-scale; scheduler frequency is not
binding; **upstream detection latency cannot meet seconds-scale under any
current tier** (hot median 3.0 h / p95 5.7 h; a 60 s median at 9,000 tenants
needs ≈1,809 rps aggregate upstream; 5-minute median ≈362 rps). Recommendation:
accept tier-bound detection as the operating reality, retain the few-second
objective for the website-refresh and DB-visibility quantities, and revisit
hot-subset faster polling only with real tenant/change-rate evidence (no
acquired tenants exist yet to size it). Alternative: commission a hot-subset
polling design now, accepting its upstream cost on estimates alone.

## Draft enrichment contract (DEP-E-I6)

Published with this selection: `gate1b/ENRICHMENT_FOLLOWUP_CONTRACT_DRAFT.md`
for Track E S-4 design; finalized at Gate 4 with conformance tests.

## Not measured / open

Hosted latency, pooler behaviour, WAL and wake lateness (M29); 61 numeric
quotas (U-03); real tenant distributions; PG17 full matrix (reduced only);
lease revalidation cost (fallback only). Gate 3 operating point and Gate 5
push remain separate named gates.
