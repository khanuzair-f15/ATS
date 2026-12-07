# tests/benchmarks — Offline S4-D benchmark tests

**Purpose**: Verifies S4-D benchmark logic (workload definitions, correctness
validators, cursor round-trips, and rate-limiter measurement integrity) without a
database or network. These tests run offline and make no socket calls.

**Responsibilities**:
- All 17 workloads have unique names and build valid request parameters
  (tests/benchmarks/test_benchmark_offline.py)
- Relevance sorting requires a non-empty `q` (contract defect guard)
- Combined-filters workload present with a positive filter set
- Zero-results validator demands an empty job list and zero total
- Deep pagination targets the intended depth (50 pages)
- Source-directory pagination is on `/sources` and paginated
- Cursor round-trips preserve sort keys, filters, domain separation, and the
  company matching mode (exact | fuzzy)
- Tampered, expired, malformed, oversized and foreign-domain cursors rejected
- Rate-limiter reset in one process does not affect a separate server process
- Benchmark rate-limit capacity is sufficient for the full protocol
- Job discovery fails closed (returns None) when no server is reachable
- Workload 6 (trigram company fallback): queries a misspelled company value
  (`acme cor`) with no exact eligible match; validator accepts the eligible fuzzy
  match (`acme corp`) and rejects exact matches on the misspelled value and
  unrelated companies

**Architecture**:
```
tests/benchmarks/
├── conftest.py           # (shared with tests/) offline/no_network autouse fixture
└── test_benchmark_offline.py  # pure benchmark-logic unit tests (no DB, no network)
```

**Markers**: None — these are ordinary offline tests included in the
`not db` regression suite.

**Configuration**: None required beyond the `jobindex` package dev dependencies.

**Usage / testing**:
```bash
python -m pytest tests/benchmarks -q
```

**Known limitations**:
- Does not exercise live HTTP or PostgreSQL; actual benchmark latency and
  correctness results are produced by the CI workflow
  (`.github/workflows/s4-search-benchmark.yml`) against PostgreSQL 16.

**Change History**:
- 2026-12-07 (PERF-01/05, JI-PROMPT-2026-12-07-06): `figma_persistence.py` split into a persistence-only pass (detail budget 0; calibrated persist bound) and a full enrichment pass (synthetic detail transport, real 0.5 rps limiter, hard 15s task-budget gate with detail-counter and pacing assertions). Metrics distinguish listing, enrichment/limiter wait, detail HTTP, persistence, commit and total; the real 15s task / 20s dispatch budgets are reported (`transaction_s` remains as an alias of `total_s`).
- 2026-11-28 (S4-D.2): Added `tests/benchmarks/README.md` (folder documentation
  policy). Added offline tests for workload 6 trigram company fallback
  (misspelled query, eligible fuzzy match, exact/unrelated exclusion) and the
  17-workload inventory/correctness checks.
- 2026-11-29 (S4-D.9): Run `python -m pytest -q tests/benchmarks/test_benchmark_offline.py -k benchmark_readiness` to exercise the benchmark ASGI entrypoint. The success and failure cases replace only database connection I/O and assert the selected role, SQL and HTTP response.
- 2026-11-29 (S4-D.11) — The offline generator tests exercise both diagnostic counts using in-memory database doubles. They verify progress boundaries, completed COPY batch counts, phase reporting, post-commit ANALYZE and diagnostic labelling. Run `python -m pytest -q tests/benchmarks/test_benchmark_offline.py`. PostgreSQL phase timings and plans require an explicitly approved disposable workflow dispatch.
- 2026-11-29 (S4-D.12) — Added `test_smoke_benchmark_p95_target` regression test verifying p95 acceptance threshold logic and that all 17 workloads have validators.
- 2026-12-04 (Q27, Q26-R04): Added regression tests for inclusive percentile computation (small samples and edge cases: n=0, n=1, p95 within [min,max]), actual in-flight concurrency recording, raw-sample preservation, and per-row acceptance labelling. The runner previously used exclusive-quantiles extrapolation, which could report p95 above the observed maximum.
