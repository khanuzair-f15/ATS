# Measurement Methodology — S4-D Search Performance

## Protocol (per section 5 of the S4-D spec)

For every workload and each concurrency level (1 and 8):

1. **20 warm-up requests** are executed and discarded (JIT, connection pooling,
   cursor warm-up).
2. **100+ measured requests** follow.
3. **p50, p95, p99** latency recorded (ms).
4. **min, max, mean** latency recorded (ms).
5. **Throughput** (req/s), **error count**, **timeout count** recorded.
6. **HTTP status and response correctness** validated per workload (see
   `WORKLOADS.md`).
7. **Request limit, filter parameters, and cursor depth** documented per run.

## Latency definitions

| Layer | What is measured |
|-------|------------------|
| End-to-end HTTP | Client-side `perf_counter` around each real `httpx` request to the local uvicorn server. Includes connection acquisition, TLS (none locally), serialization, server processing, and response body read. |
| Database execution | Not separately instrumented in the HTTP benchmark; captured via `EXPLAIN (ANALYZE, BUFFERS)` in the query-analysis step (see Query Plan Findings). |
| Search repository | Application-layer repository call within a single HTTP request; included in end-to-end HTTP latency. |
| Warm vs cold | Warm = steady-state after 20 warm-up requests. Cold startup = time for the first request after process start (reported separately). |

## Rate-limit configuration

The development app factory uses an in-memory rate limiter (`InMemoryRateLimiter`,
limit=60 per 60s window, keyed by client host `search:127.0.0.1`). Because the
benchmark server runs in a separate uvicorn process, resetting a limiter object
inside the HTTP client process does **not** affect the server. To preserve
measurement integrity:

- `scripts/benchmark/benchmark_app.py` installs an explicitly configured
  benchmark-only in-memory limiter whose capacity is set by
  `JOBINDEX_SEARCH_RATE_LIMIT` (default 100,000 requests/minute), sufficient for
  the full measurement protocol (17 workloads x concurrency 1 and 8 x warm-up +
  measured requests). This is benchmark-only; the production fail-closed boundary
  in `jobindex.api.rate_limit.get_rate_limiter` is **not** disabled.
- `scripts/benchmark/run_benchmark.py` resets the limiter in the **server**
  process via the benchmark-only `POST /__benchmark/reset-rate-limiter`
  endpoint before each warm-up and measurement phase.

- The shared serverless rate limiter remains **unimplemented** (production
  deployments fail closed until a shared backend is approved).
- Rate-limit configuration is documented so results are interpretable.

## Concurrency model

- Concurrency 1: sequential requests.
- Concurrency 8: up to 8 requests in flight via `asyncio.Semaphore(8)`.

## Acceptance criteria (section 8 of the S4-D spec)

| Criterion | Threshold |
|-----------|-----------|
| Exactly 500,000 synthetic job records | Verified by generator |
| All required workloads executed | 17 workloads x 2 concurrency levels |
| Warm-up + measured counts | 20 warm-up + 100 measured per workload/concurrency |
| Primary search p95 below 300 ms | At concurrency 1 AND 8 |
| Zero unexpected errors and timeouts | error_count == 0, timeout_count == 0 |
| Correct results and cursor continuation | Per workload validation |
| No unauthorized source publication | Deny-by-default policy; only benchmark source approved |
| No restricted-column access | `search_reader` role, column-restricted grants |
| No persistent benchmark fixture leakage | Disposable database dropped after CI |
| Existing regression tests preserved | 518 offline + 168 DB tests |

Non-search endpoint timings (`/healthz`, `/readyz`) are reported separately.

## Query analysis

Representative `EXPLAIN (ANALYZE, BUFFERS)` results are captured for each
workload, inspecting: sequential scans, index usage, join strategy, candidate
selection, sorting cost, URL-aware pagination overhead, cluster attribution,
relevance ranking cost, broad vs selective filtering, connection/transaction
overhead. `ANALYZE` is run after dataset generation. Database size, table
sizes, index sizes, and runner resources are recorded.

## Results

Actual measurements are **pending CI execution** (no local PostgreSQL or Docker
on this Windows development machine). See `.github/workflows/s4-search-benchmark.yml`
for the CI execution path. Results will be published as `benchmark-results.json`
and `benchmark-results.csv` workflow artifacts.

## Dated change history

- 2026-11-28: Initial measurement methodology for S4-D.
- 2026-11-28 (S4-D.1): Corrected rate-limit configuration to document the
  server-side benchmark-only limiter and `/__benchmark/reset-rate-limiter`
  endpoint (the client-process reset did not affect the separate uvicorn server
  process and was a measurement-integrity defect).
