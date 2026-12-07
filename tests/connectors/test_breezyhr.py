"""Synthetic fixtures and MockTransport only. No public board calls.

Fixture shapes were verified against a live public Breezy board on
2026-12-07; all committed values are synthetic (see fixtures/breezyhr/README.md).
"""

import json
from pathlib import Path

import httpx
import pytest
from tools.replay import ReplayTransport

from jobindex.connectors import breezyhr
from jobindex.connectors.base import Connector, RawPosting, closure_eligible
from jobindex.connectors.breezyhr import BreezyConnector, BreezyPosting, discover_tenant
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
    classify_error,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "breezyhr"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.mark.parametrize(
    "url",
    [
        "https://atlas.breezy.hr",
        "https://atlas.breezy.hr/",
        "https://atlas.breezy.hr/p/a1b2c3d4e5f6-senior-engineer",
        "https://atlas.breezy.hr/p/a1b2c3d4e5f6-senior-engineer/",
    ],
)
def test_discovery(url):
    tenant = discover_tenant(url)
    assert tenant.tenant_key == "atlas"
    assert tenant.entry_url == "https://atlas.breezy.hr/"


@pytest.mark.parametrize(
    "url",
    [
        "http://atlas.breezy.hr/",
        "https://atlas.breezy.hr.evil.test/",
        "https://atlas.breezy.hr@evil.test/",
        "https://atlas.breezy.hr:443/",
        "https://www.breezy.hr/",
        "https://api.breezy.hr/",
        "https://a.b.breezy.hr/",
        "https://Atlas.breezy.hr/",
        "https://atlas.breezy.hr/json",
        "https://atlas.breezy.hr/p/",
        "https://atlas.breezy.hr/?x=1",
        "https://atlas.breezy.hr/#x",
        "https://-atlas.breezy.hr/",
        "https://atlas-.breezy.hr/",
        "https://breezy.hr/",
        "atlas.breezy.hr",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, board="atlas"):
        tenant = discover_tenant(f"https://{board}.breezy.hr/")
        context = ConnectorContext(
            ConnectorConfig(
                "breezyhr",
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
        return BreezyConnector(context), tenant, client

    return setup


def _guarded(handler):
    def handle(request):
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        return handler(request)

    return handle


async def test_mapping_and_detail(transport):
    calls = []
    listing = json.loads((FIX / "atlas.json").read_text())
    detail_page = (FIX / "detail.html").read_bytes()

    def handle(request):
        calls.append(str(request.url))
        if request.url.path.startswith("/p/"):
            return httpx.Response(200, content=detail_page)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(_guarded(handle))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.platform_key == "breezyhr"
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 3 and page.http_status == 200
        assert [p.external_id for p in page.postings] == [
            "a1b2c3d4e5f6",
            "c3d4e5f6a7b8",
            "d4e5f6a7b8c9",
        ]
        post = page.postings[0]
        assert isinstance(post, BreezyPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "breezyhr",
            "atlas",
            "source-atlas",
        )
        assert post.title == "Senior Engineer"
        assert post.source_url == "https://atlas.breezy.hr/p/a1b2c3d4e5f6-senior-engineer"
        assert post.apply_urls == (post.source_url,)
        assert post.location_raw == "London, GB" and post.remote_raw is None
        assert post.employment_type_raw == "Full-Time"
        assert post.salary_raw == "£70,000 \u2013 £90,000 / year"
        assert post.company_raw == "Atlas"
        assert post.posted_at_raw == "2026-12-01T09:30:00.000Z" and post.updated_at_raw is None
        assert post.description_html == "" and post.raw == listing[0]
        remote = page.postings[1]
        assert remote.location_raw == "Remote" and remote.remote_raw == "Fully remote"
        assert remote.salary_raw is None and remote.employment_type_raw == "Part-Time"
        composed = page.postings[2]
        assert composed.location_raw == "Austin, Texas, United States"
        assert composed.salary_raw == "$60 \u2013 $75 / hour"
        assert (await connector.list_page(tenant)).postings == page.postings
        detail = await connector.fetch_detail(tenant, post)
        assert detail.description_html == "Senior Engineer<br>Build systems<br>Ship safely"
        assert "Fallback" not in detail.description_html
        # Listing values win over JSON-LD duplicates; identity is preserved.
        assert detail.employment_type_raw == "Full-Time"
        assert detail.posted_at_raw == post.posted_at_raw
        assert detail.external_id == post.external_id and detail.raw == post.raw
    assert calls == ["https://atlas.breezy.hr/json"] * 2 + [
        "https://atlas.breezy.hr/p/a1b2c3d4e5f6-senior-engineer"
    ]


async def test_beacon_variants_and_div_fallback(transport):
    listing = json.loads((FIX / "beacon.json").read_text())

    def handle(request):
        if request.url.path.startswith("/p/"):
            return httpx.Response(200, content=(FIX / "detail_div.html").read_bytes())
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(_guarded(handle), "beacon")
    async with client:
        page = await connector.list_page(tenant)
        designer, intern = page.postings
        assert designer.external_id == "b2c3d4e5f6a7-designer"
        assert designer.friendly_id == "b2c3d4e5f6a7-designer"
        assert designer.source_url == "https://beacon.breezy.hr/p/b2c3d4e5f6a7-designer"
        assert designer.title == "Designer" and designer.description_html == "Design things"
        assert designer.location_raw is None and designer.employment_type_raw is None
        assert designer.company_raw is None and designer.salary_raw is None
        assert intern.location_raw == "Berlin, DE" and intern.employment_type_raw == "Internship"
        assert intern.company_raw == "Beacon" and intern.salary_raw is None
        assert intern.raw["salary"] == {
            "currency": "EUR",
            "from": 2000,
            "period": "month",
            "to": 2500,
        }
        assert intern.updated_at_raw == "2026-12-02T10:00:00.000Z"
        detail = await connector.fetch_detail(tenant, designer)
        assert detail.description_html == "Div only description<br>One<br>Two"
        assert detail.posted_at_raw == designer.posted_at_raw


async def test_detail_fills_missing_fields(transport):
    listing = [{"friendly_id": "b2c3d4e5f6a7-designer", "title": "Designer"}]
    ld = {
        "@type": "JobPosting",
        "url": "https://beacon.breezy.hr/p/b2c3d4e5f6a7-designer?source=GoogleJobs",
        "title": "Designer",
        "description": "<p>Design things</p>",
        "datePosted": "2026-11-20",
        "employmentType": "FULL_TIME",
        "jobLocationType": "TELECOMMUTE",
        "hiringOrganization": {"@type": "Organization", "name": "Beacon"},
        "jobLocation": {
            "@type": "Place",
            "address": {
                "@type": "PostalAddress",
                "addressLocality": "Berlin",
                "addressRegion": "Berlin",
                "addressCountry": "DE",
            },
        },
    }
    page_html = (
        f'<html><head><script type="application/ld+json">{json.dumps(ld)}</script>'
        "</head><body></body></html>"
    )

    def handle(request):
        if request.url.path.startswith("/p/"):
            return httpx.Response(200, content=page_html.encode())
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(_guarded(handle), "beacon")
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        detail = await connector.fetch_detail(tenant, post)
        assert detail.description_html == "Design things"
        assert detail.posted_at_raw == "2026-11-20"
        assert detail.employment_type_raw == "FULL_TIME"
        assert detail.remote_raw == "Remote"
        assert detail.company_raw == "Beacon"
        assert detail.location_raw == "Berlin, Berlin, DE"


async def test_detail_json_body_and_slug_drift(transport):
    listing = json.loads((FIX / "atlas.json").read_text())

    def handle(request):
        if request.url.path.startswith("/p/"):
            return httpx.Response(
                200, json={"id": "a1b2c3d4e5f6", "description": "<p>Hi there</p>"}
            )
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(_guarded(handle))
    async with client:
        [post, *_] = (await connector.list_page(tenant)).postings
        assert (await connector.fetch_detail(tenant, post)).description_html == "Hi there"

    drift_ld = {
        "@type": "JobPosting",
        "url": "https://atlas.breezy.hr/p/a1b2c3d4e5f6-renamed-role",
        "description": "<p>Renamed</p>",
    }
    drift_page = (
        f'<html><head><script type="application/ld+json">{json.dumps(drift_ld)}</script>'
        "</head><body></body></html>"
    )

    def drift(request):
        if request.url.path.startswith("/p/"):
            return httpx.Response(200, content=drift_page.encode())
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(_guarded(drift))
    async with client:
        [post, *_] = (await connector.list_page(tenant)).postings
        assert (await connector.fetch_detail(tenant, post)).description_html == "Renamed"


async def test_detail_rejects_mismatch_missing_and_oversize(transport, monkeypatch):
    listing = json.loads((FIX / "atlas.json").read_text())
    mismatch_ld = {
        "@type": "JobPosting",
        "url": "https://atlas.breezy.hr/p/ffff0000ffff-other-role",
        "description": "<p>Other</p>",
    }
    pages = iter(
        [
            (
                f'<html><head><script type="application/ld+json">{json.dumps(mismatch_ld)}'
                "</script></head><body></body></html>"
            ).encode(),
            b"<html><body><p>nothing</p></body></html>",
            (FIX / "detail.html").read_bytes(),
        ]
    )

    def handle(request):
        if request.url.path.startswith("/p/"):
            return httpx.Response(200, content=next(pages))
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(_guarded(handle))
    async with client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ConnectorParseError, match="mismatch"):
            await connector.fetch_detail(tenant, post)
        with pytest.raises(ConnectorParseError, match="no description"):
            await connector.fetch_detail(tenant, post)
        monkeypatch.setattr(breezyhr, "_MAX_DETAIL_BYTES", 10)
        with pytest.raises(ConnectorParseError, match="too large"):
            await connector.fetch_detail(tenant, post)


async def test_board_isolation(transport):
    beacon = json.loads((FIX / "beacon.json").read_text())
    connector, tenant, client = transport(
        _guarded(lambda r: httpx.Response(200, json=beacon)), "beacon"
    )
    other, atlas, other_client = transport(lambda r: pytest.fail("unexpected request"))
    async with client, other_client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.fetch_detail(atlas, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await other.list_page(atlas, cursor="1")
        plain = RawPosting(
            external_id=post.external_id,
            title=post.title,
            source_url=post.source_url,
            apply_urls=post.apply_urls,
        )
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, plain)


@pytest.mark.parametrize(
    "data",
    [
        {},
        "jobs",
        [42],
        [{}],
        [{"id": "a1b2c3d4e5f6"}],
        [{"id": "a1b2c3d4e5f6", "name": 7}],
        [{"id": ["a"], "name": "X"}],
        [{"id": "a1b2c3d4e5f6", "name": "X", "url": "https://evil.test/p/a1b2c3d4e5f6-x"}],
        [
            {
                "id": "a1b2c3d4e5f6",
                "name": "X",
                "url": "https://beacon.breezy.hr/p/a1b2c3d4e5f6-x",
            }
        ],
        [
            {
                "id": "a1b2c3d4e5f6",
                "name": "X",
                "url": "https://atlas.breezy.hr/p/b2c3d4e5f6a7-x",
            }
        ],
        [
            {
                "id": "a1b2c3d4e5f6",
                "name": "X",
                "url": "https://atlas.breezy.hr/p/a1b2c3d4e5f6-x",
                "location": 5,
            }
        ],
        [
            {
                "id": "a1b2c3d4e5f6",
                "name": "X",
                "url": "https://atlas.breezy.hr/p/a1b2c3d4e5f6-x",
                "published_date": 5,
            }
        ],
        [
            {
                "id": "a1b2c3d4e5f6",
                "name": "X",
                "url": "https://atlas.breezy.hr/p/a1b2c3d4e5f6-x",
                "location": {"is_remote": "yes"},
            }
        ],
        [
            {"id": "a1b2c3d4e5f6", "name": "X", "url": "https://atlas.breezy.hr/p/a1b2c3d4e5f6-x"},
            {"id": "a1b2c3d4e5f6", "name": "Y", "url": "https://atlas.breezy.hr/p/a1b2c3d4e5f6-x"},
        ],
    ],
)
async def test_malformed_listing_never_returns_closure_evidence(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_empty_board_and_identical_duplicates(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=[]))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.total_expected == 0 and page.is_last

    item = {
        "id": "a1b2c3d4e5f6",
        "name": "X",
        "url": "https://atlas.breezy.hr/p/a1b2c3d4e5f6-x",
    }
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=[item, item]))
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 1 and page.total_expected == 2


async def test_malformed_json(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'[{"id":'))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        # Breezy answers 403 for a subdomain with no board: blocked, never empty.
        (403, 1, "blocked"),
        (404, 1, "not_found"),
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
        assert calls == ["atlas.breezy.hr"] * attempts


async def test_replay_fixture_through_connector():
    case = FIX / "atlas_list"
    request = json.loads((case / "request.json").read_bytes())
    manifest = json.loads((case / "manifest.json").read_bytes())
    assert manifest["platform_key"] == "breezyhr" and manifest["fixture_kind"]
    tenant = discover_tenant("https://atlas.breezy.hr/")
    context = ConnectorContext(ConnectorConfig("breezyhr", tenant, "atlas", max_attempts=1))
    transport = ReplayTransport(FIXTURES)
    async with httpx.AsyncClient(transport=transport, headers=request["headers"]) as client:
        context._client = client
        connector = BreezyConnector(context)
        page = await connector.list_page(tenant)
        assert await connector.list_page(tenant) == page
    assert client.is_closed
    assert page.is_last and page.total_expected == 3 and len(page.postings) == 3
    assert {p.external_id for p in page.postings} == {
        "a1b2c3d4e5f6",
        "c3d4e5f6a7b8",
        "d4e5f6a7b8c9",
    }
    assert all(isinstance(p, BreezyPosting) and p.source_id == "atlas" for p in page.postings)
