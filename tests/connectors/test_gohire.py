"""Sanitized spec-shape derivatives and MockTransport only."""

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
from jobindex.connectors.gohire import (
    DEP_C_16,
    GoHireConnector,
    GoHirePosting,
    discover_board,
)
from jobindex.db.enums import TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "gohire"
HOST = "careers.gohire.io"


@pytest.mark.parametrize(
    "url",
    [f"https://{HOST}/", f"https://{HOST}/software-engineer-1001/"],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == HOST
    assert tenant.entry_url == f"https://{HOST}/"


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/",
        "https://192.168.0.1/",
        f"https://{HOST}/sitemap.txt",
        f"https://{HOST}/software-engineer/",
        f"https://{HOST}/jobs/1001",
        f"https://user@{HOST}/",
        f"https://{HOST}:443/",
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
                "gohire",
                tenant,
                "source-gohire",
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
                retry_base_wait=0,
                retry_max_wait=1,
                retry_jitter=0,
            )
        )
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            headers={"Authorization": "Bearer fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return GoHireConnector(context), tenant, client

    return setup


def _board(calls, *, sitemap="sitemap.txt", listing="listing.html", detail="detail_1001.html"):
    def handle(request):
        calls.append((request.method, str(request.url)))
        path = request.url.path
        if request.url.host == "api.gohire.io":
            assert request.method == "POST"
            assert b"jobId=1001" in request.content
            return httpx.Response(200, content=(FIX / "getjobid_1001.json").read_bytes())
        assert request.method == "GET"
        assert {"authorization", "cookie"}.isdisjoint(request.headers)
        if path == "/sitemap.txt":
            return httpx.Response(200, content=(FIX / sitemap).read_bytes())
        if path == "/":
            return httpx.Response(200, content=(FIX / listing).read_bytes())
        if path == "/software-engineer-1001/":
            return httpx.Response(200, content=(FIX / detail).read_bytes())
        return httpx.Response(404)

    return handle


async def test_sitemap_proof_mapping_and_detail(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.HTML
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.total_expected == 2
        assert [p.external_id for p in page.postings] == ["1001", "1002"]
        first = page.postings[0]
        assert isinstance(first, GoHirePosting)
        assert first.title == "Software Engineer"
        assert first.source_url == f"https://{HOST}/software-engineer-1001/"
        detailed = await connector.fetch_detail(tenant, first)
        assert detailed.company_raw == "GoHire"
        assert detailed.employment_type_raw == "FULL_TIME"
        assert detailed.location_raw == "London, England, GB"
        assert detailed.updated_at_raw == "2027-01-15"  # validThrough
        normalized = normalize_posting(detailed)
        assert normalized.salary_min == 60000 and normalized.salary_max == 80000
    assert ("POST", "https://api.gohire.io/getJobId") not in calls  # JSON-LD primary


async def test_getjobid_fallback_single_attempt(transport):
    calls = []
    connector, tenant, client = transport(_board(calls, detail="detail_no_ld.html"))
    async with client:
        page = await connector.list_page(tenant)
        detailed = await connector.fetch_detail(tenant, page.postings[0])
        assert detailed.raw["jsonld_absent"] is True
        assert detailed.company_raw == "GoHire"
        assert detailed.salary_raw == "£ 60000-80000 Per annum"
        assert detailed.posted_at_raw == "1764547200000"  # epoch ms, never daysAgo
    posts = [c for c in calls if c[0] == "POST"]
    assert posts == [("POST", "https://api.gohire.io/getJobId")]


async def test_empty_board(transport):
    connector, tenant, client = transport(
        _board([], sitemap="sitemap_empty.txt", listing="listing_empty.html")
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.total_expected == 0


async def test_listing_outside_sitemap_is_incomplete(transport):
    connector, tenant, client = transport(_board([], sitemap="sitemap_empty.txt"))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_sitemap_off_host_rejected(transport):
    def handle(request):
        if request.url.path == "/sitemap.txt":
            return httpx.Response(200, content=b"https://evil.example/software-engineer-1001/\n")
        return httpx.Response(200, content=(FIX / "listing.html").read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


def test_dep_c_16_shape():
    assert len(DEP_C_16) == 10
    assert DEP_C_16["description_availability"] == "detail-required"
