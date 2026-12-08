# OP-A Dedup Workstream Report (JI-PROMPT-2026-12-08-01 Decision 2)

**Environment:** disposable PG16.16 (55462) + PG17.12 (55463),
loopback only; migration 0028 provisional (down 0027_enrichment).
VM load 3–16 during runs (recorded per run); absolutes are
contended-local upper bounds. Hosted behaviour **not measured**.
Skills @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices — all available, read, followed.

## A. Integrity repairs

**PERF-2026-12-08-02 (deferred canonical trigger abort) — FIXED.**
Migration 0028 replaces `assert_cluster_canonical()` so the
deferred trigger re-reads the CURRENT `job_cluster` row at
evaluation time instead of the queued event's stale
`NEW.canonical_job_id`; a cluster deleted by a same-transaction
union needs no canonical. A new deferred trigger on `job`
membership changes (`cluster_id`/`is_canonical`) validates
affected clusters against current state — strengthening, not
weakening: every previously checked state is still checked, plus
job-side membership moves. Regression tests (both PG majors):
canonical flip in one transaction commits with correct final
canonical; pointing `canonical_job_id` at the non-canonical
member still aborts; moving the canonical member out without
transfer still aborts.

**PERF-2026-12-08-03 (cross-cluster steal) — FIXED.**
`_union_clusters` atomically unions both clusters: job rows locked
by id, then `job_cluster` rows by id (merged Gate C lock order);
canonical chosen deterministically over the union; survivor is
the canonical winner's cluster (else lowest id, else new);
members move, canonical flags clear-then-set, `merged_into`
rewritten for every member, loser cluster rows deleted after all
members move — no orphans, no unique-index collision. Verified:
cross-cluster union test (one survivor, all members, exactly one
canonical), rollback leaves no partial cluster, concurrent
ingestion from two sessions commits with zero canonical
violations and no deadlock, cross-source duplicates cluster.

## B. V3fix + touched-job filtering

`_assign_dedup` now: fetches the same-company pool once per call
(column-light), tokenizes each title once, builds a
**prefix-filtered inverted index** (exact set-similarity join:
Jaccard ≥ 0.85 implies overlap ≥ ceil(0.85·max(|A|,|B|)), so
rarest-token prefixes of length |X| − ceil(0.85|X|) + 1 of any
matching pair intersect; candidates then pass the exact Jaccard
bound before scoring — no candidate cap, no recall loss).
Candidate selection is deterministic: pool order
(first_seen_at, id), first duplicate wins. The discarded
`blocking_key` computation is removed from the hot path
(`blocking_key` remains exported for compatibility). Matching
policy, eligibility, conflict rules and canonical choice are
unchanged; `is_duplicate_with_tokens` is decision-identical to
`is_duplicate`.

Equivalence evidence: randomized + adversarial board (94 jobs:
unicode, near-threshold Jaccards, empty/degenerate titles,
conflicting city/country/type/remote) — V3fix cluster partition
equals a brute-force all-pairs reference partition exactly, 0
canonical violations. Synthetic equivalence is not universal
proof; the reference test is retained as a regression fixture.

Touched-job filtering: dedup re-evaluates only jobs whose
matching state may have changed — new jobs, content-hash changes
(the hash spans every dedup-relevant normalized field incl.
description), reopening (status was not OPEN), stale
`dedup_version` clusters, and enrichment-driven changes (the
enrichment persist path now calls `_assign_dedup` in its fenced
transaction; reprocessing flows through the same path). Cluster
repair re-evaluates canonical over the full union inside the
union itself. Identical refresh touches 0 jobs (verified:
clusters byte-identical after re-ingest).

Memory/index cost (measured, tracemalloc): pool+index build
0.10/0.80/2.67/4.65 s and peak 0.36/3.51/10.68/21.26 MB at
N=140/1,500/5,000/10,000 (≈2.1 KB/job). Full-ingest tracemalloc
peak 126.78 MB @10,000 (harness holds the whole board list;
production segments hold one segment + pool).

## C. Operating-point re-derivation (measured)

Full ingest through successful commits (initial / identical /
10%-churn), 0 canonical violations in every run — the Step 1
full-identical-1500 validation now passes end-to-end:

| N | initial | identical | churn10 | dedup all-touched | dedup scan-only |
|---|---|---|---|---|---|
| 140 | 2.38 s | 0.65 s | 1.22 s | — | — |
| 1,500 | 24.53 s | 6.73 s | 9.60 s | 8.67 s (5.78 ms/job) | 2.29 s |
| 5,000 | 81.80 s | 21.29 s | 41.49 s | 36.40 s (7.28 ms/job) | 21.47 s |
| 10,000 | 179.56 s | 29.90 s | 52.50 s | 100.40 s (10.04 ms/job) | 54.19 s |

Sensitivities @1,500: 20 KB descriptions 20.23 s (no material
change vs 2 KB — descriptions are hashed, not stored);
30% duplicate rate 34.94 s (329 clusters).

Cost model (conservative upper envelopes of measured points):
- persist ex-dedup ≈ 1.0 + 0.0045·N s
- dedup build ≈ 0.00047·N s; marginal ≈ (5 + 0.0006·N) ms/touched job
- dedup(N,T) ≈ build + T·marginal (model vs measured: 105 vs
  100.4 s @10,000; 39 vs 36.4 @5,000; 9.5 vs 8.7 @1,500)

Single-task (unstaged) 15 s feasibility at contended-local
rates: initial ingest crosses ≈900–1,100 postings; identical
refresh ≈2,400; 10%-churn ≈1,700. Staged persistence remains
required at scale (Phase D).

## Proposed numeric operating point (FOR UZAIR APPROVAL)

- **Segment size S = 500 postings.** Worst-case segment cost at
  N=10,000 (all touched): persist 3.25 s + dedup 5.5 s + build
  share 0.23 s ≈ 9.0 s — inside the 15 s task budget with ~40%
  headroom. S=1,000 fails worst-case (16.5 s).
- **Reserve formula (seconds, per segment):**
  `R = 1.25 × (1.0 + 0.0045·S + 0.00047·N/ceil(N/S) + T_seg·(0.005 + 0.0000006·N))`
  where T_seg = touched jobs in the segment (bounded by S).
  A segment is admitted only if R ≤ 12.0 s (15 s budget − 3 s
  fixed headroom for fetch, closure and finalize). The 1.25
  factor is the safety headroom over contended-local measured
  envelopes; hosted re-measurement must re-derive coefficients
  before activation (CI measured 3–25× faster in Step 1).
- **Memory bounds:** dedup pool+index ≤ 2.2 KB/job (≈22 MB at a
  10,000-job board, measured 21.26 MB); per-segment working set
  bounded by S postings' payload + pool structures — propose a
  64 MB segment memory bound for Phase D verification under
  Vercel-compatible limits (full-ingest harness peak 127 MB
  @10,000 includes whole-board materialization that staging
  removes).
- Previous quadratic reserve: superseded, not approved.

Phase D (durable staged persistence) is NOT implemented here;
it starts only after this numeric operating point is approved.

## Verification summary

- New OP-A DB tests: 11/11 PG16 + PG17 (defect reproductions,
  constraint still enforced, union, rollback, concurrency,
  equivalence, touched-filter invalidations, cross-source).
- Full DB suite PG16: 286/288 — 2 failures are wall-clock timing
  bounds under load (greenhouse 1500 ingest 66.6 s vs 60 s bound
  at load ~7.6; ratelimit timing test passes isolated). PG17
  affected suites 35/35. Migration 0028 down/re-up PASS both
  majors. Offline: 1,414 passed; 1 pre-existing failure
  (test_deployment_entrypoint_rejects_local_opt_in, reproduced on
  base lineage, unrelated). Ruff + mypy strict clean.
- Pre-existing gap noted (not OP-A scope): the Greenhouse persist
  path does not invoke dedup assignment for its own jobs (they
  enter the pool for other sources); cross-source behaviour is
  unchanged from baseline.

## Skipped / not measured

Hosted Supabase/Vercel behaviour; real-board match rates and
title distributions (synthetic boards, 5% dup + combinatorial
collisions); multi-company pool selectivity; dedup under
concurrent same-company writers beyond the two-session test;
Phase D staged persistence (gated on numeric approval).
