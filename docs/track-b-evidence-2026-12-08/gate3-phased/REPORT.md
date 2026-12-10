# Phase D — Durable Staged Persistence: Verification Report

**Prompt:** JI-PROMPT-2026-12-08-01, Phase D approved by Uzair
2026-12-09 00:43 IST with amendments §1–§7. **Environment:**
disposable PostgreSQL 16.16 + 17.12, local VM; hosted NOT measured.
**Benchmark method:** each segment runs in a fresh subprocess
(actual independent invocation; index construction charged per
invocation, no in-process amortization). Segment durations are
in-process persist times; subprocess startup is excluded from
`duration_s` and included in wall totals.

## Reserve-model validation verdict

**The corrected provisional reserve is VALIDATED for non-duplicate
pools and INVALIDATED for duplicate-dense pools; a re-derived
pairs term fixes it (reported for approval, not silently adopted
as a policy change — coefficients below).**

- Base model R = 1.25 × (1.0 + 0.0045·S + 0.00047·N +
  T·(0.005 + 0.0000006·N)): across 201 segments median
  measured/reserve = 0.18 (conservative), but 12 segments exceeded
  the reserve, all in the duplicates-10,000 scenario; worst
  measured 17.23 s > 15 s task budget (ratio 1.48).
- A duplicate-density multiplier (1 + 1.6·density) improved but
  did not fix it: worst mid-run segment 24.12 s. Scoring cost
  scales with matched candidate pairs (≈ N / distinct titles),
  not with density alone.
- **Re-derived reserve (B20):**
  R = 1.25 × (1.0 + 0.0045·S + 0.00047·N +
  T·(0.005 + 0.0000006·N + 0.001·pairs)), pairs = N /
  distinct_titles over pool ∪ staged titles (fitted worst-case
  excess ≈10.9 s over ≈12,640 pairs → 0.00086/pair, rounded up
  to 0.001). Density measured over persisted pool ∪ staged
  titles (early segments otherwise underestimate).
- **Re-validation:** duplicates 5,000: max segment 4.89 s;
  duplicates 10,000: 458 segments, median 1.77 s, p95 3.95 s,
  max 8.12 s — all within the 12 s ceiling and 15 s budget.
  Normal pools unchanged (pairs ≈ 1).
- Subsequent-operations allowance: finalization is inside the
  last segment transaction; measured final segments ≤ 8.12 s
  total, so the provisional 3.0 s subsequent reserve remains
  supported locally (fetch/validation measured separately in
  staging: 500-posting pages stage in < 1 s locally). Hosted
  re-measurement required before activation.

## Per-scenario results (PG16 unless noted; all finalized)

| Scenario | Size | Segments | Median s | p95 s | Max s | Peak RSS MB |
|---|---|---|---|---|---|---|
| initial | 140 | 1 | 1.46 | 1.46 | 1.46 | 77 |
| initial | 1,500 | 3 | 5.39 | 5.39 | 6.10 | 90 |
| initial | 5,000 | 11 | 3.55 | 5.00 | 6.13 | 110 |
| initial | 10,000 | 42 | 1.71 | 2.87 | 4.46 | 141 |
| identical-refresh | 1,500 | 3 | 0.73 | 0.73 | 0.85 | 93 |
| identical-refresh | 10,000 | 20 | 0.81 | 1.30 | 1.68 | 143 |
| high-churn (⅓ changed) | 1,500 | 3 | 1.13 | 1.13 | 1.38 | 93 |
| high-churn | 10,000 | 25 | 2.05 | 2.49 | 4.25 | 141 |
| duplicates (re-derived reserve) | 5,000 | 73 | 1.90 | 2.76 | 4.89 | 108 |
| duplicates (re-derived reserve) | 10,000 | 458 | 1.77 | 3.95 | 8.12 | 139 |
| large payloads (~11 KB desc) | 1,500 | 3 | 2.54 | 2.54 | 3.02 | 95 |
| large payloads | 5,000 | 11 | 3.08 | 3.53 | 4.51 | 113 |
| multi-source pool (N=15,000) | 10,000 | 33 | 0.57 | 1.14 | 1.65 | 141 |
| initial (PG17) | 1,500 | 3 | 2.85 | 2.85 | 3.88 | 90 |

Adaptive sizing verified: at N=10,000 normal pools chose
S≈230–250; duplicate-dense pools chose S≈22–26 under the pairs
term; multi-source sizing used N=15,000 (cross-source pool), not
board size 10,000. Identical refreshes (T≈0) take larger
segments (20 segments @10,000).

**Memory scope (defined):** `peak_rss_mb` is total process peak
RSS (`resource.getrusage`), including interpreter/imports
baseline ≈77 MB (140-board run). Segment-attributable memory ≈
peak − baseline: ≤ 64 MB at N=10,000 (141 − 77 = 64 MB), within
the 64 MB/segment target at the boundary; the index component
(2.1 KB/job × 10,000 ≈ 21 MB) plus segment payloads dominate.
Hosted memory behaviour not measured.

## Failure-mode verification

- **Termination boundaries (new test):** SIGKILL of a segment
  subprocess mid-persist leaves checkpoint count == persisted
  rows == jobs (atomic segment+checkpoint); continuation
  converges to exactly 40 jobs, no duplicates. PASS.
- **Interruption/continuation/fencing:** tight-deadline first
  segment, wrong-token fenced, superseded generation fenced,
  resume to finalized with exact job count. PASS (B19).
- **Incomplete generation never closes:** partial listing +
  expired deadline → nothing staled/closed. PASS.
- **Storage admission (Gate C seam):** deny → new postings stay
  staged, 0 jobs; allow → finalized. Updates persist under
  denial. PASS.
- **Closure proof:** closures evaluated only when
  pagination_complete ∧ pending=0 ∧ seen+rejected=total_expected
  (when known); tombstone seam consulted before absence
  counting. PASS (unit + end-to-end).
- **Concurrent cluster unions:** duplicates + multi-source
  scenarios exercise cross-segment/cross-source unions at scale;
  final states finalized with exact job counts. PASS locally.
- Migration 0030 up/down/re-up: PASS PG16 + PG17.
- Tests: staged 7/7 PG16, 6/6 PG17 (termination test PG16);
  dedup-OPA + enrichment PG17 27/28 with reserve-arithmetic test
  updated for the pairs term → staged 6/6 PG17 after fix.
  B19 combined 59/59 PG16.
- **Timing re-runs (§5):** greenhouse scale wall-clock + ratelimit
  fairness PASS under controlled load (loadavg 1.99–4.22);
  classified as load-timing flakes, original failures preserved
  in B15 record.

## PERF-2026-12-08-04 disposition

**Root cause confirmed and FIXED (B-owned, B19):**
`persist_greenhouse_posts` never invoked dedup — Greenhouse jobs
persisted with `cluster_id` NULL, invisible to canonical
selection. Fix: collect touched (changed incl. fresh/reopened) +
version-check sets, extend on stale `dedup_version`, call shared
`_assign_dedup` before `observe_listing`. Regression test:
2 identical Greenhouse postings → same cluster, exactly 1
canonical. PASS. Precise scope: dedup invocation is now
equivalent across paths; Greenhouse closure logic remains its
own implementation (not `_evaluate_closures`) — paths are NOT
declared fully equivalent. D/coordinator: Step 6 should verify
Greenhouse closure semantics against the generic path.

## Staging storage vs 400 MiB

Staging peak (pg_total_relation_size of `ingest_staged_posting`
before segments): 0.14 MB @140, 1.07 MB @1,500, 3.44 MB @5,000,
6.84 MB @10,000 (≈700 B/posting incl. indexes). Staged rows are
DELETED at finalization (bounded staging; transient only).
Jobs displaced at peak @10,000: 6.84 MiB / 4,858 B-per-job
≈ 1,477 jobs transiently, 0 retained after finalization.
Generation rows are one per fetch (small). Staging is a
transient peak within the 400 MiB budget, not a retained cost;
Track E reconciles the transient peak at integration.

## Labels

All results: **measured, local disposable PG16/PG17, synthetic
boards**. Hosted: NOT measured. Integrated Step 6 verification:
outstanding. DEP-C-32 / SEC-18 numeric values: reserve ceiling
12.0 s retained; re-derived pairs coefficient 0.001 requires
Uzair approval as a material operating-point change.
