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
from jobindex.connectors.firststage import (
    DEP_C_16,
    FirstStageConnector,
    FirstStagePosting,
    discover_board,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "firststage"
HOST = "solveai.firststage.co"


@pytest.mark.parametrize(
    "url",
    [f"https://{HOST}/jobs", f"https://{HOST}/jobs/AbC123xYz/view", f"https://{HOST}/"],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == "solveai"
    assert tenant.entry_url == f"https://{HOST}/jobs"


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/jobs",
        "https://firststage.co/jobs",
        f"https://{HOST}/jobs/AbC123xYz",
        f"https://{HOST}/about",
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
                "firststage",
                tenant,
                "source-firststage",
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
        return FirstStageConnector(context), tenant, client

    return setup


def _board(calls, *, listing="listing.html", page2=None):
    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie"}.isdisjoint(request.headers)
        path, query = request.url.path, request.url.query.decode()
        if path == "/jobs" and query == "page=2" and page2:
            return httpx.Response(200, content=(FIX / page2).read_bytes())
        if path == "/jobs":
            return httpx.Response(200, content=(FIX / listing).read_bytes())
        if path == "/jobs/AbC123xYz/view":
            return httpx.Response(200, content=(FIX / "detail.html").read_bytes())
        return httpx.Response(404)

    return handle


async def test_count_proof_mapping_and_detail(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.HTML
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.total_expected == 2
        assert [p.external_id for p in page.postings] == ["AbC123xYz", "DeF456uVw"]
        first = page.postings[0]
        assert isinstance(first, FirstStagePosting)
        assert first.title == "Product Engineer"
        assert first.description_html == ""
        detailed = await connector.fetch_detail(tenant, first)
        assert detailed.company_raw == "Example AI"
        assert detailed.location_raw == "London, UK"
        assert detailed.salary_raw == "GBP 70000-90000 YEAR"
        assert detailed.employment_type_raw == "Full-time"  # INFERRED chip
        assert detailed.remote_raw == "hybrid"  # INFERRED chip
        assert detailed.raw["chips_inferred"] is True
    assert calls == [f"https://{HOST}/jobs", f"https://{HOST}/jobs/AbC123xYz/view"]


async def test_empty_board_zero_count(transport):
    connector, tenant, client = transport(_board([], listing="listing_empty.html"))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.total_expected == 0


async def test_count_mismatch_after_probe_is_incomplete(transport):
    connector, tenant, client = transport(
        _board([], listing="listing_mismatch.html", page2="listing_empty.html")
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_missing_count_is_not_empty_board(transport):
    def handle(request):
        return httpx.Response(200, content=b"<html><body><p>Welcome</p></body></html>")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_detail_identity_mismatch_rejected(transport):
    def handle(request):
        if request.url.path.endswith("/view"):
            body = (FIX / "detail.html").read_bytes().replace(b"AbC123xYz", b"ZzZ999qQq")
            return httpx.Response(200, content=body)
        return httpx.Response(200, content=(FIX / "listing.html").read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, page.postings[0])


def test_dep_c_16_shape():
    assert len(DEP_C_16) == 10
    assert DEP_C_16["description_availability"] == "detail-required"
