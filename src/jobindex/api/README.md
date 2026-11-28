# jobindex.api — FastAPI Read API

**Purpose**: Provides the HTTP API for the JobIndex platform.

**Responsibilities**:
- Liveness probe (`GET /healthz`)
- Readiness probe (`GET /readyz`)
- Future: Job search API (`GET /v1/jobs`, `GET /v1/jobs/{id}`)
- Future: Source/coverage API (`GET /v1/sources`, `GET /v1/coverage`)

**Architecture**:
```
src/jobindex/api/
├── __init__.py       # Exports app, create_app
├── app.py            # FastAPI application factory (healthz, readyz, monitoring)
├── monitoring.py     # /api/monitoring routes + POST /api/extract
├── search_models.py  # Typed search request/response models (strict public projections, Decimal salary)
└── search_cursor.py  # Signed, versioned, domain-isolated cursor pagination
```

**Dependencies**:
- FastAPI, Uvicorn
- `jobindex.db.session` — Database session and health check (operational path)
- `jobindex.db.search_session` — Read-only search session (S4)
- `jobindex.db.enums` — Database enum definitions (RemoteStatus, EmploymentType, SalaryPeriod)
- `jobindex.settings` — Configuration
- Pydantic v2 — Request validation and response serialization

**Interfaces**:
- `create_app()` — FastAPI application factory
- `get_db_probe()` — Dependency for injecting DB health check
- `app` — Pre-created FastAPI instance

**Interfaces** (search models, S4):
- `SearchParams` — Validated `GET /v1/jobs` query parameters (salary together, relevance requires q, extra=forbid)
- `SourceParams` — Validated `GET /v1/sources` query parameters
- `Salary` / `SalaryDomain` — Normalized salary with Decimal precision, lossless string serialization, nullable/partial behavior
- `Job`, `JobPage`, `JobOccurrence`, `SourceAttribution`, `Source`, `SourceList`, `CoverageReport`, `Error` — Strict public response projections (`additionalProperties: false`)

**Interfaces** (search cursor, S4):
- `encode_cursor()` / `decode_cursor()` — Signed, versioned (`v1:<payload>:<sig>`) cursor with HMAC-SHA256
- `CursorPayload` — Version, domain, expiry, filter fingerprint, sort keys, lossless rank, company mode, policy fingerprint
- `CursorError` — Tampered, expired, malformed, oversized, filter-mismatched cursor rejection

**Configuration**:
- `JOBINDEX_LOG_LEVEL` — Logging level
- Database connectivity via `JOBINDEX_DATABASE_URL`
- `JOBINDEX_SEARCH_CURSOR_SECRET` — Cursor signing secret (fail closed if unset)

**Endpoints**:
| Method | Path | Description |
|--------|------|-------------|
| GET | `/healthz` | Liveness probe — never touches DB |
| GET | `/readyz` | Readiness probe — round-trips DB |

**Health Probe Contract**:
- `/healthz` returns `{"status": "ok", "version": "x.y.z"}` (200)
- `/readyz` returns `{"status": "ready", "database": "ok"}` (200) if DB reachable
- `/readyz` returns `{"status": "not_ready", "detail": "ErrorType"}` (503) if DB unreachable

**Execution**:
```bash
# Development
uvicorn jobindex.api.app:app --reload --port 8000

# Production (Vercel)
# Deployed as Python Function with vercel.json
```

**Testing**:
- `tests/test_health.py` — Verifies `/healthz` 200, `/readyz` 200/503 via dependency override
- `tests/test_search_models.py` — Search request/response model validation (offline)
- `tests/test_search_cursor.py` — Cursor round trips, tampering, domain isolation (offline)
- `tests/test_url_security.py` — Source-specific URL security validation (offline)
- Runs offline (no real DB) using FastAPI dependency overrides

**Failure Handling**:
- `/healthz` never fails due to DB issues (by design)
- `/readyz` fails fast with 503 on any DB connection error
- DB probe is injectable for testing

**Current Implementation Status**: Probes, authenticated dispatch, monitoring and scoped maintenance are implemented. Search models and cursors implemented (S4); public HTTP routes deferred to S4-C2 (no routes exposed yet).
## Protected worker and monitoring

POST `/api/extract` uses the existing cron-secret bearer authentication. The default request runs the synthetic worker. Sending `{"mode":"strategy"}` requests at most one separately authorized strategy task. The server requires `JOBINDEX_REAL_EXTRACTION=1`. The request body cannot grant this permission or select a URL, method or source to fetch.

The protected source monitoring responses include `strategy` (latest decision and its fetch-run UUID), `task_state` and `platform_cooldown_until`. Platform responses expose a shared cooldown and counts of source states. A single blocked company does not change a platform-wide availability flag. The storage and activation procedure is documented in the [cloud worker README](../cloud/README.md).

The authenticated strategy maintenance endpoints preview or recover a single expired attempt while real extraction is disabled. The task/run identifiers, commands and recovery checks are in the [worker runbook](../cloud/README.md#recover-one-interrupted-strategy-attempt).

The guarded strategy route emits correlated authentication and handled-503 diagnostics. See the [task 4 runbook](../cloud/README.md#task-4-incident-investigation-and-runtime-diagnostics).

GET /api/diagnostics/runtime requires the monitoring bearer. It issues six read-only queries under the current 15-second application deadline (originally 3 seconds). The database connection timeout remains 3 seconds. Counts may scan queue history; each detail list is limited to 50 rows. Execution-log details and caller-controlled worker identifiers are omitted. Use on demand.

Run `python -m pytest tests/test_health.py tests/cloud/test_runtime_snapshot_timing.py` for offline probe and timing checks.

**Change History**:
- 2026-11-28 (S4-C1.1): Search models and cursors hardened: `live_occurrence_count` is now Optional (never fabricated); URL validation models use `SafeUrl` type; search repository URL security integrated via `jobindex.db.url_security`. No routes exposed yet (S4-C2).
- 2026-11-28 (S4-C1.2): `Source.live_occurrence_count` is omitted (`None`) from serialization when not computed — accurate per-source counts require source-specific URL eligibility evaluation (omission preferred over an inaccurate count; null is never serialized per the OpenAPI contract). Added a `model_serializer` that drops `live_occurrence_count` when `None` while preserving other nullable fields.
