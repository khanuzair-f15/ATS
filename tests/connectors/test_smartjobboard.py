"""SmartJobBoard tests: sitemap proof, RSS reconciliation, JSON-LD detail.

Covers W2-M1 (contract pins), W2-M3 (FULL-conditional proof,
RSS-only never FULL), W2-M5 (T1-T3 incl. RSS-cap guard).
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
from jobindex.connectors.feeds import InvalidTenantError
from jobindex.connectors.smartjobboard import (
    DEP_C_16,
    SmartJobBoardConnector,
    discover_board,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "smartjobboard"
HOST = "jobs.rentalhousingjournal.com"
DETAIL = f"https://{HOST}/job/12929/floating-community-manager-multifamily/"


def _fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


def _handler(
    calls: list | None = None,
    *,
    sitemap: str = "sitemap.xml",
    rss: str | None = "rss.xml",
    detail: str = "detail.html",
    drift: bool = False,
):
    state = {"sitemap_calls": 0}

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if calls is not None:
            calls.append((request.method, url))
        if url == f"https://{HOST}/sitemap.xml":
            state["sitemap_calls"] += 1
            if drift and state["sitemap_calls"] > 1:
                return httpx.Response(200, content=_fixture("sitemap_empty.xml"))
            return httpx.Response(200, content=_fixture(sitemap))
        if url == f"https://{HOST}/rss/":
            if rss is None:
                return httpx.Response(500, text="rss down")
            return httpx.Response(200, content=_fixture(rss))
        if url == DETAIL:
            return httpx.Response(200, content=_fixture(detail))
        if url == f"https://{HOST}/":
            return httpx.Response(200, text="<html>board</html>")
        return httpx.Response(404, text="unknown")

    return handle


async def _public_ips() -> list[str]:
    return ["93.184.216.34"]


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, host: str = HOST):
        tenant = discover_board(f"https://{host}/")
        ctx = ConnectorContext(
            ConnectorConfig(
                "smartjobboard",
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
            transport=httpx.MockTransport(handler), follow_redirects=False
        )
        monkeypatch.setattr(ctx, "_client", client)
        monkeypatch.setattr(
            "jobindex.connectors.context.resolve_public_ips",
            lambda host_, port: _public_ips(),
        )
        return SmartJobBoardConnector(ctx), tenant, client

    return setup


def test_discovery_and_contract():
    tenant = discover_board(DETAIL)
    assert tenant.tenant_key == HOST
    with pytest.raises(ValueError):
        discover_board("https://jobs.rentalhousingjournal.com:8443/")
    assert len(DEP_C_16) == 10


async def test_full_proof_with_rss_subset(transport):
    connector, tenant, client = transport(_handler())
    assert isinstance(connector, Connector)
    assert connector.transport is TransportClass.BOARD_API
    assert connector.completeness is Completeness.FULL
    assert closure_eligible(connector.completeness)
    async with client:
        page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 3
    assert {p.external_id for p in page.postings} == {"12929", "12930", "12931"}


async def test_rss_lag_ids_included_and_flagged(transport):
    connector, tenant, client = transport(_handler(rss="rss_lag.xml"))
    async with client:
        page = await connector.list_page(tenant)
    assert page.total_expected == 4
    lag = next(p for p in page.postings if p.external_id == "12999")
    assert lag.raw["sitemap_lag"] is True
    normal = next(p for p in page.postings if p.external_id == "12929")
    assert normal.raw["sitemap_lag"] is False


async def test_rss_failure_downgrades_to_windowed(transport):
    connector, tenant, client = transport(_handler(rss=None))
    async with client:
        page = await connector.list_page(tenant)
    # Postings still flow, but no FULL total: closures not authorized.
    assert page.is_last and page.total_expected is None
    assert len(page.postings) == 3


async def test_valid_empty_board(transport):
    connector, tenant, client = transport(
        _handler(sitemap="sitemap_empty.xml", rss="rss_empty.xml")
    )
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.total_expected == 0


async def test_foreign_host_invalid_tenant(transport):
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/sitemap.xml"):
            return httpx.Response(
                200,
                content=b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://foreign.example.com/about/</loc></url></urlset>',
            )
        if url.endswith("/rss/"):
            return httpx.Response(
                200,
                content=(
                    b'<?xml version="1.0"?><rss version="2.0"><channel>'
                    b"<generator>WordPress</generator></channel></rss>"
                ),
            )
        return httpx.Response(404, text="unknown")

    connector, tenant, client = transport(handle, host="foreign.example.com")
    async with client:
        with pytest.raises(InvalidTenantError):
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
        posting = next(p for p in page.postings if p.external_id == "12929")
        detailed = await connector.fetch_detail(tenant, posting)
    assert detailed.title == "Floating Community Manager"
    assert detailed.company_raw == "The Neiders Company"
    assert detailed.salary_raw == "USD 60000 - 75000 year"
    assert detailed.posted_at_raw == "2026-12-04T12:47:41-05:00"
    assert detailed.apply_urls == ("https://apply.example.com/job/12929",)
    assert detailed.description_html.strip()


async def test_detail_direct_apply_false_keeps_job_url(transport):
    connector, tenant, client = transport(_handler(detail="detail_direct.html"))
    async with client:
        page = await connector.list_page(tenant)
        posting = next(p for p in page.postings if p.external_id == "12929")
        detailed = await connector.fetch_detail(tenant, posting)
    assert detailed.apply_urls == (DETAIL,)
    assert "/application-redirect/" not in detailed.apply_urls[0]
