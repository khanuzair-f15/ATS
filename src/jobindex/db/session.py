"""Async engine and session factory.

Production: uses global singleton engine for the process.
Testing: creates per-test engines via fixtures in tests/conftest.py.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from jobindex.settings import get_settings, validate_hosted_dsn

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    """Get or create the global async engine (production use only)."""
    global _engine
    if _engine is None:
        settings = get_settings()
        validate_hosted_dsn(settings.database_url, environment=settings.environment)
        _engine = create_async_engine(
            settings.database_url,
            pool_pre_ping=True,
            connect_args={"timeout": 3},
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Get or create the global session factory (production use only)."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _session_factory


async def get_session() -> AsyncIterator[AsyncSession]:
    """Get a session using the global factory (production use only).

    Engine misconfiguration (SEC-03 DSN assertion) fails closed as
    503, never as an unhandled 500.
    """
    try:
        factory = get_session_factory()
    except ValueError:
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="database unavailable",
        ) from None
    async with factory() as session:
        yield session


_readiness_engine: AsyncEngine | None = None


def _get_readiness_engine() -> AsyncEngine:
    """Engine for the readiness probe.

    Uses the least-privilege readiness DSN when configured (M-F4);
    otherwise falls back to the operational engine so local/dev setups
    without the dedicated role keep working. The fallback never widens
    hosted posture: hosted configuration sets the readiness DSN.
    """
    global _readiness_engine
    settings = get_settings()
    if not settings.readiness_database_url:
        return get_engine()
    if _readiness_engine is None:
        _readiness_engine = create_async_engine(
            settings.readiness_database_url,
            pool_pre_ping=True,
            connect_args={"timeout": 3},
        )
    return _readiness_engine


async def check_database() -> None:
    """Round-trip the database. Raises on any failure; callers map that to 503."""
    async with _get_readiness_engine().connect() as connection:
        await connection.execute(text("SELECT 1"))


async def dispose_engine() -> None:
    """Dispose the global engine (testing/cleanup use)."""
    global _engine, _session_factory, _readiness_engine
    if _engine is not None:
        await _engine.dispose()
    if _readiness_engine is not None:
        await _readiness_engine.dispose()
    _engine = None
    _session_factory = None
    _readiness_engine = None


def create_test_engine() -> AsyncEngine:
    """Create a new engine for testing (not stored globally)."""
    settings = get_settings()
    from sqlalchemy.ext.asyncio import create_async_engine
    return create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        connect_args={"timeout": 10},
    )


def create_test_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create a session factory for testing."""
    from sqlalchemy.ext.asyncio import async_sessionmaker
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)