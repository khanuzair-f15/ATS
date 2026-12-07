"""Deadline + limiter correctness tests (PERF-2026-12-07-02/03/04).

Bucket math is verified with a deterministic fake clock; context
integration uses calibrated wall-clock checks. The two-context test
documents PERF-2026-12-07-06: limiter state is per ConnectorContext,
so concurrent contexts can exceed the aggregate source rate — an
activation blocker recorded in the problem register, not a behavior
these tests endorse.
"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from jobindex.connectors.base import Tenant
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    DeadlineExceeded,
    RateLimitConfig,
    TokenBucket,
    derive_detail_budget,
    persistence_reserve_s,
)


class FakeClock:
    """Monotonic clock advanced only by fake sleeps."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []
        self._real_sleep = asyncio.sleep

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, duration: float) -> None:
        self.sleeps.append(duration)
        self.now += duration
        await self._real_sleep(0)


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    clock = FakeClock()
    monkeypatch.setattr("jobindex.connectors.context.time.monotonic", clock.monotonic)
    monkeypatch.setattr("jobindex.connectors.context.asyncio.sleep", clock.sleep)
    return clock


class TestTokenBucketFakeClock:
    @pytest.mark.asyncio
    async def test_sequential_pacing_exact(self, fake_clock: FakeClock) -> None:
        bucket = TokenBucket(rate_per_second=0.5, burst=1)
        completions = []
        for _ in range(5):
            await bucket.take()
            completions.append(fake_clock.now)
        # First take spends the burst token; each later take is spaced
        # exactly 1/rate. The pre-fix bucket alternated ~1.8s/~0.4s.
        assert completions == [1000.0, 1002.0, 1004.0, 1006.0, 1008.0]

    @pytest.mark.asyncio
    async def test_burst_then_spacing(self, fake_clock: FakeClock) -> None:
        bucket = TokenBucket(rate_per_second=2.0, burst=3)
        completions = []
        for _ in range(5):
            await bucket.take()
            completions.append(fake_clock.now)
        assert completions == [1000.0, 1000.0, 1000.0, 1000.5, 1001.0]

    @pytest.mark.asyncio
    async def test_concurrent_pacing_no_over_admission(self, fake_clock: FakeClock) -> None:
        bucket = TokenBucket(rate_per_second=1.0, burst=1)
        completions: list[float] = []

        async def worker() -> None:
            await bucket.take()
            completions.append(fake_clock.now)

        await asyncio.gather(*(worker() for _ in range(4)))
        # Four concurrent callers reserve distinct slots (0,1,2,3s):
        # three 1s waits, 4 sends spread over 3s at 1 rps with burst 1.
        # (Completion timestamps would all read the final fake time;
        # the waits are the pacing evidence.)
        assert sorted(fake_clock.sleeps) == [1.0, 1.0, 1.0]
        assert fake_clock.now == 1003.0

    @pytest.mark.asyncio
    async def test_deadline_take_raises_without_consuming(
        self, fake_clock: FakeClock
    ) -> None:
        bucket = TokenBucket(rate_per_second=0.5, burst=1)
        await bucket.take()  # spend burst
        with pytest.raises(DeadlineExceeded):
            await bucket.take(deadline=fake_clock.now + 1.0)  # needs 2s
        # The rejected take consumed nothing: the next token is still
        # available at +2s, not +4s.
        await bucket.take(deadline=fake_clock.now + 2.0)
        assert fake_clock.now == 1002.0

    @pytest.mark.asyncio
    async def test_cancelled_wait_consumes_slot(self) -> None:
        # Wall-clock: cancellation needs a real in-flight sleep.
        bucket = TokenBucket(rate_per_second=1.0, burst=1)
        await bucket.take()
        task = asyncio.create_task(bucket.take())
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # Slot consumed by the cancelled reservation: the next take
        # waits for the following slot (~1.95s), never over-admitting.
        started = time.monotonic()
        await bucket.take()
        assert time.monotonic() - started >= 1.5


class TestDeriveDetailBudget:
    def test_budget_fits_deadline_minus_reserve(self) -> None:
        budget = derive_detail_budget(
            now=0.0,
            deadline=15.0,
            reserve_s=persistence_reserve_s(140),
            allowance_s=1.0,
            rate_per_second=0.5,
            available_tokens=0.0,
            burst=1.0,
            cap=20,
        )
        # Horizon 12.38s; simulated finishes at 3,6,9,12 -> 4 calls
        # (refill during wait+allowance caps at burst 1, so each call
        # starts from 0 tokens: 2s wait + 1s allowance per call).
        assert budget == 4

    def test_cap_binds_at_high_rate(self) -> None:
        budget = derive_detail_budget(
            now=0.0,
            deadline=15.0,
            reserve_s=1.5,
            allowance_s=0.1,
            rate_per_second=100.0,
            available_tokens=200.0,
            burst=200.0,
            cap=20,
        )
        assert budget == 20

    def test_no_time_no_budget(self) -> None:
        budget = derive_detail_budget(
            now=10.0,
            deadline=11.0,
            reserve_s=2.0,
            allowance_s=1.0,
            rate_per_second=0.5,
            available_tokens=1.0,
            burst=1.0,
            cap=20,
        )
        assert budget == 0

    def test_reserve_scales_with_postings(self) -> None:
        assert persistence_reserve_s(140) == pytest.approx(2.62)
        assert persistence_reserve_s(1500) == pytest.approx(13.5)


def _context(tenant: Tenant, **overrides: object) -> ConnectorContext:
    kwargs: dict[str, object] = {
        "platform_key": "test",
        "tenant": tenant,
        "source_id": "src-deadline",
        "rate_limit_config": RateLimitConfig(
            requests_per_second=1000.0, max_concurrency=10, burst_allowance=100
        ),
        "retry_base_wait": 0.01,
        "retry_max_wait": 0.05,
    }
    kwargs.update(overrides)
    return ConnectorContext(ConnectorConfig(**kwargs))  # type: ignore[arg-type]


class TestContextDeadline:
    @pytest.fixture
    def tenant(self) -> Tenant:
        return Tenant(tenant_key="test", entry_url="https://example.com")

    @pytest.mark.asyncio
    async def test_deadline_passed_raises_before_request(self, tenant: Tenant) -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={})

        async with _context(tenant) as ctx:
            ctx._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            ctx.deadline = time.monotonic() - 1
            with pytest.raises(DeadlineExceeded):
                await ctx.get(
                    "https://api.example.com/jobs", operation="test.list", public_read=True
                )
        assert calls == 0

    @pytest.mark.asyncio
    async def test_slow_request_bounded_by_deadline(self, tenant: Tenant) -> None:
        seen_timeouts: list[dict] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            # MockTransport does not enforce timeouts; assert the bound
            # we hand to the transport, then behave like a read timeout.
            seen_timeouts.append(request.extensions.get("timeout", {}))
            raise httpx.ReadTimeout("simulated", request=request)

        async with _context(tenant) as ctx:
            ctx._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            ctx.deadline = time.monotonic() + 0.3
            started = time.monotonic()
            with pytest.raises((DeadlineExceeded, httpx.TimeoutException)):
                await ctx.get(
                    "https://api.example.com/jobs", operation="test.list", public_read=True
                )
            assert time.monotonic() - started < 2.0
        assert seen_timeouts and seen_timeouts[0]["read"] <= 0.35

    @pytest.mark.asyncio
    async def test_detail_operation_single_attempt(self, tenant: Tenant) -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(503, json={})

        async with _context(tenant) as ctx:
            ctx._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            with pytest.raises(httpx.HTTPStatusError):
                await ctx.get(
                    "https://api.example.com/jobs/1",
                    operation="test.detail",
                    public_read=True,
                )
        assert calls == 1  # optional detail: one total attempt

    @pytest.mark.asyncio
    async def test_listing_operation_uses_total_attempts(self, tenant: Tenant) -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(503, json={})

        async with _context(tenant) as ctx:
            ctx._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            with pytest.raises(httpx.HTTPStatusError):
                await ctx.get(
                    "https://api.example.com/jobs", operation="test.list", public_read=True
                )
        assert calls == 3  # max_attempts=3 total attempts

    @pytest.mark.asyncio
    async def test_explicit_max_attempts_overrides_detail_posture(
        self, tenant: Tenant
    ) -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(503, json={})

        async with _context(tenant) as ctx:
            ctx._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            with pytest.raises(httpx.HTTPStatusError):
                await ctx.get(
                    "https://api.example.com/jobs/1",
                    operation="test.detail",
                    public_read=True,
                    max_attempts=2,
                )
        assert calls == 2

    @pytest.mark.asyncio
    async def test_retry_wait_capped_by_deadline(self, tenant: Tenant) -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(503, json={})

        async with _context(tenant, retry_base_wait=5.0, retry_max_wait=30.0) as ctx:
            ctx._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            ctx.deadline = time.monotonic() + 0.4
            started = time.monotonic()
            with pytest.raises((DeadlineExceeded, httpx.HTTPStatusError)):
                await ctx.get(
                    "https://api.example.com/jobs", operation="test.list", public_read=True
                )
            # The 5s+ retry wait must not sleep past the deadline.
            assert time.monotonic() - started < 2.0


class TestDistributedLimiterBlocker:
    """PERF-2026-12-07-06: per-context buckets do not coordinate.

    Two ConnectorContexts (two tasks/processes) pacing the same host
    at 0.5 rps each deliver ~1.0 rps aggregate. Process-local tests
    cannot claim source-wide enforcement; the register records this
    as an activation blocker.
    """

    @pytest.mark.asyncio
    async def test_two_contexts_exceed_aggregate_rate(
        self, fake_clock: FakeClock
    ) -> None:
        tenant = Tenant(tenant_key="test", entry_url="https://example.com")
        config = ConnectorConfig(
            platform_key="test",
            tenant=tenant,
            source_id="src-a",
            rate_limit_config=RateLimitConfig(
                requests_per_second=0.5, max_concurrency=10, burst_allowance=1
            ),
        )
        ctx_a = ConnectorContext(config)
        ctx_b = ConnectorContext(
            ConnectorConfig(
                platform_key="test",
                tenant=tenant,
                source_id="src-b",
                rate_limit_config=RateLimitConfig(
                    requests_per_second=0.5, max_concurrency=10, burst_allowance=1
                ),
            )
        )
        send_times: list[float] = []

        async def send(ctx: ConnectorContext) -> None:
            async with ctx._rate_limiter.acquire(
                "https://api.example.com/jobs", ctx.config.rate_limit_config
            ):
                send_times.append(fake_clock.now)

        # Each context sends 3 requests; coordinated pacing at 0.5 rps
        # would spread 6 sends over 10s. Per-context buckets finish in
        # 4s: four 2s waits total (two per context), i.e. ~1.0 rps
        # aggregate against a 0.5 rps configured source limit.
        await asyncio.gather(
            send(ctx_a), send(ctx_a), send(ctx_a),
            send(ctx_b), send(ctx_b), send(ctx_b),
        )
        assert len(send_times) == 6
        pacing_waits = sorted(s for s in fake_clock.sleeps if s >= 1.0)  # exclude jitter
        assert len(pacing_waits) == 4
        assert all(1.7 <= w <= 2.0 for w in pacing_waits), pacing_waits
        # Coordinated 0.5 rps pacing of 6 sends needs 5 waits (~10s);
        # per-context buckets need only 4 (~8s of waits, overlapped
        # across contexts in real time).
        assert sum(pacing_waits) <= 8.5
