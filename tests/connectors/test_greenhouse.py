"""Synthetic fixtures and MockTransport only. No public board calls."""

import json
from pathlib import Path

import httpx
import pytest

from jobindex.cloud.worker import default_extract_fn
from jobindex.connectors.base import Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    RateLimitConfig,
    classify_error,
)
from jobindex.connectors.greenhouse import GreenhousePosting, discover_board
from jobindex.connectors.registry import get_connector

FIX = Path(__file__).parents[1] / "fixtures" / "greenhouse"
BASE = "https://boards.greenhouse.io/"


@pytest.mark.parametrize(
    "url",
    [
        BASE + "atlas",
        BASE + "atlas/",
        "https://job-boards.greenhouse.io/atlas/jobs/123",
    ],
)
def test_discovery(url):
    assert discover_board(url) == discover_board(BASE + "atlas")


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "../x",
        BASE + "a%2Fb",
        BASE + "embed/job_board",
        BASE + "a#b",
        BASE + "a?redirect=x",
        BASE + "a/jobs/nope",
        BASE + "a\nb",
        "http://boards.greenhouse.io/a",
        "https://boards.greenhouse.io.evil.test/a",
        "https://boards.greenhouse.io@evil.test/a",
        "https://boards.greenhouse.io:443/a",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, board="atlas"):
        tenant = discover_board(BASE + board)
        context = ConnectorContext(
            ConnectorConfig(
                "greenhouse",
                tenant,
                "source-" + board,
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=20),
                retry_base_wait=0,
                retry_max_wait=1,
                retry_jitter=0,
            )
        )
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
            headers={"Authorization": "Bearer fixture", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return get_connector("greenhouse", context), tenant, client

    return setup


async def test_mapping_and_detail(transport):
    calls = []
    listing = json.loads((FIX / "atlas.json").read_text())

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        if request.url.path.endswith("/10"):
            return httpx.Response(
                200,
                json={
                    "id": 10,
                    "title": "Engineer",
                    "first_published": "2024-01-01T00:00:00Z",
                    "company_name": "Atlas",
                },
            )
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        page = await connector.list_page(tenant)
        assert (
            page.is_last and page.next_cursor is None and closure_eligible(connector.completeness)
        )
        assert page.total_expected == 2 and page.http_status == 200
        assert [p.external_id for p in page.postings] == ["10", "11"]
        post = page.postings[0]
        assert isinstance(post, GreenhousePosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "greenhouse",
            "atlas",
            "source-atlas",
        )
        assert (post.title, post.location_raw, post.departments, post.offices) == (
            "Engineer",
            "London",
            ("Hardware",),
            ("HQ",),
        )
        assert post.internal_job_id == 100 and post.salary_raw is None
        # Atlas metadata carries only a Team entry: no normalization hints.
        assert post.employment_type_raw is None and post.remote_raw is None
        assert post.company_raw is None
        assert (
            post.posted_at_raw is None and post.updated_at_raw == listing["jobs"][0]["updated_at"]
        )
        assert post.apply_urls == ("https://company.example/careers?gh_jid=10",)
        assert post.raw == listing["jobs"][0] and post.description_html == "Build systems"
        assert (await connector.list_page(tenant)).postings == page.postings
        detail = await connector.fetch_detail(tenant, post)
        assert detail.company_name == "Atlas" and detail.posted_at_raw == "2024-01-01T00:00:00Z"
        assert detail.company_raw == "Atlas"
        assert detail.apply_urls == post.apply_urls and detail.listing_raw == post.raw
    # The listing posting lacks salary, so detail enrichment asks for the
    # pay-transparency view.
    assert calls == ["https://boards-api.greenhouse.io/v1/boards/atlas/jobs?content=true"] * 2 + [
        "https://boards-api.greenhouse.io/v1/boards/atlas/jobs/10?pay_transparency=true"
    ]


async def test_metadata_populates_normalization_hints(transport):
    """WS2 D5: metadata custom fields feed the RawPosting extension fields."""
    listing = {
        "jobs": [
            {
                "id": 7,
                "title": "Engineer",
                "absolute_url": "https://company.example/careers?gh_jid=7",
                "metadata": [
                    {"name": "Employment Type", "value": "Full-time"},
                    {"name": "Salary Range", "value": "$150,000 - $190,000"},
                    {"name": "Workplace", "value": "Hybrid"},
                    {"name": "Team", "value": "Core"},
                ],
            },
            {
                "id": 8,
                "title": "Designer",
                "metadata": [{"name": "Remote", "value": ["Remote", "US"]}],
            },
            {"id": 9, "title": "Analyst", "metadata": "not-a-list"},
        ],
        "meta": {"total": 3},
    }
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json=listing)
    )
    async with client:
        page = await connector.list_page(tenant)
    first, second, third = page.postings
    assert first.employment_type_raw == "Full-time"
    assert first.salary_raw == "$150,000 - $190,000"
    assert first.remote_raw == "Hybrid"
    assert second.remote_raw == "Remote, US"
    assert third.employment_type_raw is None and third.salary_raw is None


async def test_board_isolation_and_optional_fields(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "beacon.json").read_bytes()), "beacon"
    )
    other, atlas, other_client = transport(lambda r: pytest.fail("unexpected request"))
    async with client, other_client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.external_id == "10" and post.source_id == "source-beacon"
        assert post.apply_urls == () and post.internal_job_id is None
        assert post.description_html == "" and post.location_raw is None
        with pytest.raises(ValueError):
            await other.fetch_detail(atlas, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await other.list_page(atlas, cursor="1")


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        {"jobs": []},
        {"jobs": [], "meta": {"total": True}},
        {"jobs": [], "meta": {"total": 1}},
        {"jobs": [{"id": 1, "title": "A"}, {}], "meta": {"total": 2}},
        {"jobs": [{"id": 1, "title": "A"}, {"id": 1, "title": "B"}], "meta": {"total": 1}},
        {
            "jobs": [{"id": 1, "title": "x", "absolute_url": "javascript:alert(1)"}],
            "meta": {"total": 1},
        },
    ],
)
async def test_incomplete_never_returns_closure_evidence(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ValueError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


@pytest.mark.parametrize("jobs,total", [([], 0), ([{"id": 9, "title": "Role"}] * 2, 1)])
async def test_complete_empty_or_repeated_posts(transport, jobs, total):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json={"jobs": jobs, "meta": {"total": total}})
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.is_last and len(page.postings) == total


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        (404, 1, "not_found"),
        (403, 1, "blocked"),
        (429, 2, "rate_limited"),
        (500, 2, "transient"),
        (302, 1, "permanent"),
        (0, 2, "transient"),
    ],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        if status == 0:
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(status, headers={"Retry-After": "0", "Location": "https://evil.test"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["boards-api.greenhouse.io"] * attempts


async def test_malformed_json(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"jobs":'))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant)


async def test_long_retry_after_defers_without_second_request(transport):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "120"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPStatusError):
            await connector.list_page(tenant)
        assert len(calls) == 1


def test_phase5a_stays_synthetic():
    result = default_extract_fn(
        {"payload": {"job_count": 2, "platform_key": "greenhouse"}, "attempts": 1}
    )
    assert result["jobs_found"] == 2 and result["sample_jobs"][0]["external_id"] == "synthetic-0"


async def test_retry_after_then_complete_page(transport, monkeypatch):
    replies = iter([
        httpx.Response(429, headers={"Retry-After": "1"}),
        httpx.Response(200, json={"jobs": [], "meta": {"total": 0}}),
    ])
    connector, tenant, client = transport(lambda request: next(replies))
    delays = []

    async def record_sleep(seconds):
        delays.append(seconds)

    monkeypatch.setattr(connector.context._retry_policy, "sleep", record_sleep)
    async with client:
        assert (await connector.list_page(tenant)).is_last
    assert delays == [1]


def _pay_listing(job):
    return {"jobs": [job], "meta": {"total": 1}}


async def test_detail_pay_transparency_maps_ranges(transport):
    from decimal import Decimal

    from jobindex.db.enums import SalaryPeriod
    from jobindex.normalize.salary import extract_salary

    listing = _pay_listing({"id": 10, "title": "Engineer"})
    detail = {
        "id": 10,
        "title": "Engineer",
        "pay_input_ranges": [
            {
                "min_cents": 15000000,
                "max_cents": 19000000,
                "currency_type": "USD",
                "title": "Annual Salary Range",
            }
        ],
    }
    calls = []

    def handle(request):
        calls.append(str(request.url))
        if request.url.path.endswith("/10"):
            assert request.url.params["pay_transparency"] == "true"
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.salary_raw is None
        enriched = await connector.fetch_detail(tenant, post)
        assert enriched.salary_raw == "150000-190000 USD per year"
        assert enriched.raw["pay_input_ranges"] == detail["pay_input_ranges"]
        salary = extract_salary(enriched.salary_raw, enriched.raw)
        assert (salary.salary_min, salary.salary_max) == (Decimal("150000"), Decimal("190000"))
        assert salary.salary_currency == "USD" and salary.salary_period is SalaryPeriod.YEAR
    assert calls[-1].endswith("/jobs/10?pay_transparency=true")


@pytest.mark.parametrize(
    "ranges,expected",
    [
        (
            [{"min_cents": 2550, "currency_type": "USD", "title": "Hourly Pay"}],
            "from 25.5 USD per hour",
        ),
        (
            [{"max_cents": 9000000, "currency_type": "EUR", "title": "Annual"}],
            "up to 90000 EUR per year",
        ),
        (
            [
                {"min_cents": 100, "max_cents": 200, "currency_type": "USD", "title": "Annual"},
                {"min_cents": 100, "max_cents": 200, "currency_type": "USD", "title": "Annual"},
            ],
            "1-2 USD per year",
        ),
        (
            [
                {
                    "min_cents": 15000000,
                    "max_cents": 19000000,
                    "currency_type": "USD",
                    "title": "Annual",
                },
                {
                    "min_cents": 9000000,
                    "max_cents": 11000000,
                    "currency_type": "EUR",
                    "title": "Annual",
                },
            ],
            "150000-190000 USD per year; 90000-110000 EUR per year",
        ),
        ([], None),
        ([{"currency_type": "USD", "title": "Annual"}], None),
    ],
)
async def test_detail_pay_range_mapping(transport, ranges, expected):
    listing = _pay_listing({"id": 10, "title": "Engineer"})
    detail = {"id": 10, "title": "Engineer", "pay_input_ranges": ranges}

    def handle(request):
        if request.url.path.endswith("/10"):
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        enriched = await connector.fetch_detail(tenant, post)
        assert enriched.salary_raw == expected


async def test_metadata_salary_skips_pay_transparency_and_wins(transport):
    listing = _pay_listing(
        {
            "id": 10,
            "title": "Engineer",
            "metadata": [{"name": "Salary Range", "value": "$150,000 - $190,000"}],
        }
    )
    detail = {
        "id": 10,
        "title": "Engineer",
        "pay_input_ranges": [
            {"min_cents": 100, "max_cents": 200, "currency_type": "EUR", "title": "Annual"}
        ],
    }
    calls = []

    def handle(request):
        calls.append(str(request.url))
        if request.url.path.endswith("/10"):
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.salary_raw == "$150,000 - $190,000"
        enriched = await connector.fetch_detail(tenant, post)
        assert enriched.salary_raw == "$150,000 - $190,000"
    assert calls[-1].endswith("/jobs/10")


@pytest.mark.parametrize(
    "ranges",
    [
        "nope",
        ["nope"],
        [{"min_cents": "150000"}],
        [{"min_cents": -1}],
        [{"min_cents": True}],
        [{"min_cents": 100, "currency_type": 7}],
    ],
)
async def test_malformed_pay_ranges_fail_detail(transport, ranges):
    listing = _pay_listing({"id": 10, "title": "Engineer"})
    detail = {"id": 10, "title": "Engineer", "pay_input_ranges": ranges}

    def handle(request):
        if request.url.path.endswith("/10"):
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError, match="pay"):
            await connector.fetch_detail(tenant, post)


async def test_detail_must_match_requested_post(transport):
    replies = iter([
        httpx.Response(200, content=(FIX / "beacon.json").read_bytes()),
        httpx.Response(200, json={"id": 20, "title": "Another post"}),
    ])
    connector, tenant, client = transport(lambda request: next(replies))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError, match="ID mismatch"):
            await connector.fetch_detail(tenant, post)
