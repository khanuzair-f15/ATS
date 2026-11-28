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
    rejected requests.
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


class SharedServerlessRateLimiter(RateLimiter):
    """Placeholder for a shared, serverless-safe rate limiter.

    Not implemented: a compliant shared rate limiter requires additional
    infrastructure configuration or migrations (e.g. Supabase-backed
    counter tables) that are outside this repository. Instantiating
    this class raises ``NotImplementedError`` until the dependency is
    provisioned and the implementation is written against it.
    """

    def __init__(self) -> None:
        raise NotImplementedError(
            "Shared serverless rate limiter is not implemented. "
            "Production rate limiting requires a shared backend (Supabase) "
            "and separate approval; see the API README. "
            "Use InMemoryRateLimiter for local development and offline tests only."
        )

    def check(self, key: str) -> RateLimitResult:  # pragma: no cover - unreachable
        raise NotImplementedError("Shared serverless rate limiter is not implemented")

    def record(self, key: str) -> None:  # pragma: no cover - unreachable
        raise NotImplementedError("Shared serverless rate limiter is not implemented")

    def reset(self, key: str) -> None:  # pragma: no cover - unreachable
        raise NotImplementedError("Shared serverless rate limiter is not implemented")


# Default limiter used when no explicit limiter is configured.
# In-memory: fine for dev/offline tests, NOT production-safe across serverless.
DEFAULT_LIMITER = InMemoryRateLimiter()


def get_rate_limiter() -> RateLimiter:
    """Hosted entrypoint: no shared limiter has been approved."""
    from jobindex.api.errors import ServiceUnavailableError

    raise ServiceUnavailableError("Shared search rate limiter unavailable.", retry_after=60)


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
    "RateLimitResult",
    "RateLimiter",
    "SharedServerlessRateLimiter",
    "get_rate_limiter",
]
