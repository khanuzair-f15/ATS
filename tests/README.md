# Tests — Offline-First Test Suite

**Purpose**: Verifies JobIndex behavior without network or database dependencies (except `@pytest.mark.db` tests).

**Responsibilities**:
- Platform inventory integrity
- Connector Protocol conformance
- Schema parity (ORM vs `docs/schema.md`)
- API health endpoints
- Database constraints (requires PostgreSQL)

**Architecture**:
```
tests/
├── conftest.py                    # Offline fixtures, markers, shared utilities
├── test_health.py                 # /healthz, /readyz via dependency override
├── test_platform_inventory.py     # 78 platforms, class/wave sums, coverage=outstanding
├── test_connector_boundary.py     # Protocol conformance, Completeness, Tenant secret rejection
├── test_schema_parity.py          # ORM vs docs/schema.md (columns, types, constraints, indexes)
├── test_publication_policy.py     # Deny-by-default publication allowlist (offline)
├── test_search_cursor.py          # Signed cursor round trips, tampering, domain isolation (offline)
├── test_search_models.py          # Search request/response models, salary precision (offline)
├── test_url_security.py           # Source-specific URL security validation (offline)
├── skills/                        # Track C skills suites: dictionary, extraction, matching, integration (see skills/README.md)
└── db/
    ├── test_platform_seed.py      # @pytest.mark.db — row-for-row seed verification
    └── test_search.py             # @pytest.mark.db — search repository integration (skipped without PG)
```

**Key Design: Offline-First**
- `no_network` autouse fixture blocks non-localhost sockets
- Allows localhost for asyncio proactor (Windows)
- `@pytest.mark.db` tests skip the guard and require live PostgreSQL
- Zero network calls in standard test run

**Markers**:
| Marker | Description |
|--------|-------------|
| `db` | Requires live PostgreSQL (`JOBINDEX_DATABASE_URL`), skipped otherwise |

**Fixtures** (`conftest.py`):
- `no_network` (autouse) — Blocks `socket.connect`/`connect_ex`/`getaddrinfo` to non-localhost
- `event_loop_policy` — WindowsSelectorEventLoopPolicy on Windows
- `app` — FastAPI app instance
- `async_client` — `httpx.AsyncClient` with `ASGITransport`

**Test Categories**:

| Test File | Scope | Network | Database |
|-----------|-------|---------|----------|
| `test_health.py` | API endpoints | ❌ | ❌ (mocked) |
| `test_platform_inventory.py` | 78 platforms | ❌ | ❌ |
| `test_connector_boundary.py` | Protocol contract | ❌ | ❌ |
| `test_schema_parity.py` | ORM ↔ Schema.md + lineage index definitions | ❌ | ❌ |
| `db/test_index_parity_db.py` | ORM ↔ pg_index catalog + autogenerate index diff | ❌ | ✅ (skipped if no DB) |
| `test_publication_policy.py` | Publication allowlist | ❌ | ❌ |
| `test_search_cursor.py` | Signed cursors | ❌ | ❌ |
| `test_search_models.py` | Search models / salary | ❌ | ❌ |
| `test_url_security.py` | Source-specific URL security | ❌ | ❌ |
| `test_search_routes.py` | Offline HTTP contract tests for /v1/* | ❌ | ❌ |
| `db/test_platform_seed.py` | Seed verification | ❌ | ✅ (skipped if no DB) |
| `db/test_search.py` | Search repository | ❌ | ✅ (skipped if no DB) |
| `db/test_api_routes.py` | HTTP route integration tests | ❌ | ✅ (skipped if no DB) |

## Running the gates

- Offline suite: `python -m pytest tests -q -m "not db"`. Connector HTTP is mocked. Timing and cancellation checks run under `tests/cloud`.
- Static checks: `python -m ruff check src tests` and `python -m mypy src`.
- Inventory and schema references: `python scripts/verify_phase0.py`.
- Database suite: point `JOBINDEX_DATABASE_URL` (write-capable, for seeding fixtures) and
  `JOBINDEX_SEARCH_DATABASE_URL` (read-only search role, for search operations) only at a
  disposable PostgreSQL 16 database, apply migrations through 0007 there, provision the
  least-privilege `search_reader` role, and run `python -m pytest tests/db -q`. CI derives
  the expected DB test count from actual collection and fails if any required DB test is
  skipped; the two-pass durable isolation snapshot gate is preserved.

Coverage includes queue retries, stale claims, strategy coordination, Greenhouse ingestion and recovery. CI also rehearses downgrade and re-upgrade on its disposable database. Offline fixtures cannot establish Production readiness.

For a focused check use `python -m pytest tests/test_health.py -v`. With the optional pytest-cov plugin installed, `python -m pytest -m "not db" --cov=jobindex --cov-report=term-missing` reports line coverage. Future gates in the blueprint include S5 scheduler failure exercises, S6 closure evidence, S9 deduplication evaluation and S14 search/refresh performance benchmarks.

## Real Greenhouse regression and optional PostgreSQL benchmark

Normal discovery includes `tests/connectors/test_greenhouse_real_fixtures.py` and the capture/replay compatibility suite. Both use offline transports. Figma and Boulevard CI cases retain factual identifiers and public links with synthetic text. Description byte lengths match the original encoded and normalized sizes per posting. Synthetic text has different compressibility and parsing complexity. Run `python -m pytest -q tests/connectors/test_greenhouse_real_fixtures.py tests/connectors/test_capture_replay.py`.

For a separately approved CI benchmark, use a disposable PostgreSQL 16 service bound to loopback with a test-only role permitted to create databases. Install the project's development dependencies as in the PostgreSQL workflow. Set `S3_BENCHMARK_LOCAL_ADMIN_URL` privately to its SQLAlchemy asyncpg URL for the maintenance database `postgres` on numeric loopback, with no query parameters. From the checkout root run `python -m pytest -q -s tests/benchmarks/figma_persistence.py` and retain the two JSON timing rows and pytest result. This explicitly named test is outside the default filename pattern. The existing two-pass PostgreSQL workflow remains independently required.

The benchmark creates a unique database, migrates it, uses only replay HTTP, commits both ingestion passes, checks persisted fields and identity in fresh sessions, then drops its database and checks the catalog. CI should discard its service even on runner interruption. Compare transaction and commit times with the eight-second worker budget. The measurements omit actual upstream latency, queue admission, checkpoint writes, platform fencing and hosted database latency.

**Change History**:
- 2026-11-28: Added S4 search unit tests (`test_publication_policy.py`, `test_search_cursor.py`, `test_search_models.py`) and DB integration tests (`db/test_search.py`, `@pytest.mark.db`, skipped without PostgreSQL). Updated test categories table.
- 2026-11-28 (S4-C1.1): Added URL security unit tests (`test_url_security.py`) and extended DB integration tests (`db/test_search.py`) with relevance pagination, URL exclusion, occurrence count, and canonical visibility regression tests.

- 2026-11-28 (S4-C2.1) — Run `python -m pytest -q -m "not db"` for the offline suite. `tests/test_search_routes.py` exercises the ASGI responses, explicit local limiter, hosted denial, nullable salary, historical links, source directory and operational authentication with search credentials absent. The accepted contract is docs/openapi.yaml.

## Q26 note

`tests/test_search_retry.py` covers the shared search deadline, retry-count validation, fresh per-attempt source authorization, and cancellation propagation. One route test in `tests/test_search_routes.py` proves a retry re-resolves approved sources on a distinct session.
