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
from jobindex.connectors.workable import WorkableConnector, WorkablePosting, discover_account
from jobindex.db.enums import RemoteStatus, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "workable"
BASE = "https://apply.workable.com/"


@pytest.mark.parametrize(
    "url",
    [
        BASE + "huggingface",
        BASE + "huggingface/",
        BASE + "huggingface/j/81B46579FE",
        "https://huggingface.workable.com/",
        "https://huggingface.workable.com/j/81B46579FE",
    ],
)
def test_discovery(url):
    assert discover_account(url) == discover_account(BASE + "huggingface")


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "j/81B46579FE",
        BASE + "../x",
        BASE + "a%2Fb",
        BASE + "HuggingFace",
        BASE + "-bad",
        BASE + "a#b",
        BASE + "a?redirect=x",
        BASE + "a/j/",
        BASE + "a\nb",
        "http://apply.workable.com/a",
        "https://apply.workable.com.evil.test/a",
        "https://apply.workable.com@evil.test/a",
        "https://apply.workable.com:443/a",
        "https://www.workable.com/",
        "https://api.workable.com/",
    ],
)
def test_reject_unsafe_or_unknown_account(url):
    with pytest.raises(ValueError):
        discover_account(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, account="huggingface"):
        tenant = discover_account(BASE + account)
        context = ConnectorContext(
            ConnectorConfig(
                "workable",
                tenant,
                "source-" + account,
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
        return WorkableConnector(context), tenant, client

    return setup


async def test_mapping_remote_and_location_variants(transport):
    calls = []
    listing = json.loads((FIX / "huggingface.json").read_text())

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert closure_eligible(connector.completeness)
        assert page.total_expected == 3 and page.http_status == 200
        assert [p.external_id for p in page.postings] == [
            "81B46579FE",
            "19A136F8E2",
            "DB4D7C0EC8",
        ]
        post = page.postings[0]
        assert isinstance(post, WorkablePosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "workable",
            "huggingface",
            "source-huggingface",
        )
        assert post.company_raw == "Hugging Face"
        assert post.location_raw == "Paris, Île-de-France, France"
        assert post.remote_raw == "remote" and post.employment_type_raw == "Full-time"
        assert post.posted_at_raw == "2026-05-29" and post.updated_at_raw is None
        assert post.salary_raw is None
        assert post.source_url == "https://apply.workable.com/j/81B46579FE"
        assert post.apply_urls == ("https://apply.workable.com/j/81B46579FE/apply",)
        assert post.description_html == listing["jobs"][0]["description"]
        assert post.raw == listing["jobs"][0]
        # Country-only job whose only location is hidden: country still names it.
        hidden = page.postings[2]
        assert hidden.location_raw == "France" and hidden.remote_raw == "remote"
        assert hidden.raw["locations"][0]["hidden"] is True
        # detail is already complete from details=true: same object, no request.
        assert await connector.fetch_detail(tenant, post) is post
        assert normalize_posting(post).remote_status is RemoteStatus.REMOTE
    assert calls == ["https://apply.workable.com/api/v1/widget/accounts/huggingface?details=true"]


async def test_not_remote_never_infers_onsite(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "careers.json").read_bytes()), "careers"
    )
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.company_raw == "Workable"
        assert post.remote_raw is None
        assert post.location_raw == "London, England, United Kingdom"
        # published_on wins over the earlier created_at.
        assert post.posted_at_raw == "2026-11-05"


async def test_empty_board_is_valid_complete_listing(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes()), "emptyco"
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_task_shape_fallback_and_created_at_fallback(transport):
    data = {
        "name": "Fallback Co",
        "jobs": [
            {
                "title": "Engineer",
                "shortcode": "ABC123",
                "url": "https://apply.workable.com/j/ABC123",
                "application_url": "https://apply.workable.com/j/ABC123/apply",
                "employment_type": "Contract",
                "remote": True,
                "location": {"city": "Berlin", "region": "Berlin", "country": "Germany"},
                "created_at": "2026-01-02",
                "description": "Build things",
            }
        ],
    }
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data), "fallbackco")
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.location_raw == "Berlin, Berlin, Germany"
        assert post.remote_raw == "remote"
        assert post.posted_at_raw == "2026-01-02"
        assert post.employment_type_raw == "Contract"


async def test_multi_location_rows_merge_by_shortcode(transport):
    row = {
        "title": "Engineer",
        "shortcode": "MULTI1",
        "url": "https://apply.workable.com/j/MULTI1",
        "application_url": "https://apply.workable.com/j/MULTI1/apply",
        "telecommuting": False,
        "published_on": "2026-01-02",
        "description": "Build things",
        "locations": [
            {
                "country": "Germany",
                "countryCode": "DE",
                "city": "Berlin",
                "region": "Berlin",
                "hidden": False,
            }
        ],
    }
    other_place = {
        **row,
        "locations": [
            {
                "country": "France",
                "countryCode": "FR",
                "city": "Paris",
                "region": "Île-de-France",
                "hidden": False,
            }
        ],
    }
    data = {"name": "Multi Co", "jobs": [row, other_place, row]}
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data), "multico")
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 1
        [post] = page.postings
        assert post.location_raw == "Berlin, Berlin, Germany; Paris, Île-de-France, France"
        assert post.raw == row


async def test_account_isolation_and_cursor(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "careers.json").read_bytes()), "careers"
    )
    other, huggingface, other_client = transport(lambda r: pytest.fail("unexpected request"))
    async with client, other_client:
        [post] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.fetch_detail(huggingface, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await other.list_page(huggingface, cursor="1")


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        {"jobs": {}},
        {"name": 42, "jobs": []},
        {"jobs": ["nope"]},
        {"jobs": [{"title": "No shortcode"}]},
        {"jobs": [{"shortcode": "ABC123"}]},
        {"jobs": [{"shortcode": "bad code!", "title": "X"}]},
        {"jobs": [{"shortcode": "ABC123", "title": "X"}]},
        {
            "jobs": [
                {
                    "shortcode": "ABC123",
                    "title": "X",
                    "url": "javascript:alert(1)",
                }
            ]
        },
        {
            "jobs": [
                {
                    "shortcode": "ABC123",
                    "title": "X",
                    "url": "https://apply.workable.com/j/ABC123",
                    "telecommuting": "yes",
                }
            ]
        },
        {
            "jobs": [
                {
                    "shortcode": "ABC123",
                    "title": "X",
                    "url": "https://apply.workable.com/j/ABC123",
                    "locations": "Berlin",
                }
            ]
        },
        {
            "jobs": [
                {
                    "shortcode": "ABC123",
                    "title": "X",
                    "url": "https://apply.workable.com/j/ABC123",
                    "description": 42,
                }
            ]
        },
        {
            "jobs": [
                {"shortcode": "ABC123", "title": "One", "url": "https://apply.workable.com/j/A"},
                {"shortcode": "ABC123", "title": "Two", "url": "https://apply.workable.com/j/A"},
            ]
        },
    ],
)
async def test_malformed_listing_raises_parse_error(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_malformed_fixture_and_json(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "malformed.json").read_bytes())
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"jobs":'))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant)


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
        assert calls == ["apply.workable.com"] * attempts
