"""Doc-derived fixtures and MockTransport only. Live Comeet calls are blocked
(no publisher token); see tests/fixtures/comeet/README.md."""

import json
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, Tenant, closure_eligible
from jobindex.connectors.comeet import (
    ComeetConnector,
    ComeetPosting,
    MissingTokenError,
    discover_company,
)
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    RateLimitConfig,
    classify_error,
)

FIX = Path(__file__).parents[1] / "fixtures" / "comeet"
BASE = "https://www.comeet.co/jobs/companyname/30.005"
TOKEN = "fixture-token"


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "/",
        BASE + "/account-executive-austin/87.405",
        "https://www.comeet.com/jobs/companyname/30.005",
    ],
)
def test_discovery(url):
    assert discover_company(url) == discover_company(BASE)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.comeet.co/jobs/companyname",
        "https://www.comeet.co/jobs/companyname/not-a-uid",
        "https://www.comeet.co/jobs/companyname/30.005?token=x",
        "http://www.comeet.co/jobs/companyname/30.005",
        "https://www.comeet.co.evil.test/jobs/companyname/30.005",
        "https://www.comeet.co@evil.test/jobs/companyname/30.005",
        "https://www.comeet.co/jobs/CompanyName/30.005",
    ],
)
def test_reject_unsafe_or_unknown_company(url):
    with pytest.raises(ValueError):
        discover_company(url)


def test_tenant_config_must_not_carry_token():
    with pytest.raises(ValueError, match="must not carry secrets"):
        Tenant("30.005", BASE, config={"token": TOKEN})


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, *, with_token=True):
        tenant = discover_company(BASE)
        if with_token:
            monkeypatch.setenv("JOBINDEX_SECRET_source_comeet", TOKEN)
        else:
            monkeypatch.delenv("JOBINDEX_SECRET_source_comeet", raising=False)
            monkeypatch.delenv("JOBINDEX_SECRET_DIR", raising=False)
        context = ConnectorContext(
            ConnectorConfig(
                "comeet",
                tenant,
                "source-comeet",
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
        return ComeetConnector(context), tenant, client

    return setup


async def test_mapping_and_detail(transport):
    calls = []
    listing = json.loads((FIX / "positions.json").read_text())
    detail = json.loads((FIX / "detail.json").read_text())

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        assert request.url.params["token"] == TOKEN
        assert request.url.params["details"] == "true"
        if request.url.path.endswith("/87.405"):
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert closure_eligible(connector.completeness)
        assert page.total_expected == 2 and page.http_status == 200
        assert [p.external_id for p in page.postings] == ["87.405", "7D.766-1"]

        post = page.postings[0]
        assert isinstance(post, ComeetPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "comeet",
            "30.005",
            "source-comeet",
        )
        assert post.title == "Account Executive, Austin"
        assert post.source_url == listing[0]["url_active_page"]
        assert post.apply_urls == (listing[0]["url_active_page"],)  # no url_apply sent
        assert post.location_raw == "Austin, TX"
        assert post.employment_type_raw == "Full-time"
        assert post.remote_raw == "Remote"  # categories workplace_type
        assert post.company_raw == "Company Name"
        assert post.posted_at_raw is None
        assert post.updated_at_raw == "2017-05-26T14:22:46Z"
        assert post.description_html == (
            "<p>We are looking for ...</p>\n<p>Candidates should have ...</p>"
        )
        assert "doc-fixture-token" not in json.dumps(post.raw)
        assert "***REDACTED***" in post.raw["position_url"]

        second = page.postings[1]
        assert second.apply_urls == (listing[1]["url_apply"],)
        assert second.location_raw == "Berlin, DE"  # composed, no location.name
        assert second.remote_raw == "Remote"  # location.is_remote
        assert second.posted_at_raw == "2026-12-01T09:00:00Z"
        assert second.description_html == "<p>Build backend systems.</p>"

        fetched = await connector.fetch_detail(tenant, post)
        assert fetched.remote_raw == "Hybrid"
        assert fetched.posted_at_raw == "2017-05-20T10:00:00Z"
    assert calls == [
        "https://www.comeet.co/careers-api/2.0/company/30.005/positions"
        f"?token={TOKEN}&details=true",
        "https://www.comeet.co/careers-api/2.0/company/30.005/positions/87.405"
        f"?token={TOKEN}&details=true",
    ]


async def test_missing_token_is_blocked_without_request(transport):
    connector, tenant, client = transport(
        lambda r: pytest.fail("unexpected request"), with_token=False
    )
    async with client:
        with pytest.raises(MissingTokenError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "blocked"


async def test_empty_array_is_complete(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes())
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.is_last and page.postings == () and page.total_expected == 0


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"positions": []},
        ["nope"],
        [{"name": "No uid"}],
        [{"uid": "bad uid", "name": "Bad uid"}],
        [{"uid": "87.405", "name": "  "}],
        [{"uid": "87.405", "name": "Role"}],  # no position URL
        [
            {
                "uid": "87.405",
                "name": "Role",
                "url_active_page": "javascript:alert(1)",
            }
        ],
        [
            {
                "uid": "87.405",
                "name": "Role",
                "url_active_page": "https://www.comeet.co/jobs/x/30.005/r/87.405",
                "location": "Austin",
            }
        ],
        [
            {"uid": "87.405", "name": "A", "url_active_page": "https://www.comeet.co/a"},
            {"uid": "87.405", "name": "B", "url_active_page": "https://www.comeet.co/b"},
        ],
    ],
)
async def test_malformed_listing_never_returns_closure_evidence(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ValueError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_identical_duplicates_collapse(transport):
    item = {"uid": "87.405", "name": "Role", "url_active_page": "https://www.comeet.co/a"}
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=[item, item]))
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 1 and page.total_expected == 1


async def test_company_isolation_and_cursor(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "positions.json").read_bytes())
    )
    async with client:
        [post, _] = (await connector.list_page(tenant)).postings
        other = Tenant("98.008", "https://www.comeet.co/jobs/other/98.008")
        with pytest.raises(ValueError):
            await connector.list_page(other)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="1")
        foreign = ComeetPosting(
            external_id=post.external_id,
            title=post.title,
            source_url=post.source_url,
            apply_urls=post.apply_urls,
            tenant_key="98.008",
            source_id="source-comeet",
        )
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        (401, 1, "blocked"),
        (403, 1, "blocked"),
        (404, 1, "not_found"),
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
        assert calls == ["www.comeet.co"] * attempts


async def test_malformed_json(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b"[{"))
    async with client:
        with pytest.raises(ValueError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_detail_must_match_requested_position(transport):
    replies = iter(
        [
            httpx.Response(200, content=(FIX / "positions.json").read_bytes()),
            httpx.Response(
                200,
                json={
                    "uid": "99.999",
                    "name": "Another position",
                    "url_active_page": "https://www.comeet.co/jobs/x/30.005/r/99.999",
                },
            ),
        ]
    )
    connector, tenant, client = transport(lambda request: next(replies))
    async with client:
        [post, _] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError, match="uid mismatch"):
            await connector.fetch_detail(tenant, post)
