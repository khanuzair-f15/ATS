"""Sanitized fixtures and MockTransport only. No public board calls.

Shapes pinned live 2026-12-09 (tenant cashkaro, 46 postings):
single-page link set with ``data-portal-*`` card attributes,
confirming-fetch identity agreement, JobPosting JSON-LD with
entity-encoded descriptions and a measured city/state swap in
PostalAddress (region=Gurugram city, locality=Haryana state),
unknown tenant = 200 ``invalid-domain-wrapper`` page.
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
from jobindex.connectors.freshteam import (
    FreshteamConnector,
    FreshteamPosting,
    discover_tenant,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "freshteam"
BASE = "https://cashkaro.freshteam.com/jobs"
ID0 = "LhnF7A_KIbGq"


@pytest.mark.parametrize(
    "url",
    [BASE, BASE + "/", BASE + f"/{ID0}/assistant-manager-finance"],
)
def test_discovery(url):
    assert discover_tenant(url).tenant_key == "cashkaro"
    assert discover_tenant(url).entry_url == BASE


@pytest.mark.parametrize(
    "url",
    [
        "https://cashkaro.freshteam.com/",
        "https://CashKaro.freshteam.com/jobs",
        "https://cashkaro.freshteam.com/jobs?x=1",
        "http://cashkaro.freshteam.com/jobs",
        "https://cashkaro.freshteam.com.evil.test/jobs",
        "https://cashkaro.freshteam.com@evil.test/jobs",
        "https://cashkaro.freshteam.com:443/jobs",
        "https://freshteam.com/jobs",
        "https://cashkaro.freshteam.com/jobs/../x",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug="cashkaro"):
        tenant = discover_tenant(f"https://{slug}.freshteam.com/jobs")
        context = ConnectorContext(
            ConnectorConfig(
                "freshteam",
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
        return FreshteamConnector(context), tenant, client

    return setup


def _handler(listing="listing.html", calls=None, confirm_listing=None):
    state = {"listings": 0}

    def handle(request):
        url = str(request.url)
        if calls is not None:
            calls.append(url)
        assert request.method == "GET"
        assert {"authorization", "cookie"}.isdisjoint(request.headers)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=(FIX / "robots.txt").read_bytes())
        if "/jobs/LhnF7A_KIbGq/" in url:
            return httpx.Response(200, content=(FIX / "detail1.html").read_bytes())
        if "/jobs/EKuVL-dyTIJK/" in url:
            return httpx.Response(200, content=(FIX / "detail2.html").read_bytes())
        state["listings"] += 1
        name = listing
        if confirm_listing and state["listings"] > 1:
            name = confirm_listing
        return httpx.Response(200, content=(FIX / name).read_bytes())

    return handle


async def test_listing_windowed_confirming_fetch(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls=calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.HTML
        # PARTIAL: absence from this listing must never close jobs.
        assert not closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected is None and page.http_status == 200
        assert len(page.postings) == 3
        first = page.postings[0]
        assert isinstance(first, FreshteamPosting)
        assert first.external_id == ID0
        assert first.location_raw == "Gurugram, India"
        assert first.remote_raw == "onsite"
        assert first.description_html == ""
        # Robots first, then exactly two listing fetches.
        assert calls[0].endswith("/robots.txt")
        assert sum(c.endswith("/jobs") for c in calls) == 2


async def test_confirming_fetch_disagreement_fails_closed(transport):
    connector, tenant, client = transport(
        _handler(confirm_listing="listing_empty.html")
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="confirming enumeration"):
            await connector.list_page(tenant)


async def test_unknown_tenant_is_invalid_never_empty(transport):
    connector, tenant, client = transport(
        _handler(listing="listing_unknown.html"), slug="zzz-no-such-tenant-9x7q"
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="invalid tenant"):
            await connector.list_page(tenant)


async def test_legit_empty_board(transport):
    connector, tenant, client = transport(_handler(listing="listing_empty.html"))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.total_expected is None and page.is_last


async def test_detail_jsonld_mapping_and_swap_guard(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
        assert detail.title == "Assistant Manager - Finance"
        assert detail.company_raw == "Pouring Pounds India Pvt. Ltd."
        assert detail.employment_type_raw == "FULL_TIME"
        assert detail.remote_raw == "onsite"
        assert detail.posted_at_raw == "2025-12-10 16:56:57 UTC"
        # Listing location wins; JSON-LD address swaps city/state and
        # stays verbatim in raw (measured 2026-12-09).
        assert detail.location_raw == "Gurugram, India"
        parts = detail.raw["jsonld_location_parts"]
        assert parts["region"] == "Gurugram" and parts["locality"] == "Haryana"
        assert detail.description_html.startswith("<div>")


async def test_detail_identity_mismatch_fails(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        await connector.list_page(tenant)
        # Detail2's JSON-LD names a different job id than posting 1.
        mismatched = FreshteamPosting(
            external_id=ID0,
            title="x",
            source_url="https://cashkaro.freshteam.com/jobs/EKuVL-dyTIJK/hr-operations-intern",
            apply_urls=("https://cashkaro.freshteam.com/jobs/EKuVL-dyTIJK/hr-operations-intern",),
            tenant_key="cashkaro",
            source_id="source-cashkaro",
        )
        with pytest.raises(ConnectorParseError, match="identity mismatch"):
            await connector.fetch_detail(tenant, mismatched)


async def test_robots_disallowed_route_fails_closed(transport):
    def handle(request):
        return httpx.Response(200, text="User-agent: *\nDisallow: /\n")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="robots-disallowed"):
            await connector.list_page(tenant)


async def test_listing_title_is_slug_form_until_detail_enrichment(transport):
    # ERR-D-2026-117: listing titles are slug-form attributes and
    # must never be presented as display titles; the JSON-LD title
    # replaces them at detail time.
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
        first = page.postings[0]
        assert first.title == "assistantmanager-finance"
        assert first.raw["listing_attrs"]["data-portal-title"] == first.title
        detail = await connector.fetch_detail(tenant, first)
        assert detail.title == "Assistant Manager - Finance"
        assert detail.title != first.title
