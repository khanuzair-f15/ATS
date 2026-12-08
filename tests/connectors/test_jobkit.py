"""Sanitized live-capture derivatives and MockTransport only. No public board calls."""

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
from jobindex.connectors.jobkit import JobKitConnector, JobKitPosting, discover_board
from jobindex.db.enums import RemoteStatus, SalaryPeriod, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "jobkit"
HOST = "jobs.rubyonrails.org"


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}",
        f"https://{HOST}/",
        f"https://{HOST}/jobs/44868-senior-software-engineer-doximity",
        "https://rails.jobkit.io/",
        "https://rails.jobkit.io/jobs/44868-senior-software-engineer-doximity/",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.entry_url == f"https://{tenant.tenant_key}/"


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/",
        f"https://user@{HOST}/",
        f"https://{HOST}:443/",
        "https://192.168.0.1/",
        "https://127.0.0.1/",
        f"https://{HOST}/?q=engineer",  # search is robots-disallowed, never a board URL
        f"https://{HOST}/jobs.json",
        f"https://{HOST}/jobs/44868.json",
        f"https://{HOST}/jobs/44868",
        f"https://{HOST}/jobs/abc-def",
        f"https://{HOST}/jobs/0-zero",
        f"https://{HOST}/about",
        f"https://{HOST}/a\\b",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, host=HOST):
        tenant = discover_board(f"https://{host}/")
        context = ConnectorContext(
            ConnectorConfig(
                "jobkit",
                tenant,
                "source-" + host,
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
            headers={"Authorization": "Bearer fixture", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return JobKitConnector(context), tenant, client

    return setup


def _board(calls, *, jobs="jobs.json", sitemap="sitemap.xml", detail_status=200):
    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert "q=" not in str(request.url)  # robots-disallowed search is never used
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        if path == "/jobs.json":
            return httpx.Response(200, content=(FIX / jobs).read_bytes())
        if path == "/sitemap.xml":
            return httpx.Response(200, content=(FIX / sitemap).read_bytes())
        if path.startswith("/jobs/") and path.endswith(".json"):
            if detail_status != 200:
                return httpx.Response(detail_status)
            name = f"detail_{path[len('/jobs/') : -len('.json')]}.json"
            return httpx.Response(200, content=(FIX / name).read_bytes())
        return httpx.Response(404)

    return handle


async def test_mapping_salary_and_apply_rules(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 2 and page.http_status == 200
        first, second = page.postings
        assert isinstance(first, JobKitPosting)
        assert (first.platform_key, first.tenant_key, first.source_id) == (
            "jobkit",
            HOST,
            "source-" + HOST,
        )
        assert first.external_id == "44835"  # sorted by id
        second, first = first, second
        assert first.external_id == "44868"
        assert first.title == "Senior Software Engineer"  # stripped
        assert first.company_raw == "Doximity"
        assert first.employment_type_raw == "Full-time"
        assert first.remote_raw == "remote"
        assert first.source_url == f"https://{HOST}/jobs/44868-senior-software-engineer-doximity"
        assert first.apply_urls == ("https://example.com/apply/44868",)
        assert first.posted_at_raw == "2026-12-02T10:00:00Z"
        assert first.updated_at_raw == "2026-12-02"  # sitemap lastmod
        normalized = normalize_posting(first)
        assert normalized.remote_status is RemoteStatus.REMOTE
        assert normalized.salary_min == 165000
        assert normalized.salary_max == 227000
        assert normalized.salary_currency == "USD"
        assert normalized.salary_period is SalaryPeriod.YEAR
        # Email application: apply via the job page; the address is persisted nowhere.
        assert second.apply_urls == (second.source_url,)
        assert "jobs@example.com" not in json.dumps(second.raw)
        assert "application_url" not in second.raw
        assert second.remote_raw == "hybrid"
        assert second.salary_raw is None
        detailed = await connector.fetch_detail(tenant, first)
        assert detailed.external_id == "44868"
        assert detailed.source_url == first.source_url
    assert calls[0] == f"https://{HOST}/jobs.json"
    assert f"https://{HOST}/sitemap.xml" in calls
    assert f"https://{HOST}/jobs/44868.json" in calls


async def test_empty_board_is_valid_complete_listing(transport):
    connector, tenant, client = transport(
        _board([], jobs="empty_jobs.json", sitemap="empty_sitemap.xml")
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_sitemap_extra_job_resolved_via_detail(transport):
    calls = []
    connector, tenant, client = transport(_board(calls, sitemap="sitemap_extra.xml"))
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 3
        assert [p.external_id for p in page.postings] == ["44802", "44835", "44868"]
        resolved = page.postings[0]
        assert resolved.company_raw == "Intoo"
        assert resolved.remote_raw == "onsite"
        assert resolved.updated_at_raw == "2026-11-13"
    assert f"https://{HOST}/jobs/44802.json" in calls


async def test_sitemap_extra_job_unresolvable_is_incomplete(transport):
    connector, tenant, client = transport(
        _board([], sitemap="sitemap_extra.xml", detail_status=404)
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="incomplete"):
            await connector.list_page(tenant)


async def test_array_surplus_over_sitemap_is_incomplete_not_complete(transport):
    jobs = json.loads((FIX / "jobs.json").read_text())
    jobs.append(json.loads((FIX / "detail_44802.json").read_text()))

    def handle(request):
        if request.url.path == "/jobs.json":
            return httpx.Response(200, json=jobs)
        return httpx.Response(200, content=(FIX / "sitemap.xml").read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        # discovered (3) != total_expected (2): ingestion records an
        # incomplete listing, so nothing closes.
        assert len(page.postings) == 3 and page.total_expected == 2


async def test_sitemap_failure_never_complete(transport):
    def handle(request):
        if request.url.path == "/jobs.json":
            return httpx.Response(200, content=(FIX / "jobs.json").read_bytes())
        return httpx.Response(500)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError):
            await connector.list_page(tenant)


async def test_jobs_json_404_means_not_a_jobkit_tenant(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(404))
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "not_found"


async def test_unknown_arrangement_leaves_remote_null(transport):
    jobs = json.loads((FIX / "jobs.json").read_text())
    jobs[0]["arrangement"] = "flexible"
    jobs[1]["arrangement"] = None

    def handle(request):
        if request.url.path == "/jobs.json":
            return httpx.Response(200, json=jobs)
        return httpx.Response(200, content=(FIX / "sitemap.xml").read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        assert all(p.remote_raw is None for p in page.postings)
        assert page.postings[1].raw["arrangement"] == "flexible"  # verbatim kept in raw


async def test_tenant_isolation_and_cursor(transport):
    connector, tenant, client = transport(_board([]))
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), "rails.jobkit.io"
    )
    async with client, other_client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="1")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda j: j.pop("id"),
        lambda j: j.update(id="44868"),
        lambda j: j.update(title="  "),
        lambda j: j.update(title=42),
        lambda j: j.update(description=42),
        lambda j: j.update(term={"name": 42}),
        lambda j: j.update(term=42),
        lambda j: j.update(arrangement=42),
        lambda j: j.update(salary={"min": 1}),
        lambda j: j.update(salary_currency=42),
        lambda j: j.update(application_url="javascript:alert(1)"),
        lambda j: j.update(application_url=None),
        lambda j: j.update(created_at=20261202),
        lambda j: j.update(company=42),
    ],
)
async def test_contract_violations_raise_parse_error(transport, mutate):
    jobs = json.loads((FIX / "jobs.json").read_text())
    mutate(jobs[0])
    connector, tenant, client = transport(_mutated(jobs))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


def _mutated(jobs):
    def handle(request):
        if request.url.path == "/jobs.json":
            return httpx.Response(200, json=jobs)
        return httpx.Response(200, content=(FIX / "sitemap.xml").read_bytes())

    return handle


async def test_duplicate_id_in_array_raises(transport):
    jobs = json.loads((FIX / "jobs.json").read_text())
    jobs[1]["id"] = jobs[0]["id"]
    connector, tenant, client = transport(_mutated(jobs))
    async with client:
        with pytest.raises(ConnectorParseError, match="Duplicate"):
            await connector.list_page(tenant)


async def test_sitemap_job_url_on_foreign_host_raises(transport):
    sitemap = (FIX / "sitemap.xml").read_text().replace(HOST, "evil.test")

    def handle(request):
        if request.url.path == "/jobs.json":
            return httpx.Response(200, content=(FIX / "jobs.json").read_bytes())
        return httpx.Response(200, text=sitemap)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="leaves the tenant host"):
            await connector.list_page(tenant)


async def test_malformed_sitemap_raises_parse_error(transport):
    def handle(request):
        if request.url.path == "/jobs.json":
            return httpx.Response(200, content=(FIX / "jobs.json").read_bytes())
        return httpx.Response(200, content=b"<urlset><url>")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [(403, 1, "blocked"), (429, 2, "rate_limited"), (500, 2, "transient")],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.path)
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["/jobs.json"] * attempts
