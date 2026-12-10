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
from jobindex.connectors.jazzhr import JazzHRConnector, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "jazzhr"
FEED_URL = "https://app.jazz.co/feeds/export/jobs/ilsos"
BOARD_URL = "https://ilsos.applytojob.com/apply"
DETAIL_URL = "https://ilsos.applytojob.com/apply/eYXoIaIALy/Executive-III"


@pytest.mark.parametrize(
    "url",
    [
        BOARD_URL,
        BOARD_URL + "/",
        DETAIL_URL,
        "https://ilsos.applytojob.com/apply/eYXoIaIALy",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == "ilsos"
    assert tenant.entry_url == BOARD_URL


@pytest.mark.parametrize(
    "url",
    [
        "https://applytojob.com/apply",
        "https://ILSOS.applytojob.com/apply",
        "https://ilsos.applytojob.com.evil.test/apply",
        "https://ilsos.applytojob.com@evil.test/apply",
        "http://ilsos.applytojob.com/apply",
        "https://ilsos.applytojob.com/apply?x=1",
        "https://ilsos.applytojob.com/careers",
        "https://app.jazz.co/feeds/export/jobs/ilsos",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, company="ilsos"):
        base = discover_board(f"https://{company}.applytojob.com/apply")
        tenant = Tenant(base.tenant_key, base.entry_url)
        context = ConnectorContext(
            ConnectorConfig(
                "jazzhr",
                tenant,
                "source-" + company,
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
        return JazzHRConnector(context), tenant, client

    return setup


def _handler(feed_response, board_response=None, detail_response=None, calls=None):
    def handle(request):
        if calls is not None:
            calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        url = str(request.url)
        if url == FEED_URL:
            return feed_response
        if url == BOARD_URL:
            assert board_response is not None, "unexpected board cross-check"
            return board_response
        if url == DETAIL_URL:
            assert detail_response is not None, "unexpected detail fetch"
            return detail_response
        raise AssertionError(f"unexpected URL {request.url}")

    return handle


def _feed(content: bytes, status: int = 200):
    return httpx.Response(status, content=content, headers={"Content-Type": "text/xml"})


def _html(content: bytes, status: int = 200):
    return httpx.Response(status, content=content, headers={"Content-Type": "text/html"})


async def test_mapping_full_enumeration_with_status_accounting(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(_feed((FIX / "feed.xml").read_bytes()), calls=calls)
    )
    async with client:
        assert isinstance(connector, Connector)
        assert connector.platform_key == "jazzhr"
        assert connector.transport is TransportClass.BOARD_API
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
    assert calls == [FEED_URL]
    assert page.is_last and page.total_expected == 2 and page.http_status == 200
    assert connector.last_status_accounting == {"Open": 2, "Closed": 1}
    first, second = page.postings
    assert first.external_id == "job_20261204221551_HOBSK9103Z9MLEJ7"
    assert first.title == "Executive III"
    assert first.source_url == DETAIL_URL
    assert first.apply_urls == (DETAIL_URL,)
    assert "Executive leadership" in first.description_html
    assert "alert" not in first.description_html
    assert first.location_raw == "Springfield, IL, United States"
    assert first.employment_type_raw == "Full Time"
    assert first.posted_at_raw is None  # feed carries no dates
    assert first.salary_raw is None
    assert first.company_raw == "Illinois Secretary of State"
    assert first.raw["feed_lastBuildDate"] == "Mon, 7 Dec 2026 02:51:53 GMT"
    assert second.title == "Driver"
    assert connector.last_generation is not None
    assert connector.last_generation.stamp == "Mon, 7 Dec 2026 02:51:53 GMT"


async def test_valid_empty_board(transport):
    connector, tenant, client = transport(
        _handler(
            _feed((FIX / "feed_empty.xml").read_bytes()),
            _html((FIX / "board_empty.html").read_bytes()),
        )
    )
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected == 0


async def test_empty_feed_with_live_board_is_incomplete(transport):
    connector, tenant, client = transport(
        _handler(
            _feed((FIX / "feed_empty.xml").read_bytes()),
            _html((FIX / "board.html").read_bytes()),
        )
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="board lists jobs"):
            await connector.list_page(tenant)


async def test_feed_disabled_when_board_alive(transport):
    connector, tenant, client = transport(
        _handler(_feed(b"not found", 404), _html((FIX / "board.html").read_bytes()))
    )
    async with client:
        with pytest.raises(FeedDisabledError):
            await connector.list_page(tenant)


async def test_invalid_tenant_when_board_dead(transport):
    connector, tenant, client = transport(_handler(_feed(b"forbidden", 403), _html(b"gone", 404)))
    async with client:
        with pytest.raises(InvalidTenantError):
            await connector.list_page(tenant)


async def test_invalid_tenant_when_board_host_unreachable(transport):
    def handle(request):
        url = str(request.url)
        if url == FEED_URL:
            return _feed(b"not found", 404)
        raise httpx.ConnectError("dns failure", request=request)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(InvalidTenantError):
            await connector.list_page(tenant)


async def test_invalid_tenant_when_board_redirects_off_host(transport):
    # Measured live: nonexistent company board 302s to info.jazzhr.com.
    def handle(request):
        url = str(request.url)
        if url == FEED_URL:
            return _feed(b"not found", 404)
        return httpx.Response(
            302, headers={"Location": "https://info.jazzhr.com/job-seekers.html"}
        )

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(InvalidTenantError):
            await connector.list_page(tenant)


async def test_wrong_tenant_job_url_fails_identity_guard(transport):
    body = (
        (FIX / "feed.xml")
        .read_bytes()
        .replace(
            b"https://ilsos.applytojob.com/apply/eYXoIaIALy/Executive-III",
            b"https://other.applytojob.com/apply/eYXoIaIALy/Executive-III",
        )
    )
    connector, tenant, client = transport(_handler(_feed(body)))
    async with client:
        with pytest.raises(ConnectorParseError, match="identity mismatch"):
            await connector.list_page(tenant)


async def test_truncated_feed_fails(transport):
    body = (FIX / "feed.xml").read_bytes().replace(b"</jobs>", b"")
    connector, tenant, client = transport(_handler(_feed(body)))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_missing_status_fails(transport):
    body = (FIX / "feed.xml").read_bytes().replace(b"<status><![CDATA[Open]]></status>", b"", 1)
    connector, tenant, client = transport(_handler(_feed(body)))
    async with client:
        with pytest.raises(ConnectorParseError, match="status"):
            await connector.list_page(tenant)


async def test_conflicting_duplicate_fails(transport):
    body = (
        (FIX / "feed.xml")
        .read_bytes()
        .replace(b"job_20261204221553_QWERTY1234567890", b"job_20261204221551_HOBSK9103Z9MLEJ7")
    )
    connector, tenant, client = transport(_handler(_feed(body)))
    async with client:
        with pytest.raises(ConnectorParseError, match="Conflicting duplicate"):
            await connector.list_page(tenant)


async def test_gzip_feed_round_trips(transport):
    body = (FIX / "feed.xml").read_bytes()
    response = httpx.Response(
        200,
        content=gzip.compress(body),
        headers={"Content-Type": "text/xml", "Content-Encoding": "gzip"},
    )
    connector, tenant, client = transport(_handler(response))
    async with client:
        page = await connector.list_page(tenant)
    assert page.total_expected == 2 and len(page.postings) == 2


async def test_detail_enrichment_fills_date_salary_type(transport):
    connector, tenant, client = transport(
        _handler(
            _feed((FIX / "feed.xml").read_bytes()),
            detail_response=_html((FIX / "detail.html").read_bytes()),
        )
    )
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
    assert detail.posted_at_raw == "2026-12-04"
    assert detail.salary_raw == "USD 65000 - 85000 yearly"
    assert detail.employment_type_raw == "FULL_TIME"
    assert detail.external_id == page.postings[0].external_id


async def test_detail_without_jsonld_retains_job(transport):
    connector, tenant, client = transport(
        _handler(
            _feed((FIX / "feed.xml").read_bytes()),
            detail_response=_html((FIX / "detail_no_ld.html").read_bytes()),
        )
    )
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
    assert detail is page.postings[0]
    assert detail.posted_at_raw is None and detail.salary_raw is None


async def test_detail_identifier_mismatch_fails(transport):
    body = (
        (FIX / "detail.html")
        .read_bytes()
        .replace(b"job_20261204221551_HOBSK9103Z9MLEJ7", b"job_20261204221551_XXXXXXXXXXXXXXX")
    )
    connector, tenant, client = transport(
        _handler(_feed((FIX / "feed.xml").read_bytes()), detail_response=_html(body))
    )
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError, match="identifier mismatch"):
            await connector.fetch_detail(tenant, page.postings[0])


async def test_detail_http_error_propagates(transport):
    connector, tenant, client = transport(
        _handler(
            _feed((FIX / "feed.xml").read_bytes()),
            detail_response=_html(b"boom", 503),
        )
    )
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(httpx.HTTPError):
            await connector.fetch_detail(tenant, page.postings[0])


async def test_cursor_rejected(transport):
    connector, tenant, client = transport(_handler(_feed((FIX / "feed.xml").read_bytes())))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="x")
