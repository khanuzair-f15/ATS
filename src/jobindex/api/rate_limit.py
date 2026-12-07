"""Rate-limiting interface for the public search API.

The OpenAPI contract requires rate limiting on ``GET /v1/jobs``,
``GET /v1/jobs/{id}``, ``GET /v1/sources`` and ``GET /v1/coverage``,
with ``429 Too Many Requests`` and ``Retry-After``. The contract also
requires production enforcement to work across serverless instances;
an in-memory counter alone is insufficient.

Local development requires JOBINDEX_SEARCH_LIMITER_MODE=local. Hosted
deployments fail closed until an atomic Supabase-backed limiter is approved.

Rate-limit thresholds (limit, window, Retry-After) are operational
concerns to be set at deployment time; ADR 0006 §7 §8 leaves them
unset.
"""

from __future__ import annotations

import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class RateLimitResult:
    """Result of a rate-limit check."""

    allowed: bool
    limit: int
    remaining: int
    reset_seconds: int  # Unix seconds until the window resets
    retry_after: int | None = None  # Seconds to wait when not allowed


class RateLimiter(ABC):
    """Abstract rate limiter.

    ``check(key)`` returns whether a request is allowed and the current
    quota state, without recording the request. ``record(key)`` records
    a permitted request. The two-phase check/record avoids recording
    rejected requests. ``acquire(key)`` is the route-facing operation:
    check and record as one step (atomic for shared backends).
    """

    @abstractmethod
    def check(self, key: str) -> RateLimitResult:
        """Check whether ``key`` may make a request right now."""

    @abstractmethod
    def record(self, key: str) -> None:
        """Record a permitted request for ``key``."""

    @abstractmethod
    def reset(self, key: str) -> None:
        """Reset the quota for ``key`` (testing only)."""

    async def acquire(self, key: str) -> RateLimitResult:
        """Check and record one request; returns the quota decision."""
        result = self.check(key)
        if result.allowed:
            self.record(key)
        return result


class InMemoryRateLimiter(RateLimiter):
    """Token-bucket rate limiter backed by a per-process dictionary.

    NOT production-ready across serverless instances: each process has
    its own counter, so a client can multiply its allowance by the
    number of instances. Suitable for local development and offline
    tests only. Use a shared backend (Supabase) in production.
    """

    def __init__(self, limit: int = 60, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        # key -> [window_start, count]
        self._buckets: dict[str, list[float | int]] = {}

    def check(self, key: str) -> RateLimitResult:
        now = time.time()
        bucket = self._buckets.get(key)
        if bucket is None or now - bucket[0] >= self.window_seconds:
            # New window
            reset = int(now) + self.window_seconds
            self._buckets[key] = [now, 0]
            return RateLimitResult(
                allowed=True,
                limit=self.limit,
                remaining=self.limit - 1,
                reset_seconds=reset,
            )
        window_start, count = bucket
        reset = int(window_start) + self.window_seconds
        remaining = max(0, self.limit - count)
        if remaining <= 0:
            return RateLimitResult(
                allowed=False,
                limit=self.limit,
                remaining=0,
                reset_seconds=reset,
                retry_after=max(1, reset - int(now)),
            )
        return RateLimitResult(
            allowed=True,
            limit=self.limit,
            remaining=int(remaining) - 1,
            reset_seconds=reset,
        )

    def record(self, key: str) -> None:
        bucket = self._buckets.get(key)
        if bucket is None:
            self._buckets[key] = [time.time(), 1]
            return
        bucket[1] = int(bucket[1]) + 1

    def reset(self, key: str) -> None:
        self._buckets.pop(key, None)


class PostgresRateLimiter(RateLimiter):
    """Shared fixed-window rate limiter backed by PostgreSQL.

    One atomic upsert per request against ``search_rate_limit_bucket``
    (migration 0021), so the limit holds across serverless instances.
    Uses its own least-privilege connection
    (``JOBINDEX_SEARCH_LIMITER_DATABASE_URL``); the read-only search
    credentials are never used for writes. Rejected requests also
    increment the window counter (standard atomic-limiter semantics).
    Any backend failure raises ``ServiceUnavailableError``: the hosted
    search path fails closed rather than running unlimited.
    """

    def __init__(
        self,
        database_url: str,
        limit: int = 60,
        window_seconds: int = 60,
    ) -> None:
        from sqlalchemy.ext.asyncio import create_async_engine
        from sqlalchemy.pool import NullPool

        from jobindex.settings import get_settings, validate_hosted_dsn

        validate_hosted_dsn(database_url, environment=get_settings().environment)
        self.limit = limit
        self.window_seconds = window_seconds
        self._engine = create_async_engine(
            database_url,
            poolclass=NullPool,
            connect_args={"timeout": 3, "command_timeout": 5},
        )

    async def acquire(self, key: str) -> RateLimitResult:
        from sqlalchemy import text
        from sqlalchemy.exc import SQLAlchemyError

        from jobindex.api.errors import ServiceUnavailableError

        window = self.window_seconds
        statement = text(
            """
            INSERT INTO search_rate_limit_bucket AS b (key, window_start, count)
            VALUES (
                :key,
                to_timestamp(floor(extract(epoch from now()) / :window) * :window),
                1
            )
            ON CONFLICT (key) DO UPDATE SET
                window_start = CASE
                    WHEN b.window_start
                        < to_timestamp(floor(extract(epoch from now()) / :window) * :window)
                    THEN to_timestamp(floor(extract(epoch from now()) / :window) * :window)
                    ELSE b.window_start
                END,
                count = CASE
                    WHEN b.window_start
                        < to_timestamp(floor(extract(epoch from now()) / :window) * :window)
                    THEN 1
                    ELSE b.count + 1
                END
            RETURNING count, extract(epoch from window_start)::bigint AS window_epoch
            """
        )
        try:
            async with self._engine.begin() as connection:
                row = (
                    await connection.execute(statement, {"key": key, "window": window})
                ).mappings().one()
                if int(row["count"]) == 1:
                    # Opportunistic cleanup of expired windows (bounded:
                    # runs once per key per window).
                    await connection.execute(
                        text(
                            "DELETE FROM search_rate_limit_bucket "
                            "WHERE window_start < now() - make_interval(secs => :keep)"
                        ),
                        {"keep": window * 2},
                    )
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            raise ServiceUnavailableError(
                "Shared search rate limiter unavailable.", retry_after=60
            ) from exc
        count = int(row["count"])
        reset = int(row["window_epoch"]) + window
        allowed = count <= self.limit
        return RateLimitResult(
            allowed=allowed,
            limit=self.limit,
            remaining=max(0, self.limit - count),
            reset_seconds=reset,
            retry_after=None if allowed else max(1, reset - int(time.time())),
        )

    def check(self, key: str) -> RateLimitResult:  # pragma: no cover - async-only backend
        raise NotImplementedError("PostgresRateLimiter is async-only; use acquire()")

    def record(self, key: str) -> None:  # pragma: no cover - async-only backend
        raise NotImplementedError("PostgresRateLimiter is async-only; use acquire()")

    def reset(self, key: str) -> None:  # pragma: no cover - async-only backend
        raise NotImplementedError("PostgresRateLimiter is async-only; use acquire()")

    async def dispose(self) -> None:
        await self._engine.dispose()


# Default limiter used when no explicit limiter is configured.
# In-memory: fine for dev/offline tests, NOT production-safe across serverless.
DEFAULT_LIMITER = InMemoryRateLimiter()


_shared_limiter: PostgresRateLimiter | None = None


def get_rate_limiter() -> RateLimiter:
    """Hosted entrypoint: shared Postgres limiter when configured.

    Fails closed when ``JOBINDEX_SEARCH_LIMITER_DATABASE_URL`` is not
    configured; hosted search never runs with per-process limits.
    """
    global _shared_limiter
    from jobindex.api.errors import ServiceUnavailableError
    from jobindex.settings import get_search_settings

    settings = get_search_settings()
    url = (getattr(settings, "search_limiter_database_url", None) or "").strip()
    if not url:
        raise ServiceUnavailableError("Shared search rate limiter unavailable.", retry_after=60)
    if _shared_limiter is None:
        try:
            _shared_limiter = PostgresRateLimiter(
                url,
                limit=int(getattr(settings, "search_rate_limit", 60)),
                window_seconds=int(getattr(settings, "search_rate_window_s", 60)),
            )
        except ValueError:
            # SEC-03: hosted DSN misconfiguration fails closed as 503,
            # never as an unhandled 500.
            raise ServiceUnavailableError(
                "Shared search rate limiter unavailable.", retry_after=60
            ) from None
    return _shared_limiter


def get_local_rate_limiter() -> RateLimiter:
    """Use process-local limits only on an explicitly opted-in development host."""
    from jobindex.api.errors import ServiceUnavailableError

    deployment_keys = ("VERCEL", "VERCEL_ENV", "VERCEL_URL", "VERCEL_TARGET_ENV")
    if (os.getenv("JOBINDEX_SEARCH_LIMITER_MODE") != "local"
            or any(os.getenv(key) for key in deployment_keys)
            or os.getenv("NODE_ENV") == "production"):
        raise ServiceUnavailableError("Shared search rate limiter unavailable.", retry_after=60)
    return DEFAULT_LIMITER


__all__ = [
    "DEFAULT_LIMITER",
    "InMemoryRateLimiter",
    "PostgresRateLimiter",
    "RateLimitResult",
    "RateLimiter",
    "get_rate_limiter",
]
