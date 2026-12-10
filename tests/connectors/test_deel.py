"""Sanitized fixtures and MockTransport only. No public board calls.

Shapes pinned live 2026-12-09 (tenant klarna, 85 postings): RSC
``jobPostings`` array with ``$<hexid>`` description text rows,
sitemap identity-set equality, ``periodSlug`` present on
compensation, unknown tenant = 200 "Job Board Not Found" shell.
Fixtures carry 3 real postings trimmed from that capture.
"""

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
from jobindex.connectors.deel import DeelConnector, DeelPosting, discover_tenant
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "deel"
BASE = "https://jobs.deel.com/klarna"
ID0 = "18d2f158-45f7-47d4-a3a7-f314d9b76a5b"


@pytest.mark.parametrize(
    "url",
    [BASE, BASE + "/", BASE + f"/job-details/{ID0}/overview"],
)
def test_discovery(url):
    assert discover_tenant(url).tenant_key == "klarna"
    assert discover_tenant(url).entry_url == BASE


@pytest.mark.parametrize(
    "url",
    [
        "https://jobs.deel.com/",
        "https://jobs.deel.com/Klarna",
        "https://jobs.deel.com/klarna?x=1",
        "http://jobs.deel.com/klarna",
        "https://jobs.deel.com.evil.test/klarna",
        "https://jobs.deel.com@evil.test/klarna",
        "https://jobs.deel.com:443/klarna",
        "https://jobs.deel.com/klarna/job-details/abc/overview",
        "https://jobs.deel.com/klarna/job-details/" + ID0 + "/application",
        "https://deel.com/klarna",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug="klarna"):
        tenant = discover_tenant(f"https://jobs.deel.com/{slug}")
        context = ConnectorContext(
            ConnectorConfig(
                "deel",
                tenant,
                "source-" + slug,
                max_attempts=2,
                rate_limit_config=RateLimitConfig(
                    requests_per_second=1000, burst_allowance=20
                ),
                retry_base_wait=0,
                retry_max_wait=1,
                retry_jitter=0,
            )
        )
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
            headers={"User-Agent": "fixture-agent"},
        )
        monkeypatch.setattr(context, "_client", client)
        return DeelConnector(context), tenant, client

    return setup


def _handler(board="board.html", sitemap="sitemap.xml", calls=None):
    def handle(request):
        url = str(request.url)
        if calls is not None:
            calls.append(url)
        assert request.method == "GET"
        assert {"authorization", "cookie"}.isdisjoint(request.headers)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=(FIX / "robots.txt").read_bytes())
        if url.endswith("/sitemap.xml"):
            return httpx.Response(200, content=(FIX / sitemap).read_bytes())
        if "/job-details/" in url:
            return httpx.Response(200, content=(FIX / "detail.html").read_bytes())
        return httpx.Response(200, content=(FIX / board).read_bytes())

    return handle


async def test_listing_full_proof_and_mapping(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls=calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.EMBEDDED_JSON
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 3 and page.http_status == 200
        assert len(page.postings) == 3
        first = page.postings[0]
        assert isinstance(first, DeelPosting)
        assert first.external_id == ID0
        assert first.title == "Senior Analytics Manager - Pricing & Optimisation"
        assert first.source_url == f"{BASE}/job-details/{ID0}/overview"
        assert first.apply_urls == (first.source_url,)
        assert first.company_raw == "Klarna"
        assert first.remote_raw == "onsite"
        assert first.employment_type_raw == "Full-time"
        assert first.location_raw and "London" in first.location_raw
        # ERR-D-2026-115: posted time is the publication timestamp
        # (== detail datePosted), not record creation createdAt.
        assert first.posted_at_raw == "2026-10-13T15:44:33.777Z"
        assert first.description_html.startswith("<p>")
        assert first.salary_raw and '"periodSlug":"annually"' in first.salary_raw
        # Robots fetched before enumeration; /api/ never touched.
        assert calls[0].endswith("/robots.txt")
        assert not any("/api/" in c for c in calls)


async def test_remote_work_arrangement_mapping_fixture_verified(transport):
    """ERR-D-2026-114: REMOTE enum mapping pinned fixture-side.

    The value was not observed live; this proves only the mapping
    path, labelled fixture-verified — live observation stays open.
    """
    board = (FIX / "board.html").read_bytes().replace(
        b'\\"workArrangementEnum\\":\\"ON_SITE\\"',
        b'\\"workArrangementEnum\\":\\"REMOTE\\"',
        1,
    )
    assert b'\\"workArrangementEnum\\":\\"REMOTE\\"' in board

    def handle(request):
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=(FIX / "robots.txt").read_bytes())
        if url.endswith("/sitemap.xml"):
            return httpx.Response(200, content=(FIX / "sitemap.xml").read_bytes())
        return httpx.Response(200, content=board)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings[0].remote_raw == "remote"


async def test_sitemap_mismatch_fails_closed(transport):
    connector, tenant, client = transport(_handler(sitemap="sitemap_mismatch.xml"))
    async with client:
        with pytest.raises(ConnectorParseError, match="completeness proof failed"):
            await connector.list_page(tenant)


async def test_unknown_tenant_is_invalid_never_empty(transport):
    connector, tenant, client = transport(
        _handler(board="board_unknown.html"), slug="zzz-no-such-tenant-9x7q"
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="invalid tenant"):
            await connector.list_page(tenant)


async def test_legit_empty_board_is_full_zero(transport):
    connector, tenant, client = transport(
        _handler(board="board_empty.html", sitemap="sitemap_empty.xml")
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.total_expected == 0 and page.is_last


async def test_detail_identity_verification(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
        assert detail.external_id == ID0
        assert detail.posted_at_raw == "2026-10-13T15:44:33.777Z"
        assert detail.description_html


async def test_detail_rejects_foreign_posting(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
        foreign = DeelPosting(
            external_id=ID0,
            title="x",
            source_url=page.postings[0].source_url,
            apply_urls=page.postings[0].apply_urls,
            tenant_key="other",
            source_id="source-klarna",
        )
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)


async def test_robots_disallowed_route_fails_closed(transport):
    def handle(request):
        return httpx.Response(200, text="User-agent: *\nDisallow: /\n")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="robots-disallowed"):
            await connector.list_page(tenant)


async def test_gzip_shaped_board_round_trips(transport):
    # Seam test (W2-M2 lesson): a gzip-encoded upstream body must
    # decode through the shared send path without double-decode.
    import gzip

    body = gzip.compress((FIX / "board.html").read_bytes())

    def handle(request):
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=(FIX / "robots.txt").read_bytes())
        if url.endswith("/sitemap.xml"):
            return httpx.Response(200, content=(FIX / "sitemap.xml").read_bytes())
        return httpx.Response(
            200, content=body, headers={"Content-Encoding": "gzip"}
        )

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 3
