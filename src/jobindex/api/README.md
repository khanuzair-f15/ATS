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
├── __init__.py    # Exports app, create_app
└── app.py         # FastAPI application factory
```

**Dependencies**:
- FastAPI, Uvicorn
- `jobindex.db.session` — Database session and health check
- `jobindex.settings` — Configuration

**Interfaces**:
- `create_app()` — FastAPI application factory
- `get_db_probe()` — Dependency for injecting DB health check
- `app` — Pre-created FastAPI instance

**Configuration**:
- `JOBINDEX_LOG_LEVEL` — Logging level
- Database connectivity via `JOBINDEX_DATABASE_URL`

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
- Runs offline (no real DB) using FastAPI dependency overrides

**Failure Handling**:
- `/healthz` never fails due to DB issues (by design)
- `/readyz` fails fast with 503 on any DB connection error
- DB probe is injectable for testing

**Current Implementation Status**: Probes, authenticated dispatch, monitoring and scoped maintenance are implemented. Search API deferred to S4.
## Protected worker and monitoring

POST `/api/extract` uses the existing cron-secret bearer authentication. The default request runs the synthetic worker. Sending `{"mode":"strategy"}` requests at most one separately authorized strategy task. The server requires `JOBINDEX_REAL_EXTRACTION=1`. The request body cannot grant this permission or select a URL, method or source to fetch.

The protected source monitoring responses include `strategy` (latest decision and its fetch-run UUID), `task_state` and `platform_cooldown_until`. Platform responses expose a shared cooldown and counts of source states. A single blocked company does not change a platform-wide availability flag. The storage and activation procedure is documented in the [cloud worker README](../cloud/README.md).

The authenticated strategy maintenance endpoints preview or recover a single expired attempt while real extraction is disabled. The task/run identifiers, commands and recovery checks are in the [worker runbook](../cloud/README.md#recover-one-interrupted-strategy-attempt).

The guarded strategy route emits correlated authentication and handled-503 diagnostics. See the [task 4 runbook](../cloud/README.md#task-4-incident-investigation-and-runtime-diagnostics).

GET /api/diagnostics/runtime requires the monitoring bearer. It issues six read-only queries under the current 15-second application deadline (originally 3 seconds). The database connection timeout remains 3 seconds. Counts may scan queue history; each detail list is limited to 50 rows. Execution-log details and caller-controlled worker identifiers are omitted. Use on demand.

Run `python -m pytest tests/test_health.py tests/cloud/test_runtime_snapshot_timing.py` for offline probe and timing checks.
