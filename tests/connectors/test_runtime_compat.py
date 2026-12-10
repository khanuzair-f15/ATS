"""D-O3 runtime-compatibility tests (JI-PROMPT-2026-12-10-01).

WeRecruit: conditional stable-set proof (strong ETag 304 reuses the
prior document; weak/absent validators re-parse), resumable
enumeration across runs (deadline stop -> enumeration cursor ->
fresh instance completes; incomplete segments close nothing).
iCIMS: cursor-paginated walk, cross-instance resume convergence,
overlap dedupe, page-total change fails closed.
CSOD: Crawl-delay-10 declaration composes with the limiter floor
(0.1 rps token bucket spacing >= 10 s).
"""

from __future__ import annotations

import time
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Tenant
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
    TokenBucket,
)
from jobindex.connectors.csod import CRAWL_DELAY_S
from jobindex.connectors.exenzo import ExenzoConnector
from jobindex.connectors.exenzo import discover_board as exenzo_discover
from jobindex.connectors.hireology import (
    HireologyConnector,
)
from jobindex.connectors.hireology import (
    discover_board as hireology_discover,
)
from jobindex.connectors.icims import IcimsConnector
from jobindex.connectors.icims import discover_board as icims_discover
from jobindex.connectors.werecruit import WeRecruitConnector, discover_board

FIX = Path(__file__).parents[1] / "fixtures" / "werecruit"
SITEMAP = "https://careers.werecruit.io/sitemap.xml"
ETAG = '"wr-v1-strong"'


def _fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


async def _public_ips() -> list[str]:
    return ["93.184.216.34"]


def _context(monkeypatch, platform: str, tenant: Tenant, handler):
    context = ConnectorContext(
        ConnectorConfig(
            platform,
            tenant,
            "source-" + tenant.tenant_key,
            max_attempts=1,
            rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
            retry_base_wait=0,
            retry_max_wait=0,
            retry_jitter=0,
        )
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    monkeypatch.setattr(context, "_client", client)
    monkeypatch.setattr(
        "jobindex.connectors.context.resolve_public_ips",
        lambda host_, port: _public_ips(),
    )
    return context, client


# --- WeRecruit conditional proof -------------------------------------------


async def test_werecruit_proof_uses_strong_etag_304(monkeypatch):
    seen_headers: list[dict] = []
    bodies = {"served": 0}

    def handle(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        if request.headers.get("if-none-match") == ETAG:
            return httpx.Response(304, headers={"ETag": ETAG})
        bodies["served"] += 1
        return httpx.Response(
            200,
            content=_fixture("sitemap.xml"),
            headers={"ETag": ETAG, "Last-Modified": "Mon, 01 Dec 2026 00:00:00 GMT"},
        )

    tenant = discover_board("https://careers.werecruit.io/fr/groupe-lavance")
    context, client = _context(monkeypatch, "werecruit", tenant, handle)
    connector = WeRecruitConnector(context)
    async with client:
        page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 3
    # Enumeration fetch unconditional; proof fetch conditional; body
    # served exactly once (304 proof, no second transfer/parse).
    assert len(seen_headers) == 2
    assert "if-none-match" not in seen_headers[0]
    assert seen_headers[1]["if-none-match"] == ETAG
    assert bodies["served"] == 1


async def test_werecruit_weak_etag_never_proves(monkeypatch):
    calls = {"n": 0}

    def handle(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(200, content=_fixture("sitemap.xml"), headers={"ETag": 'W/"weak"'})

    tenant = discover_board("https://careers.werecruit.io/fr/groupe-lavance")
    context, client = _context(monkeypatch, "werecruit", tenant, handle)
    connector = WeRecruitConnector(context)
    async with client:
        page = await connector.list_page(tenant)
    assert page.total_expected == 3
    # Weak tag: proof re-fetches unconditionally and re-parses.
    assert calls["n"] == 2


async def test_werecruit_conditional_drift_still_fails_closed(monkeypatch):
    state = {"n": 0}

    def handle(request: httpx.Request) -> httpx.Response:
        state["n"] += 1
        if state["n"] == 1:
            return httpx.Response(200, content=_fixture("sitemap.xml"), headers={"ETag": ETAG})
        # Server changed content and tag: conditional gets a 200 with
        # the drifted set; the stable-set proof must fail closed.
        return httpx.Response(
            200, content=_fixture("sitemap_drift.xml"), headers={"ETag": '"wr-v2"'}
        )

    tenant = discover_board("https://careers.werecruit.io/fr/groupe-lavance")
    context, client = _context(monkeypatch, "werecruit", tenant, handle)
    connector = WeRecruitConnector(context)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


# --- WeRecruit resumable enumeration ----------------------------------------


def _index_handler():
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == SITEMAP:
            return httpx.Response(200, content=_fixture("sitemap_index.xml"))
        if url == "https://careers.werecruit.io/sitemap-1.xml":
            return httpx.Response(200, content=_fixture("sitemap.xml"))
        return httpx.Response(404, text="unknown")

    return handle


async def test_werecruit_enumeration_resumes_across_instances(monkeypatch):
    tenant = discover_board("https://careers.werecruit.io/fr/groupe-lavance")
    context, client = _context(monkeypatch, "werecruit", tenant, _index_handler())
    connector = WeRecruitConnector(context)
    async with client:
        # Deadline already passed: enumeration stops before doc 1
        # completes a second document; no progress -> DeadlineExceeded
        # surfaces (ingestion preserves the cursor). Give the first
        # document room, then cut the deadline before the child fetch.
        context.deadline = time.monotonic() + 60
        original_fetch = connector._fetch_document

        async def cut_after_first(board, url, prior):
            doc = await original_fetch(board, url, prior)
            context.deadline = time.monotonic() - 1  # stop before next doc
            return doc

        monkeypatch.setattr(connector, "_fetch_document", cut_after_first)
        segment = await connector.list_page(tenant)
    # Incomplete enumeration segment: closes nothing.
    assert segment.postings == ()
    assert not segment.is_last and segment.total_expected is None
    assert segment.next_cursor is not None

    # Fresh instance (new run) resumes from the enumeration cursor.
    context2, client2 = _context(monkeypatch, "werecruit", tenant, _index_handler())
    connector2 = WeRecruitConnector(context2)
    async with client2:
        page = await connector2.list_page(tenant, cursor=segment.next_cursor)
    assert page.is_last and page.total_expected == 3
    assert {p.external_id for p in page.postings} == {"f96e3b", "6b75ad", "f13697"}


async def test_werecruit_enum_cursor_rejects_foreign_host(monkeypatch):
    tenant = discover_board("https://careers.werecruit.io/fr/groupe-lavance")
    context, client = _context(monkeypatch, "werecruit", tenant, _index_handler())
    connector = WeRecruitConnector(context)
    bad = '{"kind":"enum","pending":["https://evil.example/sitemap.xml"],"docs":{},"docs_done":0}'
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor=bad)


# --- iCIMS cursor pagination -------------------------------------------------


def _icims_page(page: int, total_pages: int, ids: list[int]) -> bytes:
    cards = "".join(
        f'<li class="iCIMS_JobCardItem"><a href="/jobs/{i}/job-{i}/job">Job {i}</a>'
        f"<dl><dt>Location</dt><dd>City</dd></dl></li>"
        for i in ids
    )
    return (
        f"<html><body><div>Page {page + 1} of {total_pages}</div><ul>{cards}</ul></body></html>"
    ).encode()


def _icims_handler(
    pages: dict[int, list[int]],
    total_pages: int,
    sitemap_ids: list[int],
    *,
    total_override: int | None = None,
):
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/sitemap.xml"):
            urls = "".join(
                f"<url><loc>https://careers-benchco.icims.com/jobs/{i}/job-{i}/job</loc></url>"
                for i in sitemap_ids
            )
            return httpx.Response(200, content=f"<urlset>{urls}</urlset>".encode())
        page = int(request.url.params.get("pr", "0"))
        return httpx.Response(
            200,
            content=_icims_page(page, total_override or total_pages, pages.get(page, [])),
        )

    return handle


async def _walk(connector, tenant, cursor=None):
    seen: list[str] = []
    while True:
        page = await connector.list_page(tenant, cursor)
        seen.extend(p.external_id for p in page.postings)
        if page.is_last:
            return seen, page
        assert page.total_expected is None  # incomplete segment closes nothing
        cursor = page.next_cursor


async def test_icims_cursor_walk_converges(monkeypatch):
    pages = {0: [1, 2], 1: [3, 4], 2: [5]}
    handler = _icims_handler(pages, 3, [1, 2, 3, 4, 5])
    tenant = icims_discover("https://careers-benchco.icims.com")
    context, client = _context(monkeypatch, "icims", tenant, handler)
    connector = IcimsConnector(context)
    async with client:
        seen, last = await _walk(connector, tenant)
    assert seen == ["1", "2", "3", "4", "5"]
    assert last.total_expected == 5


async def test_icims_resume_across_instances(monkeypatch):
    pages = {0: [1, 2], 1: [2, 3], 2: [4]}  # churn overlap on id 2
    handler = _icims_handler(pages, 3, [1, 2, 3, 4])
    tenant = icims_discover("https://careers-benchco.icims.com")
    context, client = _context(monkeypatch, "icims", tenant, handler)
    connector = IcimsConnector(context)
    async with client:
        first = await connector.list_page(tenant)
    assert [p.external_id for p in first.postings] == ["1", "2"]
    assert first.total_expected is None and not first.is_last

    context2, client2 = _context(monkeypatch, "icims", tenant, handler)
    connector2 = IcimsConnector(context2)
    async with client2:
        seen, last = await _walk(connector2, tenant, cursor=first.next_cursor)
    # Overlap id 2 deduped across segments; union converges to full set.
    assert seen == ["3", "4"]
    assert last.total_expected == 4


async def test_icims_page_total_change_fails_closed(monkeypatch):
    pages = {0: [1], 1: [2]}
    tenant = icims_discover("https://careers-benchco.icims.com")
    context, client = _context(monkeypatch, "icims", tenant, _icims_handler(pages, 2, [1, 2]))
    connector = IcimsConnector(context)
    async with client:
        first = await connector.list_page(tenant)
    context2, client2 = _context(
        monkeypatch,
        "icims",
        tenant,
        _icims_handler(pages, 2, [1, 2], total_override=3),
    )
    connector2 = IcimsConnector(context2)
    async with client2:
        with pytest.raises(ConnectorParseError):
            await connector2.list_page(tenant, cursor=first.next_cursor)


async def test_icims_invalid_cursor_rejected(monkeypatch):
    tenant = icims_discover("https://careers-benchco.icims.com")
    context, client = _context(monkeypatch, "icims", tenant, _icims_handler({0: [1]}, 1, [1]))
    connector = IcimsConnector(context)
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor='{"v":1,"page":5,"total_pages":2,"ids":""}')
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor='{"v":1,"page":1,"total_pages":2,"ids":"1,1"}')


# --- Hireology / Exenzo cursor walks -----------------------------------------

HIRE_FIX = Path(__file__).parents[1] / "fixtures" / "hireology"
EXEN_FIX = Path(__file__).parents[1] / "fixtures" / "jobboardsoftwarecom"


def _hireology_handler():
    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/examplehealth":
            page = request.url.params.get("page", "1")
            name = "listing_page1.html" if page == "1" else "listing_empty.html"
            return httpx.Response(200, content=(HIRE_FIX / name).read_bytes())
        if path == "/sitemap_index.xml":
            return httpx.Response(200, content=(HIRE_FIX / "sitemap_index.xml").read_bytes())
        if path == "/sitemaps/sitemap-1.xml":
            return httpx.Response(200, content=(HIRE_FIX / "sitemap_1.xml").read_bytes())
        return httpx.Response(404)

    return handle


async def test_hireology_resume_across_instances(monkeypatch):
    tenant = hireology_discover("https://careers.hireology.com/examplehealth")
    context, client = _context(monkeypatch, "hireology", tenant, _hireology_handler())
    connector = HireologyConnector(context)
    async with client:
        first = await connector.list_page(tenant)
    assert not first.is_last and first.total_expected is None
    assert sorted(p.external_id for p in first.postings) == ["1001", "1002"]

    context2, client2 = _context(monkeypatch, "hireology", tenant, _hireology_handler())
    connector2 = HireologyConnector(context2)
    async with client2:
        last = await connector2.list_page(tenant, cursor=first.next_cursor)
    # Terminal sitemap cross-check over the union: FULL total 2.
    assert last.is_last and last.total_expected == 2
    assert last.postings == ()


async def test_hireology_invalid_cursor_rejected(monkeypatch):
    tenant = hireology_discover("https://careers.hireology.com/examplehealth")
    context, client = _context(monkeypatch, "hireology", tenant, _hireology_handler())
    connector = HireologyConnector(context)
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor='{"v":1,"page":2,"keys":["bad org:1"]}')
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor='{"v":1,"page":1,"keys":[]}')


def _exenzo_handler():
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/en/sustainable-jobs":
            page = request.url.params.get("page", "1")
            name = {
                "1": "listing_p1.html",
                "2": "listing_p2.html",
            }.get(page, "listing_empty.html")
            return httpx.Response(200, content=(EXEN_FIX / name).read_bytes())
        return httpx.Response(404)

    return handle


async def test_exenzo_resume_across_instances(monkeypatch):
    tenant = exenzo_discover("https://greenjobs.nl/en/sustainable-jobs")
    context, client = _context(monkeypatch, "jobboardsoftwarecom", tenant, _exenzo_handler())
    connector = ExenzoConnector(context)
    async with client:
        first = await connector.list_page(tenant)
    assert not first.is_last and first.total_expected is None
    assert first.postings  # page-1 slugs emitted in segment 1

    context2, client2 = _context(monkeypatch, "jobboardsoftwarecom", tenant, _exenzo_handler())
    connector2 = ExenzoConnector(context2)
    async with client2:
        seen, last = await _walk(connector2, tenant, cursor=first.next_cursor)
    union = {p.external_id for p in first.postings} | set(seen)
    assert union == {
        "ai-engineer-l-young-talent-program-uc",
        "solar-installer-ab",
        "wind-turbine-technician-cd",
    }
    # WINDOWED: terminal segment still carries no total.
    assert last.is_last and last.total_expected is None


async def test_exenzo_invalid_cursor_rejected(monkeypatch):
    tenant = exenzo_discover("https://greenjobs.nl/en/sustainable-jobs")
    context, client = _context(monkeypatch, "jobboardsoftwarecom", tenant, _exenzo_handler())
    connector = ExenzoConnector(context)
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor='{"v":1,"page":2,"streak":5,"slugs":[]}')


# --- CSOD crawl-delay composition --------------------------------------------


async def test_csod_crawl_delay_floor_spacing(monkeypatch):
    assert CRAWL_DELAY_S == 10.0
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr("jobindex.connectors.context.asyncio.sleep", fake_sleep)
    bucket = TokenBucket(1.0 / CRAWL_DELAY_S, burst=1)
    await bucket.take()  # initial burst token
    await bucket.take()  # must wait one full crawl-delay interval
    assert waits and waits[0] >= CRAWL_DELAY_S - 0.05


def test_csod_declaration_pins_crawl_delay():
    # CSOD declares the robots crawl-delay as a module constant the
    # limiter contract encodes admission-side; the floor rate is its
    # reciprocal and must never exceed 0.1 rps.
    assert CRAWL_DELAY_S == 10.0
    assert 1.0 / CRAWL_DELAY_S == pytest.approx(0.1)


# --- Restart-recovery gaps (JI-PROMPT-2026-12-10-02) -------------------------


async def test_icims_midwalk_crash_resume_converges(monkeypatch):
    """Upstream 500 mid-walk kills the run; resuming from the last good
    cursor with a healthy upstream converges with no duplicates."""
    pages = {0: [1, 2], 1: [3, 4], 2: [5]}
    healthy = _icims_handler(pages, 3, [1, 2, 3, 4, 5])

    def crashing(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("pr") == "1":
            return httpx.Response(500)
        return healthy(request)

    tenant = icims_discover("https://careers-benchco.icims.com")
    context, client = _context(monkeypatch, "icims", tenant, crashing)
    connector = IcimsConnector(context)
    async with client:
        first = await connector.list_page(tenant)
        assert [p.external_id for p in first.postings] == ["1", "2"]
        with pytest.raises((ConnectorParseError, ValueError, httpx.HTTPError)):
            await connector.list_page(tenant, cursor=first.next_cursor)

    context2, client2 = _context(monkeypatch, "icims", tenant, healthy)
    connector2 = IcimsConnector(context2)
    async with client2:
        seen, last = await _walk(connector2, tenant, cursor=first.next_cursor)
    assert seen == ["3", "4", "5"]
    assert last.total_expected == 5


async def test_icims_tampered_cursor_fails_closed(monkeypatch):
    """A cursor whose seen-id set was tampered with (foreign id injected)
    must not produce a complete listing: the terminal reconciliation
    fails closed instead of authorizing closures on a false set."""
    import json as _json

    pages = {0: [1, 2], 1: [3, 4], 2: [5]}
    handler = _icims_handler(pages, 3, [1, 2, 3, 4, 5])
    tenant = icims_discover("https://careers-benchco.icims.com")
    context, client = _context(monkeypatch, "icims", tenant, handler)
    connector = IcimsConnector(context)
    async with client:
        first = await connector.list_page(tenant)
    state = _json.loads(first.next_cursor)
    state["ids"] = state["ids"] + ",999" if state["ids"] else "999"
    tampered = _json.dumps(state)
    context2, client2 = _context(monkeypatch, "icims", tenant, handler)
    connector2 = IcimsConnector(context2)
    async with client2:
        with pytest.raises((ConnectorParseError, ValueError)):
            await _walk(connector2, tenant, cursor=tampered)


async def test_icims_deadline_segment_is_closure_ineligible(monkeypatch):
    """Explicit closure-gate input: a non-terminal segment carries no
    total_expected and is not last, so ingestion must treat it as
    incomplete (closes nothing)."""
    pages = {0: [1, 2], 1: [3]}
    handler = _icims_handler(pages, 2, [1, 2, 3])
    tenant = icims_discover("https://careers-benchco.icims.com")
    context, client = _context(monkeypatch, "icims", tenant, handler)
    connector = IcimsConnector(context)
    async with client:
        segment = await connector.list_page(tenant)
    assert segment.is_last is False
    assert segment.total_expected is None
    assert segment.next_cursor is not None


async def test_icims_carried_sitemap_lag_id_resolves(monkeypatch):
    """Legitimate sitemap lag: an id collected on an earlier segment is
    absent from the terminal sitemap but resolves as a live posting, so
    the walk still completes (the carried-id check must not break lag
    tolerance)."""
    pages = {0: [1, 2], 1: [3]}
    base = _icims_handler(pages, 2, [1, 3])  # sitemap lags id 2

    def handler(request: httpx.Request) -> httpx.Response:
        if "/jobs/search" not in str(request.url) and str(request.url).endswith("in_iframe=1"):
            job_id = str(request.url).split("/jobs/")[1].split("/")[0]
            return httpx.Response(
                200,
                content=(
                    '<html><body><script type="application/ld+json">'
                    '{"@type":"JobPosting","title":"Job ' + job_id + '",'
                    '"description":"<p>d</p>","datePosted":"2026-12-01T00:00:00Z",'
                    '"hiringOrganization":{"@type":"Organization","name":"Benchco"}}'
                    "</script></body></html>"
                ).encode(),
            )
        return base(request)

    tenant = icims_discover("https://careers-benchco.icims.com")
    context, client = _context(monkeypatch, "icims", tenant, handler)
    connector = IcimsConnector(context)
    async with client:
        seen, last = await _walk(connector, tenant)
    assert seen == ["1", "2", "3"]
    assert last.total_expected == 3
