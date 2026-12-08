"""Sanitized live-capture fixtures and MockTransport only. No public board calls."""

import json
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.bamboohr import BambooHRConnector, BambooHRPosting, discover_tenant
from jobindex.connectors.base import Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
    classify_error,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "bamboohr"
BASE = "https://flyio.bamboohr.com/careers"


@pytest.mark.parametrize(
    "url",
    [BASE, BASE + "/", BASE + "/35", "https://acme-co.bamboohr.com/careers"],
)
def test_discovery(url):
    assert discover_tenant(url).tenant_key in {"flyio", "acme-co"}
    assert discover_tenant(BASE + "/35") == discover_tenant(BASE)


@pytest.mark.parametrize(
    "url",
    [
        "https://flyio.bamboohr.com/",
        "https://flyio.bamboohr.com/careers/list",
        "https://flyio.bamboohr.com/careers/abc",
        "https://Flyio.bamboohr.com/careers",
        "https://-bad.bamboohr.com/careers",
        "https://flyio.bamboohr.com/careers?x=1",
        "https://flyio.bamboohr.com/careers#x",
        "http://flyio.bamboohr.com/careers",
        "https://flyio.bamboohr.com.evil.test/careers",
        "https://flyio.bamboohr.com@evil.test/careers",
        "https://flyio.bamboohr.com:443/careers",
        "https://www.bamboohr.com/careers",
        "https://api.bamboohr.com/careers",
        "https://flyio.bamboohr.com/careers/../x",
        "https://flyio.bamboohr.com/careers/a%2Fb",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug="flyio"):
        tenant = discover_tenant(f"https://{slug}.bamboohr.com/careers")
        context = ConnectorContext(
            ConnectorConfig(
                "bamboohr",
                tenant,
                "source-" + slug,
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
            headers={"Authorization": "Bearer fixture", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return BambooHRConnector(context), tenant, client

    return setup


async def test_listing_mapping_and_oracle(transport):
    calls = []
    listing = json.loads((FIX / "listing.json").read_text())

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert closure_eligible(connector.completeness)
        assert page.total_expected == 9 and page.http_status == 200
        assert len(page.postings) == 9
        post = page.postings[0]
        assert isinstance(post, BambooHRPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "bamboohr",
            "flyio",
            "source-flyio",
        )
        assert post.external_id == "35"
        assert post.title == "Infrastructure Ops Engineer"
        assert post.source_url == "https://flyio.bamboohr.com/careers/35"
        assert post.apply_urls == ("https://flyio.bamboohr.com/careers/35",)
        # List carries no description, date, salary or company; sparse
        # location and a null remote flag stay honestly empty.
        assert post.description_html == ""
        assert post.location_raw is None
        assert post.remote_raw is None
        assert post.posted_at_raw is None and post.salary_raw is None
        assert post.company_raw is None and post.employment_type_raw is None
        assert post.raw == listing["result"][0]
    assert calls == ["https://flyio.bamboohr.com/careers/list"]


async def test_detail_fills_description_and_share_url(transport):
    listing = json.loads((FIX / "listing.json").read_text())
    detail = json.loads((FIX / "detail.json").read_text())
    calls = []

    def handle(request):
        calls.append(str(request.url))
        if request.url.path.endswith("/detail"):
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.description_html == detail["result"]["jobOpening"]["description"]
        assert detailed.source_url == "https://flyio.bamboohr.com/careers/35"
        assert detailed.apply_urls == ("https://flyio.bamboohr.com/careers/35",)
        assert detailed.posted_at_raw is None
        assert detailed.raw["detail"] == detail["result"]["jobOpening"]
    assert calls == [
        "https://flyio.bamboohr.com/careers/list",
        "https://flyio.bamboohr.com/careers/35/detail",
    ]


async def test_detail_dated_remote_and_location(transport):
    detail = json.loads((FIX / "detail_dated.json").read_text())
    listing = json.loads((FIX / "listing.json").read_text())

    def handle(request):
        if request.url.path.endswith("/detail"):
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.posted_at_raw == "2026-11-20"
        assert detailed.remote_raw == "remote"
        assert detailed.location_raw == "San Francisco, California, United States"


async def test_detail_share_url_fallback_when_absent(transport):
    detail = json.loads((FIX / "detail.json").read_text())
    del detail["result"]["jobOpening"]["jobOpeningShareUrl"]
    listing = json.loads((FIX / "listing.json").read_text())

    def handle(request):
        if request.url.path.endswith("/detail"):
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.source_url == "https://flyio.bamboohr.com/careers/35"


async def test_empty_board_requires_oracle_zero(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes()), "emptyco"
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_redirect_to_marketing_is_invalid_tenant_not_empty(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(
            302, headers={"Location": "https://www.bamboohr.com/"}
        ),
        "nosuchco",
    )
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_tenant_isolation_and_cursor(transport):
    listing = json.loads((FIX / "listing.json").read_text())
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=listing))
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), "otherco"
    )
    async with client, other_client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="1")


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        {"meta": {}, "result": []},
        {"meta": {"totalCount": "9"}, "result": []},
        {"meta": {"totalCount": -1}, "result": []},
        {"meta": {"totalCount": 1}, "result": ["nope"]},
        {"meta": {"totalCount": 1}, "result": [{"jobOpeningName": "No id"}]},
        {"meta": {"totalCount": 1}, "result": [{"id": "35"}]},
        {"meta": {"totalCount": 1}, "result": [{"id": "x1", "jobOpeningName": "X"}]},
        {
            "meta": {"totalCount": 1},
            "result": [{"id": "35", "jobOpeningName": "X", "isRemote": "yes"}],
        },
        {
            "meta": {"totalCount": 1},
            "result": [{"id": "35", "jobOpeningName": "X", "location": "Berlin"}],
        },
        {
            "meta": {"totalCount": 2},
            "result": [
                {"id": "35", "jobOpeningName": "One"},
                {"id": "35", "jobOpeningName": "Two"},
            ],
        },
        {"meta": {"totalCount": 2}, "result": [{"id": "35", "jobOpeningName": "One"}]},
        {"meta": {"totalCount": 0}, "result": [{"id": "35", "jobOpeningName": "One"}]},
    ],
)
async def test_malformed_listing_raises_parse_error(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_count_mismatch_fixture_and_bad_json(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "malformed.json").read_bytes())
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"meta":'))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


@pytest.mark.parametrize(
    "detail",
    [
        {},
        {"result": {}},
        {"result": {"jobOpening": {"jobOpeningName": "X"}}},
        {"result": {"jobOpening": {"description": 42}}},
        {
            "result": {
                "jobOpening": {
                    "description": "<p>x</p>",
                    "jobOpeningShareUrl": "https://flyio.bamboohr.com/careers/99",
                }
            }
        },
        {
            "result": {
                "jobOpening": {
                    "description": "<p>x</p>",
                    "jobOpeningShareUrl": "https://evil.test/careers/35",
                }
            }
        },
    ],
)
async def test_malformed_detail_raises_parse_error(transport, detail):
    listing = json.loads((FIX / "listing.json").read_text())

    def handle(request):
        if request.url.path.endswith("/detail"):
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        (404, 1, "not_found"),
        (403, 1, "blocked"),
        (429, 2, "rate_limited"),
        (500, 2, "transient"),
    ],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["flyio.bamboohr.com"] * attempts
