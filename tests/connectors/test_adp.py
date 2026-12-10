"""Sanitized live-capture derivatives and MockTransport only. No board calls."""

import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from jobindex.connectors.adp import PAGE_SIZE, AdpConnector, AdpPosting, discover_account
from jobindex.connectors.base import Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
    classify_error,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "adp"
CID = "30b34f46-a9ae-44f4-935d-50f363bbe971"
RECRUITMENT = (
    "https://workforcenow.adp.com/mascsr/default/mdf/recruitment"
    f"/recruitment.html?cid={CID}&ccId=19000101_000001&lang=en_US"
)
API = (
    "https://workforcenow.adp.com/mascsr/default/careercenter"
    "/public/events/staffing/v1/job-requisitions"
)


@pytest.mark.parametrize(
    "url",
    [
        RECRUITMENT,
        RECRUITMENT + "&jobId=757658",
        RECRUITMENT.replace("cid=", "x=1&cid=") if False else RECRUITMENT,
    ],
)
def test_discovery(url):
    tenant = discover_account(url)
    assert tenant.tenant_key == CID
    assert tenant.entry_url == RECRUITMENT


@pytest.mark.parametrize(
    "url",
    [
        RECRUITMENT.replace("&lang=en_US", ""),
        RECRUITMENT.replace("en_US", "EN_US"),
        RECRUITMENT.replace("en_US", "en-us"),
        RECRUITMENT.replace(CID, "not-a-guid"),
        RECRUITMENT.replace(CID, CID.upper()),
        RECRUITMENT.replace("19000101_000001", ""),
        RECRUITMENT + "&cid=" + CID,
        RECRUITMENT + "&redirect=https://evil.test",
        RECRUITMENT.replace("workforcenow.adp.com", "workforcenow.adp.com.evil.test"),
        RECRUITMENT.replace("https://", "http://"),
        RECRUITMENT.replace("recruitment.html", "recruitment.html/extra"),
        "https://workforcenow.adp.com/",
    ],
)
def test_reject_unsafe_or_incomplete_tenant(url):
    with pytest.raises(ValueError):
        discover_account(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, url=RECRUITMENT):
        tenant = discover_account(url)
        context = ConnectorContext(
            ConnectorConfig(
                "adp",
                tenant,
                "source-" + tenant.tenant_key,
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
        return AdpConnector(context), tenant, client

    return setup


def listing_handler(pages, calls, detail=None):
    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        url = str(request.url)
        query = parse_qs(urlsplit(url).query)
        assert query["cid"] == [CID] and query["ccId"] == ["19000101_000001"]
        assert query["lang"] == ["en_US"]  # language pinned from tenant URL
        if url.startswith(API + "/"):
            assert detail is not None
            return httpx.Response(200, json=detail)
        assert url.startswith(API + "?")
        # $top pin: never below 20 (spec: $top < ~20 returns empty).
        top = int(query["$top"][0])
        assert top == PAGE_SIZE and top >= 20
        skip = int(query["$skip"][0])
        return httpx.Response(200, json=pages[skip])

    return handle


async def test_listing_mapping_paging_and_top_pin(transport):
    calls = []
    pages = {
        0: json.loads((FIX / "listing_page1.json").read_text()),
        2: json.loads((FIX / "listing_page2.json").read_text()),
    }
    connector, tenant, client = transport(listing_handler(pages, calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)
        first = await connector.list_page(tenant)
        assert not first.is_last and first.next_cursor == "2"
        assert first.total_expected == 3 and first.http_status == 200
        assert [p.external_id for p in first.postings] == ["9202038194572_2", "9202030024063_8"]
        post = first.postings[0]
        assert isinstance(post, AdpPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "adp",
            CID,
            "source-" + CID,
        )
        assert post.title == "Optometric Technician"
        assert post.company_raw is None  # no employer name in payload
        assert post.location_raw == "Newark, NJ, US"
        assert post.employment_type_raw == "Full Time"
        assert post.salary_raw == "25 to 30 (USD) Hourly"
        assert post.posted_at_raw == "2026-12-05T05:32:00"
        assert post.updated_at_raw is None and post.remote_raw is None
        assert post.description_html == ""  # detail-required
        # Apply URL: jobId=ExternalJobID (spec resolution, fallback itemID).
        url = (
            "https://workforcenow.adp.com/mascsr/default/mdf/recruitment"
            f"/recruitment.html?cid={CID}&ccId=19000101_000001&jobId=757658&lang=en_US"
        )
        assert post.source_url == url and post.apply_urls == (url,)
        assert post.raw == pages[0]["jobRequisitions"][0]
        second = await connector.list_page(tenant, first.next_cursor)
        assert second.is_last and second.next_cursor is None and second.total_expected == 3
        assert [p.external_id for p in second.postings] == ["9202031111111_1"]
    skips = [parse_qs(urlsplit(u).query)["$skip"][0] for u in calls]
    assert skips == ["0", "2"]


async def test_apply_url_fallback_to_item_id(transport):
    page = json.loads((FIX / "listing_page1.json").read_text())
    page["jobRequisitions"] = page["jobRequisitions"][:1]
    page["meta"]["totalNumber"] = 1
    page["jobRequisitions"][0]["customFieldGroup"]["stringFields"] = [
        f
        for f in page["jobRequisitions"][0]["customFieldGroup"]["stringFields"]
        if f["nameCode"]["codeValue"] != "ExternalJobID"
    ]
    connector, tenant, client = transport(listing_handler({0: page}, []))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert "jobId=9202038194572_2" in post.source_url


async def test_empty_board_is_valid_complete_listing(transport):
    empty = json.loads((FIX / "empty.json").read_text())
    connector, tenant, client = transport(listing_handler({0: empty}, []))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_detail_identity_checked(transport):
    pages = {0: json.loads((FIX / "listing_page1.json").read_text())}
    detail = json.loads((FIX / "detail.json").read_text())
    connector, tenant, client = transport(listing_handler(pages, [], detail=detail))
    async with client:
        [post, *_] = (await connector.list_page(tenant)).postings
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.external_id == post.external_id
        assert detailed.description_html == "<p>Synthetic description for fixture use.</p>"
        assert detailed.title == post.title and detailed.salary_raw == post.salary_raw


async def test_detail_mismatch_and_missing_description(transport):
    pages = {0: json.loads((FIX / "listing_page1.json").read_text())}
    detail = json.loads((FIX / "detail.json").read_text())
    detail["itemID"] = "9202039999999_9"
    connector, tenant, client = transport(listing_handler(pages, [], detail=detail))
    async with client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)

    detail = json.loads((FIX / "detail.json").read_text())
    del detail["requisitionDescription"]
    connector, tenant, client = transport(listing_handler(pages, [], detail=detail))
    async with client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)


async def test_paging_defects_are_incomplete(transport):
    pages = {
        0: json.loads((FIX / "listing_page1.json").read_text()),
        2: json.loads((FIX / "listing_page2.json").read_text()),
    }
    drift = copy.deepcopy(pages)
    drift[2]["meta"]["totalNumber"] = 4
    connector, tenant, client = transport(listing_handler(drift, []))
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant, page.next_cursor)

    dup = copy.deepcopy(pages)
    dup[2]["jobRequisitions"][0]["itemID"] = "9202038194572_2"
    connector, tenant, client = transport(listing_handler(dup, []))
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant, page.next_cursor)

    short = copy.deepcopy(pages)
    short[2]["jobRequisitions"] = []
    connector, tenant, client = transport(listing_handler(short, []))
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant, page.next_cursor)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        [],
        {"jobRequisitions": []},
        {"meta": {"totalNumber": 0}},
        {"meta": {}, "jobRequisitions": []},
        {"meta": {"totalNumber": -1}, "jobRequisitions": []},
        {"meta": {"totalNumber": 1}, "jobRequisitions": []},
        {"meta": {"totalNumber": 1}, "jobRequisitions": ["nope"]},
        {"meta": {"totalNumber": 1}, "jobRequisitions": [{"requisitionTitle": "X"}]},
        {
            "meta": {"totalNumber": 1},
            "jobRequisitions": [{"itemID": "bad id!", "requisitionTitle": "X"}],
        },
        {
            "meta": {"totalNumber": 1},
            "jobRequisitions": [
                {
                    "itemID": "9202038194572_2",
                    "requisitionTitle": "X",
                    "customFieldGroup": {
                        "stringFields": [
                            {"nameCode": {"codeValue": "ExternalJobID"}, "stringValue": "bad id!"}
                        ]
                    },
                }
            ],
        },
        {
            "meta": {"totalNumber": 1},
            "jobRequisitions": [
                {"itemID": "9202038194572_2", "requisitionTitle": "X", "requisitionLocations": "NJ"}
            ],
        },
    ],
)
async def test_malformed_listing_raises_parse_error(transport, payload):
    connector, tenant, client = transport(listing_handler({0: payload}, []))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_account_isolation_and_cursor(transport):
    pages = {0: json.loads((FIX / "listing_page1.json").read_text())}
    connector, tenant, client = transport(listing_handler(pages, []))
    other_url = RECRUITMENT.replace(CID, "11111111-2222-3333-4444-555555555555")
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), other_url
    )
    async with client, other_client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="-1")
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="x")


@pytest.mark.parametrize(
    "status,attempts,kind",
    [(404, 1, "not_found"), (403, 1, "blocked"), (429, 2, "rate_limited"), (500, 2, "transient")],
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
        assert calls == ["workforcenow.adp.com"] * attempts
