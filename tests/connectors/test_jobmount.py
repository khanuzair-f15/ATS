"""Live-shape-derived fixtures and MockTransport only. No public site calls.

Fixture provenance: captured 2026-12-09 from minnesotajobs.com
(sitemap, /accounting-auditing surface, Geneticist detail).
"""

import gzip
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.jobmount import JobMountConnector, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "jobmount"
HOST = "minnesotajobs.com"


def fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}",
        f"https://{HOST}/",
        f"https://{HOST}/career/11460804/Geneticist-Minnesota-Mn-St-Paul",
        f"https://{HOST}/accounting-auditing",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == HOST
    assert tenant.entry_url == f"https://{HOST}/"


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/",
        f"https://{HOST}/career/abc/Slug",
        f"https://{HOST}/career/11460804",
        f"https://{HOST}/cm/candidate/search_jobs",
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
    def setup(handler):
        tenant = discover_board(f"https://{HOST}/")
        context = ConnectorContext(
            ConnectorConfig(
                "jobmount",
                tenant,
                "source-" + HOST,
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
        return JobMountConnector(context), tenant, client

    return setup


EMPTY_SURFACE = (
    b'<!DOCTYPE html><html><body><div class="generated-jobs">'
    b"Your search generated&nbsp;<span>0</span>&nbsp;results</div></body></html>"
)


def route(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    assert request.method == "GET", "JobMount enumeration is GET-only"
    assert "authorization" not in {k.lower() for k in request.headers}
    assert "cookie" not in {k.lower() for k in request.headers}
    if url == f"https://{HOST}/sitemap.xml":
        return httpx.Response(200, content=fixture("sitemap.xml"))
    if url == f"https://{HOST}/accounting-auditing":
        return httpx.Response(200, content=fixture("category_accounting.html"))
    if url.startswith(f"https://{HOST}/career/"):
        career = url.split("/career/", 1)[1].encode()
        body = fixture("detail_geneticist.html").replace(
            b"11460804/Geneticist-Minnesota-Mn-St-Paul", career
        )
        return httpx.Response(200, content=body)
    if url.startswith(f"https://{HOST}/"):
        return httpx.Response(200, content=EMPTY_SURFACE)
    return httpx.Response(404)


@pytest.mark.asyncio
async def test_full_walk_reconciles_surfaces_and_sitemap(transport):
    connector, tenant, _client = transport(route)
    assert connector.transport is TransportClass.HTML
    assert closure_eligible(connector.completeness)

    discovered: set[str] = set()
    cursor: str | None = None
    for _ in range(40):
        page = await connector.list_page(tenant, cursor)
        discovered |= {p.external_id for p in page.postings}
        if page.is_last:
            break
        cursor = page.next_cursor
    else:  # pragma: no cover - walk must terminate
        pytest.fail("surface walk did not terminate")
    # 2 surface ids + sitemap-only ids resolved through detail.
    assert "11463690" in discovered and "11463601" in discovered
    assert page.total_expected == len(discovered) == 3


@pytest.mark.asyncio
async def test_surface_total_mismatch_is_incomplete(transport):
    broken = fixture("category_accounting.html").replace(b"<span>2</span>", b"<span>5</span>")

    def handler(request: httpx.Request) -> httpx.Response:
        if "/accounting-auditing" in str(request.url):
            return httpx.Response(200, content=broken)
        return route(request)

    connector, tenant, _client = transport(handler)
    page = await connector.list_page(tenant)
    assert not page.is_last  # surface total 5 not yet reached
    with pytest.raises(ConnectorParseError, match="added no results"):
        await connector.list_page(tenant, page.next_cursor)


@pytest.mark.asyncio
async def test_sitemap_without_career_urls_is_not_this_engine(transport):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>',
        )

    connector, tenant, _client = transport(handler)
    with pytest.raises(ConnectorParseError, match="no JobMount"):
        await connector.list_page(tenant)


@pytest.mark.asyncio
async def test_detail_parses_fields_and_wrapped_apply(transport):
    connector, tenant, _client = transport(route)
    page = await connector.list_page(tenant)
    # Walk to a posting whose detail fixture matches (Geneticist).
    stub = None
    cursor = page.next_cursor
    seen = list(page.postings)
    while stub is None and cursor is not None:
        page = await connector.list_page(tenant, cursor)
        seen.extend(page.postings)
        cursor = page.next_cursor if not page.is_last else None
    stub = next(p for p in seen if p.external_id == "11460804")
    detail = await connector.fetch_detail(tenant, stub)
    assert detail.title == "Geneticist"
    assert detail.company_raw == "Children's Minnesota"
    assert detail.employment_type_raw == "Full Time"
    assert detail.location_raw and "St. Paul" in detail.location_raw
    assert detail.description_html and "Children" in detail.description_html
    assert detail.apply_urls[0].startswith("https://careers.childrensmn.org/")
    assert detail.raw["wrapped_apply"] is True
    assert detail.posted_at_raw and detail.raw["posted_estimated"] is True


@pytest.mark.asyncio
async def test_detail_without_fingerprint_fails(transport):
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).startswith(f"https://{HOST}/career/"):
            body = fixture("detail_geneticist.html").replace(b"JobMount", b"OtherBoard")
            return httpx.Response(200, content=body)
        return route(request)

    connector, tenant, _client = transport(handler)
    page = await connector.list_page(tenant)
    stub = page.postings[0]
    with pytest.raises(ConnectorParseError, match="fingerprint"):
        await connector.fetch_detail(tenant, stub)


@pytest.mark.asyncio
async def test_gzip_response_round_trips_without_double_decode(transport):
    payload = gzip.compress(fixture("sitemap.xml"))

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/sitemap.xml"):
            return httpx.Response(
                200,
                content=payload,
                headers={"Content-Encoding": "gzip", "Content-Type": "application/xml"},
            )
        return route(request)

    connector, tenant, _client = transport(handler)
    page = await connector.list_page(tenant)
    assert page.postings


@pytest.mark.asyncio
async def test_invalid_cursor_rejected(transport):
    connector, tenant, _client = transport(route)
    with pytest.raises(ValueError):
        await connector.list_page(tenant, "bogus")


@pytest.mark.asyncio
async def test_sitemap_lag_both_directions_still_proves_full(transport):
    """Surface-only ids (newer than sitemap) + stale sitemap id (404)."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/sitemap.xml"):
            body = fixture("sitemap.xml").replace(
                b"11460804/Geneticist-Minnesota-Mn-St-Paul",
                b"99999999/Gone-Job-Minnesota-Mn-St-Paul",
            )
            return httpx.Response(200, content=body)
        if "/career/99999999/" in url:
            return httpx.Response(404)
        return route(request)

    connector, tenant, _client = transport(handler)
    discovered: set[str] = set()
    cursor: str | None = None
    while True:
        page = await connector.list_page(tenant, cursor)
        discovered |= {p.external_id for p in page.postings}
        if page.is_last:
            break
        cursor = page.next_cursor
    # 11460804 is surface-discovered via detail resolution path only
    # in the base fixture; here the stale 99999999 is excluded and
    # the two surface ids stand on their surface totals.
    assert "99999999" not in discovered
    assert page.total_expected == len(discovered)
