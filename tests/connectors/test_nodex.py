"""Sanitized live-shape derivatives and MockTransport only. No public board calls."""

from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    RateLimitConfig,
)
from jobindex.connectors.nodex import NodexConnector, NodexPosting, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "nodex"
HOST = "www.emotivtech.co.uk"


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}",
        f"https://{HOST}/",
        f"https://{HOST}/search",
        f"https://{HOST}/job/group-quality-manager-south-darenth-kent/846",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.entry_url == f"https://{HOST}/search"


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/search",
        f"https://user@{HOST}/search",
        f"https://{HOST}:443/search",
        "https://192.168.0.1/search",
        f"https://{HOST}/search?page=2",  # robots-disallowed query search
        f"https://{HOST}/job/group-quality-manager/abc",
        f"https://{HOST}/job/group-quality-manager/0",
        f"https://{HOST}/about",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, host=HOST):
        tenant = discover_board(f"https://{host}/search")
        context = ConnectorContext(
            ConnectorConfig(
                "nodex",
                tenant,
                "source-" + host,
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
        return NodexConnector(context), tenant, client

    return setup


def _board(calls, *, sitemap="sitemap.xml", search="search.html"):
    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert "page=" not in str(request.url)  # robots-disallowed query pagination
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        if path == "/sitemap.xml":
            return httpx.Response(200, content=(FIX / sitemap).read_bytes())
        if path == "/search":
            return httpx.Response(200, content=(FIX / search).read_bytes())
        if path.startswith("/job/"):
            job_id = path.rstrip("/").rsplit("/", 1)[-1]
            fixture = FIX / f"detail_{job_id}.html"
            if fixture.exists():
                return httpx.Response(200, content=fixture.read_bytes())
            return httpx.Response(404)
        return httpx.Response(404)

    return handle


async def test_full_proof_sitemap_equals_search_total(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.HTML
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 2
        assert len(page.postings) == page.total_expected
        assert [p.external_id for p in page.postings] == ["846", "847"]
        assert page.postings[0].title == "Group Quality Manager"
        assert page.postings[0].updated_at_raw == "2026-12-06T06:23:10+00:00"


async def test_total_mismatch_closes_nothing(transport):
    calls = []
    connector, tenant, client = transport(_board(calls, search="search_mismatch.html"))
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 3
        assert len(page.postings) == 2  # discovered != total_expected: incomplete


async def test_legit_empty_board(transport):
    calls = []
    connector, tenant, client = transport(
        _board(calls, sitemap="sitemap_empty.xml", search="search_empty.html")
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last
        assert page.total_expected == 0


async def test_wrong_host_is_not_empty(transport):
    def handle(request):
        return httpx.Response(404)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError):
            await connector.list_page(tenant)


async def test_detail_mapping_textual_salary_and_identifier(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        page = await connector.list_page(tenant)
        posting = page.postings[0]
        assert isinstance(posting, NodexPosting)
        detail = await connector.fetch_detail(tenant, posting)
        assert detail.title == "Group Quality Manager"
        assert detail.salary_raw == "GBP Competitive salary"  # textual: verbatim, unparsed
        assert detail.location_raw == "South Darenth, Kent, Kent"
        assert detail.employment_type_raw == "Part time"
        assert detail.posted_at_raw == "2026-10-14T16:55:50+01:00"
        assert detail.raw["identifier"] == 1393  # secondary ref; URL id stays external_id
        assert detail.external_id == "846"
        assert detail.remote_raw is None


async def test_detail_rejects_foreign_posting(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    foreign = NodexPosting(
        external_id="846",
        title="X",
        source_url=f"https://{HOST}/job/group-quality-manager-south-darenth-kent/846",
        apply_urls=(f"https://{HOST}/job/group-quality-manager-south-darenth-kent/846",),
        tenant_key=HOST,
        source_id="source-other",
    )
    async with client:
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)


async def test_gzip_shaped_detail_round_trips(transport):
    import gzip

    body = (FIX / "detail_846.html").read_bytes()

    def handle(request):
        return httpx.Response(
            200,
            content=gzip.compress(body),
            headers={"Content-Encoding": "gzip", "Content-Type": "text/html"},
        )

    connector, tenant, client = transport(handle)
    url = f"https://{HOST}/job/group-quality-manager-south-darenth-kent/846"
    posting = NodexPosting(
        external_id="846",
        title="Group Quality Manager",
        source_url=url,
        apply_urls=(url,),
        tenant_key=HOST,
        source_id="source-" + HOST,
    )
    async with client:
        detail = await connector.fetch_detail(tenant, posting)
        assert detail.title == "Group Quality Manager"
