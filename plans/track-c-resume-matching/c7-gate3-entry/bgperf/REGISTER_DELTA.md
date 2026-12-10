# Register / checkpoint delta — VA background-perf + Gate 3b M24 (2026-12-09)

Patch-ready for the shared cross-track dependency register
(single-writer via coordinator) and checkpoint §18. Evidence:
`c7-gate3-entry/bgperf/` (`f29b1fa`), `c7-gate3-entry/m24-3b/`
(`d492a80`), `c7-gate3-entry/bgperf/app/` (`aa4a2ea`). Labels:
disposable PG16.16 + PG17.12 measured; hosted not measured;
integrated (Step 6 / Gate 5) verification retained. No new DEP-C
ID assigned here.

## DEP-C-32 row — addendum (reserve ceiling at large pools)

> **DEP-C-32 addendum (C bgperf, 2026-12-09):** VA recompute fits
> inside R and the 15 s budget at all measured scenarios (segment
> p95 ≤2.78 s PG16 contention-inflated). The **12 s reserve
> ceiling is exceeded by the formula itself at N≥5,000 pools**
> (R = 13.5–36.2 s), encoding-independent (OLD identical). This
> is a B-formula property at large N, not a VA regression; C
> registers it for B/coordinator disposition (pool segmentation
> S≤500 already bounds per-invocation N — integrated re-proof at
> Step 6/Gate 5 must confirm segment-level N stays in the PASS
> region). Locally-supported status unchanged; integrated +
> hosted verification retained.

## Gate 3 tracker rows — add

> **VA background-perf risk: BOUNDED (measured).** 2.3–3.6× union
> recompute slowdown verified against B reserve, board
> throughput, concurrency, locking, CPU/WAL, dict-bump
> reprocessing, deferral convergence, cancellation — all PASS vs
> accepted limits except the formula-side 12 s ceiling at
> N≥5,000 (above). +2.2 MB WAL delta closed: not reproduced
> under matched conditions (VA writes less WAL; VA-report figure
> = uncontrolled background WAL). Worker-path remediation
> measured: Python-codec incremental recompute (2.7× segment);
> `job_occurrence(job_id)` index priced 33.59 B/job, **not
> adopted** (would re-breach ≤200 B/job at W1 density) —
> Gate 3c decision if profiling requires.
>
> **Gate 3b M24: 41-ID mapping — PASS 17 / PASS-PRIOR 2 /
> PARTIAL 12 / NOT-RUN 10** (85/85 harness checks PASS both
> engines). Findings F-3B-1…6 are Gate 3a/3c duties: stale-mark
> trigger + provenance-epoch bump (F-3B-1/5, high),
> dict-currency predicate (F-3B-2), worker/reader roles
> (F-3B-3), ordered-lock + CAS worker contract (F-3B-4),
> occurrence generation candidate (F-3B-6). Integrated re-proof
> of PARTIAL/NOT-RUN IDs at Gate 3c/5.
>
> **App-side (local):** cold load+verify→first lookup median
> 3.79 s raw / 5.07 s gz (contention band); bundle 1.544 MiB gz9
> confirmed; picker linear p95 123–178 ms (typeahead risk,
> typo-blind), trigram prototype p95 82–84 ms prefix/substring
> (+98 MB, 3.9 s build) — no target frozen, no adoption. Vercel
> cold start not measured (V6).

## DEP-C-32 addendum — closure note (B §39.48, 2026-12-09)

> **CLOSED by B disposition §39.48 (2026-12-09):** the reserve is
> applied via adaptive `choose_segment_size` (S≈230–250 @N=10,000;
> all segments inside the reserve, B20/B25). Fixed S=500 at
> N≥5,000 is outside the approved operating point — the formula
> exceedance above is expected outside that point, not a reserve
> failure. C's Gate 3c worker contract adopts `choose_segment_size`
> (B publishes it in the Gate 5 contract); DEP-C-32 is locally
> supported under adaptive sizing. Segment re-proof at Step 6 /
> Gate 5 retained; integrated + hosted verification retained.
> `job_occurrence(job_id)` index cost (33.59 B/job) goes through
> the Track E budget process if Gate 3c profiling requires it.
> The addendum text above is retained as the historical record.
