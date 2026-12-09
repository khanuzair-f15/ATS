"""Sanitized live-shape fixtures and MockTransport only. No board calls.

Shapes from discovery samples (jobsindevon.uk, verified 2026-12-07):
sitemap urlset with ``/jobs/{slug}-{8hex}`` locs + lastmod, detail
JobPosting JSON-LD in body, robots ``Allow: /``.
"""

import gzip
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
from jobindex.connectors.jobboardly import (
    JobBoardlyConnector,
    JobBoardlyPosting,
    NotThisEngineError,
    discover_board,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "jobboardly"
HOST = "www.jobsindevon.uk"
ROBOTS = b"User-agent: *\nAllow: /\n\nSitemap: https://www.jobsindevon.uk/sitemap.xml\n"
DETAILS = {
    "99b6ad14": "detail_ld.html",
    "12ab34cd": "detail_no_ld.html",
    "00ff11ee": "detail_remote.html",
}


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}/",
        f"https://{HOST}/jobs/general-manager-99b6ad14",
        "https://boards.example.co.uk/jobs/x-1234abcd/",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.entry_url.startswith("https://")


@pytest.mark.parametrize(
    "url",
    [
        "http://www.jobsindevon.uk/",
        "https://www.jobsindevon.uk/jobs/no-hex-suffix",
        "https://www.jobsindevon.uk/jobs/x-99B6AD14",
        "https://www.jobsindevon.uk:443/",
        "https://user@www.jobsindevon.uk/",
        "https://www.jobsindevon.uk/?x=1",
        "https://127.0.0.1/",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, host=HOST):
        tenant = discover_board(f"https://{host}/")
        context = ConnectorContext(
            ConnectorConfig(
                "jobboardly",
                tenant,
                "source-" + host,
                max_attempts=2,
                rate_limit_config=RateLimitConfig(
                    requests_per_second=1000, burst_allowance=50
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
        monkeypatch.setattr(context, "_client", client, raising=False)
        connector = JobBoardlyConnector(context)
        return connector, tenant, client

    return setup


def _handler(calls=None, sitemap=None, detail_override=None, robots=ROBOTS):
    def handle(request):
        url = str(request.url)
        if calls is not None:
            calls.append((request.method, url))
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=robots)
        if url.endswith("/sitemap.xml"):
            return httpx.Response(
                200, content=sitemap if sitemap is not None else (FIX / "sitemap.xml").read_bytes()
            )
        if url == f"https://{HOST}/":
            return httpx.Response(200, content=(FIX / "home.html").read_bytes())
        for job_id, fixture in DETAILS.items():
            if job_id in url:
                if detail_override is not None:
                    return detail_override
                return httpx.Response(200, content=(FIX / fixture).read_bytes())
        return httpx.Response(404)

    return handle


async def test_full_listing_with_ld_and_fallback(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 3
    assert [p.external_id for p in page.postings] == ["00ff11ee", "12ab34cd", "99b6ad14"]
    by_id = {p.external_id: p for p in page.postings}
    manager = by_id["99b6ad14"]
    assert manager.title == "General Manager"
    assert manager.company_raw == "Devon Hotels Ltd"
    assert manager.salary_raw == "38000-42000 GBP YEAR"
    assert manager.apply_urls == ("https://apply.example.com/jobs/42",)
    assert manager.updated_at_raw == "2026-12-05T10:00:00-06:00"
    assert manager.raw["json_ld"]["identifier"]["value"] == "EMP-42"
    remote = by_id["00ff11ee"]
    assert remote.remote_raw == "remote"
    assert remote.location_raw == "United Kingdom"
    assert remote.apply_urls == (remote.source_url,)
    fallback = by_id["12ab34cd"]
    assert fallback.title == "Chef de Partie"
    assert fallback.raw["detail_source"] == "html_fallback"
    assert isinstance(connector, Connector)
    assert connector.transport is TransportClass.HTML
    assert closure_eligible(connector.completeness)


async def test_cursor_pagination(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant, cursor="2")
        assert [p.external_id for p in page.postings] == ["99b6ad14"]
        assert page.is_last and page.total_expected == 3
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="9")


async def test_valid_empty_board_needs_fingerprint(transport):
    empty = b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://www.jobsindevon.uk/</loc></url></urlset>'
    connector, tenant, client = transport(_handler(sitemap=empty))
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected == 0


async def test_wrong_engine_is_not_empty_board(transport):
    empty = b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://www.jobsindevon.uk/</loc></url></urlset>'

    def handle(request):
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=ROBOTS)
        if url.endswith("/sitemap.xml"):
            return httpx.Response(200, content=empty)
        return httpx.Response(200, content=b"<html><body>plain site</body></html>")

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(NotThisEngineError):
            await connector.list_page(tenant)


async def test_sitemap_404_is_not_this_engine(transport):
    def handle(request):
        if str(request.url).endswith("/robots.txt"):
            return httpx.Response(200, content=ROBOTS)
        return httpx.Response(404)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(NotThisEngineError):
            await connector.list_page(tenant)


async def test_duplicate_sitemap_id_fails_closed(transport):
    dup = (FIX / "sitemap.xml").read_bytes().replace(
        b"chef-de-partie-12ab34cd", b"other-role-99b6ad14"
    )
    connector, tenant, client = transport(_handler(sitemap=dup))
    async with client:
        with pytest.raises(ConnectorParseError, match="Duplicate"):
            await connector.list_page(tenant)


async def test_detail_failure_fails_closed(transport):
    connector, tenant, client = transport(
        _handler(
            detail_override=httpx.Response(200, content=b"<html><body>no fields</body></html>")
        )
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_detail_identity_mismatch_fails_closed(transport):
    wrong = (FIX / "detail_ld.html").read_bytes().replace(b"99b6ad14", b"12ab34cd")
    connector, tenant, client = transport(
        _handler(detail_override=httpx.Response(200, content=wrong))
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="does not match"):
            await connector.list_page(tenant)


async def test_robots_disallow_fails_closed(transport):
    connector, tenant, client = transport(
        _handler(robots=b"User-agent: *\nDisallow: /jobs/\n")
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="robots-disallowed"):
            await connector.list_page(tenant)


async def test_gzip_detail_round_trips(transport):
    body = (FIX / "detail_ld.html").read_bytes()
    connector, tenant, client = transport(
        _handler(
            detail_override=httpx.Response(
                200, content=gzip.compress(body), headers={"Content-Encoding": "gzip"}
            )
        )
    )
    async with client:
        page = await connector.list_page(tenant, cursor="2")
    assert page.postings[0].title == "General Manager"


async def test_fetch_detail_identity(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant, cursor="2")
        posting = page.postings[0]
        detail = await connector.fetch_detail(tenant, posting)
        assert isinstance(detail, JobBoardlyPosting)
        assert detail.external_id == "99b6ad14"
        foreign = JobBoardlyPosting(
            external_id="99b6ad14",
            title="x",
            source_url=posting.source_url,
            apply_urls=(),
            tenant_key=HOST,
            source_id="other-source",
        )
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)


async def test_detail_404_skips_and_stays_incomplete(transport):
    def handle(request):
        url = str(request.url)
        if "99b6ad14" in url:
            return httpx.Response(404)
        return _handler()(request)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 3
    assert {p.external_id for p in page.postings} == {"00ff11ee", "12ab34cd"}
