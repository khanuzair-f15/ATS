"""Wave 2/3 registration contract (JI-PROMPT-2026-12-09-03).

Every Wave 2/3 platform registered by the coordinator integration
pass has exactly one URL-policy route — a fixed platform policy or
the DEP-D-2026-12-08-01 tenant-host resolver, never both (a fixed
policy would silently shadow tenant resolution) and never neither
(the connector would fail closed at ingestion forever). Postings on
approved hosts validate for persistence; off-host, deceptive-suffix
and plain-HTTP postings reject. Wave 4 BLOCKED platforms stay
unregistered and policy-less (fail closed).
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

WAVE2 = [
    "teamtailor",
    "jobvite",
    "dover",
    "hirebridge",
    "jazzhr",
    "hiringthing",
    "werecruit",
    "niceboard",
    "smartjobboard",
]
WAVE3_DB = ["dayforce", "paycom", "paylocity", "icims", "sapsuccessfactors", "avature"]
WAVE3_DC = [
    "deel",
    "freshteam",
    "careerplug",
    "firststage",
    "gohire",
    "hireology",
    "pageup",
    "recooty",
    "trinet",
]
WAVE3_DD = [
    "jobboardly",
    "jboardio",
    "jobiqo",
    "jobboardsoftwarecom",
    "jobboardhq",
    "nodex",
    "talenetic",
    "jobmount",
    "artha",
]
WAVE23 = WAVE2 + WAVE3_DB + WAVE3_DC + WAVE3_DD

# Fixed-host platforms: one approved posting URL per connector evidence.
FIXED_CASES = [
    ("jobvite", "https://jobs.jobvite.com/acme/job/oAbc123"),
    ("dover", "https://jobs.dover.com/acme/12345678-1234-1234-1234-123456789abc"),
    ("hirebridge", "https://recruit.hirebridge.com/v3/Jobs/JobDetails.aspx?cid=123&jid=456"),
    ("jazzhr", "https://acme.applytojob.com/apply/abc123"),
    ("hiringthing", "https://acme.hiringthing.com/job/1"),
    ("werecruit", "https://careers.werecruit.io/fr/acme/job/1"),
    ("dayforce", "https://jobs.dayforcehcm.com/acme/board/jobs/1"),
    ("paycom", "https://www.paycomonline.net/v4/ats/web.php/jobs/1"),
    ("paylocity", "https://recruiting.paylocity.com/Recruiting/Jobs/Details/abc123"),
    ("icims", "https://careers-acme.icims.com/jobs/123/job"),
    ("deel", "https://jobs.deel.com/acme/job-details/123/overview"),
    ("freshteam", "https://acme.freshteam.com/jobs/123"),
    ("careerplug", "https://acme-careers.careerplug.com/jobs/123"),
    ("firststage", "https://acme.firststage.co/jobs/123"),
    ("hireology", "https://careers.hireology.com/acme/123/description"),
    ("pageup", "https://careers.pageuppeople.com/123/cw/en/job/1"),
    ("recooty", "https://careerspage.io/acme/job/1"),
    ("trinet", "https://app.trinethire.com/companies/123-acme/jobs/1"),
]

# Suffix-policy platforms: a deceptive multi-label host must reject.
SUFFIX_ABUSE = [
    ("jazzhr", "https://a.b.applytojob.com/apply/abc123"),
    ("hiringthing", "https://a.b.hiringthing.com/job/1"),
    ("icims", "https://a.b.icims.com/jobs/123/job"),
    ("freshteam", "https://a.b.freshteam.com/jobs/123"),
    ("careerplug", "https://a.b.careerplug.com/jobs/123"),
    ("firststage", "https://a.b.firststage.co/jobs/123"),
]

WAVE4_BLOCKED = [
    "brassring",
    "kulaai",
    "paradox",
    "paycor",
    "rival",
    "talentreef",
    "jobboardfire",
    "jobboardio",
    "wileymadgex",
    "careersitecloud",
    "jobboardcom",
    "ejobboard",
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


def test_wave23_platforms_registered():
    registry = get_registry()
    for platform in WAVE23:
        assert platform in registry, f"{platform} not registered"


def test_wave23_exactly_one_policy_route():
    tenant_host = tenant_host_platforms()
    for platform in WAVE23:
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


def test_recooty_legacy_host_accepted():
    policy = platform_url_policy("recooty")
    assert policy is not None
    assert validate_source_url("https://jobs.recooty.com/acme/job/1", policy=policy) is not None


def test_jobvite_feed_host_not_a_posting_host():
    # app.jobvite.com serves the XML feed only; it is never approved
    # for public posting URLs (Greenhouse API-origin precedent).
    policy = platform_url_policy("jobvite")
    assert policy is not None
    assert validate_source_url("https://app.jobvite.com/acme/job/1", policy=policy) is None


def test_dover_display_slug_alias_same_host():
    # Display-slug aliases are path-level; both slug forms validate
    # under the one jobs.dover.com policy.
    policy = platform_url_policy("dover")
    assert policy is not None
    job = "12345678-1234-1234-1234-123456789abc"
    assert validate_source_url(f"https://jobs.dover.com/acme/{job}", policy=policy) is not None
    assert validate_source_url(f"https://jobs.dover.com/acme-inc/{job}", policy=policy) is not None


@pytest.mark.parametrize("platform", WAVE4_BLOCKED)
def test_wave4_blocked_platforms_fail_closed(platform):
    assert platform not in get_registry()
    assert platform_url_policy(platform) is None
    assert (
        resolve_url_policy(platform, "acme", "https://acme.example.com/", tenant_validated=True)
        is None
    )
    accepted, reason = validate_posting(_posting("https://acme.example.com/job/1"), platform)
    assert accepted is None and reason == "no_url_policy"
