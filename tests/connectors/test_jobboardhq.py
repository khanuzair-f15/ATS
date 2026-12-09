"""Sanitized live-shape derivatives and MockTransport only. No public board calls."""

from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Completeness, Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.jobboardhq import (
    JobBoardHqConnector,
    JobBoardHqPosting,
    discover_board,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "jobboardhq"
HOST = "vandenberg.jobboardhq.com"


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}",
        f"https://{HOST}/",
        f"https://{HOST}/search",
        f"https://{HOST}/job/g7kn7q/traffic-management-specialist/los-angeles/ca",
        "https://jobs.example.org/search",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.entry_url == f"https://{tenant.tenant_key}/search"


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/search",
        f"https://user@{HOST}/search",
        f"https://{HOST}:443/search",
        "https://192.168.0.1/search",
        f"https://{HOST}/search?page=2",
        f"https://{HOST}/job/abc/title/city/ca",
        f"https://{HOST}/job/g7kn7q/title/city/california",
        f"https://{HOST}/about",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, host=HOST):
        tenant = discover_board(f"https://{host}/search")
        context = ConnectorContext(
            ConnectorConfig(
                "jobboardhq",
                tenant,
                "source-" + host,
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
        return JobBoardHqConnector(context), tenant, client

    return setup


def _board(calls, *, shell_page=False, empty=False):
    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"  # postback POST surface stays gated (WS-F)
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        path = request.url.path
        if path == "/search":
            if shell_page:
                return httpx.Response(200, content=(FIX / "shell.html").read_bytes())
            name = "search_empty.html" if empty else "search.html"
            return httpx.Response(200, content=(FIX / name).read_bytes())
        if path.startswith("/employerjoblist/"):
            return httpx.Response(200, content=(FIX / "employer_list.html").read_bytes())
        if path.startswith("/job/"):
            code = path.split("/")[2]
            fixture = FIX / f"detail_{code}.html"
            if fixture.exists():
                return httpx.Response(200, content=fixture.read_bytes())
            return httpx.Response(404)
        return httpx.Response(404)

    return handle


async def test_never_closure_eligible(transport):
    """JobBoardHQ must never authorize closures (D5 §3.9, binding)."""
    connector, _tenant, _client = transport(_board([]))
    assert connector.completeness is Completeness.WINDOWED
    assert not closure_eligible(connector.completeness)


async def test_extraction_only_listing(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.HTML
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        # Even a full-looking search page never claims a total.
        assert page.total_expected is None
        assert [p.external_id for p in page.postings] == ["3rqbmd", "g7kn7q", "nb36be"]
        titles = {p.external_id: p.title for p in page.postings}
        assert titles["g7kn7q"] == "Traffic Management Specialist"
        assert titles["nb36be"] == "Medical Support Assistant (Advanced)"  # employer breadth
    assert any("/employerjoblist/" in c for c in calls)


async def test_legit_empty_board(transport):
    calls = []
    connector, tenant, client = transport(_board(calls, empty=True))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last
        assert page.total_expected is None


async def test_wrong_host_shell_is_not_empty(transport):
    calls = []
    connector, tenant, client = transport(_board(calls, shell_page=True))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_detail_mapping_salary_and_external_apply(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    async with client:
        page = await connector.list_page(tenant)
        posting = next(p for p in page.postings if p.external_id == "g7kn7q")
        assert isinstance(posting, JobBoardHqPosting)
        detail = await connector.fetch_detail(tenant, posting)
        assert detail.title == "Traffic Management Specialist"
        assert detail.salary_raw == "USD 74678.00-97087.00 ANNUAL"
        assert detail.posted_at_raw == "2026-12-05T03:43:17.8700000"
        assert "not a remote work position" in detail.description_html
        assert detail.remote_raw is None  # text-only mentions never map
        assert detail.apply_urls == ("https://www.usajobs.gov/job/12345678",)


async def test_detail_rejects_foreign_posting(transport):
    calls = []
    connector, tenant, client = transport(_board(calls))
    foreign = JobBoardHqPosting(
        external_id="g7kn7q",
        title="X",
        source_url=f"https://{HOST}/job/g7kn7q/traffic-management-specialist/los-angeles/ca",
        apply_urls=(f"https://{HOST}/job/g7kn7q/traffic-management-specialist/los-angeles/ca",),
        tenant_key=HOST,
        source_id="source-other",
    )
    async with client:
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)


async def test_gzip_shaped_detail_round_trips(transport):
    import gzip

    body = (FIX / "detail_g7kn7q.html").read_bytes()

    def handle(request):
        return httpx.Response(
            200,
            content=gzip.compress(body),
            headers={"Content-Encoding": "gzip", "Content-Type": "text/html"},
        )

    connector, tenant, client = transport(handle)
    url = f"https://{HOST}/job/g7kn7q/traffic-management-specialist/los-angeles/ca"
    posting = JobBoardHqPosting(
        external_id="g7kn7q",
        title="Traffic Management Specialist",
        source_url=url,
        apply_urls=(url,),
        tenant_key=HOST,
        source_id="source-" + HOST,
    )
    async with client:
        detail = await connector.fetch_detail(tenant, posting)
        assert detail.title == "Traffic Management Specialist"
