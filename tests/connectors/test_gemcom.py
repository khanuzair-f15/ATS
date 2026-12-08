"""Sanitized discovery fixtures and MockTransport only. No public board calls.

Gem's REST shape is documented; its GraphQL documents were corrected live
by the D8 probe on 2026-12-08 (``$boardId: String!`` with the vanity slug
value; the spec-derived ``ID!`` form returns HTTP 400). These contract
tests pin the corrected documents and every consumed field on both
surfaces. Unknown-slug behaviour is measured (REST 404, GraphQL null
board): no error shape is ever read as an empty board.
"""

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
from jobindex.connectors.gem import (
    _BOARD_QUERY,
    _DETAIL_QUERY,
    _LIST_QUERY,
    GemConnector,
    GemPosting,
    discover_board,
)
from jobindex.db.enums import RemoteStatus, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "gemcom"
BASE = "https://jobs.gem.com/"
REST = "https://api.gem.com/job_board/v0/gem/job_posts/"
GQL = "https://jobs.gem.com/api/public/graphql/batch"
EXT1 = "am9icG9zdDoxt66pB6mvVDH0kCIS4bLF"


@pytest.mark.parametrize(
    "url",
    [BASE + "gem", BASE + "gem/", BASE + "gem/" + EXT1, BASE + "acme-corp/" + EXT1],
)
def test_discovery(url):
    assert discover_board(url).entry_url == BASE + url.split("/")[3]


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "api",
        BASE + "api/public/graphql/batch",
        BASE + "../x",
        BASE + "a%2Fb",
        BASE + "Gem",
        BASE + "-bad",
        BASE + "a#b",
        BASE + "a?redirect=x",
        BASE + "a\nb",
        "http://jobs.gem.com/gem",
        "https://jobs.gem.com.evil.test/gem",
        "https://jobs.gem.com@evil.test/gem",
        "https://jobs.gem.com:443/gem",
        "https://api.gem.com/job_board/v0/gem/job_posts/",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug="gem"):
        tenant = discover_board(BASE + slug)
        context = ConnectorContext(
            ConnectorConfig(
                "gemcom",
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
        return GemConnector(context), tenant, client

    return setup


def _fixture(name):
    return (FIX / name).read_bytes()


def _board_handler(
    rest_body,
    *,
    board="graphql_board.json",
    count="graphql_count_3.json",
    detail="graphql_detail.json",
    calls=None,
    gql_status=200,
):
    """REST + GraphQL handler dispatching on the GraphQL operation name."""

    def handle(request):
        url = str(request.url)
        if calls is not None:
            calls.append((request.method, url))
        if url == REST:
            assert request.method == "GET"
            assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
            return httpx.Response(200, content=rest_body)
        assert url == GQL and request.method == "POST"
        assert request.headers.get("origin") == "https://jobs.gem.com"
        if gql_status != 200:
            return httpx.Response(gql_status)
        operations = json.loads(request.content)
        name = operations[0]["operationName"]
        body = {"JobBoardExternal": board, "JobBoardList": count, "ExternalJobPosting": detail}[
            name
        ]
        return httpx.Response(200, content=_fixture(body))

    return handle


async def test_mapping_cross_check_and_detail(transport):
    calls = []
    listing = json.loads(_fixture("gem_board.json"))
    connector, tenant, client = transport(_board_handler(_fixture("gem_board.json"), calls=calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        # PARTIAL oracle: WINDOWED never closes by absence.
        assert not closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 3 and page.http_status == 200
        assert [p.external_id for p in page.postings] == [EXT1, listing[1]["id"], listing[2]["id"]]
        post = page.postings[0]
        assert isinstance(post, GemPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "gemcom",
            "gem",
            "source-gem",
        )
        assert post.company_raw == "Gem"
        assert post.location_raw == "San Francisco, CA; San Francisco HQ"
        assert post.remote_raw == "hybrid" and post.employment_type_raw == "full_time"
        assert post.posted_at_raw == "2026-11-20T00:00:00Z"
        assert post.updated_at_raw == "2026-12-01T00:00:00Z"
        assert post.salary_raw is None
        assert post.source_url == f"https://jobs.gem.com/gem/{EXT1}"
        assert post.apply_urls == (post.source_url,)
        assert post.description_html == listing[0]["content"]
        assert post.raw == listing[0] and post.ext_id == EXT1
        assert normalize_posting(post).remote_status is RemoteStatus.HYBRID
        remote, office = page.postings[1], page.postings[2]
        assert remote.remote_raw == "remote" and remote.location_raw == "Remote - US"
        assert office.remote_raw == "in_office"
        assert office.location_raw == "New York, NY; New York Office; San Francisco HQ"
        assert office.updated_at_raw is None
        # Detail: compensationHtml becomes verbatim salary text, never parsed.
        detailed = await connector.fetch_detail(tenant, post)
        assert detailed.salary_raw == (
            "<p>The annual cash compensation range for this position is $242,000-$262,000.</p>"
        )
        assert detailed.description_html == "<p>Synthetic detail description.</p>"
        assert detailed.listing_raw == listing[0]
        assert detailed.posted_at_raw == "2026-11-20T00:00:00Z"
    assert calls == [
        ("GET", REST),
        ("POST", GQL),
        ("POST", GQL),
        ("POST", GQL),
    ]


def test_graphql_documents_pin_corrected_board_id_type():
    # Measured live 2026-12-08 (D8 Packet 2): boardId is String! and
    # takes the vanity slug; ID! + GraphQL board id returns HTTP 400.
    assert "$boardId: String!" in _LIST_QUERY
    assert "$boardId: String!" in _DETAIL_QUERY
    assert "ID!" not in _LIST_QUERY and "ID!" not in _DETAIL_QUERY
    assert "$vanityUrlPath: String!" in _BOARD_QUERY


async def test_graphql_variables_carry_slug_not_board_id(transport):
    operations_seen = []

    def handle(request):
        if str(request.url) == REST:
            return httpx.Response(200, content=_fixture("gem_board.json"))
        operations = json.loads(request.content)
        operations_seen.extend(operations)
        name = operations[0]["operationName"]
        body = {
            "JobBoardExternal": "graphql_board.json",
            "JobBoardList": "graphql_count_3.json",
            "ExternalJobPosting": "graphql_detail.json",
        }[name]
        return httpx.Response(200, content=_fixture(body))

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        await connector.fetch_detail(tenant, page.postings[0])
    by_name = {op["operationName"]: op for op in operations_seen}
    # Board lookup resolves the GraphQL id (fixture: OatsJobBoard:1), but
    # count + detail must send the slug — never the resolved board id.
    assert by_name["JobBoardExternal"]["variables"] == {"vanityUrlPath": "gem"}
    assert by_name["JobBoardList"]["variables"] == {"boardId": "gem"}
    assert by_name["ExternalJobPosting"]["variables"]["boardId"] == "gem"
    assert by_name["JobBoardList"]["query"] == _LIST_QUERY
    assert by_name["ExternalJobPosting"]["query"] == _DETAIL_QUERY


async def test_count_mismatch_is_incomplete_but_upserts(transport):
    connector, tenant, client = transport(
        _board_handler(_fixture("gem_board.json"), count="graphql_count_2.json")
    )
    async with client:
        page = await connector.list_page(tenant)
        # REST found 3, GraphQL says 2: postings returned, total reconciles
        # as incomplete in generic ingestion; nothing closes (WINDOWED).
        assert len(page.postings) == 3 and page.total_expected == 2


async def test_graphql_transport_failure_leaves_count_unknown(transport):
    calls = []
    connector, tenant, client = transport(
        _board_handler(_fixture("gem_board.json"), calls=calls, gql_status=500)
    )
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 3 and page.total_expected is None
        assert page.postings[0].company_raw is None
    # WS-F flip recorded 2026-12-08: post_read_only=True, so the failed
    # POST retries once under max_attempts=2 (fresh admission per attempt).
    assert [c for c in calls if c[0] == "POST"] == [("POST", GQL), ("POST", GQL)]


async def test_graphql_schema_drift_fails_loudly(transport):
    def handle(request):
        if str(request.url) == REST:
            return httpx.Response(200, content=_fixture("gem_board.json"))
        return httpx.Response(200, json=[{"data": {"jobBoardExternal": {"id": "x"}}}])

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_legit_empty_board_needs_oracle_zero(transport):
    connector, tenant, client = transport(
        _board_handler(_fixture("gem_empty.json"), count="graphql_count_0.json")
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_empty_rest_with_nonzero_graphql_is_mismatch(transport):
    connector, tenant, client = transport(_board_handler(_fixture("gem_empty.json")))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.total_expected == 3


async def test_unknown_slug_gap_null_board_is_invalid_tenant(transport):
    # Named gap: unknown-slug REST behaviour is unverified. The documented
    # GraphQL not-found shape (jobBoardExternal: null) marks the tenant
    # invalid; it must never be recorded as an empty board.
    for rest in ("gem_empty.json", "gem_board.json"):
        connector, tenant, client = transport(
            _board_handler(_fixture(rest), board="graphql_board_null.json")
        )
        async with client:
            with pytest.raises(ConnectorParseError, match="board not found"):
                await connector.list_page(tenant)


async def test_unknown_slug_gap_error_payload_never_empty(transport):
    connector, tenant, client = transport(_board_handler(_fixture("gem_error_payload.json")))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_board_isolation_and_cursor(transport):
    connector, tenant, client = transport(_board_handler(_fixture("gem_board.json")))
    other, acme, other_client = transport(lambda r: pytest.fail("unexpected request"), "acme")
    async with client, other_client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.fetch_detail(acme, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="1")


def _job(**overrides):
    job = {
        "id": EXT1,
        "title": "Engineer",
        "absolute_url": f"https://jobs.gem.com/gem/{EXT1}",
        "content": "<p>Synthetic.</p>",
        "location": {"name": "Berlin"},
        "offices": [],
        "location_type": "remote",
        "employment_type": "full_time",
        "first_published_at": "2026-01-02T00:00:00Z",
        "updated_at": None,
    }
    job.update(overrides)
    return job


@pytest.mark.parametrize(
    "data",
    [
        {},
        "nope",
        ["nope"],
        [{k: v for k, v in _job().items() if k != "id"}],
        [{k: v for k, v in _job().items() if k != "title"}],
        [{k: v for k, v in _job().items() if k != "content"}],
        [{k: v for k, v in _job().items() if k != "location_type"}],
        [{k: v for k, v in _job().items() if k != "employment_type"}],
        [{k: v for k, v in _job().items() if k != "first_published_at"}],
        [{k: v for k, v in _job().items() if k != "updated_at"}],
        [{k: v for k, v in _job().items() if k != "offices"}],
        [_job(id="bad id!")],
        [_job(id=42)],
        [_job(title="")],
        [_job(content=42)],
        [_job(location="Berlin")],
        [_job(location={})],
        [_job(offices="Berlin")],
        [_job(location_type="wfh")],
        [_job(location_type=True)],
        [_job(employment_type=42)],
        [_job(first_published_at=42)],
        [_job(absolute_url="https://evil.test/gem/" + EXT1)],
        [_job(absolute_url="https://jobs.gem.com/other/" + EXT1)],
        [_job(absolute_url="https://jobs.gem.com/gem")],
        [_job(), _job()],
    ],
)
async def test_malformed_listing_raises_parse_error(transport, data):
    connector, tenant, client = transport(_board_handler(json.dumps(data).encode()))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


@pytest.mark.parametrize(
    "detail",
    [
        "graphql_detail_null.json",
    ],
)
async def test_detail_not_found_is_parse_error(transport, detail):
    connector, tenant, client = transport(_board_handler(_fixture("gem_board.json"), detail=detail))
    async with client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, post)


async def test_detail_drift_and_identity(transport):
    drifted = [
        {
            "data": {
                "oatsExternalJobPosting": {
                    "id": "T2F0c0pvYlBvc3Q6NDQxODYyMQ==",
                    "title": "Different Title",
                    "descriptionHtml": "<p>x</p>",
                    "compensationHtml": None,
                    "firstPublishedTsSec": None,
                }
            }
        }
    ]

    def handle(request):
        if str(request.url) == REST:
            return httpx.Response(200, content=_fixture("gem_board.json"))
        name = json.loads(request.content)[0]["operationName"]
        if name == "ExternalJobPosting":
            return httpx.Response(200, json=drifted)
        body = "graphql_board.json" if name == "JobBoardExternal" else "graphql_count_3.json"
        return httpx.Response(200, content=_fixture(body))

    connector, tenant, client = transport(handle)
    async with client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ConnectorParseError, match="title mismatch"):
            await connector.fetch_detail(tenant, post)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [(404, 1, "not_found"), (403, 1, "blocked"), (429, 2, "rate_limited"), (500, 2, "transient")],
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
        assert calls == ["api.gem.com"] * attempts
