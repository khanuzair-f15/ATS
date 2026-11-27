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
└── db/
    └── test_platform_seed.py      # @pytest.mark.db — row-for-row seed verification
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
| `test_schema_parity.py` | ORM ↔ Schema.md | ❌ | ❌ |
| `db/test_platform_seed.py` | Seed verification | ❌ | ✅ (skipped if no DB) |

## Running the gates

- Offline suite: `python -m pytest tests -q -m "not db"`. Connector HTTP is mocked. Timing and cancellation checks run under `tests/cloud`.
- Static checks: `python -m ruff check src tests` and `python -m mypy src`.
- Inventory and schema references: `python scripts/verify_phase0.py`.
- Database suite: point `JOBINDEX_DATABASE_URL` only at a disposable PostgreSQL 16 database, apply migrations through 0007 there, and run `python -m pytest tests/db -q`. Run #37 passed 134 cases twice with zero skips and matching durable snapshots after each pass.

Coverage includes queue retries, stale claims, strategy coordination, Greenhouse ingestion and recovery. CI also rehearses downgrade and re-upgrade on its disposable database. Offline fixtures cannot establish Production readiness.

For a focused check use `python -m pytest tests/test_health.py -v`. With the optional pytest-cov plugin installed, `python -m pytest -m "not db" --cov=jobindex --cov-report=term-missing` reports line coverage. Future gates in the blueprint include S5 scheduler failure exercises, S6 closure evidence, S9 deduplication evaluation and S14 search/refresh performance benchmarks.
