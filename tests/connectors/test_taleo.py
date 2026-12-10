"""Sanitized fixtures and MockTransport only. No public board calls."""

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
from jobindex.connectors.taleo import DEP_C_16, TaleoConnector, TaleoPosting, discover_tenant
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "taleo"
ENTRY = "https://acme.taleo.net/careersection/ex/jobsearch.ftl?lang=en"
HOST = "acme.taleo.net"


@pytest.mark.parametrize(
    "url",
    [
        ENTRY,
        "https://acme.taleo.net/careersection/ex",
        "https://acme.taleo.net/careersection/ex/jobdetail.ftl?job=101&lang=en",
        "https://acme.taleo.net/careersection/2/jobsearch.ftl?lang=en",
    ],
)
def test_discovery(url):
    tenant = discover_tenant(url)
    assert tenant.entry_url == ENTRY or tenant.entry_url.endswith("?lang=en")
    assert tenant.tenant_key.startswith("acme:")


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.tbe.taleo.net/careersection/ex/jobsearch.ftl?lang=en",
        "https://acme.taleo.net/",
        "https://acme.taleo.net/careersection/",
        "https://acme.taleo.net/careersection/ex/apply.ftl?lang=en",
        "http://acme.taleo.net/careersection/ex/jobsearch.ftl?lang=en",
        "https://acme.taleo.net.evil.test/careersection/ex/jobsearch.ftl?lang=en",
        "https://acme.taleo.net@evil.test/careersection/ex/jobsearch.ftl?lang=en",
        "https://www.taleo.net/careersection/ex/jobsearch.ftl?lang=en",
        "https://careers.acme.example/careersection/ex/jobsearch.ftl?lang=en",
        "https://acme.taleo.net/careersection/ex/jobsearch.ftl?lang=fr",
        "https://acme.taleo.net/careersection/ex/jobdetail.ftl?job=abc&lang=en",
        "https://acme.taleo.net/careersection/ex/jobsearch.ftl?lang=en#frag",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, tenant=None):
        tenant = tenant or discover_tenant(ENTRY)
        context = ConnectorContext(
            ConnectorConfig(
                "taleo",
                tenant,
                "source-acme",
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
                retry_base_wait=0,
                retry_max_wait=1,
                retry_jitter=0,
            )
        )
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
            headers={"Authorization": "Bearer <redacted>", "X-Private": "fixture"},
            cookies={"source_session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return TaleoConnector(context), tenant, client

    return setup


def _page(name, *, content_type="text/html"):
    return httpx.Response(
        200, content=(FIX / name).read_bytes(), headers={"Content-Type": content_type}
    )


def _search(name, page_no=None):
    data = json.loads((FIX / name).read_text())
    if page_no is not None:
        data["pagingData"]["currentPageNo"] = page_no
    return httpx.Response(200, json=data)


def _empty_search(page_no):
    return httpx.Response(
        200,
        json={
            "pagingData": {"currentPageNo": page_no, "pageSize": 25, "totalCount": 2},
            "requisitionList": [],
        },
    )


def _handler(
    calls, *, sitemap_names=("sitemap.xml", "sitemap.xml"), search_page1="search_page1.json"
):
    state = {"sitemap": 0}

    def handle(request):
        calls.append(request)
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404, text="not found")
        if path.endswith("jobsearch.ftl"):
            # Bootstrap is a public read: no source credentials forwarded.
            assert {"authorization", "x-private"}.isdisjoint(request.headers)
            assert "source_session" not in request.headers.get("cookie", "")
            return httpx.Response(
                200,
                content=(FIX / "jobsearch.html").read_bytes(),
                headers={"Set-Cookie": "JSESSIONID=fixture-session; Path=/careersection"},
            )
        if path.endswith("sitemap.jss"):
            name = sitemap_names[min(state["sitemap"], len(sitemap_names) - 1)]
            state["sitemap"] += 1
            return _page(name, content_type="text/xml")
        if path.endswith("searchjobs"):
            assert request.method == "POST"
            assert request.headers["tz"] == "GMT+00:00"
            assert request.headers["tzname"] == "GMT"
            assert "JSESSIONID=fixture-session" in request.headers.get("cookie", "")
            assert "authorization" not in request.headers
            body = json.loads(request.content)
            assert body["multilineEnabled"] is False
            page_no = body["pageNo"]
            if page_no == 1:
                return _search(search_page1, page_no=1)
            return _empty_search(page_no)
        if path.endswith("jobdetail.ftl"):
            job = request.url.params["job"]
            return _page(f"detail_{job}.html")
        raise AssertionError(f"unexpected {request.method} {request.url}")

    return handle


async def _collect(connector, tenant):
    postings = []
    cursor = None
    for _ in range(50):
        page = await connector.list_page(tenant, cursor)
        postings.extend(page.postings)
        if page.is_last:
            return postings, page
        cursor = page.next_cursor
        assert cursor
    raise AssertionError("listing did not terminate")


async def test_sitemap_union_proof_and_mapping(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        postings, page = await _collect(connector, tenant)
        # totalCount said 2; the union proof (not the count) yields 3.
        assert page.total_expected == 3
        assert closure_eligible(connector.completeness)
        by_id = {p.external_id: p for p in postings}
        assert set(by_id) == {"101", "102", "103"}
        assert by_id["101"].title == "Senior Planner"
        assert by_id["101"].location_raw == "United States-California-San Francisco"
        assert by_id["101"].posted_at_raw == "Dec 6, 2026"
        assert by_id["102"].location_raw == (
            "United States-Texas-Austin; United States-Texas-Dallas"
        )
        assert by_id["101"].description_html == ""
        assert by_id["101"].employment_type_raw is None
        # Sitemap-only id detail-resolved in-listing with its description.
        assert by_id["103"].title == "Geotechnical Lead"
        assert "Lead geotechnical work." in by_id["103"].description_html
        assert by_id["103"].source_url.endswith("jobdetail.ftl?job=103&lang=en")
        # Session jar discarded at listing end (W1B-M7).
        assert "JSESSIONID" not in str(client.cookies)


async def test_empty_board_on_verified_section(transport):
    calls = []

    def handle(request):
        calls.append(request)
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404, text="not found")
        if path.endswith("jobsearch.ftl"):
            return _page("jobsearch.html")
        if path.endswith("sitemap.jss"):
            return _page("sitemap_empty.xml", content_type="text/xml")
        if path.endswith("searchjobs"):
            body = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "pagingData": {
                        "currentPageNo": body["pageNo"],
                        "pageSize": 25,
                        "totalCount": 0,
                    },
                    "requisitionList": [],
                },
            )
        raise AssertionError(request.url)

    connector, tenant, client = transport(handle)
    async with client:
        postings, page = await _collect(connector, tenant)
        assert postings == []
        assert page.total_expected == 0


async def test_wrong_section_redirect_is_indeterminate(transport):
    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404, text="not found")
        if request.url.path.endswith("sitemap.jss"):
            return _page("sitemap_empty.xml", content_type="text/xml")
        return httpx.Response(302, headers={"Location": "https://acme.taleo.net/"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="redirect"):
            await connector.list_page(tenant)


async def test_missing_portal_no_hard_fails(transport):
    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404, text="not found")
        if request.url.path.endswith("sitemap.jss"):
            return _page("sitemap_empty.xml", content_type="text/xml")
        return _page("jobsearch_no_portal.html")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="portalNo"):
            await connector.list_page(tenant)


async def test_sitemap_drift_fails_incomplete(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(calls, sitemap_names=("sitemap.xml", "sitemap_drift.xml"))
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="drifted"):
            await _collect(connector, tenant)


async def test_search_post_single_attempt(transport):
    posts = []

    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404, text="not found")
        if request.url.path.endswith("jobsearch.ftl"):
            return _page("jobsearch.html")
        if request.url.path.endswith("sitemap.jss"):
            return _page("sitemap.xml", content_type="text/xml")
        posts.append(request)
        return httpx.Response(500, text="An Error Occurred in TEE")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPStatusError):
            await connector.list_page(tenant)
        # D08-03: unverified POST semantics stay single-attempt even
        # though the context allows 2 attempts for GETs.
        assert len(posts) == 1


async def test_robots_disallow_fails_closed(transport):
    calls = []

    def handle(request):
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(
                200, text="User-agent: *\nDisallow: /careersection/\n"
            )
        raise AssertionError("no fetch may follow a robots disallow")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="robots-disallowed"):
            await connector.list_page(tenant)
        assert calls == ["/robots.txt"]


async def test_column_profile_tolerance(transport):
    tenant = Tenant(
        "acme:ex",
        ENTRY,
        config={
            "column_profile": {
                "title_idx": 1,
                "location_idxs": [0],
                "date_idx": 2,
                "employment_idx": 3,
            }
        },
    )
    calls = []

    def handle(request):
        calls.append(request)
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404, text="not found")
        if path.endswith("jobsearch.ftl"):
            return _page("jobsearch.html")
        if path.endswith("sitemap.jss"):
            return httpx.Response(
                200,
                text=(
                    '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    "<url><loc>https://acme.taleo.net/careersection/ex/jobdetail.ftl"
                    "?job=201&amp;lang=en</loc></url></urlset>"
                ),
            )
        if path.endswith("searchjobs"):
            body = json.loads(request.content)
            if body["pageNo"] == 1:
                return _search("search_alt_profile.json", page_no=1)
            return _empty_search(body["pageNo"])
        raise AssertionError(request.url)

    connector, tenant, client = transport(handle, tenant=tenant)
    async with client:
        postings, page = await _collect(connector, tenant)
        assert page.total_expected == 1
        posting = postings[0]
        assert posting.title == "Nurse Practitioner"
        assert posting.location_raw == "Canada-Ontario-Toronto"
        assert posting.posted_at_raw == "2026-12-01"
        assert posting.employment_type_raw == "Full-time"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.pop("pagingData"),
        lambda d: d["pagingData"].update(pageSize=50),
        lambda d: d["pagingData"].update(currentPageNo=9),
        lambda d: d["requisitionList"][0].pop("contestNo"),
        lambda d: d["requisitionList"][0].update(linkedColumn=7),
        lambda d: d["requisitionList"].append(
            {**d["requisitionList"][0], "column": ["Changed Title", "[]", "Dec 6, 2026"]}
        ),
        lambda d: d["requisitionList"][1].update(column=["Only", "Two"]),
    ],
)
async def test_a15_contract_pins(transport, mutate):
    def handle(request):
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404, text="not found")
        if path.endswith("jobsearch.ftl"):
            return _page("jobsearch.html")
        if path.endswith("sitemap.jss"):
            return _page("sitemap.xml", content_type="text/xml")
        if path.endswith("searchjobs"):
            data = json.loads((FIX / "search_page1.json").read_text())
            mutate(data)
            return httpx.Response(200, json=data)
        raise AssertionError(request.url)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_fetch_detail_decodes_initial_history(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        postings, _page_result = await _collect(connector, tenant)
        target = next(p for p in postings if p.external_id == "101")
        detailed = await connector.fetch_detail(tenant, target)
        assert isinstance(detailed, TaleoPosting)
        assert "<p>Plan laboratories.</p>" in detailed.description_html
        assert "<li>CAD</li>" in detailed.description_html
        # Already-detailed postings are returned without a fetch.
        again = await connector.fetch_detail(tenant, detailed)
        assert again is detailed


async def test_fetch_detail_missing_history_fails(transport):
    def handle(request):
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404, text="not found")
        if path.endswith("jobsearch.ftl"):
            return _page("jobsearch.html")
        if path.endswith("jobdetail.ftl"):
            return _page("detail_no_history.html")
        raise AssertionError(request.url)

    connector, tenant, client = transport(handle)
    async with client:
        posting = TaleoPosting(
            external_id="101",
            title="Senior Planner",
            source_url="https://acme.taleo.net/careersection/ex/jobdetail.ftl?job=101&lang=en",
            apply_urls=(),
            tenant_key=tenant.tenant_key,
            source_id="source-acme",
        )
        with pytest.raises(ConnectorParseError, match="initialHistory"):
            await connector.fetch_detail(tenant, posting)


async def test_description_session_tokens_canonicalized(transport):
    """ERR-D-2026-013: session-varying tokens never churn the hash."""
    base = _page("detail_101.html").text
    encoded_a = (
        "%3Ca%20href%3D%22https%3A%2F%2Facme.taleo.net%2Fx%3B"
        "jsessionid%3DAAAA1111%3Fy%3D1%22%3Eapply%3C%2Fa%3E"
    )
    encoded_b = (
        "%3Ca%20href%3D%22https%3A%2F%2Facme.taleo.net%2Fx%3B"
        "jsessionid%3DBBBB2222%3Fsessionid%3DCCCC%26y%3D1%22%3Eapply%3C%2Fa%3E"
    )
    variant_a = base.replace("%3C%2Fp%3E", encoded_a + "%3C%2Fp%3E", 1)
    variant_b = base.replace("%3C%2Fp%3E", encoded_b + "%3C%2Fp%3E", 1)
    assert variant_a != variant_b and variant_a != base

    def make_handler(body):
        def handle(request):
            path = request.url.path
            if path == "/robots.txt":
                return httpx.Response(404, text="not found")
            if path.endswith("jobsearch.ftl"):
                return _page("jobsearch.html")
            if path.endswith("jobdetail.ftl"):
                return httpx.Response(200, text=body)
            raise AssertionError(request.url)

        return handle

    descriptions = []
    for body in (variant_a, variant_b):
        connector, tenant, client = transport(make_handler(body))
        async with client:
            posting = TaleoPosting(
                external_id="101",
                title="Senior Planner",
                source_url="https://acme.taleo.net/careersection/ex/jobdetail.ftl?job=101&lang=en",
                apply_urls=(),
                tenant_key=tenant.tenant_key,
                source_id="source-acme",
            )
            detail = await connector.fetch_detail(tenant, posting)
            descriptions.append(detail.description_html)
    assert descriptions[0] == descriptions[1]
    assert "jsessionid" not in descriptions[0].lower()
    assert "sessionid" not in descriptions[0].lower()


async def test_detail_identity_mismatch_fails(transport):
    def handle(request):
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404, text="not found")
        if path.endswith("jobsearch.ftl"):
            return _page("jobsearch.html")
        if path.endswith("jobdetail.ftl"):
            return _page("detail_103.html")  # names 103, asked for 101
        raise AssertionError(request.url)

    connector, tenant, client = transport(handle)
    async with client:
        posting = TaleoPosting(
            external_id="101",
            title="Senior Planner",
            source_url="https://acme.taleo.net/careersection/ex/jobdetail.ftl?job=101&lang=en",
            apply_urls=(),
            tenant_key=tenant.tenant_key,
            source_id="source-acme",
        )
        with pytest.raises(ConnectorParseError, match="identity"):
            await connector.fetch_detail(tenant, posting)


async def test_identical_overlap_rows_deduplicated(transport):
    """Rows reappearing across pages (DOCUMENTED) dedup by identity."""

    def handle(request):
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404, text="not found")
        if path.endswith("jobsearch.ftl"):
            return _page("jobsearch.html")
        if path.endswith("sitemap.jss"):
            return _page("sitemap.xml", content_type="text/xml")
        if path.endswith("searchjobs"):
            body = json.loads(request.content)
            if body["pageNo"] == 1:
                return _search("search_page1.json", page_no=1)
            if body["pageNo"] == 2:
                # Page 2 repeats page 1 verbatim (overlap), adds nothing.
                return _search("search_page1.json", page_no=2)
            return _empty_search(body["pageNo"])
        if path.endswith("jobdetail.ftl"):
            return _page("detail_103.html")
        raise AssertionError(request.url)

    connector, tenant, client = transport(handle)
    async with client:
        postings, page = await _collect(connector, tenant)
        assert page.total_expected == 3
        assert sorted(p.external_id for p in postings) == ["101", "102", "103"]


async def test_cursor_tamper_rejected(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        with pytest.raises(ValueError, match="cursor"):
            await connector.list_page(tenant, "v9.1.0.0.0.0.0")


def test_dep_c16_declaration():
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
    assert "25,000/day" in DEP_C_16["rate_domain"]
    assert "totalCount never" in DEP_C_16["coverage_claim_basis"]
