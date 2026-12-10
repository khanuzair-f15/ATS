"""WeRecruit tests: sitemap proof, convergence windows, title taxonomy.

Covers W2-M1 (contract pins), W2-M3 (enumeration proof), W2-M5
(T1-T3), U-D12 (incomplete windows close nothing).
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
from jobindex.connectors.werecruit import (
    DEP_C_16,
    WeRecruitConnector,
    contract_class,
    discover_board,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "werecruit"
SITEMAP = "https://careers.werecruit.io/sitemap.xml"
DETAIL = "https://careers.werecruit.io/fr/groupe-lavance/offres/monteur-itinerant-f96e3b"


def _fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


def _handler(calls: list | None = None, *, sitemap: str = "sitemap.xml", drift: bool = False):
    state = {"sitemap_calls": 0}

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if calls is not None:
            calls.append((request.method, url))
        if url == SITEMAP:
            state["sitemap_calls"] += 1
            if drift and state["sitemap_calls"] > 1:
                return httpx.Response(200, content=_fixture("sitemap_drift.xml"))
            return httpx.Response(200, content=_fixture(sitemap))
        if url == "https://careers.werecruit.io/sitemap-1.xml":
            return httpx.Response(200, content=_fixture("sitemap.xml"))
        if url == DETAIL:
            return httpx.Response(200, content=_fixture("detail.html"))
        return httpx.Response(404, text="unknown")

    return handle


async def _public_ips() -> list[str]:
    return ["93.184.216.34"]


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, board: str = "groupe-lavance"):
        tenant = discover_board(f"https://careers.werecruit.io/fr/{board}")
        context = ConnectorContext(
            ConnectorConfig(
                "werecruit",
                tenant,
                "source-" + board,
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
        monkeypatch.setattr(context, "_client", client)
        monkeypatch.setattr(
            "jobindex.connectors.context.resolve_public_ips",
            lambda host_, port: _public_ips(),
        )
        return WeRecruitConnector(context), tenant, client

    return setup


def test_discovery_and_contract():
    tenant = discover_board(DETAIL)
    assert tenant.tenant_key == "groupe-lavance"
    assert tenant.entry_url == "https://careers.werecruit.io/fr/groupe-lavance"
    with pytest.raises(ValueError):
        discover_board("https://example.com/fr/groupe-lavance")
    assert set(DEP_C_16) == {
        "description_availability", "description_format", "detail_fetch_route",
        "detail_budget_class", "rate_domain", "extraction_state_mapping",
        "description_languages", "description_stability", "permission_basis",
        "coverage_claim_basis",
    }


def test_contract_taxonomy():
    assert contract_class("CDI") == "full_time"
    assert contract_class("CDD") == "contract"
    assert contract_class("Stage") == "internship"
    assert contract_class("Alternance") == "apprenticeship"
    assert contract_class("Temps partiel") == "part_time"
    assert contract_class("Exotique") is None


async def test_listing_full_proof(transport):
    connector, tenant, client = transport(_handler())
    assert isinstance(connector, Connector)
    assert connector.transport is TransportClass.BOARD_API
    assert connector.completeness is Completeness.FULL
    assert closure_eligible(connector.completeness)
    async with client:
        page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 3
    assert {p.external_id for p in page.postings} == {"f96e3b", "6b75ad", "f13697"}
    first = next(p for p in page.postings if p.external_id == "f96e3b")
    assert first.description_html == ""  # detail-required
    assert first.raw["title_provisional"] is True
    assert first.updated_at_raw == "2026-11-02T03:55+00:00"
    assert first.posted_at_raw is None  # lastmod is never a publish date


async def test_sitemap_index_variant(transport):
    connector, tenant, client = transport(_handler(sitemap="sitemap_index.xml"))
    async with client:
        page = await connector.list_page(tenant)
    assert page.total_expected == 3


async def test_valid_empty_board(transport):
    connector, tenant, client = transport(_handler(sitemap="sitemap_empty_board.xml"))
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected == 0


async def test_invalid_tenant_absent_from_sitemap(transport):
    connector, tenant, client = transport(_handler(), board="no-such-board")
    async with client:
        with pytest.raises(InvalidTenantError):
            await connector.list_page(tenant)


async def test_unstable_sitemap_fails_closed(transport):
    connector, tenant, client = transport(_handler(drift=True))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_detail_installs_authoritative_fields(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
        posting = next(p for p in page.postings if p.external_id == "f96e3b")
        detailed = await connector.fetch_detail(tenant, posting)
    assert detailed.title == "Monteur itinérant F/H"
    assert detailed.company_raw == "Groupe Lavance"
    assert detailed.location_raw == "Bussy-Saint-Georges"
    assert detailed.employment_type_raw == "CDI"
    assert detailed.raw["contract_class"] == "full_time"
    assert detailed.raw["title_provisional"] is False
    assert detailed.description_html.strip()


async def test_detail_title_drift_fails_closed(transport):
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == SITEMAP:
            return httpx.Response(200, content=_fixture("sitemap.xml"))
        return httpx.Response(
            200, text="<html><head><title>Just a title</title></head><body></body></html>"
        )

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        posting = page.postings[0]
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, posting)


async def test_incomplete_window_closes_nothing(transport, monkeypatch):
    """U-D12: a non-terminal page carries no total and no closures."""
    import jobindex.connectors.sitemap_engine as engine

    monkeypatch.setattr(engine, "PAGE_SIZE", 2)
    connector, tenant, client = transport(_handler())
    async with client:
        page1 = await connector.list_page(tenant)
        assert not page1.is_last
        assert page1.total_expected is None  # incomplete window: closes nothing
        assert len(page1.postings) == 2
        page2 = await connector.list_page(tenant, cursor=page1.next_cursor)
        assert page2.is_last and page2.total_expected == 3
        assert len(page2.postings) == 1
