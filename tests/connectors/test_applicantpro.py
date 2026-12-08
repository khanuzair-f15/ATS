"""ApplicantPro: sanitized capture fixtures and MockTransport only.

This suite carries the shared-core contract and schema-drift tests for the
first slice (undocumented endpoints: drift fails loudly, never silently).
iSolvedHire acceptance is independent in ``test_isolvedhire.py``.
"""

import copy
import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.applicantpro import (
    SPEC,
    ApplicantProConnector,
    ApplicantProPosting,
    discover_tenant,
)
from jobindex.connectors.applicantpro_core import parse_feeds_index, parse_sitemap
from jobindex.connectors.base import Connector, Tenant, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    DeadlineExceeded,
    RateLimitConfig,
    classify_error,
)
from jobindex.db.enums import EmploymentType, RemoteStatus, SalaryPeriod, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "applicantpro"
HOST = "https://skullcandy.applicantpro.com"
LIST_URL = HOST + "/core/jobs/7065?getParams=%7B%7D"


def load(name):
    return json.loads((FIX / name).read_text())


class Router:
    """Path-routed MockTransport handler recording every call."""

    def __init__(self):
        self.calls = []
        self.routes = {}

    def add(self, path, response):
        self.routes[path] = response
        return self

    def __call__(self, request):
        self.calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        if request.url.query:
            path = f"{path}?{request.url.query.decode()}"
        response = self.routes.get(path)
        if response is None:
            return httpx.Response(404, text="unrouted fixture path")
        return response(request) if callable(response) else response


def standard_router(listing=None, sitemap="sitemap.xml", board="board.html"):
    router = Router()
    router.add("/jobs/", httpx.Response(200, content=(FIX / board).read_bytes()))
    router.add(
        "/core/jobs/7065?getParams=%7B%7D",
        httpx.Response(200, json=listing if listing is not None else load("listing.json")),
    )
    router.add("/job_site_map.xml", httpx.Response(200, content=(FIX / sitemap).read_bytes()))
    router.add(
        "/core/jobs/7065/4242640/job-details",
        httpx.Response(200, json=load("detail_4242640.json")),
    )
    return router


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, tenant=None):
        tenant = tenant or discover_tenant(HOST + "/jobs/")
        context = ConnectorContext(
            ConnectorConfig(
                "applicantpro",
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
        return ApplicantProConnector(context), tenant, client, context

    return setup


def config_tenant(domain_id=7065):
    base = discover_tenant(HOST + "/jobs/")
    return Tenant(base.tenant_key, base.entry_url, config={"domain_id": domain_id})


# ---------------------------------------------------------------- discovery


@pytest.mark.parametrize(
    "url",
    [
        HOST,
        HOST + "/",
        HOST + "/jobs",
        HOST + "/jobs/",
        HOST + "/jobs/4242640",
        HOST + "/jobs/4242640/",
        HOST + "/jobs/4242640.html",
        "https://SkullCandy.applicantpro.com/jobs/",
        "https://acme-co.applicantpro.com/jobs/",
    ],
)
def test_discovery(url):
    tenant = discover_tenant(url)
    assert tenant.entry_url == f"https://{tenant.tenant_key}.applicantpro.com/jobs/"
    assert discover_tenant(HOST + "/jobs/4242640.html") == discover_tenant(HOST + "/jobs/")


@pytest.mark.parametrize(
    "url",
    [
        "https://skullcandy.isolvedhire.com/jobs/",
        "https://feeds.applicantpro.com/site_map_index.xml",
        "https://www.applicantpro.com/jobs/",
        "https://api.applicantpro.com/jobs/",
        HOST + "/jobs/abc",
        HOST + "/jobs/4242640/apply",
        HOST + "/core/jobs/7065",
        HOST + "/jobs?x=1",
        HOST + "/jobs#x",
        HOST + "/jobs/../x",
        HOST + "/jobs/a%2Fb",
        "http://skullcandy.applicantpro.com/jobs/",
        "https://skullcandy.applicantpro.com.evil.test/jobs/",
        "https://skullcandy.applicantpro.com@evil.test/jobs/",
        "https://skullcandy.applicantpro.com:443/jobs/",
        "https://-bad.applicantpro.com/jobs/",
        "https://applicantpro.com/jobs/",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


# ------------------------------------------------------------------- oracle


async def test_listing_mapping_and_full_oracle(transport):
    router = standard_router()
    connector, tenant, client, _ = transport(router)
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert closure_eligible(connector.completeness)
        assert page.total_expected == 2 and page.http_status == 200
        assert [p.external_id for p in page.postings] == ["4242640", "4242491"]
        post = page.postings[0]
        assert isinstance(post, ApplicantProPosting)
        assert (post.platform_key, post.tenant_key, post.source_id, post.domain_id) == (
            "applicantpro",
            "skullcandy",
            "source-skullcandy",
            7065,
        )
        assert post.title == "Senior Manager, Creator and Social Commerce"
        assert post.source_url == HOST + "/jobs/4242640"
        assert post.apply_urls == (HOST + "/jobs/4242640",)
        assert post.location_raw == "Park City, UT, United States, 84098"
        assert post.remote_raw == "Onsite" and post.employment_type_raw == "Full Time"
        assert post.posted_at_raw == "Oct 13, 2026" and post.updated_at_raw is None
        assert post.salary_raw is None
        # orgTitle is an org-unit label, not the employer: raw only.
        assert post.company_raw is None and post.raw["orgTitle"] == "Digital - 131150"
        assert post.description_html == ""
        normalized = normalize_posting(post)
        assert normalized.remote_status is RemoteStatus.ONSITE
        assert normalized.employment_type is EmploymentType.FULL_TIME
    assert router.calls == [HOST + "/jobs/", LIST_URL, HOST + "/job_site_map.xml"]


async def test_sitemap_cross_check_extra_confirmed_removed(transport):
    router = standard_router(sitemap="sitemap_extra.xml")
    connector, tenant, client, _ = transport(router)
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 2 and page.total_expected == 2
    assert HOST + "/core/jobs/7065/9999999/job-details" in router.calls


async def test_sitemap_cross_check_extra_live_job_is_incomplete(transport):
    router = standard_router(sitemap="sitemap_extra.xml")
    detail = load("detail_4242500.json")
    detail["data"]["id"] = 9999999
    router.add("/core/jobs/7065/9999999/job-details", httpx.Response(200, json=detail))
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_sitemap_lag_does_not_block_full(transport):
    sitemap = (
        b"<?xml version='1.0' encoding='UTF-8'?>"
        b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<url><loc>https://skullcandy.applicantpro.com/jobs/4242640.html</loc></url>"
        b"</urlset>"
    )
    router = standard_router()
    router.add("/job_site_map.xml", httpx.Response(200, content=sitemap))
    connector, tenant, client, _ = transport(router)
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 2


async def test_sitemap_fallback_reconciles_short_listing(transport):
    router = standard_router(listing=load("listing_short.json"), sitemap="sitemap_short.xml")
    router.add(
        "/core/jobs/7065/4242500/job-details",
        httpx.Response(200, json=load("detail_4242500.json")),
    )
    connector, tenant, client, _ = transport(router)
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 3 and len(page.postings) == 3
        fallback = page.postings[2]
        assert fallback.external_id == "4242500"
        assert fallback.location_raw == "Park City"
        assert fallback.employment_type_raw is None and fallback.remote_raw is None
        assert "Synthetic fallback description" in fallback.description_html
        assert "Synthetic benefits" in fallback.description_html


async def test_sitemap_fallback_shortfall_closes_nothing(transport):
    router = standard_router(listing=load("listing_short.json"), sitemap="sitemap.xml")
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_sitemap_fallback_detail_failure_closes_nothing(transport):
    router = standard_router(listing=load("listing_short.json"), sitemap="sitemap_short.xml")
    router.add("/core/jobs/7065/4242500/job-details", httpx.Response(500))
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(httpx.HTTPError):
            await connector.list_page(tenant)


async def test_empty_board_requires_and_gets_board_proof(transport):
    router = standard_router(listing=load("listing_empty.json"), sitemap="sitemap_empty.xml")
    connector, tenant, client, _ = transport(router, config_tenant())
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0
    # Config supplied the domainId, but the empty proof still fetched the board.
    assert HOST + "/jobs/" in router.calls


async def test_empty_board_sitemap_live_job_is_incomplete(transport):
    router = standard_router(listing=load("listing_empty.json"), sitemap="sitemap.xml")
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_unknown_tenant_is_never_an_empty_board(transport):
    router = Router().add("/jobs/", httpx.Response(404, text="no such tenant"))
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "not_found"


async def test_board_redirect_is_never_an_empty_board(transport):
    router = Router().add(
        "/jobs/", httpx.Response(302, headers={"Location": "https://www.applicantpro.com/"})
    )
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(httpx.HTTPStatusError) as exc:
            await connector.list_page(tenant)
        assert exc.value.response.status_code == 302


# ------------------------------------------------------------- domainId path


async def test_componentdata_domain_resolution(transport):
    router = standard_router(board="board_componentdata.html")
    connector, tenant, client, _ = transport(router)
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 2


async def test_conflicting_domain_ids_fail_loudly(transport):
    board = (FIX / "board.html").read_bytes() + (
        b"<script>componentData: { organizationId: 5319, domainId: 9999 }</script>"
    )
    router = standard_router()
    router.add("/jobs/", httpx.Response(200, content=board))
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_missing_domain_id_fails_loudly(transport):
    router = standard_router()
    router.add("/jobs/", httpx.Response(200, content=b"<html><body>jobs</body></html>"))
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_config_domain_id_skips_board_when_listing_succeeds(transport):
    router = standard_router()
    connector, tenant, client, _ = transport(router, config_tenant())
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 2
    assert HOST + "/jobs/" not in router.calls
    assert all("fixture-not-a-secret" not in call for call in router.calls)


async def test_stale_config_domain_id_reresolves_from_board(transport):
    router = standard_router()
    connector, tenant, client, _ = transport(router, config_tenant(9999))
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 2
    assert router.calls[0] == HOST + "/core/jobs/9999?getParams=%7B%7D"
    assert HOST + "/jobs/" in router.calls and LIST_URL in router.calls


async def test_invalid_config_domain_id_rejected(transport):
    router = standard_router()
    bad = Tenant("skullcandy", HOST + "/jobs/", config={"domain_id": "x1"})
    connector, tenant, client, _ = transport(router, bad)
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant)


# ------------------------------------------------------------------- detail


async def test_detail_merges_description_and_checks_identity(transport):
    router = standard_router()
    connector, tenant, client, _ = transport(router)
    async with client:
        [post, _] = (await connector.list_page(tenant)).postings
        detailed = await connector.fetch_detail(tenant, post)
        assert "Synthetic fixture description" in detailed.description_html
        assert detailed.location_raw == post.location_raw
        assert detailed.raw == post.raw
        assert router.calls[-1] == HOST + "/core/jobs/7065/4242640/job-details"


async def test_detail_identity_mismatch_fails(transport):
    router = standard_router()
    detail = load("detail_4242640.json")
    detail["data"]["id"] = 4242491
    router.add("/core/jobs/7065/4242640/job-details", httpx.Response(200, json=detail))
    connector, tenant, client, _ = transport(router)
    async with client:
        [post, _] = (await connector.list_page(tenant)).postings
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)


async def test_detail_benefits_appended_when_present(transport):
    router = standard_router()
    detail = load("detail_4242640.json")
    detail["data"]["benefits"] = "<p>Synthetic benefits.</p>"
    router.add("/core/jobs/7065/4242640/job-details", httpx.Response(200, json=detail))
    connector, tenant, client, _ = transport(router)
    async with client:
        [post, _] = (await connector.list_page(tenant)).postings
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.description_html.endswith("<p>Synthetic benefits.</p>")


async def test_detail_source_isolation(transport):
    router = standard_router()
    connector, tenant, client, _ = transport(router)
    other, acme, other_client, _ = transport(
        Router(), discover_tenant("https://acme.applicantpro.com/jobs/")
    )
    async with client, other_client:
        [post, _] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.fetch_detail(acme, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="1")


async def test_second_tenant_salary_and_hybrid(transport):
    router = Router()
    router.add("/jobs/", httpx.Response(200, content=(FIX / "board_acme.html").read_bytes()))
    router.add(
        "/core/jobs/1234?getParams=%7B%7D", httpx.Response(200, json=load("listing_acme.json"))
    )
    router.add(
        "/job_site_map.xml", httpx.Response(200, content=(FIX / "sitemap_acme.xml").read_bytes())
    )
    connector, tenant, client, _ = transport(
        router, discover_tenant("https://acme.applicantpro.com/jobs/")
    )
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.salary_raw == "90000 - 120000 USD per year"
        assert post.remote_raw == "Hybrid"
        normalized = normalize_posting(post)
        assert normalized.remote_status is RemoteStatus.HYBRID
        assert normalized.salary_min == Decimal("90000.00")
        assert normalized.salary_max == Decimal("120000.00")
        assert normalized.salary_currency == "USD"
        assert normalized.salary_period is SalaryPeriod.YEAR


# ------------------------------------------------------- drift contract (core)

JOB_FIELDS = [
    "id",
    "title",
    "city",
    "subdomain",
    "iso3",
    "siteId",
    "startDateRef",
    "orgTitle",
    "parentTitle",
    "domainName",
    "stateName",
    "workplaceType",
    "employmentType",
    "payRate",
    "payType",
    "payTypeFrame",
    "payDetails",
    "minSalary",
    "maxSalary",
    "jobLocation",
    "jobUrl",
]
INT_FIELDS = {"id", "siteId"}
SALARY_FIELDS = {"payRate", "minSalary", "maxSalary"}


def mutated_listing(mutator):
    data = load("listing.json")
    mutator(data)
    return data


async def assert_parse_error(transport, data):
    router = standard_router(listing=data)
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


@pytest.mark.parametrize("field", JOB_FIELDS)
async def test_drift_renamed_job_field_fails_loudly(transport, field):
    def rename(data):
        job = data["data"]["jobs"][0]
        job[field + "_renamed"] = job.pop(field)

    await assert_parse_error(transport, mutated_listing(rename))


@pytest.mark.parametrize("field", JOB_FIELDS)
async def test_drift_retyped_job_field_fails_loudly(transport, field):
    def retype(data):
        data["data"]["jobs"][0][field] = {} if field in SALARY_FIELDS else 42

    await assert_parse_error(transport, mutated_listing(retype))


async def test_drift_renamed_workplace_type_proves_loud_failure(transport):
    """The named drift test: a renamed key must never become a silent null."""

    def rename(data):
        job = data["data"]["jobs"][0]
        job["workplace_type"] = job.pop("workplaceType")

    await assert_parse_error(transport, mutated_listing(rename))


@pytest.mark.parametrize(
    "mutator",
    [
        lambda d: d.pop("success"),
        lambda d: d.update(success=False),
        lambda d: d.update(success="yes"),
        lambda d: d.pop("message"),
        lambda d: d.update(message=42),
        lambda d: d.pop("data"),
        lambda d: d.update(data=[]),
        lambda d: d["data"].pop("jobs"),
        lambda d: d["data"].update(jobs={}),
        lambda d: d["data"].pop("jobCount"),
        lambda d: d["data"].update(jobCount="2"),
        lambda d: d["data"].update(jobCount=True),
        lambda d: d["data"].update(jobCount=-1),
        lambda d: d["data"].update(jobCount=1),
        lambda d: d["data"]["jobs"].append(copy.deepcopy(d["data"]["jobs"][0])),
        lambda d: d["data"]["jobs"][0].update(id=0),
        lambda d: d["data"]["jobs"][0].update(title="  "),
        lambda d: d["data"]["jobs"][0].update(subdomain="other"),
        lambda d: d["data"]["jobs"][0].update(siteId=9999),
        lambda d: d["data"]["jobs"][0].update(domainName="isolvedhire.com"),
        lambda d: d["data"]["jobs"][0].update(iso3="US"),
        lambda d: d["data"].update(jobs=["nope"]),
    ],
)
async def test_drift_envelope_and_identity_fail_loudly(transport, mutator):
    await assert_parse_error(transport, mutated_listing(mutator))


@pytest.mark.parametrize(
    "url",
    [
        "https://other.applicantpro.com/jobs/4242640",
        "https://skullcandy.isolvedhire.com/jobs/4242640",
        "https://skullcandy.applicantpro.com/jobs/4242491",
        "https://skullcandy.applicantpro.com/jobs/4242640.html",
        "https://skullcandy.applicantpro.com/jobs/4242640?x=1",
        "http://skullcandy.applicantpro.com/jobs/4242640",
        "javascript:alert(1)",
        "",
    ],
)
async def test_job_url_shape_rejected(transport, url):
    await assert_parse_error(
        transport, mutated_listing(lambda d: d["data"]["jobs"][0].update(jobUrl=url))
    )


DETAIL_FIELDS = ["id", "title", "city", "benefits", "description"]


@pytest.mark.parametrize("field", DETAIL_FIELDS)
async def test_drift_detail_field_fails_loudly(transport, field):
    router = standard_router()
    detail = load("detail_4242640.json")
    detail["data"][field + "_renamed"] = detail["data"].pop(field)
    router.add("/core/jobs/7065/4242640/job-details", httpx.Response(200, json=detail))
    connector, tenant, client, _ = transport(router)
    async with client:
        [post, _] = (await connector.list_page(tenant)).postings
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)


async def test_php_error_html_body_is_parse_error(transport):
    router = standard_router()
    router.add(
        "/core/jobs/7065?getParams=%7B%7D",
        httpx.Response(200, content=b"<html>Json::decodeStatic() null given</html>"),
    )
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_deeply_nested_json_rejected_by_bounded_parser(transport):
    router = standard_router()
    router.add(
        "/core/jobs/7065?getParams=%7B%7D",
        httpx.Response(200, content=b"[" * 500 + b"]" * 500),
    )
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_large_board_fixture_reconciles(transport):
    base = load("listing.json")["data"]["jobs"][0]
    jobs = []
    for n in range(2000):
        job = copy.deepcopy(base)
        job["id"] = 5000000 + n
        job["jobUrl"] = f"https://skullcandy.applicantpro.com/jobs/{5000000 + n}"
        jobs.append(job)
    data = load("listing.json")
    data["data"]["jobs"] = jobs
    data["data"]["jobCount"] = 2000
    locs = "".join(
        f"<url><loc>https://skullcandy.applicantpro.com/jobs/{5000000 + n}.html</loc></url>"
        for n in range(2000)
    )
    sitemap = (
        "<?xml version='1.0' encoding='UTF-8'?>"
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + locs + "</urlset>"
    ).encode()
    router = standard_router(listing=data)
    router.add("/job_site_map.xml", httpx.Response(200, content=sitemap))
    connector, tenant, client, _ = transport(router)
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 2000 and page.total_expected == 2000


# ------------------------------------------------------------- sitemap/feeds


def test_feeds_index_parse():
    pairs = parse_feeds_index((FIX / "feeds_index.xml").read_bytes(), SPEC)
    assert len(pairs) == 12
    assert all(url.endswith("/job_site_map.xml") for _, url in pairs)
    assert ("hxhisgoated", "https://hxhisgoated.applicantpro.com/job_site_map.xml") in pairs


def test_sitemap_parse_rejects_foreign_and_dtd():
    with pytest.raises(ConnectorParseError):
        parse_sitemap(
            b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<url><loc>https://evil.test/jobs/1.html</loc></url></urlset>",
            SPEC,
            "skullcandy",
        )
    with pytest.raises(ConnectorParseError):
        parse_sitemap(
            b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "x">]>'
            b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>',
            SPEC,
            "skullcandy",
        )
    with pytest.raises(ConnectorParseError):
        parse_sitemap((FIX / "feeds_index.xml").read_bytes(), SPEC, "skullcandy")


# ------------------------------------------------------------------ failures


@pytest.mark.parametrize(
    "status,attempts,kind,reresolves",
    [
        (404, 1, "not_found", True),
        (403, 1, "blocked", False),
        (429, 2, "rate_limited", False),
        (500, 2, "transient", False),
    ],
)
async def test_http_failures(transport, status, attempts, kind, reresolves):
    router = standard_router()
    router.add(
        "/core/jobs/7065?getParams=%7B%7D",
        httpx.Response(status, headers={"Retry-After": "0"}),
    )
    connector, tenant, client, _ = transport(router, config_tenant())
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        expected = [LIST_URL] * attempts + ([HOST + "/jobs/"] if reresolves else [])
        assert router.calls == expected


async def test_deadline_exceeded_closes_nothing(transport):
    import time

    router = standard_router()
    connector, tenant, client, context = transport(router)
    context.deadline = time.monotonic() - 1
    async with client:
        with pytest.raises(DeadlineExceeded):
            await connector.list_page(tenant)
    assert router.calls == []
