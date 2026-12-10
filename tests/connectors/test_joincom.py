"""Sanitized live-capture derivatives and MockTransport only. No board calls."""

import copy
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
from jobindex.connectors.join import (
    QUERY,
    JoinConnector,
    JoinPosting,
    _salary_raw,
    discover_company,
)
from jobindex.db.enums import RemoteStatus, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "joincom"
BASE = "https://join.com/companies/"
SLUG = "saxenhammer-co1"


@pytest.mark.parametrize(
    "url",
    [
        BASE + SLUG,
        BASE + SLUG + "/",
        BASE + SLUG + "/17010212-analyst-m-und-a-m-w-d",
    ],
)
def test_discovery(url):
    assert discover_company(url) == discover_company(BASE + SLUG)


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        "https://join.com/",
        BASE + "Saxenhammer-Co1",
        BASE + "-bad",
        BASE + "a%2Fb",
        BASE + "a#b",
        BASE + "a?redirect=x",
        BASE + "a\nb",
        BASE + "a/b/c",
        "http://join.com/companies/a",
        "https://join.com.evil.test/companies/a",
        "https://join.com@evil.test/companies/a",
        "https://join.com:443/companies/a",
        "https://www.join.com/companies/a",
    ],
)
def test_reject_unsafe_or_unknown_company(url):
    with pytest.raises(ValueError):
        discover_company(url)


def test_query_document_contract():
    # Only a GraphQL `query` operation is ever sent (WS-F binding rule).
    assert QUERY.startswith("query ")
    assert "mutation" not in QUERY and "subscription" not in QUERY
    # Input type renamed upstream (measured live 2026-12-08, D8 Packet 3):
    # PublicJobsInput! is rejected; PublicJobsQueryInput! is current.
    assert "$input: PublicJobsQueryInput!" in QUERY
    assert "PublicJobsInput!" not in QUERY
    for field in ("publicJobs", "items", "idParam", "pageInfo", "pageCount", "rowCount"):
        assert field in QUERY
    # Variables are placeholders, never tenant values interpolated in.
    assert SLUG not in QUERY and "110109" not in QUERY


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug=SLUG):
        tenant = discover_company(BASE + slug)
        context = ConnectorContext(
            ConnectorConfig(
                "joincom",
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
            headers={"Authorization": "Bearer fixture", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return JoinConnector(context), tenant, client

    return setup


def board_handler(pages, calls, company_fixture="company_page.html"):
    def handle(request):
        calls.append((request.method, str(request.url)))
        path = request.url.path
        if request.method == "POST":
            assert str(request.url) == "https://join.com/candidate-api/graphql"
            assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
            assert request.headers["content-type"] == "application/json"
            body = json.loads(request.content)
            assert body["query"] == QUERY
            variables = body["variables"]["input"]
            assert variables["companyId"] == 110109
            page = variables["paginationPage"]["page"]
            assert variables["paginationPage"]["pageSize"] == 100
            return httpx.Response(200, json=pages[page])
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        if path == f"/companies/{SLUG}":
            return httpx.Response(200, content=(FIX / company_fixture).read_bytes())
        if path.startswith(f"/companies/{SLUG}/"):
            return httpx.Response(200, content=(FIX / "detail_page.html").read_bytes())
        return httpx.Response(404)

    return handle


async def test_listing_mapping_and_post_contract(transport):
    calls = []
    listing = json.loads((FIX / "listing.json").read_text())
    connector, tenant, client = transport(board_handler({1: listing}, calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 3 and page.http_status == 200
        assert [p.external_id for p in page.postings] == [
            "17010212-analyst-m-und-a-m-w-d",
            "16989492-m-und-a-intern-m-w-d-muenchen",
            "17006828-m-und-a-intern-m-w-d-berlin",
        ]
        post = page.postings[0]
        assert isinstance(post, JoinPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "joincom",
            SLUG,
            "source-" + SLUG,
        )
        assert post.title == "Analyst M&A (m/w/d)"
        assert post.company_raw == "Saxenhammer"
        assert post.location_raw == "Munich, Germany"
        assert post.remote_raw == "ONSITE"
        assert normalize_posting(post).remote_status is RemoteStatus.ONSITE
        assert post.posted_at_raw == "2025-10-15T08:49:21.863Z"
        assert post.updated_at_raw is None and post.salary_raw is None
        assert post.employment_type_raw is None
        assert post.description_html == ""  # detail-required
        url = f"https://join.com/companies/{SLUG}/17010212-analyst-m-und-a-m-w-d"
        assert post.source_url == url and post.apply_urls == (url,)
        assert post.raw == listing["data"]["publicJobs"]["items"][0]
    assert calls == [
        ("GET", f"https://join.com/companies/{SLUG}"),
        ("POST", "https://join.com/candidate-api/graphql"),
    ]


async def test_multi_page_rowcount_oracle_with_closed_skip(transport):
    calls = []
    pages = {n: json.loads((FIX / f"listing_page{n}.json").read_text()) for n in (1, 2, 3)}
    connector, tenant, client = transport(board_handler(pages, calls))
    async with client:
        first = await connector.list_page(tenant)
        assert not first.is_last and first.next_cursor == "2" and first.total_expected is None
        second = await connector.list_page(tenant, first.next_cursor)
        # Page 2 carries one ONLINE + one OFFLINE/closed row: only the
        # open posting is presented, the closed row is accounted skipped.
        assert [p.external_id for p in second.postings] == ["103-gamma-role"]
        assert second.postings[0].remote_raw == "REMOTE"
        assert second.next_cursor == "3"
        third = await connector.list_page(tenant, second.next_cursor)
        assert third.is_last and third.next_cursor is None
        # 4 open + 1 skipped == rowCount 5.
        assert third.total_expected == 4
        assert [p.external_id for p in third.postings] == ["105-delta-role"]
    posts = [c for c in calls if c[0] == "POST"]
    assert len(posts) == 3
    # companyId resolved once and cached across pages.
    assert [c for c in calls if c[0] == "GET"] == [("GET", f"https://join.com/companies/{SLUG}")]


@pytest.mark.parametrize(
    "job,expected",
    [
        # Live-measured null case (2026-12-08): amounts null, frequency set.
        ({"salaryAmountFrom": None, "salaryAmountTo": None, "salaryFrequency": "PER_YEAR"}, None),
        ({}, None),
        (
            {"salaryAmountFrom": 60000, "salaryAmountTo": 80000, "salaryFrequency": "PER_YEAR"},
            "60000-80000 PER_YEAR",
        ),
        ({"salaryAmountFrom": 60000, "salaryFrequency": "PER_YEAR"}, "60000 PER_YEAR"),
        ({"salaryAmountTo": 80000}, "80000"),
        (
            {"salaryAmountFrom": 5000, "salaryAmountTo": 5000, "salaryFrequency": "PER_MONTH"},
            "5000 PER_MONTH",
        ),
    ],
)
def test_salary_mapping(job, expected):
    assert _salary_raw(job) == expected


@pytest.mark.parametrize(
    "job",
    [
        {"salaryAmountFrom": "60000"},
        {"salaryAmountFrom": True},
        {"salaryAmountFrom": -1},
        {"salaryAmountFrom": 90000, "salaryAmountTo": 80000},
        {"salaryAmountFrom": 60000, "salaryFrequency": 12},
    ],
)
def test_salary_mapping_rejects_drift(job):
    with pytest.raises(ConnectorParseError):
        _salary_raw(job)


async def test_empty_board_is_valid_complete_listing(transport):
    calls = []
    empty = json.loads((FIX / "empty.json").read_text())
    connector, tenant, client = transport(board_handler({1: empty}, calls))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_invalid_slug_is_not_an_empty_board(transport):
    calls = []
    listing = json.loads((FIX / "listing.json").read_text())
    connector, tenant, client = transport(
        board_handler({1: listing}, calls, company_fixture="company_page_other_tenant.html")
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)
    assert [c for c in calls if c[0] == "POST"] == []


async def test_domain_match_without_corroboration_is_rejected(transport):
    # Measured rule (2026-12-08): company.domain == slug is necessary but
    # not sufficient — the canonical link / JSON-LD Organization URL must
    # corroborate the slug. Here both name another tenant.
    calls = []
    listing = json.loads((FIX / "listing.json").read_text())
    page_html = (
        (FIX / "company_page.html")
        .read_bytes()
        .replace(
            b"https://join.com/companies/saxenhammer-co1",
            b"https://join.com/companies/other-tenant",
        )
    )
    handler = board_handler({1: listing}, calls)

    def handle(request):
        if request.method == "GET" and request.url.path == f"/companies/{SLUG}":
            calls.append((request.method, str(request.url)))
            return httpx.Response(200, content=page_html)
        return handler(request)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)
    assert [c for c in calls if c[0] == "POST"] == []


async def test_unknown_company_page_404(transport):
    def handle(request):
        return httpx.Response(404)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "not_found"


@pytest.mark.parametrize("fixture", ["graphql_errors.json", "graphql_partial.json"])
async def test_graphql_errors_are_incomplete(transport, fixture):
    calls = []
    payload = json.loads((FIX / fixture).read_text())
    connector, tenant, client = transport(board_handler({1: payload}, calls))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_rowcount_mismatch_and_pageinfo_drift(transport):
    pages = {n: json.loads((FIX / f"listing_page{n}.json").read_text()) for n in (1, 2, 3)}
    short = copy.deepcopy(pages)
    short[3]["data"]["publicJobs"]["items"] = []
    calls = []
    connector, tenant, client = transport(board_handler(short, calls))
    async with client:
        page = await connector.list_page(tenant)
        page = await connector.list_page(tenant, page.next_cursor)
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant, page.next_cursor)

    drift = copy.deepcopy(pages)
    drift[2]["data"]["publicJobs"]["pageInfo"]["rowCount"] = 6
    connector, tenant, client = transport(board_handler(drift, []))
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant, page.next_cursor)


async def test_duplicate_idparam_across_pages(transport):
    pages = {n: json.loads((FIX / f"listing_page{n}.json").read_text()) for n in (1, 2, 3)}
    dup = copy.deepcopy(pages)
    dup[3]["data"]["publicJobs"]["items"][0]["idParam"] = "101-alpha-role"
    connector, tenant, client = transport(board_handler(dup, []))
    async with client:
        page = await connector.list_page(tenant)
        page = await connector.list_page(tenant, page.next_cursor)
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant, page.next_cursor)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        [],
        {"data": None},
        {"data": {}},
        {"data": {"publicJobs": {"items": {}}}},
        {"data": {"publicJobs": {"items": [], "pageInfo": {"pageCount": 1}}}},
        {"data": {"publicJobs": {"items": [], "pageInfo": {"pageCount": 1, "rowCount": -1}}}},
        {"data": {"publicJobs": {"items": ["nope"], "pageInfo": {"pageCount": 1, "rowCount": 1}}}},
        {
            "data": {
                "publicJobs": {
                    "items": [{"idParam": "1-x", "title": "X", "status": "ONLINE"}],
                    "pageInfo": {"pageCount": 1, "rowCount": 1},
                }
            }
        },
        {
            "data": {
                "publicJobs": {
                    "items": [{"id": 1, "idParam": "bad param!", "title": "X", "status": "ONLINE"}],
                    "pageInfo": {"pageCount": 1, "rowCount": 1},
                }
            }
        },
        {
            "data": {
                "publicJobs": {
                    "items": [{"id": 1, "idParam": "1-x", "title": "X"}],
                    "pageInfo": {"pageCount": 1, "rowCount": 1},
                }
            }
        },
        {
            "data": {
                "publicJobs": {
                    "items": [
                        {
                            "id": 1,
                            "idParam": "1-x",
                            "title": "X",
                            "status": "ONLINE",
                            "city": "Berlin",
                        }
                    ],
                    "pageInfo": {"pageCount": 1, "rowCount": 1},
                }
            }
        },
    ],
)
async def test_malformed_listing_raises_parse_error(transport, payload):
    connector, tenant, client = transport(board_handler({1: payload}, []))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_detail_identity_checked(transport):
    calls = []
    listing = json.loads((FIX / "listing.json").read_text())
    connector, tenant, client = transport(board_handler({1: listing}, calls))
    async with client:
        [post, *_] = (await connector.list_page(tenant)).postings
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.external_id == post.external_id
        assert detailed.description_html == "<p>Synthetic description for fixture use.</p>"
        # Measured mapping: salaryAmountFrom/To + salaryFrequency.
        assert detailed.salary_raw == "60000-80000 PER_YEAR"
        assert detailed.raw["id"] == 15030769
        assert detailed.location_raw == post.location_raw
    assert ("GET", f"https://join.com/companies/{SLUG}/17010212-analyst-m-und-a-m-w-d") in calls


async def test_detail_mismatch_and_isolation(transport):
    listing = json.loads((FIX / "listing.json").read_text())
    connector, tenant, client = transport(board_handler({1: listing}, []))
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), "otherco"
    )
    async with client, other_client:
        [post, second, *_] = (await connector.list_page(tenant)).postings
        # Detail fixture carries only the first job: second job mismatches.
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, second)
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="0")
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="x")


@pytest.mark.parametrize(
    "status,kind", [(500, "transient"), (429, "rate_limited"), (403, "blocked")]
)
async def test_post_retries_after_ws_f_flip(transport, status, kind):
    calls = []

    def handle(request):
        calls.append(request.method)
        if request.method == "GET":
            return httpx.Response(200, content=(FIX / "company_page.html").read_bytes())
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
    # WS-F flip recorded 2026-12-08: post_read_only=True, so retryable
    # failures retry once under max_attempts=2 (fresh admission per
    # attempt); 403 blocked stays terminal and is never retried.
    expected = ["GET", "POST"] if status == 403 else ["GET", "POST", "POST"]
    assert calls == expected
