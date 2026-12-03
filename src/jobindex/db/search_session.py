"""Independent read-only search database session.

The search path uses its own credentials (`JOBINDEX_SEARCH_DATABASE_URL`) and never
falls back to the operational extraction database. Required configuration is absent
by default, so the search path fails closed unless explicitly configured (ADR 0006 §7).

Connection pooling is configurable via ``JOBINDEX_SEARCH_POOL_CLASS``:
- ``nullpool`` (default): creates a new connection per request; for pgbouncer
  transaction pooling where the infrastructure pooler manages connection limits.
- ``queuepool`` (explicit opt-in): uses SQLAlchemy's QueuePool with
  ``search_pool_size``/``search_max_overflow`` for local development and
  environments without pgbouncer.

All queries built on top of this session must be parameterized (no string
interpolation of user input into SQL).

Connection-pool notes:
- NullPool (default) ignores pool limits; connection limiting is delegated to the
  infrastructure pooler (pgbouncer/Supavisor).
- QueuePool (opt-in) enforces ``pool_size`` and ``max_overflow`` limits locally.
- Each search session executes ``SET TRANSACTION READ ONLY`` so the search path can
  never write, even if credentials are misconfigured.
- Statement timeouts are applied via ``command_timeout`` in connect_args.
- Prepared statement cache is disabled (``statement_cache_size=0``) for pgbouncer
  transaction-mode compatibility.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool, AsyncAdaptedQueuePool

from jobindex.settings import get_search_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_search_engine() -> AsyncEngine:
    """Get or create the read-only search engine.

    Fails closed when `JOBINDEX_SEARCH_DATABASE_URL` is not configured.
    """
    global _engine
    if _engine is None:
        settings = get_search_settings()
        database_url = settings.require_search_database_url()
        pool_class = settings.require_search_pool_class()

        if pool_class == "nullpool":
            poolclass: type[NullPool] | type[AsyncAdaptedQueuePool] = NullPool
            pool_kwargs = {}
        else:
            poolclass = AsyncAdaptedQueuePool
            pool_kwargs = {
                "pool_size": settings.search_pool_size,
                "max_overflow": settings.search_max_overflow,
            }

        _engine = create_async_engine(
            database_url,
            poolclass=poolclass,
            pool_pre_ping=True,
            **pool_kwargs,
            connect_args={
                "timeout": settings.search_connect_timeout_s,
                "command_timeout": settings.search_statement_timeout_s,
                "statement_cache_size": 0,  # pgbouncer transaction-mode compatibility
            },
        )
    return _engine


def get_search_session_factory() -> async_sessionmaker[AsyncSession]:
    """Get or create the read-only search session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_search_engine(),
            expire_on_commit=False,
            class_=AsyncSession,
        )
    return _session_factory


@asynccontextmanager
async def get_search_session() -> AsyncIterator[AsyncSession]:
    """Yield a short-lived read-only search session.

    Each call opens a fresh connection from the pool; the session executes
    ``SET TRANSACTION READ ONLY`` before yielding, so the search path can never
    write. The session and its transaction are short-lived and closed on exit.
    Intended for one public search request per session.
    """
    async with get_search_session_factory()() as session:
        # Enforce read-only at the transaction level so the search path can never
        # mutate data, even if credentials are misconfigured.
        await session.execute(text("SET TRANSACTION READ ONLY"))
        try:
            yield session
        finally:
            await session.close()


async def check_search_database() -> None:
    """Round-trip the search database. Raises on any failure; callers map to 503."""
    async with get_search_engine().connect() as connection:
        await connection.execute(text("SELECT 1"))


async def dispose_search_engine() -> None:
    """Dispose the global search engine (testing/cleanup use)."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


def create_test_search_engine() -> AsyncEngine:
    """Create a new search engine for testing (not stored globally)."""
    settings = get_search_settings()
    database_url = settings.require_search_database_url()
    pool_class = settings.require_search_pool_class()

    if pool_class == "nullpool":
        poolclass: type[NullPool] | type[AsyncAdaptedQueuePool] = NullPool
        pool_kwargs = {}
    else:
        poolclass = AsyncAdaptedQueuePool
        pool_kwargs = {
            "pool_size": settings.search_pool_size,
            "max_overflow": settings.search_max_overflow,
        }

    return create_async_engine(
        database_url,
        poolclass=poolclass,
        pool_pre_ping=False,
        **pool_kwargs,
        connect_args={
            "timeout": settings.search_connect_timeout_s,
            "command_timeout": settings.search_statement_timeout_s,
            "statement_cache_size": 0,
        },
    )


def create_test_search_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create a search session factory for testing."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
