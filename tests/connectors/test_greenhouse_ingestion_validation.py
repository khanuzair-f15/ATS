"""Validate the ingestion boundary offline using actual Greenhouse connector output."""

from dataclasses import replace
from uuid import uuid4

import httpx
import pytest

from jobindex.connectors.base import ListingPage
from jobindex.connectors.context import ConnectorConfig, ConnectorContext, RateLimitConfig
from jobindex.connectors.greenhouse import GreenhouseConnector, InvalidListing, discover_board
from jobindex.db.enums import ErrorClass, FetchOutcome
from jobindex.db.greenhouse_ingestion import DETAIL_BUDGET, _validate, assess_greenhouse_listing
from jobindex.db.models import FetchRun, Source


@pytest.fixture
def board():
    source = Source(id=uuid4(), tenant_key="atlas")
    tenant = discover_board("https://boards.greenhouse.io/atlas")
    connector = GreenhouseConnector(
        ConnectorContext(ConnectorConfig("greenhouse", tenant, str(source.id)))
    )
    return source, tenant, connector


async def test_invalid_listing_reports_observed_identity_and_rejection_counts(board, monkeypatch):
    _, tenant, connector = board
    body = {
        "meta": {"total": 2},
        "jobs": [
            {"id": 19, "title": "One"},
            {"id": 19, "title": "Two"},
            {"id": 20, "title": None},
            {},
        ],
    }
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        monkeypatch.setattr(connector.context, "_client", client)
        with pytest.raises(InvalidListing) as e:
            await connector.list_page(tenant)
        assert (e.value.discovered, e.value.rejected) == (2, 3)


@pytest.mark.parametrize(
    "overrides",
    [
        {"tenant_key": "other"},
        {"source_id": str(uuid4())},
        {"platform_key": "other"},
        {"external_id": "07"},
        {"posted_at_raw": "2025-01-02"},
        {"raw": {"id": 7, "bad": "\x00"}},
    ],
)
def test_reject_invalid_normalized_identity_or_data(board, overrides):
    source, tenant, connector = board
    post = connector._posting({"id": 7, "title": "Example"}, tenant.tenant_key)
    posts, rejected = _validate(
        ListingPage((post, replace(post, **overrides)), is_last=True), source
    )
    assert posts == {"7": post} and rejected == 1


def _assess_setup(monkeypatch, handler, jobs):
    source = Source(id=uuid4(), tenant_key="atlas", expected_min_jobs=0)
    tenant = discover_board("https://boards.greenhouse.io/atlas")
    context = ConnectorContext(
        ConnectorConfig(
            "greenhouse",
            tenant,
            str(source.id),
            max_attempts=1,
            rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
            retry_base_wait=0,
            retry_max_wait=1,
            retry_jitter=0,
        )
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(context, "_client", client)
    run = FetchRun(id=uuid4(), source_id=source.id)
    return source, GreenhouseConnector(context), run, client


async def test_assess_enriches_missing_salary_within_budget(monkeypatch):
    jobs = [{"id": 100 + i, "title": f"Role {i}"} for i in range(DETAIL_BUDGET + 5)]
    jobs.append(
        {
            "id": 999,
            "title": "Paid",
            "metadata": [{"name": "Salary", "value": "$10k"}],
        }
    )
    detail_calls = []

    def handle(request):
        if request.url.path == "/v1/boards/atlas/jobs":
            return httpx.Response(200, json={"jobs": jobs, "meta": {"total": len(jobs)}})
        detail_calls.append(str(request.url))
        job_id = int(request.url.path.rsplit("/", 1)[1])
        return httpx.Response(
            200,
            json={
                "id": job_id,
                "title": f"Role {job_id - 100}",
                "pay_input_ranges": [
                    {
                        "min_cents": 12000000,
                        "max_cents": 14000000,
                        "currency_type": "USD",
                        "title": "Annual Salary Range",
                    }
                ],
            },
        )

    source, connector, run, client = _assess_setup(monkeypatch, handle, jobs)
    async with client:
        posts = await assess_greenhouse_listing(connector, source, run)
    assert run.listing_complete and run.outcome is FetchOutcome.SUCCESS
    assert run.error_class is ErrorClass.NONE
    # Bounded: only the first DETAIL_BUDGET salary-lacking postings are
    # enriched; the metadata-paid posting never triggers a detail call.
    assert len(detail_calls) == DETAIL_BUDGET
    assert all("pay_transparency=true" in url for url in detail_calls)
    enriched = [p for p in posts.values() if p.salary_raw == "120000-140000 USD per year"]
    assert len(enriched) == DETAIL_BUDGET
    assert posts["999"].salary_raw == "$10k"
    assert sum(1 for p in posts.values() if p.salary_raw is None) == 5


async def test_assess_detail_failure_keeps_listing_posting(monkeypatch):
    jobs = [{"id": 10, "title": "Engineer"}]

    def handle(request):
        if request.url.path == "/v1/boards/atlas/jobs":
            return httpx.Response(200, json={"jobs": jobs, "meta": {"total": 1}})
        return httpx.Response(500)

    source, connector, run, client = _assess_setup(monkeypatch, handle, jobs)
    async with client:
        posts = await assess_greenhouse_listing(connector, source, run)
    assert run.listing_complete and run.outcome is FetchOutcome.SUCCESS
    assert posts["10"].salary_raw is None and posts["10"].title == "Engineer"


def test_literal_backslash_escape_is_valid_posting_text(board):
    source, tenant, connector = board
    post = connector._posting({"id": 7, "title": r"Explain \u0000 escapes"}, tenant.tenant_key)
    assert _validate(ListingPage((post, post), is_last=True), source) == ({"7": post}, 0)
