# jobindex.connectors — Connector Protocol, SDK, and Shared Infrastructure

**Purpose**: Defines the contract that all platform connectors must implement, plus the shared
execution infrastructure (HTTP client, retries, rate limiting, error classification, logging)
that makes writing 78 connectors maintainable.

**Responsibilities**:
- `Connector` Protocol — Structural contract for fetch + parse
- `Tenant` — Connector input (tenant config, no secrets)
- `RawPosting` — Verbatim job data as posted
- `ListingPage` — Paginated listing results
- `Completeness` — Enum governing absence-based closure eligibility
- `ConnectorContext` — Shared HTTP client with retries, rate limits, logging, secret resolution
- `RateLimiter` — Token-bucket rate limiting with per-host concurrency control
- `classify_error` — Centralized error classification to `ErrorClass` enum
- Structured logging with correlation IDs and secret redaction

## Architecture

```
src/jobindex/connectors/
├── __init__.py         # Exports all public APIs
├── base.py             # Protocol, dataclasses, enums (S1)
├── context.py          # ConnectorContext, RateLimiter, error classification, logging (S2)
├── errors.py           # Error classification (re-exported from context)
└── _template/          # Runnable reference connector (S2+)
    ├── __init__.py
    ├── connector.py
    └── README.md
```

## Dependencies

- `jobindex.db.enums.TransportClass` — Transport classification
- `jobindex.db.enums.ErrorClass` — Error classification
- `httpx` — Async HTTP client
- `tenacity` — Retry policies
- Standard library (dataclasses, enum, typing, asyncio, logging, uuid, urllib)

## Interfaces

### `Completeness` (StrEnum)

| Value | Meaning | Closure Eligible |
|-------|---------|------------------|
| `FULL` | Enumerates all open postings, can prove it | ✅ Yes |
| `WINDOWED` | Sees recent slice (search, page cap, feed) | ❌ No |
| `UNKNOWN` | Cannot say | ❌ No |

### `Tenant` (frozen dataclass)

```python
Tenant(
    tenant_key: str,           # e.g., "acme-corp"
    entry_url: str,            # Human-facing careers URL
    discovery_url: str | None, # Resolved machine endpoint
    config: dict[str, object]  # Non-secret parameters only
)
```

**Secret Rejection**: `config` must not contain `token`, `password`, `secret`, `api_key`, `authorization`. Raises `ValueError` if violated (ADR 0005 §D).

### `RawPosting` (frozen dataclass)

Verbatim job data — normalization happens later, never overwrites these.

```python
RawPosting(
    external_id: str,              # Platform's posting ID
    title: str,                    # As posted
    source_url: str,               # Listing URL
    apply_urls: tuple[str, ...],   # ALL apply targets
    description_html: str = "",    # Raw HTML
    location_raw: str | None,      # As posted
    salary_raw: str | None,        # As posted
    posted_at_raw: str | None,     # As posted
    raw: dict[str, object] = {}    # Extensible passthrough
)
```

### `ListingPage` (frozen dataclass)

```python
ListingPage(
    postings: tuple[RawPosting, ...],
    next_cursor: str | None = None,
    is_last: bool = False
)
```

### `Connector` (Protocol)

Structural contract every `connectors/<platform>.py` must satisfy.

```python
class Connector(Protocol):
    platform_key: str                    # e.g., "greenhouse"
    transport: TransportClass            # api_json | embedded_json | html | headless | board_api
    completeness: Completeness           # FULL | WINDOWED | UNKNOWN

    async def list_page(tenant: Tenant, cursor: str | None = None) -> ListingPage
    async def fetch_detail(tenant: Tenant, posting: RawPosting) -> RawPosting
```

### `ConnectorContext` (S2)

Async context manager providing a shared HTTP client with all cross-cutting concerns handled.

```python
from jobindex.connectors import create_connector_context, ConnectorConfig
from jobindex.connectors.base import Tenant

tenant = Tenant(tenant_key="acme", entry_url="https://acme.example.com/careers")
config = ConnectorConfig(
    platform_key="greenhouse",
    tenant=tenant,
    source_id="src-uuid",
    rate_limit_config=RateLimitConfig(requests_per_second=1.0, max_concurrency=2),
    max_attempts=3,
    timeout_s=20.0,
)

async with create_connector_context(...) as ctx:
    response = await ctx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs")
    # Automatic: retries, rate limiting, logging, error classification
```

**Features**:
- **HTTP Client Lifecycle**: Manages `httpx.AsyncClient` with connection pooling, HTTP/2, timeouts
- **Retry Policy**: total-attempt limits (`max_attempts`, default 3 total attempts), exponential backoff with jitter, retries transient/rate-limited errors only; optional detail operations (operation names ending `.detail`) default to 1 total attempt; retry waits are capped by the remaining task deadline and `DeadlineExceeded` is never retried
- **Task Deadline**: `ConnectorContext.deadline` carries a monotonic absolute deadline shared across the task; limiter waits, retry waits and per-request HTTP timeouts are bounded by the remaining time; a limiter wait that would cross the deadline raises `DeadlineExceeded` without consuming a token
- **Rate Limiter Accounting**: `TokenBucket` uses a debt model (reservations may drive the balance negative; waits sleep outside the lock), so sequential and concurrent callers pace at exactly the configured rate; cancelled waits keep their reservation (conservative), deadline-rejected takes consume nothing. Limiter state is process-local: multiple workers/contexts can exceed a source's aggregate rate (PERF-2026-12-07-06, activation blocker)
- **Rate Limiting**: Token bucket per host, respects `source.rate_limit_rps` and `max_concurrency`, jittered delays
- **Error Classification**: Maps exceptions/HTTP status to `ErrorClass` (transient, permanent, rate_limited, blocked, not_found, parse)
- **Structured Logging**: Correlation IDs, platform/tenant/source context, duration, status, error class
- **Secret Resolution**: Per ADR 0005 — from `JOBINDEX_SECRET_<source_id>` env var or `$JOBINDEX_SECRET_DIR/<source_id>` file
- **Secret Redaction**: Never logs Authorization, Cookie, Set-Cookie, X-Api-Key, or sensitive query parameters

#### Configuration

| Parameter | Source | Default |
|-----------|--------|---------|
| `http_timeout_s` | `Settings.http_timeout_s` | 20.0s |
| `max_concurrency_per_host` | `Settings.max_concurrency_per_host` | 1 |
| `request_jitter_ms` | `Settings.request_jitter_ms` | 250ms |
| `user_agent` | `Settings.user_agent` | Required, identifiable |
| `rate_limit_rps` | `source.rate_limit_rps` | 0.5 |
| `max_concurrency` | `source.max_concurrency` | 1 |

#### Methods

```python
async with ConnectorContext(config) as ctx:
    # GET with automatic retries, rate limiting, logging
    response = await ctx.get(url, operation="list_page")

    # POST with same guarantees
    response = await ctx.post(url, json=data, operation="fetch_detail")

    # Low-level request
    response = await ctx.request("PUT", url, operation="update")

    # Create child log context for nested operations
    op_ctx = ctx.with_operation("fetch_detail", attempt=2)
```

### `RateLimiter` (S2)

Global rate limiter managing per-host token buckets and concurrency semaphores.

```python
from jobindex.connectors import RateLimiter, RateLimitConfig

limiter = RateLimiter()
config = RateLimitConfig(requests_per_second=2.0, max_concurrency=3, burst_allowance=4)

async with limiter.acquire("https://api.example.com/jobs", config):
    # Make request - rate limited and concurrency controlled
    pass
```

### `classify_error` (S2)

Centralized error classification mapping exceptions and HTTP responses to `ErrorClass`.

```python
from jobindex.connectors import classify_error, is_retryable_error
from jobindex.db.enums import ErrorClass
import httpx

# From exception
error_class = classify_error(httpx.TimeoutException("timeout"))
# ErrorClass.TRANSIENT

# From HTTP response
error_class = classify_error(None, response)  # response.status_code = 429
# ErrorClass.RATE_LIMITED

# Check if retryable
if is_retryable_error(error_class):
    # retry logic
    pass
```

**Classification Rules**:

| Condition | ErrorClass | Retryable |
|-----------|------------|-----------|
| HTTP 2xx | NONE | No |
| HTTP 429 | RATE_LIMITED | Yes |
| HTTP 401, 403 | BLOCKED | No |
| HTTP 404, 410 | NOT_FOUND | No |
| HTTP 4xx (other) | PERMANENT | No |
| HTTP 5xx | TRANSIENT | Yes |
| `httpx.TimeoutException` | TRANSIENT | Yes |
| `httpx.NetworkError` | TRANSIENT | Yes |
| `httpx.ProtocolError` | PERMANENT | No |
| JSON decode error | PARSE | No |
| Unknown exception | TRANSIENT | Yes (safe default) |

### `LogContext` (S2)

Structured logging context carried through connector operations.

```python
ctx = LogContext(
    correlation_id="abc123",
    platform_key="greenhouse",
    tenant_key="acme",
    source_id="src-uuid",
    operation="list_page",
    attempt=1,
)
logger.info("Fetching page", extra=ctx.to_dict())
```

### Secret Resolution (ADR 0005)

```python
from jobindex.connectors import resolve_secret, inject_secret_headers

secret = resolve_secret("source-uuid")  # Checks env var then file
headers = inject_secret_headers({}, secret)  # Adds Authorization: Bearer <secret>
```

## Connector Rules

1. **Fetch + parse ONLY** — no database access, no closure decisions, no dedup
2. **Must declare `completeness`** — only `FULL` allows `fetch_run.listing_complete = true`
3. **One connector per platform**, parameterized by `Tenant`
4. **Secrets resolved by `source.id` at runtime** (ADR 0005 §D), never in `Tenant.config`
5. **Use `ConnectorContext`** for all HTTP operations — handles retries, rate limits, logging automatically

## Transport Categories

| TransportClass | Description | Typical Approach |
|----------------|-------------|------------------|
| `api_json` | Documented public JSON API | Direct HTTP + JSON |
| `embedded_json` | JSON in HTML/XHR | HTML parse + JSON extract |
| `html` | Server-rendered HTML | DOM parsing (selectolax/lxml) |
| `headless` | Requires browser | Playwright (last resort) |
| `board_api` | Job-board software API | Shared engine across tenants |

## Adding a Connector (S2+)

1. Create `connectors/<platform_key>.py` implementing `Connector` Protocol
2. Use `ConnectorContext` for all HTTP operations
3. Add fixtures in `tests/fixtures/<platform_key>/`
4. Add test in `tests/connectors/test_<platform_key>.py`
5. Run offline: `pytest tests/connectors/test_<platform_key>.py -q`

## Current Implementation Status

- **S1 complete** — Protocol and base types defined
- **S2 complete** — Shared HTTP client, retry, rate limiting, error classification, structured logging, fixture capture/replay
- **S3 technically validated** — Greenhouse official API, fixture-tested and live-verified for Boulevard (task 5) and Figma (tasks 6, 7) with idempotency; final PR acceptance pending.
- **Phase H S7 C1 tranche implemented (2026-12-07)** — 10 connectors registered with fixture-backed tests (529 offline tests), persisted by the generic ingestion engine; 11 of 78 platforms implemented (Greenhouse verified + S7), 67 registry-only. Do not claim complete project or platform coverage. Hosted activation pending (extraction off; no publication approvals).

### S7 C1 connectors (Phase H, 2026-12-07)

All declare `Completeness.FULL`; closure requires the per-connector proof below plus generic-ingestion reconciliation (`total_expected`) and the mass-closure guard. Live = public-board capture at implementation (2026-12-07), not a hosted run.

| Platform | Module | Mechanism | FULL proof | Tests | Live |
|---|---|---|---|---:|---|
| Ashby | `ashby.py` | `api.ashbyhq.com/posting-api/job-board/{org}` | Unpaginated response; listed count | 56 | Captured (72 postings) |
| Breezy HR | `breezyhr.py` | `{tenant}.breezy.hr/json` + position-page detail | Single array | 49 | Verified (reiss board) |
| Comeet | `comeet.py` | `comeet.co/careers-api/2.0/…/positions` (publisher token) | Single array (per docs) | 35 | **Blocked** — no token; doc-derived fixtures |
| Lever.co | `leverco.py` | `api.lever.co/v0/postings/{site}` | Bare array | 49 | Captured (leverdemo); EU hosts out of scope |
| Manatal | `manatal.py` | `api.manatal.com/open/v3/career-page/{slug}/jobs/` | DRF `count` + next-null | 58 | Live read (count 32) |
| Personio | `personio.py` | `{co}.jobs.personio.com/xml` (`BOARD_API`) | Single XML document | 69 | Captured (3 boards incl. empty) |
| Pinpoint | `pinpoint.py` | `{co}.pinpointhq.com/postings.json` | Single response | 58 | Captured (workwithus) |
| Recruitee | `recruitee.py` | `{co}.recruitee.com/api/offers/` | Single response | 62 | Captured (2 boards); token required from 2027-02-10 |
| SmartRecruiters | `smartrecruiters.py` | `api.smartrecruiters.com/v1/companies/{id}/postings` + detail | `totalFound` reconciliation | 47 | Captured; wrong identifier → 200 empty (verify at onboarding) |
| Workable | `workable.py` | `apply.workable.com/api/v1/widget/accounts/{sub}` | Single response; distinct shortcodes | 46 | Captured (2 accounts); widget shape live-observed |

Per-connector normalization coverage, gaps, and evidence: `integration/evidence/phase-h-2026-12-07/platform_coverage_matrix.csv` (workspace evidence tree) and each module's docstring + `tests/fixtures/<platform>/README.md`.

## Future Requirements (S2 Phase 3+)

- HTML/JSON extraction utilities (`selectolax`, `lxml`, JSONPath)
- Authentication abstraction (OAuth, token refresh, API keys)
- Browser context pooling for Playwright
- Connector registry and auto-registration
- `jobindex.cli coverage` command
See [Greenhouse public job boards](../../../docs/connectors/greenhouse/README.md) for source onboarding, mapping and the opt-in smoke test.

## Selecting an extraction method

`ExtractionStrategyManager` accepts a catalog of reviewed capabilities keyed by platform and method. A trusted caller supplies a `Target` containing the registered source UUID, platform, tenant, approved methods, expected minimum jobs and minimum request interval. Build approvals from operator-reviewed configuration. An inventory entry by itself grants no method access. Only the Greenhouse official API appears in `strategy_greenhouse.reviewed_capabilities()`.

The manager intersects those two sets and tries official API, official feed, public HTML, then permitted browser rendering. Each capability specifies its actual upstream dependency (`domain`), completeness, attempt limit, failure threshold, timeout, retry backoff and recovery interval. Alternatives backed by the same failing upstream are skipped. Missing or unapproved methods consume zero attempts.

| Observation | Decision |
|---|---|
| Valid complete primary inventory | Return healthy and record the successful method and time. |
| Timeout, network error, 5xx, parse error or incomplete result | Back off exponentially. After two consecutive qualifying failures by default, suspend that method and consider an independent approved alternative. A smaller per-call budget carries the streak to the next eligible invocation. |
| Valid complete fallback inventory | Return degraded with that inventory alone. Once the suspended method is due, the next invocation probes it in priority order. A successful primary probe restores healthy status. |
| HTTP 429 or an upstream retry deadline | Stop the invocation. Apply the deadline across all methods and sources of that platform in this manager. A 429 waits at least 60 seconds. Both delta-seconds and HTTP dates are supported. |
| Access denied or a recognized challenge | Block that source and stop. A blocked checkpoint stays blocked; operator review is required before resumption. |
| Source identity mismatch, other terminal HTTP status or unexpected adapter error | Stop the invocation and return unavailable with the reason. |
| Every eligible method exhausted | Return unavailable and the earliest pending probe time. |

A capability attempt defaults to 20 seconds, two attempts per invocation, a one-second initial backoff and a five-minute recovery interval. Platform and source spacing both apply. A single manager serializes requests by platform, including receipt of a throttling response. There is no background probe or polling loop.

### Adding a capability

Implement an async `fetch(Target) -> ListingPage` for a reviewed public endpoint. Use the connector SDK for HTTP, host validation and rate limiting, with one transport attempt when the manager owns retries. Multi-page adapters must validate the complete inventory from that same method, including totals or other platform-specific completion evidence, before returning a terminal page. Preserve original application URLs and posting IDs. Return normalized postings with source UUID, tenant key and platform key. Recognize platform-specific challenges before parsing and raise `AccessRestricted` on access denial. Declare completeness and the actual upstream dependency, and cover failures and recovery with mocked fixtures before registering the capability. Source-specific approval is still required.

Only a full, terminal, validated listing meeting the configured minimum can populate `Report.inventory`. A minimum of zero requires an explicit empty-board policy. A failed method contributes no postings to the next method. Existing ingestion remains responsible for closure evidence, transactional writes and fetch-run attribution.

### Monitoring and serverless integration

Each report includes the strategy-run UUID, source UUID, platform, ordered attempts and reason codes, selected method, consecutive failures, last successful method and timestamp, fallback flag, health, next eligible retry and method probe deadlines. Times are UTC Unix seconds. Structured events `strategy.start`, `strategy.attempt` and `strategy.decision` share the run identifier. Attempt events include available HTTP status. Strategy logs omit raw payloads and exception text.

Aggregate each platform using the latest actual observation per distinct source plus a freshness window. The default quorum is two. Below quorum the result is unknown. Agreement yields the observed health; mixed evidence yields degraded unless all observed sources are blocked or unavailable. A cooldown-only lookup supplies no fresh platform evidence.

S3C-1 performs no database writes. `checkpoint()` exports versioned decision state only while idle. Restore trusted checkpoint bytes in a new manager to retain cooldowns, failure streaks, recovery times and source blocks. Independent manager instances do not coordinate automatically. The [guarded serverless worker](../cloud/README.md) coordinates platform admission in PostgreSQL, restores the source checkpoint and publishes the winning inventory under the queue claim. Its real mode requires separate activation.

Run `python -m pytest -q tests/connectors/test_strategy.py` for the offline matrix. The API-to-feed-to-HTML scenarios use test doubles. Greenhouse compatibility cases exercise the registered connector against HTTPX MockTransport.

During traced strategy execution the Greenhouse adapter emits context initialization, public HTTP status and validation timings. See the [worker diagnostics](../cloud/README.md#reading-the-trace-and-selecting-budgets).

The registry instantiates Greenhouse plus the Phase H S7 C1 tranche (Ashby, Breezy HR, Comeet, Lever.co, Manatal, Personio, Pinpoint, Recruitee, SmartRecruiters, Workable) for their platform keys; the remaining 67 keys have no live adapter. S7 connectors persist through the generic ingestion engine, not the strategy catalog — the reviewed strategy catalog still holds only the Greenhouse official-API capability, and Greenhouse has no approved feed, HTML or browser fallback (WS2-D9, dispositioned). Run `python -m pytest tests/connectors/test_greenhouse.py tests/connectors/test_strategy.py` offline; S7 suites run as `python -m pytest tests/connectors/test_<platform>.py`.

## Phase H connector contract additions (Track B, 2026-12-07)

- `RawPosting` gained optional C-1 fields with defaults — `company_raw`, `employment_type_raw`, `remote_raw`, `updated_at_raw` — populated from payload fields when present, never invented; `raw` keeps the verbatim subset needed for normalization fallback. Existing subclasses (e.g. `GreenhousePosting`) keep working unchanged.
- `ListingPage` gained optional proof fields: `total_expected` (upstream total, reconciled by generic ingestion before a listing may be called complete) and `http_status` (recorded on the fetch run so successful runs no longer leave it NULL, WS2 D8).
- New connectors are persisted by the generic ingestion engine (`jobindex.db.ingestion`): per-posting rejection instead of whole-listing failure, normalized fields persisted, bounded `fetch_detail` wiring when a listing lacks descriptions, and cursor-based resumable pagination. Each new platform must also register its URL policy in `jobindex.db.url_policies` (coordinator-wired) or its postings are rejected as `no_url_policy`.
