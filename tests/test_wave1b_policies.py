"""Wave 1b URL-policy routes (ERR-D-2026-178).

The seven Wave 1b enterprise platforms shipped registered without a
URL-policy route, so their postings failed closed ``no_url_policy``.
Each now has exactly one route, chosen by its evidenced posting-host
shape (connector modules + Wave 1b live evidence):

- Single-label tenant subdomains use the suffix mechanism: CSOD
  ``{tenant}.csod.com`` (the ``*.api.csod.com`` JSON origin is never
  a posting URL and stays excluded), Taleo ``{tenant}.taleo.net``
  (the deferred TBE ``{slug}.tbe.taleo.net`` shape stays outside),
  Zoho Recruit ``{company}.zohorecruit.com``.
- UltiPro postings live on three fixed recruiting hosts.
- Multi-label / vanity tenant hosts exceed single-label suffix
  matching and resolve through the DEP-D-2026-12-08-01 tenant-host
  resolver: Workday ``{tenant}.wdN.myworkdayjobs.com``, Oracle
  Recruiting ``{label}.fa.{pod}.oraclecloud.com``, Phenom People
  arbitrary career-site hosts. Each discovery rule returns the
  posting host as the tenant key.

Postings on approved hosts validate for persistence; off-host,
deceptive multi-label and API-origin postings reject; unvalidated
tenants fail closed on the tenant-host route.
"""

from __future__ import annotations

import pytest

from jobindex.connectors.base import RawPosting
from jobindex.connectors.registry import get_registry
from jobindex.db.ingestion import validate_posting
from jobindex.db.url_policies import (
    platform_url_policy,
    resolve_url_policy,
    tenant_host_platforms,
)
from jobindex.db.url_security import validate_source_url

WAVE1B = ["csod", "workday", "oraclerecruiting", "phenompeople", "taleo", "zohorecruit", "ultipro"]

# Fixed/suffix-policy platforms: one approved posting URL per
# connector evidence (URL construction in each connector module).
FIXED_CASES = [
    ("csod", "https://acme.csod.com/ux/ats/careersite/1/home/requisition/123?c=acme"),
    ("taleo", "https://acme.taleo.net/careersection/2/jobdetail.ftl?job=456&lang=en"),
    ("zohorecruit", "https://acme.zohorecruit.com/jobs/Careers/789/Engineer"),
    (
        "ultipro",
        "https://recruiting.ultipro.com/ACME1001/JobBoard/"
        "12345678-1234-1234-1234-123456789abc/OpportunityDetail"
        "?opportunityId=12345678-1234-1234-1234-123456789abc",
    ),
]

# Suffix-policy platforms: a deceptive multi-label host must reject.
SUFFIX_ABUSE = [
    ("csod", "https://a.b.csod.com/ux/ats/careersite/1/home/requisition/123?c=acme"),
    ("taleo", "https://acme.tbe.taleo.net/careersection/2/jobdetail.ftl?job=456&lang=en"),
    ("zohorecruit", "https://a.b.zohorecruit.com/jobs/Careers/789/Engineer"),
]

# Tenant-host platforms: (platform, tenant_key, entry_url, posting_url).
TENANT_HOST_CASES = [
    (
        "workday",
        "acme.wd5.myworkdayjobs.com",
        "https://acme.wd5.myworkdayjobs.com/External",
        "https://acme.wd5.myworkdayjobs.com/External/job/Berlin/Engineer_R1",
    ),
    (
        "oraclerecruiting",
        "acme.fa.us2.oraclecloud.com",
        "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX",
        "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/job/123",
    ),
    (
        "phenompeople",
        "careers.acme.com",
        "https://careers.acme.com/",
        "https://careers.acme.com/job/123/engineer",
    ),
]


def _posting(url: str) -> RawPosting:
    return RawPosting(
        external_id="probe-1",
        title="Engineer",
        source_url=url,
        apply_urls=(url,),
        description_html="<p>role</p>",
        raw={},
    )


def test_wave1b_platforms_registered():
    registry = get_registry()
    for platform in WAVE1B:
        assert platform in registry, f"{platform} not registered"


def test_wave1b_exactly_one_policy_route():
    tenant_host = tenant_host_platforms()
    for platform in WAVE1B:
        fixed = platform_url_policy(platform) is not None
        tenant = platform in tenant_host
        assert fixed != tenant, (
            f"{platform}: fixed={fixed} tenant_host={tenant}; exactly one route required"
        )


@pytest.mark.parametrize("platform,url", FIXED_CASES)
def test_fixed_host_posting_validates_for_persistence(platform, url):
    accepted, reason = validate_posting(_posting(url), platform)
    assert accepted is not None and reason is None


@pytest.mark.parametrize("platform,url", FIXED_CASES)
def test_fixed_host_offhost_posting_rejected(platform, url):
    policy = platform_url_policy(platform)
    assert policy is not None
    assert validate_source_url("https://evil.example.net/job/1", policy=policy) is None
    accepted, reason = validate_posting(_posting("https://evil.example.net/job/1"), platform)
    assert accepted is None and reason == "invalid_source_url"


@pytest.mark.parametrize("platform,url", SUFFIX_ABUSE)
def test_suffix_policy_rejects_multi_label_host(platform, url):
    policy = platform_url_policy(platform)
    assert policy is not None
    assert validate_source_url(url, policy=policy) is None


def test_csod_api_origin_not_a_posting_host():
    # {tenant}.api.csod.com serves JSON only; it is never approved
    # for public posting URLs (Greenhouse API-origin precedent).
    policy = platform_url_policy("csod")
    assert policy is not None
    assert (
        validate_source_url(
            "https://acme.api.csod.com/services/x/job-requisition/v2", policy=policy
        )
        is None
    )


@pytest.mark.parametrize("platform,tenant_key,entry_url,posting_url", TENANT_HOST_CASES)
def test_tenant_host_posting_validates_for_persistence(
    platform, tenant_key, entry_url, posting_url
):
    policy = resolve_url_policy(platform, tenant_key, entry_url, tenant_validated=True)
    assert policy is not None
    accepted, reason = validate_posting(_posting(posting_url), platform, policy=policy)
    assert accepted is not None and reason is None


@pytest.mark.parametrize("platform,tenant_key,entry_url,posting_url", TENANT_HOST_CASES)
def test_tenant_host_offhost_posting_rejected(platform, tenant_key, entry_url, posting_url):
    policy = resolve_url_policy(platform, tenant_key, entry_url, tenant_validated=True)
    assert policy is not None
    accepted, reason = validate_posting(
        _posting("https://evil.example.net/job/1"), platform, policy=policy
    )
    assert accepted is None and reason == "invalid_source_url"


@pytest.mark.parametrize("platform,tenant_key,entry_url,posting_url", TENANT_HOST_CASES)
def test_tenant_host_unvalidated_fails_closed(platform, tenant_key, entry_url, posting_url):
    assert resolve_url_policy(platform, tenant_key, entry_url, tenant_validated=False) is None
    accepted, reason = validate_posting(_posting(posting_url), platform)
    assert accepted is None and reason == "no_url_policy"


@pytest.mark.parametrize("platform,tenant_key,entry_url,posting_url", TENANT_HOST_CASES)
def test_tenant_host_mismatched_tenant_key_fails_closed(
    platform, tenant_key, entry_url, posting_url
):
    # A source row whose tenant_key disagrees with its entry_url's
    # canonical identity never derives a policy (D7 §5.2 alias rule).
    assert (
        resolve_url_policy(platform, "other.example.com", entry_url, tenant_validated=True) is None
    )
