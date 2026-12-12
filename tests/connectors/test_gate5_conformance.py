"""Gate 5 §7 conformance — D-side halves of M3/M4/M7/M8/M14/M15/M20.

Contract: GATE5_CONTRACTS_V1.md §7.1 (B56); D mapping:
docs/track-d/GATE5_CONFORMANCE_PLAN.md. The merged ConnectorContext
(B admission per attempt/per hop around D's send path) does not exist
on the D candidate, so every cell's admission-trace assertion is
integrated-only by construction. This module proves the send-path
halves on the D candidate and marks the admission halves as explicit
skips naming the Step 6 merged context — they are never faked.

M3 note: the cell is "A21 declared-length mismatch" (declared
Content-Length vs actual streamed bytes), per §7.1 and the plan.

M4 uses a real-socket localhost server (MockTransport is explicitly
insufficient per §7.1). The real transport triggers A24 pinning;
``resolve_public_ips`` is patched to loopback for these tests only —
pinning itself is M11/M12's cell, covered in test_shared_security.py.
The decode path (httpcore framing + httpx decoders + _send_bounded
rebuild) is fully real.
"""

from __future__ import annotations

import gzip
import os
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import pytest

from jobindex.connectors import csod
from jobindex.connectors.base import Tenant
from jobindex.connectors.context import (
    MAX_RESPONSE_BYTES,
    ConnectorConfig,
    ConnectorContext,
    DestinationBlockedError,
    RateLimitConfig,
    ResponseTooLargeError,
    TokenBucket,
)
from jobindex.connectors.html_engine import RobotsGate, robots_crawl_delay

INTEGRATED_ONLY = (
    "integrated-only stub: merged ConnectorContext exists; real coverage "
    "is DB-marked tests/db/test_gate5_int05_db.py (skip reconciled "
    "2026-12-12, CI-2026-12-12-04)"
)

BODY = b'{"jobs": [{"id": 1, "title": "Engineer"}]}'


# ---------------------------------------------------------------------------
# Context helpers (pattern: tests/connectors/test_shared_security.py)
# ---------------------------------------------------------------------------


def _context(
    handler: Callable[[httpx.Request], httpx.Response], **overrides: Any
) -> ConnectorContext:
    tenant = Tenant(tenant_key="test", entry_url="https://example.com/careers")
    kwargs: dict[str, Any] = {
        "rate_limit_config": RateLimitConfig(requests_per_second=1000, burst_allowance=50),
        "retry_base_wait": 0,
        "retry_max_wait": 0.01,
        "retry_jitter": 0,
    }
    kwargs.update(overrides)
    config = ConnectorConfig(platform_key="test", tenant=tenant, source_id="src-test", **kwargs)
    context = ConnectorContext(config)
    context._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        headers={"Authorization": "Bearer test-token", "User-Agent": "JobIndexBot/test"},
    )
    return context


# ---------------------------------------------------------------------------
# Real-socket server for M3/M4
# ---------------------------------------------------------------------------


class _RecordedRequest:
    def __init__(self, method: str, path: str, headers: dict[str, str], body: bytes) -> None:
        self.method = method
        self.path = path
        self.headers = headers
        self.body = body


class _Server:
    """Threaded loopback HTTP/1.1 server serving raw wire bytes."""

    def __init__(self) -> None:
        self.inner_gzip: bytes = b""
        self.requests: list[_RecordedRequest] = []
        self.routes: dict[str, Callable[[BaseHTTPRequestHandler], None]] = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: object) -> None:
                pass

            def _handle(self) -> None:
                # /results answers without reading a body: the M8 hop
                # must arrive bodyless, and a stale Content-Length
                # there must be observable, not waited on.
                length = int(self.headers.get("Content-Length") or 0)
                if self.path == "/results":
                    length = 0
                body = self.rfile.read(length) if length else b""
                outer.requests.append(
                    _RecordedRequest(
                        self.command,
                        self.path,
                        {k.lower(): v for k, v in self.headers.items()},
                        body,
                    )
                )
                route = outer.routes.get(self.path)
                if route is None:
                    self.send_response_only(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                route(self)

            do_GET = _handle
            do_POST = _handle

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()

    def hits(self, path: str) -> int:
        return sum(1 for r in self.requests if r.path == path)


def _send_raw(
    handler: BaseHTTPRequestHandler,
    status: int,
    headers: list[tuple[str, str]],
    body: bytes,
    *,
    close: bool = False,
) -> None:
    handler.send_response_only(status)
    for name, value in headers:
        handler.send_header(name, value)
    handler.end_headers()
    if body:
        handler.wfile.write(body)
    if close:
        handler.close_connection = True


def _send_chunked(
    handler: BaseHTTPRequestHandler,
    status: int,
    headers: list[tuple[str, str]],
    chunks: list[bytes],
) -> None:
    handler.send_response_only(status)
    for name, value in headers:
        handler.send_header(name, value)
    handler.send_header("Transfer-Encoding", "chunked")
    handler.end_headers()
    for chunk in chunks:
        handler.wfile.write(f"{len(chunk):X}\r\n".encode())
        handler.wfile.write(chunk)
        handler.wfile.write(b"\r\n")
    handler.wfile.write(b"0\r\n\r\n")


@pytest.fixture
def server() -> Iterator[_Server]:
    srv = _Server()
    gz = gzip.compress(BODY)
    srv.inner_gzip = gz  # exact bytes for the double-encode control
    srv.routes["/gzip-cl"] = lambda h: _send_raw(
        h, 200, [("Content-Encoding", "gzip"), ("Content-Length", str(len(gz)))], gz
    )
    srv.routes["/gzip-chunked"] = lambda h: _send_chunked(
        h, 200, [("Content-Encoding", "gzip")], [gz[:5], gz[5:]]
    )
    srv.routes["/redir-gzip"] = lambda h: _send_raw(
        h, 302, [("Location", "/gzip-cl"), ("Content-Length", "0")], b""
    )
    double = gzip.compress(gz)
    srv.routes["/gzip-double"] = lambda h: _send_raw(
        h, 200, [("Content-Encoding", "gzip"), ("Content-Length", str(len(double)))], double
    )
    srv.routes["/overdeclared"] = lambda h: _send_raw(
        h, 200, [("Content-Length", "100000")], b"short", close=True
    )
    srv.routes["/underdeclared"] = lambda h: _send_raw(
        h, 200, [("Content-Length", "5")], b"A" * 5 + b"B" * 95, close=True
    )
    srv.routes["/ok"] = lambda h: _send_raw(h, 200, [("Content-Length", str(len(BODY)))], BODY)

    def malformed_oversize(h: BaseHTTPRequestHandler) -> None:
        chunk = b"x" * (1024 * 1024)
        chunks = [chunk] * (MAX_RESPONSE_BYTES // len(chunk) + 1)
        _send_chunked(h, 200, [("Content-Length", "abc")], chunks)

    srv.routes["/malformed-oversize"] = malformed_oversize
    srv.routes["/search303"] = lambda h: _send_raw(
        h, 303, [("Location", "/results"), ("Content-Length", "0")], b""
    )
    srv.routes["/results"] = lambda h: _send_raw(h, 200, [("Content-Length", "2")], b"ok")
    srv.start()
    try:
        yield srv
    finally:
        srv.stop()


def _real_context(
    server: _Server, monkeypatch: pytest.MonkeyPatch, **overrides: Any
) -> ConnectorContext:
    async def fake_resolve(host: str, port: int) -> list[str]:
        return ["127.0.0.1"]

    monkeypatch.setattr("jobindex.connectors.context.resolve_public_ips", fake_resolve)
    tenant = Tenant(tenant_key="test", entry_url=f"{server.origin}/careers")
    kwargs: dict[str, Any] = {
        "rate_limit_config": RateLimitConfig(requests_per_second=1000, burst_allowance=50),
        "retry_base_wait": 0,
        "retry_max_wait": 0.01,
        "retry_jitter": 0,
        "max_attempts": 1,
    }
    kwargs.update(overrides)
    config = ConnectorConfig(platform_key="test", tenant=tenant, source_id="src-test", **kwargs)
    context = ConnectorContext(config)
    context._client = httpx.AsyncClient(
        transport=httpx.AsyncHTTPTransport(),
        headers={"User-Agent": "JobIndexBot/test"},
    )
    return context


# ---------------------------------------------------------------------------
# M3 — A21 declared-length mismatch
# ---------------------------------------------------------------------------


async def test_m3_overdeclared_length_fails_closed(
    server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Declared 100000 bytes, 5 delivered, connection closed: the read
    # must fail, never return a truncated "success" body.
    ctx = _real_context(server, monkeypatch)
    with pytest.raises(httpx.TransportError):
        await ctx.get(f"{server.origin}/overdeclared", operation="test.list")
    assert server.hits("/overdeclared") == 1


async def test_m3_underdeclared_length_never_materializes_extra_bytes(
    server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Declared 5, 100 sent: framing honors the declaration (body is
    # exactly the declared 5 bytes) and the surplus never contaminates
    # a later response on the same client.
    ctx = _real_context(server, monkeypatch)
    response = await ctx.get(f"{server.origin}/underdeclared", operation="test.list")
    assert response.content == b"A" * 5
    followup = await ctx.get(f"{server.origin}/ok", operation="test.list")
    assert followup.content == BODY


async def test_m3_malformed_length_fails_closed_on_wire(
    server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Measured: httpcore rejects a malformed Content-Length at the
    # transport ("bad Content-Length") before _send_bounded streams —
    # the request fails closed and no body is ever returned.
    ctx = _real_context(server, monkeypatch)
    with pytest.raises(httpx.TransportError):
        await ctx.get(f"{server.origin}/malformed-oversize", operation="test.list")


async def test_m3_malformed_length_streaming_cap_binds_actual_bytes() -> None:
    # The context.py ValueError branch (malformed length ignored,
    # streaming cap applies) is reachable when the transport delivers
    # the header: a bogus declaration cannot bypass the A21 bound.
    big = b"x" * (MAX_RESPONSE_BYTES + 1)
    ctx = _context(
        lambda request: httpx.Response(
            200, content=big, headers={"Content-Length": "abc"}, request=request
        )
    )
    with pytest.raises(ResponseTooLargeError):
        await ctx.get("https://example.com/jobs", operation="test.list")


@pytest.mark.skip(reason=f"M3 admission trace intact — {INTEGRATED_ONLY}")
async def test_m3_admission_trace_intact() -> None:
    pass


# ---------------------------------------------------------------------------
# M4 — live-gzip decodes exactly once (real decode path)
# ---------------------------------------------------------------------------


async def test_m4_live_gzip_content_length(
    server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _real_context(server, monkeypatch)
    response = await ctx.get(f"{server.origin}/gzip-cl", operation="test.list")
    assert response.content == BODY
    assert "content-encoding" not in response.headers
    assert response.headers["content-length"] == str(len(BODY))
    assert server.hits("/gzip-cl") == 1
    assert "gzip" in server.requests[0].headers.get("accept-encoding", "")


async def test_m4_live_gzip_chunked(server: _Server, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _real_context(server, monkeypatch)
    response = await ctx.get(f"{server.origin}/gzip-chunked", operation="test.list")
    assert response.content == BODY
    assert "content-encoding" not in response.headers
    assert response.headers["content-length"] == str(len(BODY))
    assert server.hits("/gzip-chunked") == 1


async def test_m4_live_gzip_behind_302(server: _Server, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _real_context(server, monkeypatch)
    response = await ctx.get(f"{server.origin}/redir-gzip", operation="test.list")
    assert response.content == BODY
    assert "content-encoding" not in response.headers
    assert server.hits("/redir-gzip") == 1
    assert server.hits("/gzip-cl") == 1


async def test_m4_double_encoded_decodes_exactly_once(
    server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Negative control: gzip(gzip(body)) must surface as the inner
    # gzip bytes — decoded exactly once, never silently to `body`.
    ctx = _real_context(server, monkeypatch)
    response = await ctx.get(f"{server.origin}/gzip-double", operation="test.list")
    assert response.content == server.inner_gzip
    assert response.content != BODY
    assert gzip.decompress(response.content) == BODY


class _RetainingEncodingContext(ConnectorContext):
    """Known-bad rehearsal double: the pre-8039f3d rebuild.

    Identical to _send_bounded except the wire Content-Encoding is
    carried onto the rebuilt response over already-decoded bytes.
    """

    async def _send_bounded(self, request: httpx.Request) -> httpx.Response:
        client = self._client
        assert client is not None
        if self._is_real_transport():
            request = await self._pin_destination(request)
        response = await client.send(request, stream=True, follow_redirects=False)
        try:
            body = b"".join([chunk async for chunk in response.aiter_bytes()])
        finally:
            await response.aclose()
        headers = httpx.Headers(response.headers)
        headers["content-length"] = str(len(body))
        return httpx.Response(response.status_code, headers=headers, content=body, request=request)


async def test_m4_known_bad_rehearsal_fails_with_decoding_error(
    server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Proves the M4 cases detect the defect class: the same wire
    # response through the retaining-encoding rebuild raises
    # DecodingError (httpx decodes the plain body a second time).
    ctx = _real_context(server, monkeypatch)
    bad = _RetainingEncodingContext(ctx.config)
    bad._client = ctx._client
    with pytest.raises(httpx.DecodingError):
        await bad.get(f"{server.origin}/gzip-cl", operation="test.list")


@pytest.mark.skip(
    reason=f"M4 admission charged once (302 case: twice, destination host) — {INTEGRATED_ONLY}"
)
async def test_m4_admission_charged_once() -> None:
    pass


# ---------------------------------------------------------------------------
# M7 — 307/308 cross-origin refusal
# ---------------------------------------------------------------------------


async def test_m7_cross_origin_308_refused_hop_not_dispatched() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            308, headers={"Location": "https://other.example.net/jobs"}, request=request
        )

    ctx = _context(handler)
    with pytest.raises(DestinationBlockedError):
        await ctx.post(
            "https://example.com/search",
            json={"q": "x"},
            operation="test.search",
            post_read_only=True,
        )
    assert len(seen) == 1  # the refused hop was never dispatched
    assert seen[0].url.host == "example.com"


async def test_m7_cross_origin_308_get_refused_fail_closed() -> None:
    # Implementation pin: 307/308 cross-origin fails closed for every
    # method (context.py A23 branch), not only body-carrying ones.
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            308, headers={"Location": "https://other.example.net/jobs"}, request=request
        )

    ctx = _context(handler)
    with pytest.raises(DestinationBlockedError):
        await ctx.get("https://example.com/jobs", operation="test.list")
    assert len(seen) == 1


async def test_m7_same_origin_308_preserves_method_and_body() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/search":
            return httpx.Response(308, headers={"Location": "/search2"}, request=request)
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(handler)
    response = await ctx.post(
        "https://example.com/search",
        json={"q": "x"},
        operation="test.search",
        post_read_only=True,
    )
    assert response.status_code == 200
    assert seen[1].method == "POST"
    assert seen[1].content == seen[0].content


@pytest.mark.skip(reason=f"M7 refused hop consumes no admission — {INTEGRATED_ONLY}")
async def test_m7_refused_hop_not_admitted() -> None:
    pass


# ---------------------------------------------------------------------------
# M8 — 301/302/303 bodyless conversion
# ---------------------------------------------------------------------------


# DEFECT (found by this cell, 2026-12-09; ERR-D-2026-194, fixed
# 2026-12-10): the A23 conversion popped Title-Case names from
# dict(current.headers), whose keys are lowercase — the pops were
# no-ops, so a stale Content-Length/Content-Type survived on the
# bodyless GET hop. Fixed by carrying httpx.Headers (case-insensitive
# pops) in _send_with_redirect_policy. Assertions below unchanged.


@pytest.mark.parametrize("status", [301, 302, 303])
async def test_m8_post_converted_to_bodyless_get(status: int) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/search":
            return httpx.Response(status, headers={"Location": "/results"}, request=request)
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(handler)
    response = await ctx.post(
        "https://example.com/search",
        json={"q": "x"},
        operation="test.search",
        post_read_only=True,
    )
    assert response.status_code == 200
    hop = seen[1]
    assert hop.method == "GET"
    assert hop.content == b""
    assert "content-length" not in hop.headers
    assert "content-type" not in hop.headers
    assert "transfer-encoding" not in hop.headers


async def test_m8_post_303_cross_origin_also_strips_credentials() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "example.com":
            return httpx.Response(
                303,
                headers={"Location": "https://other.example.net/results"},
                request=request,
            )
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(handler)
    response = await ctx.post(
        "https://example.com/search",
        json={"q": "x"},
        operation="test.search",
        post_read_only=True,
    )
    assert response.status_code == 200
    hop = seen[1]
    assert hop.method == "GET"
    assert hop.content == b""
    assert "authorization" not in hop.headers
    assert "content-length" not in hop.headers
    assert "content-type" not in hop.headers


async def test_m8_post_303_real_wire_hop_headers(
    server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Wire-level severity evidence for the defect above: what the
    # server actually receives on the converted hop.
    ctx = _real_context(server, monkeypatch)
    response = await ctx.post(
        f"{server.origin}/search303",
        json={"q": "x"},
        operation="test.search",
        post_read_only=True,
    )
    assert response.status_code == 200
    hop = next(r for r in server.requests if r.path == "/results")
    assert hop.method == "GET"
    assert "content-length" not in hop.headers
    assert "content-type" not in hop.headers


@pytest.mark.skip(reason=f"M8 hop admitted against destination host — {INTEGRATED_ONLY}")
async def test_m8_hop_admitted_against_destination() -> None:
    pass


# ---------------------------------------------------------------------------
# M14 — POST post_read_only=True: fresh reservation + shared cooldowns
# ---------------------------------------------------------------------------


async def test_m14_retry_consumes_fresh_token_each_attempt() -> None:
    # D-side analogue of "every retry consumes a fresh reservation":
    # each attempt re-enters the limiter acquire and takes a new
    # token; no attempt reuses the previous attempt's slot.
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("boom", request=request)
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(
        handler,
        max_attempts=3,
        rate_limit_config=RateLimitConfig(requests_per_second=0.001, burst_allowance=2),
    )
    before, _rate, _burst = await ctx.rate_snapshot("https://example.com/search")
    response = await ctx.post(
        "https://example.com/search", json={}, operation="test.search", post_read_only=True
    )
    after, _rate, _burst = await ctx.rate_snapshot("https://example.com/search")
    assert response.status_code == 200
    assert calls == 2
    # Two attempts consumed two tokens (refill at 0.001 rps is
    # negligible over the test's lifetime).
    assert before - after >= 1.95


async def test_m14_readonly_post_retry_honors_retry_after() -> None:
    # Shared-cooldown D-side half: the Retry-After wait strategy
    # governs read-only POST retries exactly as GET retries.
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "1"}, request=request)
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(handler, max_attempts=3, retry_max_wait=5)
    started = time.monotonic()
    response = await ctx.post(
        "https://example.com/search", json={}, operation="test.search", post_read_only=True
    )
    elapsed = time.monotonic() - started
    assert response.status_code == 200
    assert calls == 2
    assert elapsed >= 0.95


async def test_m14_non_readonly_post_never_retries_even_on_429() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "0"}, request=request)

    ctx = _context(handler, max_attempts=3)
    with pytest.raises(httpx.HTTPStatusError):
        await ctx.post("https://example.com/search", json={}, operation="test.search")
    assert calls == 1


@pytest.mark.skip(
    reason="M14 fresh distributed reservation + shared-domain cooldown "
    f"across workers — {INTEGRATED_ONLY}"
)
async def test_m14_distributed_reservation_and_shared_cooldown() -> None:
    pass


# ---------------------------------------------------------------------------
# M15 — 429 / Retry-After
# ---------------------------------------------------------------------------


async def test_m15_retry_after_seconds_wait_applied() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "1"}, request=request)
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(handler, max_attempts=3, retry_max_wait=5)
    started = time.monotonic()
    response = await ctx.get("https://example.com/jobs", operation="test.list")
    elapsed = time.monotonic() - started
    assert response.status_code == 200
    assert calls == 2
    assert elapsed >= 0.95


async def test_m15_retry_after_http_date_wait_applied() -> None:
    calls = 0
    retry_at = format_datetime(datetime.now(UTC) + timedelta(seconds=2), usegmt=True)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": retry_at}, request=request)
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(handler, max_attempts=3, retry_max_wait=5)
    started = time.monotonic()
    response = await ctx.get("https://example.com/jobs", operation="test.list")
    elapsed = time.monotonic() - started
    assert response.status_code == 200
    assert calls == 2
    # HTTP-date has one-second resolution; a +2s date waits >= 1s.
    assert elapsed >= 0.95


def _disposable_dsn() -> str | None:
    dsn = os.environ.get("JOBINDEX_DATABASE_URL", "")
    if "disposable" not in dsn or "127.0.0.1" not in dsn:
        return None
    return dsn


@pytest.mark.skipif(
    _disposable_dsn() is None,
    reason="M15 persistence half needs JOBINDEX_DATABASE_URL at a disposable loopback PG",
)
async def test_m15_persisted_cooldown_blocks_claim_until_expiry() -> None:
    """Persisted platform cooldown gates dispatch; composition never early.

    D-side persistence surface: platform.strategy_cooldown_until
    (written by strategy_worker from a 429-derived cooldown) plus
    strategy_next_at and source.backoff_until, all enforced by the
    strategy claim SQL. The integrated half (B note_rate_limited on
    host+platform+shared domains) is marked separately below.
    """
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from jobindex.cloud import queue
    from jobindex.db.enums import TenantStatus, TransportClass
    from jobindex.db.models import Source

    dsn = _disposable_dsn()
    assert dsn is not None  # skipif guard above
    engine = create_async_engine(dsn)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    token = f"gate5m15{int(time.time())}"
    try:
        async with sessions() as session:
            source = Source(
                platform_key="greenhouse",
                connector="greenhouse",
                tenant_key=token,
                entry_url=f"https://job-boards.greenhouse.io/{token}",
                enabled=False,
                tenant_status=TenantStatus.VALIDATED,
                transport_class=TransportClass.API_JSON,
                config={"strategy_methods": ["official_api"]},
                rate_limit_rps=10,
            )
            session.add(source)
            await session.flush()
            source_id = source.id
            await session.execute(
                text(
                    "INSERT INTO serverless_task_queue(source_id,task_kind) "
                    "VALUES (:source,'strategy_refresh')"
                ),
                {"source": source_id},
            )
            await session.execute(
                text(
                    "UPDATE platform SET strategy_next_at=NULL, "
                    "strategy_cooldown_until=NULL WHERE key='greenhouse'"
                )
            )
            await session.commit()

            async def claim() -> list[dict[str, Any]]:
                claimed = await queue.claim_batch(session, "gate5-m15", 1, strategy=True)
                await session.rollback()
                return claimed

            # Persisted cooldown active: no dispatch.
            await session.execute(
                text(
                    "UPDATE platform SET strategy_cooldown_until = "
                    "clock_timestamp() + interval '120 seconds' WHERE key='greenhouse'"
                )
            )
            await session.commit()
            assert await claim() == []

            # Cooldown expired but run-deferral (strategy_next_at)
            # still future: composition never admits early.
            await session.execute(
                text(
                    "UPDATE platform SET strategy_cooldown_until = "
                    "clock_timestamp() - interval '1 second', strategy_next_at = "
                    "clock_timestamp() + interval '120 seconds' WHERE key='greenhouse'"
                )
            )
            await session.commit()
            assert await claim() == []

            # Platform gates open but source backoff active: still held.
            await session.execute(
                text("UPDATE platform SET strategy_next_at=NULL WHERE key='greenhouse'")
            )
            await session.execute(
                text(
                    "UPDATE source SET backoff_until = clock_timestamp() + "
                    "interval '120 seconds' WHERE id=:id"
                ),
                {"id": source_id},
            )
            await session.commit()
            assert await claim() == []

            # All gates expired: the task is claimable exactly once.
            await session.execute(
                text("UPDATE source SET backoff_until=NULL WHERE id=:id"), {"id": source_id}
            )
            await session.commit()
            claimed = await claim()
            assert len(claimed) == 1
            assert str(claimed[0]["source_id"]) == str(source_id)
    finally:
        async with sessions() as session:
            await session.execute(
                text(
                    "DELETE FROM serverless_task_queue WHERE source_id IN "
                    "(SELECT id FROM source WHERE tenant_key=:t)"
                ),
                {"t": token},
            )
            await session.execute(text("DELETE FROM source WHERE tenant_key=:t"), {"t": token})
            await session.execute(
                text(
                    "UPDATE platform SET strategy_cooldown_until=NULL, "
                    "strategy_next_at=NULL WHERE key='greenhouse'"
                )
            )
            await session.commit()
        await engine.dispose()


@pytest.mark.skip(
    reason="M15 Retry-After persisted on host+platform+shared domains "
    f"via B note_rate_limited — {INTEGRATED_ONLY}"
)
async def test_m15_distributed_cooldown_persistence() -> None:
    pass


# ---------------------------------------------------------------------------
# M20 — crawl-delay floor (D-side: parse + declaration + spacing mechanism)
# ---------------------------------------------------------------------------


def test_m20_robots_crawl_delay_group_scoped() -> None:
    text = (
        "User-agent: OtherBot\nCrawl-delay: 99\n\n"
        "User-agent: *\nCrawl-delay: 7\nDisallow: /private\n"
    )
    assert robots_crawl_delay(text) == 7.0
    assert robots_crawl_delay("User-agent: *\nDisallow: /x\n") is None
    assert robots_crawl_delay("User-agent: *\nCrawl-delay: soon\n") is None


async def test_m20_robots_gate_exposes_crawl_delay() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"User-agent: *\nCrawl-delay: 10\nAllow: /\n",
            request=request,
        )

    gate = RobotsGate(_context(handler), "https://example.com", "test.robots")
    await gate.check(("/jobs",))
    assert gate.crawl_delay_s == 10.0


def test_m20_csod_declaration_matches_floor() -> None:
    # Declaration pin: csod.com robots Crawl-delay: 10 (verified);
    # the admission floor it declares is 1/10 s = 0.1 rps.
    assert csod.CRAWL_DELAY_S == 10.0
    assert 1.0 / csod.CRAWL_DELAY_S == pytest.approx(0.1)


async def test_m20_bucket_spacing_floor_mechanism() -> None:
    # The spacing mechanism the admission floor composes with: a
    # bucket at rate 1/delay spaces consecutive takes by >= delay
    # after the initial burst (lower bound — load only widens gaps).
    delay = 0.2
    bucket = TokenBucket(rate_per_second=1.0 / delay, burst=1)
    await bucket.take()
    started = time.monotonic()
    await bucket.take()
    assert time.monotonic() - started >= delay * 0.95


@pytest.mark.skip(
    reason=f"M20 crawl_delay_s floors distributed admission spacing — {INTEGRATED_ONLY}"
)
async def test_m20_admission_floor() -> None:
    pass
