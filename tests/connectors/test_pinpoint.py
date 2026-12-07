"""Pinpoint connector tests: MockTransport plus one sanitized live-capture replay.

The workwithus_list fixture was captured unauthenticated from
https://workwithus.pinpointhq.com/postings.json on 2026-12-07 (the example
board in Pinpoint's developer docs); HTML section bodies were replaced with
synthetic text, everything else is verbatim. See its manifest.json.
"""

import json
import re
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from tools.replay import ReplayTransport

from jobindex.connectors.base import Connector, RawPosting, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
    classify_error,
)
from jobindex.connectors.pinpoint import PinpointConnector, PinpointPosting, discover_board
from jobindex.db.enums import TransportClass

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
UUID_A = "207471c2-3297-4f76-8307-6ec844b20760"
UUID_B = "6fc547ee-7139-41eb-92c8-add28d89e8c5"


def posting(**overrides):
    base = {
        "id": "604756",
        "title": "Senior Product Marketing Manager",
        "url": f"https://atlas.pinpointhq.com/en/postings/{UUID_A}",
        "path": f"/en/postings/{UUID_A}",
        "description": "<div>Build <strong>things</strong>.</div><script>bad()</script>",
        "key_responsibilities_header": "What you'll do",
        "key_responsibilities": "<ul><li>Ship</li><li>Measure</li></ul>",
        "skills_knowledge_expertise_header": "What you'll bring",
        "skills_knowledge_expertise": "<ul><li>Experience</li></ul>",
        "benefits_header": "What we offer",
        "benefits": "<div>Healthcare</div>",
        "employment_type": "full_time",
        "employment_type_text": "Full Time",
        "workplace_type": "remote",
        "workplace_type_text": "Fully remote",
        "compensation": "£55,000 - £65,000 / year",
        "compensation_minimum": 55000,
        "compensation_maximum": 65000,
        "compensation_currency": "GBP",
        "compensation_frequency": "year",
        "compensation_visible": True,
        "deadline_at": None,
        "job": {
            "id": "604115",
            "requisition_id": "PIN-0414",
            "department": {"id": "191", "name": "Marketing"},
            "division": None,
            "structure_custom_group_one": None,
        },
        "location": {
            "id": "5495",
            "city": "London",
            "name": "United Kingdom",
            "postal_code": "",
            "province": "London",
            "street_address": "",
        },
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    "url",
    [
        "https://atlas.pinpointhq.com",
        "https://atlas.pinpointhq.com/",
        "https://atlas.pinpointhq.com/postings.json",
        "https://atlas.pinpointhq.com/fr/postings.json",
        f"https://atlas.pinpointhq.com/en/postings/{UUID_A}",
        "https://atlas.pinpointhq.com/en/jobs/53913",
        "https://my-company1.pinpointhq.com",
    ],
)
def test_discovery(url):
    assert discover_board(url).tenant_key in {"atlas", "my-company1"}


@pytest.mark.parametrize(
    "url",
    [
        "https://pinpointhq.com/atlas",
        "https://www.pinpointhq.com",
        "https://developers.pinpointhq.com/docs",
        "http://atlas.pinpointhq.com",
        "https://atlas.pinpointhq.com.evil.test",
        "https://atlas.pinpointhq.com@evil.test",
        "https://atlas.pinpointhq.com:443",
        "https://atlas.pinpointhq.com/postings.json?department_id=1",
        "https://atlas.pinpointhq.com/en/postings/not-a-uuid",
        "https://-atlas.pinpointhq.com",
        "https://atlas-.pinpointhq.com",
        "https://atlas.pinpointhq.com/../x",
        "https://atlas.pinpointhq.com/a\nb",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, board="atlas"):
        tenant = discover_board(f"https://{board}.pinpointhq.com")
        context = ConnectorContext(
            ConnectorConfig(
                "pinpoint",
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
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
            headers={"Authorization": "Bearer fixture", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return PinpointConnector(context), tenant, client

    return setup


async def test_mapping_and_detail(transport):
    calls = []
    payload = {"data": [posting(), posting(
        id="610925",
        title="Minimal Role",
        url=f"https://atlas.pinpointhq.com/en/postings/{UUID_B}",
        path=f"/en/postings/{UUID_B}",
        description=None,
        key_responsibilities=None,
        skills_knowledge_expertise=None,
        benefits=None,
        location=None,
        job=None,
        compensation=None,
        compensation_visible=False,
    )]}

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        if request.url.path == "/jobs.rss":
            return httpx.Response(
                200, content=(FIXTURES / "pinpoint" / "jobs.rss").read_bytes()
            )
        return httpx.Response(200, json=payload)

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert closure_eligible(connector.completeness)
        assert page.total_expected == 2 and page.http_status == 200
        assert [p.external_id for p in page.postings] == [UUID_A, UUID_B]
        post = page.postings[0]
        assert isinstance(post, PinpointPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "pinpoint", "atlas", "source-atlas",
        )
        assert post.title == "Senior Product Marketing Manager"
        assert post.source_url == f"https://atlas.pinpointhq.com/en/postings/{UUID_A}"
        assert post.apply_urls == (post.source_url,)
        assert post.location_raw == "London, United Kingdom"
        assert post.employment_type_raw == "full_time"
        assert post.remote_raw == "remote"
        assert post.salary_raw == "£55,000 - £65,000 / year"
        # RSS pubDate joined on job.id 604115 (first RSS item wins).
        assert post.posted_at_raw == "2026-12-07T09:30:00Z"
        assert post.department_name == "Marketing" and post.requisition_id == "PIN-0414"
        assert post.raw == payload["data"][0]
        assert post.description_html == (
            "Build things.<br>What you&#x27;ll do<br>Ship<br>Measure<br>"
            "What you&#x27;ll bring<br>Experience<br>What we offer<br>Healthcare"
        )
        minimal = page.postings[1]
        assert minimal.description_html == "" and minimal.location_raw is None
        assert minimal.salary_raw is None and minimal.department_name is None
        assert minimal.posted_at_raw is None  # no job object to join on
        # Detail with a description is served from the listing copy: no HTTP.
        assert await connector.fetch_detail(tenant, post) is post
        # Detail without one re-lists and returns the fresh copy.
        fresh = await connector.fetch_detail(tenant, minimal)
        assert fresh.external_id == UUID_B and fresh is not minimal
    assert calls == [
        "https://atlas.pinpointhq.com/postings.json",
        "https://atlas.pinpointhq.com/jobs.rss",
    ] * 2


async def test_live_capture_replay():
    case = FIXTURES / "pinpoint" / "workwithus_list"
    request = json.loads((case / "request.json").read_bytes())
    body = json.loads((case / "response.json").read_bytes())["body"]
    manifest = json.loads((case / "manifest.json").read_bytes())
    assert manifest["captured_at"].startswith("2026-12-07")
    assert not re.search(r"[\w.+%-]+@[\w.-]+\.[A-Za-z]{2,}", json.dumps(body))
    tenant = discover_board("https://workwithus.pinpointhq.com")
    context = ConnectorContext(ConnectorConfig("pinpoint", tenant, "workwithus", max_attempts=1))
    transport = ReplayTransport(FIXTURES)
    async with httpx.AsyncClient(transport=transport, headers=request["headers"]) as client:
        with patch.object(context, "_client", client):
            connector = PinpointConnector(context)
            page = await connector.list_page(tenant)
            assert await connector.list_page(tenant) == page
    assert page.is_last and page.total_expected == len(body["data"]) == 2
    assert [p.external_id for p in page.postings] == [UUID_A, UUID_B]
    first = page.postings[0]
    assert isinstance(first, PinpointPosting)
    assert first.title == "Senior Product Marketing Manager"
    assert first.location_raw == "London, United Kingdom"
    assert first.employment_type_raw == "full_time" and first.remote_raw == "remote"
    assert first.salary_raw is None  # compensation_visible is false in the capture
    assert first.department_name == "Marketing" and first.requisition_id == "PIN-0414"
    assert first.raw["id"] == "604756"


async def test_empty_board_is_complete(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json={"data": []}))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_meta_total_reconciles(transport):
    payload = {"data": [posting()], "meta": {"total": 1}}
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=payload))
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 1 and len(page.postings) == 1


async def test_identical_duplicates_collapse(transport):
    payload = {"data": [posting(), posting()]}
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=payload))
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 1 and page.total_expected == 1


def _rss_handler(rss_response, payload=None):
    def handle(request):
        if request.url.path == "/jobs.rss":
            return rss_response
        return httpx.Response(200, json=payload or {"data": [posting()]})

    return handle


async def test_rss_guid_join_and_offset_conversion(transport):
    guid_posting = posting(
        id="777001",
        url=f"https://atlas.pinpointhq.com/en/postings/{UUID_B}",
        path=f"/en/postings/{UUID_B}",
        job={"id": 777001, "requisition_id": "PIN-7770", "department": {"name": "Ops"}},
    )
    handler = _rss_handler(
        httpx.Response(200, content=(FIXTURES / "pinpoint" / "jobs.rss").read_bytes()),
        {"data": [guid_posting]},
    )
    connector, tenant, client = transport(handler)
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        # Guid carries /jobs/777001; +0200 pubDate converts to UTC.
        assert post.posted_at_raw == "2026-12-06T10:00:00Z"


@pytest.mark.parametrize(
    "rss_response",
    [
        httpx.Response(500),
        httpx.Response(404),
        httpx.Response(200, content=b"not xml at all"),
        httpx.Response(200, content=b'{"data": []}'),
        httpx.Response(
            200,
            content=(
                b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
                b"<rss><channel><item><link>https://atlas.pinpointhq.com/jobs/604115</link>"
                b"<pubDate>&xxe;</pubDate></item></channel></rss>"
            ),
        ),
    ],
)
async def test_rss_failure_degrades_dates_not_listing(transport, rss_response):
    connector, tenant, client = transport(_rss_handler(rss_response))
    async with client:
        page = await connector.list_page(tenant)
        assert page.is_last and page.total_expected == 1
        assert page.postings[0].posted_at_raw is None


async def test_rss_does_not_override_json_date(transport):
    dated = posting(created_at="2026-11-01T00:00:00Z")
    handler = _rss_handler(
        httpx.Response(200, content=(FIXTURES / "pinpoint" / "jobs.rss").read_bytes()),
        {"data": [dated]},
    )
    connector, tenant, client = transport(handler)
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.posted_at_raw == "2026-11-01T00:00:00Z"


async def test_rss_lag_leaves_date_null(transport):
    handler = _rss_handler(
        httpx.Response(200, content=b"<rss><channel></channel></rss>")
    )
    connector, tenant, client = transport(handler)
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.posted_at_raw is None


async def test_legacy_numeric_url_falls_back_to_id(transport):
    payload = {"data": [posting(
        id="53913", url="https://atlas.pinpointhq.com/en/jobs/53913", path="/en/jobs/53913",
    )]}
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=payload))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.external_id == "53913"


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        {"data": {}},
        {"data": [[]]},
        {"data": [{}]},
        {"data": [posting(title="  ")]},
        {"data": [posting(id="")]},
        {"data": [posting(id=True)]},
        {"data": [posting(id=0)]},
        {"data": [posting(url=None)]},
        {"data": [posting(url="http://atlas.pinpointhq.com/en/postings/" + UUID_A)]},
        {"data": [posting(url="https://evil.test/en/postings/" + UUID_A)]},
        {"data": [posting(url="https://beacon.pinpointhq.com/en/postings/" + UUID_A)]},
        {"data": [posting(url="javascript:alert(1)")]},
        {"data": [posting(location="London")]},
        {"data": [posting(location={"city": 5})]},
        {"data": [posting(employment_type=5)]},
        {"data": [posting(compensation_visible="yes")]},
        {"data": [posting(job=[])]},
        {"data": [posting(), posting(title="Different")]},
        {"data": [posting()], "meta": {"total": 2}},
        {"data": [posting()], "meta": {"total": True}},
        {"data": [], "total": 1},
    ],
)
async def test_malformed_never_returns_closure_evidence(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_board_isolation_and_cursor(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json={"data": [posting()]}))
    other, beacon, other_client = transport(lambda r: pytest.fail("unexpected request"), "beacon")
    async with client, other_client:
        [post] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await other.fetch_detail(beacon, post)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="1")
        foreign = RawPosting("x", "T", "https://atlas.pinpointhq.com", ())
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)


async def test_detail_relist_missing_posting(transport):
    replies = iter([
        httpx.Response(200, json={"data": [posting(description=None, key_responsibilities=None,
                                               skills_knowledge_expertise=None, benefits=None)]}),
        httpx.Response(200, json={"data": []}),
    ])

    def handle(request):
        if request.url.path == "/jobs.rss":
            return httpx.Response(404)
        return next(replies)

    connector, tenant, client = transport(handle)
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.description_html == ""
        with pytest.raises(ConnectorParseError, match="no longer listed"):
            await connector.fetch_detail(tenant, post)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        (404, 1, "not_found"),
        (403, 1, "blocked"),
        (429, 2, "rate_limited"),
        (500, 2, "transient"),
        (302, 1, "permanent"),
        (0, 2, "transient"),
    ],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        if status == 0:
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(status, headers={"Retry-After": "0", "Location": "https://evil.test"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["atlas.pinpointhq.com"] * attempts


async def test_malformed_json(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"data":'))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant)
