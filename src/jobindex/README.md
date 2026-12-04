# jobindex package

**Purpose**: Main package for the JobIndex job indexing platform.

**Responsibilities**:
- Package initialization and version management
- CLI entry point (`jobindex` command)
- Platform registry (`jobindex.platforms` module)
- Configuration management (`jobindex.settings` module)

**Architecture**:
```
src/jobindex/
├── __init__.py          # Package exports, version
├── cli/                 # Inventory and evidence-based coverage commands
├── platforms.py          # Loads the frozen platform inventory
├── settings.py           # Cached process and connector settings
├── api/                  # FastAPI routes and authenticated diagnostics
├── cloud/                # Queue claims, strategy dispatch and recovery
├── connectors/           # Connector contracts, shared HTTP and Greenhouse
└── db/                   # Async sessions, models and transactional ingestion
```

**Dependencies**:
- Python 3.12+
- FastAPI, SQLAlchemy 2.x, asyncpg, Alembic, Pydantic, Pydantic-Settings
- Development: pytest, pytest-asyncio, httpx, ruff, mypy

**Interfaces**:
- `jobindex.platforms.PLATFORMS` — tuple of 78 `PlatformRow` objects
- `jobindex.settings.get_settings()` — cached settings instance
- `jobindex.cli.main()` — CLI entry point

**Configuration**:
- `JOBINDEX_DATABASE_URL` — PostgreSQL connection string
- `JOBINDEX_USER_AGENT` — Identifiable User-Agent for outbound requests
- `JOBINDEX_SECRET_DIR` — Optional directory for per-source secret files
- `JOBINDEX_LOG_LEVEL` — Logging level (default: INFO)

**Execution**:
```bash
# List platforms
python -m jobindex.cli platforms

# Run API server
uvicorn jobindex.api.app:app --reload
```

**Testing**:
- Offline tests: `pytest tests/ -q -m "not db"` (offline)
- Database tests: `pytest tests/db/ -q` (use disposable PostgreSQL 16, `@pytest.mark.db`)

**Operational limits**
- The public Greenhouse API is the only registered live connector. Two tenants (Boulevard, Figma) technically validated with idempotency; final PR acceptance pending. Strategy worker requires explicit server authorization. The effective Production value of `JOBINDEX_REAL_EXTRACTION` is unverified and must be confirmed before an authorized Production release.
- A missing user-agent setting uses a placeholder default. Configure a real operator contact before approved outbound requests. A blank user agent fails validation when required.
- Duplicate platform keys fail inventory validation. Run `python -m jobindex.cli coverage --no-db --dry-run` to inspect the evidence available offline.
- Search and its minimal UI belong to S4. See [the S3 Final Acceptance Report](../../S3_FINAL_ACCEPTANCE_REPORT.md) and [S3C-2 acceptance audit](../../S3C2_FINAL_ACCEPTANCE_AUDIT.md) for S3 handoff criteria.
- Q27 (2026-12-04): Search reads run under one shared monotonic deadline across the complete operation (all retry configurations, all four read routes) in read-only REPEATABLE READ transactions; relevance uses a candidate-first two-statement fetch with exact semantics preserved; migration 0020 identifies retired 0018 machinery exactly. Production defaults unchanged (NullPool, pre-ping ON, retries 0); pooling/relevance/storage adoption decisions pending approval. See `I11_CHECKPOINT.md` Q27 section.
