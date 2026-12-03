# Q03 + Q04 Evidence — Actual SQL baseline, bottleneck attribution, targeted exact optimizations

**Date:** 2026-12-03
**Database:** `jobindex_benchmark_disposable` (READ-ONLY audit; 500,242 jobs / 800,290 occurrences / 165 sources; revision 0018 but dynamic predicate used — no experimental objects referenced)
**Planner configuration:** `SET LOCAL max_parallel_workers_per_gather = 0` before planning on every measured statement; default planner otherwise (`enable_nestloop=on`, `work_mem=4MB`, `shared_buffers=128MB` verified per connection)
**Queries:** the exact parameterized SQL compiled from the production ORM path (`search_canonical_jobs` → `_fetch_candidate_batch`), bound params preserved; verified workers launched = 0 in every sample from `EXPLAIN (ANALYZE, BUFFERS, SETTINGS, FORMAT JSON)`.
**Samples:** 5 per workload per configuration; individual times preserved in `q03_baseline_results.json`.

## Q03 baseline (before this run's changes)

| Workload | zero-workers exec ms (5 samples) | default planner (1 sample) |
|---|---|---|
| newest_jobs_p1 | 413.9, 417.8, 422.4, 415.6, 414.0 | 229.7 ms (2 workers) |
| relevance_engineer_p1 | 2405.4, 2354.9, 2389.5, 2384.8, 2372.6 | 2261.3 ms (2 workers) |
| deep_keyset_after_100k | 1040.5, 990.1, 980.4, 982.4, 985.4 | 822.2 ms (2 workers) |

## Bottleneck attribution (raw plans in `q03_zero_worker_plans.json`)

1. **Hashed-subplan visibility materialization (~330–380 ms, one-time, all workloads):** the own-branch `EXISTS (... JOIN source ...)` was materialized as hashed SubPlan 2 — Seq Scan of 539,163 occurrences (277 ms) hashed into 418,424 eligible job_ids — before the outer scan probed it. The cluster branch stayed per-row (loops=0, never executed).
2. **OR-shaped keyset boundary (deep keyset):** `(sort_at < X OR (sort_at = X AND id < Y))` rendered as a Filter, forcing the index scan to walk from the very newest and reject ~125,077 pre-boundary rows per page.
3. **Relevance scan+rank (fundamental):** Index Scan over `job_open_liveness` (280K candidates) with filter `(@@ OR trigram OR trigram)` keeping 109,500 rows (170,663 removed), then ts_rank_cd per matching row + top-N heapsort (~65 ms). Rank evaluation over 109K rows dominates; visibility is only ~400 ms of the ~2,370 ms total.

## Q04 changes (both exact-equivalence, measured)

### Change 1 — FK-exact visibility probe shape (`search.py::visibility_where`)

The `JOIN source` inside the occurrence EXISTS branches is redundant: `job_occurrence.source_id` is a NOT NULL FK to `source.id`, so `s.id = ANY(ids) AND jo.source_id = s.id` ⇔ `jo.source_id = ANY(ids)` — the join adds and removes no rows (verified: identical result id sets on the benchmark DB).

Because the two shapes trade off by probe count (planner hashes the join shape; per-row probes otherwise), `visibility_where` now exposes `hashable_subplan: bool`:
- **default (probe shape):** newest/keyset/detail/hydration paths — newest page 1 **415 ms → 0.1 ms**; deep keyset also benefits.
- **`hashable_subplan=True` (join shape):** relevance sort only — one ~330 ms hashed materialization amortized over ~280K probes beats ~600 ms of per-row probes (per-row relevance measured at ~2,915 ms vs ~2,370 ms with join: regression avoided by keeping the join shape for relevance only).

### Change 2 — row-comparison keyset boundary (`search.py::_fetch_candidate_batch`)

`(sort_at, id) < (last_sort_at, last_id)` (and the 3-tuple rank form for relevance) is lexicographically identical to the previous OR chains (all columns non-null, all DESC). The tuple form is pushed into `job_status_sort` as an Index Cond (verified in plan: `Index Cond: status = 'open' AND ROW(sort_at, id) < ROW(...)`, `Rows Removed by Filter: 11`) — pre-boundary rows are never scanned.

## Post-optimization (same harness, same settings, 5 samples)

| Workload | before (zero-workers) | after (zero-workers) | after (default planner) |
|---|---|---|---|
| newest_jobs_p1 | 413.9–422.4 ms | **0.076–0.687 ms** | 0.074 ms (0 workers) |
| deep_keyset_after_100k | 980.4–1040.5 ms | **0.113–0.669 ms** | 0.114 ms (0 workers) |
| relevance_engineer_p1 | 2354.9–2405.4 ms | 2363.2–2400.0 ms | 2271.5 ms (2 workers) |

- newest: **-414 ms** (-99.8%)
- deep keyset: **-985 ms** (-99.9%)
- relevance: unchanged (within noise) — no regression

## Q11 follow-up finding — hydration member_map index mismatch (found + fixed 2026-12-03)

End-to-end ASGI profiling of `/v1/jobs` on the 500K DB exposed a second index-mismatch: `get_occurrences_for_jobs`' member_map UNION branch lacked `is_canonical = false`, so the `job_cluster_members` partial index could not serve it — PostgreSQL scanned all 500K job rows per hydration (~370 ms × 2 hydrations = 764 ms of an 880 ms request). The canonical member row is already produced by the first UNION branch, so adding the filter is exactly equivalent (UNION dedup made the unfiltered branch's canonical row redundant). Verified by EXPLAIN: after the fix the member branch uses `job_cluster_members` index scans (21 probes, hydration 0.4–1.4 ms) and the full newest-page ASGI request dropped **880 ms → 132 ms** (194/194 DB tests re-run green).

Note: in-process scripts must be aware that `.env` points `JOBINDEX_SEARCH_DATABASE_URL` at the empty protected `jobindex`; per-request measurements in this batch ran against the benchmark DB via explicit env (uvicorn) or in-script os.environ overrides.

## Correctness verification

- Exact id-set equality measured for both shape switches on representative boundaries (`q04_select1_probe.py`, `q04_tuple_boundary_probe.py`: "same ids: True").
- Full regression after changes: **194/194 DB tests** (on disposable `s4_q02_regression` at 0017 under restricted `search_reader` grants) + **586/586 offline tests** = 780/780.
- URL-policy validation, cursor signing, deny-by-default untouched (same code paths).

## Selectivity / denominators (read-only audit)

| Measure | Value |
|---|---|
| open canonical jobs | 280,163 |
| stored-flag eligible (experimental, unused by accepted path) | 223,550 |
| dynamic-predicate eligible | 223,550 (exact match, zero drift) |
| keyword "engineer" matches (within open canonical approved) | 109,500 |
| live occurrences w/ primary URL | 539,163 (of 800,290 total) |
| approved-source occurrence share | 535,696 / 539,163 = 99.4% |

## Resource ledger (measured, per EXPLAIN ANALYZE BUFFERS)

| Metric | newest_p1 (after) | deep_keyset (after) | relevance (after) |
|---|---|---|---|
| shared hit blocks | small (<100) | small (<100) | ~1.0M |
| shared read blocks | ~0 | ~0 | ~100K |
| temp written | 0 | 0 | 0 |
| workers launched | 0 (verified all samples) | 0 | 0 |
| protocol RTT count | NOT MEASURED (statement-level only) | NOT MEASURED | NOT MEASURED |

## Honest status vs acceptance gates

- newest + deep keyset candidate-fetch: **< 1 ms at zero workers** — meets the SQL-level target.
- relevance: **~2,370 ms** — does NOT meet <300 ms. Attribution: keyword filter + ts_rank_cd over 109K matching rows (~2,000 ms) — not eligibility (≤400 ms). A structural eligibility state (Q05) cannot close this gap; the only measured paths are precomputed ranks / alternative rank / newest fallback — all require human product decisions (Q12 menu). No approximate ranking adopted per RULES.
- API-level p95 (hydration + JSON + 20 ms RTT): measured in Q11 acceptance run.
