"""Sanitized fixtures and MockTransport only. No public board calls."""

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
)
from jobindex.connectors.csod import CSODConnector, CSODPosting, discover_tenant
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "csod"
HOME = "https://acme.csod.com/ux/ats/careersite/1/home?c=acme"
CLOUD = "https://us-galaxy.api.csod.com/rec-job-search/external/jobs"


@pytest.mark.parametrize(
    "url",
    [HOME, "https://acme.csod.com/ux/ats/careersite/1/home/requisition/1000?c=acme"],
)
def test_discovery(url):
    tenant = discover_tenant(url)
    assert tenant.tenant_key == "acme:1:acme"
    assert tenant.entry_url == HOME


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.csod.com/",
        "https://acme.csod.com/ux/ats/careersite/1/home",
        "https://acme.csod.com/ux/ats/careersite/1/home?c=acme&c=acme",
        "https://acme.csod.com/ux/ats/careersite/x/home?c=acme",
        "https://Acme.csod.com/ux/ats/careersite/1/home?c=acme",
        "http://acme.csod.com/ux/ats/careersite/1/home?c=acme",
        "https://acme.csod.com.evil.test/ux/ats/careersite/1/home?c=acme",
        "https://acme.csod.com@evil.test/ux/ats/careersite/1/home?c=acme",
        "https://www.csod.com/ux/ats/careersite/1/home?c=acme",
        "https://acme.csod.com/ux/ats/careersite/1/home?c=acme#frag",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler):
        tenant = discover_tenant(HOME)
        context = ConnectorContext(
            ConnectorConfig(
                "csod",
                tenant,
                "source-acme",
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
        return CSODConnector(context), tenant, client

    return setup


def _home(name="home.html"):
    return httpx.Response(200, content=(FIX / name).read_bytes())


def _search(name):
    return httpx.Response(200, json=json.loads((FIX / name).read_text()))


async def test_listing_mapping_and_oracle(transport):
    calls = []

    def handle(request):
        calls.append((request.method, str(request.url)))
        if request.url.host == "acme.csod.com":
            # Bootstrap is a public read: no source credentials forwarded.
            assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
            return _home()
        assert str(request.url) == CLOUD
        assert request.headers["authorization"] == "Bearer fixture-jwt-not-a-real-token"
        assert request.headers["csod-accept-language"] == "en-US"
        body = json.loads(request.content)
        assert body == {
            "careerSiteId": 1,
            "careerSitePageId": 1,
            "pageNumber": 1,
            "pageSize": 25,
            "cultureId": 1,
            "cultureName": "en-US",
            "searchText": "",
        }
        return _search("search_page1.json")

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert closure_eligible(connector.completeness)
        assert page.total_expected == 3 and page.http_status == 200
        assert len(page.postings) == 3
        post = page.postings[0]
        assert isinstance(post, CSODPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "csod",
            "acme:1:acme",
            "source-acme",
        )
        assert post.external_id == "1000"
        assert post.title == "Fixture Role 0"
        assert post.source_url == (
            "https://acme.csod.com/ux/ats/careersite/1/home/requisition/1000?c=acme"
        )
        assert post.apply_urls == (post.source_url,)
        # Listing-inline description: present without any detail fetch.
        assert post.description_html == "Synthetic fixture description 0."
        assert post.location_raw == "Fixture City, DE"
        assert post.posted_at_raw == "12/1/2026"
        assert post.company_raw is None and post.employment_type_raw is None
        assert post.remote_raw is None and post.salary_raw is None
        assert post.updated_at_raw is None
        # The JWT never leaks into posting data (A24).
        assert "fixture-jwt" not in json.dumps(post.raw)
    assert calls == [("GET", HOME), ("POST", CLOUD)]


async def test_detail_is_zero_fetch_when_inline(transport):
    calls = []

    def handle(request):
        calls.append(str(request.url))
        return _home() if request.url.host == "acme.csod.com" else _search("search_page1.json")

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed is post
    assert calls == [HOME, CLOUD]


async def test_detail_fallback_only_when_description_missing(transport):
    listing = json.loads((FIX / "search_page1.json").read_text())
    listing["data"]["requisitions"][0]["externalDescription"] = ""
    calls = []

    def handle(request):
        calls.append(str(request.url))
        if request.url.path.endswith("/jobDetails"):
            return httpx.Response(200, json=json.loads((FIX / "detail.json").read_text()))
        return _home() if request.url.host == "acme.csod.com" else httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        assert post.description_html == ""
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.description_html == "Synthetic detail description."
    assert calls[-1].startswith(
        "https://acme.csod.com/services/x/job-requisition/v2/requisitions/1000/jobDetails"
    )


async def test_multipage_walk_reconciles(transport):
    def handle(request):
        if request.url.host == "acme.csod.com":
            return _home()
        page = json.loads(request.content)["pageNumber"]
        return _search(f"search_multipage{page}.json")

    connector, tenant, client = transport(handle)
    async with client:
        first = await connector.list_page(tenant)
        assert not first.is_last and first.next_cursor is not None
        assert first.total_expected == 30 and len(first.postings) == 25
        second = await connector.list_page(tenant, first.next_cursor)
        assert second.is_last and second.next_cursor is None
        assert second.total_expected == 30 and len(second.postings) == 5
        ids = {p.external_id for p in first.postings + second.postings}
        assert len(ids) == 30


async def test_totalcount_drift_is_incomplete(transport):
    drifted = json.loads((FIX / "search_multipage2.json").read_text())
    drifted["data"]["totalCount"] = 31

    def handle(request):
        if request.url.host == "acme.csod.com":
            return _home()
        page = json.loads(request.content)["pageNumber"]
        if page == 1:
            return _search("search_multipage1.json")
        return httpx.Response(200, json=drifted)

    connector, tenant, client = transport(handle)
    async with client:
        first = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError, match="drifted"):
            await connector.list_page(tenant, first.next_cursor)


async def test_duplicate_id_is_incomplete(transport):
    dup = json.loads((FIX / "search_page1.json").read_text())
    dup["data"]["requisitions"][1]["requisitionId"] = 1000

    def handle(request):
        if request.url.host == "acme.csod.com":
            return _home()
        return httpx.Response(200, json=dup)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="Duplicate"):
            await connector.list_page(tenant)


async def test_shortfall_is_incomplete(transport):
    short = json.loads((FIX / "search_page1.json").read_text())
    short["data"]["totalCount"] = 4

    def handle(request):
        if request.url.host == "acme.csod.com":
            return _home()
        if json.loads(request.content)["pageNumber"] == 1:
            return httpx.Response(200, json=short)
        return httpx.Response(
            200, json={"status": "Success", "data": {"totalCount": 4, "requisitions": []}}
        )

    connector, tenant, client = transport(handle)
    async with client:
        first = await connector.list_page(tenant)
        assert not first.is_last
        with pytest.raises(ConnectorParseError, match="stalled"):
            await connector.list_page(tenant, first.next_cursor)


async def test_validated_empty_board(transport):
    def handle(request):
        return _home() if request.url.host == "acme.csod.com" else _search("search_empty.json")

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


# --- Wrong-identifier traps (W1B-M3 / T1-T3) -------------------------------


async def test_missing_token_hard_fails_never_empty(transport):
    def handle(request):
        return _home("home_no_token.html")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="token missing"):
            await connector.list_page(tenant)


async def test_evil_cloud_base_rejected(transport):
    def handle(request):
        return _home("home_evil_cloud.html")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="cloud base"):
            await connector.list_page(tenant)


async def test_corp_mismatch_rejected(transport):
    def handle(request):
        return _home("home_corp_mismatch.html")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="corp mismatch"):
            await connector.list_page(tenant)


async def test_bootstrap_redirect_is_invalid_tenant(transport):
    def handle(request):
        return httpx.Response(302, headers={"Location": "https://www.csod.com/"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="invalid tenant"):
            await connector.list_page(tenant)


async def test_401_rebootstraps_once_then_succeeds(transport):
    calls = []

    def handle(request):
        calls.append((request.method, request.url.host))
        if request.url.host == "acme.csod.com":
            return _home()
        if calls.count(("POST", "us-galaxy.api.csod.com")) == 1:
            return httpx.Response(401, json={"message": "expired"})
        return _search("search_page1.json")

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 3
    assert calls == [
        ("GET", "acme.csod.com"),
        ("POST", "us-galaxy.api.csod.com"),
        ("GET", "acme.csod.com"),
        ("POST", "us-galaxy.api.csod.com"),
    ]


async def test_persistent_401_fails_closed(transport):
    def handle(request):
        if request.url.host == "acme.csod.com":
            return _home()
        return httpx.Response(401, json={"message": "expired"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPStatusError):
            await connector.list_page(tenant)


async def test_non_success_status_rejected(transport):
    bad = json.loads((FIX / "search_page1.json").read_text())
    bad["status"] = "Failure"

    def handle(request):
        return _home() if request.url.host == "acme.csod.com" else httpx.Response(200, json=bad)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="Success"):
            await connector.list_page(tenant)


async def test_invalid_cursor_rejected(transport):
    connector, tenant, client = transport(lambda r: _home())
    async with client:
        with pytest.raises(ValueError, match="cursor"):
            await connector.list_page(tenant, "v9.1.2.3.4.5")
