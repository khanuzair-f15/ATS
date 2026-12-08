"""Sanitized live-capture fixtures and MockTransport only. No public board calls."""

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
from jobindex.connectors.hirehive import HireHiveConnector, HireHivePosting, discover_tenant
from jobindex.db.enums import RemoteStatus, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "hirehive"
BASE = "https://hirehive-testing-account.hirehive.com"
TENANT = "hirehive-testing-account"


def _load(name):
    return json.loads((FIX / name).read_text())


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "/",
        BASE + "/human-resources-assistant-san-francisco-QxZUlo",
        BASE + "/human-resources-assistant-san-francisco-QxZUlo/",
        "https://haworth-international.hirehive.com",
    ],
)
def test_discovery(url):
    assert discover_tenant(url).entry_url.startswith("https://")
    assert discover_tenant(BASE).tenant_key == TENANT


@pytest.mark.parametrize(
    "url",
    [
        "https://hirehive.com",
        "https://www.hirehive.com",
        "https://api.hirehive.com",
        "http://hirehive-testing-account.hirehive.com",
        "https://hirehive-testing-account.hirehive.com.evil.test",
        "https://hirehive-testing-account.hirehive.com@evil.test",
        "https://hirehive-testing-account.hirehive.com:443",
        "https://HireHive-Testing.hirehive.com",
        "https://-bad.hirehive.com",
        BASE + "/a/b",
        BASE + "/a?redirect=x",
        BASE + "/a#b",
        BASE + "/a\\nb",
        "https://apply.workable.com/huggingface",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, tenant_name=TENANT):
        tenant = discover_tenant(f"https://{tenant_name}.hirehive.com")
        context = ConnectorContext(
            ConnectorConfig(
                "hirehive",
                tenant,
                "source-" + tenant_name,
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
        return HireHiveConnector(context), tenant, client

    return setup


def _paged_handler(calls, fail_page=None):
    pages = {1: _load("page1.json"), 2: _load("page2.json"), 3: _load("page3.json")}
    detail = _load("detail.json")

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert request.url.host == f"{TENANT}.hirehive.com"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        if request.url.path.endswith("/job_QxZUlo"):
            return httpx.Response(200, json=detail)
        assert request.url.path == "/api/v2/jobs"
        assert request.url.params.get("page_size") == "100"
        page = int(request.url.params.get("page"))
        if page == fail_page:
            return httpx.Response(500, headers={"Retry-After": "0"})
        return httpx.Response(200, json=pages[page])

    return handle


async def test_pagination_proof_and_mapping(transport):
    calls = []
    connector, tenant, client = transport(_paged_handler(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)

        page1 = await connector.list_page(tenant)
        assert not page1.is_last and page1.next_cursor == "2"
        assert page1.total_expected == 5 and page1.http_status == 200
        assert [p.external_id for p in page1.postings] == ["job_QxZUlo", "job_OD0NgX"]

        page2 = await connector.list_page(tenant, cursor=page1.next_cursor)
        assert not page2.is_last and page2.next_cursor == "3"
        assert page2.total_expected == 5

        page3 = await connector.list_page(tenant, cursor=page2.next_cursor)
        assert page3.is_last and page3.next_cursor is None
        assert page3.total_expected == 5
        assert [p.external_id for p in page3.postings] == ["job_EEE555"]

        # Oracle proof: every posting exactly once, count == meta.total_items.
        discovered = [p.external_id for p in page1.postings + page2.postings + page3.postings]
        assert len(discovered) == page1.total_expected == len(set(discovered))

        post = page1.postings[0]
        assert isinstance(post, HireHivePosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "hirehive",
            TENANT,
            "source-" + TENANT,
        )
        assert post.title == "Human Resources Assistant"
        assert post.location_raw == "San Francisco, CA, United States"
        assert post.employment_type_raw == "Full Time"
        assert post.remote_raw is None and post.company_raw is None
        assert post.salary_raw is None  # salary null and tiers empty: never invented
        # published_date verbatim (last-published semantics), re-publish -> updated.
        assert post.posted_at_raw == "2018-05-16T10:36:01.3Z"
        assert post.updated_at_raw == "2018-05-16T10:36:01.3Z"
        assert post.source_url == (
            "https://hirehive-testing-account.hirehive.com/"
            "human-resources-assistant-san-francisco-QxZUlo"
        )
        assert post.apply_urls == (post.source_url,)
        assert "Synthetic description for Human Resources Assistant." in post.description_html
        assert "<p>" not in post.description_html  # inert escaped text only
        assert post.raw == _load("page1.json")["items"][0]
        assert normalize_posting(post).remote_status is not RemoteStatus.REMOTE

        tiered = page1.postings[1]
        assert tiered.location_raw == "Dublin, Ireland"
        assert tiered.salary_raw == "EUR 60000 - EUR 75000 per year"
        assert normalize_posting(tiered).salary_currency == "EUR"

        string_salary = page2.postings[0]
        assert string_salary.salary_raw == "INR 18,00,000 - INR 24,00,000 per year"
        assert string_salary.updated_at_raw is None  # published == created: no re-publish

        never_published = page2.postings[1]
        assert never_published.posted_at_raw == "2026-10-15T12:00:00Z"  # created_date anchor
        assert never_published.updated_at_raw is None

        hourly = page3.postings[0]
        assert hourly.salary_raw == "from USD 45 per hour"
    assert calls == [
        f"{BASE}/api/v2/jobs?page=1&page_size=100",
        f"{BASE}/api/v2/jobs?page=2&page_size=100",
        f"{BASE}/api/v2/jobs?page=3&page_size=100",
    ]


async def test_mid_listing_page_failure_is_incomplete(transport):
    calls = []
    connector, tenant, client = transport(_paged_handler(calls, fail_page=2))
    async with client:
        page1 = await connector.list_page(tenant)
        assert not page1.is_last
        # The walk can never reach is_last: page 2 fails, so no complete
        # listing exists and ingestion closes nothing.
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant, cursor=page1.next_cursor)
        assert classify_error(exc.value).value == "transient"


async def test_detail_identity_checked(transport):
    calls = []
    connector, tenant, client = transport(_paged_handler(calls))
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
        assert detail.external_id == "job_QxZUlo"
        assert detail.raw == _load("detail.json")
    assert calls[-1] == f"{BASE}/api/v2/jobs/job_QxZUlo"


async def test_detail_id_mismatch(transport):
    page1 = _load("page1.json")
    wrong = copy.deepcopy(_load("detail.json"))
    wrong["id"] = "job_ZZZ999"
    wrong["hosted_url"] = BASE + "/other-role-ZZZ999"

    def handle(request):
        if request.url.path.endswith("/job_QxZUlo"):
            return httpx.Response(200, json=wrong)
        return httpx.Response(200, json=page1)

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)


async def test_empty_board_only_on_oracle_zero(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes()), "emptyco"
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.next_cursor is None
        assert page.total_expected == 0


async def test_invalid_tenant_is_not_an_empty_board(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(404, content=(FIX / "invalid_tenant.json").read_bytes()),
        "teamwork",
    )
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "not_found"


def _mutated(mutator):
    data = copy.deepcopy(_load("page1.json"))
    mutator(data)
    return data


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        _mutated(lambda d: d.pop("meta")),
        _mutated(lambda d: d.pop("items")),
        _mutated(lambda d: d["meta"].pop("total_items")),
        _mutated(lambda d: d["meta"].update(total_items="5")),
        _mutated(lambda d: d["meta"].update(total_items=4)),  # final arithmetic breaks
        _mutated(lambda d: d["meta"].update(page=2)),  # echo mismatch
        _mutated(lambda d: d["meta"].update(has_next_page=False)),  # arithmetic breaks
        _mutated(lambda d: d["meta"].update(has_next_page="yes")),
        _mutated(lambda d: d["meta"].update(page_size=1)),  # page overruns page_size
        _mutated(lambda d: d["meta"].update(total_pages=1)),  # has_next beyond total_pages
        _mutated(lambda d: d["items"].pop()),  # non-final page not full
        _mutated(lambda d: d["items"].append(d["items"][0])),  # duplicate id in page
        _mutated(lambda d: d["items"][0].pop("id")),
        _mutated(lambda d: d["items"][0].update(id="QxZUlo")),  # missing job_ prefix
        _mutated(lambda d: d["items"][0].pop("title")),
        _mutated(lambda d: d["items"][0].update(title=42)),
        _mutated(lambda d: d["items"][0].pop("hosted_url")),
        _mutated(lambda d: d["items"][0].update(hosted_url="https://evil.test/x-QxZUlo")),
        _mutated(lambda d: d["items"][0].update(hosted_url="https://other.hirehive.com/x-QxZUlo")),
        _mutated(lambda d: d["items"][0].update(hosted_url=BASE + "/role-WRONG1")),  # suffix != id
        _mutated(lambda d: d["items"][0].update(hosted_url="javascript:alert(1)")),
        _mutated(lambda d: d["items"][0].update(country="US")),
        _mutated(lambda d: d["items"][0].update(type="FullTime")),
        _mutated(lambda d: d["items"][0].update(salary=42)),
        _mutated(lambda d: d["items"][0].update(compensation_tiers={})),
        _mutated(lambda d: d["items"][1]["compensation_tiers"][0].update(min_value="lots")),
        _mutated(lambda d: d["items"][1]["compensation_tiers"][0].update(currency_code="EURO")),
        _mutated(lambda d: d["items"][0].update(description="plain string")),
        _mutated(lambda d: d["items"][0]["description"].update(html=42)),
        _mutated(lambda d: d["items"][0].update(published_date=42)),
    ],
)
async def test_schema_drift_contract_consumed_fields_pinned(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_schema_drift_unconsumed_fields_tolerated(transport):
    data = _mutated(
        lambda d: (
            d["items"][0].update(future_field={"nested": [1, 2]}),
            d["meta"].update(future_meta=True),
        )
    )
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        page = await connector.list_page(tenant)
        assert [p.external_id for p in page.postings] == ["job_QxZUlo", "job_OD0NgX"]
        assert page.postings[0].raw["future_field"] == {"nested": [1, 2]}


async def test_malformed_fixture_and_json(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "malformed.json").read_bytes())
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"meta":'))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant)


@pytest.mark.parametrize("cursor", ["", "0", "-1", "x", "1.5", " 1"])
async def test_invalid_cursor(transport, cursor):
    connector, tenant, client = transport(lambda r: pytest.fail("unexpected request"))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor=cursor)


async def test_tenant_isolation(transport):
    connector, tenant, client = transport(_paged_handler([]))
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), "haworth-international"
    )
    async with client, other_client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        (404, 1, "not_found"),
        (403, 1, "blocked"),
        (429, 2, "rate_limited"),
        (500, 2, "transient"),
    ],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == [f"{TENANT}.hirehive.com"] * attempts
