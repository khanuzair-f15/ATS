"""Parametrized DB ingestion tests for the Wave 1a connectors.

Each of the 15 Wave 1a platforms (JI-PROMPT-2026-12-08-03) is driven
through ``jobindex.db.ingestion.ingest_listing`` on the disposable
PostgreSQL database with its real connector and an ``httpx.MockTransport``
serving the family's sanitized fixtures. Two cases per platform:

1. Full run: the complete fixture listing persists (exact job count),
   records a fetch_run, and reports ``listing_complete`` True for
   FULL-oracle platforms and False for the WINDOWED ones (hibob,
   gemcom). The three multi-instance board engines (wpjobmanager,
   jobkit, ejobsitesoftwarecom) first prove the default fail-closed
   behaviour (every posting rejected with ``no_url_policy``, nothing
   persisted, nothing closed), then persist once a tenant-host policy
   is registered the way the future ingestion template will.
2. Incomplete run closes nothing: after a successful full run, a
   failing or count-mismatched upstream (HTTP 500 mid-listing, or the
   family's mismatch fixture where one exists) leaves every job OPEN
   with ``jobs_closed == 0`` and ``listing_complete`` False.

Detail routes reuse the family's single detail fixture, templated
in-handler to the requested posting id where the connector verifies
detail identity (no new fixture files).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import select

from jobindex.connectors.adp import discover_account
from jobindex.connectors.applicantpro import discover_tenant as applicantpro_discover
from jobindex.connectors.bamboohr import discover_tenant as bamboohr_discover
from jobindex.connectors.base import Tenant
from jobindex.connectors.context import ConnectorConfig, ConnectorContext, RateLimitConfig
from jobindex.connectors.eightfold import discover_careers
from jobindex.connectors.ejobsite import discover_board as ejobsite_discover
from jobindex.connectors.gem import discover_board as gem_discover
from jobindex.connectors.hibob import discover_tenant as hibob_discover
from jobindex.connectors.hirehive import discover_tenant as hirehive_discover
from jobindex.connectors.isolvedhire import discover_tenant as isolvedhire_discover
from jobindex.connectors.jobkit import discover_board as jobkit_discover
from jobindex.connectors.join import discover_company
from jobindex.connectors.polymer import discover_board as polymer_discover
from jobindex.connectors.registry import get_connector
from jobindex.connectors.rippling import discover_board as rippling_discover
from jobindex.connectors.trakstar import discover_tenant as trakstar_discover
from jobindex.connectors.wpjobmanager import discover_board as wpjobmanager_discover
from jobindex.db.enums import (
    CoverageState,
    FetchOutcome,
    JobStatus,
    PlatformClass,
    TenantStatus,
)
from jobindex.db.ingestion import ingest_listing, validate_posting
from jobindex.db.models import FetchRun, Job, JobOccurrence, Platform, Source
from jobindex.db.search import build_source_url_policies, source_key_for
from jobindex.db.url_policies import PLATFORM_URL_POLICIES, resolve_url_policy
from jobindex.db.url_security import validate_source_url

pytestmark = pytest.mark.db

FIX = Path(__file__).parents[1] / "fixtures"

Handler = Callable[[httpx.Request], httpx.Response]


def _load(platform: str, name: str):
    return json.loads((FIX / platform / name).read_text())


def _raw(platform: str, name: str) -> bytes:
    return (FIX / platform / name).read_bytes()


def _always_500(request: httpx.Request) -> httpx.Response:
    return httpx.Response(500, headers={"Retry-After": "0"})


# ---------------------------------------------------------------------------
# Per-platform MockTransport handlers (full listing + incomplete upstream)
# ---------------------------------------------------------------------------


def _bamboohr_full() -> Handler:
    listing = _load("bamboohr", "listing.json")

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/detail"):
            job_id = request.url.path.split("/")[-2]
            detail = copy.deepcopy(_load("bamboohr", "detail.json"))
            detail["result"]["jobOpening"]["jobOpeningShareUrl"] = (
                f"https://flyio.bamboohr.com/careers/{job_id}"
            )
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=listing)

    return handle


def _rippling_full() -> Handler:
    pages = {0: _load("rippling", "listing_page0.json"), 1: _load("rippling", "listing_page1.json")}

    def handle(request: httpx.Request) -> httpx.Response:
        if "/v1/" in request.url.path:
            job_id = request.url.path.rsplit("/", 1)[-1]
            detail = copy.deepcopy(_load("rippling", "detail.json"))
            detail["uuid"] = job_id
            detail["url"] = f"https://ats.rippling.com/rippling/jobs/{job_id}"
            return httpx.Response(200, json=detail)
        return httpx.Response(200, json=pages[int(request.url.params["page"])])

    return handle


def _rippling_incomplete() -> Handler:
    full = _rippling_full()

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("page") == "1":
            return _always_500(request)
        return full(request)

    return handle


def _hibob_full() -> Handler:
    listing = _load("hibob", "listing.json")
    return lambda request: httpx.Response(200, json=listing)


def _gem_full(count: str = "graphql_count_3.json") -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://api.gem.com/job_board/v0/gem/job_posts/":
            return httpx.Response(200, content=_raw("gemcom", "gem_board.json"))
        operations = json.loads(request.content)
        body = {
            "JobBoardExternal": "graphql_board.json",
            "JobBoardList": count,
            "ExternalJobPosting": "graphql_detail.json",
        }[operations[0]["operationName"]]
        return httpx.Response(200, content=_raw("gemcom", body))

    return handle


def _eightfold_row(job_id: int) -> dict:
    return {
        "id": job_id,
        "name": f"Role {job_id}",
        "locations": ["Sunnyvale, CA, USA"],
        "t_create": 1796515200,
        "work_location_option": "remote",
        "canonicalPositionUrl": f"https://netapp.eightfold.ai/careers/job/{job_id}",
    }


def _eightfold_full(fail_start: int | None = None) -> Handler:
    pages = {
        0: ([_eightfold_row(1000 + i) for i in range(10)], 25),
        10: ([_eightfold_row(1010 + i) for i in range(10)], 25),
        20: ([_eightfold_row(1020 + i) for i in range(5)], 25),
    }

    def handle(request: httpx.Request) -> httpx.Response:
        parts = urlsplit(str(request.url))
        if parts.path.startswith("/api/apply/v2/jobs/"):
            detail = copy.deepcopy(_load("eightfoldai", "detail_v2.json"))
            detail["id"] = int(parts.path.rsplit("/", 1)[-1])
            return httpx.Response(200, json=detail)
        start = int(parse_qs(parts.query)["start"][0])
        if start == fail_start:
            return _always_500(request)
        rows, count = pages[start]
        return httpx.Response(
            200,
            json={"positions": rows, "count": count, "branding": {"companyName": "NetApp"}},
        )

    return handle


def _hirehive_full(fail_page: int | None = None) -> Handler:
    pages = {n: _load("hirehive", f"page{n}.json") for n in (1, 2, 3)}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/job_QxZUlo"):
            return httpx.Response(200, json=_load("hirehive", "detail.json"))
        page = int(request.url.params["page"])
        if page == fail_page:
            return _always_500(request)
        return httpx.Response(200, json=pages[page])

    return handle


def _polymer_full(fail_page: int | None = None) -> Handler:
    pages = {1: _load("polymer", "page1.json"), 2: _load("polymer", "page2.json")}

    def handle(request: httpx.Request) -> httpx.Response:
        if "/jobs/" in request.url.path:
            job_id = int(request.url.path.rsplit("/", 1)[-1])
            detail = copy.deepcopy(_load("polymer", "detail.json"))
            detail["id"] = job_id
            detail["job_id"] = job_id
            detail["job_post_url"] = f"https://jobs.polymer.co/fleet-robotics/{job_id}"
            if detail.get("job_application_description_url"):
                detail["job_application_description_url"] = detail[
                    "job_application_description_url"
                ].replace("36077", str(job_id))
            return httpx.Response(200, json=detail)
        page = int(request.url.params["page"])
        if page == fail_page:
            return _always_500(request)
        return httpx.Response(200, json=pages[page])

    return handle


def _trakstar_full(fail_offset: int | None = None) -> Handler:
    pages = {
        0: _load("trakstar", "page1.json"),
        2: _load("trakstar", "page2.json"),
        4: _load("trakstar", "page3.json"),
    }

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v1/openings/"):
            job_id = request.url.path.split("/")[3]
            detail = copy.deepcopy(_load("trakstar", "detail.json"))
            detail["id"] = job_id
            detail["hosted_url"] = f"https://demoaccount.hire.trakstar.com/jobs/{job_id}/"
            return httpx.Response(200, json=detail)
        offset = int(request.url.params["offset"])
        if offset == fail_offset:
            return _always_500(request)
        return httpx.Response(200, json=pages[offset])

    return handle


def _wpjobmanager_full(listing_status: int = 200) -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/wp-json/":
            return httpx.Response(200, content=_raw("wpjobmanager", "probe_index.json"))
        if path == "/wp-json/wp/v2/job-types":
            return httpx.Response(200, content=_raw("wpjobmanager", "land8_terms.json"))
        if path == "/wp-json/wp/v2/job-listings":
            if listing_status != 200:
                return _always_500(request)
            return httpx.Response(
                200,
                json=_load("wpjobmanager", "land8_listing.json"),
                headers={"X-WP-Total": "2", "X-WP-TotalPages": "1"},
            )
        if path.startswith("/wp-json/wp/v2/job-listings/"):
            return httpx.Response(200, content=_raw("wpjobmanager", "land8_detail.json"))
        return httpx.Response(404, content=_raw("wpjobmanager", "rest_no_route.json"))

    return handle


def _jobkit_full(sitemap_status: int = 200) -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/jobs.json":
            return httpx.Response(200, content=_raw("jobkit", "jobs.json"))
        if path == "/sitemap.xml":
            if sitemap_status != 200:
                return _always_500(request)
            return httpx.Response(200, content=_raw("jobkit", "sitemap.xml"))
        if path.startswith("/jobs/") and path.endswith(".json"):
            detail = FIX / "jobkit" / f"detail_{path[len('/jobs/') : -len('.json')]}.json"
            if detail.exists():
                return httpx.Response(200, content=detail.read_bytes())
        return httpx.Response(404)

    return handle


def _ejobsite_full(pages: dict[int, str] | None = None) -> Handler:
    pages = pages or {0: "search_all.xml", 3: "search_probe_empty.xml"}

    def handle(request: httpx.Request) -> httpx.Response:
        form = parse_qs(request.content.decode())
        return httpx.Response(
            200, content=_raw("ejobsitesoftwarecom", pages[int(form["start_index"][0])])
        )

    return handle


def _applicantpro_full(listing: str = "listing.json") -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        query = f"?{request.url.query.decode()}" if request.url.query else ""
        if path == "/jobs/":
            return httpx.Response(200, content=_raw("applicantpro", "board.html"))
        if path + query == "/core/jobs/7065?getParams=%7B%7D":
            return httpx.Response(200, json=_load("applicantpro", listing))
        if path == "/job_site_map.xml":
            return httpx.Response(200, content=_raw("applicantpro", "sitemap.xml"))
        if "/job-details" in path:
            detail = copy.deepcopy(_load("applicantpro", "detail_4242640.json"))
            detail["data"]["id"] = int(path.split("/")[-2])
            return httpx.Response(200, json=detail)
        return httpx.Response(404)

    return handle


def _isolvedhire_full(listing: str = "listing.json") -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        query = f"?{request.url.query.decode()}" if request.url.query else ""
        if path == "/jobs/":
            return httpx.Response(200, content=_raw("isolvedhire", "board.html"))
        if path + query == "/core/jobs/424?getParams=%7B%7D":
            return httpx.Response(200, json=_load("isolvedhire", listing))
        if path == "/sitemap.xml":
            return httpx.Response(200, content=_raw("isolvedhire", "sitemap.xml"))
        if "/job-details" in path:
            detail = copy.deepcopy(_load("isolvedhire", "detail_1902333.json"))
            detail["data"]["id"] = int(path.split("/")[-2])
            return httpx.Response(200, json=detail)
        return httpx.Response(404)

    return handle


def _joincom_full(page: str = "listing.json") -> Handler:
    listing_ids = {
        item["idParam"]: item["id"]
        for item in _load("joincom", "listing.json")["data"]["publicJobs"]["items"]
    }

    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json=_load("joincom", page))
        path = request.url.path
        if path == "/companies/saxenhammer-co1":
            return httpx.Response(200, content=_raw("joincom", "company_page.html"))
        if path.startswith("/companies/saxenhammer-co1/"):
            id_param = path.rsplit("/", 1)[-1]
            html = _raw("joincom", "detail_page.html").replace(
                b"17010212-analyst-m-und-a-m-w-d", id_param.encode()
            )
            html = html.replace(b"15030769", str(listing_ids[id_param]).encode())
            return httpx.Response(200, content=html)
        return httpx.Response(404)

    return handle


_ADP_CID = "30b34f46-a9ae-44f4-935d-50f363bbe971"
_ADP_API = (
    "https://workforcenow.adp.com/mascsr/default/careercenter"
    "/public/events/staffing/v1/job-requisitions"
)
_ADP_ENTRY = (
    "https://workforcenow.adp.com/mascsr/default/mdf/recruitment"
    f"/recruitment.html?cid={_ADP_CID}&ccId=19000101_000001&lang=en_US"
)


def _adp_full(drift: bool = False) -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(_ADP_API + "/"):
            detail = copy.deepcopy(_load("adp", "detail.json"))
            detail["itemID"] = urlsplit(url).path.rsplit("/", 1)[-1]
            return httpx.Response(200, json=detail)
        skip = int(parse_qs(urlsplit(url).query)["$skip"][0])
        pages = {
            0: _load("adp", "listing_page1.json"),
            2: copy.deepcopy(_load("adp", "listing_page2.json")),
        }
        if drift:
            pages[2]["meta"]["totalNumber"] = 4
        return httpx.Response(200, json=pages[skip])

    return handle


# ---------------------------------------------------------------------------
# Case table
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Case:
    platform: str
    tenant: Tenant
    source_id: str
    expected_jobs: int
    listing_complete: bool
    detail_succeeded: int
    full_handler: Callable[[], Handler]
    incomplete_handler: Callable[[], Handler]
    incomplete_outcome: FetchOutcome
    board_host: str | None = None


CASES = [
    Case(
        platform="bamboohr",
        tenant=bamboohr_discover("https://flyio.bamboohr.com/careers"),
        source_id="source-flyio",
        expected_jobs=9,
        listing_complete=True,
        detail_succeeded=9,
        full_handler=_bamboohr_full,
        incomplete_handler=lambda: _always_500,
        incomplete_outcome=FetchOutcome.FAILURE,
    ),
    Case(
        platform="rippling",
        tenant=rippling_discover("https://ats.rippling.com/rippling/jobs"),
        source_id="source-rippling",
        expected_jobs=3,
        listing_complete=True,
        detail_succeeded=3,
        full_handler=_rippling_full,
        incomplete_handler=_rippling_incomplete,
        incomplete_outcome=FetchOutcome.PARTIAL,
    ),
    Case(
        platform="hibob",
        tenant=hibob_discover("https://iren.careers.hibob.com/jobs"),
        source_id="source-iren",
        expected_jobs=2,
        listing_complete=False,  # WINDOWED: no count oracle
        detail_succeeded=0,
        full_handler=_hibob_full,
        incomplete_handler=lambda: _always_500,
        incomplete_outcome=FetchOutcome.FAILURE,
    ),
    Case(
        platform="gemcom",
        tenant=gem_discover("https://jobs.gem.com/gem"),
        source_id="source-gem",
        expected_jobs=3,
        listing_complete=False,  # WINDOWED: PARTIAL oracle, never closes
        detail_succeeded=0,
        full_handler=lambda: _gem_full(),
        # Family count-mismatch fixture: REST 3 vs GraphQL count 2.
        incomplete_handler=lambda: _gem_full(count="graphql_count_2.json"),
        incomplete_outcome=FetchOutcome.PARTIAL,
    ),
    Case(
        platform="eightfoldai",
        tenant=discover_careers("https://netapp.eightfold.ai/careers"),
        source_id="source-netapp.eightfold.ai",
        expected_jobs=25,
        listing_complete=True,
        detail_succeeded=20,  # DEFAULT_DETAIL_BUDGET caps 25 eligible at 20
        full_handler=lambda: _eightfold_full(),
        incomplete_handler=lambda: _eightfold_full(fail_start=10),
        incomplete_outcome=FetchOutcome.PARTIAL,
    ),
    Case(
        platform="hirehive",
        tenant=hirehive_discover("https://hirehive-testing-account.hirehive.com"),
        source_id="source-hirehive-testing-account",
        expected_jobs=5,
        listing_complete=True,
        detail_succeeded=0,
        full_handler=lambda: _hirehive_full(),
        incomplete_handler=lambda: _hirehive_full(fail_page=2),
        incomplete_outcome=FetchOutcome.PARTIAL,
    ),
    Case(
        platform="polymer",
        tenant=polymer_discover("https://jobs.polymer.co/fleet-robotics"),
        source_id="source-fleet-robotics",
        expected_jobs=3,
        listing_complete=True,
        detail_succeeded=3,
        full_handler=lambda: _polymer_full(),
        incomplete_handler=lambda: _polymer_full(fail_page=2),
        incomplete_outcome=FetchOutcome.PARTIAL,
    ),
    Case(
        platform="trakstar",
        tenant=trakstar_discover("https://demoaccount.hire.trakstar.com"),
        source_id="source-demoaccount",
        expected_jobs=5,
        listing_complete=True,
        detail_succeeded=2,
        full_handler=lambda: _trakstar_full(),
        incomplete_handler=lambda: _trakstar_full(fail_offset=2),
        incomplete_outcome=FetchOutcome.PARTIAL,
    ),
    Case(
        platform="wpjobmanager",
        tenant=wpjobmanager_discover("https://land8.com/"),
        source_id="source-land8.com",
        expected_jobs=2,
        listing_complete=True,
        detail_succeeded=0,
        full_handler=lambda: _wpjobmanager_full(),
        incomplete_handler=lambda: _wpjobmanager_full(listing_status=500),
        incomplete_outcome=FetchOutcome.FAILURE,
        board_host="land8.com",
    ),
    Case(
        platform="jobkit",
        tenant=jobkit_discover("https://jobs.rubyonrails.org/"),
        source_id="source-jobs.rubyonrails.org",
        expected_jobs=2,
        listing_complete=True,
        detail_succeeded=0,
        full_handler=lambda: _jobkit_full(),
        incomplete_handler=lambda: _jobkit_full(sitemap_status=500),
        incomplete_outcome=FetchOutcome.FAILURE,
        board_host="jobs.rubyonrails.org",
    ),
    Case(
        platform="ejobsitesoftwarecom",
        tenant=ejobsite_discover("https://ejobsitesoftware.com/jobboard_demo/app/"),
        source_id="source-ejobsitesoftware.com",
        expected_jobs=3,
        listing_complete=True,
        detail_succeeded=0,
        full_handler=lambda: _ejobsite_full(),
        # Family short-collection fixtures: empty page before the total.
        incomplete_handler=lambda: _ejobsite_full(
            {0: "search_short.xml", 2: "search_probe_short.xml"}
        ),
        incomplete_outcome=FetchOutcome.FAILURE,
        board_host="ejobsitesoftware.com",
    ),
    Case(
        platform="applicantpro",
        tenant=applicantpro_discover("https://skullcandy.applicantpro.com/jobs/"),
        source_id="source-skullcandy",
        expected_jobs=2,
        listing_complete=True,
        detail_succeeded=2,
        full_handler=lambda: _applicantpro_full(),
        # Family shortfall fixtures: listing_short cannot reconcile.
        incomplete_handler=lambda: _applicantpro_full(listing="listing_short.json"),
        incomplete_outcome=FetchOutcome.FAILURE,
    ),
    Case(
        platform="isolvedhire",
        tenant=isolvedhire_discover("https://isolved.isolvedhire.com/jobs/"),
        source_id="source-isolved",
        expected_jobs=6,
        listing_complete=True,
        detail_succeeded=6,
        full_handler=lambda: _isolvedhire_full(),
        incomplete_handler=lambda: _isolvedhire_full(listing="listing_short.json"),
        incomplete_outcome=FetchOutcome.FAILURE,
    ),
    Case(
        platform="joincom",
        tenant=discover_company("https://join.com/companies/saxenhammer-co1"),
        source_id="source-saxenhammer-co1",
        expected_jobs=3,
        listing_complete=True,
        detail_succeeded=3,
        full_handler=lambda: _joincom_full(),
        incomplete_handler=lambda: _joincom_full(page="graphql_errors.json"),
        incomplete_outcome=FetchOutcome.FAILURE,
    ),
    Case(
        platform="adp",
        tenant=discover_account(_ADP_ENTRY),
        source_id=f"source-{_ADP_CID}",
        expected_jobs=3,
        listing_complete=True,
        detail_succeeded=3,
        full_handler=lambda: _adp_full(),
        # Family paging-drift case: totalNumber changes across pages.
        incomplete_handler=lambda: _adp_full(drift=True),
        incomplete_outcome=FetchOutcome.PARTIAL,
    ),
]

BOARD_PLATFORMS = tuple(case.platform for case in CASES if case.board_host)
# Collect-time filter: S1 asserts skipped == 0, so board-only tests
# parametrize over board cases instead of skipping at runtime.
BOARD_CASES = [case for case in CASES if case.board_host is not None]


@pytest.fixture(autouse=True)
def _reset_board_policies():
    """Board engines ship without a platform policy; never leak one."""
    yield
    for platform in BOARD_PLATFORMS:
        PLATFORM_URL_POLICIES.pop(platform, None)


def _build_connector(monkeypatch: pytest.MonkeyPatch, case: Case, handler: Handler):
    context = ConnectorContext(
        ConnectorConfig(
            case.platform,
            case.tenant,
            case.source_id,
            max_attempts=2,
            rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
            retry_base_wait=0,
            retry_max_wait=1,
            retry_jitter=0,
        )
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)
    monkeypatch.setattr(context, "_client", client)
    return get_connector(case.platform, context), client


async def _make_source(
    session, case: Case, transport, tenant_status: TenantStatus = TenantStatus.VALIDATED
) -> Source:
    existing = await session.get(Platform, case.platform)
    if existing is None:
        session.add(
            Platform(
                key=case.platform,
                display_name=case.platform,
                family="ats",
                platform_class=PlatformClass.C1,
                wave="S3",
                transport=transport,
                auth_kind="none",
                coverage_state=CoverageState.IMPLEMENTED,
                coverage_reason="test",
                notes="test",
            )
        )
        await session.flush()
    source = Source(
        platform_key=case.platform,
        tenant_key=case.tenant.tenant_key,
        display_name=case.tenant.tenant_key,
        entry_url=case.tenant.entry_url,
        transport_class=transport,
        connector=case.platform,
        tenant_status=tenant_status,
        enabled=True,
    )
    session.add(source)
    await session.flush()
    return source


async def _ingest(db_session, monkeypatch, case: Case, source: Source, handler: Handler):
    connector, client = _build_connector(monkeypatch, case, handler)
    async with client:
        return await ingest_listing(
            db_session, source=source, connector=connector, tenant=case.tenant
        )


async def _jobs(db_session, source: Source) -> list[Job]:
    return list(await db_session.scalars(select(Job).where(Job.origin_source_id == source.id)))


async def _occurrences(db_session, source: Source) -> list[JobOccurrence]:
    return list(
        await db_session.scalars(select(JobOccurrence).where(JobOccurrence.source_id == source.id))
    )


# ---------------------------------------------------------------------------
# Case 1: full run persists
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES, ids=[case.platform for case in CASES])
async def test_full_run_persists(db_session, monkeypatch, case: Case):
    connector, _client = _build_connector(monkeypatch, case, case.full_handler())
    source = await _make_source(db_session, case, connector.transport)

    if case.board_host is not None:
        # DEP-D-2026-12-08-01: production resolution derives the
        # exact-host policy from the validated entry_url — no
        # test-registered policy. Fail-closed is proven against an
        # unvalidated (CANDIDATE) tenant: resolution returns None and
        # every posting rejects no_url_policy.
        PLATFORM_URL_POLICIES.pop(case.platform, None)
        assert resolve_url_policy(
            case.platform,
            case.tenant.tenant_key,
            case.tenant.entry_url,
            tenant_validated=True,
        ) is not None
        source.tenant_status = TenantStatus.CANDIDATE
        await db_session.flush()
        blocked = await _ingest(db_session, monkeypatch, case, source, case.full_handler())
        assert blocked.jobs_found == case.expected_jobs
        assert blocked.jobs_rejected == case.expected_jobs
        assert blocked.jobs_new == 0
        assert blocked.jobs_closed == 0 and blocked.jobs_stale == 0
        assert await _jobs(db_session, source) == []
        assert await _occurrences(db_session, source) == []
        source.tenant_status = TenantStatus.VALIDATED
        await db_session.flush()
        blocked_run = await db_session.get(FetchRun, blocked.fetch_run_id)
        assert blocked_run is not None and blocked_run.jobs_rejected == case.expected_jobs

        probe, probe_client = _build_connector(monkeypatch, case, case.full_handler())
        async with probe_client:
            page = await probe.list_page(case.tenant)
        validated, reason = validate_posting(
            page.postings[0], case.platform, policy=None
        )
        assert validated is None and reason == "no_url_policy"

    result = await _ingest(db_session, monkeypatch, case, source, case.full_handler())
    assert result.outcome is FetchOutcome.SUCCESS
    assert result.listing_complete is case.listing_complete
    assert result.jobs_found == case.expected_jobs
    assert result.jobs_new == case.expected_jobs
    assert result.jobs_rejected == 0
    assert result.jobs_closed == 0 and result.jobs_stale == 0
    assert result.detail_failed == 0
    assert result.detail_succeeded == case.detail_succeeded

    jobs = await _jobs(db_session, source)
    assert len(jobs) == case.expected_jobs
    assert all(job.status is JobStatus.OPEN for job in jobs)
    assert len({job.origin_external_id for job in jobs}) == case.expected_jobs

    occurrences = await _occurrences(db_session, source)
    assert len(occurrences) == case.expected_jobs
    assert all(occurrence.is_live for occurrence in occurrences)
    assert all(occurrence.fetch_run_id == result.fetch_run_id for occurrence in occurrences)
    if case.board_host is not None:
        assert all(
            urlsplit(occurrence.source_url).hostname == case.board_host
            for occurrence in occurrences
        )
        # Off-host apply URLs are filtered by the tenant-host policy.
        assert all(
            urlsplit(url).hostname == case.board_host
            for occurrence in occurrences
            for url in occurrence.apply_urls
        )

    run = await db_session.get(FetchRun, result.fetch_run_id)
    assert run is not None
    assert run.outcome is FetchOutcome.SUCCESS
    assert run.listing_complete is case.listing_complete
    assert run.jobs_found == case.expected_jobs
    assert run.jobs_new == case.expected_jobs
    assert run.finished_at is not None


# ---------------------------------------------------------------------------
# Case 2: incomplete run closes nothing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES, ids=[case.platform for case in CASES])
async def test_incomplete_run_closes_nothing(db_session, monkeypatch, case: Case):
    # Board engines resolve their tenant-host policy in production
    # (DEP-D-2026-12-08-01); no test registration needed.
    connector, _client = _build_connector(monkeypatch, case, case.full_handler())
    source = await _make_source(db_session, case, connector.transport)

    full = await _ingest(db_session, monkeypatch, case, source, case.full_handler())
    assert full.outcome is FetchOutcome.SUCCESS
    assert full.jobs_new == case.expected_jobs

    result = await _ingest(db_session, monkeypatch, case, source, case.incomplete_handler())
    assert result.outcome is case.incomplete_outcome
    assert result.listing_complete is False
    assert result.jobs_closed == 0
    assert result.jobs_stale == 0
    assert result.jobs_new == 0

    jobs = await _jobs(db_session, source)
    assert len(jobs) == case.expected_jobs
    assert all(job.status is JobStatus.OPEN for job in jobs)
    occurrences = await _occurrences(db_session, source)
    assert len(occurrences) == case.expected_jobs
    assert all(occurrence.is_live for occurrence in occurrences)

    run = await db_session.get(FetchRun, result.fetch_run_id)
    assert run is not None
    assert run.outcome is case.incomplete_outcome
    assert run.listing_complete is False
    assert run.jobs_closed == 0


# ---------------------------------------------------------------------------
# DEP-D-2026-12-08-01: tenant-host policy production resolution (D7 §5.4)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", BOARD_CASES, ids=[case.platform for case in BOARD_CASES])
async def test_board_wrong_host_posting_rejected(db_session, monkeypatch, case: Case):
    """A posting whose source_url leaves the tenant host rejects per-posting."""
    connector, _client = _build_connector(monkeypatch, case, case.full_handler())
    source = await _make_source(db_session, case, connector.transport)
    policy = resolve_url_policy(
        case.platform,
        case.tenant.tenant_key,
        case.tenant.entry_url,
        tenant_validated=True,
    )
    assert policy is not None
    assert policy.approved_hosts == frozenset({case.board_host})

    probe, probe_client = _build_connector(monkeypatch, case, case.full_handler())
    async with probe_client:
        page = await probe.list_page(case.tenant)
    posting = page.postings[0]
    accepted, reason = validate_posting(posting, case.platform, policy=policy)
    assert accepted is not None and reason is None

    from dataclasses import replace as _replace

    off_host = _replace(posting, source_url="https://evil.example.com/job/1")
    rejected, reason = validate_posting(off_host, case.platform, policy=policy)
    assert rejected is None and reason == "invalid_source_url"

    deceptive = _replace(
        posting, source_url=f"https://{case.board_host}.evil.example.com/job/1"
    )
    rejected, reason = validate_posting(deceptive, case.platform, policy=policy)
    assert rejected is None and reason == "invalid_source_url"
    _ = source


async def test_search_mirror_renders_approved_board_links(db_session, monkeypatch):
    """Approved board-engine sources get tenant-host policies in search;
    unapproved sources stay suppressed (D7 §5.4.3)."""
    case = next(c for c in CASES if c.platform == "jobkit")
    connector, _client = _build_connector(monkeypatch, case, case.full_handler())
    source = await _make_source(db_session, case, connector.transport)
    result = await _ingest(db_session, monkeypatch, case, source, case.full_handler())
    assert result.jobs_new == case.expected_jobs

    policies = await build_source_url_policies(db_session, [source.id])
    key = source_key_for(case.platform, case.tenant.tenant_key)
    assert key in policies
    occurrences = await _occurrences(db_session, source)
    assert occurrences
    for occurrence in occurrences:
        assert validate_source_url(occurrence.source_url, policy=policies[key]) is not None

    # Not approved → no policy built → search suppresses the links.
    assert await build_source_url_policies(db_session, []) == {}
    # Unvalidated tenant → resolver fails closed → links stay suppressed.
    source.tenant_status = TenantStatus.CANDIDATE
    await db_session.flush()
    assert await build_source_url_policies(db_session, [source.id]) == {}
