"""Source-scoped extraction decisions. No database writes, scheduler or network discovery."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from pydantic import TypeAdapter

from jobindex.connectors.base import Completeness, ListingPage, Tenant, closure_eligible
from jobindex.connectors.context import AccessRestricted, ConnectorParseError, parse_retry_after

log = logging.getLogger(__name__)


class Method(StrEnum):
    API = "official_api"
    FEED = "official_feed"
    HTML = "public_html"
    BROWSER = "permitted_browser"


class Health(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    BLOCKED = "blocked"


class Reason(StrEnum):
    COMPLETE = "complete"
    FALLBACK = "fallback_complete"
    RESTORED = "primary_restored"
    NETWORK = "network"
    TIMEOUT = "timeout"
    SERVER = "upstream_5xx"
    PARSE = "invalid_payload"
    PARTIAL = "incomplete_inventory"
    IDENTITY = "identity_mismatch"
    BLOCKED = "access_restricted"
    LIMITED = "rate_limited"
    DEFERRED = "server_retry_after"
    ADAPTER = "adapter_error"
    HTTP = "other_http_status"
    COOLDOWN = "cooldown"
    RETRY = "retry_due"
    EXHAUSTED = "methods_exhausted"
    UNSUPPORTED = "no_approved_capability"


@dataclass(frozen=True)
class Target:
    id: UUID
    platform: str
    tenant: Tenant
    approved: frozenset[Method]
    minimum_jobs: int = 1
    interval: float = 2.0  # minimum seconds between starts for this source

    def __post_init__(self) -> None:
        if self.minimum_jobs < 0 or not math.isfinite(self.interval) or self.interval <= 0:
            raise ValueError("Invalid source limits")


@dataclass(frozen=True)
class Capability:
    fetch: Callable[[Target], Awaitable[ListingPage]]
    domain: str  # reviewed upstream failure domain, not simply the method name
    completeness: Completeness
    attempts: int = 2
    threshold: int = 2
    timeout: float = 20
    backoff: float = 1
    recovery: float = 300

    def __post_init__(self) -> None:
        if (
            not self.domain
            or min(self.attempts, self.threshold) < 1
            or not all(
                math.isfinite(v) and v > 0 for v in (self.timeout, self.backoff, self.recovery)
            )
        ):
            raise ValueError("Invalid capability policy")


@dataclass(frozen=True)
class Attempt:
    method: Method
    reason: Reason
    at: float
    status: int | None
    consecutive_failures: int


@dataclass(frozen=True)
class Report:
    source_id: UUID
    platform: str
    run_id: UUID
    attempts: tuple[Attempt, ...]
    selected: Method | None
    health: Health
    reason: Reason
    consecutive_failures: int
    last_successful_method: Method | None
    last_success_at: float | None
    fallback: bool
    next_retry_at: float | None
    method_failures: tuple[tuple[Method, int], ...]
    probe_after: tuple[tuple[Method, float], ...]
    observed_at: float
    inventory: ListingPage | None


@dataclass
class _State:
    identity: tuple[str, str, str]
    failures: dict[Method, int] = field(default_factory=dict)
    qualifying: dict[Method, int] = field(default_factory=dict)
    probes: dict[Method, float] = field(default_factory=dict)
    next_slot: float = 0
    retry_at: float = 0
    blocked: bool = False
    last_method: Method | None = None
    last_success: float | None = None
    failures_in_a_row: int = 0


@dataclass
class _Checkpoint:
    version: Literal[1]
    sources: dict[UUID, _State]
    platform_slots: dict[str, float]
    platform_cooldowns: dict[str, float]


_checkpoint = TypeAdapter(_Checkpoint)


def platform_health(
    reports: Mapping[UUID, Report], platform: str, *, now: float, max_age: float, quorum: int = 2
) -> Health | None:
    """Aggregate distinct sources with recent observations; None means insufficient evidence."""
    if quorum < 2 or not math.isfinite(max_age) or max_age <= 0:
        raise ValueError("Invalid evidence policy")
    states = [
        r.health
        for key, r in reports.items()
        if key == r.source_id
        and r.attempts
        and r.platform == platform
        and 0 <= now - r.observed_at <= max_age
    ]
    if len(states) < quorum:
        return None
    if len(set(states)) == 1:
        return states[0]
    if all(state in (Health.BLOCKED, Health.UNAVAILABLE) for state in states):
        return Health.UNAVAILABLE
    return Health.DEGRADED


def _inventory(page: ListingPage, target: Target, cap: Capability) -> Reason:
    if not isinstance(page, ListingPage) or not isinstance(page.postings, tuple):
        return Reason.PARSE
    if (
        not closure_eligible(cap.completeness)
        or page.is_last is not True
        or page.next_cursor is not None
        or len(page.postings) < target.minimum_jobs
    ):
        return Reason.PARTIAL
    ids: set[str] = set()
    for post in page.postings:
        if (
            getattr(post, "source_id", None) != str(target.id)
            or getattr(post, "platform_key", None) != target.platform
            or getattr(post, "tenant_key", None) != target.tenant.tenant_key
        ):
            return Reason.IDENTITY
        if (
            not isinstance(post.external_id, str)
            or not post.external_id.strip()
            or not isinstance(post.title, str)
            or not post.title.strip()
            or post.external_id in ids
            or not isinstance(post.apply_urls, tuple)
        ):
            return Reason.PARSE
        ids.add(post.external_id)
        for url in (post.source_url, *post.apply_urls):
            if (
                not isinstance(url, str)
                or "\\" in url
                or any(ord(c) <= 32 or ord(c) == 127 for c in url)
            ):
                return Reason.PARSE
            try:
                parts = urlsplit(url)
                _ = parts.port
            except ValueError:
                return Reason.PARSE
            if (
                parts.scheme not in {"https", "http"}
                or not parts.hostname
                or parts.username is not None
            ):
                return Reason.PARSE
    return Reason.COMPLETE


def _failure(exc: Exception, now: float) -> tuple[Reason, int | None, float]:
    if isinstance(exc, httpx.HTTPStatusError):
        response = exc.response
        status = response.status_code
        delay = parse_retry_after(
            response.headers.get("retry-after", ""), now=datetime.fromtimestamp(now, UTC)
        )
        if status in (401, 403, 407, 451) or response.headers.get("cf-mitigated") == "challenge":
            return Reason.BLOCKED, status, delay or 0
        if status == 429:
            return Reason.LIMITED, status, delay or 0
        if delay is not None and delay > 0:
            return Reason.DEFERRED, status, delay
        return (Reason.SERVER if 500 <= status < 600 else Reason.HTTP), status, 0
    if isinstance(exc, AccessRestricted):
        return Reason.BLOCKED, None, 0
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return Reason.TIMEOUT, None, 0
    if isinstance(exc, (httpx.NetworkError, httpx.RemoteProtocolError)):
        return Reason.NETWORK, None, 0
    if isinstance(exc, (ConnectorParseError, json.JSONDecodeError, UnicodeDecodeError)):
        return Reason.PARSE, None, 0
    if isinstance(exc, httpx.HTTPError):
        return Reason.HTTP, None, 0
    raise exc


class ExtractionStrategyManager:
    """One event-loop instance. Register only reviewed implementations; approvals are per source."""

    def __init__(
        self,
        capabilities: Mapping[str, Mapping[Method, Capability]],
        *,
        platform_intervals: Mapping[str, float] | None = None,
        checkpoint: bytes | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._caps = {p: dict(caps) for p, caps in capabilities.items()}
        self._intervals = dict(platform_intervals or {})
        if any(not math.isfinite(i) or i <= 0 for i in self._intervals.values()):
            raise ValueError("Invalid platform rate limit")
        self._clock, self._sleep = clock, sleep
        saved = (
            _checkpoint.validate_json(checkpoint)
            if checkpoint is not None
            else _Checkpoint(1, {}, {}, {})
        )
        self._states = saved.sources
        self._slot = saved.platform_slots
        self._cooldown = saved.platform_cooldowns
        self._locks: dict[str, asyncio.Lock] = {}

    def platform_cooldown_until(self, platform: str) -> float | None:
        return self._cooldown.get(platform)

    def checkpoint(self) -> bytes:
        """Export idle decision state for trusted, fenced persistence by the caller."""
        if any(lock.locked() for lock in self._locks.values()):
            raise RuntimeError("Cannot checkpoint an active extraction")
        return _checkpoint.dump_json(_Checkpoint(1, self._states, self._slot, self._cooldown))

    async def run(self, target: Target) -> Report:
        # Serialize platform admission including HTTP responses; a 429 gates every method and board.
        async with self._locks.setdefault(target.platform, asyncio.Lock()):
            identity = (target.platform, target.tenant.tenant_key, target.tenant.entry_url)
            state = self._states.setdefault(target.id, _State(identity))
            if state.identity != identity:
                raise ValueError("Source identity changed")
            return await self._run(target, state)

    async def _run(self, target: Target, state: _State) -> Report:
        platform = target.platform
        caps = self._caps.get(platform, {})
        methods = [m for m in Method if m in caps and m in target.approved]
        history: list[Attempt] = []
        run_id = uuid4()
        primary = methods[0] if methods else None

        def finish(
            health: Health,
            reason: Reason,
            due: float | None = None,
            page: ListingPage | None = None,
        ) -> Report:
            selected = history[-1].method if history else None
            if history and page is None:
                state.failures_in_a_row += 1
            result = Report(
                target.id,
                platform,
                run_id,
                tuple(history),
                selected,
                health,
                reason,
                state.failures_in_a_row,
                state.last_method,
                state.last_success,
                selected is not None and selected != primary,
                due,
                tuple(state.failures.items()),
                tuple(state.probes.items()),
                self._clock(),
                page,
            )
            log.info(
                "strategy.decision",
                extra={
                    "source_id": str(target.id),
                    "platform": platform,
                    "strategy_run": str(run_id),
                    "reason": reason.value,
                    "health": health.value,
                    "method": selected,
                    "next_retry_at": due,
                },
            )
            return result

        if state.blocked:
            return finish(Health.BLOCKED, Reason.BLOCKED)
        due = max(state.retry_at, self._cooldown.get(platform, 0))
        if due > self._clock():
            return finish(Health.DEGRADED, Reason.COOLDOWN, due)
        if not methods:
            return finish(Health.UNAVAILABLE, Reason.UNSUPPORTED)
        # A circuit for one implementation also excludes alternatives dependent on that upstream.
        domains = {caps[m].domain for m in caps if state.probes.get(m, 0) > self._clock()}
        for method in methods:
            cap = caps[method]
            if cap.domain in domains:
                continue
            for attempt in range(cap.attempts):
                wait = max(self._slot.get(platform, 0), state.next_slot) - self._clock()
                if wait > 0:
                    await self._sleep(wait)
                start = self._clock()
                self._slot[platform] = start + self._intervals.get(platform, 2.0)
                state.next_slot = start + target.interval
                page = None
                status = None
                delay = 0.0
                log.info(
                    "strategy.start",
                    extra={
                        "strategy_run": str(run_id),
                        "platform": platform,
                        "source_id": str(target.id),
                        "sequence": len(history) + 1,
                        "method": method,
                    },
                )
                try:
                    async with asyncio.timeout(cap.timeout):
                        page = await cap.fetch(target)
                    reason = _inventory(page, target, cap)
                except (
                    httpx.HTTPError,
                    TimeoutError,
                    ConnectorParseError,
                    json.JSONDecodeError,
                    UnicodeDecodeError,
                ) as exc:
                    reason, status, delay = _failure(exc, self._clock())
                except Exception:
                    # Unexpected adapter failures are terminal. Never log exception bodies.
                    reason = Reason.ADAPTER
                now = self._clock()
                failures = 0 if reason == Reason.COMPLETE else state.failures.get(method, 0) + 1
                state.failures[method] = failures
                qualifying = reason in (
                    Reason.NETWORK,
                    Reason.TIMEOUT,
                    Reason.SERVER,
                    Reason.PARSE,
                    Reason.PARTIAL,
                )
                streak = state.qualifying.get(method, 0) + 1 if qualifying else 0
                state.qualifying[method] = streak
                history.append(Attempt(method, reason, start, status, failures))
                log.info(
                    "strategy.attempt",
                    extra={
                        "strategy_run": str(run_id),
                        "platform": platform,
                        "source_id": str(target.id),
                        "sequence": len(history),
                        "method": method,
                        "reason": reason.value,
                        "http_status": status,
                        "consecutive_failures": failures,
                    },
                )
                if reason == Reason.COMPLETE:
                    previous = state.last_method
                    state.probes.pop(method, None)
                    state.last_method, state.last_success, state.failures_in_a_row = method, now, 0
                    if method != primary:
                        return finish(Health.DEGRADED, Reason.FALLBACK, page=page)
                    return finish(
                        Health.HEALTHY,
                        Reason.RESTORED if previous not in (None, method) else Reason.COMPLETE,
                        page=page,
                    )
                if reason == Reason.BLOCKED:
                    state.blocked = True
                    if status == 429 or delay > 0:
                        self._cooldown[platform] = now + max(delay, 60)
                    return finish(Health.BLOCKED, reason)
                if reason in (Reason.LIMITED, Reason.DEFERRED):
                    due = now + max(delay, cap.backoff, 60 if reason == Reason.LIMITED else 0)
                    self._cooldown[platform] = due
                    return finish(Health.DEGRADED, reason, due)
                if reason in (Reason.IDENTITY, Reason.HTTP, Reason.ADAPTER):
                    state.retry_at = now + cap.recovery
                    return finish(Health.UNAVAILABLE, reason, state.retry_at)
                backoff = cap.backoff * 2 ** min(streak - 1, 12)
                if streak >= cap.threshold:
                    state.probes[method] = now + max(cap.recovery, backoff)
                    domains.add(cap.domain)
                    break
                if attempt + 1 == cap.attempts:
                    state.retry_at = now + backoff
                    return finish(Health.DEGRADED, Reason.RETRY, state.retry_at)
                await self._sleep(backoff)
        due = min(
            (
                state.probes[m]
                for m in caps
                if caps[m].domain in domains and state.probes.get(m, 0) > self._clock()
            ),
            default=self._clock(),
        )
        return finish(Health.UNAVAILABLE, Reason.EXHAUSTED, due)
