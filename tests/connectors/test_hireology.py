"""Sanitized live-shape derivatives and MockTransport only. No board calls."""

import gzip
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.hireology import HireologyConnector, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "hireology"
BOARD = "examplehealth"


@pytest.mark.parametrize(
    "url",
    [
        f"https://careers.hireology.com/{BOARD}",
        f"https://careers.hireology.com/{BOARD}/",
        "https://careers.hireology.com/examplechild/1002/description",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.entry_url == f"https://careers.hireology.com/{tenant.tenant_key}"


@pytest.mark.parametrize(
    "url",
    [
        f"http://careers.hireology.com/{BOARD}",
        f"https://careers.hireology.com/{BOARD}?page=2",
        "https://careers.hireology.com/",
        "https://careers.hireology.com/examplehealth/0/description",
        "https://example.com/examplehealth",
        "https://careers.hireology.com/a/b/c",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler):
        tenant = discover_board(f"https://careers.hireology.com/{BOARD}")
        context = ConnectorContext(
            ConnectorConfig(
                "hireology",
                tenant,
                "source-hireology",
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
        return HireologyConnector(context), tenant, client

    return setup


def _board(calls, *, sitemap="sitemap_1.xml", listing="listing_page1.html", gzip_body=False):
    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        if path == f"/{BOARD}":
            page = request.url.params.get("page", "1")
            name = listing if page == "1" else "listing_empty.html"
            content = (FIX / name).read_bytes()
            if gzip_body:
                return httpx.Response(
                    200, content=gzip.compress(content), headers={"content-encoding": "gzip"}
                )
            return httpx.Response(200, content=content)
        if path == "/sitemap_index.xml":
            return httpx.Response(200, content=(FIX / "sitemap_index.xml").read_bytes())
        if path == "/sitemaps/sitemap-1.xml":
            return httpx.Response(200, content=(FIX / sitemap).read_bytes())
        if path == "/examplehealth/1001/description":
            return httpx.Response(200, content=(FIX / "detail_1001.html").read_bytes())
        return httpx.Response(404)

    return handle


async def _walk(connector, tenant):
    """Walk cursor segments to completion; return (postings, final page)."""
    postings = []
    cursor = None
    while True:
        page = await connector.list_page(tenant, cursor)
        postings.extend(page.postings)
        if page.is_last:
            return postings, page
        assert page.next_cursor is not None
        cursor = page.next_cursor


async def test_full_walk_sitemap_agreement(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        postings, page = await _walk(connector, tenant)
    assert sorted(p.external_id for p in postings) == ["1001", "1002"]
    assert page.is_last and page.total_expected == 2
    assert connector.completeness.value == "full"
    assert closure_eligible(connector.completeness)
    assert connector.transport is TransportClass.HTML
    assert isinstance(connector, Connector)


async def test_sitemap_mismatch_reports_incomplete_total(transport):
    connector, tenant, client = transport(_board([], sitemap="sitemap_1_mismatch.xml"))
    async with client:
        postings, page = await _walk(connector, tenant)
    assert len(postings) == 2
    assert page.total_expected == 3  # discovered != total -> closes nothing


async def test_wrong_board_canonical_fails_closed(transport):
    connector, tenant, client = transport(_board([], listing="listing_wrong_board.html"))
    async with client:
        with pytest.raises(ConnectorParseError):
            await _walk(connector, tenant)


async def test_empty_board_with_sitemap_jobs_is_incomplete(transport):
    connector, tenant, client = transport(_board([], listing="listing_empty.html"))
    async with client:
        with pytest.raises(ConnectorParseError):
            await _walk(connector, tenant)


async def test_gzip_listing_round_trips(transport):
    connector, tenant, client = transport(_board([], gzip_body=True))
    async with client:
        postings, _page = await _walk(connector, tenant)
    assert len(postings) == 2


async def test_detail_jsonld(transport):
    connector, tenant, client = transport(_board([]))
    async with client:
        postings, _page = await _walk(connector, tenant)
        target = next(p for p in postings if p.external_id == "1001")
        detail = await connector.fetch_detail(tenant, target)
    assert detail.title == "Registered Nurse"
    assert "Provide patient care" in detail.description_html
    assert detail.location_raw == "Chicago, IL, 60601, US"
    assert detail.salary_raw == "USD 40-55 HOUR"
    assert detail.company_raw == "Example Health"
    assert detail.remote_raw is None
    assert detail.org == "examplehealth"
