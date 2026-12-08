"""ApplicantPro connector: shared ``/core/jobs/{domainId}`` core, ApplicantPro host.

Parameterization (spec ``applicantpro.md``, verified 2026-12-07): tenant host
``{tenant}.applicantpro.com``; the tenant sitemap is the per-tenant
``/job_site_map.xml`` named by the platform feeds index
(``https://feeds.applicantpro.com/site_map_index.xml``), and every listing
run cross-checks it: ``len(jobs) == jobCount`` plus sitemap reconciliation
(every sitemap job id listed or detail-confirmed removed) is the FULL proof.
Acceptance for this platform is independent of iSolvedHire despite the shared
core: ``tests/connectors/test_applicantpro.py`` carries the core contract and
schema-drift suites for this slice.
"""

from __future__ import annotations

from dataclasses import dataclass

from jobindex.connectors.applicantpro_core import (
    CoreConnector,
    CorePosting,
    PlatformSpec,
    discover_tenant_for,
)
from jobindex.connectors.base import Tenant

PLATFORM = "applicantpro"
SPEC = PlatformSpec(
    platform_key=PLATFORM,
    label="ApplicantPro",
    domain="applicantpro.com",
    sitemap_path="/job_site_map.xml",
    sitemap_cross_check=True,
)


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported ApplicantPro board and job URLs."""
    return discover_tenant_for(SPEC, url)


@dataclass(frozen=True, slots=True, kw_only=True)
class ApplicantProPosting(CorePosting):
    platform_key: str = PLATFORM


class ApplicantProConnector(CoreConnector):
    platform_key = PLATFORM
    spec = SPEC
    posting_cls = ApplicantProPosting
