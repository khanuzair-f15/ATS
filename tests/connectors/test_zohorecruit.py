"""Sanitized fixtures and MockTransport only. No public board calls.

The 2026-12-07 sociowash captures were truncated at 4 KiB; fixtures are
sanitized reconstructions (see tests/fixtures/zohorecruit/README.md).
Live verification is deferred under U-D3: the tenant robots.txt
disallows the JSON route, so these tests pin the consumed contract and
the fail-closed robots gate for the future bounded M10 verification.
"""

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
    classify_error,
)
from jobindex.connectors.zohorecruit import (
    ZohoRecruitConnector,
    ZohoRecruitPosting,
    discover_tenant,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "zohorecruit"
BASE = "https://sociowash.zohorecruit.com/jobs/Careers"
ID0 = "414709000017774002"
ID1 = "414709000000816054"
LIST_URL = "https://sociowash.zohorecruit.com/recruit/v2/public/Job_Openings?pagename=Careers"


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "/",
        BASE + f"/{ID0}/Sr-Visualizer",
        "https://acme-co.zohorecruit.com/jobs/OpenRoles",
    ],
)
def test_discovery(url):
    assert discover_tenant(BASE + f"/{ID0}/Sr-Visualizer") == discover_tenant(BASE)
    tenant = discover_tenant(url)
    assert tenant.tenant_key in {"sociowash", "acme-co"}
    assert tenant.config["pagename"] in {"Careers", "OpenRoles"}
    assert tenant.entry_url == (
        f"https://{tenant.tenant_key}.zohorecruit.com/jobs/{tenant.config['pagename']}"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://sociowash.zohorecruit.com/",
        "https://sociowash.zohorecruit.com/jobs/",
        "https://sociowash.zohorecruit.com/jobs/Careers/abc",
        "https://Sociowash.zohorecruit.com/jobs/Careers",
        "https://-bad.zohorecruit.com/jobs/Careers",
        "https://sociowash.zohorecruit.com/jobs/Careers?x=1",
        "https://sociowash.zohorecruit.com/jobs/Careers#x",
        "http://sociowash.zohorecruit.com/jobs/Careers",
        "https://sociowash.zohorecruit.com.evil.test/jobs/Careers",
        "https://sociowash.zohorecruit.com@evil.test/jobs/Careers",
        "https://sociowash.zohorecruit.com:443/jobs/Careers",
        "https://sociowash.zoho.com/jobs/Careers",
        "https://sociowash.zohorecruit.com/jobs/../Careers",
        "https://sociowash.zohorecruit.com/jobs/Careers/" + ID0 + "/a%2Fb",
        "https://sociowash.zohorecruit.com/recruit/v2/public/Job_Openings?pagename=Careers",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(json_handler, company="sociowash", pagename="Careers", robots="allow"):
        tenant = discover_tenant(f"https://{company}.zohorecruit.com/jobs/{pagename}")
        context = ConnectorContext(
            ConnectorConfig(
                "zohorecruit",
                tenant,
                "source-" + company,
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=20),
                retry_base_wait=0,
                retry_max_wait=1,
                retry_jitter=0,
            )
        )

        def handle(request):
            if request.url.path == "/robots.txt":
                if robots == "allow":
                    return httpx.Response(200, content=(FIX / "robots_allow.txt").read_bytes())
                if robots == "disallow":
                    return httpx.Response(200, content=(FIX / "robots_disallow.txt").read_bytes())
                if robots == "missing":
                    return httpx.Response(404)
                return httpx.Response(503)
            return json_handler(request)

        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handle),
            follow_redirects=True,
            headers={"User-Agent": "fixture-agent"},
        )
        monkeypatch.setattr(context, "_client", client)
        return ZohoRecruitConnector(context), tenant, client

    return setup


def _listing_handler(calls=None):
    def handle(request):
        if calls is not None:
            calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie"}.isdisjoint(request.headers)
        return httpx.Response(200, content=(FIX / "listing.json").read_bytes())

    return handle


async def test_listing_mapping_and_windowed(transport):
    calls = []
    connector, tenant, client = transport(_listing_handler(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        # PARTIAL permanently: absence from this listing must never close jobs.
        assert not closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected is None and page.http_status == 200
        assert [p.external_id for p in page.postings] == [ID0, ID1]
        post = page.postings[0]
        assert isinstance(post, ZohoRecruitPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "zohorecruit",
            "sociowash",
            "source-sociowash",
        )
        assert post.title == "Sr. Visualizer"
        assert post.source_url == (
            f"https://sociowash.zohorecruit.com/jobs/Careers/{ID0}/Sr-Visualizer?source=CareerSite"
        )
        assert post.apply_urls == (post.source_url,)
        assert post.description_html.startswith("Sanitized fixture description")
        assert post.location_raw == "Bangalore, Karnataka, India"
        assert post.employment_type_raw == "Full time"
        assert post.posted_at_raw == "12/10/2026"
        # No Remote_Job boolean on this job: unknown, never onsite.
        assert post.remote_raw is None
        assert post.salary_raw is None and post.company_raw is None
        listing = json.loads((FIX / "listing.json").read_text())
        assert post.raw == listing["data"][0]
        # Detail-required path: the second job omits Job_Description in
        # the listing; the list record is kept and detail fills it.
        second = page.postings[1]
        assert second.description_html == ""
        assert second.remote_raw == "remote"
        assert second.location_raw == "Remote Job, India"
    assert calls == [LIST_URL]


async def test_robots_disallow_fails_closed_without_json_request(transport):
    calls = []
    connector, tenant, client = transport(_listing_handler(calls), robots="disallow")
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)
    # The JSON route was never requested.
    assert calls == []


async def test_robots_unreadable_fails_closed(transport):
    connector, tenant, client = transport(_listing_handler(), robots="error")
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_robots_missing_allows_and_approval_override(transport):
    connector, tenant, client = transport(_listing_handler(), robots="missing")
    async with client:
        assert len((await connector.list_page(tenant)).postings) == 2
    # Recorded U-D3 route approval bypasses the robots read entirely.
    approved = Tenant(
        tenant.tenant_key,
        tenant.entry_url,
        config={"pagename": "Careers", "robots_route_approval": "u-d3-json-route"},
    )
    connector2, _, client2 = transport(_listing_handler(), robots="disallow")
    connector2.context.config = ConnectorConfig(
        "zohorecruit",
        approved,
        "source-sociowash",
        max_attempts=2,
        rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=20),
        retry_base_wait=0,
        retry_max_wait=1,
        retry_jitter=0,
    )
    async with client2:
        assert len((await connector2.list_page(approved)).postings) == 2


async def test_empty_listing_is_valid_but_not_closure_evidence(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes()),
        "emptyco",
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected is None
        assert not closure_eligible(connector.completeness)


async def test_wrong_pagename_is_never_an_empty_board(transport):
    # T1/T2: page_name mismatch (wrong tenant identity) is
    # indeterminate, even when data is empty.
    wrong = {"code": "success", "data": [], "info": {"page_name": "OtherPage"}}
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=wrong))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_redirect_is_not_an_empty_board(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(302, headers={"Location": "https://www.zoho.com/"}),
        "nosuchco",
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_detail_mapping_apply_url_and_identity(transport):
    calls = []

    def handle(request):
        calls.append(str(request.url))
        if "/Job_Openings/" in request.url.path:
            return httpx.Response(200, content=(FIX / "detail.json").read_bytes())
        return httpx.Response(200, content=(FIX / "listing.json").read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        detail = await connector.fetch_detail(tenant, post)
        assert detail.external_id == ID0
        assert detail.apply_urls == (
            f"https://sociowash.zohorecruit.com/jobs/Careers/{ID0}/Sr-Visualizer"
            "?$apply=true&source=CareerSite",
        )
        assert detail.location_raw == "Bangalore, Karnataka, India, 560001"
        assert detail.description_html.startswith("<p>Sanitized fixture detail")
    assert calls == [
        LIST_URL,
        f"https://sociowash.zohorecruit.com/recruit/v2/public/Job_Openings/{ID0}?pagename=Careers",
    ]


async def test_detail_identity_mismatch_raises(transport):
    def handle(request):
        if "/Job_Openings/" in request.url.path:
            data = json.loads((FIX / "detail.json").read_text())
            data["data"][0]["id"] = ID1
            data["data"][0]["$appy_url"] = (
                f"https://sociowash.zohorecruit.com/jobs/Careers/{ID1}/X?$apply=true"
            )
            return httpx.Response(200, json=data)
        return httpx.Response(200, content=(FIX / "listing.json").read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)


async def test_tenant_isolation_and_cursor(transport):
    connector, tenant, client = transport(_listing_handler())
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


def _job(**overrides):
    job = {
        "id": ID0,
        "Posting_Title": "X",
        "Job_Description": "x",
        "$url": f"https://sociowash.zohorecruit.com/jobs/Careers/{ID0}/X",
    }
    job.update(overrides)
    return job


def _envelope(data, **overrides):
    payload = {"code": "success", "data": data, "info": {"page_name": "Careers"}}
    payload.update(overrides)
    return payload


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        _envelope({}, code="error"),
        {"code": "success", "data": []},
        _envelope("nope"),
        _envelope(["nope"]),
        _envelope([{"Posting_Title": "No id"}]),
        _envelope([_job(id="not-numeric")]),
        _envelope([_job(id="")]),
        _envelope([_job(Posting_Title="", Job_Opening_Name="")]),
        _envelope([_job(Posting_Title=42)]),
        _envelope([_job(Job_Description=42)]),
        _envelope([_job(Remote_Job="yes")]),
        _envelope([_job(City=42)]),
        _envelope([_job(**{"$url": "https://evil.test/jobs/Careers/" + ID0 + "/X"})]),
        _envelope([_job(**{"$url": "https://sociowash.zohorecruit.com/jobs/Other/" + ID0})]),
        _envelope([_job(), _job(Posting_Title="Two")]),
    ],
)
async def test_malformed_listing_raises_parse_error(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_bad_json_raises_parse_error(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b"not json{"))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_http_error_propagates(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(500))
    async with client:
        with pytest.raises(httpx.HTTPStatusError):
            await connector.list_page(tenant)


async def test_consumed_field_contract(transport):
    # A15 drift pin: every field the connector consumes, when present
    # with the wrong type, is a parse error — never a silent null.
    for field, bad in [
        ("Job_Type", 42),
        ("Date_Opened", 42),
        ("Salary", 42),
        ("State", 42),
        ("Country", 42),
        ("$url", 42),
    ]:
        connector, tenant, client = transport(
            lambda r, f=field, b=bad: httpx.Response(200, json=_envelope([_job(**{f: b})]))
        )
        async with client:
            with pytest.raises(ConnectorParseError):
                await connector.list_page(tenant)


def test_robots_evaluator_matches_captured_file():
    from jobindex.connectors.zohorecruit import _robots_allows

    captured = (FIX / "robots_disallow.txt").read_text()
    # The captured file's trailing Disallow: / (after a blank line)
    # governs the JSON route; /jobs/* stays allowed.
    assert not _robots_allows(captured, "/recruit/v2/public/Job_Openings")
    assert _robots_allows(captured, "/jobs/Careers")
    allowed = (FIX / "robots_allow.txt").read_text()
    assert _robots_allows(allowed, "/recruit/v2/public/Job_Openings")
    # No rules at all: allowed. A more specific Allow beats Disallow: /.
    assert _robots_allows("User-agent: *\n", "/anything")
    assert _robots_allows(
        "User-agent: *\nDisallow: /\nAllow: /recruit/v2/public/\n",
        "/recruit/v2/public/Job_Openings",
    )
    # Another agent's group does not govern ours.
    assert _robots_allows(
        "User-agent: OtherBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n",
        "/recruit/v2/public/Job_Openings",
    )
