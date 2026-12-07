"""Live-captured sanitized fixtures and MockTransport only. No public site calls."""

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
from jobindex.connectors.leverco import LeverConnector, LeverPosting, discover_site

FIX = Path(__file__).parents[1] / "fixtures" / "leverco"
BASE = "https://jobs.lever.co/"
EU_BASE = "https://jobs.eu.lever.co/"
POSTING_ID = "ad208490-4052-4f91-a57e-433f2d1e484b"


@pytest.mark.parametrize(
    "url",
    [
        BASE + "leverdemo",
        BASE + "leverdemo/",
        BASE + f"leverdemo/{POSTING_ID}",
        BASE + f"leverdemo/{POSTING_ID}/apply",
    ],
)
def test_discovery(url):
    assert discover_site(url) == discover_site(BASE + "leverdemo")


@pytest.mark.parametrize(
    "url",
    [
        EU_BASE + "leverdemo",
        EU_BASE + f"leverdemo/{POSTING_ID}",
        EU_BASE + f"leverdemo/{POSTING_ID}/apply",
    ],
)
def test_discovery_eu_preserves_region_host(url):
    tenant = discover_site(url)
    assert tenant.tenant_key == "leverdemo"
    assert tenant.entry_url == EU_BASE + "leverdemo"


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "../x",
        BASE + "a%2Fb",
        BASE + "a#b",
        BASE + "a?redirect=x",
        BASE + "a\nb",
        "http://jobs.lever.co/a",
        "https://jobs.lever.co.evil.test/a",
        "https://jobs.eu.lever.co.evil.test/a",
        "https://jobs.lever.co@evil.test/a",
        "https://jobs.lever.co:443/a",
        "https://api.lever.co/v0/postings/a",
        "https://api.eu.lever.co/v0/postings/a",
    ],
)
def test_reject_unsafe_or_unknown_site(url):
    with pytest.raises(ValueError):
        discover_site(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, site="leverdemo", base=BASE, config=None):
        discovered = discover_site(base + site)
        tenant = Tenant(
            discovered.tenant_key, discovered.entry_url, config=config or {}
        )
        context = ConnectorContext(
            ConnectorConfig(
                "leverco",
                tenant,
                "source-" + site,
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
        return LeverConnector(context), tenant, client

    return setup


async def test_mapping_and_detail(transport):
    calls = []
    listing = json.loads((FIX / "leverdemo.json").read_text())

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert closure_eligible(connector.completeness)
        assert page.total_expected == 3 and page.http_status == 200
        assert [p.external_id for p in page.postings] == [p["id"] for p in listing]

        post = page.postings[0]
        assert isinstance(post, LeverPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "leverco",
            "leverdemo",
            "source-leverdemo",
        )
        assert post.title == "Customer Success Manager"
        assert post.source_url == f"https://jobs.lever.co/leverdemo/{POSTING_ID}"
        assert post.apply_urls == (f"https://jobs.lever.co/leverdemo/{POSTING_ID}/apply",)
        assert post.location_raw == "Atlanta, Georgia"
        assert post.employment_type_raw == "Regular Full Time (Salary)"
        assert post.remote_raw == "hybrid"
        assert post.salary_raw == "85000-175000 USD per year"
        assert post.posted_at_raw == "2026-08-31T18:12:19.703000Z"
        # Spec §5 composition: lists append (their text is absent from
        # description); additional duplicates description, so it is not
        # appended a second time.
        assert post.description_html == (
            "Synthetic fixture description 1.<br>"
            "Synthetic section 1:<br>Synthetic list content 1.1.<br>"
            "Synthetic section 2:<br>Synthetic list content 1.2.<br>"
            "Synthetic section 3:<br>Synthetic list content 1.3.<br>"
            "Synthetic section 4:<br>Synthetic list content 1.4."
        )
        assert post.raw == listing[0] and post.company_raw is None

        remote = page.postings[1]
        assert remote.remote_raw == "remote" and remote.salary_raw is None
        assert remote.employment_type_raw == "Remote"
        assert remote.posted_at_raw == "2025-11-25T21:21:23.926000Z"

        unspecified = page.postings[2]
        assert unspecified.remote_raw == "unspecified"
        assert unspecified.employment_type_raw is None

        # Detail is the listing posting itself: no second request.
        assert await connector.fetch_detail(tenant, post) is post
    assert calls == ["https://api.lever.co/v0/postings/leverdemo?mode=json&limit=100&skip=0"]


async def test_empty_board_is_complete(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes())
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.is_last and page.postings == () and page.total_expected == 0


async def test_site_isolation(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=[]), "otherco")
    other, demo, other_client = transport(lambda r: pytest.fail("unexpected request"))
    async with client, other_client:
        assert (await connector.list_page(tenant)).postings == ()
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await other.list_page(demo, cursor="1")
        listing = json.loads((FIX / "leverdemo.json").read_text())
        demo_connector, demo_tenant, demo_client = transport(
            lambda r: httpx.Response(200, json=listing)
        )
        async with demo_client:
            [post] = (await demo_connector.list_page(demo_tenant)).postings[:1]
            with pytest.raises(ValueError):
                await connector.fetch_detail(tenant, post)


def _posting(**overrides):
    base = {
        "id": POSTING_ID,
        "text": "Engineer",
        "hostedUrl": f"https://jobs.lever.co/leverdemo/{POSTING_ID}",
        "applyUrl": f"https://jobs.lever.co/leverdemo/{POSTING_ID}/apply",
        "categories": {"location": "Remote - US", "commitment": "Full-time"},
        "workplaceType": "remote",
        "createdAt": 1700000000000,
        "description": "<p>Build <b>systems</b></p><script>bad()</script>",
    }
    return {**base, **overrides}


async def test_minimal_posting_and_sanitized_description(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=[_posting()]))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.description_html == "Build systems"
        assert post.posted_at_raw == "2023-11-14T22:13:20Z"
        assert post.salary_raw is None


async def test_repeated_identical_postings_dedupe(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json=[_posting(), _posting()])
    )
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 1 and page.total_expected == 1


def _numbered_posting(index, **overrides):
    posting_id = f"00000000-0000-4000-8000-{index:012d}"
    return _posting(
        id=posting_id,
        hostedUrl=f"https://jobs.lever.co/leverdemo/{posting_id}",
        applyUrl=f"https://jobs.lever.co/leverdemo/{posting_id}/apply",
        **overrides,
    )


def _paged_handler(pages, calls):
    def handle(request):
        calls.append(str(request.url))
        assert request.url.params["mode"] == "json"
        assert request.url.params["limit"] == "100"
        return httpx.Response(200, json=pages[int(request.url.params["skip"])])

    return handle


async def test_pagination_two_pages(transport):
    first = [_numbered_posting(i) for i in range(100)]
    second = [_numbered_posting(100), _numbered_posting(101)]
    calls = []
    connector, tenant, client = transport(_paged_handler({0: first, 100: second}, calls))
    async with client:
        page = await connector.list_page(tenant)
        assert not page.is_last and page.next_cursor == "100"
        assert page.total_expected is None and len(page.postings) == 100
        last = await connector.list_page(tenant, page.next_cursor)
        assert last.is_last and last.next_cursor is None
        assert last.total_expected == 102 and len(last.postings) == 2
    assert calls == [
        "https://api.lever.co/v0/postings/leverdemo?mode=json&limit=100&skip=0",
        "https://api.lever.co/v0/postings/leverdemo?mode=json&limit=100&skip=100",
    ]


async def test_pagination_exact_multiple_ends_on_empty_page(transport):
    first = [_numbered_posting(i) for i in range(100)]
    connector, tenant, client = transport(_paged_handler({0: first, 100: []}, []))
    async with client:
        page = await connector.list_page(tenant)
        last = await connector.list_page(tenant, page.next_cursor)
        assert last.is_last and last.postings == () and last.total_expected == 100


async def test_pagination_identical_duplicate_across_pages_collapses(transport):
    first = [_numbered_posting(i) for i in range(100)]
    second = [_numbered_posting(0), _numbered_posting(100)]
    connector, tenant, client = transport(_paged_handler({0: first, 100: second}, []))
    async with client:
        page = await connector.list_page(tenant)
        last = await connector.list_page(tenant, page.next_cursor)
        assert [p.external_id for p in last.postings] == [_numbered_posting(100)["id"]]
        assert last.total_expected == 101


async def test_pagination_conflicting_duplicate_across_pages_fails(transport):
    first = [_numbered_posting(i) for i in range(100)]
    second = [_numbered_posting(0, text="Mutated title")]
    connector, tenant, client = transport(_paged_handler({0: first, 100: second}, []))
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError, match="Conflicting duplicate"):
            await connector.list_page(tenant, page.next_cursor)


async def test_pagination_runaway_guard_and_cursor_validation(transport):
    full = [_numbered_posting(i) for i in range(100)]
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=full))
    async with client:
        with pytest.raises(ConnectorParseError, match="runaway"):
            await connector.list_page(tenant, str(100 * 1000))
        for bad_cursor in ("150", "-100", "abc", str(100 * 1001)):
            with pytest.raises(ValueError, match="cursor"):
                await connector.list_page(tenant, bad_cursor)


def _eu_posting(**overrides):
    base = _posting(
        hostedUrl=f"https://jobs.eu.lever.co/leverdemo/{POSTING_ID}",
        applyUrl=f"https://jobs.eu.lever.co/leverdemo/{POSTING_ID}/apply",
    )
    return {**base, **overrides}


async def test_eu_tenant_uses_eu_hosts(transport):
    calls = []

    def handle(request):
        calls.append(str(request.url))
        return httpx.Response(200, json=[_eu_posting()])

    connector, tenant, client = transport(handle, base=EU_BASE, config={"region": "eu"})
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.source_url == f"https://jobs.eu.lever.co/leverdemo/{POSTING_ID}"
        assert post.apply_urls == (f"https://jobs.eu.lever.co/leverdemo/{POSTING_ID}/apply",)
    assert calls == ["https://api.eu.lever.co/v0/postings/leverdemo?mode=json&limit=100&skip=0"]


@pytest.mark.parametrize(
    "base,config",
    [
        (EU_BASE, {"region": "global"}),
        (BASE, {"region": "eu"}),
        (BASE, {"region": "apac"}),
        (BASE, {"region": 7}),
    ],
)
async def test_region_mismatch_is_hard_error(transport, base, config):
    connector, tenant, client = transport(
        lambda r: pytest.fail("unexpected request"), base=base, config=config
    )
    async with client:
        with pytest.raises(ValueError, match=r"region|Region"):
            await connector.list_page(tenant)


async def test_eu_posting_with_global_url_rejected(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json=[_posting()]), base=EU_BASE
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="posting URL"):
            await connector.list_page(tenant)


async def test_description_composition_appends_only_missing_parts(transport):
    posting = _posting(
        description="<p>Intro</p><p>Already here</p>",
        lists=[
            {"text": "Present", "content": "<p>Already here</p>"},
            {"text": "Missing", "content": "<p>New material</p>"},
        ],
        additional="<p>Closing notes</p>",
    )
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=[posting]))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.description_html == (
            "Intro<br>Already here<br>Missing<br>New material<br>Closing notes"
        )


async def test_all_locations_join(transport):
    posting = _posting(
        categories={
            "location": "Atlanta, Georgia",
            "allLocations": ["Atlanta, Georgia", "Remote - US"],
        }
    )
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=[posting]))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.location_raw == "Atlanta, Georgia; Remote - US"


async def test_company_raw_from_tenant_config(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json=[_posting()]),
        config={"company_name": " Lever Demo "},
    )
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.company_raw == "Lever Demo"


async def test_detail_repairs_empty_description(transport):
    listing = _posting(description=None)
    detail = _posting(description="<p>Repaired</p>")
    calls = []

    def handle(request):
        calls.append(str(request.url))
        if request.url.path.endswith("/" + POSTING_ID):
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=[listing])

    connector, tenant, client = transport(handle)
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.description_html == ""
        repaired = await connector.fetch_detail(tenant, post)
        assert repaired.description_html == "Repaired"
    assert calls == [
        "https://api.lever.co/v0/postings/leverdemo?mode=json&limit=100&skip=0",
        f"https://api.lever.co/v0/postings/leverdemo/{POSTING_ID}?mode=json",
    ]


async def test_detail_id_mismatch_fails(transport):
    listing = _posting(description=None)
    other_id = "11111111-2222-4333-8444-555555555555"
    detail = _posting(
        id=other_id,
        hostedUrl=f"https://jobs.lever.co/leverdemo/{other_id}",
        applyUrl=f"https://jobs.lever.co/leverdemo/{other_id}/apply",
    )
    replies = iter([httpx.Response(200, json=[listing]), httpx.Response(200, json=detail)])
    connector, tenant, client = transport(lambda r: next(replies))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        with pytest.raises(ConnectorParseError, match="ID mismatch"):
            await connector.fetch_detail(tenant, post)


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"ok": False, "error": "Document not found"},
        "not-a-list",
        [{}],
        ["nope"],
        [_posting(id="")],
        [_posting(id=42)],
        [_posting(text="  ")],
        [_posting(hostedUrl=None)],
        [_posting(hostedUrl="https://evil.test/leverdemo/" + POSTING_ID)],
        [_posting(hostedUrl="https://jobs.lever.co/otherco/" + POSTING_ID)],
        [_posting(applyUrl="javascript:alert(1)")],
        [_posting(categories="Remote")],
        [_posting(categories={"location": 7})],
        [_posting(categories={"allLocations": "Remote"})],
        [_posting(categories={"allLocations": [7]})],
        [_posting(lists="nope")],
        [_posting(lists=["nope"])],
        [_posting(lists=[{"text": 7}])],
        [_posting(additional=7)],
        [_posting(createdAt="1700000000000")],
        [_posting(createdAt=True)],
        [_posting(createdAt=-5)],
        [_posting(salaryRange="85000-175000")],
        [_posting(salaryRange={"min": "85000"})],
        [_posting(salaryRange={"min": -1})],
        [_posting(), _posting(text="Different title")],
    ],
)
async def test_malformed_never_returns_closure_evidence(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ValueError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_malformed_fixture(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "malformed.json").read_bytes())
    )
    async with client:
        with pytest.raises(ValueError, match="salaryRange"):
            await connector.list_page(tenant)


async def test_malformed_json(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'[{"id":'))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant)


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
        assert calls == ["api.lever.co"] * attempts
