"""Sanitized live-shape fixtures and MockTransport only. No board calls.

Shapes from discovery samples (employny.com, verified 2026-12-07):
sitemap index listing ``sitemap-jobs-1.xml``, job URLs
``/jobs/{numeric_id}-{slug}``, detail JobPosting JSON-LD, robots
``Disallow: /rss/`` + ``Crawl-delay: 1``.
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
from jobindex.connectors.jboard import (
    JBoardConnector,
    JBoardPosting,
    NotThisEngineError,
    discover_board,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "jboardio"
HOST = "www.employny.com"
ROBOTS = b"User-agent: *\nDisallow: /rss/\nCrawl-delay: 1\nSitemap: https://www.employny.com/sitemap.xml\n"


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}/",
        f"https://{HOST}/jobs/79435175-lpn",
        "https://board.example.com/jobs/123-x/",
    ],
)
def test_discovery(url):
    assert discover_board(url).entry_url.startswith("https://")


@pytest.mark.parametrize(
    "url",
    [
        "http://www.employny.com/",
        "https://www.employny.com/jobs/lpn",
        "https://www.employny.com/jobs/0-lpn",
        "https://www.employny.com:443/",
        "https://www.employny.com/rss/jobs",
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
                "jboardio",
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
        return JBoardConnector(context), tenant, client

    return setup


def _handler(calls=None, index=None, shards=None, detail=None):
    def handle(request):
        url = str(request.url)
        if calls is not None:
            calls.append(url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=ROBOTS)
        if url.endswith("/sitemap.xml"):
            return httpx.Response(
                200,
                content=index if index is not None else (FIX / "sitemap_index.xml").read_bytes(),
            )
        if "sitemap-jobs-" in url:
            number = int(url.rsplit("-", 1)[1].split(".")[0])
            if shards is not None:
                body = shards.get(number)
                return httpx.Response(200, content=body) if body else httpx.Response(404)
            if number == 1:
                return httpx.Response(200, content=(FIX / "sitemap_jobs_1.xml").read_bytes())
            return httpx.Response(404)
        if "/jobs/" in url:
            if detail is not None:
                return httpx.Response(200, content=detail)
            for job_id, title in [
                ("79435175", "Licensed Practical Nurse"),
                ("80321557", "Residential Aide"),
                ("97289449", "Housing Specialist"),
            ]:
                if job_id in url:
                    return httpx.Response(200, content=_detail_for(job_id, title))
            return httpx.Response(404)
        return httpx.Response(404)

    return handle


def _detail_for(job_id: str, title: str) -> bytes:
    body = (FIX / "detail_ld.html").read_bytes()
    return body.replace(b"79435175", job_id.encode()).replace(
        b"Licensed Practical Nurse", title.encode()
    )


async def test_full_listing_and_terminating_probe(transport):
    calls: list[str] = []

    def handle(request):
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=ROBOTS)
        if url.endswith("/sitemap.xml"):
            return httpx.Response(200, content=(FIX / "sitemap_index.xml").read_bytes())
        if "sitemap-jobs-1" in url:
            return httpx.Response(200, content=(FIX / "sitemap_jobs_1.xml").read_bytes())
        if "sitemap-jobs-" in url:
            calls.append(url)
            return httpx.Response(404)
        if "79435175" in url:
            return httpx.Response(200, content=(FIX / "detail_ld.html").read_bytes())
        if "80321557" in url:
            return httpx.Response(200, content=_detail_for("80321557", "Residential Aide"))
        if "97289449" in url:
            return httpx.Response(200, content=_detail_for("97289449", "Housing Specialist"))
        return httpx.Response(404)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 3
    assert [p.external_id for p in page.postings] == ["79435175", "80321557", "97289449"]
    first = page.postings[0]
    assert first.salary_raw == "62000 USD YEAR"
    assert first.apply_urls == (first.source_url,)  # internal apply stays on job URL
    assert calls == [f"https://{HOST}/sitemap-jobs-2.xml"]  # one terminating probe
    assert isinstance(connector, Connector)
    assert connector.transport is TransportClass.HTML
    assert closure_eligible(connector.completeness)


async def test_index_lag_probe_continues(transport):
    shard2 = (
        b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<url><loc>https://www.employny.com/jobs/555000111-extra-role</loc>"
        b"<lastmod>2026-12-06</lastmod></url></urlset>"
    )
    connector, tenant, client = transport(
        _handler(shards={1: (FIX / "sitemap_jobs_1.xml").read_bytes(), 2: shard2},
                 detail=_detail_for("555000111", "Extra Role"))
    )
    # detail identity differs per job; use per-id handler instead
    def handle(request):
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=ROBOTS)
        if url.endswith("/sitemap.xml"):
            return httpx.Response(200, content=(FIX / "sitemap_index.xml").read_bytes())
        if "sitemap-jobs-1" in url:
            return httpx.Response(200, content=(FIX / "sitemap_jobs_1.xml").read_bytes())
        if "sitemap-jobs-2" in url:
            return httpx.Response(200, content=shard2)
        if "sitemap-jobs-" in url:
            return httpx.Response(404)
        for job_id, title in [
            ("79435175", "Licensed Practical Nurse"),
            ("80321557", "Residential Aide"),
            ("97289449", "Housing Specialist"),
            ("555000111", "Extra Role"),
        ]:
            if job_id in url:
                return httpx.Response(200, content=_detail_for(job_id, title))
        return httpx.Response(404)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert page.total_expected == 4
    assert "555000111" in {p.external_id for p in page.postings}


async def test_valid_empty_board(transport):
    empty_shard = b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
    connector, tenant, client = transport(_handler(shards={1: empty_shard}))
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected == 0


async def test_index_without_jobs_sitemap_is_not_this_engine(transport):
    index = b'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://www.employny.com/sitemap-general.xml</loc></sitemap></sitemapindex>'
    connector, tenant, client = transport(_handler(index=index))
    async with client:
        with pytest.raises(NotThisEngineError):
            await connector.list_page(tenant)


async def test_listed_shard_404_fails_closed(transport):
    connector, tenant, client = transport(_handler(shards={}))
    async with client:
        with pytest.raises(ConnectorParseError, match="could not be fetched"):
            await connector.list_page(tenant)


async def test_detail_without_ld_fails_closed(transport):
    connector, tenant, client = transport(
        _handler(detail=b"<html><body><h1>No LD</h1></body></html>")
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="no JobPosting"):
            await connector.list_page(tenant)


async def test_gzip_detail_round_trips(transport):
    body = (FIX / "detail_ld.html").read_bytes()
    connector, tenant, client = transport(_handler(detail=body))
    # wrap detail in gzip via custom handler
    def handle(request):
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=ROBOTS)
        if url.endswith("/sitemap.xml"):
            return httpx.Response(200, content=(FIX / "sitemap_index.xml").read_bytes())
        if "sitemap-jobs-1" in url:
            return httpx.Response(200, content=(FIX / "sitemap_jobs_1.xml").read_bytes())
        if "sitemap-jobs-" in url:
            return httpx.Response(404)
        for job_id, title in [
            ("79435175", "Licensed Practical Nurse"),
            ("80321557", "Residential Aide"),
            ("97289449", "Housing Specialist"),
        ]:
            if job_id in url:
                return httpx.Response(
                    200,
                    content=gzip.compress(_detail_for(job_id, title)),
                    headers={"Content-Encoding": "gzip"},
                )
        return httpx.Response(404)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant, cursor="0")
    assert page.postings[0].external_id == "79435175"


async def test_fetch_detail_identity(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
        posting = page.postings[0]
        detail = await connector.fetch_detail(tenant, posting)
        assert isinstance(detail, JBoardPosting)
        foreign = JBoardPosting(
            external_id=posting.external_id,
            title="x",
            source_url=posting.source_url,
            apply_urls=(),
            tenant_key=HOST,
            source_id="other-source",
        )
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)
