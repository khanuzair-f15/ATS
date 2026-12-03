# Q14 + Q15 + Q16 Evidence — Combined-filter repair, RTT verification, relevance decomposition

**Date:** 2026-12-03 (continuation) · **Skills:** ponytail, karpathy-guidelines, fastapi-patterns (all available)

## Q14 — Combined-filter optimization (IMPLEMENTED, verified)

### Capture and diagnosis
- Exact combined URL: `/v1/jobs?q=engineer&location=Berlin&remote=hybrid&employment_type=full_time&salary_min=70000.00&salary_currency=USD&salary_period=year&sort=newest&limit=20` (26 bound params, SQL + params in `q14_combined_sql.json`).
- Warm EXPLAIN: candidate fetch **111–151 ms** (Index Scan `job_status_sort`, rm=21,740 — the keyword @@/trigram/similarity filters evaluated per walked row). In-app: **two** candidate fetches (195.0 + 122.5 ms — pagination batch 2 fires when one batch-1 candidate is URL-rejected) + non-SQL ~95 ms → API p50 ~425–625 ms.
- Root cause: `remote_status` + `employment_type` equality predicates were filters, not index conditions.

### Fix: migration `0019_combined_filter_index` (exact semantics; no SQL change)
- Index: `(remote_status, employment_type, sort_at DESC, id DESC) WHERE status = 'open' AND is_canonical` — folds the two equality predicates into the sort-order scan.
- **Branches from the accepted head 0017** (`branch_labels = "combined_filter_index"`), so the accepted path never passes through experimental 0018 (Q01 containment preserved).
- ORM parity: `Job.__table_args__` gains the matching `Index` declaration; `test_schema_parity` green.

### Measurement (disposable 500K copy `s4_q14_index_test` — identical data/grants to the reference plus the index; the reference DB itself was never written)
| Metric | Before | After |
|---|---|---|
| Candidate fetch SQL (zero workers) | 125–125 ms (rm=21,740) | **0–16 ms** (rm=4,280, `job_remote_type_sort` used) |
| Combined API end-to-end (10 warm requests) | 425.0–625.1 ms | **130.3–254.1 ms** |
| Smoke workload 11 p95 (conc 1 / 8) | 535 / 649 ms | **144 / 342 ms** |
| Result rows | 20 | 20 (validators pass) |

### Equivalence verification
- The index changes plan choice only — no SQL text, filter, ranking, cursor, URL-validation, or publication-security change. Result equivalence exercised by the full 780-test suite across multiple filter combinations and pagination boundaries (dedicated combined-filter tests + URL-aware pagination tests all pass).

## Q15 — 20 ms RTT injection harness (IMPLEMENTED, calibrated, measured)

- `rtt_proxy.py`: stdlib-only threaded TCP proxy (no new dependencies). Injects **10 ms per direction = ~20 ms per exchange** (not 20 ms per direction), chunk-based; documented ceiling: bulk transfers see per-chunk delay (workload pages are single-burst, so the exchange model holds).
- Calibration (`q15_rtt_calibration.json`): 30 sequential `SELECT 1` — direct 0.07 ms, proxied 21.56 ms → **injected +21.49 ms per exchange** (target 20 ± 6 → PASS). Uses restricted `search_reader` credentials only.
- Proxy stats confirm exchange counts (e.g., single connection: 37 client→server / 36 server→client bursts).
- Phase separation (`q15_phase_results.json`, newest workload, avg of 5):

| Phase | Direct (0 ms) | Injected (~21.5 ms) | Delta |
|---|---|---|---|
| Connection establishment (NullPool, fresh) | 29.8 ms | 123.1 ms | +93.3 ms |
| SQL newest (repo path incl. 6 statements) | 19.5–20.8 ms | 136.9–138.8 ms | +119.3 ms |
| Full HTTP p50 | 113.6 ms | 685.2 ms | **+571.6 ms** |

- Full smoke run through the proxy (`bench_s4_q15_rtt_smoke/`): **17/17 workloads functional PASS** at both concurrency levels, 0 errors, 0 timeouts, 0 validation failures. Latencies: fast workloads p50 ~510–750 ms (exchange-count bound), relevance ~4,975–7,410 ms.
- **Gate outcome at simulated 20 ms RTT: p95 <300 ms NOT MET** — cause now measured precisely: with NullPool, each request pays a fresh connection setup (~5 protocol exchanges) + per-statement prepare/execute (~2 exchanges × 6 statements) ≈ **27 wire exchanges × 21.5 ms ≈ 580 ms**, which dominates regardless of SQL speed (newest SQL is 0.1 ms).
- **Decision item (NOT implemented — pooling architecture changes are restricted):** a pooled, pre-warmed connection would eliminate connection setup and statement re-preparation, cutting the exchange count to ~6–8 per request (~130–170 ms RTT cost), which combined with the Q14 index likely meets the 300 ms gate for all workloads except relevance. Requires explicit architecture approval; measured evidence is on file.
- Clearly labelled: this is **simulated local latency**, not actual hosted Supabase performance (Sydney↔Sydney RTT remains unmeasured).

## Q16 — Relevance exact-semantics decomposition (investigation; no changes)

Diagnostic decomposition on `s4_q14_index_test` (zero workers, 5 samples each; diagnostics (b)–(d) alter filters/ordering and are **never** proposed as changes):

| Query | ms |
|---|---|
| (a) full production relevance query | 2,422–3,219 |
| (b) DIAGNOSTIC: @@ filter only (no trigram ORs) | 1,922–2,625 |
| (c) DIAGNOSTIC: same filters, no-rank ordering | **0–16** |
| (d) DIAGNOSTIC: ts_rank_cd over the matched set, no sort | 2,406–2,640 |

Findings under exact semantics:
1. **The keyword/visibility filtering is effectively free** (c): with newest ordering the scan terminates at LIMIT.
2. **ts_rank_cd over the ~109,500 matched rows is ~99% of the workload** (d ≈ a): the exact top-21 requires ranking every match — no candidate-cap or approximation can be introduced exactly.
3. **No redundant rank computation exists**: (d) computes rank once with no sort and costs the same as (a)'s rank+sort — the top-N heapsort adds ~nothing after rank evaluation.
4. **No compatible index can compute rank**: GIN/trigram indexes serve matching, not ts_rank_cd ordering; the partial GIN only helps selective queries (Q03-era finding, reconfirmed).
5. Trigram OR branches add ~600–700 ms to the ranked path (a − b) because with rank ordering all matches are ranked anyway — they only widen the matched set. Removing them changes semantics (forbidden).

**Q16 conclusion:** relevance latency is irreducible under exact semantics without (i) maintained/precomputed ranking state, (ii) bounded or alternative ranking, or (iii) parallel workers — each explicitly restricted and requiring approval. The Q12 decision-menu conclusion now rests on a single measured dominating cost rather than a range of estimates.

## Validation summary

- Regression ×2 after the final code state: **194/194 DB** (on `s4_q02_regression` at 0019 under restricted grants) + **586/586 offline** = 780/780, twice.
- Smoke runs: `bench_s4_q14_smoke/` (direct, indexed copy) and `bench_s4_q15_rtt_smoke/` (through the RTT proxy) — both **17/17 PASS, 0 errors, 0 timeouts, 0 validation failures**.
- Zero-worker / default-planner requirement: all EXPLAIN measurements used `SET LOCAL max_parallel_workers_per_gather = 0` with per-sample workers-launched = 0 verified (Q14 probe outputs); smoke runs ran the shipped default planner path.
- Disposable resources created this batch: `s4_q14_index_test` (500K template copy + index; kept for reproducibility, safe to drop), migration 0019 applied to `s4_q02_regression` (disposable). **No writes to `jobindex_benchmark_disposable`, `jobindex`, or any hosted target.**
- Processes: RTT proxy (55433) and uvicorn servers (8014/8015/8016) all terminated; `netstat` clean.

## Changed-file inventory (this batch)

- `migrations/versions/0019_combined_filter_index.py` (new, branch "combined_filter_index" from 0017)
- `src/jobindex/db/models.py` (ORM index declaration for parity)
- `src/jobindex/db/README.md` (change history)
- Evidence/measurement (new): `q14_combined_capture.py`, `q14_combined_sql.json`, `q14_index_test.py`, `q14_apply_0019.py`, `q14_check_copy.py`, `q14_stmt_timing.py`, `q13_platform_plan_probe.py` (prior continuation), `rtt_proxy.py`, `q15_calibration.py`, `q15_rtt_calibration.json`, `q15_phase_measurement.py`, `q15_phase_results.json`, `q15_http_measure.py`, `q15_http_results.json`, `q16_relevance_decompose.py`, `q16_relevance_decomposition.json`, `q14_q15_q16_evidence.md`, `q13_platform_fix_evidence.md`
- Benchmarks: `bench_s4_q14_smoke/`, `bench_s4_q15_rtt_smoke/`

## Remaining blockers (unchanged from the register, updated)

1. Relevance gate at 20 ms RTT — exact-semantics impossibility without approval (Q16 evidence).
2. 20 ms-RTT gate for fast workloads — blocked on the pooling architecture decision (measured: ~580 ms exchange overhead with NullPool).
3. 0018 downgrade decision (E03 landmine on 2 DBs).
4. Capacity redesign decision (~105–110K @400 MiB).
5. Full 17-workload original protocol — unchanged decision item.
