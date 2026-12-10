"""SmartRecruiters connector tests. Recorded fixtures via MockTransport only."""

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
from jobindex.connectors.smartrecruiters import (
    MAX_OFFSET,
    SmartRecruitersConnector,
    SmartRecruitersPosting,
    discover_company,
)

FIX = Path(__file__).parents[1] / "fixtures" / "smartrecruiters"
COMPANY = "smartrecruiters"


def _load(name: str) -> dict:
    return json.loads((FIX / name).read_text())


@pytest.mark.parametrize(
    "url",
    [
        "https://careers.smartrecruiters.com/smartrecruiters",
        "https://careers.smartrecruiters.com/smartrecruiters/",
        "https://jobs.smartrecruiters.com/smartrecruiters",
        "https://jobs.smartrecruiters.com/smartrecruiters/744000164793960-senior-role",
    ],
)
def test_discovery(url: str) -> None:
    assert discover_company(url) == discover_company(
        "https://careers.smartrecruiters.com/smartrecruiters"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://careers.smartrecruiters.com/",
        "https://careers.smartrecruiters.com/../x",
        "https://careers.smartrecruiters.com/a%2Fb",
        "https://careers.smartrecruiters.com/a#b",
        "https://careers.smartrecruiters.com/a?redirect=x",
        "http://careers.smartrecruiters.com/a",
        "https://careers.smartrecruiters.com.evil.test/a",
        "https://careers.smartrecruiters.com@evil.test/a",
        "https://api.smartrecruiters.com/v1/companies/smartrecruiters/postings",
    ],
)
def test_reject_unsafe_or_unknown_company(url: str) -> None:
    with pytest.raises(ValueError):
        discover_company(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, company: str = COMPANY):
        tenant = discover_company(f"https://careers.smartrecruiters.com/{company}")
        context = ConnectorContext(
            ConnectorConfig(
                "smartrecruiters",
                tenant,
                "source-" + company,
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
        return SmartRecruitersConnector(context), tenant, client

    return setup


def _paged_handler(calls: list[str]):
    page1, page2, detail = _load("page1.json"), _load("page2.json"), _load("detail.json")

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        assert request.method == "GET"
        assert request.url.host == "api.smartrecruiters.com"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        if request.url.path.endswith("/744000164793960"):
            return httpx.Response(200, json=detail)
        offset = request.url.params.get("offset")
        assert request.url.params.get("limit") == "100"
        return httpx.Response(200, json=page1 if offset == "0" else page2)

    return handle


async def test_pagination_proof_and_mapping(transport) -> None:
    calls: list[str] = []
    connector, tenant, client = transport(_paged_handler(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert closure_eligible(connector.completeness)

        page1 = await connector.list_page(tenant)
        assert not page1.is_last and page1.next_cursor == "2"
        assert page1.total_expected == 3 and page1.http_status == 200
        assert [p.external_id for p in page1.postings] == [
            "744000164793960",
            "744000158320111",
        ]

        page2 = await connector.list_page(tenant, cursor=page1.next_cursor)
        assert page2.is_last and page2.next_cursor is None
        assert page2.total_expected == 3
        assert [p.external_id for p in page2.postings] == ["744000100000001"]

        # Total reconciliation proof: discovered == totalFound, ids unique.
        discovered = [p.external_id for p in page1.postings + page2.postings]
        assert len(discovered) == page1.total_expected == len(set(discovered))

        post = page1.postings[0]
        assert isinstance(post, SmartRecruitersPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "smartrecruiters",
            COMPANY,
            "source-" + COMPANY,
        )
        assert post.title == "Senior Engineering Operations Specialist (Delivery Coaching)"
        assert post.company_raw == "SmartRecruiters Inc"
        assert post.location_raw == "Poland, Remote, pl"
        assert post.remote_raw == "remote"
        assert post.employment_type_raw == "Full-time"
        assert post.posted_at_raw == "2026-12-02T13:23:09.172Z"
        assert post.source_url == (
            "https://jobs.smartrecruiters.com/smartrecruiters/744000164793960"
        )
        assert post.apply_urls == () and post.description_html == ""
        assert post.raw == _load("page1.json")["content"][0]

        hybrid = page1.postings[1]
        assert hybrid.location_raw == "Berlin, BE, de"
        assert hybrid.remote_raw == "hybrid"
        assert hybrid.employment_type_raw == "Part-time"

        sparse = page2.postings[0]
        assert sparse.location_raw == "Austin"
        assert sparse.remote_raw is None and sparse.employment_type_raw is None
    assert calls == [
        "https://api.smartrecruiters.com/v1/companies/smartrecruiters/postings"
        "?limit=100&offset=0",
        "https://api.smartrecruiters.com/v1/companies/smartrecruiters/postings"
        "?limit=100&offset=2",
    ]


async def test_detail_merge(transport) -> None:
    calls: list[str] = []
    connector, tenant, client = transport(_paged_handler(calls))
    async with client:
        page = await connector.list_page(tenant)
        post = page.postings[0]
        detail = await connector.fetch_detail(tenant, post)
        assert detail.description_html == (
            "Build systems &amp; coach delivery.<br>Python<br>Delivery coaching"
        )
        assert "bad()" not in detail.description_html
        assert "Synthetic company blurb" not in detail.description_html
        assert detail.apply_urls == (
            "https://jobs.smartrecruiters.com/smartrecruiters/"
            "744000164793960-senior-engineering-operations-specialist-delivery-coaching-"
            "?oga=true",
        )
        assert detail.source_url == (
            "https://jobs.smartrecruiters.com/smartrecruiters/"
            "744000164793960-senior-engineering-operations-specialist-delivery-coaching-"
        )
        assert detail.raw == _load("detail.json")
        assert detail.listing_raw == post.raw
        assert detail.title == post.title and detail.company_raw == post.company_raw
    assert calls[-1] == (
        "https://api.smartrecruiters.com/v1/companies/smartrecruiters/postings/744000164793960"
    )


async def test_empty_board_is_valid(transport) -> None:
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes())
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.postings == () and page.total_expected == 0


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        {"content": []},
        {"content": [], "totalFound": True},
        {"content": [], "totalFound": -1},
        {"content": [], "totalFound": 1},
        {"content": [{"id": "1", "name": "A"}], "totalFound": 0, "offset": 0},
        {"content": [{"id": "1", "name": "A"}], "totalFound": 2, "offset": 5},
        {
            "content": [{"id": "1", "name": "A"}, {"id": "1", "name": "B"}],
            "totalFound": 2,
            "offset": 0,
        },
        {"content": [{"name": "A"}], "totalFound": 1, "offset": 0},
        {"content": [{"id": "1"}], "totalFound": 1, "offset": 0},
        {"content": [{"id": "a/b", "name": "A"}], "totalFound": 1, "offset": 0},
        {
            "content": [{"id": "1", "name": "A", "location": "Berlin"}],
            "totalFound": 1,
            "offset": 0,
        },
        {
            "content": [{"id": "1", "name": "A", "location": {"remote": "yes"}}],
            "totalFound": 1,
            "offset": 0,
        },
        {
            "content": [{"id": "1", "name": "A", "company": "Acme"}],
            "totalFound": 1,
            "offset": 0,
        },
        {
            "content": [{"id": "1", "name": "A", "typeOfEmployment": "Full-time"}],
            "totalFound": 1,
            "offset": 0,
        },
        {"content": [], "totalFound": MAX_OFFSET + 1, "offset": 0},
    ],
)
async def test_malformed_listing_never_returns_closure_evidence(transport, data) -> None:
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_malformed_fixture_and_truncated_json(transport) -> None:
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "malformed.json").read_bytes())
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"content":'))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


@pytest.mark.parametrize("cursor", ["", "abc", "-1", "1.5", " 1", "01"])
async def test_invalid_cursor(transport, cursor: str) -> None:
    connector, tenant, client = transport(lambda r: pytest.fail("unexpected request"))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor=cursor)


async def test_cursor_beyond_bound(transport) -> None:
    connector, tenant, client = transport(lambda r: pytest.fail("unexpected request"))
    async with client:
        with pytest.raises(ValueError, match="bound"):
            await connector.list_page(tenant, cursor=str(MAX_OFFSET + 1))


async def test_tenant_isolation(transport) -> None:
    calls: list[str] = []
    connector, tenant, client = transport(_paged_handler(calls))
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), "otherco"
    )
    async with client, other_client:
        page = await connector.list_page(tenant)
        post = page.postings[0]
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await connector.fetch_detail(other_tenant, post)


async def test_wrong_identifier_trap_t1_t2(transport) -> None:
    """ERR-D-2026-022 T1/T2: foreign-company postings never attribute."""
    page = _load("page1.json")
    foreign_page = {
        **page,
        "content": [
            {**item, "company": {"identifier": "otherco", "name": "Other Co"}}
            for item in page["content"]
        ],
    }
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json=foreign_page)
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="another company"):
            await connector.list_page(tenant)

    detail = _load("detail.json")
    replies = iter(
        [
            httpx.Response(200, json=page),
            httpx.Response(
                200,
                json={
                    **detail,
                    "company": {"identifier": "otherco", "name": "Other Co"},
                },
            ),
        ]
    )
    connector, tenant, client = transport(lambda r: next(replies))
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ConnectorParseError, match="another company"):
            await connector.fetch_detail(tenant, post)


async def test_detail_id_mismatch_and_bad_apply_url(transport) -> None:
    detail = _load("detail.json")
    replies = iter(
        [
            httpx.Response(200, json=_load("page1.json")),
            httpx.Response(200, json={**detail, "id": "999"}),
            httpx.Response(200, json={**detail, "applyUrl": "javascript:alert(1)"}),
        ]
    )
    connector, tenant, client = transport(lambda r: next(replies))
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ConnectorParseError, match="ID mismatch"):
            await connector.fetch_detail(tenant, post)
        with pytest.raises(ConnectorParseError, match="Invalid SmartRecruiters URL"):
            await connector.fetch_detail(tenant, post)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [(404, 1, "not_found"), (403, 1, "blocked"), (429, 2, "rate_limited"), (500, 2, "transient")],
)
async def test_http_failures(transport, status: int, attempts: int, kind: str) -> None:
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["api.smartrecruiters.com"] * attempts
