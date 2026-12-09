"""Sanitized live-shape derivatives and MockTransport only. No board calls."""

import gzip
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    RateLimitConfig,
)
from jobindex.connectors.recooty import RecootyConnector, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "recooty"
SLUG = "example-networks"


@pytest.mark.parametrize(
    "url",
    [
        f"https://careerspage.io/{SLUG}",
        f"https://careerspage.io/{SLUG}/senior-engineer-le116",
        f"https://jobs.recooty.com/{SLUG}",  # legacy host redirects to canonical
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == SLUG


@pytest.mark.parametrize(
    "url",
    [
        f"https://careerspage.io/{SLUG}?page=2",
        "https://careerspage.io/",
        "https://careerspage.io/sitemap.xml",
        "https://example.com/example-networks",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler):
        tenant = discover_board(f"https://careerspage.io/{SLUG}")
        context = ConnectorContext(
            ConnectorConfig(
                "recooty",
                tenant,
                "source-recooty",
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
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
        return RecootyConnector(context), tenant, client

    return setup


def _board(calls, *, sitemap="sitemap.xml", listing="listing.html", gzip_body=False):
    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        if path == f"/{SLUG}":
            content = (FIX / listing).read_bytes()
            if gzip_body:
                return httpx.Response(
                    200, content=gzip.compress(content), headers={"content-encoding": "gzip"}
                )
            return httpx.Response(200, content=content)
        if path == "/sitemap.xml":
            return httpx.Response(200, content=(FIX / sitemap).read_bytes())
        if path == f"/{SLUG}/senior-engineer-le116":
            return httpx.Response(200, content=(FIX / "detail_le116.html").read_bytes())
        return httpx.Response(404)

    return handle


async def test_two_pass_sitemap_agreement_full(transport):
    connector, tenant, client = transport(_board([]))
    async with client:
        page = await connector.list_page(tenant)
    assert [p.external_id for p in page.postings] == ["le116", "le117"]
    assert page.is_last and page.total_expected == 2
    assert connector.completeness.value == "full"
    assert closure_eligible(connector.completeness)
    assert connector.transport is TransportClass.HTML
    assert isinstance(connector, Connector)


async def test_sitemap_mismatch_reports_incomplete_total(transport):
    connector, tenant, client = transport(_board([], sitemap="sitemap_mismatch.xml"))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 2
    assert page.total_expected == 3


async def test_validated_empty_board(transport):
    connector, tenant, client = transport(
        _board([], listing="listing_empty.html", sitemap="sitemap.xml")
    )
    async with client:
        page = await connector.list_page(tenant)
    # Sitemap still lists jobs: mismatch total keeps the run incomplete.
    assert page.postings == () and page.total_expected == 2


async def test_gzip_listing_round_trips(transport):
    connector, tenant, client = transport(_board([], gzip_body=True))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 2


async def test_detail_fields(transport):
    connector, tenant, client = transport(_board([]))
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
    assert detail.title == "Senior Engineer"
    assert "network services" in detail.description_html
    assert detail.posted_at_raw == "2026-12-02"
    assert detail.remote_raw == "remote"
    assert detail.salary_raw is None
