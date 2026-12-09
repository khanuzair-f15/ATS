"""Live-shape-derived fixtures and MockTransport only. No public site calls."""

import gzip
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.avature import (
    DEP_C_16,
    AvatureConnector,
    AvaturePosting,
    discover_tenant,
)
from jobindex.connectors.base import Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "avature"
HOST = "bloomberg.avature.net"
BASE = f"https://{HOST}/careers"
ROBOTS_URL = f"https://{HOST}/robots.txt"


def _listing(ids, total_text="", extra=""):
    links = "".join(
        f'<li><a href="{BASE}/JobDetail/Role-{i}/{i}">Role {i}</a>'
        f'<a href="{BASE}/JobDetail/Role-{i}/{i}">Apply</a></li>'
        for i in ids
    )
    return (
        "<!DOCTYPE html><html><head>"
        '<meta name="avature.portal.page" content="SearchJobs"/>'
        '<meta name="avature.wizard.registrars" content="[]"/>'
        "</head><body>"
        f'<form action="/careers/SearchJobs"></form><div>{total_text}</div>'
        f"<ul>{links}</ul>{extra}</body></html>"
    ).encode()


@pytest.mark.parametrize(
    ("url", "tenant_key", "base_path"),
    [
        ("https://bloomberg.avature.net/careers", "bloomberg.avature.net/careers", "careers"),
        ("https://bloomberg.avature.net/careers/", "bloomberg.avature.net/careers", "careers"),
        (
            "https://bloomberg.avature.net/careers/SearchJobs",
            "bloomberg.avature.net/careers",
            "careers",
        ),
        (
            "https://bloomberg.avature.net/careers/JobDetail/Data-Engineer/101",
            "bloomberg.avature.net/careers",
            "careers",
        ),
        (
            "https://jobs.example.com/en_US/careers",
            "jobs.example.com/en_US/careers",
            "en_US/careers",
        ),
        (
            "https://jobs.example.com/en_US/careers/SearchJobs",
            "jobs.example.com/en_US/careers",
            "en_US/careers",
        ),
    ],
)
def test_discovery(url, tenant_key, base_path):
    tenant = discover_tenant(url)
    assert tenant.tenant_key == tenant_key
    assert tenant.entry_url == f"https://{tenant_key}/SearchJobs"
    assert tenant.config == {"base_path": base_path}


@pytest.mark.parametrize(
    "url",
    [
        "https://bloomberg.avature.net",
        "https://bloomberg.avature.net/",
        "http://bloomberg.avature.net/careers",
        "https://bloomberg.avature.net@evil.test/careers",
        "https://bloomberg.avature.net:8443/careers",
        "https://127.0.0.1/careers",
        "https://bloomberg.avature.net/careers?x=1",
        "https://bloomberg.avature.net/careers#frag",
        "https://bloomberg.avature.net/a/b/c/d",
        "https://bloomberg.avature.net/careers/SearchJobs/extra",
        "https://bloomberg.avature.net/careers/JobDetail/Foo/abc",
        "https://bloomberg.avature.net/careers/JobDetail/Foo",
        "https://bloomberg.avature.net/careers/../careers",
    ],
)
def test_reject_unsupported_portal_url(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler):
        tenant = discover_tenant(f"{BASE}/SearchJobs")
        context = ConnectorContext(
            ConnectorConfig(
                "avature",
                tenant,
                "source-avature",
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
                retry_base_wait=0,
                retry_max_wait=1,
                retry_jitter=0,
            )
        )
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=False,
            headers={"Authorization": "Bearer <redacted>", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return AvatureConnector(context), tenant, client

    return setup


def _handler(pages, robots=None, calls=None, details=None):
    """pages: {offset: bytes | httpx.Response}; details: {url: bytes | Response}."""

    def handle(request):
        url = str(request.url)
        if calls is not None:
            calls.append(url)
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        assert "qtvc" not in url
        if url == ROBOTS_URL:
            if robots is not None:
                return robots
            return httpx.Response(200, content=(FIX / "robots_allow.txt").read_bytes())
        if details and url in details:
            value = details[url]
            if isinstance(value, httpx.Response):
                return value
            return httpx.Response(200, content=value)
        if url.startswith(f"{BASE}/SearchJobs?jobOffset="):
            offset = int(url.rsplit("=", 1)[1])
            assert offset in pages, f"unexpected offset {offset}"
            value = pages[offset]
            if isinstance(value, httpx.Response):
                return value
            return httpx.Response(200, content=value)
        raise AssertionError(f"unexpected URL {url}")

    return handle


async def _walk(connector, tenant, max_pages=20):
    postings = []
    pages = []
    cursor = None
    for _ in range(max_pages):
        page = await connector.list_page(tenant, cursor)
        pages.append(page)
        postings.extend(page.postings)
        if page.is_last:
            return postings, pages
        cursor = page.next_cursor
        assert cursor is not None
    raise AssertionError("walk did not terminate")


async def test_full_walk_with_total_match(transport):
    calls = []
    pages = {
        0: _listing([1, 2, 3], "1-3 of 7 results"),
        3: _listing([4, 5, 6], "4-6 of 7 results"),
        6: _listing([7], "7-7 of 7 results"),
        7: _listing([], "7-7 of 7 results"),
    }
    connector, tenant, client = transport(_handler(pages, calls=calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.platform_key == "avature"
        assert connector.transport is TransportClass.HTML
        assert closure_eligible(connector.completeness)
        postings, walked = await _walk(connector, tenant)
    assert [p.external_id for p in postings] == ["1", "2", "3", "4", "5", "6", "7"]
    assert walked[-1].total_expected == 7 and walked[-1].http_status == 200
    first = postings[0]
    assert isinstance(first, AvaturePosting)
    assert (first.platform_key, first.tenant_key, first.source_id) == (
        "avature",
        "bloomberg.avature.net/careers",
        "source-avature",
    )
    assert first.title == "Role 1"  # title anchor wins over the Apply anchor
    assert first.source_url == f"{BASE}/JobDetail/Role-1/1"
    assert first.apply_urls == (first.source_url,)
    assert first.raw["title_basis"] == "anchor"
    assert calls[0] == ROBOTS_URL
    assert calls.count(ROBOTS_URL) == 1  # cached per run
    offsets = [c for c in calls if "SearchJobs" in c]
    assert offsets == [f"{BASE}/SearchJobs?jobOffset={n}" for n in (0, 3, 6, 7)]


async def test_fixture_listing_contract(transport):
    pages = {
        0: (FIX / "listing_page.html").read_bytes(),
        3: _listing([104, 105, 106], "4-6 of 7 results"),
        6: _listing([107], "7-7 of 7 results"),
        7: (FIX / "listing_terminal.html").read_bytes(),
    }
    connector, tenant, client = transport(_handler(pages))
    async with client:
        postings, walked = await _walk(connector, tenant)
    assert [p.external_id for p in postings] == ["101", "102", "103", "104", "105", "106", "107"]
    assert postings[0].title == "Data Engineer"
    assert walked[-1].total_expected == 7


async def test_total_mismatch_is_incomplete(transport):
    pages = {
        0: _listing([1, 2, 3], "1-3 of 9 results"),
        3: _listing([4, 5, 6], "4-6 of 9 results"),
        6: _listing([7], "7-7 of 9 results"),
        7: _listing([], "7-7 of 9 results"),
    }
    connector, tenant, client = transport(_handler(pages))
    async with client:
        postings, walked = await _walk(connector, tenant)
    assert len(postings) == 7
    # Unmet total: ingestion records an incomplete listing, closes nothing.
    assert walked[-1].total_expected == 9


async def test_no_total_two_enumeration_full(transport):
    pages = {
        0: _listing([1, 2]),
        2: _listing([3]),
        3: _listing([]),
    }
    connector, tenant, client = transport(_handler(pages))
    async with client:
        postings, walked = await _walk(connector, tenant)
    assert [p.external_id for p in postings] == ["1", "2", "3"]
    assert walked[-1].total_expected == 3
    # Confirm-phase pages stream no duplicate postings.
    assert all(not p.postings for p in walked[3:])


async def test_digest_mismatch_is_incomplete(transport):
    calls = []

    def handle(request):
        url = str(request.url)
        calls.append(url)
        assert "qtvc" not in url
        if url == ROBOTS_URL:
            return httpx.Response(200, content=(FIX / "robots_allow.txt").read_bytes())
        offset = int(url.rsplit("=", 1)[1])
        confirm = calls.count(f"{BASE}/SearchJobs?jobOffset=0") > 1
        if offset == 0:
            return httpx.Response(200, content=_listing([1, 2]))
        if offset == 2:
            return httpx.Response(200, content=_listing([4] if confirm else [3]))
        return httpx.Response(200, content=_listing([]))

    connector, tenant, client = transport(handle)
    async with client:
        postings, walked = await _walk(connector, tenant)
    assert [p.external_id for p in postings] == ["1", "2", "3"]
    assert walked[-1].total_expected == 4  # distinct + 1 sentinel: proof unmet


async def test_406_deep_offset_is_incomplete_not_terminal(transport):
    pages = {
        0: _listing([1, 2, 3], "1-3 of 7 results"),
        3: _listing([4, 5, 6], "4-6 of 7 results"),
        6: httpx.Response(406, content=b"Not Acceptable"),
    }
    connector, tenant, client = transport(_handler(pages))
    async with client:
        postings, walked = await _walk(connector, tenant)
    assert len(postings) == 6
    assert walked[-1].is_last and walked[-1].http_status == 406
    assert walked[-1].total_expected == 7  # unmet: 6 distinct < 7


async def test_empty_board_with_zero_total(transport):
    pages = {0: _listing([], "0 results")}
    connector, tenant, client = transport(_handler(pages))
    async with client:
        postings, walked = await _walk(connector, tenant)
    assert postings == []
    assert walked[-1].total_expected == 0


async def test_empty_board_no_total_two_pass(transport):
    pages = {0: _listing([])}
    connector, tenant, client = transport(_handler(pages))
    async with client:
        postings, walked = await _walk(connector, tenant)
    assert postings == []
    assert walked[-1].total_expected == 0
    assert len(walked) == 2  # main + confirm enumeration


async def test_wrong_basepath_shell_is_invalid_tenant(transport):
    shell = b"<html><body><h1>Welcome</h1><p>Nothing here.</p></body></html>"
    connector, tenant, client = transport(_handler({0: shell}))
    async with client:
        with pytest.raises(ConnectorParseError, match="invalid tenant"):
            await connector.list_page(tenant)


async def test_searchjobs_404_is_invalid_tenant(transport):
    pages = {0: httpx.Response(404, content=b"not found")}
    connector, tenant, client = transport(_handler(pages))
    async with client:
        with pytest.raises(ConnectorParseError, match="invalid tenant"):
            await connector.list_page(tenant)


async def test_jobdetail_href_drift(transport):
    drifted = _listing([], "", extra='<a href="/careers/JobDetail/Foo/abc">x</a>')
    connector, tenant, client = transport(_handler({0: drifted}))
    async with client:
        with pytest.raises(ConnectorParseError, match="drift"):
            await connector.list_page(tenant)


async def test_robots_disallow_fails_closed_without_listing_call(transport):
    calls = []
    robots = httpx.Response(200, content=(FIX / "robots_disallow.txt").read_bytes())
    connector, tenant, client = transport(_handler({}, robots=robots, calls=calls))
    async with client:
        with pytest.raises(ConnectorParseError, match="robots-disallowed"):
            await connector.list_page(tenant)
    assert calls == [ROBOTS_URL]


async def test_robots_404_means_unrestricted(transport):
    robots = httpx.Response(404, content=b"")
    pages = {0: _listing([], "0 results")}
    connector, tenant, client = transport(_handler(pages, robots=robots))
    async with client:
        _postings, walked = await _walk(connector, tenant)
    assert walked[-1].total_expected == 0


async def test_robots_failure_fails_closed(transport):
    robots = httpx.Response(500, content=b"boom")
    connector, tenant, client = transport(_handler({}, robots=robots))
    async with client:
        with pytest.raises(ConnectorParseError, match="fails closed"):
            await connector.list_page(tenant)


async def test_midwalk_http_error_propagates(transport):
    pages = {
        0: _listing([1, 2], "1-2 of 5 results"),
        2: httpx.Response(500, content=b"boom"),
    }
    connector, tenant, client = transport(_handler(pages))
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(httpx.HTTPStatusError):
            await connector.list_page(tenant, page.next_cursor)


async def test_slug_title_placeholder_when_anchors_are_cta_only(transport):
    page_html = (
        '<html><head><meta name="avature.portal.page" content="SearchJobs"/></head><body>'
        f'<a href="{BASE}/JobDetail/Senior-Data-Engineer/55">Apply</a>'
        "</body></html>"
    ).encode()
    pages = {0: page_html, 1: _listing([], "1-1 of 1 results")}
    connector, tenant, client = transport(_handler(pages))
    async with client:
        postings, _walked = await _walk(connector, tenant)
    assert postings[0].title == "Senior Data Engineer"
    assert postings[0].raw["title_basis"] == "slug"


async def test_gzip_listing_seam(transport):
    body = gzip.compress(_listing([], "0 results"))
    pages = {0: httpx.Response(200, content=body, headers={"Content-Encoding": "gzip"})}
    connector, tenant, client = transport(_handler(pages))
    async with client:
        _postings, walked = await _walk(connector, tenant)
    assert walked[-1].total_expected == 0


@pytest.mark.parametrize(
    "cursor",
    [
        "garbage",
        "av1:{bad json",
        'av1:{"v":2,"phase":"main","offset":0,"total":null,"n":0,"xor":0,"ssum":0,'
        '"md":null,"ps":0,"pages":0,"lpd":""}',
        'av1:{"v":1,"phase":"confirm","offset":0,"total":null,"n":0,"xor":0,"ssum":0,'
        '"md":null,"ps":0,"pages":0,"lpd":""}',
        'av1:{"v":1,"phase":"main","offset":-1,"total":null,"n":0,"xor":0,"ssum":0,'
        '"md":null,"ps":0,"pages":0,"lpd":""}',
    ],
)
async def test_cursor_tamper_rejected(transport, cursor):
    connector, tenant, client = transport(_handler({}))
    async with client:
        with pytest.raises(ValueError, match="cursor"):
            await connector.list_page(tenant, cursor)


def _posting(job_id="101", slug="Data-Engineer"):
    return AvaturePosting(
        external_id=job_id,
        title="Listing Title",
        source_url=f"{BASE}/JobDetail/{slug}/{job_id}",
        apply_urls=(f"{BASE}/JobDetail/{slug}/{job_id}",),
        raw={"slug": slug, "title_basis": "anchor"},
        tenant_key="bloomberg.avature.net/careers",
        source_id="source-avature",
    )


async def test_detail_labelvalue_mapping(transport):
    posting = _posting()
    details = {posting.source_url: (FIX / "detail_labelvalue.html").read_bytes()}
    connector, tenant, client = transport(_handler({}, details=details))
    async with client:
        detail = await connector.fetch_detail(tenant, posting)
    assert detail.title == "Data Engineer"  # og:title, not the h1 brand
    assert detail.location_raw == "Princeton"
    assert detail.employment_type_raw == "Full-time"
    assert detail.posted_at_raw is None
    assert detail.external_id == "101"  # Ref # never overrides the URL id
    assert detail.raw["ref"] == "10055363"
    assert detail.raw["labels"]["business area"] == "Data"
    assert all(len(k) <= 60 for k in detail.raw["labels"])  # no container-label noise
    assert "location princeton business area data ref # 10055363" not in detail.raw["labels"]
    assert detail.raw["description_basis"] == "labelled"
    assert "Build data pipelines" in detail.description_html
    assert detail.raw["description_sha256"]


async def test_detail_jsonld_mapping(transport):
    posting = _posting("202", "Platform-Engineer")
    details = {posting.source_url: (FIX / "detail_jsonld.html").read_bytes()}
    connector, tenant, client = transport(_handler({}, details=details))
    async with client:
        detail = await connector.fetch_detail(tenant, posting)
    assert detail.title == "Platform Engineer"
    assert detail.description_html == "<p>Own the platform roadmap.</p>"
    assert detail.raw["description_basis"] == "jsonld"
    assert detail.posted_at_raw == "2026-12-01"
    assert detail.employment_type_raw == "FULL_TIME"
    assert detail.location_raw == "New York, NY, US"
    assert detail.raw["identifier"]["value"] == "REQ-202"


async def test_detail_inferred_description_is_labelled(transport):
    posting = _posting("303", "Analyst")
    body = (
        b"<html><head>"
        b'<meta name="avature.portal.page" content="JobDetail"/>'
        b'<meta property="og:title" content="Analyst"/>'
        b"</head><body><h1>Example</h1>"
        b"<div><p>This role analyses market data for the research desk, "
        b"builds weekly reports, and partners with product managers "
        b"across three regions to prioritise the roadmap.</p></div>"
        b"</body></html>"
    )
    connector, tenant, client = transport(_handler({}, details={posting.source_url: body}))
    async with client:
        detail = await connector.fetch_detail(tenant, posting)
    assert detail.title == "Analyst"
    assert detail.raw["description_basis"] == "longest-text-block-inferred"
    assert "analyses market data" in detail.description_html


async def test_detail_identity_mismatch(transport):
    posting = _posting()
    wrong_page = (
        b"<html><head>"
        b'<meta name="avature.portal.page" content="SearchJobs"/>'
        b"</head><body><p>x</p></body></html>"
    )
    connector, tenant, client = transport(_handler({}, details={posting.source_url: wrong_page}))
    async with client:
        with pytest.raises(ConnectorParseError, match="identity mismatch"):
            await connector.fetch_detail(tenant, posting)


async def test_detail_url_id_mismatch_rejected(transport):
    posting = _posting("999", "Data-Engineer")
    posting = AvaturePosting(
        external_id="999",
        title="x",
        source_url=f"{BASE}/JobDetail/Data-Engineer/101",
        apply_urls=(f"{BASE}/JobDetail/Data-Engineer/101",),
        tenant_key="bloomberg.avature.net/careers",
        source_id="source-avature",
    )
    connector, tenant, client = transport(_handler({}))
    async with client:
        with pytest.raises(ValueError, match="does not match"):
            await connector.fetch_detail(tenant, posting)


async def test_detail_without_title_or_description_is_drift(transport):
    posting = _posting("404", "Ghost")
    body = (
        b"<html><head>"
        b'<meta name="avature.portal.page" content="JobDetail"/>'
        b"</head><body><p>tiny</p></body></html>"
    )
    connector, tenant, client = transport(_handler({}, details={posting.source_url: body}))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, posting)


def test_dep_c_16_contract():
    assert set(DEP_C_16) == {
        "description_availability",
        "description_format",
        "detail_fetch_route",
        "detail_budget_class",
        "rate_domain",
        "extraction_state_mapping",
        "description_languages",
        "description_stability",
        "permission_basis",
        "coverage_claim_basis",
    }
    assert DEP_C_16["description_availability"] == "detail-required"
    assert "qtvc" in DEP_C_16["rate_domain"]
