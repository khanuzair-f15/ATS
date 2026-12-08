"""Synthetic fixtures and MockTransport only. No board calls.

UltiPro is DOCUMENTED under U-D3: the shard hosts' robots.txt disallows
the JobBoardView search path, so live verification is deferred. These
tests exercise the full protocol against a permissive robots fixture and
prove the fail-closed gate against the captured disallow fixture.
"""

import copy
import json
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Completeness, Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.ultipro import UltiProConnector, UltiProPosting, discover_tenant
from jobindex.db.enums import RemoteStatus, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "ultipro"
HOST = "recruiting2.ultipro.com"
COMPANY = "NIP1000NIDP"
BOARD = "a8ead2d9-8ae2-9813-fea3-3350df0fbf21"
BASE = f"https://{HOST}/{COMPANY}/JobBoard/{BOARD}/"
SEARCH = BASE + "JobBoardView/LoadSearchResults"
JOB_ID = "1e8df350-babc-43fa-85e5-eb975d8317e1"


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE.rstrip("/"),
        BASE + f"OpportunityDetail?opportunityId={JOB_ID}",
        f"https://recruiting.ultipro.ca/{COMPANY}/JobBoard/{BOARD}/",
    ],
)
def test_discovery(url):
    tenant = discover_tenant(url)
    assert tenant.entry_url.endswith(f"/{COMPANY}/JobBoard/{BOARD}/")


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}/{COMPANY}/JobBoard/SearchJobs.aspx",
        f"https://{HOST}/{COMPANY}/JobBoard/not-a-guid/",
        f"https://evil-ultipro.com/{COMPANY}/JobBoard/{BOARD}/",
        f"https://{HOST}.evil.test/{COMPANY}/JobBoard/{BOARD}/",
        f"https://{HOST}@{COMPANY}/JobBoard/{BOARD}/",
        f"http://{HOST}/{COMPANY}/JobBoard/{BOARD}/",
        f"https://{HOST}:443/{COMPANY}/JobBoard/{BOARD}/",
        f"https://{HOST}/{COMPANY}/JobBoard/{BOARD}/extra",
        f"https://{HOST}/a%2Fb/JobBoard/{BOARD}/",
    ],
)
def test_reject_unsafe_or_legacy_urls(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler):
        tenant = discover_tenant(BASE)
        context = ConnectorContext(
            ConnectorConfig(
                "ultipro",
                tenant,
                "source-ultipro",
                max_attempts=3,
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
        return UltiProConnector(context), tenant, client

    return setup


def board_handler(pages, calls, robots="robots_allow.txt", detail="detail.html"):
    def handle(request):
        calls.append((request.method, str(request.url)))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, content=(FIX / robots).read_bytes())
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        if request.method == "POST":
            assert str(request.url) == SEARCH
            assert request.headers["x-requested-with"] == "XMLHttpRequest"
            body = json.loads(request.content)
            search = body["opportunitySearch"]
            assert search["Top"] == 50 and search["QueryString"] == ""
            assert search["OrderBy"][0]["PropertyName"] == "PostedDate"
            return httpx.Response(200, json=pages[search["Skip"]])
        assert request.url.path.endswith("/OpportunityDetail")
        return httpx.Response(200, content=(FIX / detail).read_bytes())

    return handle


async def test_listing_mapping_and_post_contract(transport):
    calls = []
    listing = json.loads((FIX / "listing.json").read_text())
    connector, tenant, client = transport(board_handler({0: listing}, calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        # FULL-capable oracle, closures gated on U-D3 route approval.
        assert connector.completeness is Completeness.WINDOWED
        assert not closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 3 and page.http_status == 200
        post = page.postings[0]
        assert isinstance(post, UltiProPosting)
        assert post.external_id == JOB_ID
        assert post.title == "Shipping Manager"
        assert post.location_raw == "Longview, Washington, United States"
        assert post.employment_type_raw == "Full-Time"
        assert post.posted_at_raw == "2026-12-02T15:35:02.338Z"
        assert post.company_raw is None  # not in payload
        assert post.description_html == ""  # detail-required
        url = BASE + f"OpportunityDetail?opportunityId={JOB_ID}"
        assert post.source_url == url and post.apply_urls == (url,)
        assert post.raw["RequisitionNumber"] == "SHIPP001334"
        assert connector.crawl_delay_s == 2.0
    assert calls == [("GET", f"https://{HOST}/robots.txt"), ("POST", SEARCH)]


async def test_joblocationtype_never_sets_remote(transport):
    listing = json.loads((FIX / "listing.json").read_text())
    connector, tenant, client = transport(board_handler({0: listing}, []))
    async with client:
        page = await connector.list_page(tenant)
    by_title = {p.title: p for p in page.postings}
    # JobLocationType=2 with an onsite location: never remote.
    onsite = by_title["Shipping Manager"]
    assert onsite.remote_raw is None
    assert normalize_posting(onsite).remote_status is not RemoteStatus.REMOTE
    # JobLocationType=1 but the title says Remote: text signal governs.
    remote = by_title["Remote Process Analyst"]
    assert remote.remote_raw is None and remote.location_raw is None
    assert normalize_posting(remote).remote_status is RemoteStatus.REMOTE
    assert remote.employment_type_raw == "Part-Time"


async def test_multi_page_totalcount_oracle(transport):
    pages = {
        0: json.loads((FIX / "listing_page1.json").read_text()),
        50: json.loads((FIX / "listing_page2.json").read_text()),
    }
    connector, tenant, client = transport(board_handler(pages, []))
    async with client:
        first = await connector.list_page(tenant)
        assert not first.is_last and first.next_cursor == "50"
        assert first.total_expected is None and len(first.postings) == 50
        second = await connector.list_page(tenant, first.next_cursor)
        assert second.is_last and second.total_expected == 60
        assert len(second.postings) == 10


async def test_robots_disallow_fails_closed_without_search(transport):
    calls = []
    listing = json.loads((FIX / "listing.json").read_text())
    connector, tenant, client = transport(
        board_handler({0: listing}, calls, robots="robots_disallow.txt")
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="robots-disallowed"):
            await connector.list_page(tenant)
    assert [c for c in calls if c[0] == "POST"] == []


async def test_empty_board_requires_totalcount_zero(transport):
    empty = json.loads((FIX / "empty.json").read_text())
    connector, tenant, client = transport(board_handler({0: empty}, []))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(totalCount=4),  # short page, oracle unreconciled
        lambda d: d.pop("totalCount"),
        lambda d: d.update(opportunities={}),
        lambda d: d["opportunities"].append(copy.deepcopy(d["opportunities"][0])),
        lambda d: d["opportunities"][0].update(JobLocationType="remote"),
        lambda d: d["opportunities"][0].pop("Title"),
    ],
)
async def test_incomplete_or_drifted_listing_closes_nothing(transport, mutate):
    listing = json.loads((FIX / "listing.json").read_text())
    mutate(listing)
    connector, tenant, client = transport(board_handler({0: listing}, []))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_totalcount_drift_across_pages(transport):
    page2 = json.loads((FIX / "listing_page2.json").read_text())
    page2["totalCount"] = 61
    pages = {0: json.loads((FIX / "listing_page1.json").read_text()), 50: page2}
    connector, tenant, client = transport(board_handler(pages, []))
    async with client:
        first = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError, match="totalCount changed"):
            await connector.list_page(tenant, first.next_cursor)


async def test_wrong_tenant_redirect_is_not_empty_board(transport):
    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, content=(FIX / "robots_allow.txt").read_bytes())
        return httpx.Response(302, headers={"Location": "https://www.ultipro.com/"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="redirected"):
            await connector.list_page(tenant)


async def test_post_is_single_attempt(transport):
    calls = []

    def handle(request):
        calls.append(request.method)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, content=(FIX / "robots_allow.txt").read_bytes())
        return httpx.Response(500)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError):
            await connector.list_page(tenant)
    assert calls.count("POST") == 1


async def test_detail_mapping(transport):
    listing = json.loads((FIX / "listing.json").read_text())
    connector, tenant, client = transport(board_handler({0: listing}, []))
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
    assert "Synthetic full description" in detail.description_html
    assert detail.salary_raw == "USD 120,168 - 180,481 / year"
    assert detail.updated_at_raw == "2026-12-03T10:00:00Z"
    assert detail.location_raw == "Longview, Washington, United States"


async def test_detail_missing_object_is_incomplete_detail(transport):
    listing = json.loads((FIX / "listing.json").read_text())
    connector, tenant, client = transport(
        board_handler({0: listing}, [], detail="detail_closed.html")
    )
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError, match="no embedded job object"):
            await connector.fetch_detail(tenant, page.postings[0])


async def test_detail_id_mismatch_rejected(transport):
    listing = json.loads((FIX / "listing.json").read_text())

    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, content=(FIX / "robots_allow.txt").read_bytes())
        if request.method == "POST":
            return httpx.Response(200, json=listing)
        body = (
            (FIX / "detail.html")
            .read_bytes()
            .replace(JOB_ID.encode(), b"99999999-9999-4999-8999-999999999999")
        )
        return httpx.Response(200, content=body)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError, match="does not name this posting"):
            await connector.fetch_detail(tenant, page.postings[0])


def test_contract_pins_envelope_and_marker():
    # A15 drift pins: envelope keys + detail marker are load-bearing.
    listing = json.loads((FIX / "listing.json").read_text())
    assert set(listing) == {"opportunities", "totalCount"}
    item = listing["opportunities"][0]
    for key in (
        "Id",
        "Title",
        "RequisitionNumber",
        "FullTime",
        "Locations",
        "PostedDate",
        "BriefDescription",
        "JobLocationType",
    ):
        assert key in item
    assert b"new US.Opportunity.CandidateOpportunityDetail(" in (FIX / "detail.html").read_bytes()
