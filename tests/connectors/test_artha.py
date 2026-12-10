"""Live-shape-derived fixtures and MockTransport only. No public site calls.

Fixture provenance: sitemap captures 2026-12-09 from
demo.arthajobboard.com; the detail HTML fixture is spec-derived
(the live detail route is bot-blocked, ERR-D-2026-028) and labelled
as such.
"""

import gzip
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.artha import ArthaConnector, discover_board
from jobindex.connectors.base import Completeness, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "artha"
HOST = "demo.arthajobboard.com"


def fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}",
        f"https://{HOST}/",
        f"https://{HOST}/job-detail/full-stack-developer-invokhr-noida-1831205",
        "https://medskil.arthajobboard.com/job-detail/animation-developer",
        "https://careers.example.test/",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.entry_url == f"https://{tenant.tenant_key}/"


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/",
        f"https://{HOST}/jobs",
        f"https://{HOST}/job-detail/",
        f"https://{HOST}/?x=1",
        f"https://{HOST}:8443/",
        "https://127.0.0.1/",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, host=HOST):
        tenant = discover_board(f"https://{host}/")
        context = ConnectorContext(
            ConnectorConfig(
                "artha",
                tenant,
                "source-" + host,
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
        return ArthaConnector(context), tenant, client

    return setup


def route(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    assert request.method == "GET", "Artha surface is GET-only"
    assert "authorization" not in {k.lower() for k in request.headers}
    assert "cookie" not in {k.lower() for k in request.headers}
    if url == f"https://{HOST}/sitemap.xml":
        return httpx.Response(200, content=fixture("sitemap_index.xml"))
    if url == f"https://{HOST}/jd/1/sitemap.xml":
        return httpx.Response(200, content=fixture("jd1.xml"))
    if url == f"https://{HOST}/jd/2/sitemap.xml":
        return httpx.Response(200, content=fixture("jd2_empty.xml"))
    if "/job-detail/" in url:
        return httpx.Response(403, content=fixture("detail_blocked.html"))
    return httpx.Response(404)


@pytest.mark.asyncio
async def test_enumeration_windowed_with_shard_exhaustion(transport):
    connector, tenant, _client = transport(route)
    assert connector.transport is TransportClass.HTML
    assert connector.completeness is Completeness.WINDOWED
    assert not closure_eligible(connector.completeness)

    page = await connector.list_page(tenant)
    assert page.is_last
    ids = {p.external_id for p in page.postings}
    assert page.total_expected == len(ids) == 4
    # The full slug is the identity; the numeric suffix is a shared
    # template id kept in raw (measured live 2026-12-09).
    assert any(i.endswith("-1831205") for i in ids)
    assert any(i.endswith("0-year") for i in ids)
    suffixes = {p.raw["numeric_suffix"] for p in page.postings}
    assert "1831205" in suffixes and None in suffixes
    assert all(p.raw["title_source"] == "slug" for p in page.postings)
    assert all(p.description_html == "" for p in page.postings)


@pytest.mark.asyncio
async def test_detail_403_is_blocked_never_circumvented(transport):
    connector, tenant, _client = transport(route)
    page = await connector.list_page(tenant)
    stub = page.postings[0]
    with pytest.raises(httpx.HTTPStatusError) as excinfo:
        await connector.fetch_detail(tenant, stub)
    assert excinfo.value.response.status_code == 403


@pytest.mark.asyncio
async def test_detail_spec_derived_html_parses(transport):
    def handler(request: httpx.Request) -> httpx.Response:
        if "/job-detail/" in str(request.url):
            return httpx.Response(200, content=fixture("detail_spec_derived.html"))
        return route(request)

    connector, tenant, _client = transport(handler)
    page = await connector.list_page(tenant)
    detail = await connector.fetch_detail(tenant, page.postings[0])
    assert detail.title == "Senior Animation Developer"
    assert detail.salary_raw and "12,00,000" in detail.salary_raw
    assert detail.remote_raw == "remote"
    assert detail.posted_at_raw == "2026-12-01T09:00:00+05:30"


@pytest.mark.asyncio
async def test_root_without_shards_is_not_this_engine(transport):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<sitemap><loc>https://demo.arthajobboard.com/main/sitemap.xml</loc></sitemap></sitemapindex>",
        )

    connector, tenant, _client = transport(handler)
    with pytest.raises(ConnectorParseError, match="no Artha job shards"):
        await connector.list_page(tenant)


@pytest.mark.asyncio
async def test_early_shard_exhaustion_is_incomplete(transport):
    index = (
        b'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<sitemap><loc>https://demo.arthajobboard.com/jd/1/sitemap.xml</loc></sitemap>"
        b"<sitemap><loc>https://demo.arthajobboard.com/jd/2/sitemap.xml</loc></sitemap></sitemapindex>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/sitemap.xml") and "/jd/" not in url:
            return httpx.Response(200, content=index)
        if url.endswith("/jd/1/sitemap.xml"):
            return httpx.Response(200, content=fixture("jd2_empty.xml"))
        return httpx.Response(404)

    connector, tenant, _client = transport(handler)
    with pytest.raises(ConnectorParseError, match="incomplete"):
        await connector.list_page(tenant)


@pytest.mark.asyncio
async def test_cursor_rejected_single_shot(transport):
    connector, tenant, _client = transport(route)
    with pytest.raises(ValueError):
        await connector.list_page(tenant, "anything")


@pytest.mark.asyncio
async def test_gzip_response_round_trips_without_double_decode(transport):
    payload = gzip.compress(fixture("jd1.xml"))

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/jd/1/sitemap.xml"):
            return httpx.Response(
                200,
                content=payload,
                headers={"Content-Encoding": "gzip", "Content-Type": "application/xml"},
            )
        return route(request)

    connector, tenant, _client = transport(handler)
    page = await connector.list_page(tenant)
    assert page.total_expected == 4
