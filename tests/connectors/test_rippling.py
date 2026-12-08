"""Sanitized live-capture fixtures and MockTransport only. No public board calls."""

import json
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
    classify_error,
)
from jobindex.connectors.rippling import RipplingConnector, RipplingPosting, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "rippling"
BASE = "https://ats.rippling.com/rippling/jobs"
ID0 = "84d388b6-7656-434c-8862-0312eb6b97ac"


@pytest.mark.parametrize(
    "url",
    [BASE, BASE + "/", BASE + "/" + ID0, "https://ats.rippling.com/Acme-Careers/jobs"],
)
def test_discovery(url):
    assert discover_board(BASE + "/" + ID0) == discover_board(BASE)
    # Slug case is preserved: Rippling board slugs are case-sensitive.
    assert discover_board("https://ats.rippling.com/Acme-Careers/jobs").tenant_key == "Acme-Careers"


@pytest.mark.parametrize(
    "url",
    [
        "https://ats.rippling.com/",
        "https://ats.rippling.com/rippling",
        "https://ats.rippling.com/rippling/jobs/abc",
        "https://ats.rippling.com/-bad/jobs",
        "https://ats.rippling.com/rippling/jobs?x=1",
        "https://ats.rippling.com/rippling/jobs#x",
        "http://ats.rippling.com/rippling/jobs",
        "https://ats.rippling.com.evil.test/rippling/jobs",
        "https://ats.rippling.com@evil.test/rippling/jobs",
        "https://ats.rippling.com:443/rippling/jobs",
        "https://api.rippling.com/rippling/jobs",
        "https://ats.rippling.com/rippling/jobs/../x",
        "https://ats.rippling.com/a%2Fb/jobs",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug="rippling"):
        tenant = discover_board(f"https://ats.rippling.com/{slug}/jobs")
        context = ConnectorContext(
            ConnectorConfig(
                "rippling",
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
        return RipplingConnector(context), tenant, client

    return setup


def _paged_handler(calls):
    pages = {
        0: json.loads((FIX / "listing_page0.json").read_text()),
        1: json.loads((FIX / "listing_page1.json").read_text()),
    }

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        assert request.url.params["groupJobsByLocation"] == "true"
        assert request.url.params["pageSize"] == "100"
        return httpx.Response(200, json=pages[int(request.url.params["page"])])

    return handle


async def test_pagination_mapping_and_oracle(transport):
    calls = []
    connector, tenant, client = transport(_paged_handler(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        first = await connector.list_page(tenant)
        assert not first.is_last and first.next_cursor == "1"
        assert first.total_expected is None
        second = await connector.list_page(tenant, cursor=first.next_cursor)
        assert second.is_last and second.next_cursor is None
        assert second.total_expected == 3 and second.http_status == 200
        assert closure_eligible(connector.completeness)
        postings = first.postings + second.postings
        assert [p.external_id for p in postings] == [
            ID0,
            "748c244b-11a7-4e62-b1fe-53f24f87713b",
            "6c0acabf-2ffd-42c4-beb1-0bd1c72f30bf",
        ]
        post = postings[0]
        assert isinstance(post, RipplingPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "rippling",
            "rippling",
            "source-rippling",
        )
        assert post.title == "Business Operations Manager"
        assert post.source_url == f"https://ats.rippling.com/rippling/jobs/{ID0}"
        assert post.apply_urls == (post.source_url,)
        assert post.location_raw == (
            "San Francisco, California, United States; New York, New York, United States"
        )
        assert post.remote_raw == "onsite"
        # List carries no description, salary, type, date or company.
        assert post.description_html == ""
        assert post.salary_raw is None and post.posted_at_raw is None
        assert post.company_raw is None and post.employment_type_raw is None
    assert calls == [
        "https://api.rippling.com/platform/api/ats/v2/board/rippling/jobs"
        "?groupJobsByLocation=true&page=0&pageSize=100",
        "https://api.rippling.com/platform/api/ats/v2/board/rippling/jobs"
        "?groupJobsByLocation=true&page=1&pageSize=100",
    ]


async def test_detail_fills_description_salary_and_date(transport):
    detail = json.loads((FIX / "detail.json").read_text())
    calls = []

    def handle(request):
        calls.append(str(request.url))
        if "/v1/" in request.url.path:
            return httpx.Response(200, json=detail)
        return _paged_handler([])(request)

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.description_html == (
            "<p>Synthetic fixture company text.</p>\n<p>Synthetic fixture role text.</p>"
        )
        assert detailed.salary_raw == "USD 120000-160000 YEAR"
        assert detailed.posted_at_raw == "2026-11-15T09:30:00.000000+00:00"
        assert detailed.company_raw == "Rippling"
        assert detailed.employment_type_raw == "Full-Time"
        assert detailed.raw["detail"] == detail
    assert calls[-1] == f"https://api.rippling.com/platform/api/ats/v1/board/rippling/jobs/{ID0}"


async def test_remote_derivation_from_workplace_types(transport):
    item = json.loads((FIX / "listing_page0.json").read_text())["items"][0]

    def board(locations):
        job = {**item, "locations": locations}
        return {
            "items": [job],
            "page": 0,
            "pageSize": 100,
            "totalItems": 1,
            "totalPages": 1,
        }

    def loc(kind):
        return {
            "city": "Austin",
            "state": "Texas",
            "country": "United States",
            "workplaceType": kind,
        }

    cases = [
        ([loc("REMOTE")], "remote"),
        ([loc("HYBRID")], "hybrid"),
        ([loc("REMOTE"), loc("ON_SITE")], "hybrid"),
        ([{"city": "Austin"}], None),
        ([], None),
    ]
    for locations, expected in cases:
        data = board(locations)
        connector, tenant, client = transport(
            lambda r, data=data: httpx.Response(200, json=data)
        )
        async with client:
            [post] = (await connector.list_page(tenant)).postings
            assert post.remote_raw == expected


async def test_empty_board_requires_oracle_zero(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes()), "emptyco"
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_total_change_mid_run_is_incomplete(transport):
    page0 = json.loads((FIX / "listing_page0.json").read_text())
    page1 = json.loads((FIX / "listing_page1.json").read_text())
    page1["totalItems"] = 4

    def handle(request):
        return httpx.Response(200, json=page0 if request.url.params["page"] == "0" else page1)

    connector, tenant, client = transport(handle)
    async with client:
        first = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant, cursor=first.next_cursor)


async def test_early_empty_page_is_incomplete(transport):
    page0 = json.loads((FIX / "listing_page0.json").read_text())

    def handle(request):
        if request.url.params["page"] == "0":
            return httpx.Response(200, json=page0)
        return httpx.Response(
            200, json={"items": [], "page": 1, "pageSize": 100, "totalItems": 3, "totalPages": 2}
        )

    connector, tenant, client = transport(handle)
    async with client:
        first = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant, cursor=first.next_cursor)


async def test_board_isolation_and_cursor(transport):
    connector, tenant, client = transport(_paged_handler([]))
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
            await connector.list_page(tenant, cursor="x")


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        {"items": {}, "page": 0, "totalItems": 0},
        {"items": [], "page": 0, "totalItems": "3"},
        {"items": [], "page": 1, "totalItems": 0},
        {"items": ["nope"], "page": 0, "totalItems": 1},
        {"items": [{"name": "No id"}], "page": 0, "totalItems": 1},
        {"items": [{"id": "not-a-uuid", "name": "X"}], "page": 0, "totalItems": 1},
        {"items": [{"id": ID0}], "page": 0, "totalItems": 1},
        {"items": [{"id": ID0, "name": "X"}], "page": 0, "totalItems": 1},
        {
            "items": [{"id": ID0, "name": "X", "url": "https://evil.test/rippling/jobs/" + ID0}],
            "page": 0,
            "totalItems": 1,
        },
        {
            "items": [
                {
                    "id": ID0,
                    "name": "X",
                    "url": "https://ats.rippling.com/rippling/jobs/" + ID0,
                    "locations": [{"workplaceType": "SOMETIMES"}],
                }
            ],
            "page": 0,
            "totalItems": 1,
        },
        {
            "items": [
                {"id": ID0, "name": "One", "url": "https://ats.rippling.com/rippling/jobs/" + ID0},
                {"id": ID0, "name": "Two", "url": "https://ats.rippling.com/rippling/jobs/" + ID0},
            ],
            "page": 0,
            "totalItems": 2,
        },
        {
            "items": [
                {"id": ID0, "name": "One", "url": "https://ats.rippling.com/rippling/jobs/" + ID0}
            ],
            "page": 0,
            "totalItems": 0,
        },
    ],
)
async def test_malformed_listing_raises_parse_error(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


@pytest.mark.parametrize(
    "detail",
    [
        {},
        {"uuid": "748c244b-11a7-4e62-b1fe-53f24f87713b", "description": {"role": "x"}},
        {"uuid": ID0},
        {"uuid": ID0, "description": {}},
        {"uuid": ID0, "description": {"role": 42}},
        {
            "uuid": ID0,
            "description": {"role": "x"},
            "payRangeDetails": [{"rangeStart": "120k"}],
        },
    ],
)
async def test_malformed_detail_raises_parse_error(transport, detail):
    def handle(request):
        if "/v1/" in request.url.path:
            return httpx.Response(200, json=detail)
        return _paged_handler([])(request)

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
        assert calls == ["api.rippling.com"] * attempts
