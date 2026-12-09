"""Live-shape-derived fixtures and MockTransport only. No public site calls."""

import gzip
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
)
from jobindex.connectors.sapsuccessfactors import (
    DEP_C_16,
    PLATFORM_RATE_CAP_PER_MIN,
    SapSuccessFactorsConnector,
    SapSuccessFactorsPosting,
    discover_tenant,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "sapsuccessfactors"
HOST = "example.jobs.hr.cloud.sap"
ORIGIN = f"https://{HOST}"


def _bytes(name: str) -> bytes:
    return (FIX / name).read_bytes()


@pytest.mark.parametrize(
    "url",
    [
        f"{ORIGIN}",
        f"{ORIGIN}/",
        f"{ORIGIN}/search/",
        f"{ORIGIN}/job/Guelph-Lecturer/1001/",
        f"{ORIGIN}/job/CSB-Lecturer/2001-en_US/",
        "https://jobs.example.com/",
        "https://example.successfactors.eu/search/",
    ],
)
def test_discovery(url):
    tenant = discover_tenant(url)
    host = url.split("/")[2]
    assert tenant.tenant_key == host
    assert tenant.entry_url == f"https://{host}/"


@pytest.mark.parametrize(
    "url",
    [
        "http://example.jobs.hr.cloud.sap/",
        "https://user@example.jobs.hr.cloud.sap/",
        "https://example.jobs.hr.cloud.sap:8443/",
        "https://example.jobs.hr.cloud.sap/?q=1",
        "https://example.jobs.hr.cloud.sap/#frag",
        "https://127.0.0.1/",
        "https://example.jobs.hr.cloud.sap/services/recruiting/v1/jobs",
        "https://example.jobs.hr.cloud.sap/job/onlyslug/",
        "https://example.jobs.hr.cloud.sap/job/slug/abc/",
        "https://EXAMPLE.jobs.hr.cloud.sap/",
        "https://example.jobs.hr.cloud.sap\\evil",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, config=None):
        base = discover_tenant(f"{ORIGIN}/")
        tenant = Tenant(base.tenant_key, base.entry_url, config=config or {})
        context = ConnectorContext(
            ConnectorConfig(
                "sapsuccessfactors",
                tenant,
                "source-sf",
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
        return SapSuccessFactorsConnector(context), tenant, client

    return setup


def _handler(calls, *, robots="robots_allow.txt", search="search.html",
             tiles=None, csb=None, detail="detail.html", gzip_tiles=False):
    """tiles: {startrow: fixture}; csb: {(locale,page): fixture-or-status}."""
    if tiles is None:
        tiles = {0: "tiles_p0.html", 2: "tiles_p1.html", 3: "tiles_empty.html"}
    csb = csb or {}

    def handle(request):
        url = str(request.url)
        calls.append((request.method, url, dict(request.headers), request.content))
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        if path == "/robots.txt":
            if isinstance(robots, int):
                return httpx.Response(robots, content=b"robots unavailable")
            return httpx.Response(200, content=_bytes(robots))
        if path == "/search/":
            if isinstance(search, int):
                return httpx.Response(search, content=b"no search")
            return httpx.Response(200, content=_bytes(search))
        if path == "/tile-search-results/":
            startrow = int(request.url.params.get("startrow", "0"))
            name = tiles.get(startrow, "tiles_empty.html")
            body = _bytes(name)
            if gzip_tiles:
                return httpx.Response(
                    200, content=gzip.compress(body),
                    headers={"Content-Encoding": "gzip"},
                )
            return httpx.Response(200, content=body)
        if path == "/services/recruiting/v1/jobs":
            assert request.method == "POST"
            payload = json.loads(request.content)
            key = (payload["locale"], payload["pageNumber"])
            assert key in csb, f"unexpected CSB call {key}"
            value = csb[key]
            if isinstance(value, int):
                return httpx.Response(value, content=b"csb failure")
            return httpx.Response(200, content=_bytes(value),
                                    headers={"Content-Type": "application/json"})
        if path.startswith("/job/"):
            return httpx.Response(200, content=_bytes(detail))
        raise AssertionError(f"unexpected URL {url}")

    return handle


async def _walk(connector, tenant):
    postings = []
    pages = []
    cursor = None
    for _ in range(50):
        page = await connector.list_page(tenant, cursor=cursor)
        pages.append(page)
        postings.extend(page.postings)
        if page.is_last:
            return pages, postings
        assert page.next_cursor is not None
        cursor = page.next_cursor
    raise AssertionError("walk did not terminate")


async def test_rmk_full_walk(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.platform_key == "sapsuccessfactors"
        assert connector.transport is TransportClass.HTML
        assert closure_eligible(connector.completeness)
        assert len(DEP_C_16) == 10
        assert PLATFORM_RATE_CAP_PER_MIN == 25
        pages, postings = await _walk(connector, tenant)
        assert [len(p.postings) for p in pages] == [2, 1, 0]
        assert pages[-1].is_last and pages[-1].total_expected == 3
        assert pages[-1].http_status == 200
        assert [p.external_id for p in postings] == ["1001", "1002", "1003"]
        first = postings[0]
        assert isinstance(first, SapSuccessFactorsPosting)
        assert (first.platform_key, first.tenant_key, first.source_id) == (
            "sapsuccessfactors", HOST, "source-sf",
        )
        assert first.title == "Lecturer in Biology"
        assert first.source_url == f"{ORIGIN}/job/Guelph-Lecturer-in-Biology-ON-N1G-2W1/1001/"
        assert first.apply_urls == (first.source_url,)
        assert first.location_raw == "Guelph, ON, CA, N1G 2W1"
        assert first.raw["requisition_id"] == "3253"
        assert first.raw["_sor"] == {
            "platform": "sapsuccessfactors",
            "requisition_id": "3253",
            "career_job_req_id": "3253",
            "identity_basis": "requisition-id",
            "sor": "downstream-occurrence",
        }
        assert postings[1].raw == {}  # no requisition on tile 1002
        tile_calls = [u for m, u, _h, _b in calls if "tile-search-results" in u]
        assert tile_calls == [
            f"{ORIGIN}/tile-search-results/?startrow=0",
            f"{ORIGIN}/tile-search-results/?startrow=2",
            f"{ORIGIN}/tile-search-results/?startrow=3",
        ]
        assert not [c for c in calls if c[0] == "POST"]


async def test_rmk_mismatch_rewalks_then_incomplete(transport):
    calls = []
    search = _bytes("search.html").replace(b"of 3 Jobs", b"of 5 Jobs")
    handler = _handler(calls)
    base_handle = handler

    def handle(request):
        if request.url.path == "/search/":
            calls.append((request.method, str(request.url), dict(request.headers), b""))
            return httpx.Response(200, content=search)
        return base_handle(request)

    connector, tenant, client = transport(handle)
    async with client:
        pages, postings = await _walk(connector, tenant)
        assert pages[-1].is_last and pages[-1].total_expected == 5
        assert {p.external_id for p in postings} == {"1001", "1002", "1003"}
        starts = [u for _m, u, _h, _b in calls if u.endswith("startrow=0")]
        assert len(starts) == 2  # one re-walk


async def test_rmk_no_total_indeterminate(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, search="search_no_total.html"))
    async with client:
        with pytest.raises(ConnectorParseError, match="indeterminate"):
            await _walk(connector, tenant)


async def test_rmk_empty_board_stated_zero(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(calls, search="search_zero.html", tiles={0: "tiles_empty.html"})
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_rmk_empty_verified_without_total(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(calls, robots="robots_no_services.txt", search="search_no_total.html",
                 tiles={0: "tiles_empty.html"}),
        config={"empty_verified": True},
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0
    # Without the onboarding verification the same board is indeterminate.
    calls2 = []
    connector, tenant, client = transport(
        _handler(calls2, robots="robots_no_services.txt", search="search_no_total.html",
                 tiles={0: "tiles_empty.html"})
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="indeterminate"):
            await connector.list_page(tenant)


async def test_t1_wrong_host_shell(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(calls, robots="robots_no_services.txt", search="search_shell.html",
                 tiles={0: "tiles_empty.html"})
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="invalid"):
            await connector.list_page(tenant)


async def test_t3_tiles_unparseable(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, tiles={0: "tiles_unparseable.html"}))
    async with client:
        with pytest.raises(ConnectorParseError, match="no parseable"):
            await connector.list_page(tenant)


async def test_tile_missing_data_url_drift(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, tiles={0: "tiles_bad.html"}))
    async with client:
        with pytest.raises(ConnectorParseError, match="data-url"):
            await connector.list_page(tenant)


async def test_duplicate_id_drift_incomplete(transport):
    calls = []
    search = _bytes("search.html").replace(b"of 3 Jobs", b"of 2 Jobs")
    base_handle = _handler(calls, tiles={0: "tiles_dup.html", 2: "tiles_empty.html"})

    def handle(request):
        if request.url.path == "/search/":
            calls.append((request.method, str(request.url), dict(request.headers), b""))
            return httpx.Response(200, content=search)
        return base_handle(request)

    connector, tenant, client = transport(handle)
    async with client:
        pages, postings = await _walk(connector, tenant)
        assert pages[-1].is_last and pages[-1].total_expected == 2
        assert {p.external_id for p in postings} == {"1001"}  # distinct 1 < 2: unmet


async def test_robots_disallow_services_never_posts(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, robots="robots_no_services.txt"))
    async with client:
        pages, _postings = await _walk(connector, tenant)
        assert pages[-1].total_expected == 3
    assert not [c for c in calls if c[0] == "POST"]
    assert not [c for c in calls if "/services/" in c[1]]


async def test_robots_disallow_tiles_and_csb_fails_closed(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, robots="robots_no_tiles_no_csb.txt"))
    async with client:
        with pytest.raises(ConnectorParseError, match="fail closed"):
            await connector.list_page(tenant)
    assert [c[1] for c in calls] == [f"{ORIGIN}/robots.txt"] or all(
        "tile-search-results" not in c[1] and "/services/" not in c[1] for c in calls
    )


async def test_robots_disallow_job_fails_closed(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, robots="robots_no_job.txt"))
    async with client:
        with pytest.raises(ConnectorParseError, match="robots-disallowed"):
            await connector.list_page(tenant)


async def test_robots_404_no_restrictions(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, robots=404))
    async with client:
        pages, _postings = await _walk(connector, tenant)
        assert pages[-1].total_expected == 3


async def test_robots_500_fails_closed(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, robots=500))
    async with client:
        with pytest.raises(ConnectorParseError, match="fail closed"):
            await connector.list_page(tenant)


async def test_csb_two_locale_walk_full(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(calls, search="search_no_total_locales.html", tiles={0: "tiles_empty.html"},
                 csb={("en_US", 0): "csb_en_p0.json", ("en_US", 1): "csb_en_p1.json",
                      ("fr_CA", 0): "csb_fr_p0.json"})
    )
    async with client:
        pages, postings = await _walk(connector, tenant)
        assert pages[-1].is_last and pages[-1].total_expected == 4
        assert [p.external_id for p in postings] == ["2001", "2002", "2003", "2004"]
        first = postings[0]
        assert first.title == "CSB Lecturer"
        assert first.source_url == f"{ORIGIN}/job/CSB-Lecturer/2001-en_US/"
        assert first.apply_urls == (first.source_url,)
        assert first.location_raw == "Guelph, ON"
        assert first.posted_at_raw == "12/04/2026"
        assert postings[3].source_url == f"{ORIGIN}/job/Charge-de-cours/2004-fr_CA/"
        posts = [c for c in calls if c[0] == "POST"]
        assert len(posts) == 3
        body = json.loads(posts[0][3])
        assert body == {"locale": "en_US", "pageNumber": 0, "keywords": "",
                        "location": "", "facetFilters": {}}


async def test_csb_cross_locale_duplicate_incomplete(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(calls, search="search_no_total_locales.html", tiles={0: "tiles_empty.html"},
                 csb={("en_US", 0): "csb_en_p0.json", ("en_US", 1): "csb_en_p1.json",
                      ("fr_CA", 0): "csb_fr_dup.json"})
    )
    async with client:
        pages, postings = await _walk(connector, tenant)
        assert pages[-1].is_last and pages[-1].total_expected == 4
        assert {p.external_id for p in postings} == {"2001", "2002", "2003"}  # 3 < 4: unmet


async def test_csb_totaljobs_drift_rewalks_locale(transport):
    calls = []
    drift_p1 = json.dumps({"totalJobs": 4, "jobSearchResult": [
        {"id": 2003, "unifiedStandardTitle": "CSB Manager", "urlTitle": "CSB-Manager",
         "jobLocationShort": ["Ottawa, ON"], "unifiedStandardStart": "12/06/2026"}]}).encode()
    rewalk_p0 = json.dumps({"totalJobs": 4, "jobSearchResult": [
        {"id": 2001, "unifiedStandardTitle": "CSB Lecturer", "urlTitle": "CSB-Lecturer",
         "jobLocationShort": ["Guelph, ON"], "unifiedStandardStart": "12/04/2026"},
        {"id": 2002, "unifiedStandardTitle": "CSB Assistant", "urlTitle": "CSB-Assistant",
         "jobLocationShort": ["Toronto, ON"], "unifiedStandardStart": "12/05/2026"}]}).encode()
    rewalk_p1 = json.dumps({"totalJobs": 4, "jobSearchResult": [
        {"id": 2003, "unifiedStandardTitle": "CSB Manager", "urlTitle": "CSB-Manager",
         "jobLocationShort": ["Ottawa, ON"], "unifiedStandardStart": "12/06/2026"},
        {"id": 2005, "unifiedStandardTitle": "CSB Analyst", "urlTitle": "CSB-Analyst",
         "jobLocationShort": ["Guelph, ON"], "unifiedStandardStart": "12/07/2026"}]}).encode()
    sequence = [drift_p1, rewalk_p0, rewalk_p1]
    base_handle = _handler(calls, search="search_no_total.html", tiles={0: "tiles_empty.html"},
                           csb={("en_US", 0): "csb_en_p0.json"})

    def handle(request):
        if request.url.path == "/services/recruiting/v1/jobs":
            payload = json.loads(request.content)
            calls.append((request.method, str(request.url), dict(request.headers), request.content))
            if payload["pageNumber"] == 0 and len([c for c in calls if c[0] == "POST"]) == 1:
                return httpx.Response(200, content=_bytes("csb_en_p0.json"))
            return httpx.Response(200, content=sequence.pop(0))
        return base_handle(request)

    connector, tenant, client = transport(handle, config={"locales": ["en_US"]})
    async with client:
        pages, postings = await _walk(connector, tenant)
        assert pages[-1].is_last and pages[-1].total_expected == 4
        assert {p.external_id for p in postings} == {"2001", "2002", "2003", "2005"}
        assert len([c for c in calls if c[0] == "POST"]) == 4  # p0, drift p1, rewalk p0+p1


async def test_csb_post_single_attempt_on_500(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(calls, search="search_no_total_locales.html", tiles={0: "tiles_empty.html"},
                 csb={("en_US", 0): 500})
    )
    async with client:
        with pytest.raises(httpx.HTTPError):
            await connector.list_page(tenant)
    assert len([c for c in calls if c[0] == "POST"]) == 1


async def test_csb_missing_totaljobs_drift(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(calls, search="search_no_total_locales.html", tiles={0: "tiles_empty.html"},
                 csb={("en_US", 0): "csb_bad.json"})
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="totalJobs"):
            await connector.list_page(tenant)


async def test_csb_no_locales_indeterminate(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(calls, search="search_no_total.html", tiles={0: "tiles_empty.html"})
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="indeterminate"):
            await connector.list_page(tenant)
    assert not [c for c in calls if c[0] == "POST"]


async def test_detail_microdata_mapping(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        _pages, postings = await _walk(connector, tenant)
        detail = await connector.fetch_detail(tenant, postings[0])
        assert detail.title == "Lecturer in Biology"
        assert "Teach undergraduate biology" in detail.description_html
        assert detail.posted_at_raw == "Fri Dec 04 00:00:00 UTC 2026"
        assert detail.company_raw == "Example University"
        assert detail.location_raw == "Guelph, ON, CA, N1G 2W1"
        assert detail.apply_urls == (postings[0].source_url,)
        assert detail.raw["requisition_id"] == "3253"
        assert detail.raw["_sor"]["identity_basis"] == "requisition-id"
        assert not [c for c in calls if "talentcommunity" in c[1]]


async def test_detail_jobdisplay_fallback(transport):
    calls = []
    body = _bytes("detail.html").replace(b'itemprop="description"', b'data-x="description"')
    base_handle = _handler(calls)

    def handle(request):
        if request.url.path.startswith("/job/"):
            calls.append((request.method, str(request.url), dict(request.headers), b""))
            return httpx.Response(200, content=body)
        return base_handle(request)

    connector, tenant, client = transport(handle)
    async with client:
        _pages, postings = await _walk(connector, tenant)
        detail = await connector.fetch_detail(tenant, postings[0])
        assert "Teach undergraduate biology" in detail.description_html


async def test_detail_missing_microdata_drift(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, detail="detail_no_microdata.html"))
    async with client:
        _pages, postings = await _walk(connector, tenant)
        with pytest.raises(ConnectorParseError, match="JobPosting"):
            await connector.fetch_detail(tenant, postings[0])


async def test_detail_identity_mismatch(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        _pages, _postings = await _walk(connector, tenant)
        foreign = SapSuccessFactorsPosting(
            external_id="1001", title="x",
            source_url=f"{ORIGIN}/job/X/1001/", apply_urls=(),
            tenant_key="other.example.com", source_id="source-other",
        )
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)
        mismatched = SapSuccessFactorsPosting(
            external_id="9999", title="x",
            source_url=f"{ORIGIN}/job/X/1001/", apply_urls=(),
            tenant_key=HOST, source_id="source-sf",
        )
        with pytest.raises(ValueError, match="does not name"):
            await connector.fetch_detail(tenant, mismatched)


async def test_gzip_tiles_round_trip(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls, gzip_tiles=True))
    async with client:
        pages, postings = await _walk(connector, tenant)
        assert pages[-1].total_expected == 3
        assert [p.external_id for p in postings] == ["1001", "1002", "1003"]


async def test_cursor_tamper_rejected(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        for bad in ["sf1:garbage", "xx", "sf1:{}", 'sf1:{"v":1,"route":"rmk"}',
                    'sf1:{"v":2,"route":"rmk"}']:
            with pytest.raises(ValueError, match="cursor"):
                await connector.list_page(tenant, cursor=bad)


async def test_config_validation(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls), config={"locales": ["english"]})
    async with client:
        with pytest.raises(ValueError, match="locales"):
            await connector.list_page(tenant)


async def test_rmk_beyond_end_wrap_terminal(transport):
    """Live shape (uoguelph 2026-12-09): startrow >= total wraps to the
    first tiles instead of returning an empty fragment."""
    calls = []
    connector, tenant, client = transport(
        _handler(calls, tiles={0: "tiles_p0.html", 2: "tiles_p1.html", 3: "tiles_wrap.html"})
    )
    async with client:
        pages, postings = await _walk(connector, tenant)
        assert [len(p.postings) for p in pages] == [2, 1, 1]
        assert pages[-1].is_last and pages[-1].total_expected == 3
        assert {p.external_id for p in postings} == {"1001", "1002", "1003"}
        starts = [u for _m, u, _h, _b in calls if u.endswith("startrow=0")]
        assert len(starts) == 1  # no re-walk: wrap repeats confirm the terminal


async def test_empty_body_tiles_falls_back_to_csb(transport):
    """CSB-shell tenants return an empty tile fragment body (live
    talenteam shape); zero tiles must reach the CSB route, not a
    malformed-HTML failure."""
    calls = []
    base_handle = _handler(
        calls, search="search_no_total_locales.html",
        csb={("en_US", 0): "csb_en_p0.json", ("en_US", 1): "csb_en_p1.json",
             ("fr_CA", 0): "csb_fr_p0.json"},
    )

    def handle(request):
        if request.url.path == "/tile-search-results/":
            calls.append((request.method, str(request.url), dict(request.headers), b""))
            return httpx.Response(200, content=b"<!DOCTYPE html>\n")
        return base_handle(request)

    connector, tenant, client = transport(handle)
    async with client:
        pages, postings = await _walk(connector, tenant)
        assert pages[-1].is_last and pages[-1].total_expected == 4
        assert {p.external_id for p in postings} == {"2001", "2002", "2003", "2004"}
