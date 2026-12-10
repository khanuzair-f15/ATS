"""Niceboard tests: both sitemap variants, eligibility, JSON-LD detail.

Covers W2-M1 (contract pins), W2-M3 (enumeration proof), W2-M5
(T1-T3 incl. siliconflorist valid-empty and /clk/ exclusion).
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Completeness, Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.feeds import FeedDisabledError, InvalidTenantError
from jobindex.connectors.niceboard import DEP_C_16, NiceboardConnector, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "niceboard"
AVA = "avajobboard.niceboard.co"
DETAIL = f"https://{AVA}/job/2587065-analyst-north-american-distribution-research-sony-pictures"


def _fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


def _handler(calls: list | None = None, *, variant: str = "b", drift: bool = False):
    state = {"jobs_calls": 0}

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if calls is not None:
            calls.append((request.method, url))
        if variant == "b":
            if url == f"https://{AVA}/sitemap.xml":
                return httpx.Response(200, content=_fixture("index_b.xml"))
            if url == f"https://{AVA}/sitemap-jobs.xml":
                state["jobs_calls"] += 1
                if drift and state["jobs_calls"] > 1:
                    return httpx.Response(200, content=_fixture("jobs_b_drift.xml"))
                return httpx.Response(200, content=_fixture("jobs_b.xml"))
            if url == f"https://{AVA}/jobs.rss":
                return httpx.Response(200, content=_fixture("rss_subset.xml"))
            if url == DETAIL:
                return httpx.Response(200, content=_fixture("detail.html"))
            if url == f"https://{AVA}/":
                return httpx.Response(200, text="<html>board</html>")
        if variant == "a":
            if url == "https://rangeboard.example.com/sitemap.xml":
                return httpx.Response(200, content=_fixture("index_a.xml"))
            if "job_sitemap_details.xml?start_id=0" in url:
                return httpx.Response(200, content=_fixture("jobs_range_0.xml"))
            if "job_sitemap_details.xml" in url:
                return httpx.Response(200, content=_fixture("jobs_range_empty.xml"))
            if url == "https://rangeboard.example.com/jobs.rss":
                return httpx.Response(404, text="no rss")
        if variant == "empty":
            if url == "https://jobs.siliconflorist.com/sitemap.xml":
                return httpx.Response(200, content=_fixture("index_empty.xml"))
            if url == "https://jobs.siliconflorist.com/jobs.rss":
                return httpx.Response(200, content=_fixture("rss_empty.xml"))
        if variant == "foreign":
            if url == "https://foreign.example.com/sitemap.xml":
                return httpx.Response(
                    200,
                    content=b'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://foreign.example.com/sitemap-pages.xml</loc></sitemap></sitemapindex>',
                )
        if variant == "disabled":
            if url == f"https://{AVA}/sitemap.xml":
                return httpx.Response(404, text="no sitemap")
            if url == f"https://{AVA}/":
                return httpx.Response(200, text="<html>board</html>")
        return httpx.Response(404, text="unknown")

    return handle


async def _public_ips() -> list[str]:
    return ["93.184.216.34"]


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, host: str = AVA):
        tenant = discover_board(f"https://{host}/")
        context = ConnectorConfig(
            "niceboard",
            tenant,
            "source-" + host,
            max_attempts=2,
            rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=20),
            retry_base_wait=0,
            retry_max_wait=1,
            retry_jitter=0,
        )
        ctx = ConnectorContext(context)
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=False
        )
        monkeypatch.setattr(ctx, "_client", client)
        monkeypatch.setattr(
            "jobindex.connectors.context.resolve_public_ips",
            lambda host_, port: _public_ips(),
        )
        return NiceboardConnector(ctx), tenant, client

    return setup


def test_discovery_and_contract():
    tenant = discover_board(DETAIL)
    assert tenant.tenant_key == AVA
    with pytest.raises(ValueError):
        discover_board("http://avajobboard.niceboard.co/")
    assert len(DEP_C_16) == 10


async def test_variant_b_full_proof(transport):
    connector, tenant, client = transport(_handler())
    assert isinstance(connector, Connector)
    assert connector.transport is TransportClass.BOARD_API
    assert connector.completeness is Completeness.FULL
    assert closure_eligible(connector.completeness)
    async with client:
        page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 3
    assert {p.external_id for p in page.postings} == {"2587065", "2587066", "2587067"}


async def test_variant_a_range_walk(transport):
    calls: list = []
    connector, tenant, client = transport(
        _handler(calls, variant="a"), host="rangeboard.example.com"
    )
    async with client:
        page = await connector.list_page(tenant)
    assert page.total_expected == 2
    range_calls = [u for _, u in calls if "job_sitemap_details" in u]
    # Range walk: page 0 (2 entries) then empty page terminates; the
    # stable-set re-fetch repeats the walk once.
    assert len(range_calls) == 4


async def test_valid_empty_board(transport):
    connector, tenant, client = transport(
        _handler(variant="empty"), host="jobs.siliconflorist.com"
    )
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected == 0


async def test_foreign_host_invalid_tenant(transport):
    connector, tenant, client = transport(
        _handler(variant="foreign"), host="foreign.example.com"
    )
    async with client:
        with pytest.raises(InvalidTenantError):
            await connector.list_page(tenant)


async def test_sitemap_disabled_board_alive(transport):
    connector, tenant, client = transport(_handler(variant="disabled"))
    async with client:
        with pytest.raises(FeedDisabledError):
            await connector.list_page(tenant)


async def test_unstable_set_fails_closed(transport):
    connector, tenant, client = transport(_handler(drift=True))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_detail_jsonld_and_apply(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
        posting = next(p for p in page.postings if p.external_id == "2587065")
        detailed = await connector.fetch_detail(tenant, posting)
    assert detailed.title == "Analyst, North American Distribution Research"
    assert detailed.company_raw == "Sony Pictures"
    assert detailed.location_raw == "Culver City, CA, US"
    assert detailed.salary_raw == "USD 70000 - 90000 year"
    assert detailed.employment_type_raw == "FULL_TIME"
    assert detailed.apply_urls == ("https://careers.example.com/apply/2587065",)
    assert detailed.description_html.strip()


async def test_detail_clk_never_emitted(transport):
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == f"https://{AVA}/sitemap.xml":
            return httpx.Response(200, content=_fixture("index_b.xml"))
        if url == f"https://{AVA}/sitemap-jobs.xml":
            return httpx.Response(200, content=_fixture("jobs_b.xml"))
        if url == f"https://{AVA}/jobs.rss":
            return httpx.Response(404, text="no")
        if url == DETAIL:
            return httpx.Response(200, content=_fixture("detail_clk.html"))
        return httpx.Response(404, text="unknown")

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        posting = next(p for p in page.postings if p.external_id == "2587065")
        detailed = await connector.fetch_detail(tenant, posting)
    assert detailed.apply_urls == (DETAIL,)
    assert "/clk/" not in detailed.apply_urls[0]


async def test_detail_identifier_mismatch(transport):
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == f"https://{AVA}/sitemap.xml":
            return httpx.Response(200, content=_fixture("index_b.xml"))
        if url == f"https://{AVA}/sitemap-jobs.xml":
            return httpx.Response(200, content=_fixture("jobs_b.xml"))
        if url == f"https://{AVA}/jobs.rss":
            return httpx.Response(404, text="no")
        if url == DETAIL:
            return httpx.Response(200, content=_fixture("detail_mismatch.html"))
        return httpx.Response(404, text="unknown")

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        posting = next(p for p in page.postings if p.external_id == "2587065")
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, posting)


async def test_phantom_sitemap_entry_detail_404_fails_closed(transport):
    # ERR-D-2026-063: a phantom sitemap entry (dead job) enumerates
    # unenriched and its detail 404 fails enrichment permanently —
    # no posting is fabricated from the dead entry.
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == DETAIL:
            return httpx.Response(404, text="gone")
        return _handler()(request)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        phantom = next(p for p in page.postings if p.source_url == DETAIL)
        assert phantom.description_html == ""
        with pytest.raises(httpx.HTTPStatusError) as excinfo:
            await connector.fetch_detail(tenant, phantom)
        assert excinfo.value.response.status_code == 404
