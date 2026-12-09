"""Sanitized live fixtures and MockTransport only. No public board calls.

Shapes pinned live 2026-12-09 (tenants dover/xperteez/smart-gen-staffing):
feed ``{"jobs": [...]}`` with 15 job keys; ``remote`` enum
only/yes/no; ``absolute_url`` display slug may differ from the feed
slug while both sitemaps key on the feed slug; the jobs_sitemap is a
subset of the feed on larger boards (structural, not lag).
"""

import copy
import gzip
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
)
from jobindex.connectors.dover import DoverConnector, DoverPosting, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "dover"
BASE = "https://jobs.dover.com/dover"
ROBOTS = "https://jobs.dover.com/robots.txt"
CAREERS = "https://jobs.dover.com/feed/careers_sitemap"
JOBS_MAP = "https://jobs.dover.com/feed/jobs_sitemap"
FEED = "https://jobs.dover.com/feed/v1/boards/dover/jobs"


def _feed() -> dict:
    return json.loads((FIX / "feed.json").read_text())


def _sitemap(ids: list[str], slug: str = "dover") -> bytes:
    urls = "".join(
        f"<url><loc>https://jobs.dover.com/{slug}/{job_id}</loc>"
        f"<lastmod>2026-12-08</lastmod></url>"
        for job_id in ids
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    ).encode()


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "/",
        BASE + "/aa378aa1-79f3-4995-8667-b78a61c12b11",
        "https://app.dover.com/jobs/dover",
        "https://jobs.dover.com/acme-co",
    ],
)
def test_discovery(url):
    assert discover_board(url).tenant_key in {"dover", "acme-co"}
    assert discover_board(url).entry_url.startswith("https://jobs.dover.com/")


@pytest.mark.parametrize(
    "url",
    [
        "https://jobs.dover.com/",
        "https://jobs.dover.com/dover/abc",
        "https://jobs.dover.com/Dover",
        "https://jobs.dover.com/-bad",
        "https://jobs.dover.com/dover?x=1",
        "http://jobs.dover.com/dover",
        "https://jobs.dover.com.evil.test/dover",
        "https://jobs.dover.com@evil.test/dover",
        "https://jobs.dover.com:443/dover",
        "https://app.dover.com/dover",
        "https://jobs.dover.com/dover/../x",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug="dover"):
        tenant = discover_board(f"https://jobs.dover.com/{slug}")
        context = ConnectorContext(
            ConnectorConfig(
                "dover",
                tenant,
                "source-" + slug,
                max_attempts=2,
                rate_limit_config=RateLimitConfig(
                    requests_per_second=1000, burst_allowance=20
                ),
                retry_base_wait=0,
                retry_max_wait=1,
                retry_jitter=0,
            )
        )
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
            headers={"User-Agent": "fixture-agent"},
        )
        monkeypatch.setattr(context, "_client", client)
        return DoverConnector(context), tenant, client

    return setup


def _handler(calls, *, feed=None, jobs_map=None, careers=None, robots=None, feed_status=200):
    feed_body = feed if feed is not None else _feed()
    feed_ids = (
        [job["id"] for job in feed_body.get("jobs", [])]
        if isinstance(feed_body, dict)
        else []
    )
    jobs_body = jobs_map if jobs_map is not None else _sitemap(feed_ids)
    careers_body = careers if careers is not None else (FIX / "careers_sitemap.xml").read_bytes()
    robots_body = robots if robots is not None else (FIX / "robots.txt").read_bytes()

    def handle(request):
        url = str(request.url)
        calls.append(url)
        assert request.method == "GET"
        assert {"authorization", "cookie"}.isdisjoint(request.headers)
        if url == ROBOTS:
            return httpx.Response(200, content=robots_body)
        if url == CAREERS:
            return httpx.Response(200, content=careers_body)
        if url == JOBS_MAP:
            return httpx.Response(200, content=jobs_body)
        if url == FEED:
            if isinstance(feed_body, bytes):
                return httpx.Response(feed_status, content=feed_body)
            return httpx.Response(feed_status, json=feed_body)
        raise AssertionError(f"unexpected request {url}")

    return handle


async def test_full_equality_mapping_and_proof(transport):
    calls = []
    connector, tenant, client = transport(_handler(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
    assert page.is_last and page.next_cursor is None
    assert page.http_status == 200
    assert len(page.postings) == 5
    # Set equality: total reconciles exactly, run is closure-eligible.
    assert page.total_expected == 5
    post = next(
        p for p in page.postings if p.external_id == "aa378aa1-79f3-4995-8667-b78a61c12b11"
    )
    assert isinstance(post, DoverPosting)
    assert (post.platform_key, post.tenant_key, post.source_id) == (
        "dover",
        "dover",
        "source-dover",
    )
    # ?rs= tracking parameter stripped from the canonical URL.
    assert post.source_url == f"{BASE}/{post.external_id}"
    assert post.apply_urls == (post.source_url,)
    assert post.remote_raw == "remote"
    assert post.company_raw == "Dover"
    assert post.description_html.strip()
    assert post.posted_at_raw and post.updated_at_raw
    assert post.salary_raw is None and post.employment_type_raw is None
    assert calls == [ROBOTS, CAREERS, JOBS_MAP, FEED]


async def test_mismatch_feed_superset_upserts_but_never_closes(transport):
    feed = _feed()
    ids = [job["id"] for job in feed["jobs"]]
    calls = []
    connector, tenant, client = transport(_handler(calls, jobs_map=_sitemap(ids[:-1])))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 5  # upserts still flow
    # |union| + |feed-sitemap| = 5 + 1: ingestion reconciliation fails.
    assert page.total_expected == 6


async def test_mismatch_sitemap_superset_never_closes(transport):
    feed = _feed()
    ids = [job["id"] for job in feed["jobs"]]
    extra = "11111111-2222-4333-8444-555555555555"
    connector, tenant, client = transport(_handler([], jobs_map=_sitemap([*ids, extra])))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 5
    assert page.total_expected == 6


async def test_equal_counts_different_identities_never_closes(transport):
    # Count equality alone must never authorize closures (W2-M3).
    feed = _feed()
    ids = [job["id"] for job in feed["jobs"]]
    swapped = [*ids[:-1], "11111111-2222-4333-8444-555555555555"]
    connector, tenant, client = transport(_handler([], jobs_map=_sitemap(swapped)))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 5
    assert page.total_expected == 7  # union 6 + feed-only 1


async def test_valid_empty_board(transport):
    connector, tenant, client = transport(
        _handler([], feed={"jobs": []}, jobs_map=_sitemap([]))
    )
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == ()
    assert page.total_expected == 0
    assert page.is_last


async def test_t1_slug_absent_from_careers_is_invalid_tenant(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(calls, careers=_sitemap([], "other")), slug="dover"
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="invalid tenant"):
            await connector.list_page(tenant)
    assert FEED not in calls  # feed never fetched for an invalid tenant


async def test_truncation_signal_rejected(transport):
    feed = _feed()
    feed["count"] = 5
    connector, tenant, client = transport(_handler([], feed=feed))
    async with client:
        with pytest.raises(ConnectorParseError, match="truncation"):
            await connector.list_page(tenant)


@pytest.mark.parametrize(
    ("value", "expected"), [("only", "remote"), ("yes", "hybrid"), ("no", "onsite")]
)
async def test_remote_enum_mapping(transport, value, expected):
    feed = _feed()
    for job in feed["jobs"]:
        job["remote"] = value
    connector, tenant, client = transport(_handler([], feed=feed))
    async with client:
        page = await connector.list_page(tenant)
    assert {p.remote_raw for p in page.postings} == {expected}


async def test_unknown_remote_value_rejected(transport):
    feed = _feed()
    feed["jobs"][0]["remote"] = "sometimes"
    connector, tenant, client = transport(_handler([], feed=feed))
    async with client:
        with pytest.raises(ConnectorParseError, match="Unmapped Dover remote"):
            await connector.list_page(tenant)


async def test_display_slug_may_differ_from_feed_slug(transport):
    feed = _feed()
    for job in feed["jobs"]:
        job["absolute_url"] = job["absolute_url"].replace("/dover/", "/dover-inc/")
    connector, tenant, client = transport(_handler([], feed=feed))
    async with client:
        page = await connector.list_page(tenant)
    assert page.total_expected == 5
    assert page.postings[0].source_url.startswith("https://jobs.dover.com/dover-inc/")
    assert page.postings[0].raw["display_slug"] == "dover-inc"


async def test_mixed_display_slugs_rejected(transport):
    feed = _feed()
    feed["jobs"][0]["absolute_url"] = feed["jobs"][0]["absolute_url"].replace(
        "/dover/", "/other-co/"
    )
    connector, tenant, client = transport(_handler([], feed=feed))
    async with client:
        with pytest.raises(ConnectorParseError, match="mixes display slugs"):
            await connector.list_page(tenant)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda j: j.update(absolute_url="https://evil.test/dover/" + j["id"]),
        lambda j: j.update(absolute_url="https://jobs.dover.com/dover/11111111-2222-4333-8444-555555555555"),
        lambda j: j.update(absolute_url=j["absolute_url"] + "&utm=x"),
        lambda j: j.pop("title"),
        lambda j: j.update(id="not-a-uuid"),
        lambda j: j.update(content=42),
    ],
)
async def test_contract_violations_rejected(transport, mutate):
    feed = _feed()
    mutate(feed["jobs"][0])
    connector, tenant, client = transport(_handler([], feed=feed))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_conflicting_duplicate_rejected_identical_deduped(transport):
    feed = _feed()
    feed["jobs"].append(copy.deepcopy(feed["jobs"][0]))
    connector, tenant, client = transport(_handler([], feed=feed))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 5

    feed["jobs"][-1]["title"] = "Changed Title"
    connector, tenant, client = transport(_handler([], feed=feed))
    async with client:
        with pytest.raises(ConnectorParseError, match="Conflicting duplicate"):
            await connector.list_page(tenant)


async def test_robots_disallow_fails_closed(transport):
    calls = []
    robots = b"User-agent: *\nDisallow: /feed/\n"
    connector, tenant, client = transport(_handler(calls, robots=robots))
    async with client:
        with pytest.raises(ConnectorParseError, match="robots-disallowed"):
            await connector.list_page(tenant)
    assert calls == [ROBOTS]


async def test_robots_404_means_no_restrictions(transport):
    def handle(request):
        url = str(request.url)
        if url == ROBOTS:
            return httpx.Response(404, content=b"not found")
        return _handler([])(request)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert page.total_expected == 5


async def test_gzip_feed_round_trips_through_context(transport):
    # W2-M2 seam case: a gzip-encoded feed body must parse through the
    # production context (the _send_bounded double-decode regression).
    payload = gzip.compress((FIX / "feed.json").read_bytes())

    def handle(request):
        url = str(request.url)
        if url == FEED:
            return httpx.Response(
                200,
                content=payload,
                headers={
                    "Content-Encoding": "gzip",
                    "Content-Length": str(len(payload)),
                },
            )
        return _handler([])(request)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 5
    assert page.total_expected == 5


async def test_feed_http_error_propagates(transport):
    connector, tenant, client = transport(_handler([], feed_status=500))
    async with client:
        with pytest.raises(httpx.HTTPError):
            await connector.list_page(tenant)


async def test_cursor_rejected_and_detail_is_noop(transport):
    connector, tenant, client = transport(_handler([]))
    async with client:
        with pytest.raises(ValueError, match="no cursor"):
            await connector.list_page(tenant, cursor="x")
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
        assert detail is page.postings[0]
        foreign = DoverPosting(
            external_id=page.postings[0].external_id,
            title="x",
            source_url=page.postings[0].source_url,
            apply_urls=(),
            tenant_key="other",
            source_id="source-other",
        )
        with pytest.raises(ValueError, match="belonging to this source"):
            await connector.fetch_detail(tenant, foreign)
