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
import ipaddress
import logging
import os
import random
import re
import socket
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
from jobindex.db.enums import ErrorClass, TransportClass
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

# Shared connector security bounds (A21/A23/A24, SEC-12/17/20,
# JI-PROMPT-2026-12-08-03 Step 1). Every fetch through ConnectorContext
# is bounded by these caps; oversized or misdirected responses fail as
# classified errors, never truncated into a "complete" listing.
# Caps sized from measured legitimate payloads: a 1,500-posting
# Greenhouse board (content=true) is ~14.7 MB (~9.8 KB/posting), so
# 64 MiB decompressed admits ~6,500 postings with headroom while still
# bounding decompression bombs; the wire cap binds only pathological
# declared lengths.
MAX_RESPONSE_BYTES = 64 * 1024 * 1024  # decompressed body cap
MAX_COMPRESSED_BYTES = 32 * 1024 * 1024  # wire cap when Content-Length is known
MAX_REDIRECTS = 5
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}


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


class ResponseTooLargeError(httpx.HTTPError):
    """The response body exceeded the shared byte/decompression bounds (A21)."""


class DestinationBlockedError(httpx.HTTPError):
    """The destination failed SSRF/DNS-rebinding validation (A24)."""


# IPv6 forms that embed/translate an IPv4 address but are not exposed by
# the ipv4_mapped/sixtofour/teredo properties: NAT64 well-known prefix,
# NAT64 local-use prefix, SIIT translation, and deprecated IPv4-compatible.
_EMBEDDED_IPV4_NETWORKS = tuple(
    ipaddress.IPv6Network(network)
    for network in ("64:ff9b::/96", "64:ff9b:1::/48", "::ffff:0:0:0/96", "::/96")
)


def _ip_is_public(ip_text: str) -> bool:
    """True only for globally routable unicast addresses (v4 and v6).

    Embedded/translation IPv6 forms (IPv4-mapped, 6to4, Teredo, NAT64,
    SIIT, IPv4-compatible) are rejected outright, whatever IPv4 address
    they embed: a connector destination must be a plain public address.
    This must not rely on ``is_global``/``is_reserved`` classification
    tables, whose special-registry contents vary between CPython patch
    releases -- e.g. ``::ffff:8.8.8.8`` inherits ``is_global`` from the
    embedded IPv4 address and was admitted on Python 3.12.16 (S1 CI)
    while 3.12.3 rejected it only via the ``::/8`` reserved range.
    """
    try:
        ip = ipaddress.ip_address(ip_text)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and (
        ip.scope_id is not None
        or ip.ipv4_mapped is not None
        or ip.sixtofour is not None
        or ip.teredo is not None
        or any(ip in network for network in _EMBEDDED_IPV4_NETWORKS)
    ):
        return False
    return bool(
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


async def resolve_public_ips(host: str, port: int) -> list[str]:
    """Resolve ``host`` and return its IPs, all of which must be public.

    DNS-rebinding defense (A24): the addresses returned here are the
    addresses the connection is pinned to, so a rebinding answer that
    flips between validation and connect cannot redirect the request to
    a private destination. Any non-public answer (v4 or v6) blocks the
    destination outright.
    """
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _ip_is_public(host):
            raise DestinationBlockedError(f"destination {host} is not public")
        return [host]
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise DestinationBlockedError(f"DNS resolution failed for {host}") from exc
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        ip_text = str(sockaddr[0])
        if not _ip_is_public(ip_text):
            raise DestinationBlockedError(
                f"destination {host} resolves to non-public address {ip_text}"
            )
        if ip_text not in ips:
            ips.append(ip_text)
    if not ips:
        raise DestinationBlockedError(f"DNS resolution returned no addresses for {host}")
    return ips


def check_access_restriction(response: httpx.Response) -> None:
    """Recognize challenge responses before treating their HTML as a parser failure."""
    prefix = response.content[:65536].strip().lower()
    if response.headers.get("cf-mitigated", "").lower() == "challenge" or (
        prefix.startswith(b"<")
        and any(
            marker in prefix
            for marker in (
                b"captcha",
                b"/cdn-cgi/challenge-platform/",
                b"verify you are human",
                b"access denied",
                b"just a moment...",
                b"sign in to continue",
            )
        )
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
    if isinstance(exc, (ResponseTooLargeError, DestinationBlockedError)):
        # Shared security bounds (A21/A24): retrying cannot shrink the
        # body or make the destination public.
        return ErrorClass.PERMANENT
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
        r"([?&]?)(token|key|secret|api_key|auth|password|access_token|refresh_token"
        r"|auth_token|session|sid|jsessionid|signature|sig)=([^&\s]+)",
        re.IGNORECASE,
    )
    # Matches sensitive headers: Authorization: value, Cookie: value, etc.
    # Matches header name, colon, optional whitespace, then the rest of the line/value
    HEADER_SECRET_PATTERN = re.compile(
        r"(Authorization|Cookie|Set-Cookie|X-Api-Key|X-Auth-Token|Proxy-Authorization):\s*(.+?)(?:\s*,\s*|\s*$)",
        re.IGNORECASE,
    )
    # A24 extensions: bearer/basic credentials anywhere in text, JSON-style
    # "key": "value" secrets, and URL userinfo (scheme://user:pass@host).
    BEARER_PATTERN = re.compile(r"\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
    JSON_SECRET_PATTERN = re.compile(
        r'("(?:token|key|secret|api_key|auth|password|access_token|refresh_token'
        r'|auth_token|session|sid|jsessionid|signature|sig)"\s*:\s*")([^"]*)(")',
        re.IGNORECASE,
    )
    URL_USERINFO_PATTERN = re.compile(r"(://)[^/@\s:]+:[^/@\s]+@")

    @classmethod
    def redact(cls, text: str) -> str:
        """Redact every known secret shape from ``text`` (A24)."""
        text = cls.URL_SECRET_PATTERN.sub(r"\1\2=***REDACTED***", text)
        text = cls.HEADER_SECRET_PATTERN.sub(r"\1: ***REDACTED***", text)
        text = cls.BEARER_PATTERN.sub(r"\1 ***REDACTED***", text)
        text = cls.JSON_SECRET_PATTERN.sub(r"\1***REDACTED***\3", text)
        return cls.URL_USERINFO_PATTERN.sub(r"\1***REDACTED***@", text)

    def filter(self, record: logging.LogRecord) -> bool:
        # Redact secrets in the log message
        if isinstance(record.msg, str):
            record.msg = self.redact(record.msg)

        # Redact in args if present (strings directly, other objects via
        # their repr so dicts/exceptions carrying secrets are covered).
        if record.args:
            new_args = []
            for arg in record.args:
                if isinstance(arg, str):
                    arg = self.redact(arg)
                elif isinstance(arg, (dict, list, tuple)):
                    arg = self.redact(repr(arg))
                new_args.append(arg)
            record.args = tuple(new_args)

        # Tracebacks are rendered by the formatter after filters run, so
        # pre-render a redacted exc_text/stack_info here; otherwise a
        # secret inside an exception message leaks verbatim (A24).
        if record.exc_info and record.exc_info[0] is not None and not record.exc_text:
            import traceback

            record.exc_text = self.redact("".join(traceback.format_exception(*record.exc_info)))
        if record.stack_info:
            record.stack_info = self.redact(record.stack_info)

        return True


def redact_text(text: str) -> str:
    """Redact secrets from evidence/log text before it is persisted (A24)."""
    return RedactingFilter.redact(text)


def setup_connector_logging(logger_name: str = "jobindex.connectors") -> logging.Logger:
    """Set up a logger with redaction filter for connector operations.

    Logger filters do not inherit through propagation, so the filter is
    also attached to the retry child logger whose records carry
    exception text (tenacity ``before_sleep_log``) — without it those
    records would bypass redaction entirely.
    """
    logger = logging.getLogger(logger_name)
    for target in (logger, logging.getLogger(f"{logger_name}.retry")):
        if not any(isinstance(f, RedactingFilter) for f in target.filters):
            target.addFilter(RedactingFilter())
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


def _cap_wait_at_deadline(wait: float, deadline_getter: Callable[[], float | None] | None) -> float:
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
    sleep: (Callable[[int | float], Awaitable[None]] | Callable[[int | float], None] | None) = None,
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


# Per-transport Accept negotiation (P-1, JI-PROMPT-2026-12-09-03).
# Content-negotiating (Rails-class) HTML routes answer 404/406 to a
# JSON-only Accept (measured: Job Boardly 22/22 details 404, CareerPlug
# 406 via the public-read path), so the Accept a request carries must
# match the transport that will parse the response. JSON transports
# keep the exact historical values; HTML transports (including
# EMBEDDED_JSON, which fetches HTML pages) send a browser-like HTML
# Accept. BOARD_API keeps application/json: its feed endpoints were
# live-verified under that pin and do not content-negotiate.
JSON_ACCEPT = "application/json"
HTML_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
# Non-public client default for JSON transports (unchanged legacy value).
_JSON_CLIENT_ACCEPT = "application/json, text/html;q=0.9, */*;q=0.8"
_HTML_TRANSPORTS = frozenset(
    {TransportClass.HTML, TransportClass.EMBEDDED_JSON, TransportClass.HEADLESS}
)


def accept_for_transport(transport: TransportClass | None, *, public_read: bool) -> str:
    """Accept header value for a transport class.

    ``public_read=True`` returns the strict per-transport pin used by
    the credential-stripped public-read path; otherwise the client
    default (JSON transports keep the legacy mixed value every
    live-verified JSON connector ran under).
    """
    if transport in _HTML_TRANSPORTS:
        return HTML_ACCEPT
    return JSON_ACCEPT if public_read else _JSON_CLIENT_ACCEPT


def _registered_transport(platform_key: str) -> TransportClass | None:
    """Transport class of the registered connector, or None.

    Lazy + defensive: the registry imports this module, and test
    contexts use unregistered platform keys. Reads the factory's
    class attribute without instantiating the connector.
    """
    try:
        from jobindex.connectors.registry import get_registry

        factories = getattr(get_registry(), "_factories", {})
        transport = getattr(factories.get(platform_key), "transport", None)
    except Exception:  # registry unavailable/partial: JSON default applies
        return None
    return transport if isinstance(transport, TransportClass) else None


@dataclass
class ConnectorConfig:
    """Configuration for a ConnectorContext instance."""

    platform_key: str
    tenant: Tenant
    source_id: str
    # Transport class driving Accept negotiation (P-1). None resolves
    # from the registered connector's declared transport, falling back
    # to JSON behaviour for unregistered platform keys.
    transport: TransportClass | None = None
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
        # Effective transport for Accept negotiation (P-1): explicit
        # config wins; otherwise the registered connector's declared
        # transport; otherwise JSON behaviour (historical default).
        self.transport: TransportClass | None = (
            config.transport
            if config.transport is not None
            else _registered_transport(config.platform_key)
        )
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

    # -- Shared security send path (A21/A23/A24) --------------------------

    def _is_real_transport(self) -> bool:
        """True when requests leave the process (DNS pinning applies).

        MockTransport-based tests skip destination resolution: there is
        no socket to pin, and offline suites must stay offline. Bounds
        and redirect policy still apply.
        """
        return self._client is not None and isinstance(
            self._client._transport, httpx.AsyncHTTPTransport
        )

    async def _pin_destination(self, request: httpx.Request) -> httpx.Request:
        """Validate the destination and pin the connection to a checked IP.

        The request URL host is rewritten to a validated public IP while
        the original hostname is preserved in the Host header and TLS
        SNI (``sni_hostname`` extension), so the socket connects to
        exactly the address that passed validation (A24).
        """
        url = request.url
        if url.scheme not in ("http", "https") or not url.host:
            raise DestinationBlockedError(f"unsupported destination {url.scheme}://{url.host}")
        if url.username or url.password:
            raise DestinationBlockedError("URLs with userinfo are not fetchable")
        port = url.port or (443 if url.scheme == "https" else 80)
        ips = await resolve_public_ips(url.host, port)
        chosen = ips[0]
        headers = httpx.Headers(request.headers)
        headers["Host"] = url.netloc.decode("ascii")
        pinned_url = url.copy_with(host=chosen)
        extensions = dict(request.extensions)
        if url.scheme == "https":
            extensions["sni_hostname"] = url.host
        return httpx.Request(
            request.method,
            pinned_url,
            headers=headers,
            content=request.content,
            extensions=extensions,
        )

    async def _send_bounded(self, request: httpx.Request) -> httpx.Response:
        """Send one request, reading the body under A21 byte bounds."""
        client = self._client
        assert client is not None, "Client not initialized"
        if self._is_real_transport():
            request = await self._pin_destination(request)
        response = await client.send(request, stream=True, follow_redirects=False)
        try:
            declared = response.headers.get("Content-Length")
            if declared is not None:
                try:
                    if int(declared) > MAX_COMPRESSED_BYTES:
                        raise ResponseTooLargeError(
                            f"declared Content-Length {declared} exceeds bound"
                        )
                except ValueError:
                    pass  # malformed length: the streaming cap still applies
            chunks: list[bytes] = []
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > MAX_RESPONSE_BYTES:
                    raise ResponseTooLargeError(
                        f"response body exceeds {MAX_RESPONSE_BYTES} decompressed bytes"
                    )
                chunks.append(chunk)
        finally:
            await response.aclose()
        # aiter_bytes() already decoded the body; carrying the wire
        # Content-Encoding/Content-Length onto the rebuilt response makes
        # httpx decode a second time (DecodingError on gzip upstreams,
        # measured live by the D8 probes). Strip both.
        headers = httpx.Headers(response.headers)
        headers.pop("content-encoding", None)
        headers.pop("content-length", None)
        return httpx.Response(
            response.status_code,
            headers=headers,
            content=b"".join(chunks),
            request=request,
            extensions=response.extensions,
        )

    async def _send_with_redirect_policy(
        self, request: httpx.Request, *, follow: bool
    ) -> httpx.Response:
        """Send with the A23 redirect policy.

        Chains are bounded at ``MAX_REDIRECTS``; every hop's destination
        is validated (and pinned) afresh; credentials and sensitive
        headers never cross origins; a POST body is never forwarded to
        another origin (307/308 cross-origin fails closed); 301/302/303
        rewrite POST to GET without a body. With ``follow=False`` the
        first response is returned untouched (public-read semantics:
        the connector itself decides what a 3xx means, e.g. BambooHR's
        invalid-tenant redirect).
        """
        current = request
        for hop in range(MAX_REDIRECTS + 1):
            response = await self._send_bounded(current)
            if not follow or response.status_code not in _REDIRECT_STATUSES:
                return response
            location = response.headers.get("Location")
            if not location:
                return response
            if hop == MAX_REDIRECTS:
                raise DestinationBlockedError("redirect chain exceeds bound")
            next_url = current.url.join(location)
            same_origin = (
                next_url.scheme == current.url.scheme
                and next_url.host == current.url.host
                and (next_url.port or (443 if next_url.scheme == "https" else 80))
                == (current.url.port or (443 if current.url.scheme == "https" else 80))
            )
            method = current.method
            content: bytes | None = current.content
            # httpx.Headers, not dict(): dict(Headers) lowercases keys, so
            # Title-Case pops would silently no-op and bodyless hops would
            # carry stale framing headers (ERR-D-2026-194).
            headers = httpx.Headers(current.headers)
            if response.status_code in (307, 308):
                if not same_origin:
                    raise DestinationBlockedError(
                        "refusing to forward a request body across origins"
                    )
            elif method == "POST":
                method = "GET"
                content = None
                for name in ("content-length", "content-type", "transfer-encoding"):
                    headers.pop(name, None)
            if not same_origin:
                for name in list(headers):
                    if name.lower() in SENSITIVE_HEADERS:
                        headers.pop(name, None)
            current = httpx.Request(
                method,
                next_url,
                headers=headers,
                content=content,
                extensions=dict(current.extensions),
            )
        raise DestinationBlockedError("redirect chain exceeds bound")  # pragma: no cover

    async def __aenter__(self) -> ConnectorContext:
        settings = get_settings()

        # Resolve secret for this source
        secret = resolve_secret(self.config.source_id)

        # Build default headers
        default_headers = {
            "User-Agent": settings.require_user_agent(),
            "Accept": accept_for_transport(self.transport, public_read=False),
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
            # Redirects are followed manually under the A23 policy
            # (bounded, host-validated, no credential forwarding).
            follow_redirects=False,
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
                "ConnectorContext not initialized. Use 'async with' or call __aenter__."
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
        post_read_only: bool = False,
        follow_redirects: bool | None = None,
        accept: str | None = None,
        if_none_match: str | None = None,
        if_modified_since: str | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        """Execute an HTTP request with rate limiting, retries, and logging.

        Attempt limits are TOTAL attempts. Resolution order: explicit
        ``max_attempts``; else ``config.detail_max_attempts`` for detail
        operations (operation name ends with ``.detail`` — the connector
        convention for optional enrichment); else ``config.max_attempts``.
        POST requests are never retried unless ``post_read_only=True``
        records that the endpoint's read-only semantics were verified
        for this call (A23/WS-F rule: JOIN GraphQL and ADP search POSTs
        document that verification per endpoint). With a deadline set,
        limiter waits, retry waits and the HTTP timeout are all bounded
        by it and :class:`DeadlineExceeded` replaces any operation that
        cannot fit. All sends pass the shared A21/A23/A24 bounds. The
        ``accept`` parameter overrides the per-transport Accept
        negotiation (P-1) for this request only; on the public-read
        path the transport's Accept replaces the historical JSON pin
        for HTML transports, whose content-negotiating routes answer
        404/406 to ``Accept: application/json``.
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
        if method.upper() == "POST" and not post_read_only:
            max_attempts = 1
        if follow_redirects is None:
            follow_redirects = not public_read
        # Per-transport Accept (P-1): an explicit per-request value
        # wins; otherwise the context transport decides. On the
        # non-public path an explicit Accept in headers= still wins
        # over this parameter (applied at build time below).
        effective_accept = (
            accept
            if accept is not None
            else accept_for_transport(self.transport, public_read=public_read)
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
                    # ERR-D-2026-208: distributed sends must compose
                    # A24 pinning + A21 bounded decode exactly like
                    # the legacy path; follow=False keeps per-hop
                    # admission in the distributed loop.
                    response = await self._send_with_redirect_policy(request, follow=False)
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
            request_kwargs = dict(send_kwargs)
            if timeout is not None:
                request_kwargs = {**request_kwargs, "timeout": timeout}
            built = client.build_request(send_method, send_url, **request_kwargs)
            return await self._send_with_redirect_policy(built, follow=False)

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
                client = self._client
                assert client is not None, "Client not initialized"
                timeout = self._bounded_timeout()
                try:
                    if public_read:
                        if method != "GET" or kwargs:
                            raise ValueError("Public reads accept a GET URL only")
                        # Do not forward source credentials, cookies or custom headers.
                        # Cache validators are not credentials: a conditional
                        # public read may carry them (304 = byte-identical
                        # representation under a strong ETag).
                        public_headers = {
                            "User-Agent": client.headers["User-Agent"],
                            "Accept": effective_accept,
                        }
                        if if_none_match:
                            public_headers["If-None-Match"] = if_none_match
                        if if_modified_since:
                            public_headers["If-Modified-Since"] = if_modified_since
                        request = httpx.Request("GET", url, headers=public_headers)
                        if timeout is not None:
                            request.extensions["timeout"] = timeout.as_dict()
                        with diag.span("upstream.http"):
                            response = await self._send_with_redirect_policy(
                                request, follow=follow_redirects
                            )
                            diag.event("upstream.http", "response", status=response.status_code)
                        if self.config.detect_access_challenges and response.status_code != 429:
                            check_access_restriction(response)
                        delay = parse_retry_after(response.headers.get("Retry-After", ""))
                        if (
                            response.is_error
                            and delay is not None
                            and (
                                (response.status_code != 429 and delay > 0)
                                or delay > min(self.config.retry_max_wait, MAX_RETRY_AFTER)
                            )
                        ):
                            return response  # Caller handles deferral beyond the retry budget.
                        # 3xx is returned unfollowed: the connector decides
                        # what a redirect means (e.g. BambooHR invalid
                        # tenant). Only error statuses raise here.
                        if response.is_error:
                            response.raise_for_status()
                    else:
                        request_kwargs = kwargs
                        if timeout is not None:
                            request_kwargs = {**kwargs, "timeout": timeout}
                        if accept is not None or if_none_match or if_modified_since:
                            # Per-request Accept override; an explicit
                            # Accept in headers= takes precedence. Cache
                            # validators merge the same way.
                            merged = httpx.Headers(request_kwargs.get("headers") or {})
                            if accept is not None and "accept" not in merged:
                                merged["Accept"] = accept
                            if if_none_match and "if-none-match" not in merged:
                                merged["If-None-Match"] = if_none_match
                            if if_modified_since and "if-modified-since" not in merged:
                                merged["If-Modified-Since"] = if_modified_since
                            request_kwargs = {**request_kwargs, "headers": merged}
                        built = client.build_request(method, url, **request_kwargs)
                        response = await self._send_with_redirect_policy(
                            built, follow=follow_redirects
                        )
                        # Error statuses raise inside the retry loop (as
                        # on the public-read path) so 429/5xx engage the
                        # shared retry policy with Retry-After and
                        # deadline bounds; 4xx raise immediately as
                        # classified non-retryable errors. 3xx reaches
                        # here only when follow_redirects=False and is
                        # returned for the connector to classify.
                        if response.is_error:
                            response.raise_for_status()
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
                if self._is_real_transport():
                    # M10/M12: A24 rejection consumes no admission —
                    # validate the destination before acquiring.
                    await self._pin_destination(
                        httpx.Request(current_method, current_url)
                    )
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
            if response.is_error and response.status_code != 429:
                # Mirror the legacy path: non-429 errors raise inside
                # the retry loop so M14 read-only retries engage;
                # 429 returns after its cooldown is recorded above.
                response.raise_for_status()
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
    transport: TransportClass | None = None,
) -> ConnectorContext:
    """Factory function to create a ConnectorContext with source-derived settings."""
    config = ConnectorConfig(
        platform_key=platform_key,
        tenant=tenant,
        source_id=source_id,
        transport=transport,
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
