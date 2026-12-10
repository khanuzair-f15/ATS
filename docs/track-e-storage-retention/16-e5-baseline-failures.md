# E5 — Baseline Failure Reconciliation (JI-PROMPT-2026-12-08-07)

Date: 2026-12-08. Verdict: **pre-existing proven — zero failures introduced by Track E.** All 36 reported offline failures are an environment artifact reproduced identically at the green S1 baseline; the 2 additional timing failures are load flakes that also fail at baseline.

## Method

- Baseline tree: `dc7ae80` (local commit "Baseline pin alignment: S1 guard 247 (tree-equal to e17b5633)"). The remote pin object `e17b5633…` is not present in this clone (operator push, never fetched); `dc7ae80` differs from E-branch commit `91b4285` (guard aligned to pin blob `3351624a…`) in exactly 2 documentation files, so code/test trees are identical to the pin. Label: **pass** (equivalence by diff, 2 doc files only).
- Current tree: `652bc22` (Phase 2 closeout, preserved @ `33240db2`).
- Separate worktrees `/tmp/e5-baseline`, `/tmp/e5-current`; shared venv with `PYTHONPATH=<tree>/src` (venv editable install points at another checkout — without the override, collection fails with cross-tree imports; that artifact was excluded, not counted).
- Offline selection identical to S1 workflow line 681: `pytest tests/ -m "not db"`.
- Two environments: **raw** (VM default, `NO_PROXY` contains bracketed IPv6 entries `[::1]`, `[fd8b:…::1]`, …) and **sanitized** (`NO_PROXY=no_proxy=localhost,127.0.0.1`).

## Results

| Run | Tree | Env | Result |
|---|---|---|---|
| 1 | baseline `dc7ae80` | raw | **37 failed**, 1,375 passed, 247 deselected (total 1,412 = S1's per-runner offline count exactly) |
| 2 | current `652bc22` | raw | **38 failed**, 1,399 passed, 302 deselected |
| 3 | baseline, 38 failing IDs only | sanitized | 37 passed, **1 failed** (`test_company_fallback_shares_deadline`, timing) |
| 4 | current, 38 failing IDs only | sanitized | 37 passed, **1 failed** (same timing test) |
| 5 | baseline, 2 timing tests ×3 repeats | sanitized | pass, fail (0.881s vs 0.85s), pass — flaky under VM load (load avg 10.76 during runs; parallel track benchmarks active) |

Set comparison (raw): current failures = baseline failures **plus one** (`test_company_fallback_shares_deadline`), which then also fails at baseline in runs 3 and 5. No failure is unique to the E tree under controlled comparison.

## Root causes

### Group A — 36 connector-context tests: environment (NO_PROXY bracket artifact)

Every failure raises the identical chain at `ConnectorContext.__aenter__` (`src/jobindex/connectors/context.py:892`, `httpx.AsyncClient(...)`):

```
httpx/_utils.py:172: URL(pattern)
httpx.InvalidURL: Invalid port: ':1]'
```

httpx parses each `NO_PROXY` entry as a URL pattern; the VM's bracketed IPv6 entries (`[::1]`, `[fd8b:4f84:7d32:99::1]`, …) are misparsed, yielding port `':1]'`. Any test constructing a real `httpx.AsyncClient` fails before test logic runs. S1 CI runners do not carry this `NO_PROXY`, hence green at the same tree. Sanitizing `NO_PROXY` makes all 36 pass at **both** trees (runs 3–4). Track E's diff touches neither `context.py` nor any connector code (0-line diff `dc7ae80..652bc22` for `connectors/context.py`, `search_session.py`, `api/`).

### Group B — 2 search-deadline timing tests: load flakes, present at baseline

- `test_job_detail_bounded_by_deadline`: `assert elapsed < 1.0`, observed 1.044s (baseline raw), 1.279s (current raw); passes sanitized at both trees.
- `test_company_fallback_shares_deadline`: `assert elapsed < 0.85`, observed 0.913s (current raw), 0.881s (baseline, run 5 repeat 2); passes in 2 of 3 baseline repeats.

Both assert wall-clock bounds with <5% margins on a shared VM running parallel track benchmarks (load avg up to 10.76). They fail at the baseline tree itself, so they cannot be E-introduced. E's diff does not touch search-route code. Label: **partial** — flakiness proven at baseline; behaviour on an unloaded runner not measured here (S1 already proves it green at the pin).

## Per-test table (38 IDs)

Classification key: **ENV** = environment artifact (Group A); **FLAKE** = timing flake at baseline (Group B). "Baseline raw" = run 1; "Current raw" = run 2; "Sanitized" = runs 3–4 (both trees identical outcome).

| # | Test ID | Baseline raw | Current raw | Sanitized (both) | Verdict |
|---|---|---|---|---|---|
| 1 | tests/connectors/test_capture_replay.py::TestCaptureReplayRoundTrip::test_capture_redacts_headers_and_body | fail | fail | pass | ENV |
| 2 | tests/connectors/test_capture_replay.py::test_capture_strict_round_trip[False] | fail | fail | pass | ENV |
| 3 | tests/connectors/test_capture_replay.py::test_capture_strict_round_trip[True] | fail | fail | pass | ENV |
| 4 | tests/connectors/test_context.py::TestConnectorContextLifecycle::test_context_manager_initializes_client | fail | fail | pass | ENV |
| 5 | tests/connectors/test_context.py::TestConnectorContextLifecycle::test_client_initialized_with_http2 | fail | fail | pass | ENV |
| 6 | tests/connectors/test_context.py::TestConnectorContextLifecycle::test_context_manager_closes_client | fail | fail | pass | ENV |
| 7 | tests/connectors/test_context.py::TestConnectorContextLifecycle::test_client_reuse_within_context | fail | fail | pass | ENV |
| 8 | tests/connectors/test_context.py::TestConnectorContextLifecycle::test_secret_injected_into_headers | fail | fail | pass | ENV |
| 9 | tests/connectors/test_context.py::TestConnectorContextLifecycle::test_custom_headers_merged | fail | fail | pass | ENV |
| 10 | tests/connectors/test_context.py::TestConnectorContextLifecycle::test_timeout_configuration | fail | fail | pass | ENV |
| 11 | tests/connectors/test_context.py::TestConnectorContextLifecycle::test_rate_limit_config_stored | fail | fail | pass | ENV |
| 12 | tests/connectors/test_context.py::TestConnectorContextLifecycle::test_log_context_created | fail | fail | pass | ENV |
| 13 | tests/connectors/test_context.py::TestConnectorContextLifecycle::test_with_operation_creates_child_context | fail | fail | pass | ENV |
| 14 | tests/connectors/test_context.py::TestConnectorContextRequests::test_get_request_mocked | fail | fail | pass | ENV |
| 15 | tests/connectors/test_context.py::TestConnectorContextRequests::test_post_request_mocked | fail | fail | pass | ENV |
| 16 | tests/connectors/test_context.py::TestConnectorContextRequests::test_request_logs_correlation_id | fail | fail | pass | ENV |
| 17 | tests/connectors/test_context.py::TestConnectorContextErrorHandling::test_request_propagates_exception | fail | fail | pass | ENV |
| 18 | tests/connectors/test_deadline.py::TestContextDeadline::test_deadline_passed_raises_before_request | fail | fail | pass | ENV |
| 19 | tests/connectors/test_deadline.py::TestContextDeadline::test_slow_request_bounded_by_deadline | fail | fail | pass | ENV |
| 20 | tests/connectors/test_deadline.py::TestContextDeadline::test_detail_operation_single_attempt | fail | fail | pass | ENV |
| 21 | tests/connectors/test_deadline.py::TestContextDeadline::test_listing_operation_uses_total_attempts | fail | fail | pass | ENV |
| 22 | tests/connectors/test_deadline.py::TestContextDeadline::test_explicit_max_attempts_overrides_detail_posture | fail | fail | pass | ENV |
| 23 | tests/connectors/test_deadline.py::TestContextDeadline::test_retry_wait_capped_by_deadline | fail | fail | pass | ENV |
| 24 | tests/connectors/test_logging.py::TestStructuredLoggingIntegration::test_logs_contain_correlation_id | fail | fail | pass | ENV |
| 25 | tests/connectors/test_logging.py::TestStructuredLoggingIntegration::test_secret_redacted_in_logs | fail | fail | pass | ENV |
| 26 | tests/connectors/test_ratelimit.py::TestConnectorContextRateLimiting::test_rate_limiter_integrated | fail | fail | pass | ENV |
| 27 | tests/connectors/test_ratelimit.py::TestConnectorContextRateLimiting::test_concurrency_limit_respected | fail | fail | pass | ENV |
| 28 | tests/connectors/test_ratelimit.py::TestConnectorContextRateLimiting::test_jitter_applied | fail | fail | pass | ENV |
| 29 | tests/connectors/test_retry.py::TestConnectorContextRetryIntegration::test_retries_on_timeout_then_succeeds | fail | fail | pass | ENV |
| 30 | tests/connectors/test_retry.py::TestConnectorContextRetryIntegration::test_retries_exhausted_raises_last_exception | fail | fail | pass | ENV |
| 31 | tests/connectors/test_retry.py::TestConnectorContextRetryIntegration::test_no_retry_on_404 | fail | fail | pass | ENV |
| 32 | tests/connectors/test_retry.py::TestConnectorContextRetryIntegration::test_no_retry_on_400 | fail | fail | pass | ENV |
| 33 | tests/connectors/test_retry.py::TestConnectorContextRetryIntegration::test_retry_on_429 | fail | fail | pass | ENV |
| 34 | tests/connectors/test_retry.py::TestRetryAfterIntegration::test_429_with_retry_after_seconds_respected | fail | fail | pass | ENV |
| 35 | tests/connectors/test_retry.py::TestRetryAfterIntegration::test_429_without_retry_after_uses_exponential_backoff | fail | fail | pass | ENV |
| 36 | tests/connectors/test_retry.py::TestRetryAfterIntegration::test_retry_after_exceeds_max_wait_capped | fail | fail | pass | ENV |
| 37 | tests/test_search_routes.py::test_job_detail_bounded_by_deadline | fail (1.044s) | fail (1.279s) | pass | FLAKE |
| 38 | tests/test_search_routes.py::test_company_fallback_shares_deadline | pass (run 1); fail runs 3, 5 (0.881s) | fail (0.913s) | flaky both trees | FLAKE |

## Retention-acceptance impact

**None.** Group A fails inside `httpx.AsyncClient` construction (proxy-pattern parsing) before any retention, admission, ingestion, or search semantics execute; with the artifact removed the same tests pass unchanged at `652bc22`. Group B measures wall-clock deadline behaviour of search routes under VM contention; E's Phase 1–2 diff (`dc7ae80..652bc22`, 22 files) touches no search-route, connector-context, or deadline code. No failure touches retention/admission/search semantics. E's own new offline tests (`test_retention_controller.py`, `test_schema_parity.py`, `test_dsn_guard.py`) pass in run 2 (1,399 passed includes them; offline count grew 1,412 → 1,437).

## Closure-gate recommendation

**Close the Decision-4 "36 offline failures" item as pre-existing proven (environment), with two recorded riders:**

1. All future local offline runs on this VM must sanitize `NO_PROXY` (drop bracketed IPv6 entries) or the same 36 false failures recur; CI is unaffected (S1 green at the pin with the identical tree).
2. The 2 deadline timing tests are load-sensitive flakes (proven at baseline); they remain covered by S1 at integration. No threshold change is recommended from this evidence — margins failed by 3–28% only under parallel-benchmark load; an unloaded-runner measurement was not taken (**not measured**).

No code change is proposed by E5 (read-only assignment; connector code untouched). One optional hardening for the integration owner, not E: a conftest-level `NO_PROXY` sanitization would make local runs match CI, but it changes test infrastructure outside E's scope and needs its own approval.
