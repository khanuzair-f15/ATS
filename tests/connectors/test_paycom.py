"""Sanitized live-capture derivatives and MockTransport only. No public board calls."""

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
from jobindex.connectors.paycom import PaycomConnector, PaycomPosting, discover_tenant
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "paycom"
CK = "A788E9149584A29CC3C9063638C19D47"
PORTAL = f"https://www.paycomonline.net/v4/ats/web.php/portal/{CK}"


@pytest.mark.parametrize(
    "url",
    [PORTAL + "/jobs/628056", PORTAL + "/jobs/628056/", PORTAL],
)
def test_discovery(url):
    tenant = discover_tenant(url)
    assert tenant.tenant_key == CK
    assert tenant.entry_url == PORTAL + "/jobs"


@pytest.mark.parametrize(
    "url",
    [
        f"http://www.paycomonline.net/v4/ats/web.php/portal/{CK}/jobs/628056",
        f"https://www.paycomonline.net/v4/ats/web.php/jobs?clientkey={CK}",
        "https://www.paycomonline.net/v4/ats/web.php/portal/shortkey/jobs/628056",
        f"https://www.paycomonline.net/v4/ats/web.php/portal/{CK}/jobs/abc",
        f"https://user@www.paycomonline.net/v4/ats/web.php/portal/{CK}/jobs/628056",
        f"https://other.example.com/v4/ats/web.php/portal/{CK}/jobs/628056",
    ],
)
def test_reject_unsafe_or_unknown_portal(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler):
        tenant = discover_tenant(PORTAL + "/jobs/628056")
        context = ConnectorContext(
            ConnectorConfig(
                "paycom",
                tenant,
                "source-paycom",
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
        return PaycomConnector(context), tenant, client

    return setup


def _handler(calls, *, sitemap_status=200, sitemap="sitemap.xml", detail="detail_envelope.json"):
    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        if path == "/v4/ats/sitemap.php":
            if sitemap_status != 200:
                return httpx.Response(sitemap_status, content=b"")
            return httpx.Response(200, content=(FIX / sitemap).read_bytes())
        if path == f"/v4/ats/web.php/portal/{CK}/jobs/628056":
            return httpx.Response(200, content=(FIX / detail).read_bytes())
        if path == f"/v4/ats/web.php/portal/{CK}/jobs/628057":
            name = "detail2_envelope.json" if detail.endswith(".json") else "detail2.html"
            return httpx.Response(200, content=(FIX / name).read_bytes())
        return httpx.Response(404)

    return handle


async def test_sitemap_walk_full_proof(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 2 and len(page.postings) == 2
    assert closure_eligible(connector.completeness)
    first = page.postings[0]
    assert isinstance(first, PaycomPosting)
    assert first.title == "PRN Dialysis RN"
    assert first.company_raw == "Concerto Renal Services"
    assert first.employment_type_raw is None  # OTHER stays in raw only
    assert first.raw["employmentType"] == "OTHER"
    assert first.posted_at_raw == "2026-08-19"
    assert first.salary_raw is None


async def test_sitemap_404_is_incomplete_never_empty(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, sitemap_status=404))
    async with client:
        with pytest.raises(ConnectorParseError, match="enumeration unproven"):
            await connector.list_page(tenant)


async def test_wrong_clientkey_marker_is_invalid_tenant(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, detail="board_not_exist.html"))
    async with client:
        with pytest.raises(ConnectorParseError, match="invalid tenant"):
            await connector.list_page(tenant)


async def test_detail_without_jsonld_fails_closed(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, detail="detail_no_ld.html"))
    async with client:
        with pytest.raises(ConnectorParseError, match="no JobPosting JSON-LD"):
            await connector.list_page(tenant)


async def test_sitemap_other_tenant_url_rejected(transport):
    bad = (FIX / "sitemap.xml").read_text().replace(CK, "B" * 32, 1)

    def handle(request):
        if request.url.path == "/v4/ats/sitemap.php":
            return httpx.Response(200, content=bad.encode())
        return httpx.Response(404)

    connector2, tenant2, client2 = transport(handle)
    async with client2:
        with pytest.raises(ConnectorParseError, match="leaves the tenant"):
            await connector2.list_page(tenant2)


async def test_gzip_detail_round_trips(transport):
    calls = []
    base = _handler(calls)

    def handle(request):
        response = base(request)
        if "/jobs/" in request.url.path:
            return httpx.Response(
                200,
                content=gzip.compress(response.content),
                headers={"Content-Encoding": "gzip", "Content-Type": "text/html"},
            )
        return response

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 2


async def test_fetch_detail_identity(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        page = await connector.list_page(tenant)
        fresh = await connector.fetch_detail(tenant, page.postings[0])
    assert fresh.external_id == "628056" and fresh.description_html


async def test_html_jsonld_fallback(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, detail="detail.html"))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 2


def test_connector_contract():
    assert PaycomConnector.platform_key == "paycom"
    assert PaycomConnector.transport is TransportClass.HTML
