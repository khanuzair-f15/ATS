"""Live-shape-derived fixtures and MockTransport only. No public site calls."""

import gzip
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
from jobindex.connectors.jobvite import JobviteConnector, JobvitePosting, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "jobvite"
FEED_URL = "https://app.jobvite.com/CompanyJobs/Xml.aspx?c=q6NaVfwI"
BOARD_URL = "https://jobs.jobvite.com/tylertech/jobs"


@pytest.mark.parametrize(
    "url",
    [
        "https://jobs.jobvite.com/tylertech",
        "https://jobs.jobvite.com/tylertech/",
        "https://jobs.jobvite.com/tylertech/jobs",
        "https://jobs.jobvite.com/tylertech/job/odUyAfwZ",
        "https://jobs.jobvite.com/tylertech/job/odUyAfwZ/apply",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == "tylertech"
    assert tenant.entry_url == "https://jobs.jobvite.com/tylertech"


@pytest.mark.parametrize(
    "url",
    [
        "https://jobs.jobvite.com",
        "https://jobs.jobvite.com/",
        "https://jobs.jobvite.com/TylerTech",
        "https://jobs.jobvite.com/tylertech.evil.test",
        "https://jobs.jobvite.com@evil.test/tylertech",
        "http://jobs.jobvite.com/tylertech",
        "https://app.jobvite.com/CompanyJobs/Xml.aspx?c=q6NaVfwI",
        "https://jobs.jobvite.com/tylertech/careers",
        "https://jobs.jobvite.com/tylertech/job/abc",
        "https://jobs.jobvite.com/tylertech?x=1",
        "https://jobs.jobvite.com/tylertech#frag",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug="tylertech", eid="q6NaVfwI"):
        base = discover_board(f"https://jobs.jobvite.com/{slug}")
        config = {} if eid is None else {"company_eid": eid}
        tenant = Tenant(base.tenant_key, base.entry_url, config=config)
        context = ConnectorContext(
            ConnectorConfig(
                "jobvite",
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
        return JobviteConnector(context), tenant, client

    return setup


def _feed(content: bytes, status: int = 200):
    return httpx.Response(status, content=content, headers={"Content-Type": "text/xml"})


def _handler(feed_response, board_response=None, calls=None):
    def handle(request):
        if calls is not None:
            calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        if str(request.url) == FEED_URL:
            return feed_response
        if str(request.url) == BOARD_URL:
            assert board_response is not None, "unexpected board cross-check"
            return board_response
        raise AssertionError(f"unexpected URL {request.url}")

    return handle


async def test_mapping_full_enumeration(transport):
    calls = []
    connector, tenant, client = transport(
        _handler(_feed((FIX / "feed.xml").read_bytes()), calls=calls)
    )
    async with client:
        assert isinstance(connector, Connector)
        assert connector.platform_key == "jobvite"
        assert connector.transport is TransportClass.BOARD_API
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 3 and page.http_status == 200
        assert calls == [FEED_URL]  # nonempty feed needs no board cross-check

        first, second, third = page.postings
        assert isinstance(first, JobvitePosting)
        assert (first.platform_key, first.tenant_key, first.source_id) == (
            "jobvite",
            "tylertech",
            "source-tylertech",
        )
        assert first.external_id == "odUyAfwZ"
        assert first.title == "Professional Service Manager"
        assert first.source_url == "https://jobs.jobvite.com/tylertech/job/odUyAfwZ"
        assert first.apply_urls == ("https://jobs.jobvite.com/tylertech/job/odUyAfwZ/apply",)
        assert first.location_raw == "Vancouver, BC, Canada"
        assert first.posted_at_raw == "8/26/2026"
        assert first.employment_type_raw is None  # empty <jobtype> stays null
        assert first.salary_raw == "CAD 110000.00 - 140000.00 yearly"
        assert first.remote_raw is None
        assert first.company_raw == "Tyler Technologies"
        assert "hiring_x0020_manager" not in first.raw  # personal names dropped
        assert "created_x0020_by" not in first.raw
        assert "Professional Services Manager is responsible" in first.description_html
        assert "Responsibilities" in first.description_html
        assert "<p" not in first.description_html  # inert text HTML only
        assert first.raw["requisitionid"] == "2026-9427"
        assert second.employment_type_raw == "Full-Time"
        assert second.salary_raw is None  # no salary elements on this job
        assert "alert(1)" not in second.description_html  # script stripped
        # Child posting: composite identity, board URL via parentId.
        assert third.external_id == "oMW4Afw6-CFH9Xfwc"
        assert third.source_url == "https://jobs.jobvite.com/tylertech/job/oMW4Afw6"
        assert third.apply_urls == ("https://jobs.jobvite.com/tylertech/job/oMW4Afw6/apply",)
        assert third.raw["parentId"] == "oMW4Afw6"

        detail = await connector.fetch_detail(tenant, first)
        assert detail is first  # listing-inline, budget zero


async def test_gzip_feed_round_trips_through_context(transport):
    """W2-M2 seam test: gzip-encoded feed via the production context."""
    body = gzip.compress((FIX / "feed.xml").read_bytes())
    response = httpx.Response(
        200, content=body, headers={"Content-Type": "text/xml", "Content-Encoding": "gzip"}
    )
    connector, tenant, client = transport(_handler(response))
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 3
        assert [p.external_id for p in page.postings] == [
            "odUyAfwZ",
            "o0qHAfwr",
            "oMW4Afw6-CFH9Xfwc",
        ]


async def test_truncated_feed_is_incomplete(transport):
    truncated = (FIX / "feed.xml").read_bytes().replace(b"</result>", b"")
    connector, tenant, client = transport(_handler(_feed(truncated)))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b.replace(b"<result>", b"<jobs>").replace(b"</result>", b"</jobs>"),
        lambda b: b.replace(b"<title>Professional Service Manager</title>", b""),
        lambda b: b.replace(b"<description>", b"<body>", 1).replace(
            b"</description>", b"</body>", 1
        ),
        lambda b: b.replace(b"<date>8/26/2026</date>", b"<date>2026-08-26</date>"),
        lambda b: b.replace(b"c=q6NaVfwI&j=odUyAfwZ", b"c=ZZZZ9999&j=odUyAfwZ"),
        lambda b: b.replace(b"<id>odUyAfwZ</id>", b"<id>bad id!</id>"),
    ],
)
async def test_contract_drift_fails_loudly(transport, mutate):
    connector, tenant, client = transport(_handler(_feed(mutate((FIX / "feed.xml").read_bytes()))))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_identical_duplicate_dedupes_conflicting_fails(transport):
    feed = (FIX / "feed.xml").read_bytes()
    job = feed[feed.index(b"<job>") : feed.index(b"</job>") + len(b"</job>")]
    doubled = feed.replace(b"</result>", job + b"</result>")
    connector, tenant, client = transport(_handler(_feed(doubled)))
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 3  # identical duplicate reconciles

    conflict = doubled.replace(
        b"<title>Professional Service Manager</title>",
        b"<title>Changed Title</title>",
        1,
    )
    # second copy now differs in raw from the first occurrence ordering
    conflict = conflict.replace(b"</result>", b"")
    connector, tenant, client = transport(_handler(_feed(conflict + b"</result>")))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_empty_feed_valid_only_with_board_zero(transport):
    board = httpx.Response(200, content=(FIX / "board-empty.html").read_bytes())
    connector, tenant, client = transport(_handler(_feed((FIX / "empty.xml").read_bytes()), board))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_empty_feed_with_live_board_is_incomplete(transport):
    board = httpx.Response(200, content=(FIX / "board-jobs.html").read_bytes())
    connector, tenant, client = transport(_handler(_feed((FIX / "empty.xml").read_bytes()), board))
    async with client:
        with pytest.raises(ConnectorParseError, match="board lists jobs"):
            await connector.list_page(tenant)


async def test_nojobs_redirect_empty_only_with_board_zero(transport):
    redirect = httpx.Response(
        302, headers={"Location": "https://app.jobvite.com/CompanyJobs/NoJobs.htm"}
    )
    board = httpx.Response(200, content=(FIX / "board-empty.html").read_bytes())
    connector, tenant, client = transport(_handler(redirect, board))
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 0 and page.http_status == 302


async def test_nojobs_redirect_with_live_board_is_incomplete(transport):
    redirect = httpx.Response(
        302, headers={"Location": "https://app.jobvite.com/CompanyJobs/NoJobs.htm"}
    )
    board = httpx.Response(200, content=(FIX / "board-jobs.html").read_bytes())
    connector, tenant, client = transport(_handler(redirect, board))
    async with client:
        with pytest.raises(ConnectorParseError, match="board lists jobs"):
            await connector.list_page(tenant)


async def test_unexpected_redirect_fails(transport):
    redirect = httpx.Response(302, headers={"Location": "https://evil.test/steal"})
    connector, tenant, client = transport(_handler(redirect))
    async with client:
        with pytest.raises(ConnectorParseError, match="redirect"):
            await connector.list_page(tenant)


async def test_feed_404_with_live_board_is_disabled_not_empty(transport):
    board = httpx.Response(200, content=(FIX / "board-jobs.html").read_bytes())
    connector, tenant, client = transport(_handler(_feed(b"not found", 404), board))
    async with client:
        with pytest.raises(ConnectorParseError, match="disabled"):
            await connector.list_page(tenant)


async def test_feed_404_with_dead_board_is_invalid_tenant(transport):
    board = httpx.Response(404, content=b"no such board")
    connector, tenant, client = transport(_handler(_feed(b"not found", 404), board))
    async with client:
        with pytest.raises(ConnectorParseError, match="invalid"):
            await connector.list_page(tenant)


async def test_rate_limited_propagates(transport):
    connector, tenant, client = transport(_handler(_feed(b"slow down", 429)))
    async with client:
        with pytest.raises(httpx.HTTPError):
            await connector.list_page(tenant)


async def test_cursor_and_missing_eid_rejected(transport):
    connector, tenant, client = transport(_handler(_feed((FIX / "feed.xml").read_bytes())))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="1")

    connector, tenant, client = transport(
        _handler(_feed((FIX / "feed.xml").read_bytes())), eid=None
    )
    async with client:
        with pytest.raises(ValueError, match="companyEId"):
            await connector.list_page(tenant)


async def test_detail_requires_own_posting(transport):
    connector, tenant, client = transport(_handler(_feed((FIX / "feed.xml").read_bytes())))
    async with client:
        page = await connector.list_page(tenant)
        foreign = JobvitePosting(
            external_id="odUyAfwZ",
            title="x",
            source_url="https://jobs.jobvite.com/other/job/odUyAfwZ",
            apply_urls=(),
            tenant_key="other",
            source_id="source-other",
        )
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)
        assert await connector.fetch_detail(tenant, page.postings[0]) is page.postings[0]
