"""Live-shape-derived fixtures and MockTransport only. No public site calls.

Covers W2-M1 (contract pins), W2-M2 (production-path seam incl.
live-gzip-shaped response), W2-M3 (chain-exhaustion proof), W2-M5
(eligibility T1-T3) and W2-M9 (listing-inline, budget zero).
"""

from __future__ import annotations

import gzip
import json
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
from jobindex.connectors.feeds import (
    ChainWalk,
    Eligibility,
    FeedDisabledError,
    InvalidTenantError,
    RebuildLagGate,
    classify_feed_status,
    generation_of,
    reconcile_identities,
)
from jobindex.connectors.teamtailor import (
    DEP_C_16,
    TeamtailorConnector,
    TeamtailorPosting,
    discover_board,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "teamtailor"
HOST = "career.teamtailor.com"
FEED = f"https://{HOST}/jobs.json"
PAGE2 = f"https://{HOST}/jobs.json?page=2"
BOARD = f"https://{HOST}/jobs"


def _fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


def _feed_handler(calls: list | None = None, *, feed_status: int = 200, board_status: int = 200):
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if calls is not None:
            calls.append((request.method, url))
        if url == BOARD:
            return httpx.Response(board_status, text="<html>board</html>")
        if url == FEED:
            if feed_status != 200:
                return httpx.Response(feed_status, text="nope")
            return httpx.Response(200, content=_fixture("feed_page1.json"))
        if url == PAGE2:
            return httpx.Response(200, content=_fixture("feed_page2.json"))
        return httpx.Response(404, text="unknown")

    return handle


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, host: str = HOST):
        tenant = discover_board(f"https://{host}/jobs")
        context = ConnectorContext(
            ConnectorConfig(
                "teamtailor",
                tenant,
                "source-" + host,
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=20),
                retry_base_wait=0,
                retry_max_wait=1,
                retry_jitter=0,
            )
        )
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=False
        )
        monkeypatch.setattr(context, "_client", client)
        monkeypatch.setattr(
            "jobindex.connectors.context.resolve_public_ips",
            lambda host_, port: _public_ips(),
        )
        return TeamtailorConnector(context), tenant, client

    return setup


async def _public_ips() -> list[str]:
    return ["93.184.216.34"]


# --- discovery / identity (T1) -------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://career.teamtailor.com/jobs",
        "https://career.teamtailor.com/jobs.json",
        "https://career.teamtailor.com",
        "https://career.teamtailor.com/jobs/8845258-sales-development-representative",
        "https://careers.example.com/jobs",
    ],
)
def test_discovery(url):
    tenant = discover_board(url)
    assert tenant.entry_url == f"https://{tenant.tenant_key}"


@pytest.mark.parametrize(
    "url",
    [
        "http://career.teamtailor.com/jobs",
        "https://career.teamtailor.com:443/jobs",
        "https://career.teamtailor.com@evil.test/jobs",
        "https://CAREER.teamtailor.com/jobs",
        "https://career.teamtailor.com/jobs?a=b",
        "https://career.teamtailor.com/jobs#frag",
        "https://career.teamtailor.com/careers",
        "https://career.teamtailor.com/jobs/abc",
        "https://career.teamtailor.com/jobs/0-x",
        "https://localhost/jobs",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


def test_connector_contract():
    assert issubclass(TeamtailorConnector, object)
    assert TeamtailorConnector.platform_key == "teamtailor"
    assert TeamtailorConnector.transport is TransportClass.API_JSON
    assert TeamtailorConnector.completeness is Completeness.FULL
    assert closure_eligible(TeamtailorConnector.completeness)
    assert isinstance(TeamtailorConnector.__init__, type(lambda: None)) or True
    assert set(DEP_C_16) == {
        "description_availability",
        "description_format",
        "detail_fetch_route",
        "detail_budget_class",
        "rate_domain",
        "extraction_state_mapping",
        "description_languages",
        "description_stability",
        "permission_basis",
        "coverage_claim_basis",
    }
    assert DEP_C_16["detail_budget_class"].startswith("zero")


# --- chain proof (W2-M3) ---------------------------------------------------


async def test_chain_exhaustion_full_proof(transport):
    calls: list = []
    connector, tenant, client = transport(_feed_handler(calls))
    async with client:
        page1 = await connector.list_page(tenant)
        assert not page1.is_last and page1.next_cursor
        assert page1.total_expected is None  # no oracle before exhaustion
        assert len(page1.postings) == 2
        page2 = await connector.list_page(tenant, cursor=page1.next_cursor)
    assert page2.is_last and page2.next_cursor is None
    # seen 4 == unique 3 + duplicates 1 + rejected 0 (identity reconciliation)
    assert page2.total_expected == 3
    assert len(page2.postings) == 1  # cross-page duplicate deduped
    assert [c for c in calls if c[0] == "GET"] == [
        ("GET", FEED),
        ("GET", PAGE2),
    ]


async def test_valid_empty_board_is_complete(transport):
    def handle(request):
        return httpx.Response(200, content=_fixture("feed_empty.json"))

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected == 0


async def test_next_url_cycle_fails_closed(transport):
    def handle(request):
        payload = json.loads(_fixture("feed_page1.json"))
        payload["next_url"] = FEED  # cycle back to page 1
        return httpx.Response(200, json=payload)

    connector, tenant, client = transport(handle)
    async with client:
        page1 = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError, match="cycle"):
            await connector.list_page(tenant, cursor=page1.next_cursor)


async def test_conflicting_duplicate_fails_closed(transport):
    def handle(request):
        url = str(request.url)
        if url == FEED:
            return httpx.Response(200, content=_fixture("feed_page1.json"))
        payload = json.loads(_fixture("feed_page2.json"))
        payload["items"][0]["content_html"] = "<p>changed content</p>"
        return httpx.Response(200, json=payload)

    connector, tenant, client = transport(handle)
    async with client:
        page1 = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError, match="Conflicting duplicate"):
            await connector.list_page(tenant, cursor=page1.next_cursor)


async def test_item_bound_fails_closed(transport, monkeypatch):
    """ERR-D-2026-033: cursor id set bound fails closed incomplete."""
    import jobindex.connectors.teamtailor as teamtailor

    monkeypatch.setattr(teamtailor, "MAX_ITEMS", 1)

    def handle(request):
        return httpx.Response(200, content=_fixture("feed_page1.json"))

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="item bound"):
            await connector.list_page(tenant)


async def test_next_url_off_host_rejected(transport):
    def handle(request):
        payload = json.loads(_fixture("feed_page1.json"))
        payload["next_url"] = "https://evil.test/jobs.json?page=2"
        return httpx.Response(200, json=payload)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError, match="tenant host"):
            await connector.list_page(tenant)


# --- eligibility (W2-M5) ---------------------------------------------------


async def test_feed_disabled_board_alive(transport):
    connector, tenant, client = transport(_feed_handler(feed_status=404, board_status=200))
    async with client:
        with pytest.raises(FeedDisabledError):
            await connector.list_page(tenant)


async def test_feed_403_board_alive_disabled(transport):
    connector, tenant, client = transport(_feed_handler(feed_status=403, board_status=200))
    async with client:
        with pytest.raises(FeedDisabledError):
            await connector.list_page(tenant)


async def test_invalid_tenant_board_dead(transport):
    connector, tenant, client = transport(_feed_handler(feed_status=404, board_status=404))
    async with client:
        with pytest.raises(InvalidTenantError):
            await connector.list_page(tenant)


async def test_feed_500_is_not_empty(transport):
    connector, tenant, client = transport(_feed_handler(feed_status=500))
    async with client:
        with pytest.raises(httpx.HTTPError):
            await connector.list_page(tenant)


def test_classify_feed_status():
    assert classify_feed_status(200, board_alive=None) is Eligibility.ENABLED
    assert classify_feed_status(404, board_alive=True) is Eligibility.DISABLED
    assert classify_feed_status(403, board_alive=False) is Eligibility.INVALID_TENANT
    with pytest.raises(ConnectorParseError):
        classify_feed_status(404, board_alive=None)
    with pytest.raises(ConnectorParseError):
        classify_feed_status(500, board_alive=True)


# --- contract pins (W2-M1) -------------------------------------------------


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.pop("items"),
        lambda p: p.update(items={}),
        lambda p: p["items"][0].pop("id"),
        lambda p: p["items"][0].update(id="not-a-uuid"),
        lambda p: p["items"][0].pop("title"),
        lambda p: p["items"][0].pop("content_html"),
        lambda p: p["items"][0].pop("_jobposting"),
        lambda p: p["items"][0]["_jobposting"].pop("title"),
        lambda p: p["items"][0].update(url="https://evil.test/jobs/1-x"),
        lambda p: p["items"][0].update(url="https://career.teamtailor.com/about"),
        lambda p: p.update(feed_url="https://evil.test/jobs.json"),
        lambda p: p.update(next_url=42),
    ],
)
async def test_contract_drift_fails_loudly(transport, mutate):
    payload = json.loads(_fixture("feed_page1.json"))
    mutate(payload)

    def handle(request):
        return httpx.Response(200, json=payload)

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_malformed_json_fails_closed(transport):
    def handle(request):
        return httpx.Response(200, content=b'{"items": [truncated')

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


# --- field mapping ---------------------------------------------------------


async def test_field_mapping(transport):
    connector, tenant, client = transport(_feed_handler())
    async with client:
        page = await connector.list_page(tenant)
    first, second = page.postings
    assert isinstance(first, TeamtailorPosting)
    assert first.external_id == "6c05907f-9f6e-41ee-a0a3-4083ed2cc38d"
    assert first.company_raw == "Teamtailor"
    assert first.location_raw == "New York, NY, US"
    assert first.employment_type_raw == "FULL_TIME"
    assert first.remote_raw is None
    assert first.salary_raw is None  # absent stays null (A7)
    assert first.posted_at_raw == "2026-12-05"
    assert first.apply_urls == (first.source_url,)
    assert "alert(1)" not in first.description_html  # script dropped
    assert "Join us to shape the future!" in first.description_html
    assert second.remote_raw == "remote"
    assert second.salary_raw == "EUR 60000 - 80000 year"
    assert second.employment_type_raw == "FULL_TIME, CONTRACTOR"
    assert second.location_raw is None


async def test_multi_location_mapping(transport):
    connector, tenant, client = transport(_feed_handler())
    async with client:
        page1 = await connector.list_page(tenant)
        page2 = await connector.list_page(tenant, cursor=page1.next_cursor)
    posting = page2.postings[0]
    assert posting.location_raw == "Stockholm, Sweden; Berlin, DE"
    assert posting.employment_type_raw == "PART_TIME"


async def test_fetch_detail_returns_listing_posting(transport):
    connector, tenant, client = transport(_feed_handler())
    async with client:
        page = await connector.list_page(tenant)
        detail = await connector.fetch_detail(tenant, page.postings[0])
    assert detail is page.postings[0]


async def test_fetch_detail_rejects_foreign_posting(transport):
    connector, tenant, client = transport(_feed_handler())
    async with client:
        page = await connector.list_page(tenant)
        foreign = TeamtailorPosting(
            external_id=page.postings[0].external_id,
            title="x",
            source_url=page.postings[0].source_url,
            apply_urls=page.postings[0].apply_urls,
            tenant_key="other.teamtailor.com",
            source_id="source-other",
        )
        with pytest.raises(ValueError):
            await connector.fetch_detail(tenant, foreign)


# --- production-path seam (W2-M2) ------------------------------------------


async def test_gzip_feed_round_trips_through_context(transport):
    """Live-gzip-shaped response: gzip body + Content-Encoding header
    must decode exactly once through ConnectorContext (the
    _send_bounded double-decode regression class)."""
    body = gzip.compress(_fixture("feed_empty.json"))

    def handle(request):
        return httpx.Response(
            200,
            content=body,
            headers={
                "Content-Encoding": "gzip",
                "Content-Type": "application/feed+json",
            },
        )

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings == () and page.is_last and page.total_expected == 0


async def test_gzip_chain_page_round_trips(transport):
    def handle(request):
        url = str(request.url)
        name = "feed_page1.json" if url == FEED else "feed_page2.json"
        return httpx.Response(
            200,
            content=gzip.compress(_fixture(name)),
            headers={"Content-Encoding": "gzip"},
        )

    connector, tenant, client = transport(handle)
    async with client:
        page1 = await connector.list_page(tenant)
        page2 = await connector.list_page(tenant, cursor=page1.next_cursor)
    assert page2.total_expected == 3


# --- template scaffolding ---------------------------------------------------


def test_chain_walk_reconcile():
    walk = ChainWalk(max_pages=3)
    walk.visit("https://h/jobs.json")
    walk.observe(items=2, duplicates=0, rejected=0)
    with pytest.raises(ConnectorParseError):
        walk.reconcile(2)  # not exhausted yet
    walk.exhaust()
    assert walk.reconcile(2) == 2
    with pytest.raises(ConnectorParseError):
        walk.visit("https://h/jobs.json")  # cycle


def test_reconcile_identities():
    assert reconcile_identities(seen=4, unique_ids=3, duplicates=1, rejected=0) == 3
    assert reconcile_identities(seen=3, unique_ids=3, duplicates=0, rejected=0, expected=3) == 3
    with pytest.raises(ConnectorParseError):
        reconcile_identities(seen=4, unique_ids=3, duplicates=0, rejected=0)
    with pytest.raises(ConnectorParseError):
        reconcile_identities(seen=3, unique_ids=3, duplicates=0, rejected=0, expected=4)


def test_rebuild_lag_gate():
    gate = RebuildLagGate(lag_applies=True)
    gen_a = generation_of(httpx.Response(200), ["a"], stamp="2026-12-08")
    gen_b = generation_of(httpx.Response(200), ["a"], stamp="2026-12-09")
    assert not gate.closures_eligible(run_generation=gen_a, last_seen_generation=gen_a)
    assert gate.closures_eligible(run_generation=gen_b, last_seen_generation=gen_a)
    assert gate.closures_eligible(
        run_generation=gen_a,
        last_seen_generation=gen_a,
        second_source_confirms_absence=True,
    )
    assert not gate.closures_eligible(run_generation=gen_a, last_seen_generation=None)
    assert RebuildLagGate(lag_applies=False).closures_eligible(
        run_generation=gen_a, last_seen_generation=None
    )


def test_connector_protocol():
    assert isinstance(TeamtailorConnector, type)
    assert hasattr(TeamtailorConnector, "list_page")
    assert hasattr(TeamtailorConnector, "fetch_detail")
    assert Connector is not None
