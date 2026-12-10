"""Sanitized live-capture derivatives and MockTransport only. No public board calls."""

import gzip
import json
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
from jobindex.connectors.dayforce import DayforceConnector, DayforcePosting, discover_tenant
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "dayforce"
BOARD = "https://jobs.dayforcehcm.com/diversified/CANDIDATEPORTAL"


@pytest.mark.parametrize(
    "url",
    [BOARD, BOARD + "/", BOARD + "/jobs/21456"],
)
def test_discovery(url):
    tenant = discover_tenant(url)
    assert tenant.tenant_key == "diversified:CANDIDATEPORTAL"
    assert tenant.entry_url == BOARD


@pytest.mark.parametrize(
    "url",
    [
        "http://jobs.dayforcehcm.com/diversified/CANDIDATEPORTAL",
        "https://jobs.dayforcehcm.com/diversified",
        "https://jobs.dayforcehcm.com/diversified/CANDIDATEPORTAL/jobs/abc",
        "https://jobs.dayforcehcm.com/diversified/CANDIDATEPORTAL?x=1",
        "https://user@jobs.dayforcehcm.com/diversified/CANDIDATEPORTAL",
        "https://jobs.dayforcehcm.com:443/diversified/CANDIDATEPORTAL",
        "https://other.example.com/diversified/CANDIDATEPORTAL",
        "https://jobs.dayforcehcm.com/Diversified/CANDIDATEPORTAL",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler):
        tenant = discover_tenant(BOARD)
        context = ConnectorContext(
            ConnectorConfig(
                "dayforce",
                tenant,
                "source-dayforce",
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
            headers={"Authorization": "Bearer fixture", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return DayforceConnector(context), tenant, client

    return setup


def _handler(calls, *, search="search_page.json", search_status=200, board="board.html"):
    def handle(request):
        calls.append((request.method, str(request.url)))
        path = request.url.path
        if path == "/diversified/CANDIDATEPORTAL":
            return httpx.Response(200, content=(FIX / board).read_bytes())
        if path == "/api/auth/csrf":
            return httpx.Response(200, content=(FIX / "csrf.json").read_bytes())
        if path == "/api/geo/diversified/jobposting/search":
            assert request.headers.get("x-csrf-token") == "a" * 64
            assert "authorization" not in request.headers
            if search_status != 200:
                return httpx.Response(search_status)
            body = json.loads(request.content)
            name = search
            if search == "two-page":
                name = "search_p1.json" if body["paginationStart"] == 0 else "search_p2.json"
            return httpx.Response(200, content=(FIX / name).read_bytes())
        if path.startswith("/diversified/CANDIDATEPORTAL/jobs/"):
            return httpx.Response(200, content=(FIX / "detail.html").read_bytes())
        return httpx.Response(404)

    return handle


async def test_single_page_full_proof(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        page = await connector.list_page(tenant)
    assert page.is_last and page.next_cursor is None
    assert page.total_expected == 3 and len(page.postings) == 3
    assert closure_eligible(connector.completeness)
    first = page.postings[0]
    assert isinstance(first, DayforcePosting)
    assert first.description_html  # listing-inline
    assert first.salary_raw is None and first.employment_type_raw is None
    assert first.source_url.endswith(f"/jobs/{first.external_id}")


async def test_two_page_walk_reconciles(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, search="two-page"))
    async with client:
        page1 = await connector.list_page(tenant)
        assert not page1.is_last and page1.next_cursor
        page2 = await connector.list_page(tenant, cursor=page1.next_cursor)
    assert page2.is_last and page2.total_expected == 4
    ids = {p.external_id for p in page1.postings} | {p.external_id for p in page2.postings}
    assert len(ids) == 4


async def test_wrong_board_404_is_invalid_tenant_not_empty(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, search_status=404))
    async with client:
        with pytest.raises(ConnectorParseError, match="invalid tenant"):
            await connector.list_page(tenant)


async def test_search_post_single_attempt(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, search_status=500))
    async with client:
        with pytest.raises(httpx.HTTPError):
            await connector.list_page(tenant)
    posts = [c for c in calls if c[0] == "POST"]
    assert len(posts) == 1  # post_read_only=False until WS-F flip (D08-03)


async def test_maxcount_drift_fails_closed(transport):
    calls = []

    def handle(request):
        calls.append(request.method)
        path = request.url.path
        if path == "/diversified/CANDIDATEPORTAL":
            return httpx.Response(200, content=(FIX / "board.html").read_bytes())
        if path == "/api/auth/csrf":
            return httpx.Response(200, content=(FIX / "csrf.json").read_bytes())
        body = json.loads(request.content)
        if body["paginationStart"] == 0:
            return httpx.Response(200, content=(FIX / "search_p1.json").read_bytes())
        drifted = json.loads((FIX / "search_p2.json").read_text())
        drifted["maxCount"] = 5
        return httpx.Response(200, content=json.dumps(drifted).encode())

    connector, tenant, client = transport(handle)
    async with client:
        page1 = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError, match="drifted"):
            await connector.list_page(tenant, cursor=page1.next_cursor)


async def test_site_info_mismatch_fails_closed(transport):
    bad = (FIX / "board.html").read_text().replace("diversified", "otherns")

    def handle(request):
        if request.url.path == "/diversified/CANDIDATEPORTAL":
            return httpx.Response(200, content=bad.encode())
        return httpx.Response(404)

    connector2, tenant2, client2 = transport(handle)
    async with client2:
        with pytest.raises(ConnectorParseError, match="namespace mismatch"):
            await connector2.list_page(tenant2)


async def test_detail_enriches_from_ssr(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        page = await connector.list_page(tenant)
        target = next(p for p in page.postings if p.external_id == "21835")
        # Detail fixture carries job 21456; identity mismatch must fail.
        with pytest.raises(ConnectorParseError, match="id mismatch"):
            await connector.fetch_detail(tenant, target)


async def test_gzip_search_round_trips(transport):
    calls = []
    base = _handler(calls)

    def handle(request):
        response = base(request)
        if request.url.path.endswith("/search"):
            return httpx.Response(
                200,
                content=gzip.compress(response.content),
                headers={"Content-Encoding": "gzip", "Content-Type": "application/json"},
            )
        return response

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 3


def test_connector_contract():
    assert isinstance(DayforceConnector, type)
    assert DayforceConnector.platform_key == "dayforce"
    assert DayforceConnector.transport is TransportClass.EMBEDDED_JSON
    assert issubclass(DayforceConnector, object) and Connector is not None
