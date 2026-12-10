"""iSolvedHire: sanitized capture fixtures and MockTransport only.

Independent acceptance for the iSolvedHire parameterization of the shared
``/core/jobs/{domainId}`` core: own oracle (``len(jobs) == jobCount``, sitemap
only as shortfall fallback), own parameterization tests, own drift subset.
The exhaustive core contract inventory lives in ``test_applicantpro.py``.
"""

import copy
import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.applicantpro import ApplicantProPosting
from jobindex.connectors.applicantpro_core import parse_feeds_index
from jobindex.connectors.base import Connector, Tenant, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    DeadlineExceeded,
    RateLimitConfig,
    classify_error,
)
from jobindex.connectors.isolvedhire import (
    SPEC,
    ISolvedHireConnector,
    ISolvedHirePosting,
    discover_tenant,
)
from jobindex.db.enums import EmploymentType, RemoteStatus, SalaryPeriod, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "isolvedhire"
HOST = "https://isolved.isolvedhire.com"
LIST_URL = HOST + "/core/jobs/424?getParams=%7B%7D"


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


def standard_router(listing=None, sitemap="sitemap.xml"):
    router = Router()
    router.add("/jobs/", httpx.Response(200, content=(FIX / "board.html").read_bytes()))
    router.add(
        "/core/jobs/424?getParams=%7B%7D",
        httpx.Response(200, json=listing if listing is not None else load("listing.json")),
    )
    router.add("/sitemap.xml", httpx.Response(200, content=(FIX / sitemap).read_bytes()))
    router.add(
        "/core/jobs/424/1902333/job-details",
        httpx.Response(200, json=load("detail_1902333.json")),
    )
    return router


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, tenant=None):
        tenant = tenant or discover_tenant(HOST + "/jobs/")
        context = ConnectorContext(
            ConnectorConfig(
                "isolvedhire",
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
        return ISolvedHireConnector(context), tenant, client, context

    return setup


def config_tenant(domain_id=424):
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
        HOST + "/jobs/1902333",
        HOST + "/jobs/1902333.html",
        "https://acme.isolvedhire.com/jobs/",
    ],
)
def test_discovery(url):
    tenant = discover_tenant(url)
    assert tenant.entry_url == f"https://{tenant.tenant_key}.isolvedhire.com/jobs/"
    assert discover_tenant(HOST + "/jobs/1902333.html") == discover_tenant(HOST + "/jobs/")


@pytest.mark.parametrize(
    "url",
    [
        # An employer may live on either domain; the sibling domain is the
        # sibling platform, never this one.
        "https://isolved.applicantpro.com/jobs/",
        "https://acme.applicantpro.com/jobs/7001",
        "https://feeds.isolvedhire.com/site_map_index.xml",
        "https://www.isolvedhire.com/jobs/",
        HOST + "/sitemap.xml",
        HOST + "/jobs/abc",
        HOST + "/jobs?x=1",
        "http://isolved.isolvedhire.com/jobs/",
        "https://isolved.isolvedhire.com.evil.test/jobs/",
        "https://isolved.isolvedhire.com@evil.test/jobs/",
        "https://isolved.isolvedhire.com:443/jobs/",
    ],
)
def test_reject_unsafe_or_sibling_domain(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


# ------------------------------------------------------------------- oracle


async def test_listing_mapping_and_full_oracle_without_sitemap(transport):
    router = standard_router()
    connector, tenant, client, _ = transport(router)
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert closure_eligible(connector.completeness)
        assert page.total_expected == 6 and page.http_status == 200
        assert [p.external_id for p in page.postings] == [
            "1902333",
            "1906755",
            "1907546",
            "1902512",
            "1851834",
            "1902769",
        ]
        post = page.postings[0]
        assert isinstance(post, ISolvedHirePosting)
        assert (post.platform_key, post.tenant_key, post.source_id, post.domain_id) == (
            "isolvedhire",
            "isolved",
            "source-isolved",
            424,
        )
        assert post.title == "(Offshore) Principal AI Engineer"
        assert post.source_url == HOST + "/jobs/1902333"
        assert post.apply_urls == (HOST + "/jobs/1902333",)
        assert post.location_raw == "Hyderabad, Telangana, India"
        assert post.remote_raw == "Fully remote"
        assert post.employment_type_raw == "Full Time"
        assert post.posted_at_raw == "Nov 10, 2026" and post.updated_at_raw is None
        assert post.salary_raw is None
        assert post.company_raw is None
        assert post.raw["orgTitle"] == "Development : Software Architecture"
        assert normalize_posting(post).remote_status is RemoteStatus.REMOTE
        assert normalize_posting(post).employment_type is EmploymentType.FULL_TIME
        onsite = page.postings[1]
        assert onsite.remote_raw == "Onsite"
        assert normalize_posting(onsite).remote_status is RemoteStatus.ONSITE
        flexible = page.postings[2]
        # Verbatim upstream label; the connector does not editorialize it.
        assert flexible.remote_raw == "Work from home flexibility"
        placeholder = page.postings[3]
        assert placeholder.location_raw == "00000, US"  # upstream placeholder, verbatim
    # iSolvedHire parameterization: no sitemap fetch when the oracle holds.
    assert router.calls == [HOST + "/jobs/", LIST_URL]


async def test_sitemap_extra_id_does_not_block_full_without_cross_check(transport):
    router = standard_router(sitemap="sitemap_extra.xml")
    connector, tenant, client, _ = transport(router, config_tenant())
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 6
    assert router.calls == [LIST_URL]


async def test_sitemap_fallback_reconciles_short_listing(transport):
    router = standard_router(listing=load("listing_short.json"), sitemap="sitemap_extra.xml")
    router.add(
        "/core/jobs/424/1790061/job-details",
        httpx.Response(200, json=load("detail_1790061.json")),
    )
    connector, tenant, client, _ = transport(router)
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 7 and len(page.postings) == 7
        fallback = page.postings[-1]
        assert fallback.external_id == "1790061"
        assert fallback.location_raw == "Charlotte"
        assert "Synthetic fallback description" in fallback.description_html
    assert HOST + "/sitemap.xml" in router.calls


async def test_sitemap_fallback_shortfall_closes_nothing(transport):
    router = standard_router(listing=load("listing_short.json"), sitemap="sitemap.xml")
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_empty_board_requires_board_proof(transport):
    router = standard_router(listing=load("listing_empty.json"), sitemap="sitemap_empty.xml")
    connector, tenant, client, _ = transport(router, config_tenant())
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.total_expected == 0
    assert HOST + "/jobs/" in router.calls


async def test_unknown_tenant_is_never_an_empty_board(transport):
    router = Router().add("/jobs/", httpx.Response(404, text="no such tenant"))
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "not_found"


async def test_config_domain_id_skips_board_when_listing_succeeds(transport):
    router = standard_router()
    connector, tenant, client, _ = transport(router, config_tenant())
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 6
    assert router.calls == [LIST_URL]


# ------------------------------------------------------------------- detail


async def test_detail_merges_description_and_checks_identity(transport):
    router = standard_router()
    connector, tenant, client, _ = transport(router)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        detailed = await connector.fetch_detail(tenant, post)
        assert "Synthetic fixture description" in detailed.description_html
        assert detailed.raw == post.raw
        assert router.calls[-1] == HOST + "/core/jobs/424/1902333/job-details"


async def test_detail_identity_mismatch_fails(transport):
    router = standard_router()
    detail = load("detail_1902333.json")
    detail["data"]["id"] = 1906755
    router.add("/core/jobs/424/1902333/job-details", httpx.Response(200, json=detail))
    connector, tenant, client, _ = transport(router)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)


async def test_cross_platform_posting_rejected(transport):
    router = standard_router()
    connector, tenant, client, _ = transport(router)
    foreign = ApplicantProPosting(
        external_id="4242640",
        title="Foreign",
        source_url="https://skullcandy.applicantpro.com/jobs/4242640",
        apply_urls=("https://skullcandy.applicantpro.com/jobs/4242640",),
        tenant_key="isolved",
        source_id="source-isolved",
        domain_id=424,
    )
    async with client:
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="1")


async def test_second_tenant_salary_inr_monthly(transport):
    router = Router()
    router.add("/jobs/", httpx.Response(200, content=(FIX / "board_globex.html").read_bytes()))
    router.add(
        "/core/jobs/777?getParams=%7B%7D",
        httpx.Response(200, json=load("listing_globex.json")),
    )
    connector, tenant, client, _ = transport(
        router, discover_tenant("https://globex.isolvedhire.com/jobs/")
    )
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.salary_raw == "80000 - 100000 INR per month"
        normalized = normalize_posting(post)
        assert normalized.salary_min == Decimal("80000.00")
        assert normalized.salary_currency == "INR"
        assert normalized.salary_period is SalaryPeriod.MONTH
        assert normalized.remote_status is RemoteStatus.ONSITE


# ------------------------------------------------------------ drift (subset)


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


@pytest.mark.parametrize(
    "mutator",
    [
        lambda d: d["data"].pop("jobCount"),
        lambda d: d["data"].update(jobCount="6"),
        lambda d: d.update(success=False),
        lambda d: d["data"]["jobs"][0].update(id="1902333"),
        lambda d: d["data"]["jobs"][0].pop("workplaceType"),
        lambda d: d["data"]["jobs"][0].update(workplaceType=42),
        lambda d: d["data"]["jobs"][0].update(siteId=7065),
        lambda d: d["data"]["jobs"][0].update(domainName="applicantpro.com"),
        lambda d: d["data"]["jobs"][0].update(subdomain="skullcandy"),
        lambda d: d["data"]["jobs"][0].update(
            jobUrl="https://isolved.applicantpro.com/jobs/1902333"
        ),
        lambda d: d["data"].update(jobCount=5),
        lambda d: d["data"]["jobs"].append(copy.deepcopy(d["data"]["jobs"][0])),
    ],
)
async def test_drift_fails_loudly(transport, mutator):
    await assert_parse_error(transport, mutated_listing(mutator))


async def test_drift_detail_description_renamed_fails(transport):
    router = standard_router()
    detail = load("detail_1902333.json")
    detail["data"]["description_html"] = detail["data"].pop("description")
    router.add("/core/jobs/424/1902333/job-details", httpx.Response(200, json=detail))
    connector, tenant, client, _ = transport(router)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)


async def test_php_error_html_body_is_parse_error(transport):
    router = standard_router()
    router.add(
        "/core/jobs/424?getParams=%7B%7D",
        httpx.Response(200, content=b"<html>Json::decodeStatic() null given</html>"),
    )
    connector, tenant, client, _ = transport(router)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


# --------------------------------------------------------------------- feeds


def test_feeds_index_parse():
    pairs = parse_feeds_index((FIX / "feeds_index.xml").read_bytes(), SPEC)
    assert len(pairs) == 29
    assert ("isolved", "https://isolved.isolvedhire.com/job_site_map.xml") in pairs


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
        "/core/jobs/424?getParams=%7B%7D", httpx.Response(status, headers={"Retry-After": "0"})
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
