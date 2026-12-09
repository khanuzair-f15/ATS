"""Wave 1b DB persistence under registered URL policies (ERR-D-2026-178).

Each of the seven Wave 1b enterprise platforms is driven through
``jobindex.db.ingestion.ingest_listing`` on the disposable PostgreSQL
database with its real registered connector. The connector's listing
is stubbed to one complete page carrying a single posting on the
platform's approved host, so the measured claim is exactly the
policy-registration claim: registry resolution + URL-policy
resolution (fixed/suffix platform policy or DEP-D-2026-12-08-01
tenant-host derivation) + generic ingestion persistence. Connector
parse and completeness behaviour is proven separately in
``tests/connectors``; no parse claim is made here.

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

from jobindex.connectors.base import ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorConfig, ConnectorContext, RateLimitConfig
from jobindex.connectors.csod import discover_tenant as csod_discover
from jobindex.connectors.oracle import discover_careers as oracle_discover
from jobindex.connectors.phenom import discover_careers as phenom_discover
from jobindex.connectors.registry import get_connector
from jobindex.connectors.taleo import discover_tenant as taleo_discover
from jobindex.connectors.ultipro import discover_tenant as ultipro_discover
from jobindex.connectors.workday import discover_careers as workday_discover
from jobindex.connectors.zohorecruit import discover_tenant as zoho_discover
from jobindex.db.enums import CoverageState, PlatformClass, TenantStatus
from jobindex.db.ingestion import ingest_listing
from jobindex.db.models import Job, JobOccurrence, Platform, Source
from jobindex.db.url_policies import PLATFORM_URL_POLICIES

pytestmark = pytest.mark.db

_ULTIPRO_GUID = "12345678-1234-1234-1234-123456789abc"


@dataclass(frozen=True)
class Case:
    platform: str
    tenant: Tenant
    posting_url: str
    tenant_host: bool = False


CASES = [
    Case(
        "csod",
        csod_discover("https://acme.csod.com/ux/ats/careersite/1/home?c=acme"),
        "https://acme.csod.com/ux/ats/careersite/1/home/requisition/123?c=acme",
    ),
    Case(
        "workday",
        workday_discover("https://acme.wd5.myworkdayjobs.com/External"),
        "https://acme.wd5.myworkdayjobs.com/External/job/Berlin/Engineer_R1",
        tenant_host=True,
    ),
    Case(
        "oraclerecruiting",
        oracle_discover(
            "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX"
        ),
        "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/job/123",
        tenant_host=True,
    ),
    Case(
        "phenompeople",
        phenom_discover("https://careers.acme.com/"),
        "https://careers.acme.com/job/123/engineer",
        tenant_host=True,
    ),
    Case(
        "taleo",
        taleo_discover("https://acme.taleo.net/careersection/2/jobsearch.ftl?lang=en"),
        "https://acme.taleo.net/careersection/2/jobdetail.ftl?job=456&lang=en",
    ),
    Case(
        "zohorecruit",
        zoho_discover("https://acme.zohorecruit.com/jobs/Careers"),
        "https://acme.zohorecruit.com/jobs/Careers/789/Engineer",
    ),
    Case(
        "ultipro",
        ultipro_discover(f"https://recruiting.ultipro.com/ACME1001/JobBoard/{_ULTIPRO_GUID}"),
        f"https://recruiting.ultipro.com/ACME1001/JobBoard/{_ULTIPRO_GUID}"
        f"/OpportunityDetail?opportunityId={_ULTIPRO_GUID}",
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
async def test_wave1b_posting_persists_under_policy(db_session, case: Case):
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
async def test_wave1b_wrong_host_posting_rejected(db_session, case: Case):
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
async def test_wave1b_unvalidated_tenant_host_fails_closed(db_session, case: Case):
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
