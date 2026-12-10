"""Live-shape-derived fixtures and MockTransport only. No public site calls."""

import gzip
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, Tenant, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.feeds import FeedDisabledError, InvalidTenantError
from jobindex.connectors.hiringthing import HiringThingConnector, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "hiringthing"
FEED_URL = "https://epd.hiringthing.com/api/rss.xml"
ROOT_URL = "https://epd.hiringthing.com/"


@pytest.mark.parametrize(
    "url",
    [
        "https://epd.hiringthing.com",
        "https://epd.hiringthing.com/",
        "https://epd.hiringthing.com/job/421581/certified-payment-specialist",
        "https://epd.hiringthing.com/job/421581",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == "epd"
    assert tenant.entry_url == "https://epd.hiringthing.com"


@pytest.mark.parametrize(
    "url",
    [
        "https://hiringthing.com",
        "https://EPD.hiringthing.com",
        "https://epd.hiringthing.com.evil.test",
        "https://epd.hiringthing.com@evil.test",
        "http://epd.hiringthing.com",
        "https://epd.hiringthing.com/api/rss.xml",
        "https://epd.hiringthing.com/job/abc/slug",
        "https://epd.hiringthing.com?x=1",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, tenant_key="epd"):
        base = discover_board(f"https://{tenant_key}.hiringthing.com")
        tenant = Tenant(base.tenant_key, base.entry_url)
        context = ConnectorContext(
            ConnectorConfig(
                "hiringthing",
                tenant,
                "source-" + tenant_key,
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=20),
                retry_base_wait=0,
                retry_max_wait=1,
                retry_jitter=0,
            )
        )
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
            headers={"Authorization": "Bearer <redacted>", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return HiringThingConnector(context), tenant, client

    return setup


def _handler(feed_response, root_response=None, calls=None):
    def handle(request):
        if calls is not None:
            calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        url = str(request.url)
        if url == FEED_URL:
            return feed_response
        if url == ROOT_URL:
            assert root_response is not None, "unexpected board probe"
            return root_response
        raise AssertionError(f"unexpected URL {request.url}")

    return handle


def _feed(content: bytes, status: int = 200):
    return httpx.Response(status, content=content, headers={"Content-Type": "application/xml"})


def _root(content: bytes = b"<html>board</html>", status: int = 200):
    return httpx.Response(status, content=content, headers={"Content-Type": "text/html"})


async def test_mapping_partial_windowed(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(_feed((FIX / "feed.xml").read_bytes()), calls=calls)
    )
    async with client:
        assert isinstance(connector, Connector)
        assert connector.platform_key == "hiringthing"
        assert connector.transport is TransportClass.BOARD_API
        assert not closure_eligible(connector.completeness)  # PARTIAL: never closes
        page = await connector.list_page(tenant)
    assert calls == [FEED_URL]
    assert page.is_last and page.total_expected is None and page.http_status == 200
    first, second = page.postings
    assert first.external_id == "421581"
    assert first.title == "Certified Payment Specialist"
    assert first.source_url == "https://epd.hiringthing.com/job/421581/certified-payment-specialist"
    assert first.apply_urls == (first.source_url,)
    assert "MERCHANT-ONBOARDING-FULL-BODY" in first.description_html
    assert "…" not in first.description_html  # truncated plain description never used
    assert first.location_raw == "Austin, TX"
    assert first.posted_at_raw is None  # feed publishes no date; never fabricated
    assert first.salary_raw is None
    assert first.company_raw == "Easy Pay Direct"
    assert second.external_id == "421600"
    assert "SUPPORT-FULL-BODY" in second.description_html


async def test_missing_media_description_fails(transport):
    body = (FIX / "feed.xml").read_bytes().replace(b"media:description", b"media:summary")
    connector, tenant, client = transport(_handler(_feed(body)))
    async with client:
        with pytest.raises(ConnectorParseError, match="media:description"):
            await connector.list_page(tenant)


async def test_empty_channel_is_valid_empty(transport):
    connector, tenant, client = transport(_handler(_feed((FIX / "feed_empty.xml").read_bytes())))
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected is None


async def test_wrong_tenant_channel_fails_identity_guard(transport):
    body = (
        (FIX / "feed.xml")
        .read_bytes()
        .replace(b"https://epd.hiringthing.com</link>", b"https://other.hiringthing.com</link>")
    )
    connector, tenant, client = transport(_handler(_feed(body)))
    async with client:
        with pytest.raises(ConnectorParseError, match="identity mismatch"):
            await connector.list_page(tenant)


async def test_wrong_tenant_item_link_fails_identity_guard(transport):
    body = (
        (FIX / "feed.xml")
        .read_bytes()
        .replace(
            b"https://epd.hiringthing.com/job/421600/support-engineer",
            b"https://other.hiringthing.com/job/421600/support-engineer",
        )
    )
    connector, tenant, client = transport(_handler(_feed(body)))
    async with client:
        with pytest.raises(ConnectorParseError, match="identity mismatch"):
            await connector.list_page(tenant)


async def test_truncated_feed_fails(transport):
    body = (FIX / "feed.xml").read_bytes().replace(b"</channel></rss>", b"")
    connector, tenant, client = transport(_handler(_feed(body)))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_conflicting_duplicate_fails(transport):
    body = (FIX / "feed.xml").read_bytes().replace(b"/job/421600/", b"/job/421581/")
    connector, tenant, client = transport(_handler(_feed(body)))
    async with client:
        with pytest.raises(ConnectorParseError, match="Conflicting duplicate"):
            await connector.list_page(tenant)


async def test_feed_403_with_dead_board_is_invalid_tenant(transport):
    connector, tenant, client = transport(
        _handler(_feed(b"forbidden", 403), _root(b"forbidden", 403))
    )
    async with client:
        with pytest.raises(InvalidTenantError):
            await connector.list_page(tenant)


async def test_feed_403_with_live_board_is_disabled(transport):
    connector, tenant, client = transport(_handler(_feed(b"forbidden", 403), _root()))
    async with client:
        with pytest.raises(FeedDisabledError):
            await connector.list_page(tenant)


async def test_feed_redirect_with_dead_board_is_invalid_tenant(transport):
    # Measured live: nonexistent tenant feed 302s to a 403 page.
    redirect = httpx.Response(302, headers={"Location": "https://www.hiringthing.com/not-found"})
    connector, tenant, client = transport(_handler(redirect, _root(b"forbidden", 403)))
    async with client:
        with pytest.raises(InvalidTenantError):
            await connector.list_page(tenant)


async def test_feed_redirect_with_live_board_is_drift(transport):
    redirect = httpx.Response(302, headers={"Location": "https://epd.hiringthing.com/api/rss.xml"})
    connector, tenant, client = transport(_handler(redirect, _root()))
    async with client:
        with pytest.raises(ConnectorParseError, match="redirected unexpectedly"):
            await connector.list_page(tenant)


async def test_gzip_feed_round_trips(transport):
    body = (FIX / "feed.xml").read_bytes()
    response = httpx.Response(
        200,
        content=gzip.compress(body),
        headers={"Content-Type": "application/xml", "Content-Encoding": "gzip"},
    )
    connector, tenant, client = transport(_handler(response))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 2


async def test_cursor_rejected_and_detail_passthrough(transport):
    connector, tenant, client = transport(_handler(_feed((FIX / "feed.xml").read_bytes())))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="x")
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
    assert detail is page.postings[0]
