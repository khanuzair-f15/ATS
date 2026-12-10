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
from jobindex.connectors.icims import IcimsConnector, IcimsPosting, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "icims"
HOST = "careers-brightspring.icims.com"


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}",
        f"https://{HOST}/",
        f"https://{HOST}/jobs/search?ss=1",
        f"https://{HOST}/jobs/196740/life-skills-educator/job",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == "brightspring"
    assert tenant.entry_url == f"https://{HOST}"


@pytest.mark.parametrize(
    "url",
    [
        "https://brightspring.jibeapply.com/jobs",
        "https://jobs.brightspring.com/jobs/search",
        f"https://{HOST}.evil.test/jobs/search",
        f"http://{HOST}/jobs/search",
        "https://careers-.icims.com/jobs/search",
        f"https://{HOST}/connect",
    ],
)
def test_reject_unsafe_or_unknown_portal(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug="brightspring"):
        base = discover_board(f"https://careers-{slug}.icims.com")
        tenant = Tenant(base.tenant_key, base.entry_url)
        context = ConnectorContext(
            ConnectorConfig(
                "icims",
                tenant,
                "source-icims",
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
        return IcimsConnector(context), tenant, client

    return setup


def _handler(calls=None, listing=None, sitemap=None, status=200):
    def handle(request):
        url = str(request.url)
        if calls is not None:
            calls.append(url)
        if "/sitemap.xml" in url:
            return httpx.Response(200, content=sitemap or (FIX / "sitemap.xml").read_bytes())
        if "/job" in url and "/jobs/search" not in url:
            return httpx.Response(200, content=(FIX / "detail.html").read_bytes())
        return httpx.Response(status, content=listing or (FIX / "listing.html").read_bytes())

    return handle


async def test_listing_walk_and_sitemap_prove_full(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
    assert [p.external_id for p in page.postings] == ["196740", "196741"]
    assert page.is_last and page.total_expected == 2
    assert page.postings[0].location_raw == "Austin, TX"
    assert connector.completeness.value == "full"
    assert closure_eligible(connector.completeness)
    assert connector.transport is TransportClass.BOARD_API
    assert isinstance(connector, Connector)


async def test_wrong_slug_404_is_invalid_tenant(transport):
    connector, tenant, client = transport(_handler(status=404), slug="nosuchco")
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_shell_without_page_marker_fails_closed(transport):
    connector, tenant, client = transport(_handler(listing=b"<html><body>shell</body></html>"))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_sitemap_gap_resolved_by_detail_fetch(transport):
    sitemap = (
        b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<url><loc>https://careers-brightspring.icims.com/jobs/196740/life-skills-educator/job</loc></url>"
        b"<url><loc>https://careers-brightspring.icims.com/jobs/196741/nurse-practitioner/job</loc></url>"
        b"<url><loc>https://careers-brightspring.icims.com/jobs/196742/other-role/job</loc></url>"
        b"</urlset>"
    )
    connector, tenant, client = transport(_handler(sitemap=sitemap))
    async with client:
        page = await connector.list_page(tenant)
    assert [p.external_id for p in page.postings] == ["196740", "196741", "196742"]


async def test_gzip_listing_round_trips(transport):
    body = gzip.compress((FIX / "listing.html").read_bytes())

    def handle(request):
        url = str(request.url)
        if "/sitemap.xml" in url:
            return httpx.Response(200, content=(FIX / "sitemap.xml").read_bytes())
        return httpx.Response(200, content=body, headers={"Content-Encoding": "gzip"})

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 2


async def test_detail_fills_description_and_company(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
    assert "Fixture iCIMS description" in detail.description_html
    assert detail.company_raw
    assert detail.employment_type_raw


async def test_detail_rejects_foreign_posting(transport):
    connector, tenant, client = transport(_handler())
    foreign = IcimsPosting(
        external_id="196740",
        title="X",
        source_url=f"https://{HOST}/jobs/196740/life-skills-educator/job",
        apply_urls=(),
        tenant_key="brightspring",
        source_id="other-source",
    )
    async with client:
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)
