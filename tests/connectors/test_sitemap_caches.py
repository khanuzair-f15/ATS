"""ERR-D-2026-144 enumeration cache + ERR-D-2026-044 sitemap sharing.

Synthetic MockTransport boards only; no live calls. Cache claims
pinned here: one enumeration generation per run (pages never
re-walk, never compose across generations, terminal stable-set
proof still fetches fresh), and one platform-sitemap fetch per
process per TTL window (one admission charge per actual request,
failures never cached).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.dover import DoverConnector
from jobindex.connectors.dover import discover_board as dover_discover
from jobindex.connectors.jobiqo import JobiqoConnector
from jobindex.connectors.jobiqo import discover_board as jobiqo_discover
from jobindex.connectors.niceboard import NiceboardConnector
from jobindex.connectors.niceboard import discover_board as nb_discover
from jobindex.connectors.sitemap_engine import (
    EnumerationCache,
    SharedDocumentCache,
    decode_page_cursor,
)

FIX = Path(__file__).parents[1] / "fixtures"
JHOST = "www.nursingtimesjobs.com"


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _context(platform: str, tenant, source: str, handler, monkeypatch) -> ConnectorContext:
    context = ConnectorContext(
        ConnectorConfig(
            platform,
            tenant,
            source,
            max_attempts=1,
            rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=100),
            retry_base_wait=0,
            retry_max_wait=0.01,
            retry_jitter=0,
        )
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)
    monkeypatch.setattr(context, "_client", client, raising=False)
    return context


async def _public_ips() -> list[str]:
    return ["93.184.216.34"]


@pytest.fixture(autouse=True)
def _dns(monkeypatch):
    monkeypatch.setattr(
        "jobindex.connectors.context.resolve_public_ips",
        lambda host_, port: _public_ips(),
    )


# --- EnumerationCache unit behaviour -----------------------------------


def test_enumeration_cache_hit_miss_ttl_hash_key() -> None:
    clock = _Clock()
    cache: EnumerationCache[str] = EnumerationCache(ttl_s=60.0, clock=clock)
    assert cache.get("h") is None
    cache.put("h", "a" * 64, "gen-1")
    assert cache.get("h") == "gen-1"
    assert cache.get("h", "a" * 64) == "gen-1"
    assert cache.get("h", "b" * 64) is None  # generation mismatch is a miss
    assert cache.get("other") is None  # key mismatch is a miss
    clock.now += 61.0
    assert cache.get("h") is None  # TTL expiry
    cache.put("h", "a" * 64, "gen-1")
    cache.invalidate()
    assert cache.get("h") is None


# --- Jobiqo: one enumeration per run (ERR-144) --------------------------

_SLUGS = [f"role-{i:02d}" for i in range(45)]


def _jobiqo_sitemap(slugs: list[str]) -> bytes:
    urls = "".join(
        f"<url><loc>https://{JHOST}/job/{s}</loc><lastmod>2026-12-01</lastmod></url>" for s in slugs
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    ).encode()


def _jobiqo_page(slugs: list[str], next_page: int | None) -> bytes:
    links = "".join(f'<a href="/job/{s}">{s}</a>' for s in slugs)
    nxt = (
        '<ul class="pager"><li class="pager-next">'
        f'<a href="/jobs?page={next_page}">next</a></li></ul>'
        if next_page is not None
        else ""
    )
    return (
        f'<html><head><link href="/sites/all/x.css"></head><body>{links}{nxt}'
        "<footer>Powered by JOBIQO</footer></body></html>"
    ).encode()


def _jobiqo_handler(calls: list[str], state: dict) -> object:
    pages = [_SLUGS[i : i + 20] for i in range(0, len(_SLUGS), 20)]
    detail = (FIX / "jobiqo" / "detail_ld.html").read_bytes()

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=b"User-agent: *\nCrawl-delay: 10\n")
        if url.endswith("/sitemap.xml"):
            return httpx.Response(200, content=_jobiqo_sitemap(state["slugs"]))
        if url == f"https://{JHOST}/jobs":
            return httpx.Response(200, content=_jobiqo_page(pages[0], 1))
        if url == f"https://{JHOST}/jobs?page=1":
            return httpx.Response(200, content=_jobiqo_page(pages[1], 2))
        if url == f"https://{JHOST}/jobs?page=2":
            return httpx.Response(200, content=_jobiqo_page(pages[2], None))
        if "/job/" in url:
            slug = url.rsplit("/", 1)[-1]
            return httpx.Response(
                200,
                content=detail.replace(b"staff-nurse-london", slug.encode()).replace(
                    b"Staff Nurse", slug.encode()
                ),
            )
        return httpx.Response(404)

    return handle


@pytest.mark.asyncio
async def test_jobiqo_enumerates_once_per_run(monkeypatch) -> None:
    calls: list[str] = []
    state = {"slugs": list(_SLUGS)}
    tenant = jobiqo_discover(f"https://{JHOST}/")
    context = _context("jobiqo", tenant, "source-j", _jobiqo_handler(calls, state), monkeypatch)
    connector = JobiqoConnector(context)

    seen: list[str] = []
    cursor: str | None = None
    totals = set()
    while True:
        page = await connector.list_page(tenant, cursor)
        seen.extend(p.external_id for p in page.postings)
        totals.add(page.total_expected)
        if page.is_last:
            break
        cursor = page.next_cursor
        assert cursor is not None
        offset, set_hash = decode_page_cursor(cursor)  # hash-pinned cursor
        assert offset == len(seen)
        assert len(set_hash) == 64
    assert seen == sorted(_SLUGS)
    assert totals == {45}
    # One sitemap fetch + one 3-page pager walk for the whole run.
    assert sum(1 for u in calls if u.endswith("/sitemap.xml")) == 1
    assert sum(1 for u in calls if u == f"https://{JHOST}/jobs") == 1
    assert sum(1 for u in calls if "?page=" in u) == 2
    assert sum(1 for u in calls if "/job/" in u) == 45  # details unchanged


@pytest.mark.asyncio
async def test_jobiqo_new_run_reenumerates_and_legacy_cursor(monkeypatch) -> None:
    calls: list[str] = []
    state = {"slugs": list(_SLUGS)}
    tenant = jobiqo_discover(f"https://{JHOST}/")
    context = _context("jobiqo", tenant, "source-j", _jobiqo_handler(calls, state), monkeypatch)
    connector = JobiqoConnector(context)

    first = await connector.list_page(tenant)
    assert first.next_cursor is not None
    # Legacy bare-offset cursor slices the cached generation.
    legacy = await connector.list_page(tenant, "20")
    assert [p.external_id for p in legacy.postings] == sorted(_SLUGS)[20:40]
    assert sum(1 for u in calls if u.endswith("/sitemap.xml")) == 1
    # A new run (cursor=None) enumerates fresh.
    await connector.list_page(tenant)
    assert sum(1 for u in calls if u.endswith("/sitemap.xml")) == 2


@pytest.mark.asyncio
async def test_jobiqo_generation_change_mid_run_fails_closed(monkeypatch) -> None:
    calls: list[str] = []
    state = {"slugs": list(_SLUGS)}
    tenant = jobiqo_discover(f"https://{JHOST}/")
    context = _context("jobiqo", tenant, "source-j", _jobiqo_handler(calls, state), monkeypatch)
    connector = JobiqoConnector(context)

    first = await connector.list_page(tenant)
    assert first.next_cursor is not None
    # Board changes mid-run; cache expires (new instance = resumed run).
    state["slugs"] = [*_SLUGS[:-1], "role-new"]
    resumed = JobiqoConnector(context)
    with pytest.raises(ConnectorParseError, match="changed mid-run"):
        await resumed.list_page(tenant, first.next_cursor)
    # Same generation across instances resumes cleanly (one re-enumeration).
    state["slugs"] = list(_SLUGS)
    resumed2 = JobiqoConnector(context)
    page = await resumed2.list_page(tenant, first.next_cursor)
    assert [p.external_id for p in page.postings] == sorted(_SLUGS)[20:40]


@pytest.mark.asyncio
async def test_jobiqo_cached_disagreement_still_closes_nothing(monkeypatch) -> None:
    calls: list[str] = []
    # Sitemap lists a slug the pager never shows: dual-oracle disagreement.
    state = {"slugs": [*_SLUGS, "ghost-role"]}
    tenant = jobiqo_discover(f"https://{JHOST}/")
    context = _context("jobiqo", tenant, "source-j", _jobiqo_handler(calls, state), monkeypatch)
    connector = JobiqoConnector(context)

    first = await connector.list_page(tenant)
    # union 46 + disagreement 1 = 47 > discovered: incomplete on every page.
    assert first.total_expected == 47
    second = await connector.list_page(tenant, first.next_cursor)
    assert second.total_expected == 47
    assert sum(1 for u in calls if u.endswith("/sitemap.xml")) == 1  # cached


# --- Niceboard: cache serves pages, terminal proof stays fresh ----------


def _nb_sitemap(ids: list[int]) -> bytes:
    urls = "".join(
        f"<url><loc>https://avajobboard.niceboard.co/job/{i}-role-{i}</loc></url>" for i in ids
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    ).encode()


@pytest.mark.asyncio
async def test_niceboard_pages_reuse_enumeration_terminal_proof_fresh(monkeypatch) -> None:
    calls: list[str] = []
    state = {"ids": list(range(250))}

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if url.endswith("/sitemap.xml"):
            return httpx.Response(
                200,
                content=(
                    b'<?xml version="1.0"?><sitemapindex '
                    b'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap>'
                    b"<loc>https://avajobboard.niceboard.co/sitemap-jobs.xml</loc>"
                    b"</sitemap></sitemapindex>"
                ),
            )
        if url.endswith("/sitemap-jobs.xml"):
            return httpx.Response(200, content=_nb_sitemap(state["ids"]))
        if url.endswith("/jobs.rss"):
            return httpx.Response(404)
        return httpx.Response(404)

    tenant = nb_discover("https://avajobboard.niceboard.co/")
    context = _context("niceboard", tenant, "source-nb", handle, monkeypatch)
    connector = NiceboardConnector(context)

    first = await connector.list_page(tenant)
    assert not first.is_last and len(first.postings) == 200
    index_calls = sum(1 for u in calls if u.endswith("/sitemap.xml"))
    # Sitemap changes before the terminal page: the fresh stable-set
    # proof must still catch it (cache never serves the proof).
    state["ids"] = list(range(249))
    with pytest.raises(ConnectorParseError, match="changed during enumeration"):
        await connector.list_page(tenant, first.next_cursor)
    assert sum(1 for u in calls if u.endswith("/sitemap.xml")) > index_calls


# --- Dover: shared platform sitemaps (ERR-044) --------------------------

_DHOST = "jobs.dover.com"
_IDS = {
    "dover": ["11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"],
    "acme": ["33333333-3333-4333-8333-333333333333"],
}


def _dover_feed(slug: str) -> bytes:
    jobs = [
        {
            "id": jid,
            "title": f"Role {jid[:4]}",
            "content": "<p>desc</p>",
            "absolute_url": f"https://{_DHOST}/{slug}/{jid}",
            "remote": "only",
        }
        for jid in _IDS[slug]
    ]
    return json.dumps({"jobs": jobs}).encode()


def _dover_handler(calls: list[str], state: dict):
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, content=b"User-agent: *\nAllow: /feed/\n")
        if url.endswith("/feed/careers_sitemap"):
            locs = "".join(f"<url><loc>https://{_DHOST}/{s}</loc></url>" for s in _IDS)
            return httpx.Response(
                200,
                content=f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>'.encode(),
                headers={"ETag": '"careers-v1"'},
            )
        if url.endswith("/feed/jobs_sitemap"):
            if state.get("jobs_fail"):
                return httpx.Response(500)
            if request.headers.get("if-none-match") == '"jobs-v1"':
                return httpx.Response(304, headers={"ETag": '"jobs-v1"'})
            locs = "".join(
                f"<url><loc>https://{_DHOST}/{slug}/{jid}</loc></url>"
                for slug, ids in _IDS.items()
                for jid in ids
            )
            return httpx.Response(
                200,
                content=f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>'.encode(),
                headers={"ETag": '"jobs-v1"'},
            )
        for slug in _IDS:
            if url == f"https://{_DHOST}/feed/v1/boards/{slug}/jobs":
                return httpx.Response(200, content=_dover_feed(slug))
        return httpx.Response(404)

    return handle


def _dover_connector(slug: str, handler, cache: SharedDocumentCache, monkeypatch):
    tenant = dover_discover(f"https://{_DHOST}/{slug}")
    context = _context("dover", tenant, f"source-{slug}", handler, monkeypatch)
    return DoverConnector(context, sitemap_cache=cache), tenant


@pytest.mark.asyncio
async def test_dover_tenants_share_platform_sitemaps(monkeypatch) -> None:
    calls: list[str] = []
    cache = SharedDocumentCache()
    handler = _dover_handler(calls, {})
    dover, d_tenant = _dover_connector("dover", handler, cache, monkeypatch)
    acme, a_tenant = _dover_connector("acme", handler, cache, monkeypatch)

    d_page = await dover.list_page(d_tenant)
    a_page = await acme.list_page(a_tenant)
    assert {p.external_id for p in d_page.postings} == set(_IDS["dover"])
    assert {p.external_id for p in a_page.postings} == set(_IDS["acme"])
    assert d_page.total_expected == 2 and a_page.total_expected == 1
    # One admission charge per actual request: each platform sitemap
    # was fetched exactly once across both tenants; feeds stay per-tenant.
    assert sum(1 for u in calls if u.endswith("careers_sitemap")) == 1
    assert sum(1 for u in calls if u.endswith("jobs_sitemap")) == 1
    assert sum(1 for u in calls if "/feed/v1/boards/" in u) == 2


@pytest.mark.asyncio
async def test_dover_shared_sitemap_ttl_and_etag_revalidation(monkeypatch) -> None:
    calls: list[str] = []
    clock = _Clock()
    cache = SharedDocumentCache(ttl_s=300.0, clock=clock)
    handler = _dover_handler(calls, {})
    dover, d_tenant = _dover_connector("dover", handler, cache, monkeypatch)
    acme, a_tenant = _dover_connector("acme", handler, cache, monkeypatch)

    await dover.list_page(d_tenant)
    clock.now += 301.0  # TTL expiry: conditional revalidation, 304 refresh
    page = await acme.list_page(a_tenant)
    assert {p.external_id for p in page.postings} == set(_IDS["acme"])
    # jobs_sitemap: one 200 + one conditional (304). careers: strong
    # ETag also revalidates conditionally (handler answers 200 again).
    assert sum(1 for u in calls if u.endswith("jobs_sitemap")) == 2
    # Still inside the refreshed window: no further sitemap requests.
    await dover.list_page(d_tenant)
    assert sum(1 for u in calls if u.endswith("jobs_sitemap")) == 2


@pytest.mark.asyncio
async def test_dover_sitemap_failure_is_not_cached(monkeypatch) -> None:
    calls: list[str] = []
    state = {"jobs_fail": True}
    cache = SharedDocumentCache()
    handler = _dover_handler(calls, state)
    dover, d_tenant = _dover_connector("dover", handler, cache, monkeypatch)
    acme, a_tenant = _dover_connector("acme", handler, cache, monkeypatch)

    with pytest.raises(httpx.HTTPStatusError):
        await dover.list_page(d_tenant)
    # The failure does not poison the next consumer: it retries and succeeds.
    state["jobs_fail"] = False
    page = await acme.list_page(a_tenant)
    assert {p.external_id for p in page.postings} == set(_IDS["acme"])
    assert sum(1 for u in calls if u.endswith("jobs_sitemap")) == 2


@pytest.mark.asyncio
async def test_shared_cache_single_flight_and_bounded(monkeypatch) -> None:
    calls: list[str] = []
    cache = SharedDocumentCache(max_entries=2)
    tenant = dover_discover(f"https://{_DHOST}/dover")
    context = _context("dover", tenant, "source-x", _dover_handler(calls, {}), monkeypatch)

    async def fetch(url: str) -> list[str]:
        return await cache.get_parsed(
            context, url, operation="test.sitemap", parse=lambda b: [b.decode()]
        )

    url = f"https://{_DHOST}/feed/jobs_sitemap"
    results = await asyncio.gather(*(fetch(url) for _ in range(5)))
    assert all(r == results[0] for r in results)
    assert sum(1 for u in calls if u == url) == 1  # single-flight
    # Bounded: two more URLs evict the oldest entry.
    await fetch(f"https://{_DHOST}/feed/careers_sitemap")
    await fetch(f"https://{_DHOST}/feed/v1/boards/dover/jobs")
    await fetch(url)
    assert sum(1 for u in calls if u == url) == 2  # evicted, refetched
