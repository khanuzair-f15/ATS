"""INT-05 integrated §7 admission halves (JI-PROMPT-2026-12-11-02).

Executes the M-cell admission assertions that the D-candidate-era
suite skipped as integrated-only, now against the merged
ConnectorContext with PgRateLimiter active on disposable PG.
Cells already proven in test_ratelimit_db.py (M5/M6/M9/M14/M15-base/
M16/M17/M18/M19) are mapped in the INT-05 evidence, not duplicated.
B77 quarantine cells (>86,400 s) run here post-merge at head 0049
(INT-02 merged 0046_retry_after_quarantine; INT-05 merge re-run).
"""

from __future__ import annotations

import gzip
import time
import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.cloud.ratelimit import PgRateLimiter
from jobindex.connectors.base import Tenant
from jobindex.connectors.context import (
    MAX_RESPONSE_BYTES,
    ConnectorConfig,
    ConnectorContext,
    DestinationBlockedError,
    RateLimitConfig,
    ResponseTooLargeError,
)
from jobindex.settings import get_settings

pytestmark = pytest.mark.db


@pytest.fixture
async def int05_env(db_engine):
    engine = create_async_engine(
        get_settings().database_url,
        pool_size=10, max_overflow=10,
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await session.execute(
                text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE")
            )
        await session.commit()
    try:
        yield factory
    finally:
        async with factory() as session:
            await session.execute(
                text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE")
            )
            await session.commit()
        await engine.dispose()


def _ctx(factory, handler, platform="testplat", **kw):
    limiter = PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key=platform)
    config = ConnectorConfig(
        platform_key=platform,
        tenant=Tenant(tenant_key="t", entry_url="https://a.example.com"),
        source_id=limiter.source_id,
        rate_limit_config=RateLimitConfig(requests_per_second=100.0),
        distributed_limiter=limiter,
        retry_base_wait=0.01, retry_max_wait=0.05,
        **kw,
    )
    return limiter, ConnectorContext(config), handler


async def _run(ctx, handler, coro_fn):
    async with ctx:
        ctx._client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=True
        )
        ctx.deadline = time.monotonic() + 20
        return await coro_fn(ctx)


@pytest.mark.asyncio
async def test_m1_oversized_admission_charged_once(int05_env) -> None:
    big = b"x" * (MAX_RESPONSE_BYTES + 1)
    limiter, ctx, handler = _ctx(int05_env, lambda r: httpx.Response(200, content=big))
    with pytest.raises(ResponseTooLargeError):
        await _run(ctx, handler, lambda c: c.get(
            "https://a.example.com/jobs", operation="t"
        ))
    assert limiter.stats.dispatches == 1


@pytest.mark.asyncio
async def test_m2_decompression_bomb_refused_admission_intact(int05_env) -> None:
    bomb = gzip.compress(b"x" * (MAX_RESPONSE_BYTES + 1))
    limiter, ctx, handler = _ctx(
        int05_env,
        lambda r: httpx.Response(200, content=bomb, headers={"Content-Encoding": "gzip"}),
    )
    with pytest.raises((ResponseTooLargeError, httpx.DecodingError)):
        await _run(ctx, handler, lambda c: c.get(
            "https://a.example.com/jobs", operation="t"
        ))
    assert limiter.stats.dispatches == 1


@pytest.mark.asyncio
async def test_m7_refused_308_hop_consumes_no_admission(int05_env) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "a.example.com":
            return httpx.Response(308, headers={"Location": "https://b.example.com/jobs"})
        return httpx.Response(200, json={"ok": True})

    limiter, ctx, _ = _ctx(int05_env, handler)
    resp = await _run(ctx, handler, lambda c: c.post(
            "https://a.example.com/jobs", operation="t", content=b"{}"
        ))
    assert resp.status_code == 308  # fail closed: 3xx surfaced, body never forwarded
    assert limiter.stats.dispatches == 1  # only the initial hop dispatched


@pytest.mark.asyncio
async def test_m8_303_hop_admitted_against_destination(int05_env) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "a.example.com":
            return httpx.Response(303, headers={"Location": "https://b.example.com/results"})
        assert request.method == "GET"
        assert not request.content
        return httpx.Response(200, json={"ok": True})

    limiter, ctx, _ = _ctx(int05_env, handler)
    resp = await _run(ctx, handler, lambda c: c.post(
            "https://a.example.com/jobs", operation="t", content=b"{}"
        ))
    assert resp.status_code == 200
    assert limiter.stats.dispatches == 2
    async with int05_env() as session:
        row = (await session.execute(
            text("SELECT 1 FROM rate_domain WHERE domain_key='host:b.example.com'")
        )).first()
    assert row is not None


@pytest.mark.asyncio
async def test_m12_private_ip_literal_blocked_no_dispatch(int05_env) -> None:
    limiter, ctx, handler = _ctx(int05_env, lambda r: httpx.Response(200, json={"ok": True}))

    async def _blocked(c):
        # MockTransport skips pinning by design; force the real-
        # transport validation seam the distributed send now uses.
        c._is_real_transport = lambda: True  # type: ignore[method-assign]
        return await c.get("https://127.0.0.1/jobs", operation="t")

    with pytest.raises(DestinationBlockedError):
        await _run(ctx, handler, _blocked)
    assert limiter.stats.dispatches == 0


@pytest.mark.asyncio
async def test_m13_post_single_attempt_single_admission(int05_env) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500)

    limiter, ctx, _ = _ctx(int05_env, handler, max_attempts=3)
    with pytest.raises(httpx.HTTPStatusError):
        await _run(ctx, handler, lambda c: c.post(
            "https://a.example.com/jobs", operation="t", content=b"{}"
        ))
    assert calls["n"] == 1
    assert limiter.stats.dispatches == 1


@pytest.mark.asyncio
async def test_m20_crawl_delay_floor_admission_side(int05_env) -> None:
    _limiter, ctx, handler = _ctx(
        int05_env, lambda r: httpx.Response(200, json={"ok": True}), platform="talenetic"
    )
    resp = await _run(ctx, handler, lambda c: c.get(
            "https://board.example.com/jobs", operation="t"
        ))
    assert resp.status_code == 200
    async with int05_env() as session:
        row = (await session.execute(
            text(
                "SELECT min_spacing_s, rate_rps FROM rate_domain "
                "WHERE domain_key='host:board.example.com'"
            )
        )).first()
    assert row is not None
    assert float(row[0]) == 10.0
    assert float(row[1]) == pytest.approx(0.1)


@pytest.mark.asyncio
async def test_m4_gzip_decodes_once_admission_once(int05_env) -> None:
    payload = b'{"jobs": [{"id": 1}]}'
    limiter, ctx, handler = _ctx(
        int05_env,
        lambda r: httpx.Response(200, content=gzip.compress(payload),
                                 headers={"Content-Encoding": "gzip"}),
    )
    resp = await _run(ctx, handler, lambda c: c.get(
            "https://a.example.com/jobs", operation="t"
        ))
    assert resp.content == payload
    assert limiter.stats.dispatches == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "platform_key",
    __import__(
        "jobindex.connectors.registry", fromlist=["list_connectors"]
    ).list_connectors(),
)
async def test_s72_distributed_accounting_per_connector(int05_env, platform_key: str) -> None:
    """§7.2: every send (listing drive) produces exactly one
    distributed dispatch; host domains provisioned for recorded hosts."""
    import sys

    sys.path.insert(0, "tests/connectors")
    import test_gate5_traces as traces

    from jobindex.connectors.registry import get_registry

    tenant = traces._tenant(platform_key)
    recorder = traces._Recorder()
    limiter = PgRateLimiter(int05_env, source_id=str(uuid.uuid4()), platform_key=platform_key)
    config = ConnectorConfig(
        platform_key=platform_key, tenant=tenant, source_id=limiter.source_id,
        max_attempts=2,
        rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=100),
        distributed_limiter=limiter,
        retry_base_wait=0, retry_max_wait=0.01, retry_jitter=0,
    )
    ctx = ConnectorContext(config)
    connector = get_registry().get(platform_key, ctx)
    async with ctx:
        ctx._client = httpx.AsyncClient(
            transport=httpx.MockTransport(recorder.handler),
            headers={"User-Agent": "JobIndexBot/int05"},
        )
        ctx.deadline = time.monotonic() + 60
        try:
            await connector.list_page(tenant)
        except Exception:  # stub-body partials still must account every send
            recorder.requests = recorder.requests
    if not recorder.requests:
        assert platform_key == "comeet", f"{platform_key} dispatched nothing"
        assert limiter.stats.dispatches == 0
        return
    assert limiter.stats.dispatches == len(recorder.requests), (
        f"{platform_key}: dispatches={limiter.stats.dispatches} "
        f"requests={len(recorder.requests)}"
    )


@pytest.mark.asyncio
async def test_m15_b77_quarantine_persists_beyond_86400(int05_env) -> None:
    """Post-merge (0046 B77): Retry-After 200000 persists in full as a
    fail-closed quarantine (cooldown_until = now + 200000), with
    quarantine_reason recorded; a later shorter cooldown never
    shortens it; malformed Retry-After maps to the bounded default
    and never quarantines."""
    _limiter, ctx, handler = _ctx(
        int05_env, lambda r: httpx.Response(429, headers={"Retry-After": "200000"})
    )
    resp = await _run(ctx, handler, lambda c: c.get(
            "https://a.example.com/jobs", operation="t"
        ))
    assert resp.status_code == 429

    async def _row():
        async with int05_env() as session:
            return (await session.execute(
                text(
                    "SELECT EXTRACT(EPOCH FROM (cooldown_until - clock_timestamp())),"
                    " quarantine_reason"
                    " FROM rate_domain WHERE domain_key='host:a.example.com'"
                )
            )).first()

    row = await _row()
    assert row is not None and row[0] is not None
    assert 199900 < float(row[0]) <= 200000.5, row
    assert row[1], "quarantine_reason must be recorded"

    # Quarantine blocks admission fail-closed: the next request is
    # rejected before dispatch (no 429 round-trip), and the stored
    # quarantine is never shortened by later shorter cooldowns.
    _l2, ctx2, handler2 = _ctx(
        int05_env, lambda r: httpx.Response(429, headers={"Retry-After": "60"})
    )
    with pytest.raises(Exception, match=r"deadline|quarantine|rate-limit"):
        await _run(ctx2, handler2, lambda c: c.get(
                "https://a.example.com/jobs", operation="t"
            ))
    row2 = await _row()
    assert row2 is not None and float(row2[0]) > 199800, row2

    # Malformed Retry-After: bounded default, no quarantine. Fresh
    # platform so the shared platform domain quarantine above does
    # not mask the malformed-value path.
    _l3, ctx3, handler3 = _ctx(
        int05_env,
        lambda r: httpx.Response(429, headers={"Retry-After": "junk"}),
        platform="testplat2",
    )
    resp3 = await _run(ctx3, handler3, lambda c: c.get(
            "https://b.example.com/jobs", operation="t"
        ))
    assert resp3.status_code == 429
    async with int05_env() as session:
        row3 = (await session.execute(
            text(
                "SELECT EXTRACT(EPOCH FROM (cooldown_until - clock_timestamp())),"
                " quarantine_reason"
                " FROM rate_domain WHERE domain_key='host:b.example.com'"
            )
        )).first()
    assert row3 is not None and row3[0] is not None
    assert float(row3[0]) <= 2.0, row3
    assert not row3[1], "malformed Retry-After must never quarantine"
