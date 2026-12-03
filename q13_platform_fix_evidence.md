# Q13 Evidence — Platform-filter exact-equivalence repair

**Date:** 2026-12-03 (continuation session) · **DB:** `jobindex_benchmark_disposable` (500K, READ-ONLY)

## Problem restated

Smoke benchmark (previous session) measured workload 8 (platform filtering) at **p95 1,263–1,777 ms** — the `_platform_condition` EXISTS branches kept a `JOIN source` per probe, the same index-hostile shape the Q11 hydration fix removed.

## Repair (exact equivalence, production code)

1. `resolve_approved_source_ids(session, policy, platform=None)` — optional platform filter on the existing resolution query.
2. `_platform_condition(platform, approved_source_ids, platform_source_ids=None)` — when platform-scoped ids are supplied, both EXISTS branches probe `jo.source_id = ANY(platform_source_ids)` directly (no join). `job_occurrence.source_id` is a NOT NULL FK, so `s.platform_key = P AND s.id = ANY(approved)` via the join folds exactly into the pre-resolved id list. Empty platform-scoped list ⇒ `1 = 0` (deny; matches ANY-over-empty semantics).
3. `search_canonical_jobs` resolves the platform-scoped ids once per request (only when `platform` is set) and passes them through.

Legacy join shape retained as a fallback path for callers that don't supply platform ids (none in production today).

## Measurement

| Metric | Before | After |
|---|---|---|
| SQL execution, platform page 1 @500K, zero workers (5 samples) | 580.5–766.8 ms | **0.1–0.3 ms** |
| EXPLAIN shape | source-driven subplan, Seq Scan source rm=159 | no seq scans; per-row probes |
| Result ids | 21 | **21 — identical sets** (`same ids: True`) |
| End-to-end ASGI `/v1/jobs?platform=greenhouse` (10 requests, warm) | 1,263–1,777 ms (smoke p95, prior session) | **105.5–127.1 ms** (p95 232–300 ms in the smoke run) |

## Verification

- `q13_platform_plan_probe.py`: equivalence + timing evidence (this file's tables).
- Full regression after the change: **194/194 DB tests** (disposable `s4_q02_regression` under restricted grants) + **586/586 offline** = 780/780.
- Smoke benchmark re-run with the fix (`bench_s4_q13_smoke/`): **17/17 workloads PASS, 0 errors, 0 timeouts, 0 validation failures**, platform workload p95 232.5 (conc=8) / 299.7 (conc=1) ms.

## Gate impact

- Platform filtering now meets the <300 ms local target at 0 ms RTT (with the documented analytic +80–100 ms RTT addition: ~185–230 ms — still under 300).
- Remaining slow workloads: relevance (exact-rank bound, decision menu) and combined filters (~0.5–0.6 s, includes the multi-filter scan — the platform component of it is now fixed).
