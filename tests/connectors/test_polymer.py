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
from jobindex.connectors.polymer import PolymerConnector, PolymerPosting, discover_board
from jobindex.db.enums import RemoteStatus, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "polymer"
BASE = "https://jobs.polymer.co/"
SLUG = "fleet-robotics"


def _load(name):
    return json.loads((FIX / name).read_text())


@pytest.mark.parametrize(
    "url",
    [BASE + SLUG, BASE + SLUG + "/", BASE + SLUG + "/36077", BASE + SLUG + "/36077/"],
)
def test_discovery(url):
    assert discover_board(url) == discover_board(BASE + SLUG)
    assert discover_board(url).tenant_key == SLUG


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "36077/extra",
        BASE + "../x",
        BASE + "a%2Fb",
        BASE + "Fleet-Robotics",
        BASE + "-bad",
        BASE + "a#b",
        BASE + "a?redirect=x",
        BASE + "a/abc",
        "http://jobs.polymer.co/fleet-robotics",
        "https://jobs.polymer.co.evil.test/fleet-robotics",
        "https://jobs.polymer.co@evil.test/fleet-robotics",
        "https://jobs.polymer.co:443/fleet-robotics",
        "https://api.polymer.co/fleet-robotics",
        "https://fleet-robotics.polymer.co",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug=SLUG):
        tenant = discover_board(BASE + slug)
        context = ConnectorContext(
            ConnectorConfig(
                "polymer",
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
            headers={"Authorization": "Bearer <redacted>", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return PolymerConnector(context), tenant, client

    return setup


def _paged_handler(calls, fail_page=None):
    pages = {1: _load("page1.json"), 2: _load("page2.json")}
    detail = _load("detail.json")

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert request.url.host == "api.polymer.co"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        if request.url.path.endswith("/36077"):
            return httpx.Response(200, json=detail)
        assert request.url.path == f"/v1/hire/organizations/{SLUG}/jobs"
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
        assert page1.total_expected == 3 and page1.http_status == 200
        assert [p.external_id for p in page1.postings] == ["36077", "36078"]

        page2 = await connector.list_page(tenant, cursor=page1.next_cursor)
        assert page2.is_last and page2.next_cursor is None
        assert page2.total_expected == 3
        assert [p.external_id for p in page2.postings] == ["36079"]

        # Oracle proof: discovered == meta.total, ids unique, is_last reached.
        discovered = [p.external_id for p in page1.postings + page2.postings]
        assert len(discovered) == page1.total_expected == len(set(discovered))

        post = page1.postings[0]
        assert isinstance(post, PolymerPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "polymer",
            SLUG,
            "source-" + SLUG,
        )
        assert post.title == "Autonomy Engineer"
        assert post.company_raw == "Fleet Robotics Inc."
        assert post.location_raw == "Charlestown, MA"
        assert post.employment_type_raw == "Full-time"
        assert post.remote_raw == "Hybrid"  # remoteness_pretty verbatim
        assert post.salary_raw is None
        assert post.posted_at_raw == "2025-09-23T18:35:14.139Z"
        assert post.updated_at_raw is None  # no updated_at upstream
        assert post.source_url == "https://jobs.polymer.co/fleet-robotics/36077"
        assert post.apply_urls == (post.source_url,)
        assert post.description_html == ""  # listing carries no description
        assert post.raw == _load("page1.json")["items"][0]
        assert normalize_posting(post).remote_status is RemoteStatus.HYBRID

        remote = page1.postings[1]
        assert remote.remote_raw == "Remote"
        assert remote.salary_raw == "$90k-$120k + equity"  # free text verbatim
        assert normalize_posting(remote).remote_status is RemoteStatus.REMOTE

        sparse = page2.postings[0]
        assert sparse.location_raw == "Charlestown, MA, US"  # composed fallback
        assert sparse.remote_raw is None  # restrictions never manufacture a class
        assert sparse.employment_type_raw == "Contract"
    assert calls == [
        "https://api.polymer.co/v1/hire/organizations/fleet-robotics/jobs?page=1",
        "https://api.polymer.co/v1/hire/organizations/fleet-robotics/jobs?page=2",
    ]


async def test_mid_listing_page_failure_is_incomplete(transport):
    connector, tenant, client = transport(_paged_handler([], fail_page=2))
    async with client:
        page1 = await connector.list_page(tenant)
        assert not page1.is_last
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant, cursor=page1.next_cursor)
        assert classify_error(exc.value).value == "transient"


async def test_detail_merge_fills_description_and_apply(transport):
    calls = []
    connector, tenant, client = transport(_paged_handler(calls))
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        detail = await connector.fetch_detail(tenant, post)
        assert detail.external_id == "36077"
        assert "Synthetic detail description." in detail.description_html
        assert "alert" not in detail.description_html  # script dropped, inert text only
        assert detail.apply_urls == ("https://jobs.polymer.co/fleet-robotics/36077/apply",)
        assert detail.source_url == post.source_url
        assert detail.listing_raw == post.raw
        assert detail.raw["department"] == "Engineering"
        assert detail.company_raw == "Fleet Robotics Inc."
    assert calls[-1] == "https://api.polymer.co/v1/hire/organizations/fleet-robotics/jobs/36077"


async def test_detail_id_mismatch(transport):
    wrong = copy.deepcopy(_load("detail.json"))
    wrong["id"] = wrong["job_id"] = 99999
    wrong["job_post_url"] = BASE + SLUG + "/99999"

    def handle(request):
        if request.url.path.endswith("/36077"):
            return httpx.Response(200, json=wrong)
        return httpx.Response(200, json=_load("page1.json"))

    connector, tenant, client = transport(handle)
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)


async def test_empty_board_only_on_oracle_zero_with_org_identity(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes()), "emptyco"
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.next_cursor is None
        assert page.total_expected == 0


async def test_unknown_slug_404_is_not_an_empty_board(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(404, json={"error": "organization not found"}), "no-such-org"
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
        _mutated(lambda d: d["meta"].pop("total")),
        _mutated(lambda d: d["meta"].update(total="3")),
        _mutated(lambda d: d["meta"].update(count=1)),  # count != len(items)
        _mutated(lambda d: d["meta"].update(page=2)),  # echo mismatch
        _mutated(lambda d: d["meta"].update(is_last=True)),  # next_page still set
        _mutated(lambda d: d["meta"].update(is_last="yes")),
        _mutated(lambda d: d["meta"].update(is_first=False)),  # page 1 must be first
        _mutated(lambda d: d["meta"].update(next_page=3)),  # cursor must advance by one
        _mutated(lambda d: d["meta"].update(next_page=None)),  # not last, no next
        _mutated(lambda d: d["meta"].pop("organization_name")),
        _mutated(lambda d: d["meta"].update(organization_name="")),
        _mutated(lambda d: d["meta"].update(total=0)),  # zero total with items
        _mutated(lambda d: d.update(items=[])),  # empty non-final page (count breaks too)
        _mutated(lambda d: d["items"].append(d["items"][0])),  # duplicate id in page
        _mutated(lambda d: d["items"][0].pop("id")),
        _mutated(lambda d: d["items"][0].update(id="36077")),
        _mutated(lambda d: d["items"][0].update(job_id=1)),  # job_id != id
        _mutated(lambda d: d["items"][0].pop("title")),
        _mutated(lambda d: d["items"][0].pop("job_post_url")),
        _mutated(lambda d: d["items"][0].update(job_post_url=BASE + SLUG + "/99999")),
        _mutated(lambda d: d["items"][0].update(job_post_url=BASE + "other/36077")),
        _mutated(lambda d: d["items"][0].update(job_post_url="javascript:alert(1)")),
        _mutated(lambda d: d["items"][0].update(organization_name="Other Inc.")),
        _mutated(lambda d: d["items"][0].update(salary_pretty=42)),
        _mutated(lambda d: d["items"][0].update(remoteness_pretty=True)),
        _mutated(lambda d: d["items"][0].update(display_location=42)),
        _mutated(lambda d: d["items"][0].update(published_at=42)),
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
            d["items"][0].update(future_field=[1, 2]),
            d["meta"].update(future_meta="x"),
        )
    )
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        page = await connector.list_page(tenant)
        assert [p.external_id for p in page.postings] == ["36077", "36078"]
        assert page.postings[0].raw["future_field"] == [1, 2]


async def test_malformed_fixture_and_json(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "malformed.json").read_bytes())
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"items":'))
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
        lambda r: pytest.fail("unexpected request"), "other-org"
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
        assert calls == ["api.polymer.co"] * attempts
