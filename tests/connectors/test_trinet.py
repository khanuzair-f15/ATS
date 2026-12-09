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
from jobindex.connectors.trinet import TriNetConnector, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "trinet"
BASE = "/companies/17298-example-kitchen-ltd/jobs"


@pytest.mark.parametrize(
    "url",
    [
        f"https://app.trinethire.com{BASE}",
        f"https://app.trinethire.com{BASE}/94923-institutional-partnerships-manager",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == "17298"


@pytest.mark.parametrize(
    "url",
    [
        f"https://app.trinethire.com{BASE}?page=2",
        "https://app.trinethire.com/companies/0-x/jobs",
        "https://app.trinethire.com/confidential/jobs/94923-x",
        "https://example.com/companies/17298-x/jobs",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler):
        tenant = discover_board(f"https://app.trinethire.com{BASE}")
        context = ConnectorContext(
            ConnectorConfig(
                "trinet",
                tenant,
                "source-trinet",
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
        return TriNetConnector(context), tenant, client

    return setup


def _board(calls, *, page1="listing_page1.html", gzip_body=False):
    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        if path == BASE:
            page = request.url.params.get("page", "1")
            names = {"1": page1, "2": "listing_page2.html"}
            content = (FIX / names.get(page, "listing_empty.html")).read_bytes()
            if gzip_body:
                return httpx.Response(
                    200, content=gzip.compress(content), headers={"content-encoding": "gzip"}
                )
            return httpx.Response(200, content=content)
        if path == f"{BASE}/94923-institutional-partnerships-manager":
            return httpx.Response(200, content=(FIX / "detail_94923.html").read_bytes())
        return httpx.Response(404)

    return handle


async def test_walk_windowed_attribution_preserved(transport):
    connector, tenant, client = transport(_board([]))
    async with client:
        page = await connector.list_page(tenant)
    assert [p.external_id for p in page.postings] == ["94923", "94924", "94925"]
    assert all(p.company_raw == "Example Kitchen LTD" for p in page.postings)
    assert all(p.tenant_key == "17298" for p in page.postings)
    assert page.is_last and page.total_expected is None
    assert connector.completeness.value == "windowed"
    assert not closure_eligible(connector.completeness)
    assert connector.transport is TransportClass.HTML
    assert isinstance(connector, Connector)


async def test_unbranded_company_fails_closed(transport):
    connector, tenant, client = transport(_board([], page1="listing_wrong_company.html"))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_validated_empty_board(transport):
    connector, tenant, client = transport(_board([], page1="listing_empty.html"))
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last


async def test_gzip_listing_round_trips(transport):
    connector, tenant, client = transport(_board([], gzip_body=True))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 3


async def test_detail_prose_never_promoted(transport):
    connector, tenant, client = transport(_board([]))
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
    assert detail.title == "Institutional Partnerships Manager"
    assert "institutional partnerships" in detail.description_html
    assert detail.company_raw == "Example Kitchen LTD"
    # Salary/location/type exist only as prose: never structured.
    assert detail.salary_raw is None
    assert detail.location_raw is None
    assert detail.employment_type_raw is None
    assert detail.remote_raw is None
