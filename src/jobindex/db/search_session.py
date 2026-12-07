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
- Each search transaction begins ``READ ONLY`` at ``REPEATABLE READ`` so the
  search path can never write, even if credentials are misconfigured, and one
  request attempt observes one database snapshot across source resolution,
  candidate selection and hydration.
- Statement timeouts are applied via ``command_timeout`` in connect_args.
- Prepared statement cache is disabled (``statement_cache_size=0``) for pgbouncer
  transaction-mode compatibility.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import AsyncAdaptedQueuePool, NullPool

from jobindex.settings import get_search_settings, get_settings, validate_hosted_dsn

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None

# One read-only snapshot per search attempt: REPEATABLE READ keeps source
# resolution, candidate selection and hydration on the same database
# snapshot (Q27's two-statement relevance fetch relies on this), while
# postgresql_readonly makes the transaction incapable of writes.
_SEARCH_EXECUTION_OPTIONS = {
    "postgresql_readonly": True,
    "isolation_level": "REPEATABLE READ",
}


def get_search_engine() -> AsyncEngine:
    """Get or create the read-only search engine.

    Fails closed when `JOBINDEX_SEARCH_DATABASE_URL` is not configured.
    """
    global _engine
    if _engine is None:
        settings = get_search_settings()
        database_url = settings.require_search_database_url()
        validate_hosted_dsn(database_url, environment=get_settings().environment)
        pool_class = settings.require_search_pool_class()

        if pool_class == "nullpool":
            poolclass: type[NullPool] | type[AsyncAdaptedQueuePool] = NullPool
            pool_kwargs = {}
        else:
            poolclass = AsyncAdaptedQueuePool
            pool_kwargs = {
                "pool_size": settings.search_pool_size,
                "max_overflow": settings.search_max_overflow,
                # Bound pool wait by the shared search deadline budget
                # instead of SQLAlchemy's 30 s default.
                "pool_timeout": settings.search_deadline_budget_s,
            }

        _engine = create_async_engine(
            database_url,
            poolclass=poolclass,
            pool_pre_ping=settings.search_pool_pre_ping,
            pool_recycle=settings.search_pool_recycle_s,
            # BEGIN ... READ ONLY at REPEATABLE READ: enforced at
            # transaction start, saving a separate SET TRANSACTION trip.
            execution_options=_SEARCH_EXECUTION_OPTIONS,
            **pool_kwargs,
            connect_args={
                "timeout": settings.search_connect_timeout_s,
                "command_timeout": settings.search_statement_timeout_s,
                # asyncpg native statement cache off. NOTE: SQLAlchemy's
                # dialect-level prepared_statement_cache_size (default 100)
                # still caches named prepared statements per connection;
                # transaction-mode pooling additionally requires
                # prepared_statement_cache_size=0 (measured cost ~+150 ms
                # p50 at 20 ms RTT). Session-mode/dedicated pooling does not.
                "statement_cache_size": 0,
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

    Each call opens a fresh connection from the pool; the transaction begins
    read-only at REPEATABLE READ, so the search path can never write and one
    attempt observes one snapshot. The session and its transaction are
    short-lived and closed on exit. Intended for one public search request
    per session.
    """
    async with get_search_session_factory()() as session:
        # Read-only + snapshot isolation are enforced by the engine's
        # execution options at BEGIN, so the search path can never mutate
        # data, even if credentials are misconfigured.
        try:
            yield session
        finally:
            await session.close()


def _is_disconnect_error(exc: BaseException) -> bool:
    """True for disconnect-class failures safe to retry on a fresh connection.

    Statement timeouts and other query errors are NOT disconnects: retrying
    them would amplify load against the original request deadline.
    """
    from sqlalchemy.exc import DBAPIError

    if isinstance(exc, DBAPIError) and exc.connection_invalidated:
        return True
    name = type(exc).__name__
    if name in {
        "ConnectionDoesNotExistError",
        "InterfaceError",
        "PostgresConnectionError",
        "ConnectionFailureError",
        "CannotConnectNowError",
    }:
        return True
    return isinstance(exc, (ConnectionError, BrokenPipeError, EOFError))


async def run_readonly_with_retry(
    operation: Any, *, first_session: Any | None = None
) -> Any:
    """Run a read-only search operation with bounded disconnect retry.

    ``operation(session)`` must perform the complete read-only operation,
    including any authorization (approved-source) resolution, so a retry
    re-resolves on its fresh session instead of reusing stale state.

    On a disconnect-class failure the whole operation restarts on a fresh
    session (fresh connection and transaction state) — never a statement
    retry inside a broken transaction. Retries are bounded by
    ``search_read_retries`` (0 or 1; settings validation rejects other
    values) and by one shared monotonic deadline
    (``search_deadline_budget_s``) covering pool acquisition, connection
    establishment, the operation itself and retry handling: a retry
    never resets the request budget. The deadline also bounds the
    zero-retry configuration: callers must route every search database
    operation through this helper, not only retried ones. Statement
    timeouts, deadline exhaustion, permission/validation failures and
    caller cancellation are never retried.

    Deadline semantics, stated precisely (Q27-R01/R02): the deadline
    bounds when cancellation is *initiated*, not a strict wall-clock
    guarantee. Cancelling an in-flight statement requires a backend
    cancel round-trip, so the observed exit can exceed the budget by
    the cancel-propagation time (measured ~0.7 s beyond a 1 s budget
    during a JIT-heavy 500K relevance statement; typically far less).
    No retry, fallback or cleanup path resets or extends the budget,
    and the per-statement ``command_timeout`` remains the hard bound
    on any single statement.

    ``first_session`` (the route's injected session) is used for the
    first attempt only and is not closed here; its owner closes it.
    That close (rollback + pool checkin) runs in the route dependency
    after the response is built, so it cannot delay the response; it
    is bounded by ``command_timeout`` and, after a cancellation, by
    the same cancel propagation. A cancelled connection is invalidated
    by the pool rather than reused. Retry attempts always open fresh
    sessions via ``get_search_session``, whose close runs inside this
    helper's deadline scope.
    """
    settings = get_search_settings()
    retries = settings.search_read_retries
    if retries not in (0, 1):  # settings validation normally enforces this
        raise ValueError("search_read_retries must be 0 or 1")
    loop = asyncio.get_running_loop()
    deadline = loop.time() + settings.search_deadline_budget_s
    last_exc: BaseException | None = None
    for attempt in range(1 + retries):
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise TimeoutError(
                "search deadline exceeded before retry"
            ) from last_exc
        try:
            async with asyncio.timeout(remaining):
                if attempt == 0 and first_session is not None:
                    return await operation(first_session)
                async with get_search_session() as session:
                    return await operation(session)
        except TimeoutError:
            # Per-statement timeout or shared-deadline exhaustion.
            raise
        except Exception as exc:
            last_exc = exc
            if not _is_disconnect_error(exc):
                raise
    assert last_exc is not None
    raise last_exc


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
            "pool_timeout": settings.search_deadline_budget_s,
        }

    return create_async_engine(
        database_url,
        poolclass=poolclass,
        pool_pre_ping=False,
        execution_options=_SEARCH_EXECUTION_OPTIONS,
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
