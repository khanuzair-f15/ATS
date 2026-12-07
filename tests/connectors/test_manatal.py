"""Sanitized live-capture fixtures and MockTransport only. No public board calls."""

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
from jobindex.connectors.manatal import ManatalConnector, ManatalPosting, discover_board
from jobindex.db.enums import RemoteStatus, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "manatal"
BASE = "https://www.careers-page.com/"


@pytest.mark.parametrize(
    "url",
    [
        BASE + "manatal",
        BASE + "manatal/",
        "https://careers-page.com/manatal",
        BASE + "manatal/job/L9Y69V66",
        "https://manatal.careers-page.com",
        "https://manatal.careers-page.com/jobs/8be30254-7422-4ae0-9aa2-3ea3c0453c0a",
    ],
)
def test_discovery(url):
    assert discover_board(url) == discover_board(BASE + "manatal")


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "job/L9Y69V66",
        BASE + "../x",
        BASE + "a%2Fb",
        BASE + "Manatal",
        BASE + "-bad",
        BASE + "a#b",
        BASE + "a?redirect=x",
        BASE + "a/job/",
        BASE + "a\nb",
        "http://www.careers-page.com/manatal",
        "https://www.careers-page.com.evil.test/manatal",
        "https://www.careers-page.com@evil.test/manatal",
        "https://www.careers-page.com:443/manatal",
        "https://api.manatal.com/open/v3/career-page/manatal/jobs/",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, org="manatal"):
        tenant = discover_board(BASE + org)
        context = ConnectorContext(
            ConnectorConfig(
                "manatal",
                tenant,
                "source-" + org,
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
        return ManatalConnector(context), tenant, client

    return setup


def _pages_handler(calls):
    page1 = json.loads((FIX / "page1.json").read_text())
    page2 = json.loads((FIX / "page2.json").read_text())
    detail = json.loads((FIX / "detail.json").read_text())

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        if request.url.path.endswith("/4147272/"):
            return httpx.Response(200, json=detail)
        if request.url.params.get("page") == "2":
            return httpx.Response(200, json=page2)
        return httpx.Response(200, json=page1)

    return handle


async def test_mapping_pagination_and_detail(transport):
    calls = []
    connector, tenant, client = transport(_pages_handler(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)
        page1 = await connector.list_page(tenant)
        assert not page1.is_last and page1.next_cursor == "2"
        assert page1.total_expected == 3 and page1.http_status == 200
        assert [p.external_id for p in page1.postings] == ["2883259", "1217144"]
        post = page1.postings[0]
        assert isinstance(post, ManatalPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "manatal",
            "manatal",
            "source-manatal",
        )
        assert post.title == "AI Content Marketing Internship"
        assert post.job_hash == "L9Y69V66"
        assert post.source_url == "https://www.careers-page.com/manatal/job/L9Y69V66"
        assert post.apply_urls == (post.source_url,)
        assert post.company_raw == "Marketing"
        assert post.location_raw == "Bangkok, Bangkok, Thailand"
        assert post.employment_type_raw == "full_time"
        assert post.remote_raw is None and post.salary_raw is None
        assert post.posted_at_raw is None and post.updated_at_raw is None
        assert post.raw["id"] == 2883259 and post.raw["is_salary_visible"] is False
        remote = page1.postings[1]
        assert remote.remote_raw == "remote"
        assert normalize_posting(remote).remote_status is RemoteStatus.REMOTE
        # Listing carries the description: detail needs no second request.
        assert await connector.fetch_detail(tenant, post) is post
        page2 = await connector.list_page(tenant, cursor=page1.next_cursor)
        assert page2.is_last and page2.next_cursor is None and page2.total_expected == 3
        [bare] = page2.postings
        assert bare.description_html == "" and bare.location_raw is None
        detail = await connector.fetch_detail(tenant, bare)
        assert detail.description_html.startswith("Own financial reporting")
        assert detail.external_id == "4147272"
    # next was rebuilt on api.manatal.com, never fetched from core.api.* verbatim.
    assert calls == [
        "https://api.manatal.com/open/v3/career-page/manatal/jobs/",
        "https://api.manatal.com/open/v3/career-page/manatal/jobs/?page=2",
        "https://api.manatal.com/open/v3/career-page/manatal/jobs/4147272/",
    ]


async def test_empty_board_is_valid_complete(transport):
    empty = json.loads((FIX / "empty.json").read_text())
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=empty))
    async with client:
        page = await connector.list_page(tenant)
        assert page.is_last and page.postings == () and page.total_expected == 0


async def test_malformed_fixture(transport):
    malformed = (FIX / "malformed.json").read_bytes()
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=malformed))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


def _job(**overrides):
    job = {
        "id": 1,
        "hash": "ABCD1234",
        "organization_name": "Acme",
        "position_name": "Engineer",
        "description": "Build things",
        "location_display": "Berlin, Germany",
        "is_remote": None,
        "contract_details": "full_time",
    }
    job.update(overrides)
    return job


def _envelope(results, **overrides):
    data = {"count": len(results), "next": None, "previous": None, "results": results}
    data.update(overrides)
    return data


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        {"count": 0, "results": []},  # next key absent is fine; count ok -> valid, see below
        _envelope([], count=True),
        _envelope([], count=-1),
        _envelope([], count="0"),
        _envelope([_job()], count=0),
        _envelope(
            [], count=1, next="https://api.manatal.com/open/v3/career-page/manatal/jobs/?page=2"
        ),
        _envelope([_job(), _job()], count=2),
        _envelope([_job(id=0)]),
        _envelope([_job(id=True)]),
        _envelope([_job(position_name="  ")]),
        _envelope([_job(hash="")]),
        _envelope([_job(hash="bad hash!")]),
        _envelope([_job(description=5)]),
        _envelope([_job(is_remote="yes")]),
        _envelope([_job(location_display=3)]),
        _envelope(["not-a-job"]),
        _envelope([_job()], next="https://evil.test/open/v3/career-page/manatal/jobs/?page=2"),
        _envelope([_job()], next="http://api.manatal.com/open/v3/career-page/manatal/jobs/?page=2"),
        _envelope([_job()], next="https://api.manatal.com/open/v3/career-page/other/jobs/?page=2"),
        _envelope(
            [_job()], next="https://api.manatal.com/open/v3/career-page/manatal/jobs/?page=1"
        ),
        _envelope([_job()], next="https://api.manatal.com/open/v3/career-page/manatal/jobs/"),
        _envelope([_job()], next=2),
        _envelope([_job()], previous=2),
    ],
)
async def test_malformed_never_returns_closure_evidence(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        if data == {"count": 0, "results": []}:
            page = await connector.list_page(tenant)
            assert page.is_last and page.total_expected == 0
            return
        with pytest.raises(ValueError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_location_fallback_and_remote_false(transport):
    job = _job(location_display="", city="Bangkok", state="", country="Thailand", is_remote=False)
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=_envelope([job])))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.location_raw == "Bangkok, Thailand"
        assert post.remote_raw is None  # false is not read as onsite


async def test_board_isolation_and_cursor_validation(transport):
    connector, tenant, client = transport(_pages_handler([]))
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), "otherco"
    )
    async with client, other_client:
        [post] = (await connector.list_page(tenant)).postings[:1]
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        for cursor in ("0", "-1", "x", "2.5", "https://evil.test/?page=2"):
            with pytest.raises(ValueError):
                await connector.list_page(tenant, cursor=cursor)


async def test_detail_id_mismatch(transport):
    bare = _job(description="")
    replies = iter(
        [
            httpx.Response(200, json=_envelope([bare])),
            httpx.Response(200, json=_job(id=99)),
        ]
    )
    connector, tenant, client = transport(lambda r: next(replies))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        with pytest.raises(ConnectorParseError, match="ID mismatch"):
            await connector.fetch_detail(tenant, post)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        (404, 1, "not_found"),
        (403, 1, "blocked"),
        (429, 2, "rate_limited"),
        (500, 2, "transient"),
        (302, 1, "permanent"),
    ],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        return httpx.Response(status, headers={"Retry-After": "0", "Location": "https://evil.test"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["api.manatal.com"] * attempts


async def test_malformed_json(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"count":'))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant)
