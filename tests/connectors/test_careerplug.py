"""Sanitized spec-shape derivatives and MockTransport only."""

from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, closure_eligible
from jobindex.connectors.careerplug import (
    DEP_C_16,
    CareerPlugConnector,
    CareerPlugPosting,
    discover_board,
)
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.db.enums import TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "careerplug"
HOST = "fastsigns-careers.careerplug.com"


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}/jobs",
        f"https://{HOST}/jobs/101",
        f"https://{HOST}/",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == "fastsigns-careers"
    assert tenant.entry_url == f"https://{HOST}/jobs"


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/jobs",
        "https://fastsigns.careerplug.com/jobs",  # missing -careers suffix
        "https://careerplug.com/jobs",
        f"https://{HOST}/jobs.js",  # robots-disallowed feed is never a board URL
        f"https://{HOST}/jobs/101/apps/new",
        f"https://{HOST}/jobs?page=2",
        f"https://user@{HOST}/jobs",
        f"https://{HOST}:443/jobs",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler):
        tenant = discover_board(f"https://{HOST}/jobs")
        context = ConnectorContext(
            ConnectorConfig(
                "careerplug",
                tenant,
                "source-careerplug",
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
            headers={"Authorization": "Bearer fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return CareerPlugConnector(context), tenant, client

    return setup


def _board(calls, *, confirm_p1="listing_p1.html", detail_status=200):
    def handle(request):
        calls.append((request.method, str(request.url)))
        assert request.method == "GET"
        assert "jobs.js" not in str(request.url)
        assert {"authorization", "cookie"}.isdisjoint(request.headers)
        path, query = request.url.path, request.url.query.decode()
        if path == "/jobs":
            page = query.removeprefix("page=") or "1"
            calls_p1 = [c for c in calls if c[1].endswith("page=1")]
            if page == "1" and len(calls_p1) > 1:
                return httpx.Response(200, content=(FIX / confirm_p1).read_bytes())
            name = {"1": "listing_p1.html", "2": "listing_p2.html"}.get(page, "listing_empty.html")
            return httpx.Response(200, content=(FIX / name).read_bytes())
        if path == "/jobs/101":
            if detail_status != 200:
                return httpx.Response(detail_status)
            return httpx.Response(302, headers={"Location": "/jobs/101/apps/new"})
        if path == "/jobs/101/apps/new":
            return httpx.Response(200, content=(FIX / "detail_101.html").read_bytes())
        return httpx.Response(404)

    return handle


async def test_walk_mapping_and_detail(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.HTML
        assert not closure_eligible(connector.completeness)  # WINDOWED: PARTIAL ceiling
        page = await connector.list_page(tenant)
        assert page.is_last and page.total_expected == 3 and page.http_status == 200
        assert [p.external_id for p in page.postings] == ["101", "102", "103"]
        first = page.postings[0]
        assert isinstance(first, CareerPlugPosting)
        assert first.title == "Store Manager"
        assert first.source_url == f"https://{HOST}/jobs/101"
        assert first.description_html == ""  # detail-required
        detailed = await connector.fetch_detail(tenant, first)
        assert detailed.company_raw == "Example Signs"
        assert detailed.employment_type_raw == "FULL_TIME"
        assert detailed.location_raw == "Austin, TX, 78701, US"
        assert detailed.posted_at_raw == "2026-12-01"
        assert "Lead the store" in detailed.description_html
        normalized = normalize_posting(detailed)
        assert normalized.salary_min == 60000 and normalized.salary_max == 75000
    urls = [u for _, u in calls]
    assert urls.count(f"https://{HOST}/jobs?page=1") == 2  # walk + confirmation
    assert f"https://{HOST}/jobs/101/apps/new" in urls  # via redirect only


async def test_empty_board_walk(transport):
    def handle(request):
        return httpx.Response(200, content=(FIX / "listing_empty.html").read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.total_expected == 0 and page.is_last


async def test_confirmation_mismatch_is_incomplete(transport):
    connector, tenant, client = transport(_board([], confirm_p1="listing_p2.html"))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_detail_redirect_off_canonical_path_rejected(transport):
    def handle(request):
        if request.url.path == "/jobs/101":
            return httpx.Response(302, headers={"Location": "https://evil.example/jobs/101"})
        return httpx.Response(200, content=(FIX / "listing_p1.html").read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        posting = CareerPlugPosting(
            external_id="101",
            title="Store Manager",
            source_url=f"https://{HOST}/jobs/101",
            apply_urls=(f"https://{HOST}/jobs/101",),
            tenant_key="fastsigns-careers",
            source_id="source-careerplug",
        )
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, posting)


async def test_detail_dom_fallback_without_jsonld(transport):
    # Live-measured (fastsigns): some detail pages carry no JSON-LD.
    def handle(request):
        if request.url.path == "/jobs":
            return httpx.Response(200, content=(FIX / "listing_p1.html").read_bytes())
        if request.url.path == "/jobs/103":
            return httpx.Response(302, headers={"Location": "/jobs/103/apps/new"})
        if request.url.path == "/jobs/103/apps/new":
            return httpx.Response(200, content=(FIX / "detail_103.html").read_bytes())
        raise AssertionError(request.url)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        posting = page.postings[0]
        detail = await connector.fetch_detail(
            tenant,
            CareerPlugPosting(
                external_id="103",
                title=posting.title,
                source_url="https://example-careers.careerplug.com/jobs/103",
                apply_urls=posting.apply_urls,
                tenant_key=posting.tenant_key,
                source_id=posting.source_id,
            ),
        )
    assert detail.title == "Sign Production"
    assert "Produce signs" in detail.description_html
    assert detail.employment_type_raw == "FULL_TIME"
    assert detail.company_raw == "EXAMPLE #123"
    assert detail.raw["dom_fallback"] is True


async def test_detail_404_raises(transport):
    connector, tenant, client = transport(_board([], detail_status=404))
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(httpx.HTTPStatusError):
            await connector.fetch_detail(tenant, page.postings[0])


async def test_listing_redirect_is_invalid_tenant_not_empty(transport):
    # Live-measured T1 trap: unknown tenants answer 302, not an empty board.
    def handle(request):
        return httpx.Response(302, headers={"Location": "https://www.careerplug.com/"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_cursor_rejected_and_dep_c_16(transport):
    connector, tenant, client = transport(_board([]))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="2")
    assert len(DEP_C_16) == 10
    assert DEP_C_16["description_availability"] == "detail-required"
