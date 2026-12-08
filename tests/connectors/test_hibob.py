"""Sanitized fixtures and MockTransport only. No public board calls.

The 2026-12-07 iren capture was truncated before ``jobAdDetails``, so the
listing fixture's inner field names follow the spec's INFERRED mapping;
these tests pin that consumed contract for live verification to confirm.
"""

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
from jobindex.connectors.hibob import HiBobConnector, HiBobPosting, discover_tenant
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "hibob"
BASE = "https://iren.careers.hibob.com/jobs"
ID0 = "11111111-2222-4333-8444-555555555555"


@pytest.mark.parametrize(
    "url",
    [BASE, BASE + "/", BASE + "/" + ID0, "https://acme-co.careers.hibob.com/jobs"],
)
def test_discovery(url):
    assert discover_tenant(BASE + "/" + ID0) == discover_tenant(BASE)
    assert discover_tenant(url).tenant_key in {"iren", "acme-co"}


@pytest.mark.parametrize(
    "url",
    [
        "https://iren.careers.hibob.com/",
        "https://iren.careers.hibob.com/jobs/abc",
        "https://Iren.careers.hibob.com/jobs",
        "https://-bad.careers.hibob.com/jobs",
        "https://iren.careers.hibob.com/jobs?x=1",
        "https://iren.careers.hibob.com/jobs#x",
        "http://iren.careers.hibob.com/jobs",
        "https://iren.careers.hibob.com.evil.test/jobs",
        "https://iren.careers.hibob.com@evil.test/jobs",
        "https://iren.careers.hibob.com:443/jobs",
        "https://iren.hibob.com/jobs",
        "https://iren.careers.hibob.com/jobs/../x",
        "https://iren.careers.hibob.com/jobs/a%2Fb",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug="iren"):
        tenant = discover_tenant(f"https://{slug}.careers.hibob.com/jobs")
        context = ConnectorContext(
            ConnectorConfig(
                "hibob",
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
            headers={"User-Agent": "fixture-agent"},
        )
        monkeypatch.setattr(context, "_client", client)
        return HiBobConnector(context), tenant, client

    return setup


async def test_listing_mapping_referer_and_windowed(transport):
    calls = []
    listing = json.loads((FIX / "listing.json").read_text())

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        # The tenant Referer is load-bearing (401 without it).
        assert request.headers["referer"] == "https://iren.careers.hibob.com/jobs"
        assert {"authorization", "cookie"}.isdisjoint(request.headers)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        # No count oracle: absence from this listing must never close jobs.
        assert not closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected is None and page.http_status == 200
        assert [p.external_id for p in page.postings] == [
            ID0,
            "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
        ]
        post = page.postings[0]
        assert isinstance(post, HiBobPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "hibob",
            "iren",
            "source-iren",
        )
        assert post.title == "Cloud Engineer"
        assert post.source_url == f"https://iren.careers.hibob.com/jobs/{ID0}"
        assert post.apply_urls == (post.source_url,)
        assert post.description_html == (
            "<p>Synthetic fixture description.</p>\n"
            "<p>Synthetic fixture responsibilities.</p>\n"
            "<p>Synthetic fixture requirements.</p>\n"
            "<p>Synthetic fixture benefits.</p>"
        )
        assert post.location_raw == "San Francisco, California"
        assert post.remote_raw == "hybrid"
        assert post.employment_type_raw == "Regular Employee"
        # Posted date and salary are unproven for this endpoint: stay null.
        assert post.posted_at_raw is None and post.salary_raw is None
        assert post.company_raw is None
        assert post.raw == listing["jobAdDetails"][0]
        # Detail bodies are inline: same object, no second request.
        assert await connector.fetch_detail(tenant, post) is post
    assert calls == ["https://iren.careers.hibob.com/api/job-ad"]


async def test_constructed_apply_url_and_remote(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "listing.json").read_bytes())
    )
    async with client:
        post = (await connector.list_page(tenant)).postings[1]
        assert post.apply_urls == (
            "https://iren.careers.hibob.com/jobs/aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
        )
        assert post.remote_raw == "remote"
        assert post.description_html == "<p>Synthetic fixture description two.</p>"


async def test_empty_listing_is_valid_but_not_closure_evidence(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes()), "emptyco"
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected is None
        assert not closure_eligible(connector.completeness)


async def test_redirect_is_not_an_empty_board(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(302, headers={"Location": "https://www.hibob.com/"}),
        "nosuchco",
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_tenant_isolation_and_cursor(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "listing.json").read_bytes())
    )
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
        {"jobAdDetails": {}},
        {"jobAdDetails": ["nope"]},
        {"jobAdDetails": [{"title": "No id", "description": "x"}]},
        {"jobAdDetails": [{"id": "not-a-uuid", "title": "X", "description": "x"}]},
        {"jobAdDetails": [{"id": ID0, "description": "x"}]},
        {"jobAdDetails": [{"id": ID0, "title": "X"}]},
        {"jobAdDetails": [{"id": ID0, "title": "X", "description": 42}]},
        {
            "jobAdDetails": [
                {"id": ID0, "title": "X", "description": "x", "workspaceType": "sometimes"}
            ]
        },
        {
            "jobAdDetails": [
                {"id": ID0, "title": "X", "description": "x", "site": 42}
            ]
        },
        {
            "jobAdDetails": [
                {
                    "id": ID0,
                    "title": "X",
                    "description": "x",
                    "applyUrl": "https://evil.test/jobs/" + ID0,
                }
            ]
        },
        {
            "jobAdDetails": [
                {"id": ID0, "title": "One", "description": "x"},
                {"id": ID0, "title": "Two", "description": "y"},
            ]
        },
    ],
)
async def test_malformed_listing_raises_parse_error(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_bad_json_raises_parse_error(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=b'{"jobAdDetails":')
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        (401, 1, "blocked"),
        (404, 1, "not_found"),
        (403, 1, "blocked"),
        # 429/5xx raise inside the context retry loop and are retried
        # under the shared policy (fixture max_attempts=2, zero waits);
        # after attempts exhaust the classified error stops the run —
        # the spec's "stop run on 429" behaviour.
        (429, 2, "rate_limited"),
        (500, 2, "transient"),
    ],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        assert request.headers["referer"] == "https://iren.careers.hibob.com/jobs"
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["iren.careers.hibob.com"] * attempts
