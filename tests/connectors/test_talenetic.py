"""Live-shape-derived fixtures and MockTransport only. No public site calls.

Fixture provenance: route shape captured 2026-12-09 from
nurses.co.uk, which measured Jobiqo-powered (ERR-D-2026-027); the
fixtures pin the spec route shape, not a confirmed Talenetic tenant.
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
from jobindex.connectors.talenetic import TaleneticConnector, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "talenetic"
HOST = "board.example.test"


def fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}",
        f"https://{HOST}/",
        f"https://{HOST}/jobs",
        f"https://{HOST}/jobs/",
        f"https://{HOST}/job/assessment-nurse-186213",
        "https://procontractjobs.talenetic.com/jobs",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.entry_url == f"https://{tenant.tenant_key}/"


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/jobs",
        f"https://{HOST}/careers",
        f"https://{HOST}/job/no-numeric-id",
        f"https://{HOST}/jobs?page=2",
        f"https://{HOST}/jobs#frag",
        f"https://{HOST}:8443/jobs",
        f"https://user@{HOST}/jobs",
        "https://127.0.0.1/jobs",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, host=HOST):
        tenant = discover_board(f"https://{host}/jobs")
        context = ConnectorContext(
            ConnectorConfig(
                "talenetic",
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
        return TaleneticConnector(context), tenant, client

    return setup


def route(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    assert request.method == "GET", "Talenetic surface is GET-only"
    assert "authorization" not in {k.lower() for k in request.headers}
    assert "cookie" not in {k.lower() for k in request.headers}
    if url == f"https://{HOST}/jobs":
        return httpx.Response(200, content=fixture("listing_page1_no_fingerprint.html"))
    if url == f"https://{HOST}/jobs?page=2":
        return httpx.Response(200, content=fixture("listing_page2.html"))
    if url == f"https://{HOST}/jobs?page=3":
        return httpx.Response(200, content=fixture("listing_empty.html"))
    if url == f"https://{HOST}/sitemap.xml":
        body = fixture("sitemap_index.xml").replace(b"www.nurses.co.uk", HOST.encode())
        return httpx.Response(200, content=body)
    if url == f"https://{HOST}/sitemap.xml?page=1":
        body = fixture("sitemap_page1.xml").replace(b"www.nurses.co.uk", HOST.encode())
        return httpx.Response(200, content=body)
    if url == f"https://{HOST}/sitemap.xml?page=2":
        return httpx.Response(200, content=fixture("sitemap_page2.xml"))
    if "/job/" in url:
        slug_id = url.rsplit("/job/", 1)[1].encode()
        body = fixture("detail_jobposting.html").replace(b"www.nurses.co.uk", HOST.encode())
        body = body.replace(b"assessment-nurse-186213", slug_id)
        return httpx.Response(200, content=body)
    return httpx.Response(404)


@pytest.mark.asyncio
async def test_full_walk_reconciles_pager_and_sitemap(transport):
    connector, tenant, _client = transport(route)
    assert connector.transport is TransportClass.HTML
    assert closure_eligible(connector.completeness)

    page1 = await connector.list_page(tenant)
    assert not page1.is_last
    ids1 = {p.external_id for p in page1.postings}
    assert "186213" in ids1
    assert all(p.description_html == "" for p in page1.postings)

    page2 = await connector.list_page(tenant, page1.next_cursor)
    assert not page2.is_last
    ids2 = {p.external_id for p in page2.postings}
    assert ids1.isdisjoint(ids2)

    page3 = await connector.list_page(tenant, page2.next_cursor)
    assert page3.is_last
    # Sitemap ids not on the pager resolve through detail (bounded).
    resolved = {p.external_id for p in page3.postings}
    assert resolved
    assert all(p.description_html for p in page3.postings)
    discovered = ids1 | ids2 | resolved
    assert page3.total_expected == len(discovered)


@pytest.mark.asyncio
async def test_competitor_fingerprint_rejects_board(transport):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=fixture("listing_page1.html"))

    connector, tenant, _client = transport(handler)
    with pytest.raises(ConnectorParseError, match="competitor"):
        await connector.list_page(tenant)


@pytest.mark.asyncio
async def test_empty_board_requires_sitemap_evidence(transport):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/jobs"):
            return httpx.Response(200, content=fixture("listing_empty.html"))
        if url.endswith("/sitemap.xml"):
            return httpx.Response(200, content=fixture("sitemap_page2.xml"))
        return httpx.Response(404)

    connector, tenant, _client = transport(handler)
    page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 0 and page.postings == ()


@pytest.mark.asyncio
async def test_missing_sitemap_never_reads_empty(transport):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/jobs"):
            return httpx.Response(200, content=fixture("listing_empty.html"))
        return httpx.Response(404)

    connector, tenant, _client = transport(handler)
    with pytest.raises(httpx.HTTPStatusError):
        await connector.list_page(tenant)


@pytest.mark.asyncio
async def test_detail_parses_jsonld(transport):
    connector, tenant, _client = transport(route)
    page1 = await connector.list_page(tenant)
    stub = next(p for p in page1.postings if p.external_id == "186213")
    detail = await connector.fetch_detail(tenant, stub)
    assert detail.title == "Assessment Nurse"
    assert detail.description_html and "p" in detail.description_html[:64]
    assert detail.company_raw
    assert detail.salary_raw and detail.salary_raw.startswith("GBP 350")
    assert detail.posted_at_raw and detail.posted_at_raw.startswith("2026-")
    assert detail.remote_raw is None  # no jobLocationType in fixture


@pytest.mark.asyncio
async def test_detail_canonical_mismatch_fails(transport):
    def handler(request: httpx.Request) -> httpx.Response:
        if "/job/" in str(request.url):
            return httpx.Response(200, content=fixture("detail_jobposting.html"))
        return route(request)

    connector, tenant, _client = transport(handler)
    page1 = await connector.list_page(tenant)
    stub = next(p for p in page1.postings if p.external_id != "186213")
    with pytest.raises(ConnectorParseError, match="canonical"):
        await connector.fetch_detail(tenant, stub)


@pytest.mark.asyncio
async def test_gzip_response_round_trips_without_double_decode(transport):
    payload = gzip.compress(fixture("listing_page1_no_fingerprint.html"))

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=payload,
            headers={"Content-Encoding": "gzip", "Content-Type": "text/html"},
        )

    connector, tenant, _client = transport(handler)
    page = await connector.list_page(tenant)
    assert {p.external_id for p in page.postings}


@pytest.mark.asyncio
async def test_invalid_cursor_rejected(transport):
    connector, tenant, _client = transport(route)
    with pytest.raises(ValueError):
        await connector.list_page(tenant, "not-a-cursor")


@pytest.mark.asyncio
async def test_stale_sitemap_entry_excluded_from_total(transport):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/job/icu-nurse-tasmania-148591" in url:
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
    assert "148591" not in discovered
    assert page.total_expected == len(discovered)
