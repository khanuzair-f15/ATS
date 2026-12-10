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
from jobindex.connectors.wpjobmanager import (
    NotApiTenantError,
    WpJobManagerConnector,
    WpJobManagerPosting,
    discover_board,
)
from jobindex.db.enums import RemoteStatus, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "wpjobmanager"
HOST = "land8.com"


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}",
        f"https://{HOST}/",
        f"https://{HOST}/jobs",
        f"https://{HOST}/jobs/",
        f"https://{HOST}/job/senior-architect/",
        f"https://{HOST}/job/senior-architect",
        "https://jobs.example.co.uk/job/x-1/",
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
        f"https://user:pass@{HOST}/",
        f"https://{HOST}:443/",
        f"https://{HOST}:8443/",
        "https://192.168.1.10/",
        "https://10.0.0.5/job/x/",
        "https://8.8.8.8/",
        "https://[::1]/",
        f"https://{HOST}/?s=engineer",
        f"https://{HOST}/#jobs",
        f"https://{HOST}/wp-admin/",
        f"https://{HOST}/job/",
        f"https://{HOST}/job/a/b/",
        f"https://{HOST}/a\\b",
        f"https://{HOST}/a\nb",
        "https://localhost/",
        "https://nodot/",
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
                "wpjobmanager",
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
        return WpJobManagerConnector(context), tenant, client

    return setup


def _headers(total, pages):
    return {"X-WP-Total": str(total), "X-WP-TotalPages": str(pages)}


def _site(calls, *, listing=None, total=2, pages=1, probe="probe_index.json", terms_status=200):
    listing = (
        listing if listing is not None else json.loads((FIX / "land8_listing.json").read_text())
    )

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        if path == "/wp-json/":
            return httpx.Response(200, content=(FIX / probe).read_bytes())
        if path == "/wp-json/wp/v2/job-types":
            if terms_status != 200:
                return httpx.Response(terms_status, json={"code": "rest_no_route"})
            return httpx.Response(200, content=(FIX / "land8_terms.json").read_bytes())
        if path == "/wp-json/wp/v2/job-listings":
            return httpx.Response(200, json=listing, headers=_headers(total, pages))
        if path.startswith("/wp-json/wp/v2/job-listings/"):
            return httpx.Response(200, content=(FIX / "land8_detail.json").read_bytes())
        return httpx.Response(404, content=(FIX / "rest_no_route.json").read_bytes())

    return handle


async def test_mapping_apply_rules_and_remote_inference(transport):
    calls = []
    connector, tenant, client = transport(_site(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 2 and page.http_status == 200
        first, second = page.postings
        assert isinstance(first, WpJobManagerPosting)
        assert (first.platform_key, first.tenant_key, first.source_id) == (
            "wpjobmanager",
            HOST,
            "source-" + HOST,
        )
        assert first.external_id == f"{HOST}:3566885"
        assert first.title == "Senior Landscape Architect"
        assert first.company_raw == "Benner Reibel Landscape Architecture"
        assert first.location_raw == "Los Angeles, CA"
        assert first.employment_type_raw == "Full Time"
        assert first.remote_raw == "onsite"  # inferred: terms exist, no remote/hybrid slug
        assert first.salary_raw is None  # WP Job Manager core has no salary
        assert first.posted_at_raw == "2026-11-15T22:28:22"
        assert first.updated_at_raw == "2026-11-16T10:00:00"
        assert first.apply_urls == ("https://example.com/apply/3566885",)
        assert first.source_url == (
            "https://land8.com/job/"
            "benner-reibel-landscape-architecture-los-angeles-ca-1046-senior-landscape-architect/"
        )
        # Email application: apply via the job page; the address is persisted nowhere.
        assert second.title == "Remote & Hybrid Designer"  # title.rendered unescaped
        assert second.apply_urls == (second.source_url,)
        assert "jobs@example.com" not in json.dumps(second.raw)
        assert "_application" not in second.raw["meta"]
        assert second.remote_raw == "remote"  # inferred from the contract-remote slug
        assert second.employment_type_raw == "Contract; Part Time"
        assert normalize_posting(second).remote_status is RemoteStatus.REMOTE
        detailed = await connector.fetch_detail(tenant, first)
        assert detailed.external_id == first.external_id
    assert calls[0] == f"https://{HOST}/wp-json/"
    assert f"https://{HOST}/wp-json/wp/v2/job-listings?per_page=100&page=1" in calls
    assert f"https://{HOST}/wp-json/wp/v2/job-listings/3566885" in calls


async def test_empty_board_is_valid_complete_listing(transport):
    connector, tenant, client = transport(_site([], listing=[], total=0, pages=0))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_probe_without_job_route_is_not_api_tenant(transport):
    connector, tenant, client = transport(_site([], probe="probe_index_no_job_route.json"))
    async with client:
        with pytest.raises(NotApiTenantError):
            await connector.list_page(tenant)


async def test_probe_404_rest_no_route_is_not_api_tenant(transport):
    def handle(request):
        return httpx.Response(404, content=(FIX / "rest_no_route.json").read_bytes())

    connector, tenant, client = transport(handle, "jobs.wordpress.net")
    async with client:
        with pytest.raises(NotApiTenantError) as exc:
            await connector.list_page(tenant)
        # Distinct from a fetch failure classification-wise at the type level,
        # and never an empty complete listing.
        assert isinstance(exc.value, ConnectorParseError)


async def test_probe_403_is_fetch_failure_not_tenant_verdict(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(403, text="blocked"), "onlinecareer360.in"
    )
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert not isinstance(exc.value, NotApiTenantError)
        assert classify_error(exc.value).value == "blocked"


async def test_missing_totals_headers_never_complete(transport):
    def handle(request):
        if request.url.path == "/wp-json/":
            return httpx.Response(200, content=(FIX / "probe_index.json").read_bytes())
        return httpx.Response(200, json=json.loads((FIX / "land8_listing.json").read_text()))

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="X-WP-Total"):
            await connector.list_page(tenant)


def _bulk_job(i):
    return {
        "id": 1000 + i,
        "status": "publish",
        "type": "job_listing",
        "link": f"https://{HOST}/job/bulk-{i}/",
        "title": {"rendered": f"Bulk {i}"},
        "content": {"rendered": "<p>x</p>"},
        "date_gmt": "2026-11-01T00:00:00",
        "modified_gmt": "2026-11-02T00:00:00",
        "meta": {"_company_name": "Bulk Co", "_job_location": "Berlin", "_filled": "0"},
        "job-types": [11],
    }


async def test_pagination_past_per_page_cap_reconciles(transport):
    page1 = [_bulk_job(i) for i in range(100)]
    page2 = [_bulk_job(100), _bulk_job(101)]

    def handle(request):
        path = request.url.path
        if path == "/wp-json/":
            return httpx.Response(200, content=(FIX / "probe_index.json").read_bytes())
        if path == "/wp-json/wp/v2/job-types":
            return httpx.Response(200, content=(FIX / "land8_terms.json").read_bytes())
        page = request.url.params.get("page")
        body = page1 if page == "1" else page2
        return httpx.Response(200, json=body, headers=_headers(102, 2))

    connector, tenant, client = transport(handle)
    async with client:
        first = await connector.list_page(tenant)
        assert not first.is_last and len(first.postings) == 100
        second = await connector.list_page(tenant, cursor=first.next_cursor)
        assert second.is_last and len(second.postings) == 2
        assert second.total_expected == 102


async def test_totals_change_mid_pagination_is_incomplete(transport):
    page1 = [_bulk_job(i) for i in range(100)]

    def handle(request):
        path = request.url.path
        if path == "/wp-json/":
            return httpx.Response(200, content=(FIX / "probe_index.json").read_bytes())
        if path == "/wp-json/wp/v2/job-types":
            return httpx.Response(200, content=(FIX / "land8_terms.json").read_bytes())
        page = request.url.params.get("page")
        if page == "1":
            return httpx.Response(200, json=page1, headers=_headers(102, 2))
        return httpx.Response(200, json=[_bulk_job(100)], headers=_headers(101, 2))

    connector, tenant, client = transport(handle)
    async with client:
        first = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError, match="changed mid-pagination"):
            await connector.list_page(tenant, cursor=first.next_cursor)


async def test_filled_and_non_publish_count_in_proof_but_not_presented(transport):
    listing = json.loads((FIX / "land8_listing.json").read_text())
    filled = json.loads(json.dumps(listing[0]))
    filled["id"] = 3568000
    filled["meta"]["_filled"] = "1"
    draft = json.loads(json.dumps(listing[0]))
    draft["id"] = 3568001
    draft["status"] = "draft"
    connector, tenant, client = transport(_site([], listing=[*listing, filled, draft], total=4))
    async with client:
        page = await connector.list_page(tenant)
        assert [p.external_id for p in page.postings] == [f"{HOST}:3566885", f"{HOST}:3567001"]
        assert page.total_expected == 2  # 4 enumerated - 2 excluded


async def test_terms_route_missing_leaves_type_and_remote_null(transport):
    connector, tenant, client = transport(_site([], terms_status=404))
    async with client:
        page = await connector.list_page(tenant)
        assert all(p.employment_type_raw is None for p in page.postings)
        assert all(p.remote_raw is None for p in page.postings)  # never inferred from absence


async def test_detail_rest_no_route_is_not_api_tenant(transport):
    connector, tenant, client = transport(_site([]))
    async with client:
        page = await connector.list_page(tenant)
        post = page.postings[0]

    def handle(request):
        return httpx.Response(404, content=(FIX / "rest_no_route.json").read_bytes())

    connector2, tenant2, client2 = transport(handle)
    async with client2:
        with pytest.raises(NotApiTenantError):
            await connector2.fetch_detail(tenant2, post)


async def test_tenant_isolation_and_cursor(transport):
    connector, tenant, client = transport(_site([]))
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), "other.example.com"
    )
    async with client, other_client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="bogus")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda j: j.pop("id"),
        lambda j: j.update(id="3566885"),
        lambda j: j.update(status=1),
        lambda j: j.update(type="post"),
        lambda j: j.update(title={"rendered": "  "}),
        lambda j: j.update(title="plain"),
        lambda j: j.update(content={}),
        lambda j: j.update(link="https://evil.test/job/x/"),
        lambda j: j.update(link="javascript:alert(1)"),
        lambda j: j.update(meta={"_company_name": 42}),
        lambda j: j.update(meta={"_filled": "yes"}),
        lambda j: j.update(meta={"_application": "https://exa mple.com/apply"}),
        lambda j: j.update(**{"job-types": "full-time"}),
        lambda j: j.update(**{"job-types": [0]}),
        lambda j: j.update(date_gmt=20261115),
    ],
)
async def test_contract_violations_raise_parse_error(transport, mutate):
    listing = json.loads((FIX / "land8_listing.json").read_text())
    mutate(listing[0])
    connector, tenant, client = transport(_site([], listing=listing))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_duplicate_id_within_page_raises(transport):
    listing = json.loads((FIX / "land8_listing.json").read_text())
    listing[1]["id"] = listing[0]["id"]
    connector, tenant, client = transport(_site([], listing=listing))
    async with client:
        with pytest.raises(ConnectorParseError, match="Duplicate"):
            await connector.list_page(tenant)


async def test_page_size_mismatch_raises(transport):
    listing = json.loads((FIX / "land8_listing.json").read_text())
    connector, tenant, client = transport(_site([], listing=listing[:1], total=2, pages=1))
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
        if request.url.path == "/wp-json/":
            return httpx.Response(200, content=(FIX / "probe_index.json").read_bytes())
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls.count("/wp-json/wp/v2/job-listings") == attempts
