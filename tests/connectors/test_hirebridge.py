"""Live-shape-derived fixtures and MockTransport only. No public site calls."""

import gzip
import json
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, Tenant, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.feeds import FeedDisabledError, InvalidTenantError
from jobindex.connectors.hirebridge import HireBridgeConnector, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "hirebridge"
FEED_URL = "https://rss.hirebridge.com/6875.json"
LIST_URL = "https://recruit.hirebridge.com/v3/Jobs/list.aspx?cid=6875"


@pytest.mark.parametrize(
    "url",
    [
        LIST_URL,
        "https://recruit.hirebridge.com/v3/Jobs/JobDetails.aspx?cid=6875&jid=610678",
        "https://recruit.hirebridge.com/v3/Jobs/JobDetails.aspx?cid=6875&jid=610678&bid=12",
        FEED_URL,
        "https://rss.hirebridge.com/6875.xml",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == "6875"
    assert tenant.entry_url == LIST_URL


@pytest.mark.parametrize(
    "url",
    [
        "https://recruit.hirebridge.com/v3/Jobs/list.aspx",
        "https://recruit.hirebridge.com/v3/Jobs/list.aspx?cid=abc",
        "https://recruit.hirebridge.com/v3/Jobs/list.aspx?cid=6875&x=1",
        "http://recruit.hirebridge.com/v3/Jobs/list.aspx?cid=6875",
        "https://rss.hirebridge.com/6875.json?x=1",
        "https://evil.test/v3/Jobs/list.aspx?cid=6875",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, cid="6875", publisher="Sovos Compliance"):
        base = discover_board(f"https://recruit.hirebridge.com/v3/Jobs/list.aspx?cid={cid}")
        config = {} if publisher is None else {"publisher": publisher}
        tenant = Tenant(base.tenant_key, base.entry_url, config=config)
        context = ConnectorContext(
            ConnectorConfig(
                "hirebridge",
                tenant,
                "source-" + cid,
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
        return HireBridgeConnector(context), tenant, client

    return setup


def _handler(feed_response, list_response=None, calls=None):
    def handle(request):
        if calls is not None:
            calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        if str(request.url) == FEED_URL:
            return feed_response
        if str(request.url) == LIST_URL:
            assert list_response is not None, "unexpected HTML cross-check"
            return list_response
        raise AssertionError(f"unexpected URL {request.url}")

    return handle


def _feed(content: bytes, status: int = 200):
    return httpx.Response(status, content=content, headers={"Content-Type": "application/json"})


def _list(content: bytes, status: int = 200):
    return httpx.Response(status, content=content, headers={"Content-Type": "text/html"})


async def test_mapping_complete_snapshot(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(
            _feed((FIX / "feed.json").read_bytes()), _list((FIX / "list.html").read_bytes()), calls
        )
    )
    async with client:
        assert isinstance(connector, Connector)
        assert connector.platform_key == "hirebridge"
        assert connector.transport is TransportClass.BOARD_API
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
    assert calls == [FEED_URL, LIST_URL]
    assert page.is_last and page.total_expected == 3 and page.http_status == 200
    first, second, occurrence = page.postings
    # Occurrence identity: jid 610678 repeats per location (locvalue).
    assert first.external_id == "610678:1170"
    assert occurrence.external_id == "610678:1172"
    assert occurrence.location_raw == "Lisbon, Portugal"
    assert first.title == "Strategic Account Executive"
    assert first.source_url == (
        "https://recruit.hirebridge.com/v3/Jobs/JobDetails.aspx?cid=6875&jid=610678&locvalue=1170"
    )
    assert first.apply_urls == (first.source_url,)
    assert "Own the enterprise sales cycle" in first.description_html
    assert "alert" not in first.description_html
    assert "<!DOCTYPE" not in first.description_html
    assert first.location_raw == "US-Remote"
    assert first.remote_raw == "US-Remote"
    assert first.employment_type_raw == "Full Time"
    assert first.salary_raw is None
    assert first.posted_at_raw == "Mon, 16 Nov 2026 00:00:00 GMT"
    assert first.updated_at_raw == "Mon, 16 Nov 2026 00:00:00 GMT"
    assert first.company_raw == "Sovos Compliance"
    assert first.raw["feed_lastBuildDate"] == "Sun, 06 Dec 2026 18:28:10 GMT"
    assert second.salary_raw == "USD 70000 - 90000"
    assert second.remote_raw is None
    assert connector.last_generation is not None
    assert connector.last_generation.stamp == "Sun, 06 Dec 2026 18:28:10 GMT"


async def test_single_object_job_normalized(transport):
    connector, tenant, client = transport(
        _handler(
            _feed((FIX / "feed_single.json").read_bytes()), _list((FIX / "list.html").read_bytes())
        )
    )
    async with client:
        page = await connector.list_page(tenant)
    # HTML lists 610700 too: HTML is not a subset of the single-job
    # feed, so the run upserts but its total cannot reconcile.
    assert [p.external_id for p in page.postings] == ["610678:1170"]
    assert page.total_expected == 2  # 1 posting + 1 HTML-only jid


async def test_html_superset_violation_never_reconciles(transport):
    payload = json.loads((FIX / "feed.json").read_bytes())
    payload["source"]["job"] = payload["source"]["job"][:1]
    connector, tenant, client = transport(
        _handler(_feed(json.dumps(payload).encode()), _list((FIX / "list.html").read_bytes()))
    )
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 1
    assert page.total_expected == 2
    assert page.total_expected != len(page.postings)


async def test_valid_empty_board(transport):
    connector, tenant, client = transport(
        _handler(
            _feed((FIX / "feed_empty.json").read_bytes()),
            _list((FIX / "list_empty.html").read_bytes()),
        )
    )
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected == 0


async def test_empty_feed_with_live_html_is_incomplete(transport):
    connector, tenant, client = transport(
        _handler(
            _feed((FIX / "feed_empty.json").read_bytes()), _list((FIX / "list.html").read_bytes())
        )
    )
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == ()
    assert page.total_expected == 2  # 0 postings + 2 HTML-only jids


async def test_publisher_mismatch_is_invalid_tenant(transport):
    connector, tenant, client = transport(
        _handler(_feed((FIX / "feed.json").read_bytes())),
        publisher="Different Employer",
    )
    async with client:
        with pytest.raises(InvalidTenantError):
            await connector.list_page(tenant)


async def test_wrong_cid_job_url_fails_identity_guard(transport):
    payload = json.loads((FIX / "feed.json").read_bytes())
    payload["source"]["job"][0]["url"] = (
        "http://recruit.hirebridge.com/v3/careercenter/v2/details.aspx?jid=610678&cid=9999"
    )
    connector, tenant, client = transport(_handler(_feed(json.dumps(payload).encode())))
    async with client:
        with pytest.raises(ConnectorParseError, match="identity mismatch"):
            await connector.list_page(tenant)


async def test_missing_last_build_date_fails(transport):
    payload = json.loads((FIX / "feed.json").read_bytes())
    del payload["source"]["lastBuildDate"]
    connector, tenant, client = transport(_handler(_feed(json.dumps(payload).encode())))
    async with client:
        with pytest.raises(ConnectorParseError, match="lastBuildDate"):
            await connector.list_page(tenant)


async def test_malformed_json_fails(transport):
    connector, tenant, client = transport(_handler(_feed(b'{"source": {"job": [')))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_conflicting_duplicate_fails(transport):
    payload = json.loads((FIX / "feed.json").read_bytes())
    dupe = dict(payload["source"]["job"][0])
    dupe["title"] = "Different Title"
    payload["source"]["job"].append(dupe)
    connector, tenant, client = transport(_handler(_feed(json.dumps(payload).encode())))
    async with client:
        with pytest.raises(ConnectorParseError, match="Conflicting duplicate"):
            await connector.list_page(tenant)


async def test_feed_disabled_when_career_center_alive(transport):
    connector, tenant, client = transport(
        _handler(_feed(b"not found", 404), _list((FIX / "list.html").read_bytes()))
    )
    async with client:
        with pytest.raises(FeedDisabledError):
            await connector.list_page(tenant)


async def test_invalid_tenant_when_career_center_dead(transport):
    connector, tenant, client = transport(_handler(_feed(b"not found", 404), _list(b"gone", 404)))
    async with client:
        with pytest.raises(InvalidTenantError):
            await connector.list_page(tenant)


async def test_gzip_feed_round_trips(transport):
    body = (FIX / "feed.json").read_bytes()
    response = httpx.Response(
        200,
        content=gzip.compress(body),
        headers={"Content-Type": "application/json", "Content-Encoding": "gzip"},
    )
    connector, tenant, client = transport(
        _handler(response, _list((FIX / "list.html").read_bytes()))
    )
    async with client:
        page = await connector.list_page(tenant)
    assert page.total_expected == 3 and len(page.postings) == 3


async def test_cursor_rejected_and_detail_passthrough(transport):
    connector, tenant, client = transport(
        _handler(_feed((FIX / "feed.json").read_bytes()), _list((FIX / "list.html").read_bytes()))
    )
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="x")
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
    assert detail is page.postings[0]
