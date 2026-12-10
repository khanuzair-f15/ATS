"""Sitemap engine unit tests (W2-R3): parse, accounting, proof, paging."""

from __future__ import annotations

import gzip

import httpx
import pytest

from jobindex.connectors.base import Tenant
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.sitemap_engine import (
    Enumeration,
    SitemapEntry,
    SitemapWalk,
    decode_page_cursor,
    encode_page_cursor,
    extract_jobposting,
    fetch_sitemap_document,
    ld_salary_raw,
    page_slice,
    parse_rss_items,
    parse_sitemap_document,
    require_stable_set,
    slug_title,
    validate_host_url,
)

URLSET = (
    b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    b"<url><loc>https://board.example.com/job/1-a</loc><lastmod>2026-12-01</lastmod></url>"
    b"<url><loc>https://board.example.com/job/2-b</loc></url></urlset>"
)
INDEX = (
    b'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    b"<sitemap><loc>https://board.example.com/sitemap-jobs.xml</loc></sitemap></sitemapindex>"
)


def test_entry_bounds_fail_closed(monkeypatch):
    """ERR-D-2026-064: MAX_ENTRIES bounds parse and walk, fail-closed."""
    import jobindex.connectors.sitemap_engine as engine

    monkeypatch.setattr(engine, "MAX_ENTRIES", 2)
    with pytest.raises(ConnectorParseError, match="entry bound"):
        parse_sitemap_document(URLSET.replace(b"</urlset>", b"<url><loc>https://board.example.com/job/3-c</loc></url></urlset>"))
    walk = SitemapWalk()
    assert walk.observe("1", SitemapEntry(url="https://board.example.com/job/1-a", lastmod=None))
    assert walk.observe("2", SitemapEntry(url="https://board.example.com/job/2-b", lastmod=None))
    with pytest.raises(ConnectorParseError, match="exceeds bound"):
        walk.observe("3", SitemapEntry(url="https://board.example.com/job/3-c", lastmod=None))


def test_parse_urlset_and_index():
    kind, entries = parse_sitemap_document(URLSET)
    assert kind == "urlset" and len(entries) == 2
    assert entries[0].lastmod == "2026-12-01" and entries[1].lastmod is None
    kind, entries = parse_sitemap_document(INDEX)
    assert kind == "sitemapindex" and entries[0].url.endswith("sitemap-jobs.xml")


def test_parse_rejects_non_sitemap_and_truncated():
    with pytest.raises(ConnectorParseError):
        parse_sitemap_document(b"<html><body>x</body></html>")
    with pytest.raises(ConnectorParseError):
        parse_sitemap_document(URLSET[:80])


def test_walk_accounting_and_conflicting_duplicate():
    walk = SitemapWalk()
    entry = SitemapEntry(url="https://board.example.com/job/1-a")
    assert walk.observe("1", entry)
    assert not walk.observe("1", entry)  # exact duplicate accounted
    walk.reject()
    assert walk.reconcile() == 1
    with pytest.raises(ConnectorParseError):
        walk.observe("1", SitemapEntry(url="https://board.example.com/job/1-other"))


def test_stable_set_proof():
    require_stable_set({"1", "2"}, {"2", "1"}, platform="X")
    with pytest.raises(ConnectorParseError):
        require_stable_set({"1"}, {"1", "2"}, platform="X")


def _enumeration(n: int) -> Enumeration:
    walk = SitemapWalk()
    for i in range(n):
        walk.observe(str(i), SitemapEntry(url=f"https://board.example.com/job/{i}-x"))
    walk.reconcile()
    return Enumeration(entries=walk.sorted_entries, walk=walk, http_status=200)


def test_page_slice_and_cursor_generation_pin():
    enumeration = _enumeration(450)
    page, cursor, is_last = page_slice(enumeration, None)
    assert len(page) == 200 and not is_last and cursor is not None
    page2, cursor2, is_last2 = page_slice(enumeration, cursor)
    assert len(page2) == 200 and not is_last2
    page3, cursor3, is_last3 = page_slice(enumeration, cursor2)
    assert len(page3) == 50 and is_last3 and cursor3 is None
    foreign = encode_page_cursor(0, "0" * 64)
    with pytest.raises(ConnectorParseError):
        page_slice(enumeration, foreign)
    with pytest.raises(ValueError):
        decode_page_cursor("not-json")


def test_validate_host_url():
    assert validate_host_url("https://board.example.com/job/1-a", "board.example.com", what="loc")
    for bad in (
        "http://board.example.com/job/1-a",
        "https://evil.example.com/job/1-a",
        "https://board.example.com@evil.example.com/job/1-a",
        "https://board.example.com/job/1-a#frag",
        "https://board.example.com:8443/job/1-a",
        None,
    ):
        with pytest.raises(ConnectorParseError):
            validate_host_url(bad, "board.example.com", what="loc")


def test_slug_title():
    assert slug_title("floating-community-manager") == "floating community manager"
    assert slug_title("") == ""


def test_rss_parse_and_salary_honesty():
    generator, items = parse_rss_items(
        b'<?xml version="1.0"?><rss version="2.0"><channel><generator>Smart Job Board</generator>'
        b"<item><title>T</title><link>https://board.example.com/job/1-a/</link></item></channel></rss>"
    )
    assert generator == "Smart Job Board" and len(items) == 1
    salary = {"currency": "USD", "value": {"minValue": 10, "maxValue": 20, "unitText": "YEAR"}}
    assert ld_salary_raw(salary) == "USD 10 - 20 year"
    assert ld_salary_raw({"value": 10}) is None  # no currency evidence
    assert ld_salary_raw(None) is None


def test_extract_jobposting_graph_and_missing():
    html = (
        b'<html><head><script type="application/ld+json">'
        b'{"@graph":[{"@type":"WebPage"},{"@type":"JobPosting","title":"T"}]}'
        b"</script></head><body></body></html>"
    )
    ld, _ = extract_jobposting(html)
    assert ld["title"] == "T"
    with pytest.raises(ConnectorParseError):
        extract_jobposting(b"<html><body>no ld</body></html>")


async def _public_ips() -> list[str]:
    return ["93.184.216.34"]


@pytest.fixture
def context(monkeypatch):
    tenant = Tenant("board.example.com", "https://board.example.com")
    ctx = ConnectorContext(
        ConnectorConfig(
            "niceboard",
            tenant,
            "source-test",
            max_attempts=2,
            rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=20),
            retry_base_wait=0,
            retry_max_wait=1,
            retry_jitter=0,
        )
    )
    monkeypatch.setattr(
        "jobindex.connectors.context.resolve_public_ips",
        lambda host_, port: _public_ips(),
    )
    return ctx


async def test_fetch_sitemap_gzip_seam(context, monkeypatch):
    """W2-M2: live-gzip-shaped response round-trips the production path."""

    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=gzip.compress(URLSET),
            headers={"content-encoding": "gzip", "content-type": "application/xml"},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle), follow_redirects=False)
    monkeypatch.setattr(context, "_client", client)
    async with client:
        kind, entries, status = await fetch_sitemap_document(
            context, "https://board.example.com/sitemap.xml", operation="test.sitemap"
        )
    assert kind == "urlset" and len(entries) == 2 and status == 200
