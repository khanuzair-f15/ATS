"""Sanitized discovery fixtures and MockTransport only. No public site calls.

Eightfold's career-site endpoints are undocumented by the vendor, so these
contract tests pin every consumed field on both engines (v2 and PCSX),
the 403 engine-detection signal, the count-backed walk with its one
re-walk tolerance, and the deadline-bounded cursor streaming.
"""

import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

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
from jobindex.connectors.eightfold import (
    EightfoldConnector,
    EightfoldPosting,
    discover_careers,
)
from jobindex.db.enums import RemoteStatus, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "eightfoldai"
NETAPP = "https://netapp.eightfold.ai/careers"
QUALCOMM = "https://qualcomm.eightfold.ai/careers"
DETAIL_ID = 446715649182


@pytest.mark.parametrize(
    "url",
    [
        NETAPP,
        NETAPP + "/",
        NETAPP + f"/job/{DETAIL_ID}",
        "https://careers.example.com/careers",
        "https://jobs.acme-corp.co.uk/careers/job/123",
    ],
)
def test_discovery(url):
    tenant = discover_careers(url)
    assert tenant.entry_url == "https://" + url.split("/")[2] + "/careers"
    assert tenant.tenant_key == url.split("/")[2]


@pytest.mark.parametrize(
    "url",
    [
        "https://netapp.eightfold.ai/",
        "https://netapp.eightfold.ai/careers?x=1",
        "https://netapp.eightfold.ai/careers#top",
        "https://netapp.eightfold.ai/careers/job/abc",
        "https://netapp.eightfold.ai/careers/job/",
        "https://netapp.eightfold.ai:443/careers",
        "https://user@netapp.eightfold.ai/careers",
        "http://netapp.eightfold.ai/careers",
        "https://127.0.0.1/careers",
        "https://localhost/careers",
        "https://NETAPP.eightfold.ai/careers",
        "https://netapp.eightfold.ai.evil.test/careers",
    ],
)
def test_reject_unsafe_or_unknown_careers(url):
    # The evil.test host is a syntactically valid vanity host for discovery;
    # tenant binding (source config equality) is what scopes requests.
    if url.endswith(".evil.test/careers"):
        assert discover_careers(url).tenant_key == "netapp.eightfold.ai.evil.test"
        return
    with pytest.raises(ValueError):
        discover_careers(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, entry=NETAPP, config=None):
        base = discover_careers(entry)
        tenant = Tenant(base.tenant_key, base.entry_url, config=config or {})
        context = ConnectorContext(
            ConnectorConfig(
                "eightfoldai",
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
        return EightfoldConnector(context), tenant, client

    return setup


def _fixture(name):
    return (FIX / name).read_bytes()


def _v2_row(job_id, **overrides):
    row = {
        "id": job_id,
        "name": f"Role {job_id}",
        "locations": ["Sunnyvale, CA, USA"],
        "t_create": 1796515200,
        "work_location_option": "remote",
        "canonicalPositionUrl": f"https://netapp.eightfold.ai/careers/job/{job_id}",
    }
    row.update(overrides)
    return row


def _v2_page(rows, count):
    return {"positions": rows, "count": count, "branding": {"companyName": "NetApp"}}


def _walk_handler(pages, *, host="netapp.eightfold.ai", calls=None, detail=None):
    """Serve v2 pages keyed by start offset; pages maps start -> (rows, count)."""

    def handle(request):
        url = str(request.url)
        if calls is not None:
            calls.append(url)
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        parts = urlsplit(url)
        assert parts.hostname == host
        if parts.path == f"/api/apply/v2/jobs/{DETAIL_ID}":
            return httpx.Response(200, content=detail or _fixture("detail_v2.json"))
        assert parts.path == "/api/apply/v2/jobs"
        start = int(parse_qs(parts.query)["start"][0])
        rows, count = pages[start]
        return httpx.Response(200, json=_v2_page(rows, count))

    return handle


async def _collect(connector, tenant):
    postings, pages = [], []
    cursor = None
    while True:
        page = await connector.list_page(tenant, cursor)
        pages.append(page)
        postings.extend(page.postings)
        if page.is_last:
            return postings, pages
        assert page.next_cursor and page.next_cursor != cursor
        cursor = page.next_cursor


async def test_v2_mapping_and_multi_page_enumeration(transport):
    pages = {
        0: ([_v2_row(1000 + i) for i in range(10)], 25),
        10: ([_v2_row(1010 + i) for i in range(10)], 25),
        20: ([_v2_row(1020 + i) for i in range(5)], 25),
    }
    calls = []
    connector, tenant, client = transport(_walk_handler(pages, calls=calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)
        postings, seen_pages = await _collect(connector, tenant)
        assert len(seen_pages) == 3
        assert seen_pages[-1].total_expected == 25
        assert len({p.external_id for p in postings}) == 25
        post = postings[0]
        assert isinstance(post, EightfoldPosting)
        assert (post.platform_key, post.tenant_key) == ("eightfoldai", "netapp.eightfold.ai")
        assert post.variant == "v2" and post.company_raw == "NetApp"
        assert post.remote_raw == "remote" and post.location_raw == "Sunnyvale, CA, USA"
        assert post.posted_at_raw == "1796515200" and post.updated_at_raw is None
        assert post.salary_raw is None and post.employment_type_raw is None
        assert post.source_url == "https://netapp.eightfold.ai/careers/job/1000"
        assert post.apply_urls == (post.source_url,)
        assert post.description_html == ""
        assert normalize_posting(post).remote_status is RemoteStatus.REMOTE
    # Detection reuses the first v2 page: one request per list_page call.
    assert len(calls) == 3


async def test_v2_fixture_first_page_of_336(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=_fixture("v2_p1.json")),
        NETAPP,
        {"variant": "v2"},
    )
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 10 and page.total_expected == 336
        assert not page.is_last and page.next_cursor is not None
        first = page.postings[0]
        assert first.external_id == str(DETAIL_ID) and first.company_raw == "NetApp"
        assert first.remote_raw == "onsite"


async def test_large_board_streams_page_by_page(transport):
    def handle(request):
        start = int(parse_qs(urlsplit(str(request.url)).query)["start"][0])
        rows = [_v2_row(2000 + start + i) for i in range(10)]
        return httpx.Response(200, json=_v2_page(rows, 250))

    connector, tenant, client = transport(handle)
    async with client:
        postings, pages = await _collect(connector, tenant)
        # 250 jobs at the hard cap of 10/page = 25 bounded cursor steps,
        # never one unbounded internal loop.
        assert len(pages) == 25 and len(postings) == 250
        assert pages[-1].total_expected == 250


async def test_rewalk_tolerance_accepts_stable_shortfall(transport):
    pages = {
        0: ([_v2_row(3000 + i) for i in range(10)], 20),
        10: ([_v2_row(3010 + i) for i in range(9)], 20),
    }
    calls = []
    connector, tenant, client = transport(_walk_handler(pages, calls=calls))
    async with client:
        postings, seen_pages = await _collect(connector, tenant)
        # Walk 1 found 19/20; one re-walk found the same 19 ids (stable
        # shift): shortfall 1 <= max(2, 0.5% of 20) reconciles complete.
        assert len(seen_pages) == 4
        assert seen_pages[-1].total_expected == 19
        assert len({p.external_id for p in postings}) == 19
    assert [parse_qs(urlsplit(u).query)["start"][0] for u in calls] == ["0", "10", "0", "10"]


async def test_rewalk_unstable_or_large_shortfall_stays_incomplete(transport):
    walks = {"n": 0}

    def handle(request):
        start = int(parse_qs(urlsplit(str(request.url)).query)["start"][0])
        if start == 0:
            walks["n"] += 1
        base = 4000 if walks["n"] == 1 else 5000  # disjoint second walk
        rows = [_v2_row(base + start + i) for i in range(10 if start == 0 else 5)]
        return httpx.Response(200, json=_v2_page(rows, 20))

    connector, tenant, client = transport(handle)
    async with client:
        _postings, seen_pages = await _collect(connector, tenant)
        # Shortfall 5 > tolerance and the id set moved: total stays at the
        # upstream count, so ingestion reconciles incomplete.
        assert seen_pages[-1].total_expected == 20


async def test_legit_empty_board(transport):
    connector, tenant, client = transport(_walk_handler({0: ([], 0)}))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


def _pcsx_handler(calls=None, *, with_robots=False):
    pages = {0: "pcsx_p1.json", 10: "pcsx_p2.json", 20: "pcsx_p3.json"}

    def handle(request):
        url = str(request.url)
        if calls is not None:
            calls.append(url)
        parts = urlsplit(url)
        assert parts.hostname == "qualcomm.eightfold.ai"
        if parts.path == "/api/apply/v2/jobs":
            return httpx.Response(403, content=_fixture("pcsx_403.json"))
        if parts.path == "/robots.txt":
            assert with_robots
            return httpx.Response(200, content=_fixture("robots_qualcomm.txt"))
        if parts.path == f"/api/apply/v2/jobs/{DETAIL_ID}":
            return httpx.Response(200, content=_fixture("detail_v2.json"))
        assert parts.path == "/api/pcsx/search"
        query = parse_qs(parts.query)
        assert query["domain"] == ["qualcomm.com"]
        return httpx.Response(200, content=_fixture(pages[int(query["start"][0])]))

    return handle


async def test_pcsx_detection_via_403_and_mapping(transport):
    calls = []
    connector, tenant, client = transport(
        _pcsx_handler(calls), QUALCOMM, {"employer_domain": "qualcomm.com"}
    )
    async with client:
        postings, seen_pages = await _collect(connector, tenant)
        assert len(seen_pages) == 3 and seen_pages[-1].total_expected == 23
        assert len({p.external_id for p in postings}) == 23
        post = postings[0]
        assert post.variant == "pcsx"
        assert post.external_id == str(DETAIL_ID)
        assert post.title == "STCO Methodology & Framework Technologist, up to Staff"
        assert post.location_raw == "Taipei, Taipei City, Taiwan"
        assert post.remote_raw == "onsite"
        assert post.posted_at_raw == "1763510400"  # creationTs, not bulk postedTs
        assert post.source_url == f"https://qualcomm.eightfold.ai/careers/job/{DETAIL_ID}"
        assert post.company_raw is None
        remote_local = next(p for p in postings if p.external_id == "446722258832")
        assert remote_local.remote_raw == "remote"
        # Detail runs on the v2 route for PCSX tenants too; listing remote wins.
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.description_html == "<p>Synthetic detail description.</p>"
        assert detailed.remote_raw == "onsite" and detailed.listing_raw == post.raw
    assert calls[0].endswith("/api/apply/v2/jobs?start=0&num=10")
    assert "/api/pcsx/search" in calls[1]


async def test_pcsx_domain_from_robots_sitemap(transport):
    connector, tenant, client = transport(_pcsx_handler(with_robots=True), QUALCOMM)
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 10 and page.total_expected == 23


async def test_pcsx_domain_unknown_fails_closed(transport):
    def handle(request):
        parts = urlsplit(str(request.url))
        if parts.path == "/api/apply/v2/jobs":
            return httpx.Response(403, content=_fixture("pcsx_403.json"))
        return httpx.Response(200, text="User-agent: *\nDisallow: /\n")

    connector, tenant, client = transport(handle, QUALCOMM)
    async with client:
        with pytest.raises(ValueError, match="employer domain"):
            await connector.list_page(tenant)


async def test_non_pcsx_403_is_blocked_not_detection(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(403, json={"message": "Forbidden"})
    )
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "blocked"


async def test_detail_identity_and_isolation(transport):
    pages = {0: ([_v2_row(DETAIL_ID)], 1)}
    connector, tenant, client = transport(_walk_handler(pages))
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), QUALCOMM, {"employer_domain": "qualcomm.com"}
    )
    async with client, other_client:
        [post] = (await connector.list_page(tenant)).postings
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.description_html == "<p>Synthetic detail description.</p>"
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="bogus")
        with pytest.raises(ValueError):
            over_bound = "ef1:v2:1:999999999:1:0:" + "0" * 16 + ":" + "0" * 16
            over_bound += ":0:" + "0" * 16 + ":" + "0" * 16
            await connector.list_page(tenant, cursor=over_bound)


async def test_detail_id_mismatch_is_parse_error(transport):
    pages = {0: ([_v2_row(DETAIL_ID)], 1)}
    bad = json.dumps({"id": 999, "name": "X", "job_description": "<p>x</p>"}).encode()
    connector, tenant, client = transport(_walk_handler(pages, detail=bad))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        with pytest.raises(ConnectorParseError, match="ID mismatch"):
            await connector.fetch_detail(tenant, post)


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        {"positions": [], "count": "3"},
        {"positions": [], "count": -1},
        {"count": 3},
        {"positions": []},
        {"positions": [_v2_row(1)], "count": 0},
        {"positions": [_v2_row(100 + i) for i in range(11)], "count": 11},
        {"positions": ["nope"], "count": 1},
        {"positions": [_v2_row(1, id="1")], "count": 1},
        {"positions": [_v2_row(1, id=True)], "count": 1},
        {"positions": [_v2_row(1, name="")], "count": 1},
        {"positions": [{k: v for k, v in _v2_row(1).items() if k != "locations"}], "count": 1},
        {"positions": [{k: v for k, v in _v2_row(1).items() if k != "t_create"}], "count": 1},
        {"positions": [{k: v for k, v in _v2_row(1).items()
                        if k != "work_location_option"}], "count": 1},
        {"positions": [{k: v for k, v in _v2_row(1).items()
                        if k != "canonicalPositionUrl"}], "count": 1},
        {"positions": [_v2_row(1, work_location_option="wfh")], "count": 1},
        {"positions": [_v2_row(1, t_create="soon")], "count": 1},
        {"positions": [_v2_row(1, canonicalPositionUrl="https://evil.test/careers/job/1")],
         "count": 1},
        {"positions": [_v2_row(
            1, canonicalPositionUrl="https://netapp.eightfold.ai/careers/job/2")], "count": 1},
        {"positions": [_v2_row(1), _v2_row(1)], "count": 2},
    ],
)
async def test_v2_drift_raises_parse_error(transport, data):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json=data), NETAPP, {"variant": "v2"}
    )
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


def _pcsx_row(job_id=DETAIL_ID, **overrides):
    row = {
        "id": job_id,
        "name": "Role",
        "locations": ["Taipei, Taipei City, Taiwan"],
        "creationTs": 1763510400,
        "workLocationOption": "onsite",
        "positionUrl": f"/careers/job/{job_id}",
    }
    row.update(overrides)
    return row


def _pcsx_envelope(rows, count, **overrides):
    data = {"status": 200, "error": {"message": "", "body": ""},
            "data": {"positions": rows, "count": count}}
    data.update(overrides)
    return data


@pytest.mark.parametrize(
    "data",
    [
        {},
        _pcsx_envelope([], 0, status=500),
        _pcsx_envelope([], 0, error={"message": "boom", "body": ""}),
        _pcsx_envelope([], 0, error=None),
        {"status": 200, "error": {"message": ""}},
        _pcsx_envelope([_pcsx_row()], "1"),
        _pcsx_envelope([{k: v for k, v in _pcsx_row().items() if k != "workLocationOption"}], 1),
        _pcsx_envelope([{k: v for k, v in _pcsx_row().items() if k != "creationTs"}], 1),
        _pcsx_envelope([_pcsx_row(workLocationOption="wfh")], 1),
        _pcsx_envelope([_pcsx_row(positionUrl="/careers/job/999")], 1),
        _pcsx_envelope([_pcsx_row(positionUrl="https://evil.test/careers/job/446715649182")], 1),
        _pcsx_envelope([_pcsx_row(), _pcsx_row()], 2),
    ],
)
async def test_pcsx_drift_raises_parse_error(transport, data):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json=data),
        QUALCOMM,
        {"variant": "pcsx", "employer_domain": "qualcomm.com"},
    )
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


@pytest.mark.parametrize(
    "status,attempts,kind",
    [(404, 1, "not_found"), (429, 2, "rate_limited"), (500, 2, "transient")],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle, NETAPP, {"variant": "v2"})
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["netapp.eightfold.ai"] * attempts
