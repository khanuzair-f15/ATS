"""Sanitized live-shape derivatives and MockTransport only. No public board calls."""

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
from jobindex.connectors.exenzo import ExenzoConnector, ExenzoPosting, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "jobboardsoftwarecom"
HOST = "greenjobs.nl"
LISTING = f"https://{HOST}/en/sustainable-jobs"


@pytest.mark.parametrize(
    "url",
    [LISTING, LISTING + "/", "https://boards.example.org/nl/vacatures"],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.tenant_key == httpx.URL(url).host
    assert tenant.entry_url == url.rstrip("/")


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/en/sustainable-jobs",
        f"https://user@{HOST}/en/sustainable-jobs",
        f"https://{HOST}:443/en/sustainable-jobs",
        "https://192.168.0.1/en/sustainable-jobs",
        f"https://{HOST}/en/job/ai-engineer-l-young-talent-program-uc",
        f"https://{HOST}/sustainable-jobs",
        f"https://{HOST}/en/sustainable-jobs?page=2",
        f"https://{HOST}/en/sustainable-jobs/extra",
        f"https://{HOST}/EN/sustainable-jobs",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, entry=LISTING):
        tenant = discover_board(entry)
        context = ConnectorContext(
            ConnectorConfig(
                "jobboardsoftwarecom",
                tenant,
                "source-" + tenant.tenant_key,
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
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
        return ExenzoConnector(context), tenant, client

    return setup


def _board(calls, *, drift=False, shell_page=False, empty=False):
    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        page = request.url.params.get("page")
        if path == "/en/sustainable-jobs":
            if shell_page:
                return httpx.Response(200, content=(FIX / "shell.html").read_bytes())
            if empty:
                return httpx.Response(200, content=(FIX / "listing_empty.html").read_bytes())
            if page == "1":
                repeated = drift and calls.count(str(request.url)) > 1
                name = "listing_p2.html" if repeated else "listing_p1.html"
                return httpx.Response(200, content=(FIX / name).read_bytes())
            if page == "2":
                return httpx.Response(200, content=(FIX / "listing_p2.html").read_bytes())
            return httpx.Response(200, content=(FIX / "listing_empty.html").read_bytes())
        if path.startswith("/en/job/"):
            slug = path[len("/en/job/") :]
            fixture = FIX / f"detail_{slug}.html"
            if fixture.exists():
                return httpx.Response(200, content=fixture.read_bytes())
            return httpx.Response(404)
        return httpx.Response(404)

    return handle


async def _walk(connector, tenant):
    """Walk cursor segments to completion; return (postings, final page)."""
    postings = []
    cursor = None
    while True:
        page = await connector.list_page(tenant, cursor)
        postings.extend(page.postings)
        if page.is_last:
            return postings, page
        assert page.next_cursor is not None
        cursor = page.next_cursor


async def test_pagination_exhaustion_partial_oracle(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.HTML
        # PARTIAL oracle: closures are never authorized (D5 §3.6).
        assert not closure_eligible(connector.completeness)
        postings, page = await _walk(connector, tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected is None
        assert [p.external_id for p in postings] == [
            "ai-engineer-l-young-talent-program-uc",
            "solar-installer-ab",
            "wind-turbine-technician-cd",
        ]
        assert postings[0].title == "AI Engineer l Young Talent Program"
        expected = f"https://{HOST}/en/job/ai-engineer-l-young-talent-program-uc"
        assert postings[0].source_url == expected
    # pages 1,2,3,4 (two consecutive empties) + page-1 drift re-fetch
    assert len(calls) == 5


async def test_drift_refetch_joins_new_slugs(transport):
    calls = []
    connector, tenant, client = transport(_board(calls, drift=True))
    async with client:
        postings, page = await _walk(connector, tenant)
        ids = {p.external_id for p in postings}
        assert ids == {
            "ai-engineer-l-young-talent-program-uc",
            "solar-installer-ab",
            "wind-turbine-technician-cd",
        }
        assert page.total_expected is None  # drift never upgrades the oracle


async def test_legit_empty_board(transport):
    calls = []
    connector, tenant, client = transport(_board(calls, empty=True))
    async with client:
        postings, page = await _walk(connector, tenant)
        assert postings == [] and page.is_last
        assert page.total_expected is None


async def test_wrong_host_shell_is_not_empty(transport):
    calls = []
    connector, tenant, client = transport(_board(calls, shell_page=True))
    async with client:
        with pytest.raises(ConnectorParseError):
            await _walk(connector, tenant)


async def test_detail_mapping_and_identity(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        postings, _page = await _walk(connector, tenant)
        posting = postings[0]
        assert isinstance(posting, ExenzoPosting)
        detail = await connector.fetch_detail(tenant, posting)
        assert detail.title == "AI Engineer l Young Talent Program"
        assert detail.company_raw == "Helloprint"
        assert detail.location_raw == "Rotterdam, NL"
        assert detail.posted_at_raw == "2026-11-05 00:00:00"
        assert detail.description_html == "<p>Build AI-first commerce.</p>"
        assert detail.raw["identifier"] == "0d499fed-7746-4bd6-bb3d-227729c42885"
        assert detail.external_id == posting.external_id


async def test_detail_rejects_foreign_posting(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    foreign = ExenzoPosting(
        external_id="ai-engineer-l-young-talent-program-uc",
        title="X",
        source_url=f"https://{HOST}/en/job/ai-engineer-l-young-talent-program-uc",
        apply_urls=(f"https://{HOST}/en/job/ai-engineer-l-young-talent-program-uc",),
        tenant_key=HOST,
        source_id="source-other",
    )
    async with client:
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)


async def test_gzip_shaped_detail_round_trips(transport):
    """Seam: a gzip-encoded upstream body must parse without double-decode."""
    import gzip

    body = (FIX / "detail_ai-engineer-l-young-talent-program-uc.html").read_bytes()

    def handle(request):
        return httpx.Response(
            200,
            content=gzip.compress(body),
            headers={"Content-Encoding": "gzip", "Content-Type": "text/html"},
        )

    connector, tenant, client = transport(handle)
    posting = ExenzoPosting(
        external_id="ai-engineer-l-young-talent-program-uc",
        title="AI Engineer l Young Talent Program",
        source_url=f"https://{HOST}/en/job/ai-engineer-l-young-talent-program-uc",
        apply_urls=(f"https://{HOST}/en/job/ai-engineer-l-young-talent-program-uc",),
        tenant_key=HOST,
        source_id="source-" + HOST,
    )
    async with client:
        detail = await connector.fetch_detail(tenant, posting)
        assert detail.title == "AI Engineer l Young Talent Program"
