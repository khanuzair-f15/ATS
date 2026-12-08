"""Shared HTTP client and execution context for connectors.

This module provides:
- `ConnectorContext`: Async context manager owning an `httpx.AsyncClient` with
  configured timeouts, connection pooling, retry policies, rate limiting, and
  structured logging.
- `RateLimiter`: Token-bucket rate limiter with per-host concurrency control.
- `classify_error`: Centralized error classification mapping to `ErrorClass`.
- `RedactingFilter`: Logging filter that redacts secrets from log records.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx
import tenacity
from tenacity import (
    after_log,
    before_sleep_log,
    wait_exponential_jitter,
)

from jobindex import runtime_trace as diag
from jobindex.connectors.base import Tenant
from jobindex.db.enums import ErrorClass
from jobindex.settings import get_settings

# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------

DEFAULT_MAX_CONCURRENCY_PER_HOST = 1
DEFAULT_REQUEST_JITTER_MS = 250
DEFAULT_HTTP_TIMEOUT_S = 20.0
# Attempt limits are TOTAL attempts (initial try + retries), never
# "retries after the first try" (PERF-2026-12-07-03).
DEFAULT_MAX_ATTEMPTS = 3
# Optional detail enrichment gets one total attempt by default: a detail
# failure keeps the listing posting, so retrying it only burns budget.
DEFAULT_DETAIL_MAX_ATTEMPTS = 1

# Persistence reserve (PERF-2026-12-07-02): time held back from optional
# enrichment so listing persistence + commit + worker finalize fit inside
# the task deadline. Measured basis (disposable PG16, 2026-12-07):
# persist 140 jobs 0.78s + commit 0.10s; ~1500-posting ingest ~8.6s total.
# Base covers finalize/queue writes; per-posting covers persist+commit.
PERSIST_RESERVE_BASE_S = 1.5
PERSIST_RESERVE_PER_POSTING_S = 0.008
# Allowance for one detail HTTP round trip when deriving the detail
# budget; limiter pacing dominates at low source rates.
DETAIL_REQUEST_ALLOWANCE_S = 1.0


def persistence_reserve_s(postings: int) -> float:
    """Seconds to reserve for persistence/finalize before optional work."""
    return PERSIST_RESERVE_BASE_S + PERSIST_RESERVE_PER_POSTING_S * max(0, postings)


class DeadlineExceeded(Exception):
    """The task's monotonic deadline cannot accommodate this operation.

    Raised instead of sleeping or sending past the deadline. Ingestion
    treats it as a budget stop (resumable for listings, keep-the-listing
    for optional details), never as an upstream failure.
    """


@dataclass
class DetailCounters:
    """Optional-detail accounting for one ingestion run (PERF-2026-12-07-03).

    attempted: detail calls started. succeeded: detail applied.
    failed: attempted but not applied (error or invalid detail).
    skipped: eligible postings not attempted because enrichment stopped
    (e.g. upstream 429). deadline_deferred: eligible postings not
    attempted because the deadline/reserve left no room.
    """

    attempted: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    deadline_deferred: int = 0
    retry_after_seconds: float | None = None


def derive_detail_budget(
    *,
    now: float,
    deadline: float,
    reserve_s: float,
    allowance_s: float,
    rate_per_second: float,
    available_tokens: float,
    burst: float,
    cap: int,
) -> int:
    """How many sequential detail calls fit before ``deadline - reserve``.

    Simulates token refill (including refill during each request's
    allowance) so the budget reflects limiter state, not only the
    configured rate. The per-call deadline checks in the detail loop
    remain the hard guarantee; this derivation avoids starting calls
    that cannot finish.
    """
    if cap <= 0 or rate_per_second <= 0:
        return 0
    horizon = deadline - reserve_s
    tokens = min(burst, available_tokens)
    t = now
    count = 0
    while count < cap:
        wait = 0.0 if tokens >= 1 else (1.0 - tokens) / rate_per_second
        finish = t + wait + allowance_s
        if finish > horizon:
            break
        tokens = min(burst, tokens + (wait + allowance_s) * rate_per_second) - 1.0
        t = finish
        count += 1
    return count

# Secret patterns to redact from URLs and headers
SENSITIVE_QUERY_PARAMS = re.compile(
    r"(token|key|secret|api_key|auth|password|access_token|refresh_token)",
    re.IGNORECASE,
)
SENSITIVE_HEADERS = {
    "authorization",
    "cookie",
    "set-cookie",
    "x-api-key",
    "x-auth-token",
    "proxy-authorization",
}

# -----------------------------------------------------------------------------
# Rate Limiter
# -----------------------------------------------------------------------------


@dataclass
class RateLimitConfig:
    """Rate limit configuration for a specific host or connector."""
    requests_per_second: float = 0.5  # Default from source.rate_limit_rps
    max_concurrency: int = 1
    burst_allowance: int = 1  # Token bucket burst capacity


class TokenBucket:
    """Token bucket rate limiter for a single host.

    Refill invariant (PERF-2026-12-07-04): a caller's wait never counts
    as refill for the next caller. Tokens may go negative (debt): each
    caller reserves its token under the lock, then sleeps for its own
    debt outside the lock, so sequential and concurrent callers are
    spaced exactly ``1 / rate`` apart after the initial burst. A
    cancelled wait keeps its reservation (the slot is consumed), which
    can only ever slow the aggregate rate, never exceed it.
    """

    def __init__(self, rate_per_second: float, burst: int = 1):
        self.rate = rate_per_second
        self.burst = max(1, burst)
        self._tokens = float(self.burst)
        self._last_update = time.monotonic()
        self._lock = asyncio.Lock()

    def _refilled_tokens(self, now: float) -> float:
        return min(self.burst, self._tokens + (now - self._last_update) * self.rate)

    def available_tokens(self) -> float:
        """Tokens available right now (snapshot estimate, consumes nothing)."""
        return self._refilled_tokens(time.monotonic())

    async def take(self, deadline: float | None = None) -> None:
        """Take a token, waiting if necessary.

        With ``deadline`` (monotonic), raises :class:`DeadlineExceeded`
        without consuming a token when the wait would end after it.
        """
        async with self._lock:
            now = time.monotonic()
            self._tokens = self._refilled_tokens(now)
            self._last_update = now
            self._tokens -= 1
            if self._tokens >= 0:
                return
            wait_time = -self._tokens / self.rate
            if deadline is not None and now + wait_time > deadline:
                self._tokens += 1  # not consumed: the slot stays for others
                raise DeadlineExceeded("rate-limit wait exceeds deadline")
        await asyncio.sleep(wait_time)


class HostRateLimiter:
    """Per-host rate limiter with concurrency control."""

    def __init__(self, default_config: RateLimitConfig | None = None):
        self.default_config = default_config or RateLimitConfig()
        self._buckets: dict[str, TokenBucket] = {}
        self._semaphores: dict[str, asyncio.Semaphore] = {}
        self._lock = asyncio.Lock()

    def _get_host(self, url: str) -> str:
        """Extract host from URL."""
        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}"

    async def _get_bucket(self, host: str, config: RateLimitConfig) -> TokenBucket:
        async with self._lock:
            if host not in self._buckets:
                self._buckets[host] = TokenBucket(
                    config.requests_per_second,
                    config.burst_allowance,
                )
            return self._buckets[host]

    async def _get_semaphore(self, host: str, max_concurrency: int) -> asyncio.Semaphore:
        async with self._lock:
            if host not in self._semaphores:
                self._semaphores[host] = asyncio.Semaphore(max_concurrency)
            return self._semaphores[host]

    @asynccontextmanager
    async def acquire(
        self,
        url: str,
        config: RateLimitConfig | None = None,
        deadline: float | None = None,
    ) -> AsyncIterator[None]:
        """Acquire rate limit slot for a request to the given URL."""
        effective_config = config or self.default_config
        host = self._get_host(url)

        bucket = await self._get_bucket(host, effective_config)
        semaphore = await self._get_semaphore(host, effective_config.max_concurrency)

        await bucket.take(deadline)
        async with semaphore:
            # Apply jitter after acquiring semaphore but before request
            if effective_config.requests_per_second > 0:
                jitter_ms = get_settings().request_jitter_ms
                if jitter_ms > 0:
                    # Jitter is for politeness, not security; random is acceptable here
                    jitter_s = random.uniform(0, jitter_ms / 1000.0)  # noqa: S311
                    if deadline is not None:
                        jitter_s = min(jitter_s, max(0.0, deadline - time.monotonic()))
                    await asyncio.sleep(jitter_s)
            if deadline is not None and time.monotonic() >= deadline:
                raise DeadlineExceeded("deadline exceeded before request")

            try:
                yield
            finally:
                pass  # Semaphore released automatically

    async def bucket_snapshot(
        self, url: str, config: RateLimitConfig | None = None
    ) -> tuple[float, float, float]:
        """(available_tokens, rate_per_second, burst) for the URL's host bucket."""
        effective_config = config or self.default_config
        bucket = await self._get_bucket(self._get_host(url), effective_config)
        return bucket.available_tokens(), bucket.rate, float(bucket.burst)


class RateLimiter:
    """Global rate limiter managing per-host limiters."""

    def __init__(self) -> None:
        self._limiters: dict[str, HostRateLimiter] = {}
        self._default_config = RateLimitConfig()
        self._lock = asyncio.Lock()

    def configure_host(self, host: str, config: RateLimitConfig) -> None:
        """Configure rate limit for a specific host.

        Pre-creates a HostRateLimiter for the given host with the specified
        configuration. Subsequent calls to acquire() for this host will use
        the pre-configured limiter.

        The assignment is synchronous (WS2 D10): this method never awaits,
        so the configured limiter is installed before configure_host returns
        and cannot race the first acquire() on the event loop. Replacing a
        limiter that an in-flight acquire() already captured is safe: that
        acquire keeps its reference and finishes under the old bucket.
        """

        self._limiters[host] = HostRateLimiter(config)

    def configure_source(
        self,
        source_id: str,
        rate_limit_rps: float,
        max_concurrency: int,
    ) -> RateLimitConfig:
        """Create a RateLimitConfig from source settings."""
        return RateLimitConfig(
            requests_per_second=max(0.1, rate_limit_rps),
            max_concurrency=max(1, max_concurrency),
            burst_allowance=max(1, int(rate_limit_rps * 2)),  # Allow 2 seconds burst
        )

    @asynccontextmanager
    async def acquire(
        self,
        url: str,
        config: RateLimitConfig | None = None,
        deadline: float | None = None,
    ) -> AsyncIterator[None]:
        """Acquire rate limit for a URL using the default limiter."""
        host = self._get_host(url)
        async with self._lock:
            if host not in self._limiters:
                self._limiters[host] = HostRateLimiter(config or self._default_config)
            limiter = self._limiters[host]
        async with limiter.acquire(url, config, deadline):
            yield

    async def bucket_snapshot(
        self, url: str, config: RateLimitConfig | None = None
    ) -> tuple[float, float, float]:
        """(available_tokens, rate_per_second, burst) for the URL's host bucket."""
        host = self._get_host(url)
        async with self._lock:
            if host not in self._limiters:
                self._limiters[host] = HostRateLimiter(config or self._default_config)
            limiter = self._limiters[host]
        return await limiter.bucket_snapshot(url, config)

    def _get_host(self, url: str) -> str:
        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}"


# -----------------------------------------------------------------------------
# Error Classification
# -----------------------------------------------------------------------------


class AccessRestricted(httpx.HTTPError):
    """The upstream explicitly challenged or denied public access."""


def check_access_restriction(response: httpx.Response) -> None:
    """Recognize challenge responses before treating their HTML as a parser failure."""
    prefix = response.content[:65536].strip().lower()
    if response.headers.get("cf-mitigated", "").lower() == "challenge" or (
        prefix.startswith(b"<") and any(marker in prefix for marker in (
            b"captcha", b"/cdn-cgi/challenge-platform/", b"verify you are human",
            b"access denied", b"just a moment...", b"sign in to continue",
        ))
    ):
        raise AccessRestricted("Public access restricted")


class ConnectorParseError(ValueError):
    """A connector received a payload that violates its expected schema."""


def classify_error(exc: BaseException | None, response: httpx.Response | None = None) -> ErrorClass:
    """Classify an error or HTTP response into an ErrorClass.

    Args:
        exc: The exception that was raised, if any.
        response: The HTTP response, if available.

    Returns:
        ErrorClass enum value.
    """
    if isinstance(exc, AccessRestricted):
        return ErrorClass.BLOCKED
    if isinstance(exc, DeadlineExceeded):
        # Budget stop, not an upstream failure; ingestion handles it
        # before classification. Recorded as TRANSIENT if it ever
        # reaches a run record (retryable by a later task).
        return ErrorClass.TRANSIENT
    # No error case
    if exc is None and response is not None:
        if response.is_success:
            return ErrorClass.NONE
        if response.status_code == 429:
            return ErrorClass.RATE_LIMITED
        if response.status_code in (403, 401):
            return ErrorClass.BLOCKED
        if response.status_code in (404, 410):
            return ErrorClass.NOT_FOUND
        if 400 <= response.status_code < 500:
            return ErrorClass.PERMANENT
        if 500 <= response.status_code < 600:
            return ErrorClass.TRANSIENT
        return ErrorClass.PERMANENT

    # Exception-based classification
    if exc is None:
        return ErrorClass.NONE

    # httpx exceptions
    if isinstance(exc, httpx.TimeoutException):
        return ErrorClass.TRANSIENT
    if isinstance(exc, httpx.NetworkError):
        return ErrorClass.TRANSIENT
    if isinstance(exc, httpx.ProtocolError):
        return ErrorClass.PERMANENT

    # HTTP status errors (raised by response.raise_for_status())
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 429:
            return ErrorClass.RATE_LIMITED
        if status in (403, 401):
            return ErrorClass.BLOCKED
        if status in (404, 410):
            return ErrorClass.NOT_FOUND
        if 400 <= status < 500:
            return ErrorClass.PERMANENT
        if 500 <= status < 600:
            return ErrorClass.TRANSIENT
        return ErrorClass.PERMANENT

    # JSON/parsing errors
    if isinstance(exc, ConnectorParseError):
        return ErrorClass.PARSE
    if isinstance(exc, (ValueError, TypeError)) and "json" in str(exc).lower():
        return ErrorClass.PARSE
    # json.JSONDecodeError is a subclass of ValueError, but check explicitly
    try:
        import json
        if isinstance(exc, json.JSONDecodeError):
            return ErrorClass.PARSE
    except ImportError:
        pass

    # Default to transient for unknown errors (safe side)
    return ErrorClass.TRANSIENT


def is_retryable_error(error_class: ErrorClass) -> bool:
    """Determine if an error class is retryable."""
    return error_class in (
        ErrorClass.TRANSIENT,
        ErrorClass.RATE_LIMITED,
    )


# -----------------------------------------------------------------------------
# Secret Resolution (ADR 0005)
# -----------------------------------------------------------------------------


def resolve_secret(source_id: str) -> str | None:
    """Resolve a secret for a source by its ID.

    Per ADR 0005, secrets are resolved from:
    1. Environment variable: JOBINDEX_SECRET_<source_id_with_dashes_as_underscores>
    2. File: $JOBINDEX_SECRET_DIR/<source_id> (mode 0600)

    Args:
        source_id: UUID of the source.

    Returns:
        The secret string, or None if not found.
    """
    # Environment variable
    env_key = f"JOBINDEX_SECRET_{source_id.replace('-', '_')}"
    secret = os.environ.get(env_key)
    if secret:
        return secret

    # File-based secret
    secret_dir = os.environ.get("JOBINDEX_SECRET_DIR")
    if secret_dir:
        secret_path = os.path.join(secret_dir, source_id)
        try:
            with open(secret_path, encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            pass

    return None


def inject_secret_headers(headers: dict[str, str], secret: str | None) -> dict[str, str]:
    """Inject secret into headers if provided.

    This is a simple Bearer token injection. Connectors needing different
    auth schemes should handle it themselves using the resolved secret.
    """
    if secret:
        headers = dict(headers)  # Copy
        headers.setdefault("Authorization", f"Bearer {secret}")
    return headers


# -----------------------------------------------------------------------------
# Structured Logging with Redaction
# -----------------------------------------------------------------------------


class RedactingFilter(logging.Filter):
    """Logging filter that redacts sensitive information from log records."""

    # Patterns to redact in log messages
    # Matches sensitive query parameters: token=value, api_key=value, etc.
    # Handles both ?param=value and &param=value, and also bare param=value at start
    URL_SECRET_PATTERN = re.compile(
        r"([?&]?)(token|key|secret|api_key|auth|password|access_token|refresh_token)=([^&\s]+)",
        re.IGNORECASE,
    )
    # Matches sensitive headers: Authorization: value, Cookie: value, etc.
    # Matches header name, colon, optional whitespace, then the rest of the line/value
    HEADER_SECRET_PATTERN = re.compile(
        r"(Authorization|Cookie|Set-Cookie|X-Api-Key|X-Auth-Token|Proxy-Authorization):\s*(.+?)(?:\s*,\s*|\s*$)",
        re.IGNORECASE,
    )

    def filter(self, record: logging.LogRecord) -> bool:
        # Redact secrets in the log message
        if isinstance(record.msg, str):
            # Redact query parameters in URLs: keep the prefix (?&)param=, replace value
            record.msg = self.URL_SECRET_PATTERN.sub(r"\1\2=***REDACTED***", record.msg)
            # Redact sensitive headers: keep header name, replace value
            record.msg = self.HEADER_SECRET_PATTERN.sub(r"\1: ***REDACTED***", record.msg)

        # Redact in args if present
        if record.args:
            new_args = []
            for arg in record.args:
                if isinstance(arg, str):
                    arg = self.URL_SECRET_PATTERN.sub(r"\1\2=***REDACTED***", arg)
                    arg = self.HEADER_SECRET_PATTERN.sub(r"\1: ***REDACTED***", arg)
                new_args.append(arg)
            record.args = tuple(new_args)

        return True


def setup_connector_logging(logger_name: str = "jobindex.connectors") -> logging.Logger:
    """Set up a logger with redaction filter for connector operations."""
    logger = logging.getLogger(logger_name)
    if not any(isinstance(f, RedactingFilter) for f in logger.filters):
        logger.addFilter(RedactingFilter())
    return logger


@dataclass
class LogContext:
    """Structured logging context for a connector operation."""
    correlation_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    platform_key: str = ""
    tenant_key: str = ""
    source_id: str = ""
    operation: str = ""  # "list_page" | "fetch_detail"
    attempt: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "correlation_id": self.correlation_id,
            "platform_key": self.platform_key,
            "tenant_key": self.tenant_key,
            "source_id": self.source_id,
            "operation": self.operation,
            "attempt": self.attempt,
        }


# -----------------------------------------------------------------------------
# Retry Policy
# -----------------------------------------------------------------------------

# Maximum delay cap for Retry-After header (seconds)
MAX_RETRY_AFTER = 300  # 5 minutes


def parse_retry_after(value: str, *, now: datetime | None = None) -> float | None:
    """Parse HTTP Retry-After header value.

    Supports two formats per RFC 7231:
    1. Integer seconds: "120"
    2. HTTP-date: "Wed, 21 Oct 2015 07:28:00 GMT"

    Args:
        value: The Retry-After header value.

    Returns:
        Delay in seconds, or None if parsing fails.
    """
    value = value.strip()
    if not value:
        return None

    # Try integer seconds first
    try:
        seconds = int(value)
        return max(0.0, float(seconds))
    except ValueError:
        pass

    # Try HTTP-date format
    try:
        from email.utils import parsedate_to_datetime
        retry_date = parsedate_to_datetime(value)
        if retry_date is not None:
            now = now or datetime.now(UTC)
            delay = (retry_date - now).total_seconds()
            return max(0.0, delay)
    except (ValueError, TypeError):
        pass

    return None


def _get_retry_after_delay(exc: BaseException, max_delay: float = MAX_RETRY_AFTER) -> float | None:
    """Extract Retry-After delay from an HTTPStatusError exception.

    Args:
        exc: The exception to check for Retry-After header.
        max_delay: Maximum allowed delay in seconds.

    Returns:
        Delay in seconds if Retry-After is present and valid, None otherwise.
    """
    if not isinstance(exc, httpx.HTTPStatusError):
        return None

    if exc.response is None:
        return None

    retry_after = exc.response.headers.get("Retry-After")
    if not retry_after:
        return None

    delay = parse_retry_after(retry_after)
    if delay is None:
        return None

    # Cap at maximum allowed delay
    return min(delay, max_delay)


def create_retry_wait_strategy(
    base_wait: float = 1.0,
    max_wait: float = 30.0,
    jitter: float = 0.5,
    deadline_getter: Callable[[], float | None] | None = None,
) -> Callable[[tenacity.RetryCallState], float]:
    """Create a wait strategy that respects Retry-After header for 429 responses.

    For 429 responses with valid Retry-After header, uses the server-specified delay
    (capped at max_wait). For other retryable errors, uses exponential backoff with jitter.
    When a deadline getter is supplied, the wait is additionally capped
    at the remaining deadline so a retry never sleeps past it.
    """
    def wait_fn(retry_state: tenacity.RetryCallState) -> float:
        exc = retry_state.outcome.exception() if retry_state.outcome else None

        # Check for Retry-After on 429
        if isinstance(exc, httpx.HTTPStatusError) and exc.response is not None:
            if exc.response.status_code == 429:
                retry_after_delay = _get_retry_after_delay(exc)
                if retry_after_delay is not None:
                    wait = min(retry_after_delay, max_wait)
                    return _cap_wait_at_deadline(wait, deadline_getter)

        # Default: exponential backoff with jitter
        wait = wait_exponential_jitter(initial=base_wait, max=max_wait, jitter=jitter)(retry_state)
        return _cap_wait_at_deadline(wait, deadline_getter)

    return wait_fn


def _cap_wait_at_deadline(
    wait: float, deadline_getter: Callable[[], float | None] | None
) -> float:
    if deadline_getter is None:
        return wait
    deadline = deadline_getter()
    if deadline is None:
        return wait
    return min(wait, max(0.0, deadline - time.monotonic()))


def _stop_at_attempts_or_deadline(
    max_attempts: int, deadline_getter: Callable[[], float | None] | None
) -> Callable[[tenacity.RetryCallState], bool]:
    """Stop after ``max_attempts`` TOTAL attempts or at the deadline."""

    def stop_fn(retry_state: tenacity.RetryCallState) -> bool:
        if retry_state.attempt_number >= max_attempts:
            return True
        if deadline_getter is not None:
            deadline = deadline_getter()
            if deadline is not None and time.monotonic() >= deadline:
                return True
        return False

    return stop_fn


# Custom retry condition that uses our classifier
def retry_if_transient_or_rate_limited(retry_state: tenacity.RetryCallState) -> bool:
    """Tenacity retry condition using our error classifier."""
    if retry_state.outcome is None or retry_state.outcome.exception() is None:
        return False
    exc = retry_state.outcome.exception()
    if isinstance(exc, DeadlineExceeded):
        return False  # budget stop: never retry inside this task
    if getattr(exc, "stale_worker", False):
        return False  # claim fence lost (M19): never retry inside this task
    error_class = classify_error(exc)
    return is_retryable_error(error_class)


def create_connector_retry_policy(
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    base_wait: float = 1.0,
    max_wait: float = 30.0,
    jitter: float = 0.5,
    deadline_getter: Callable[[], float | None] | None = None,
    sleep: (
        Callable[[int | float], Awaitable[None]]
        | Callable[[int | float], None]
        | None
    ) = None,
) -> tenacity.AsyncRetrying:
    """Create a configured tenacity AsyncRetrying object for connector operations.

    ``max_attempts`` is the TOTAL attempt count (initial try + retries).
    Retries on:
    - Transient network errors (timeout, connection error)
    - HTTP 5xx errors
    - HTTP 429 (rate limited) - respects Retry-After header

    Does not retry on:
    - HTTP 4xx errors (except 429)
    - Parsing errors
    - DeadlineExceeded (budget stop)

    With ``deadline_getter``, retry waits are capped at the remaining
    deadline and retrying stops at the deadline.
    """
    retry_logger = logging.getLogger("jobindex.connectors.retry")
    return tenacity.AsyncRetrying(
        reraise=True,
        sleep=sleep or asyncio.sleep,
        stop=_stop_at_attempts_or_deadline(max(1, max_attempts), deadline_getter),
        wait=create_retry_wait_strategy(base_wait, max_wait, jitter, deadline_getter),
        retry=retry_if_transient_or_rate_limited,
        before_sleep=before_sleep_log(retry_logger, logging.WARNING),
        after=after_log(retry_logger, logging.INFO),
    )


# -----------------------------------------------------------------------------
# ConnectorContext
# -----------------------------------------------------------------------------


@dataclass
class ConnectorConfig:
    """Configuration for a ConnectorContext instance."""
    platform_key: str
    tenant: Tenant
    source_id: str
    rate_limit_config: RateLimitConfig | None = None
    # Distributed (PostgreSQL-backed) limiter, Gate 2: when set, every
    # request attempt and redirect hop is admitted against source /
    # host / platform (/ shared) quota domains instead of the
    # process-local limiter. Duck-typed (cloud.ratelimit.PgRateLimiter)
    # to avoid an import cycle; None keeps the legacy local limiter
    # for tests and one-off tooling.
    distributed_limiter: Any | None = None
    # TOTAL attempt limits (initial try + retries), PERF-2026-12-07-03.
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    # Optional detail operations (operation name ends with ".detail")
    # default to a single total attempt; see ConnectorContext.request.
    detail_max_attempts: int = DEFAULT_DETAIL_MAX_ATTEMPTS
    timeout_s: float | None = None
    custom_headers: dict[str, str] = field(default_factory=dict)
    detect_access_challenges: bool = False
    # Retry policy configuration
    retry_base_wait: float = 1.0
    retry_max_wait: float = 30.0
    retry_jitter: float = 0.5


class ConnectorContext:
    """Async context manager for connector HTTP operations.

    Manages:
    - httpx.AsyncClient lifecycle with connection pooling
    - Rate limiting per host
    - Retry policies with exponential backoff
    - Error classification
    - Structured logging with correlation IDs and secret redaction
    - Secret resolution per ADR 0005
    """

    def __init__(self, config: ConnectorConfig):
        self.config = config
        self._client: httpx.AsyncClient | None = None
        self._rate_limiter = RateLimiter()
        # Monotonic task deadline (PERF-2026-12-07-02). Ingestion sets
        # this before HTTP work; every request, limiter wait, retry wait
        # and HTTP timeout is bounded by it. None = unbounded (tests,
        # one-off tooling).
        self.deadline: float | None = None
        # Context-level retry policy carrying the sleep seam; per-request
        # policies are built with operation-specific attempt limits but
        # share this sleep callable.
        self._retry_policy = create_connector_retry_policy(
            max_attempts=config.max_attempts,
            base_wait=config.retry_base_wait,
            max_wait=config.retry_max_wait,
            jitter=config.retry_jitter,
            deadline_getter=self._deadline_getter,
        )
        self._log_context = LogContext(
            platform_key=config.platform_key,
            tenant_key=config.tenant.tenant_key,
            source_id=config.source_id,
        )
        self._logger = setup_connector_logging(f"jobindex.connectors.{config.platform_key}")

    def _deadline_getter(self) -> float | None:
        return self.deadline

    def _remaining_s(self) -> float | None:
        if self.deadline is None:
            return None
        return self.deadline - time.monotonic()

    def _check_deadline(self) -> None:
        remaining = self._remaining_s()
        if remaining is not None and remaining <= 0:
            raise DeadlineExceeded("task deadline exceeded")

    def _bounded_timeout(self) -> httpx.Timeout | None:
        """Per-request timeout bounded by the remaining deadline."""
        remaining = self._remaining_s()
        if remaining is None:
            return None
        if remaining <= 0:
            raise DeadlineExceeded("task deadline exceeded")
        base = self.config.timeout_s or get_settings().http_timeout_s
        budget = min(base, remaining)
        return httpx.Timeout(
            timeout=budget,
            connect=min(10.0, budget),
            read=budget,
            write=min(10.0, budget),
            pool=min(5.0, budget),
        )

    async def rate_snapshot(self, url: str) -> tuple[float, float, float]:
        """(available_tokens, rate_per_second, burst) for the URL's host."""
        if self.config.distributed_limiter is not None:
            snap: tuple[float, float, float] = (
                await self.config.distributed_limiter.snapshot(url)
            )
            return snap
        return await self._rate_limiter.bucket_snapshot(url, self.config.rate_limit_config)

    async def __aenter__(self) -> ConnectorContext:
        settings = get_settings()

        # Resolve secret for this source
        secret = resolve_secret(self.config.source_id)

        # Build default headers
        default_headers = {
            "User-Agent": settings.require_user_agent(),
            "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
        }
        default_headers.update(self.config.custom_headers)
        default_headers = inject_secret_headers(default_headers, secret)

        # Configure timeout
        timeout = httpx.Timeout(
            timeout=self.config.timeout_s or settings.http_timeout_s,
            connect=min(10.0, self.config.timeout_s or settings.http_timeout_s),
            read=self.config.timeout_s or settings.http_timeout_s,
            write=10.0,
            pool=5.0,
        )

        # Configure connection limits
        limits = httpx.Limits(
            max_connections=100,
            max_keepalive_connections=20,
            keepalive_expiry=30.0,
        )

        self._client = httpx.AsyncClient(
            headers=default_headers,
            timeout=timeout,
            limits=limits,
            follow_redirects=True,
            http2=True,
        )

        self._logger.info(
            "ConnectorContext initialized",
            extra=self._log_context.to_dict(),
        )
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object | None,
    ) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

        self._logger.info(
            "ConnectorContext closed",
            extra=self._log_context.to_dict(),
        )

    @property
    def client(self) -> httpx.AsyncClient:
        """Get the HTTP client, raising if not initialized."""
        if self._client is None:
            raise RuntimeError(
                "ConnectorContext not initialized. "
                "Use 'async with' or call __aenter__."
            )
        return self._client

    @property
    def log_context(self) -> LogContext:
        return self._log_context

    def with_operation(self, operation: str, attempt: int = 1) -> LogContext:
        """Create a log context for a specific operation."""
        ctx = LogContext(
            correlation_id=self._log_context.correlation_id,
            platform_key=self._log_context.platform_key,
            tenant_key=self._log_context.tenant_key,
            source_id=self._log_context.source_id,
            operation=operation,
            attempt=attempt,
        )
        return ctx

    async def request(
        self,
        method: str,
        url: str,
        *,
        operation: str = "request",
        attempt: int = 1,
        public_read: bool = False,
        max_attempts: int | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        """Execute an HTTP request with rate limiting, retries, and logging.

        Attempt limits are TOTAL attempts. Resolution order: explicit
        ``max_attempts``; else ``config.detail_max_attempts`` for detail
        operations (operation name ends with ``.detail`` — the connector
        convention for optional enrichment); else ``config.max_attempts``.
        With a deadline set, limiter waits, retry waits and the HTTP
        timeout are all bounded by it and :class:`DeadlineExceeded`
        replaces any operation that cannot fit.
        """
        log_ctx = self.with_operation(operation, attempt)

        # Rate limiting
        rate_config = self.config.rate_limit_config
        if max_attempts is None:
            max_attempts = (
                self.config.detail_max_attempts
                if operation.endswith(".detail")
                else self.config.max_attempts
            )
        retry_policy = create_connector_retry_policy(
            max_attempts=max_attempts,
            base_wait=self.config.retry_base_wait,
            max_wait=self.config.retry_max_wait,
            jitter=self.config.retry_jitter,
            deadline_getter=self._deadline_getter,
            sleep=self._retry_policy.sleep,
        )

        async def _send_once(
            send_method: str, send_url: str, send_kwargs: dict[str, Any],
            follow_redirects: bool = True,
        ) -> httpx.Response:
            client = self._client
            assert client is not None, "Client not initialized"
            timeout = self._bounded_timeout()
            if public_read:
                if send_method != "GET" or send_kwargs:
                    raise ValueError("Public reads accept a GET URL only")
                # Do not forward source credentials, cookies or custom headers.
                request = httpx.Request("GET", send_url, headers={
                    "User-Agent": client.headers["User-Agent"], "Accept": "application/json"
                })
                if timeout is not None:
                    request.extensions["timeout"] = timeout.as_dict()
                with diag.span("upstream.http"):
                    response = await client.send(request, auth=None, follow_redirects=False)
                    diag.event("upstream.http", "response", status=response.status_code)
                if self.config.detect_access_challenges and response.status_code != 429:
                    check_access_restriction(response)
                delay = parse_retry_after(response.headers.get("Retry-After", ""))
                if response.is_error and delay is not None and (
                    (response.status_code != 429 and delay > 0)
                    or delay > min(self.config.retry_max_wait, MAX_RETRY_AFTER)
                ):
                    return response  # Caller handles deferral beyond the retry budget.
                if response.is_redirect:
                    # 3xx passthrough (D7): public reads surface
                    # redirects unfollowed (e.g. invalid-tenant
                    # marketing redirects); callers classify them.
                    return response
                response.raise_for_status()
                return response
            request_kwargs = {**send_kwargs, "follow_redirects": follow_redirects}
            if timeout is not None:
                request_kwargs = {**request_kwargs, "timeout": timeout}
            return await client.request(send_method, send_url, **request_kwargs)

        async def _do_request() -> httpx.Response:
            self._check_deadline()
            limiter = self.config.distributed_limiter
            if limiter is not None:
                return await self._do_request_distributed(
                    limiter, method, url,
                    {**kwargs, "_public_read": public_read},
                    _send_once, log_ctx
                )
            async with self._rate_limiter.acquire(url, rate_config, self.deadline):
                self._logger.debug(
                    "HTTP request: %s %s",
                    method.upper(),
                    url,
                    extra=log_ctx.to_dict(),
                )
                start_time = time.monotonic()
                try:
                    response = await _send_once(method, url, kwargs)
                    duration_ms = int((time.monotonic() - start_time) * 1000)

                    self._logger.info(
                        "HTTP response: %s %s -> %d (%dms)",
                        method.upper(),
                        url,
                        response.status_code,
                        duration_ms,
                        extra={
                            **log_ctx.to_dict(),
                            "http_status": response.status_code,
                            "duration_ms": duration_ms,
                        },
                    )
                    return response
                except Exception as e:
                    duration_ms = int((time.monotonic() - start_time) * 1000)
                    error_class = classify_error(e)
                    self._logger.warning(
                        "HTTP error: %s %s -> %s (%dms) [%s]",
                        method.upper(),
                        url,
                        type(e).__name__,
                        duration_ms,
                        error_class.value,
                        extra={
                            **log_ctx.to_dict(),
                            "error_class": error_class.value,
                            "duration_ms": duration_ms,
                        },
                    )
                    raise

        # Execute with retry
        try:
            return await retry_policy(_do_request)
        except tenacity.RetryError as e:
            # Retry exhausted, re-raise the last exception
            if e.last_attempt and e.last_attempt.failed:
                exc = e.last_attempt.exception()
                if exc is not None:
                    raise exc from None
            raise

    async def _do_request_distributed(
        self,
        limiter: Any,
        method: str,
        url: str,
        kwargs: dict[str, Any],
        send_once: Callable[..., Awaitable[httpx.Response]],
        log_ctx: LogContext,
    ) -> httpx.Response:
        """One attempt under the distributed limiter (Gate 2).

        Every redirect hop re-enters admission against the hop's actual
        host domains (redirects are followed manually, max 5 hops);
        tenacity retries re-enter this method, so every retry attempt
        is re-admitted. A 429 propagates a shared cooldown to the
        hop's host/platform domains. StaleWorker (claim fence, M19)
        and DeadlineExceeded propagate without dispatching.
        """
        from urllib.parse import urljoin, urlparse

        current_method = method.upper()
        current_url = url
        current_kwargs = dict(kwargs)
        # public_read 3xx passthrough (D7 merge finding): the legacy
        # public-read path returns 3xx responses unfollowed (invalid
        # tenants surface as marketing redirects); the distributed
        # loop must not follow them either. The 3xx itself is still
        # admitted/charged.
        public_read = bool(current_kwargs.pop("_public_read", False))
        for hop in range(6):
            self._check_deadline()
            self._logger.debug(
                "HTTP request (distributed, hop %d): %s %s",
                hop, current_method, current_url, extra=log_ctx.to_dict(),
            )
            start_time = time.monotonic()
            try:
                async with limiter.acquire(current_url, self.deadline):
                    response = await send_once(
                        current_method, current_url, current_kwargs,
                        follow_redirects=False,
                    )
            except Exception as e:
                duration_ms = int((time.monotonic() - start_time) * 1000)
                error_class = classify_error(e)
                self._logger.warning(
                    "HTTP error: %s %s -> %s (%dms) [%s]",
                    current_method, current_url, type(e).__name__,
                    duration_ms, error_class.value,
                    extra={**log_ctx.to_dict(), "error_class": error_class.value,
                           "duration_ms": duration_ms},
                )
                raise
            duration_ms = int((time.monotonic() - start_time) * 1000)
            self._logger.info(
                "HTTP response: %s %s -> %d (%dms)",
                current_method, current_url, response.status_code, duration_ms,
                extra={**log_ctx.to_dict(), "http_status": response.status_code,
                       "duration_ms": duration_ms},
            )
            if response.status_code == 429:
                await limiter.note_rate_limited(
                    current_url,
                    parse_retry_after(response.headers.get("Retry-After", "")),
                )
            elif public_read and response.is_error:
                # G5/L6 composition: a long Retry-After returned for
                # caller deferral still records the (capped) domain
                # cooldown, so cooldown + deferral never admits early.
                delay = parse_retry_after(response.headers.get("Retry-After", ""))
                if delay is not None and delay > 0:
                    await limiter.note_rate_limited(current_url, delay)
            location = response.headers.get("Location")
            if response.status_code in (301, 302, 303, 307, 308) and location and hop < 5:
                if public_read:
                    return response  # 3xx passthrough; never followed
                next_url = urljoin(current_url, location)
                cross_origin = (urlparse(next_url).hostname or "") != (
                    urlparse(current_url).hostname or ""
                )
                if cross_origin:
                    # Never forward credentials cross-origin (A24).
                    headers = dict(current_kwargs.get("headers") or {})
                    for sensitive in (
                        "Authorization", "Cookie", "Proxy-Authorization",
                        "X-Api-Key", "X-Auth-Token",
                    ):
                        headers.pop(sensitive, None)
                        headers.pop(sensitive.lower(), None)
                    current_kwargs["headers"] = headers
                    current_kwargs.pop("auth", None)
                    current_kwargs.pop("cookies", None)
                    if response.status_code in (307, 308) and any(
                        k in current_kwargs
                        for k in ("content", "data", "json", "files")
                    ):
                        # Fail closed: bodies are never forwarded
                        # cross-origin; caller sees the 3xx.
                        return response
                if response.status_code in (301, 302, 303) and current_method not in (
                    "GET", "HEAD"
                ):
                    current_method = "GET"
                    for body_key in ("content", "data", "json", "files"):
                        current_kwargs.pop(body_key, None)
                current_url = next_url
                continue
            return response
        raise httpx.TooManyRedirects("exceeded 5 redirect hops", request=response.request)

    async def get(self, url: str, *, operation: str = "get", **kwargs: Any) -> httpx.Response:
        """Convenience method for GET requests."""
        return await self.request("GET", url, operation=operation, **kwargs)

    async def post(self, url: str, *, operation: str = "post", **kwargs: Any) -> httpx.Response:
        """Convenience method for POST requests."""
        return await self.request("POST", url, operation=operation, **kwargs)


# -----------------------------------------------------------------------------
# Helper to create ConnectorContext from source row
# -----------------------------------------------------------------------------


async def create_connector_context(
    platform_key: str,
    tenant: Tenant,
    source_id: str,
    rate_limit_rps: float = 0.5,
    max_concurrency: int = 1,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    timeout_s: float | None = None,
    custom_headers: dict[str, str] | None = None,
    retry_base_wait: float = 1.0,
    retry_max_wait: float = 30.0,
    retry_jitter: float = 0.5,
) -> ConnectorContext:
    """Factory function to create a ConnectorContext with source-derived settings."""
    config = ConnectorConfig(
        platform_key=platform_key,
        tenant=tenant,
        source_id=source_id,
        rate_limit_config=RateLimitConfig(
            requests_per_second=max(0.1, rate_limit_rps),
            max_concurrency=max(1, max_concurrency),
            burst_allowance=max(1, int(rate_limit_rps * 2)),
        ),
        max_attempts=max_attempts,
        timeout_s=timeout_s,
        custom_headers=custom_headers or {},
        retry_base_wait=retry_base_wait,
        retry_max_wait=retry_max_wait,
        retry_jitter=retry_jitter,
    )
    return ConnectorContext(config)