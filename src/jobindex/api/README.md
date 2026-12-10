# jobindex.api — FastAPI Read API

**Purpose**: Provides the HTTP API for the JobIndex platform.

**Responsibilities**:
- Liveness probe (`GET /healthz`)
- Readiness probe (`GET /readyz`)
- Public search API (`GET /v1/jobs`, `GET /v1/jobs/{id}`, `GET /v1/sources`, `GET /v1/coverage`) per `docs/openapi.yaml`
- Authenticated monitoring (`GET /api/monitoring/*`) and extraction dispatch (`POST /api/extract`)
- Skill matching (Gate 4, activation-disabled by default): `POST /api/match` + skill picker `GET /api/skills/search`

**Architecture**:
```
src/jobindex/api/
├── __init__.py       # Exports app, create_app
├── app.py            # FastAPI application factory (healthz, readyz, search routes, monitoring)
├── monitoring.py     # /api/monitoring routes + POST /api/extract
├── search_routes.py  # Public search routes: /v1/jobs, /v1/jobs/{id}, /v1/sources, /v1/coverage
├── errors.py         # Contract-compatible error responses (400/404/422/429/500/503), custom exception handlers
├── rate_limit.py     # Rate-limiter interface (in-memory dev; shared Postgres limiter for hosted)
├── search_models.py  # Typed search request/response models (strict public projections, Decimal salary)
└── search_cursor.py  # Signed, versioned, domain-isolated cursor pagination
```

**Dependencies**:
- FastAPI, Uvicorn
- `jobindex.db.session` — Database session and health check (operational path)
- `jobindex.db.search_session` — Read-only search session (S4)
- `jobindex.db.enums` — Database enum definitions (RemoteStatus, EmploymentType, SalaryPeriod)
- `jobindex.db.publication_policy` — Deny-by-default publication allowlist
- `jobindex.db.search` — Search repository (canonical jobs, occurrences, sources)
- `jobindex.db.url_security` — Source-specific URL security
- `jobindex.settings` — Configuration
- Pydantic v2 — Request validation and response serialization

**Interfaces**:
- `create_app()` — FastAPI application factory
- `get_db_probe()` — Dependency for injecting DB health check
- `app` — Pre-created FastAPI instance

**Interfaces** (search routes, S4-C2):
- `router` — FastAPI `APIRouter(prefix="/v1")` with four GET routes
- `search_jobs()` — `GET /v1/jobs`: keyword search, filters, signed cursor pagination
- `get_job()` — `GET /v1/jobs/{id}`: canonical job detail with occurrences
- `list_sources()` — `GET /v1/sources`: paginated approved source directory
- `get_coverage()` — `GET /v1/coverage`: aggregated coverage report
- `install_search_error_handlers()` — Registers contract error handlers on app

**Interfaces** (errors, S4-C2):
- `SearchError` — Base error with status code and error code
- `BadRequestError` (400), `NotFoundError` (404), `UnprocessableError` (422), `TooManyRequestsError` (429), `ServiceUnavailableError` (503), `ServerError` (500)
- `install_error_handlers()` — Registers handlers for `SearchError`, `RequestValidationError`, `ValidationError`

**Interfaces** (rate limit, S4-C2):
- `RateLimiter` — Abstract rate limiter interface (`acquire()` is the route-facing check-and-record operation)
- `InMemoryRateLimiter` — Per-process fixed window (dev/offline tests only; NOT production-safe across serverless)
- `PostgresRateLimiter` — Shared fixed-window limiter: one atomic upsert per request against `search_rate_limit_bucket` (migration `0021_search_rate_limit_bucket`), via the least-privilege `JOBINDEX_SEARCH_LIMITER_DATABASE_URL` role; backend failure fails closed with 503
- `get_rate_limiter()` — Hosted entrypoint: returns `PostgresRateLimiter` when the limiter URL is configured, otherwise raises 503 (hosted search never runs with per-process limits). Thresholds: `JOBINDEX_SEARCH_RATE_LIMIT` (default 60) per `JOBINDEX_SEARCH_RATE_WINDOW_S` (default 60)

**Interfaces** (search models, S4):
- `SearchParams` — Validated `GET /v1/jobs` query parameters (salary together, relevance requires q, extra=forbid)
- `SourceParams` — Validated `GET /v1/sources` query parameters
- `Salary` / `SalaryDomain` — Normalized salary with Decimal precision, lossless string serialization, nullable/partial behavior
- `Job`, `JobDetail`, `JobPage`, `JobOccurrence`, `SourceAttribution`, `Source`, `SourceList`, `CoverageReport`, `Error` — Strict public response projections (`additionalProperties: false`)

**Interfaces** (search cursor, S4):
- `encode_cursor()` / `decode_cursor()` — Signed, versioned (`v1:<payload>:<sig>`) cursor with HMAC-SHA256
- `CursorPayload` — Version, domain, expiry, filter fingerprint, sort keys, lossless rank, company mode, policy fingerprint
- `CursorError` — Tampered, expired, malformed, oversized, filter-mismatched cursor rejection

**Configuration**:
- `JOBINDEX_LOG_LEVEL` — Logging level
- Database connectivity via `JOBINDEX_DATABASE_URL`
- `JOBINDEX_SEARCH_DATABASE_URL` — Independent read-only search database URL (fail closed if unset)
- `JOBINDEX_SEARCH_CURSOR_SECRET` — Cursor signing secret (fail closed if unset)
- `JOBINDEX_SEARCH_STATEMENT_TIMEOUT_S` — Per-statement timeout (default 10s)
- `JOBINDEX_MATCH_ENABLED` / `JOBINDEX_MATCH_QUOTA_ENABLED` — Gate 4 activation flags (both default off; quota class off until performance gates pass)
- `JOBINDEX_MATCH_DATABASE_URL`, `JOBINDEX_MATCH_CURSOR_SECRET`/`_KID`, `JOBINDEX_MATCH_DICTIONARY_DIR`, `JOBINDEX_MATCH_WEIGHTS_DIR` — match runtime config (missing pieces fail closed 503)

**Endpoints**:
| Method | Path | Description |
|--------|------|-------------|
| GET | `/healthz` | Liveness probe — never touches DB |
| POST | `/api/match` | Skill matching (Gate 4; 503 `MATCH_DISABLED` unless `JOBINDEX_MATCH_ENABLED` + runtime configured) |
| GET | `/api/skills/search` | Skill picker over the pinned dictionary artefact (same activation gate) |
| GET | `/readyz` | Readiness probe — round-trips DB |
| GET | `/v1/jobs` | Search open canonical jobs with filters and signed cursor pagination |
| GET | `/v1/jobs/{id}` | Get a single open canonical job with occurrences and attribution |
| GET | `/v1/sources` | List published source platforms under deny-by-default allowlist |
| GET | `/v1/coverage` | Aggregated public coverage statistics |
| GET | `/api/monitoring/*` | Authenticated source health monitoring |
| POST | `/api/extract` | Extraction dispatch: HMAC-signed scheduler request (SEC-08/36) or admin cron-secret bearer |

**Scheduler authentication** (`scheduler_auth.py`): pg_cron/pg_net requests carry
`X-JobIndex-Scheduler-{Key-Id,Timestamp,Nonce,Signature}` headers; the signing
secret (restricted `scheduler_secret` table, migration 0026 provisional) never
travels in headers/URLs/bodies. Signatures bind environment, method, endpoint,
timestamp, nonce and body hash; replay protection via the `scheduler_nonce`
store. Activation requires both `JOBINDEX_SCHEDULER_ENABLED=1` and
`scheduler_state.enabled`. Interactive docs (`/docs`, `/openapi.json`) are
disabled in production (SEC-05). Authenticated POST bodies are capped at
64 KiB (SEC-25).

**Health Probe Contract**:
- `/healthz` returns `{"status": "ok", "version": "x.y.z"}` (200)
- `/readyz` returns `{"status": "ready", "database": "ok"}` (200) if DB reachable
- `/readyz` returns `{"status": "not_ready", "detail": "database unavailable"}` (503) if DB unreachable (fixed contract; exception class is log-only, SEC-19)

**Rate Limiting**:
- All four `/v1/*` endpoints are rate-limited per client IP.
- `429 Too Many Requests` with `Retry-After` header when exceeded.
- `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset` headers on all responses.
- Production enforcement across serverless instances requires a shared backend (not implemented; reported as dependency).

**Execution**:
```bash
# Development
uvicorn jobindex.api.app:app --reload --port 8000

# Production (Vercel)
# Deployed as Python Function with vercel.json
# app.py maxDuration=30; Supabase TLS uses PGSSLROOTCERT + ssl=verify-full
```

**Testing**:
- `tests/test_health.py` — Verifies `/healthz` 200, `/readyz` 200/503 via dependency override
- `tests/test_search_models.py` — Search request/response model validation (offline)
- `tests/test_search_cursor.py` — Cursor round trips, tampering, domain isolation (offline)
- `tests/test_url_security.py` — Source-specific URL security validation (offline)
- `tests/test_search_routes.py` — Offline HTTP contract tests for all four endpoints
- `tests/db/test_api_routes.py` — DB integration tests for all four endpoints (@pytest.mark.db, skipped without PG)
- Runs offline (no real DB) using FastAPI dependency overrides

**Failure Handling**:
- `/healthz` never fails due to DB issues (by design)
- `/readyz` fails fast with 503 on any DB connection error
- Search path fails closed with 503 when `JOBINDEX_SEARCH_DATABASE_URL` or `JOBINDEX_SEARCH_CURSOR_SECRET` is unset
- All four read routes (`/v1/jobs`, `/v1/jobs/{id}`, `/v1/sources`, `/v1/coverage`) run inside one shared monotonic deadline (`run_readonly_with_retry`); deadline expiry, statement timeouts and DB failures map to 503 with no internal detail. Coverage DB failures map to 503 (Q27; previously unhandled 500)
- No stack traces, SQL, credentials, or private configuration in error responses

**Change History**:
- 2026-11-28 (S4-C1.1): Search models and cursors hardened: `live_occurrence_count` is now Optional (never fabricated); URL validation models use `SafeUrl` type; search repository URL security integrated via `jobindex.db.url_security`. No routes exposed yet (S4-C2).
- 2026-11-28 (S4-C1.2): `Source.live_occurrence_count` is omitted (`None`) from serialization when not computed — accurate per-source counts require source-specific URL eligibility evaluation (omission preferred over an inaccurate count; null is never serialized per the OpenAPI contract). Added a `model_serializer` that drops `live_occurrence_count` when `None` while preserving other nullable fields.
- 2026-11-28 (S4-C2): Implemented public search HTTP routes: `search_routes.py` (four endpoints), `errors.py` (contract-compatible error responses), `rate_limit.py` (rate-limiter interface). Routes registered under `/v1` prefix in `app.py`. Error handlers installed on app. All responses use strict `additionalProperties: false` projections. Rate limiting applied to all endpoints; production shared-serverless limiter reported as dependency.
- 2026-12-01 (S4-D repair): `search_jobs()` reuses the occurrence rows the repository already hydrated while validating pagination candidates (`SearchResult.occurrences`) instead of issuing a second identical hydration query for the same job ids — one `/v1/jobs` page drops from 9 to 7 statements and 3 to 2 hydration queries (~28ms saved). Route falls back to a re-query only when hydrated rows are missing.
- 2026-12-04 (Q26/Q27): Search routes run under a shared monotonic deadline with bounded whole-operation retry (disconnects only; fresh authorization per attempt). Q27: the deadline bounds the complete operation in every configuration — resolution, exact search, company trigram fallback and occurrence fall-through execute as one operation on one session per attempt; job detail, source list and coverage are bounded the same way; coverage DB failures now return 503. Route-level regression tests cover zero-retry deadline, shared fallback budget, fall-through session/authorization freshness, and no-retry-on-timeout.
- 2026-12-06 (Phase G G6): Vercel function configuration sets `app.py` `maxDuration` to 30 seconds for Preview verification. Supabase connections retain full TLS verification through the bundled CA certificate (`PGSSLROOTCERT`) and `ssl=verify-full`; no API behavior or timeout contract changed.

## S4-C2.1 verification and deployment gate — 2026-11-28

All four public routes require separate read-only database credentials and a cursor signing secret. For local search use `uvicorn jobindex.api.app:create_local_search_app --factory` and the explicit process environment variable `JOBINDEX_SEARCH_LIMITER_MODE=local`. The exported deployment app always rejects search until a shared limiter exists, even when the local opt-in is accidentally set and Vercel system variables are absent. The operational probes and authenticated worker and monitoring endpoints have independent configuration.

Public deployment is blocked pending a shared limiter. A future implementation on Vercel and Supabase must atomically consume quota across instances, bound storage and key lifetimes, derive a trusted client identifier, return consistent remaining/reset and Retry-After values, and fail closed on backend failure. Give its service credential only the necessary limiter operation. Keep write access out of the public search reader. Verify parallel requests from multiple instances before activation.

The coverage endpoint uses the 2026-11-28 S3 final acceptance report for Greenhouse implementation, test and live evidence across two tenants. The evidence timestamp has calendar-day precision. Only distinct contractual platforms with a publication-approved registered source count toward `platforms_covered`. Historical live verification grants no publication rights.
