# Resource Scorecard — S4 batch (measured 2026-12-03)

Denominators stated per row. "500K" = jobindex_benchmark_disposable (500,242 physical jobs, 800,290 occurrences, 280,163 open canonical, 223,550 dynamically eligible). All latency at explicit planner settings; workers launched verified per sample.

## Search-path resources (post-Q04, zero parallel workers, default planner)

| Metric | newest_p1 | deep_keyset@100K | relevance_p1 |
|---|---|---|---|
| SQL execution (5-sample range) | 0.076–0.687 ms | 0.113–0.669 ms | 2,363–2,400 ms |
| Before this batch | 413.9–422.4 ms | 980.4–1,040.5 ms | 2,354.9–2,405.4 ms |
| Shared hit blocks | <100 | <100 | ~1.0M |
| Shared read blocks | ~0 (warm) | ~0 (warm) | ~100K |
| Temp written blocks | 0 | 0 | 0 |
| Workers launched | 0 | 0 | 0 |
| SQL statements per /v1/jobs request | ~4–5 (incl. transaction init, source resolution, candidates, hydration) | same | same |
| Protocol RTT count at 20 ms | NOT MEASURED (instrumentation absent) | NOT MEASURED | NOT MEASURED |
| Analytic 20 ms RTT addition | +80–100 ms | +80–100 ms | +80–100 ms |

## API end-to-end (local, 0 ms RTT) — 17-workload benchmark

Results in `bench_s4_q11_final/` (JSON/CSV): per-workload p50/p95/p99/min/max, throughput, errors, validation failures at concurrency 1 and 8, 20 warmup + 100 measured per workload. Filled by the runner; conditions: loopback, no RTT injection, warm process.

## Storage (measured; MB=decimal, MiB=binary)

| Metric | Value |
|---|---|
| Total size @500K jobs | 1,831.9 MiB (1,920.9 MB) |
| Cross-check @505K (steady_state) | 1,809.9 MiB |
| Bytes per physical job (whole-DB denominator) | 3,840 B |
| Bytes per occurrence (reference denominator) | 2,400 B |
| job heap / indexes | 692.2 / 481.8 MiB |
| job_occurrence heap / indexes | 350.4 / 288.2 MiB |
| 400 MiB capacity @ current representation | ~105–110K jobs (20% headroom: ~87K; 30%: ~76K) |
| Historical 941 MiB compaction claim | UNVERIFIABLE (database no longer exists) |
| 500K in 400 MiB | NOT ACHIEVED (needs ~4.6x reduction) |

## CPU / RAM / I/O

| Metric | Status |
|---|---|
| Backend CPU per search | NOT MEASURED (no process instrumentation this batch) |
| Backend peak RSS | NOT MEASURED |
| DB buffers/temp/WAL | from EXPLAIN BUFFERS (temp 0 on all post-optimization plans); WAL NOT MEASURED (read-only) |
| Refresh cycle resources | NOT RUN at full scale (labelled in q07_evidence.md) |

## Necessary vs avoidable writes (per unchanged-posting refresh cycle)

| Write | Status |
|---|---|
| occurrence.last_seen_at UPDATE | necessary (freshness semantics, spec-required) |
| job.last_checked_at UPDATE | necessary (freshness) |
| content-field UPDATEs | suppressed by value-compare (verified code path) |
| liveness trigger recomputation | scoped to affected jobs (test_liveness_only_scans_affected_jobs passing) |

## Locks and throughput

- Lock evidence: concurrent-claim and liveness write-skew tests passing (READ COMMITTED + REPEATABLE READ).
- Throughput: from benchmark JSON (concurrency 1 and 8).
- Lock waits at scale: NOT MEASURED.

## Explicit unmet targets

1. relevance p95 <300 ms at zero workers: **UNMET** (~2,370 ms; exact-ranking bound; menu pending decision).
2. 500K within 400 MiB: **UNMET** (~105–110K capacity).
3. 20 ms simulated RTT acceptance: **NOT MEASURED** (no injection harness; analytic estimate documented).

## Q26 addendum (2026-12-04)

125K measured: database 435.56 MiB (job 277.65, job_occurrence 147.09); job indexes (146.00 MiB) exceed job heap (131.58 MiB). Marginal cost ~3,260 B/job (two-point model); ~114K jobs ESTIMATED within 400 MiB. Lifecycle probe: HOT update churn negligible (+49 KB/10K), +377 B/new occurrence; long-term bloat NOT MEASURED. Warm relevance statement 2.08 s in VM, of which JIT 1.64 s (diagnostic jit=off: 0.37 s) — production JIT/prepared-statement choice pending approval.

## Q27 addendum (2026-12-04)

125K storage decomposition (measured): database 456,719,383 B =
435.56 MiB as-generated (FAIL vs 400 MiB); `job` 291,135,488 B
(heap 137,969,664, indexes 153,092,096), `job_occurrence`
154,230,784 B (heap 74,563,584, indexes 79,609,856), TOAST 0 B.
500K: 1,601.33 MiB. As-generated sizes are bulk-load sizes:
REINDEX of 16 large indexes → 345.63 MiB (−89.93 MiB); VACUUM
alone −0.15 MiB; VACUUM FULL job heap 137,969,664 → 61,202,432 B.
Safe index drops (measured no regression with application-shaped
SQL; controls detect 8–87× regressions) → 322.24 MiB; + partial
company B-tree → 326.40 MiB; compacted floor 238.12 MiB. Churn:
60,000 updates → 291.22 MiB at fillfactor 80; indexed-text
updates never HOT (0/10,000); non-indexed 69–73% HOT at
fillfactor 80; WAL 17.1 MB (non-indexed) vs 23.9–27.0 MB
(indexed-text) per 10,000 updates. Capacity ESTIMATED
(synthetic-row basis, 15% operational headroom): ~145–165K jobs
maintained in-tier; 500K compacted ≈885 MiB (larger tier
regardless). Production rows will exceed synthetic per-row bytes;
hosted measurement required. Resources during conc8 matrix:
sampler max 9 active backends, load1 max 4.51 on ~1.5 shared
cores, waits overwhelmingly CPU, min available memory 203 MB —
conc8 latency is CPU queueing, not lock/IO waits. Unmet targets
unchanged: relevance p95 <300 ms UNMET in VM (hosted NOT
MEASURED); 500K within 400 MiB UNMET.
