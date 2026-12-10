"""Per-transport Accept negotiation (P-1, JI-PROMPT-2026-12-09-03).

The public-read path historically pinned ``Accept: application/json``
for every transport. Content-negotiating (Rails-class) HTML routes
answer 404/406 to a JSON-only Accept (measured live: Job Boardly
22/22 detail fetches 404, CareerPlug 406), so HTML transports must
send a browser-like HTML Accept while JSON transports keep the exact
historical values. Credential stripping on the public-read path is
unchanged and asserted here alongside the Accept behaviour.
"""

from __future__ import annotations

import httpx
import pytest

from jobindex.connectors.base import Tenant
from jobindex.connectors.context import (
    HTML_ACCEPT,
    JSON_ACCEPT,
    ConnectorConfig,
    ConnectorContext,
    RateLimitConfig,
    _registered_transport,
    accept_for_transport,
)
from jobindex.db.enums import TransportClass


def _context(seen: list[httpx.Request], **overrides) -> ConnectorContext:
    tenant = Tenant(tenant_key="test", entry_url="https://example.com/careers")
    config = ConnectorConfig(
        platform_key="test",
        tenant=tenant,
        source_id="src-test",
        rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
        retry_base_wait=0,
        retry_max_wait=0.01,
        retry_jitter=0,
        custom_headers={"X-Source-Header": "must-not-cross"},
        **overrides,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"ok", request=request)

    context = ConnectorContext(config)
    context._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        headers={
            "Authorization": "Bearer <redacted>",
            "User-Agent": "JobIndexBot/test",
            "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
        },
    )
    return context


# -- accept_for_transport mapping ------------------------------------------


@pytest.mark.parametrize(
    "transport",
    [TransportClass.HTML, TransportClass.EMBEDDED_JSON, TransportClass.HEADLESS],
)
def test_html_transports_negotiate_html(transport: TransportClass):
    assert accept_for_transport(transport, public_read=True) == HTML_ACCEPT
    assert accept_for_transport(transport, public_read=False) == HTML_ACCEPT


@pytest.mark.parametrize("transport", [TransportClass.API_JSON, TransportClass.BOARD_API, None])
def test_json_transports_keep_historical_accept(transport: TransportClass | None):
    assert accept_for_transport(transport, public_read=True) == JSON_ACCEPT
    assert (
        accept_for_transport(transport, public_read=False)
        == "application/json, text/html;q=0.9, */*;q=0.8"
    )


# -- public-read path -------------------------------------------------------


async def test_public_read_html_transport_sends_html_accept():
    seen: list[httpx.Request] = []
    ctx = _context(seen, transport=TransportClass.HTML)
    response = await ctx.get(
        "https://example.com/jobs/1", operation="test.detail", public_read=True
    )
    assert response.status_code == 200
    assert seen[0].headers["Accept"] == HTML_ACCEPT
    assert seen[0].headers["User-Agent"] == "JobIndexBot/test"
    # Credential stripping is unchanged by the Accept fix.
    assert "authorization" not in seen[0].headers
    assert "x-source-header" not in seen[0].headers
    assert set(seen[0].headers) <= {"host", "user-agent", "accept"}


async def test_public_read_json_transport_unchanged():
    seen: list[httpx.Request] = []
    ctx = _context(seen, transport=TransportClass.API_JSON)
    await ctx.get("https://example.com/api/jobs", operation="test.list", public_read=True)
    assert seen[0].headers["Accept"] == JSON_ACCEPT


async def test_public_read_default_transport_is_json():
    # Unregistered platform key + no explicit transport: historical pin.
    seen: list[httpx.Request] = []
    ctx = _context(seen)
    assert ctx.transport is None
    await ctx.get("https://example.com/api/jobs", operation="test.list", public_read=True)
    assert seen[0].headers["Accept"] == JSON_ACCEPT


async def test_public_read_accept_override_wins():
    seen: list[httpx.Request] = []
    ctx = _context(seen, transport=TransportClass.API_JSON)
    await ctx.get(
        "https://example.com/feed.xml",
        operation="test.list",
        public_read=True,
        accept="application/xml",
    )
    assert seen[0].headers["Accept"] == "application/xml"


# -- non-public path ---------------------------------------------------------


async def test_non_public_accept_override_applies():
    seen: list[httpx.Request] = []
    ctx = _context(seen, transport=TransportClass.API_JSON)
    await ctx.get("https://example.com/jobs", operation="test.list", accept=HTML_ACCEPT)
    assert seen[0].headers["Accept"] == HTML_ACCEPT


async def test_non_public_explicit_header_beats_accept_parameter():
    seen: list[httpx.Request] = []
    ctx = _context(seen, transport=TransportClass.API_JSON)
    await ctx.get(
        "https://example.com/jobs",
        operation="test.list",
        accept=HTML_ACCEPT,
        headers={"Accept": "text/plain"},
    )
    assert seen[0].headers["Accept"] == "text/plain"


async def test_client_default_accept_follows_transport():
    tenant = Tenant(tenant_key="test", entry_url="https://example.com/careers")
    html_ctx = ConnectorContext(
        ConnectorConfig(
            platform_key="test", tenant=tenant, source_id="src-test",
            transport=TransportClass.HTML,
        )
    )
    async with html_ctx as ctx:
        assert ctx.client.headers["Accept"] == HTML_ACCEPT
    json_ctx = ConnectorContext(
        ConnectorConfig(
            platform_key="test", tenant=tenant, source_id="src-test",
            transport=TransportClass.API_JSON,
        )
    )
    async with json_ctx as ctx:
        assert ctx.client.headers["Accept"] == "application/json, text/html;q=0.9, */*;q=0.8"


# -- registry resolution -----------------------------------------------------


def test_registered_transport_resolves_declared_class():
    # greenhouse is registered and declares API_JSON.
    assert _registered_transport("greenhouse") is TransportClass.API_JSON


def test_registered_transport_unknown_key_is_none():
    assert _registered_transport("no-such-platform") is None


def test_context_resolves_transport_from_registry():
    tenant = Tenant(tenant_key="test", entry_url="https://example.com/careers")
    ctx = ConnectorContext(
        ConnectorConfig(platform_key="greenhouse", tenant=tenant, source_id="src-test")
    )
    assert ctx.transport is TransportClass.API_JSON


def test_explicit_transport_beats_registry():
    tenant = Tenant(tenant_key="test", entry_url="https://example.com/careers")
    ctx = ConnectorContext(
        ConnectorConfig(
            platform_key="greenhouse", tenant=tenant, source_id="src-test",
            transport=TransportClass.HTML,
        )
    )
    assert ctx.transport is TransportClass.HTML
