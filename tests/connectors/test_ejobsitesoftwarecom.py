"""Sanitized live-capture derivatives and MockTransport only. No public board calls."""

import json
from pathlib import Path
from urllib.parse import parse_qs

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
from jobindex.connectors.ejobsite import EJobSiteConnector, EJobSitePosting, discover_board
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "ejobsitesoftwarecom"
DEMO = "https://ejobsitesoftware.com/jobboard_demo/app/"


@pytest.mark.parametrize(
    "url,entry",
    [
        ("https://ejobsitesoftware.com/jobboard_demo/app/", DEMO),
        ("https://ejobsitesoftware.com/jobboard_demo/app/search/", DEMO),
        ("https://ejobsitesoftware.com/jobboard_demo/mobile/8138/PHP-developer.html", DEMO),
        ("https://jobs.example.com/", "https://jobs.example.com/app/"),
        ("https://jobs.example.com/app", "https://jobs.example.com/app/"),
        ("https://jobs.example.com/mobile/42/Some-Job.html", "https://jobs.example.com/app/"),
    ],
)
def test_discovery(url, entry):
    tenant = discover_board(url)
    assert tenant.entry_url == entry


@pytest.mark.parametrize(
    "url",
    [
        "http://jobs.example.com/app/",
        "https://user@jobs.example.com/app/",
        "https://jobs.example.com:443/app/",
        "https://172.16.0.9/app/",
        "https://jobs.example.com/app/search/?act=search",
        "https://jobs.example.com/app/apply_job/",
        "https://jobs.example.com/jobboard_demo/app/extra/",
        "https://jobs.example.com/a/b/app/",
        "https://jobs.example.com/mobile/8138/",
        "https://jobs.example.com/mobile/8138/job.php",
        "https://jobs.example.com\\app\\",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, entry=DEMO):
        tenant = discover_board(entry)
        context = ConnectorContext(
            ConnectorConfig(
                "ejobsitesoftwarecom",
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
            headers={"User-Agent": "JobIndex-Research/1.0"},
        )
        monkeypatch.setattr(context, "_client", client)
        return EJobSiteConnector(context), tenant, client

    return setup


def _search(calls, pages):
    """pages: start_index -> fixture filename (or (status, filename))."""

    def handle(request):
        assert request.method == "POST"
        assert str(request.url).endswith("/app/search/")
        form = parse_qs(request.content.decode())
        assert form.get("act") == ["search"]
        start_index = int(form["start_index"][0])
        calls.append(start_index)
        entry = pages[start_index]
        status, name = entry if isinstance(entry, tuple) else (200, entry)
        return httpx.Response(status, content=(FIX / name).read_bytes())

    return handle


async def test_mapping_and_terminating_probe(transport):
    calls = []
    connector, tenant, client = transport(
        _search(calls, {0: "search_all.xml", 3: "search_probe_empty.xml"})
    )
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.BOARD_API
        assert closure_eligible(connector.completeness)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 3 and page.http_status == 200
        first, second, third = page.postings
        assert isinstance(first, EJobSitePosting)
        assert (first.platform_key, first.tenant_key, first.source_id) == (
            "ejobsitesoftwarecom",
            "ejobsitesoftware.com",
            "source-ejobsitesoftware.com",
        )
        assert first.external_id == "8138"
        assert first.title == "PHP developer"
        assert first.company_raw == "IT/Software"
        assert first.location_raw == "New York, United States"  # duplicate place collapsed
        assert first.salary_raw == "4000"  # verbatim text only; no currency/period evidence
        assert first.posted_at_raw == "Tue, 30 Nov 1999 00:00:00 +0000"
        assert first.updated_at_raw is None
        assert first.employment_type_raw is None and first.remote_raw is None
        assert first.source_url == (
            "https://ejobsitesoftware.com/jobboard_demo/mobile/8138/PHP-developer.html"
        )
        assert first.apply_urls == (first.source_url,)
        # The tokenized apply_url is never persisted.
        assert "apply_now" not in json.dumps(first.raw)
        assert "query_string" not in json.dumps(first.raw)
        assert second.salary_raw is None and second.location_raw == "United States"
        assert third.salary_raw == "20000"
        assert await connector.fetch_detail(tenant, first) is first
    assert calls == [0, 3]  # page, then the terminating probe at start=end


async def test_pagination_collects_total(transport):
    calls = []
    connector, tenant, client = transport(
        _search(calls, {0: "search_page1.xml", 2: "search_page2.xml", 3: "search_probe_empty.xml"})
    )
    async with client:
        page = await connector.list_page(tenant)
        assert [p.external_id for p in page.postings] == ["8138", "8139", "8142"]
        assert page.total_expected == 3
    assert calls == [0, 2, 3]


async def test_empty_board_is_valid_complete_listing(transport):
    connector, tenant, client = transport(_search([], {0: "search_empty.xml"}))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_windowed_empty_probe_variant_still_terminates(transport):
    # Second case (D8-E1): an empty window that does carry <start>/<end>
    # (synthetic variant) still satisfies the terminating probe.
    calls = []
    connector, tenant, client = transport(
        _search(calls, {0: "search_all.xml", 3: "search_probe_empty_windowed.xml"})
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 3 and len(page.postings) == 3
    assert calls == [0, 3]


async def test_live_shape_empty_window_before_total_is_premature(transport):
    # Live empty-window shape (absent start/end) with total > collected
    # stays a premature-empty error, never a silent completion.
    body = (
        b'<?xml version="1.0" encoding="iso-8859-1"?>\n<jobs>\n'
        b"<status>success</status>\n<total>5</total>\n</jobs>\n"
    )

    def handle(request):
        form = parse_qs(request.content.decode())
        if int(form["start_index"][0]) == 0:
            return httpx.Response(200, content=(FIX / "search_short.xml").read_bytes())
        return httpx.Response(200, content=body)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="empty page"):
            await connector.list_page(tenant)


@pytest.mark.parametrize(
    "body",
    [
        # Absent start/end does not waive the required <total>.
        b"<jobs><status>success</status></jobs>",
        # Jobs present but window elements absent: still drift.
        (
            b"<jobs><status>success</status><total>1</total>"
            b"<job><jobID>8138</jobID><title>X</title>"
            b"<url>https://ejobsitesoftware.com/jobboard_demo/mobile/8138/X.html</url>"
            b"</job></jobs>"
        ),
        # Partial window (start present, end absent) is drift, not empty.
        b"<jobs><status>success</status><total>0</total><start>0</start></jobs>",
    ],
)
async def test_empty_window_shape_violations_raise_parse_error(transport, body):
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=body))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_short_collection_is_incomplete(transport):
    connector, tenant, client = transport(
        _search([], {0: "search_short.xml", 2: "search_probe_short.xml"})
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="empty page"):
            await connector.list_page(tenant)


async def test_total_change_mid_pagination_is_incomplete(transport):
    def handle(request):
        form = parse_qs(request.content.decode())
        start_index = int(form["start_index"][0])
        name = "search_page1.xml" if start_index == 0 else "search_short.xml"
        return httpx.Response(200, content=(FIX / name).read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="total changed"):
            await connector.list_page(tenant)


async def test_non_xml_200_is_variance_probe_failure(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "not_ejobsite.html").read_bytes())
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_search_404_means_wrong_board_base(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(404))
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "not_found"


async def test_read_only_post_retries_transient_failure(transport):
    calls = []

    def handle(request):
        form = parse_qs(request.content.decode())
        start_index = int(form["start_index"][0])
        calls.append(start_index)
        if len(calls) == 1:
            return httpx.Response(500, headers={"Retry-After": "0"})
        name = "search_all.xml" if start_index == 0 else "search_probe_empty.xml"
        return httpx.Response(200, content=(FIX / name).read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        assert page.total_expected == 3
    assert calls == [0, 0, 3]  # verified read-only POST retried once


async def test_tenant_isolation_and_cursor(transport):
    connector, tenant, client = transport(
        _search([], {0: "search_all.xml", 3: "search_probe_empty.xml"})
    )
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), "https://jobs.example.com/app/"
    )
    async with client, other_client:
        [post, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="3")


def _mutated_xml(mutate):
    text = (FIX / "search_all.xml").read_text()
    return mutate(text)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda t: t.replace("<status>success</status>", "<status>error</status>"),
        lambda t: t.replace("<total>3</total>", "<total>three</total>"),
        lambda t: t.replace("<total>3</total>", ""),
        lambda t: t.replace("<jobID>8138</jobID>", "<jobID>abc</jobID>"),
        lambda t: t.replace("<title>PHP developer</title>", "<title></title>"),
        lambda t: t.replace(
            "https://ejobsitesoftware.com/jobboard_demo/mobile/8138/PHP-developer.html",
            "https://evil.test/mobile/8138/PHP-developer.html",
        ),
        lambda t: t.replace(
            "https://ejobsitesoftware.com/jobboard_demo/mobile/8138/PHP-developer.html",
            "http://ejobsitesoftware.com/jobboard_demo/mobile/8138/PHP-developer.html",
        ),
        lambda t: t.replace("<end>3</end>", "<end>2</end>"),  # window/collect mismatch
    ],
)
async def test_contract_violations_raise_parse_error(transport, mutate):
    body = _mutated_xml(mutate)

    def handle(request):
        form = parse_qs(request.content.decode())
        if int(form["start_index"][0]) == 0:
            return httpx.Response(200, content=body.encode())
        return httpx.Response(200, content=(FIX / "search_probe_empty.xml").read_bytes())

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [(403, 1, "blocked"), (429, 2, "rate_limited"), (500, 2, "transient")],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.path)
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["/jobboard_demo/app/search/"] * attempts
