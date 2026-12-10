"""Live-shape-derived fixtures and MockTransport only. No public site calls."""

import gzip
import json
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, Tenant, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.paylocity import PaylocityConnector, PaylocityPosting, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "paylocity"
GUID = "270fd127-d1bd-4498-80ec-17aa995003e7"
BOARD_URL = f"https://recruiting.paylocity.com/recruiting/jobs/All/{GUID}"


@pytest.mark.parametrize(
    "url",
    [BOARD_URL, BOARD_URL + "/", BOARD_URL + "/Fixture-Co"],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == GUID
    assert tenant.entry_url == BOARD_URL


@pytest.mark.parametrize(
    "url",
    [
        "https://recruiting.paylocity.com/recruiting/jobs/All/not-a-guid",
        "https://recruiting.paylocity.com/recruiting/jobs/All",
        "http://recruiting.paylocity.com/recruiting/jobs/All/" + GUID,
        "https://recruiting.paylocity.com.evil.test/recruiting/jobs/All/" + GUID,
        BOARD_URL + "?x=1",
        BOARD_URL + "#frag",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, guid=GUID):
        base = discover_board(f"https://recruiting.paylocity.com/recruiting/jobs/All/{guid}")
        tenant = Tenant(base.tenant_key, base.entry_url)
        context = ConnectorContext(
            ConnectorConfig(
                "paylocity",
                tenant,
                "source-paylocity",
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=20),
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
        return PaylocityConnector(context), tenant, client

    return setup


def _board_handler(body: bytes, calls=None, status=200):
    def handle(request):
        if calls is not None:
            calls.append((request.method, str(request.url)))
        if "/Details/" in str(request.url):
            return httpx.Response(200, content=(FIX / "detail.html").read_bytes())
        return httpx.Response(status, content=body)

    return handle


async def test_listing_maps_jobs_and_proves_full(transport):
    connector, tenant, client = transport(_board_handler((FIX / "board.html").read_bytes()))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 2
    assert page.is_last and page.total_expected == 2
    first = page.postings[0]
    assert first.external_id == "4712774"
    assert first.title == "Service Technician"
    assert first.location_raw == "Pewaukee, WI, USA"
    assert first.remote_raw == "onsite"
    assert first.source_url.endswith("/Recruiting/Jobs/Details/4712774")
    assert connector.completeness.value == "full"
    assert closure_eligible(connector.completeness)
    assert connector.transport is TransportClass.BOARD_API
    assert isinstance(connector, Connector)


async def test_empty_board_is_valid_empty(transport):
    connector, tenant, client = transport(
        _board_handler((FIX / "board-empty.html").read_bytes())
    )
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected == 0


async def test_wrong_guid_404_is_invalid_tenant_never_empty(transport):
    connector, tenant, client = transport(
        _board_handler(b"not found", status=404),
        guid="00000000-0000-4000-8000-000000000000",
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_missing_pagedata_fails_closed(transport):
    connector, tenant, client = transport(_board_handler(b"<html><body>shell</body></html>"))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_facet_mismatch_fails_closed(transport):
    board = {
        "Jobs": [{"JobId": 1, "JobTitle": "A", "IsInternal": False}],
        "Departments": [{"Name": "X", "Count": 5}],
    }
    body = f"<html><body><script>window.pageData = {json.dumps(board)};</script></body></html>"
    connector, tenant, client = transport(_board_handler(body.encode()))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_internal_jobs_filtered(transport):
    board = {
        "Jobs": [
            {"JobId": 1, "JobTitle": "Public", "IsInternal": False},
            {"JobId": 2, "JobTitle": "Internal", "IsInternal": True},
        ],
        "Departments": [{"Name": "X", "Count": 1}],
    }
    body = f"<html><body><script>window.pageData = {json.dumps(board)};</script></body></html>"
    connector, tenant, client = transport(_board_handler(body.encode()))
    async with client:
        page = await connector.list_page(tenant)
    assert [p.external_id for p in page.postings] == ["1"]


async def test_gzip_board_round_trips(transport):
    body = gzip.compress((FIX / "board.html").read_bytes())

    def handle(request):
        return httpx.Response(
            200, content=body, headers={"Content-Encoding": "gzip"}
        )

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 2


async def test_detail_fills_description_and_salary(transport):
    connector, tenant, client = transport(_board_handler((FIX / "board.html").read_bytes()))
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
    assert "Fixture description" in detail.description_html
    assert detail.salary_raw == "USD 68800-86000 / YEAR"
    assert detail.employment_type_raw == "FULL_TIME"


async def test_detail_rejects_foreign_posting(transport):
    connector, tenant, client = transport(_board_handler((FIX / "board.html").read_bytes()))
    foreign = PaylocityPosting(
        external_id="4712774",
        title="X",
        source_url="https://recruiting.paylocity.com/Recruiting/Jobs/Details/4712774",
        apply_urls=(),
        tenant_key=GUID,
        source_id="other-source",
    )
    async with client:
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)
