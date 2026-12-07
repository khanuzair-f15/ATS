"""Live-captured sanitized fixtures and MockTransport only. No public site calls."""

import json
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.ashby import AshbyConnector, AshbyPosting, discover_board
from jobindex.connectors.base import Connector, Tenant, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    RateLimitConfig,
    classify_error,
)

FIX = Path(__file__).parents[1] / "fixtures" / "ashby"
BASE = "https://jobs.ashbyhq.com/"
POSTING_ID = "7458d4e9-da2e-47bd-98cb-adfda43d42b2"


@pytest.mark.parametrize(
    "url",
    [
        BASE + "Ashby",
        BASE + "Ashby/",
        BASE + f"Ashby/{POSTING_ID}",
        BASE + f"Ashby/{POSTING_ID}/application",
    ],
)
def test_discovery(url):
    assert discover_board(url) == discover_board(BASE + "Ashby")


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "../x",
        BASE + "a%2Fb",
        BASE + "a#b",
        BASE + "a?redirect=x",
        BASE + "a\nb",
        "http://jobs.ashbyhq.com/a",
        "https://jobs.ashbyhq.com.evil.test/a",
        "https://jobs.ashbyhq.com@evil.test/a",
        "https://jobs.ashbyhq.com:443/a",
        "https://api.ashbyhq.com/posting-api/job-board/a",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, org="Ashby", config=None):
        tenant = Tenant(org, BASE + org, config=config or {})
        context = ConnectorContext(
            ConnectorConfig(
                "ashby",
                tenant,
                "source-" + org,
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
        return AshbyConnector(context), tenant, client

    return setup


async def test_mapping_and_detail(transport):
    calls = []
    board = json.loads((FIX / "board.json").read_text())

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        return httpx.Response(200, json=board)

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert closure_eligible(connector.completeness)
        # Four jobs in the payload; the isListed=false posting is excluded.
        assert page.total_expected == 3 and page.http_status == 200
        assert [p.external_id for p in page.postings] == [
            job["id"] for job in board["jobs"] if job["isListed"]
        ]

        post = page.postings[0]
        assert isinstance(post, AshbyPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "ashby",
            "Ashby",
            "source-Ashby",
        )
        assert post.title == "Engineering Manager - EU"
        assert post.source_url == f"https://jobs.ashbyhq.com/Ashby/{POSTING_ID}"
        assert post.apply_urls == (f"https://jobs.ashbyhq.com/Ashby/{POSTING_ID}/application",)
        assert post.location_raw == "Remote - European Union"
        assert post.employment_type_raw == "FullTime"
        assert post.remote_raw == "Remote"
        # Structured tier salary (one Salary component) wins over the
        # scrapeable summary "€150K - €250K".
        assert post.salary_raw == "150000-250000 EUR per year"
        assert post.posted_at_raw == "2024-03-04T14:29:08.532+00:00"
        assert post.updated_at_raw is None
        assert post.description_html == "Synthetic fixture description 1.<br>Build systems."
        assert post.raw == board["jobs"][0] and post.company_raw is None

        hybrid = page.postings[1]
        assert hybrid.remote_raw == "Hybrid" and hybrid.employment_type_raw == "PartTime"
        assert hybrid.salary_raw == "$40K - $55K" and hybrid.location_raw == "Austin, TX"

        onsite = page.postings[2]
        assert onsite.remote_raw == "OnSite" and onsite.employment_type_raw == "Contract"
        # shouldDisplayCompensationOnJobPostings=false hides the salary summary.
        assert onsite.salary_raw is None
        assert onsite.description_html == "Synthetic fixture description 3.<br>Onsite role."

        # Detail is the listing posting itself: no second request.
        assert await connector.fetch_detail(tenant, post) is post
    assert calls == ["https://api.ashbyhq.com/posting-api/job-board/Ashby?includeCompensation=true"]


async def test_company_raw_from_tenant_config(transport):
    board = json.loads((FIX / "board.json").read_text())
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json=board), config={"company_name": " Ashby, Inc. "}
    )
    async with client:
        page = await connector.list_page(tenant)
        assert {p.company_raw for p in page.postings} == {"Ashby, Inc."}


async def test_empty_board_is_complete(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "board_empty.json").read_bytes())
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.is_last and page.postings == () and page.total_expected == 0


async def test_board_isolation(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json={"apiVersion": "1", "jobs": []}), "otherco"
    )
    other, demo, other_client = transport(lambda r: pytest.fail("unexpected request"))
    async with client, other_client:
        assert (await connector.list_page(tenant)).postings == ()
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await other.list_page(demo, cursor="1")
        board = json.loads((FIX / "board.json").read_text())
        demo_connector, demo_tenant, demo_client = transport(
            lambda r: httpx.Response(200, json=board)
        )
        async with demo_client:
            post = (await demo_connector.list_page(demo_tenant)).postings[0]
            with pytest.raises(ValueError):
                await connector.fetch_detail(tenant, post)


def _job(**overrides):
    base = {
        "id": POSTING_ID,
        "title": "Engineer",
        "location": "Remote - US",
        "employmentType": "FullTime",
        "workplaceType": "Remote",
        "descriptionHtml": "<p>Build <b>systems</b></p><script>bad()</script>",
        "publishedAt": "2026-01-01T00:00:00.000+00:00",
        "isListed": True,
        "jobUrl": f"https://jobs.ashbyhq.com/Ashby/{POSTING_ID}",
        "applyUrl": f"https://jobs.ashbyhq.com/Ashby/{POSTING_ID}/application",
    }
    return {**base, **overrides}


def _board(jobs):
    return {"apiVersion": "1", "jobs": jobs}


async def test_minimal_posting_and_sanitized_description(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=_board([_job()])))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.description_html == "Build systems"
        assert post.posted_at_raw == "2026-01-01T00:00:00.000+00:00"
        assert post.salary_raw is None and post.company_raw is None


def _salary_component(**overrides):
    base = {
        "compensationType": "Salary",
        "interval": "1 YEAR",
        "currencyCode": "USD",
        "minValue": 120000,
        "maxValue": 150000,
    }
    return {**base, **overrides}


def _compensation(tiers, summary="$120K - $150K"):
    return {
        "scrapeableCompensationSalarySummary": summary,
        "compensationTiers": [{"components": components} for components in tiers],
    }


@pytest.mark.parametrize(
    "compensation,expected",
    [
        # Multiple Salary components (per-location tiers): summary fallback.
        (
            _compensation([[_salary_component()], [_salary_component(minValue=90000)]]),
            "$120K - $150K",
        ),
        # Single bound and hourly interval compose structured text.
        (
            _compensation([[_salary_component(minValue=25, maxValue=None, interval="1 HOUR")]]),
            "from 25 USD per hour",
        ),
        (
            _compensation([[_salary_component(minValue=None, interval="1 MONTH")]]),
            "up to 150000 USD per month",
        ),
        # Salary component without amounts carries no evidence: summary fallback.
        (
            _compensation([[_salary_component(minValue=None, maxValue=None)]]),
            "$120K - $150K",
        ),
        # Non-Salary components do not block the single Salary mapping.
        (
            _compensation(
                [
                    [
                        {"compensationType": "EquityPercentage", "interval": "NONE"},
                        _salary_component(),
                    ]
                ]
            ),
            "120000-150000 USD per year",
        ),
        # Unknown interval: amounts and currency still compose, period omitted.
        (
            _compensation([[_salary_component(interval="NONE")]]),
            "120000-150000 USD",
        ),
    ],
)
async def test_structured_tier_salary_preference(transport, compensation, expected):
    job = _job(
        shouldDisplayCompensationOnJobPostings=True, compensation=compensation
    )
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=_board([job])))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.salary_raw == expected


async def test_display_suppression_hides_structured_tiers(transport):
    job = _job(
        shouldDisplayCompensationOnJobPostings=False,
        compensation=_compensation([[_salary_component()]]),
    )
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=_board([job])))
    async with client:
        [post] = (await connector.list_page(tenant)).postings
        assert post.salary_raw is None


async def test_unlisted_postings_excluded(transport):
    jobs = [
        _job(),
        _job(
            id="99999999-8888-4777-8666-555555555555",
            isListed=False,
            jobUrl="https://jobs.ashbyhq.com/Ashby/99999999-8888-4777-8666-555555555555",
            applyUrl="https://jobs.ashbyhq.com/Ashby/99999999-8888-4777-8666-555555555555/application",
        ),
    ]
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=_board(jobs)))
    async with client:
        page = await connector.list_page(tenant)
        assert [p.external_id for p in page.postings] == [POSTING_ID]
        assert page.total_expected == 1


async def test_repeated_identical_postings_dedupe(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json=_board([_job(), _job()]))
    )
    async with client:
        page = await connector.list_page(tenant)
        assert len(page.postings) == 1 and page.total_expected == 1


@pytest.mark.parametrize(
    "data",
    [
        [],
        {},
        {"apiVersion": "1"},
        {"jobs": {}},
        {"jobs": ["nope"]},
        _board([_job(id="")]),
        _board([_job(id=42)]),
        _board([_job(id="has space")]),
        _board([_job(title="  ")]),
        _board([_job(jobUrl=None)]),
        _board([_job(jobUrl="https://evil.test/Ashby/" + POSTING_ID)]),
        _board([_job(jobUrl="https://jobs.ashbyhq.com.evil.test/Ashby/" + POSTING_ID)]),
        _board([_job(jobUrl="https://jobs.ashbyhq.com/otherco/" + POSTING_ID)]),
        _board([_job(jobUrl="https://jobs.ashbyhq.com/Ashby/different-id")]),
        _board([_job(jobUrl="http://jobs.ashbyhq.com/Ashby/" + POSTING_ID)]),
        _board([_job(applyUrl="javascript:alert(1)")]),
        _board([_job(applyUrl=f"https://jobs.ashbyhq.com/Ashby/{POSTING_ID}/apply")]),
        _board([_job(location=7)]),
        _board([_job(employmentType=7)]),
        _board([_job(workplaceType=7)]),
        _board([_job(publishedAt=7)]),
        _board([_job(isListed="yes")]),
        _board([_job(compensation="$40K - $55K")]),
        _board([_job(compensation={"scrapeableCompensationSalarySummary": 42})]),
        _board([_job(compensation={"compensationTiers": "nope"})]),
        _board([_job(compensation={"compensationTiers": ["nope"]})]),
        _board([_job(compensation={"compensationTiers": [{"components": ["nope"]}]})]),
        _board([_job(compensation=_compensation([[{"compensationType": 7}]]))]),
        _board([_job(compensation=_compensation([[_salary_component(minValue="120k")]]))]),
        _board([_job(compensation=_compensation([[_salary_component(minValue=-1)]]))]),
        _board([_job(compensation=_compensation([[_salary_component(currencyCode=7)]]))]),
        _board(
            [
                _job(
                    shouldDisplayCompensationOnJobPostings="yes",
                    compensation={"scrapeableCompensationSalarySummary": "$1"},
                )
            ]
        ),
        _board([_job(), _job(title="Different title")]),
    ],
)
async def test_malformed_never_returns_closure_evidence(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ValueError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_malformed_fixture(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "board_malformed.json").read_bytes())
    )
    async with client:
        with pytest.raises(ValueError, match="compensation"):
            await connector.list_page(tenant)


async def test_malformed_json(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"jobs":'))
    async with client:
        with pytest.raises(ValueError, match="JSON"):
            await connector.list_page(tenant)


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
        assert calls == ["api.ashbyhq.com"] * attempts
