"""Wave 2/3 DB persistence under registered URL policies (JI-PROMPT-2026-12-09-03).

Each of the 33 Wave 2/3 platforms is driven through
``jobindex.db.ingestion.ingest_listing`` on the disposable PostgreSQL
database with its real registered connector. The connector's listing
is stubbed to one complete page carrying a single posting on the
platform's approved host, so the measured claim is exactly the
coordinator-registration claim: registry resolution + URL-policy
resolution (fixed platform policy or DEP-D-2026-12-08-01 tenant-host
derivation) + generic ingestion persistence. Connector parse and
completeness behaviour is proven separately in ``tests/connectors``;
no parse claim is made here.

Per platform:
1. Validated source: the posting persists (one Job + occurrence,
   fetch_run recorded).
2. Wrong-host posting: rejected, nothing persists.
3. Tenant-host platforms only: an unvalidated (CANDIDATE) source
   fails closed — every posting rejects ``no_url_policy``.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from sqlalchemy import select

from jobindex.connectors.artha import discover_board as artha_discover
from jobindex.connectors.avature import discover_tenant as avature_discover
from jobindex.connectors.base import ListingPage, RawPosting, Tenant
from jobindex.connectors.careerplug import discover_board as careerplug_discover
from jobindex.connectors.context import ConnectorConfig, ConnectorContext, RateLimitConfig
from jobindex.connectors.dayforce import discover_tenant as dayforce_discover
from jobindex.connectors.deel import discover_tenant as deel_discover
from jobindex.connectors.dover import discover_board as dover_discover
from jobindex.connectors.exenzo import discover_board as exenzo_discover
from jobindex.connectors.firststage import discover_board as firststage_discover
from jobindex.connectors.freshteam import discover_tenant as freshteam_discover
from jobindex.connectors.gohire import discover_board as gohire_discover
from jobindex.connectors.hirebridge import discover_board as hirebridge_discover
from jobindex.connectors.hireology import discover_board as hireology_discover
from jobindex.connectors.hiringthing import discover_board as hiringthing_discover
from jobindex.connectors.icims import discover_board as icims_discover
from jobindex.connectors.jazzhr import discover_board as jazzhr_discover
from jobindex.connectors.jboard import discover_board as jboard_discover
from jobindex.connectors.jobboardhq import discover_board as jobboardhq_discover
from jobindex.connectors.jobboardly import discover_board as jobboardly_discover
from jobindex.connectors.jobiqo import discover_board as jobiqo_discover
from jobindex.connectors.jobmount import discover_board as jobmount_discover
from jobindex.connectors.jobvite import discover_board as jobvite_discover
from jobindex.connectors.niceboard import discover_board as niceboard_discover
from jobindex.connectors.nodex import discover_board as nodex_discover
from jobindex.connectors.pageup import discover_board as pageup_discover
from jobindex.connectors.paycom import discover_tenant as paycom_discover
from jobindex.connectors.paylocity import discover_board as paylocity_discover
from jobindex.connectors.recooty import discover_board as recooty_discover
from jobindex.connectors.registry import get_connector
from jobindex.connectors.sapsuccessfactors import discover_tenant as sap_discover
from jobindex.connectors.smartjobboard import discover_board as smartjobboard_discover
from jobindex.connectors.talenetic import discover_board as talenetic_discover
from jobindex.connectors.teamtailor import discover_board as teamtailor_discover
from jobindex.connectors.trinet import discover_board as trinet_discover
from jobindex.connectors.werecruit import discover_board as werecruit_discover
from jobindex.db.enums import CoverageState, PlatformClass, TenantStatus
from jobindex.db.ingestion import ingest_listing
from jobindex.db.models import Job, JobOccurrence, Platform, Source
from jobindex.db.search import build_source_url_policies, source_key_for
from jobindex.db.url_policies import PLATFORM_URL_POLICIES
from jobindex.db.url_security import validate_source_url

pytestmark = pytest.mark.db

_PAYCOM_CK = "0123456789abcdef0123456789abcdef"
_PAYLOCITY_GUID = "12345678-1234-1234-1234-123456789abc"
_DOVER_JOB = "12345678-1234-1234-1234-123456789abc"


@dataclass(frozen=True)
class Case:
    platform: str
    tenant: Tenant
    posting_url: str
    tenant_host: bool = False


CASES = [
    # Wave 2 feeds
    Case(
        "teamtailor",
        teamtailor_discover("https://acme.teamtailor.com/jobs"),
        "https://acme.teamtailor.com/jobs/123-engineer",
        tenant_host=True,
    ),
    Case(
        "jobvite",
        jobvite_discover("https://jobs.jobvite.com/acme"),
        "https://jobs.jobvite.com/acme/job/oAbc123",
    ),
    Case(
        "dover",
        dover_discover("https://jobs.dover.com/acme"),
        f"https://jobs.dover.com/acme/{_DOVER_JOB}",
    ),
    Case(
        "hirebridge",
        hirebridge_discover("https://recruit.hirebridge.com/v3/Jobs/list.aspx?cid=123"),
        "https://recruit.hirebridge.com/v3/Jobs/JobDetails.aspx?cid=123&jid=456",
    ),
    Case(
        "jazzhr",
        jazzhr_discover("https://acme.applytojob.com/apply"),
        "https://acme.applytojob.com/apply/abc123",
    ),
    Case(
        "hiringthing",
        hiringthing_discover("https://acme.hiringthing.com/"),
        "https://acme.hiringthing.com/job/1",
    ),
    Case(
        "werecruit",
        werecruit_discover("https://careers.werecruit.io/fr/acme"),
        "https://careers.werecruit.io/fr/acme/job/1",
    ),
    Case(
        "niceboard",
        niceboard_discover("https://avajobboard.niceboard.co/"),
        "https://avajobboard.niceboard.co/job/1",
        tenant_host=True,
    ),
    Case(
        "smartjobboard",
        smartjobboard_discover("https://jobs.rentalhousingjournal.com/"),
        "https://jobs.rentalhousingjournal.com/job/1",
        tenant_host=True,
    ),
    # Wave 3 D-B enterprise
    Case(
        "dayforce",
        dayforce_discover("https://jobs.dayforcehcm.com/acme/BOARD"),
        "https://jobs.dayforcehcm.com/acme/BOARD/jobs/1",
    ),
    Case(
        "paycom",
        paycom_discover(f"https://www.paycomonline.net/v4/ats/web.php/portal/{_PAYCOM_CK}"),
        f"https://www.paycomonline.net/v4/ats/web.php/portal/{_PAYCOM_CK}/jobs/628056",
    ),
    Case(
        "paylocity",
        paylocity_discover(
            f"https://recruiting.paylocity.com/recruiting/jobs/All/{_PAYLOCITY_GUID}"
        ),
        "https://recruiting.paylocity.com/Recruiting/Jobs/Details/abc123",
    ),
    Case(
        "icims",
        icims_discover("https://careers-acme.icims.com/jobs/search"),
        "https://careers-acme.icims.com/jobs/123/job",
    ),
    Case(
        "sapsuccessfactors",
        sap_discover("https://careers.example.com/search/"),
        "https://careers.example.com/job/engineer/123/",
        tenant_host=True,
    ),
    Case(
        "avature",
        avature_discover("https://careers.example.com/en/SearchJobs"),
        "https://careers.example.com/en/JobDetail/engineer/123",
        tenant_host=True,
    ),
    # Wave 3 D-C ATS HTML/JSON-LD
    Case(
        "deel",
        deel_discover("https://jobs.deel.com/acme"),
        "https://jobs.deel.com/acme/job-details/123/overview",
    ),
    Case(
        "freshteam",
        freshteam_discover("https://acme.freshteam.com/jobs"),
        "https://acme.freshteam.com/jobs/123",
    ),
    Case(
        "careerplug",
        careerplug_discover("https://acme-careers.careerplug.com/jobs"),
        "https://acme-careers.careerplug.com/jobs/123",
    ),
    Case(
        "firststage",
        firststage_discover("https://acme.firststage.co/jobs"),
        "https://acme.firststage.co/jobs/123",
    ),
    Case(
        "gohire",
        gohire_discover("https://jobs.example.com/"),
        "https://jobs.example.com/job/1",
        tenant_host=True,
    ),
    Case(
        "hireology",
        hireology_discover("https://careers.hireology.com/acme"),
        "https://careers.hireology.com/acme/123/description",
    ),
    Case(
        "pageup",
        pageup_discover("https://careers.pageuppeople.com/123/cw/en/listing/"),
        "https://careers.pageuppeople.com/123/cw/en/job/1",
    ),
    Case(
        "recooty",
        recooty_discover("https://careerspage.io/acme"),
        "https://careerspage.io/acme/job/1",
    ),
    Case(
        "trinet",
        trinet_discover("https://app.trinethire.com/companies/123-acme/jobs"),
        "https://app.trinethire.com/companies/123-acme/jobs/1",
    ),
    # Wave 3 D-D boards (all tenant-host)
    Case(
        "jobboardly",
        jobboardly_discover("https://jobs.example.com/"),
        "https://jobs.example.com/job/1",
        tenant_host=True,
    ),
    Case(
        "jboardio",
        jboard_discover("https://jobs.example.com/"),
        "https://jobs.example.com/job/1",
        tenant_host=True,
    ),
    Case(
        "jobiqo",
        jobiqo_discover("https://jobs.example.com/"),
        "https://jobs.example.com/job/1",
        tenant_host=True,
    ),
    Case(
        "jobboardsoftwarecom",
        exenzo_discover("https://jobs.example.com/en/jobs"),
        "https://jobs.example.com/en/job/engineer",
        tenant_host=True,
    ),
    Case(
        "jobboardhq",
        jobboardhq_discover("https://jobs.example.com/search"),
        "https://jobs.example.com/job/1",
        tenant_host=True,
    ),
    Case(
        "nodex",
        nodex_discover("https://jobs.example.com/search"),
        "https://jobs.example.com/job/engineer/1/",
        tenant_host=True,
    ),
    Case(
        "talenetic",
        talenetic_discover("https://jobs.example.com/"),
        "https://jobs.example.com/job/1",
        tenant_host=True,
    ),
    Case(
        "jobmount",
        jobmount_discover("https://minnesotajobs.com/"),
        "https://minnesotajobs.com/job/1",
        tenant_host=True,
    ),
    Case(
        "artha",
        artha_discover("https://jobs.example.com/"),
        "https://jobs.example.com/job/1",
        tenant_host=True,
    ),
]

TENANT_HOST_CASES = [case for case in CASES if case.tenant_host]


@pytest.fixture(autouse=True)
def _reset_tenant_host_policies():
    """Tenant-host platforms ship without a platform policy; never leak one."""
    yield
    for case in TENANT_HOST_CASES:
        PLATFORM_URL_POLICIES.pop(case.platform, None)


def _posting(url: str) -> RawPosting:
    return RawPosting(
        external_id="probe-1",
        title="Engineer",
        source_url=url,
        apply_urls=(url,),
        description_html="<p>role</p>",
        raw={},
    )


def _build_connector(case: Case, posting: RawPosting):
    context = ConnectorContext(
        ConnectorConfig(
            case.platform,
            case.tenant,
            f"source-{case.platform}",
            max_attempts=1,
            rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
            retry_base_wait=0,
            retry_max_wait=1,
            retry_jitter=0,
        )
    )
    connector = get_connector(case.platform, context)

    async def list_page(tenant: Tenant, cursor: str | None = None) -> ListingPage:
        return ListingPage(postings=(posting,), is_last=True, total_expected=1, http_status=200)

    async def fetch_detail(tenant: Tenant, item: RawPosting) -> RawPosting:
        return item

    connector.list_page = list_page  # type: ignore[method-assign]
    connector.fetch_detail = fetch_detail  # type: ignore[method-assign]
    return connector


async def _make_source(session, case: Case, transport, status: TenantStatus) -> Source:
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
        tenant_status=status,
        enabled=True,
    )
    session.add(source)
    await session.flush()
    return source


async def _jobs(session, source: Source) -> list[Job]:
    return list(await session.scalars(select(Job).where(Job.origin_source_id == source.id)))


@pytest.mark.parametrize("case", CASES, ids=[case.platform for case in CASES])
async def test_wave23_posting_persists_under_policy(db_session, case: Case):
    connector = _build_connector(case, _posting(case.posting_url))
    source = await _make_source(db_session, case, connector.transport, TenantStatus.VALIDATED)

    result = await ingest_listing(
        db_session, source=source, connector=connector, tenant=case.tenant
    )

    assert result.jobs_found == 1
    assert result.jobs_rejected == 0
    assert result.jobs_new == 1
    jobs = await _jobs(db_session, source)
    assert len(jobs) == 1
    occurrences = list(
        await db_session.scalars(select(JobOccurrence).where(JobOccurrence.source_id == source.id))
    )
    assert len(occurrences) == 1
    assert result.fetch_run_id is not None


@pytest.mark.parametrize("case", CASES, ids=[case.platform for case in CASES])
async def test_wave23_wrong_host_posting_rejected(db_session, case: Case):
    connector = _build_connector(case, _posting("https://evil.example.net/job/1"))
    source = await _make_source(db_session, case, connector.transport, TenantStatus.VALIDATED)

    result = await ingest_listing(
        db_session, source=source, connector=connector, tenant=case.tenant
    )

    assert result.jobs_found == 1
    assert result.jobs_rejected == 1
    assert result.jobs_new == 0
    assert await _jobs(db_session, source) == []


@pytest.mark.parametrize(
    "case", TENANT_HOST_CASES, ids=[case.platform for case in TENANT_HOST_CASES]
)
async def test_wave23_unvalidated_tenant_host_fails_closed(db_session, case: Case):
    connector = _build_connector(case, _posting(case.posting_url))
    source = await _make_source(db_session, case, connector.transport, TenantStatus.CANDIDATE)

    result = await ingest_listing(
        db_session, source=source, connector=connector, tenant=case.tenant
    )

    assert result.jobs_found == 1
    assert result.jobs_rejected == 1
    assert result.jobs_new == 0
    assert result.jobs_closed == 0
    assert await _jobs(db_session, source) == []


@pytest.mark.parametrize(
    "case",
    [case for case in CASES if case.platform in {"jobboardly", "avature", "jobvite", "icims"}],
    ids=["jobboardly", "avature", "jobvite", "icims"],
)
async def test_wave23_search_mirror_resolves_same_policy(db_session, case: Case):
    """One resolver, two consumers: search renders links under the
    same policy the posting persisted under (tenant-host exact-host
    and fixed platform policy alike)."""
    connector = _build_connector(case, _posting(case.posting_url))
    source = await _make_source(db_session, case, connector.transport, TenantStatus.VALIDATED)
    result = await ingest_listing(
        db_session, source=source, connector=connector, tenant=case.tenant
    )
    assert result.jobs_new == 1

    policies = await build_source_url_policies(db_session, [source.id])
    policy = policies[source_key_for(case.platform, case.tenant.tenant_key)]
    assert validate_source_url(case.posting_url, policy=policy) is not None
    assert validate_source_url("https://evil.example.net/job/1", policy=policy) is None
