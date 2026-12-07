"""Sanitized live-capture fixtures and MockTransport only. No network calls."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, RawPosting, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
    classify_error,
)
from jobindex.connectors.recruitee import RecruiteeConnector, RecruiteePosting, discover_tenant
from jobindex.db.enums import EmploymentType, RemoteStatus, SalaryPeriod, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "recruitee"
BASE = "https://vandebron.recruitee.com"


def _offer(**overrides):
    offer = {
        "id": 7,
        "title": "Engineer",
        "slug": "engineer",
        "careers_url": "https://acme.recruitee.com/o/engineer",
        "careers_apply_url": "https://acme.recruitee.com/o/engineer/c/new",
    }
    offer.update(overrides)
    return offer


@pytest.mark.parametrize(
    "url",
    [BASE, BASE + "/", BASE + "/o/senior-data-analyst", BASE + "/o/senior-data-analyst/"],
)
def test_discovery(url):
    assert discover_tenant(url) == discover_tenant(BASE)


@pytest.mark.parametrize(
    "url",
    [
        "https://recruitee.com",
        "https://api.recruitee.com",
        "https://www.recruitee.com",
        "https://a.b.recruitee.com",
        "http://vandebron.recruitee.com",
        "https://vandebron.recruitee.com.evil.test",
        "https://vandebron.recruitee.com@evil.test",
        "https://vandebron.recruitee.com:443",
        "https://vandebron.recruitee.com?x=1",
        "https://vandebron.recruitee.com#x",
        "https://vandebron.recruitee.com/api/offers/",
        "https://-vandebron.recruitee.com",
        "https://vandebron-.recruitee.com",
        "https://vande_bron.recruitee.com",
        "https://vandebron.recruitee.com/o/Bad_Slug",
    ],
)
def test_reject_unsafe_or_unknown_site(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, company="vandebron"):
        tenant = discover_tenant(f"https://{company}.recruitee.com")
        context = ConnectorContext(
            ConnectorConfig(
                "recruitee",
                tenant,
                "source-" + company,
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
        return RecruiteeConnector(context), tenant, client

    return setup


async def test_mapping_from_live_capture(transport):
    calls = []
    listing = json.loads((FIX / "vandebron.json").read_text())

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        return httpx.Response(200, json=listing)

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 2 and page.http_status == 200
        assert closure_eligible(connector.completeness)
        assert [p.external_id for p in page.postings] == ["2848612", "2828867"]
        post = page.postings[0]
        assert isinstance(post, RecruiteePosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "recruitee",
            "vandebron",
            "source-vandebron",
        )
        assert post.title == "Senior Data Analyst"
        # Custom-domain careers_url stays in raw; canonical source URL is
        # the tenant's recruitee.com posting page (URL-policy host).
        assert post.source_url == "https://vandebron.recruitee.com/o/senior-data-analyst"
        assert post.raw["careers_url"] == "https://werkenbij.vandebron.nl/o/senior-data-analyst"
        assert post.apply_urls == ("https://werkenbij.vandebron.nl/o/senior-data-analyst/c/new",)
        assert post.location_raw == "Amsterdam, Noord-Holland, Nederland"
        assert post.remote_raw == "hybrid"
        assert post.employment_type_raw == "fulltime_permanent"
        assert post.company_raw == "Vandebron"
        assert post.salary_raw is None
        assert post.posted_at_raw == "2026-12-02T10:49:23+00:00"
        assert post.updated_at_raw == "2026-12-04T09:17:17+00:00"
        assert post.raw == listing["offers"][0]
        assert "<h3>" not in post.description_html and "Who we are" in post.description_html
        paid = page.postings[1]
        assert paid.salary_raw == "EUR 2750 - EUR 2950 per month"
        # Detail is as-is: same object, no second request.
        assert await connector.fetch_detail(tenant, post) is post
    assert calls == ["https://vandebron.recruitee.com/api/offers/"]


async def test_onsite_salary_and_requirements_stay_in_raw(transport):
    listing = json.loads((FIX / "helloprint.json").read_text())
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=listing), "helloprint")
    async with client:
        page = await connector.list_page(tenant)
        post = page.postings[0]
        assert post.remote_raw == "onsite"
        assert post.salary_raw == "EUR 4000 - EUR 6000 per month"
        assert (
            post.source_url == "https://helloprint.recruitee.com/o/talent-acquisition-specialist-1"
        )
        assert post.raw["requirements"] and "What we are looking for" not in post.description_html
        # Currency+period without amounts is not salary evidence.
        assert page.postings[1].salary_raw is None


async def test_normalization_end_to_end(transport):
    listing = json.loads((FIX / "vandebron.json").read_text())
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=listing))
    async with client:
        page = await connector.list_page(tenant)
    first = normalize_posting(page.postings[0])
    assert first.remote_status is RemoteStatus.HYBRID
    assert first.employment_type is EmploymentType.FULL_TIME
    assert first.posted_at == datetime(2026, 12, 2, 10, 49, 23, tzinfo=UTC)
    assert first.company == "Vandebron"
    paid = normalize_posting(page.postings[1])
    assert (paid.salary_min, paid.salary_max) == (Decimal("2750"), Decimal("2950"))
    assert paid.salary_currency == "EUR" and paid.salary_period is SalaryPeriod.MONTH


async def test_empty_offers_is_complete(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes())
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


async def test_location_and_remote_fallbacks(transport):
    offers = [
        _offer(id=1, city="Berlin", state_name="Berlin", country="Germany"),
        _offer(
            id=2,
            locations=[{"city": "Paris", "state": "IDF", "country_code": "FR"}],
            remote=True,
            hybrid=True,
        ),
        _offer(id=3, remote=False, hybrid=False, on_site=False),
        _offer(id=4, careers_url=None, careers_apply_url=None),
    ]
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json={"offers": offers}), "acme"
    )
    async with client:
        page = await connector.list_page(tenant)
    assert page.postings[0].location_raw == "Berlin, Berlin, Germany"
    assert page.postings[1].location_raw == "Paris, IDF, FR"
    assert page.postings[1].remote_raw == "remote hybrid"
    assert page.postings[2].remote_raw is None
    assert page.postings[3].source_url == "https://acme.recruitee.com/o/engineer"
    assert page.postings[3].apply_urls == ()


@pytest.mark.parametrize(
    "salary,expected",
    [
        (
            {"min": 5000, "max": None, "currency": "EUR", "period": "month"},
            "from EUR 5000 per month",
        ),
        (
            {"min": None, "max": "6000", "currency": "eur", "period": "year"},
            "up to EUR 6000 per year",
        ),
        ({"min": 25.5, "max": 25.5, "currency": "USD", "period": "hour"}, "USD 25.5 per hour"),
        ({"min": "7000", "max": "5000", "currency": "GBP", "period": None}, "GBP 5000 - GBP 7000"),
        (
            {"min": 0, "max": "9000", "currency": "EUR", "period": "month"},
            "up to EUR 9000 per month",
        ),
        ({"min": None, "max": None, "currency": "EUR", "period": "month"}, None),
        (None, None),
    ],
)
async def test_salary_formatting(transport, salary, expected):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json={"offers": [_offer(salary=salary)]}), "acme"
    )
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.salary_raw == expected


async def test_identical_duplicate_deduped(transport):
    offer = _offer()
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json={"offers": [offer, dict(offer)]}), "acme"
    )
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 1 and page.total_expected == 1


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        {"offers": {}},
        {"offers": [{}]},
        {"offers": ["nope"]},
        {"offers": [_offer(id=0)]},
        {"offers": [_offer(id="7")]},
        {"offers": [_offer(id=True)]},
        {"offers": [_offer(title="  ")]},
        {"offers": [_offer(title=3)]},
        {"offers": [_offer(slug="Bad Slug")]},
        {"offers": [_offer(careers_url=None, slug=None)]},
        {"offers": [_offer(careers_apply_url="javascript:alert(1)")]},
        {"offers": [_offer(careers_url="https://user@evil.test/o/x")]},
        {"offers": [_offer(remote="yes")]},
        {"offers": [_offer(salary="EUR 5k")]},
        {"offers": [_offer(salary={"min": "lots", "currency": "EUR"})]},
        {"offers": [_offer(salary={"min": 5, "currency": "EURO"})]},
        {"offers": [_offer(salary={"min": 5, "currency": "EUR", "period": "per 2 weeks"})]},
        {"offers": [_offer(locations={"city": "Berlin"})]},
        {"offers": [_offer(description=42)]},
        {"offers": [_offer(), _offer(title="Other")]},
    ],
)
async def test_malformed_never_returns_closure_evidence(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data), "acme")
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_tenant_isolation_and_cursor(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json={"offers": [_offer()]}), "acme"
    )
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), "otherco"
    )
    async with client, other_client:
        [post] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="1")
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await connector.fetch_detail(
                tenant,
                RawPosting(
                    external_id="7",
                    title="Engineer",
                    source_url="https://acme.recruitee.com/o/engineer",
                    apply_urls=(),
                ),
            )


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
        assert calls == ["vandebron.recruitee.com"] * attempts


async def test_malformed_json(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"offers":'))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant)
