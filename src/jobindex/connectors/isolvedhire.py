"""iSolvedHire connector: shared ``/core/jobs/{domainId}`` core, iSolvedHire host.

Parameterization (spec ``isolvedhire.md``, verified 2026-12-07): tenant host
``{tenant}.isolvedhire.com``; ``len(jobs) == jobCount`` is the FULL proof and
the tenant sitemap (``/sitemap.xml``, verified on the ``isolved`` tenant) is
fetched only as the shortfall fallback. An employer may live on either
``isolvedhire.com`` or ``applicantpro.com``; discovery here accepts only
iSolvedHire hosts, so the same employer name on the sibling domain
canonicalizes to the sibling platform, never to this one. Acceptance for
this platform is independent of ApplicantPro despite the shared core:
``tests/connectors/test_isolvedhire.py`` carries its own parameterization,
oracle, and drift suites.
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

PLATFORM = "isolvedhire"
SPEC = PlatformSpec(
    platform_key=PLATFORM,
    label="iSolvedHire",
    domain="isolvedhire.com",
    sitemap_path="/sitemap.xml",
    sitemap_cross_check=False,
)


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported iSolvedHire board and job URLs."""
    return discover_tenant_for(SPEC, url)


@dataclass(frozen=True, slots=True, kw_only=True)
class ISolvedHirePosting(CorePosting):
    platform_key: str = PLATFORM


class ISolvedHireConnector(CoreConnector):
    platform_key = PLATFORM
    spec = SPEC
    posting_cls = ISolvedHirePosting
