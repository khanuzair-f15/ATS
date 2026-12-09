"""Sanitized live-shape fixtures and MockTransport only. No board calls.

Shapes from discovery samples (nursingtimesjobs.com, verified
2026-12-07): sitemap urlset with ``/job/{slug}`` locs, ``/jobs``
pager listing with Drupal assets, detail JobPosting JSON-LD,
robots ``Crawl-delay: 10``.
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
from jobindex.connectors.jobiqo import (
    JobiqoConnector,
    JobiqoPosting,
    NotThisEngineError,
    discover_board,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "jobiqo"
HOST = "www.nursingtimesjobs.com"
ROBOTS = b"User-agent: *\nCrawl-delay: 10\nDisallow: /admin/\n"
SLUGS = ["staff-nurse-london", "midwife-leeds", "theatre-nurse-york"]


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}/",
        f"https://{HOST}/jobs",
        f"https://{HOST}/job/staff-nurse-london",
    ],
)
def test_discovery(url):
    assert discover_board(url).entry_url.startswith("https://")


@pytest.mark.parametrize(
    "url",
    [
        "http://www.nursingtimesjobs.com/",
        "https://www.nursingtimesjobs.com/job/",
        "https://www.nursingtimesjobs.com/jobs?page=1",
        "https://www.nursingtimesjobs.com:443/",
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
                "jobiqo",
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
        return JobiqoConnector(context), tenant, client

    return setup


def _detail_for(slug: str, title: str) -> bytes:
    return (FIX / "detail_ld.html").read_bytes().replace(
        b"staff-nurse-london", slug.encode()
    ).replace(b"Staff Nurse", title.encode())


def _handler(calls=None, sitemap=None, pages=None, detail=None, robots=ROBOTS):
    def handle(request):
        url = str(request.url)
        if calls is not None:
            calls.append(url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=robots)
        if url.endswith("/sitemap.xml"):
            return httpx.Response(
                200, content=sitemap if sitemap is not None else (FIX / "sitemap.xml").read_bytes()
            )
        if url == f"https://{HOST}/jobs":
            body = (pages or {}).get(0, (FIX / "listing_page1.html").read_bytes())
            return httpx.Response(200, content=body)
        if url == f"https://{HOST}/jobs?page=1":
            body = (pages or {}).get(1, (FIX / "listing_page2.html").read_bytes())
            return httpx.Response(200, content=body)
        for slug in SLUGS:
            if slug in url:
                return httpx.Response(
                    200, content=detail if detail is not None else _detail_for(slug, slug.title())
                )
        return httpx.Response(404)

    return handle


async def test_dual_oracle_full_listing(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 3  # sets agree exactly
    assert {p.external_id for p in page.postings} == set(SLUGS)
    nurse = next(p for p in page.postings if p.external_id == "staff-nurse-london")
    assert nurse.employment_type_raw is None  # OTHER -> null, raw kept
    assert nurse.raw["json_ld"]["employmentType"] == "OTHER"
    assert nurse.apply_urls == ("https://apply.example.org/nurse",)
    assert nurse.updated_at_raw == "2026-12-05T10:00:00Z"
    assert isinstance(connector, Connector)
    assert connector.transport is TransportClass.HTML
    assert closure_eligible(connector.completeness)


async def test_disagreement_encodes_incomplete(transport):
    # Pager misses theatre-nurse-york: union 3, symdiff 1 -> total 4.
    page2 = b"<html><body>Powered by JOBIQO</body></html>"
    connector, tenant, client = transport(_handler(pages={1: page2}))
    async with client:
        page = await connector.list_page(tenant)
    assert len(page.postings) == 3
    assert page.total_expected == 4  # discovered != total: closes nothing


async def test_valid_empty_board_with_fingerprint(transport):
    empty_map = b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://www.nursingtimesjobs.com/</loc></url></urlset>'
    empty_page = b"<html><body>Powered by JOBIQO</body></html>"
    connector, tenant, client = transport(_handler(sitemap=empty_map, pages={0: empty_page}))
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected == 0


async def test_wrong_engine_is_not_empty_board(transport):
    empty_map = b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://www.nursingtimesjobs.com/</loc></url></urlset>'
    plain = b"<html><body>plain drupal site</body></html>"
    connector, tenant, client = transport(_handler(sitemap=empty_map, pages={0: plain}))
    async with client:
        with pytest.raises(NotThisEngineError):
            await connector.list_page(tenant)


async def test_pager_loop_guard(transport):
    loop_page = (FIX / "listing_page1.html").read_bytes()
    connector, tenant, client = transport(_handler(pages={0: loop_page, 1: loop_page}))
    async with client:
        page = await connector.list_page(tenant)
    # repeated page set terminates; pager={2 slugs}, sitemap={3} -> incomplete
    assert page.total_expected == 4


async def test_detail_without_ld_fails_closed(transport):
    connector, tenant, client = transport(
        _handler(detail=b"<html><body><h1>No LD</h1></body></html>")
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="no JobPosting"):
            await connector.list_page(tenant)


async def test_robots_disallow_fails_closed(transport):
    connector, tenant, client = transport(
        _handler(robots=b"User-agent: *\nDisallow: /job/\n")
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="robots-disallowed"):
            await connector.list_page(tenant)


async def test_gzip_detail_round_trips(transport):
    body = _detail_for("staff-nurse-london", "Staff Nurse")
    connector, tenant, client = transport(_handler())
    def handle(request):
        url = str(request.url)
        if "/job/staff-nurse-london" in url:
            return httpx.Response(
                200, content=gzip.compress(body), headers={"Content-Encoding": "gzip"}
            )
        return _handler()(request)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert any(p.title == "Staff Nurse" for p in page.postings)


async def test_fetch_detail_identity(transport):
    connector, tenant, client = transport(_handler())
    async with client:
        page = await connector.list_page(tenant)
        posting = page.postings[0]
        detail = await connector.fetch_detail(tenant, posting)
        assert isinstance(detail, JobiqoPosting)
        foreign = JobiqoPosting(
            external_id=posting.external_id,
            title="x",
            source_url=posting.source_url,
            apply_urls=(),
            tenant_key=HOST,
            source_id="other-source",
        )
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)
