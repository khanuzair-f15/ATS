"""DEP-D-2026-12-08-01 tenant-host URL policy resolution (D7 §5.4.1).

Exact-host derivation from the validated entry_url via each board
engine's own discovery rule; every non-canonical shape fails closed.
"""

from __future__ import annotations

import pytest

from jobindex.db.url_policies import (
    platform_url_policy,
    resolve_url_policy,
    tenant_host_platforms,
)
from jobindex.db.url_security import validate_source_url

ENGINES = [
    ("wpjobmanager", "land8.com", "https://land8.com/"),
    ("jobkit", "jobs.rubyonrails.org", "https://jobs.rubyonrails.org/"),
    ("ejobsitesoftwarecom", "ejobsitesoftware.com", "https://ejobsitesoftware.com/app/"),
]

# Wave 2/3 tenant-host platforms (JI-PROMPT-2026-12-09-03): canonical
# entry per platform discovery rule. Avature's tenant key is the
# composite host/base_path; its approved host is the entry hostname.
WAVE23_ENGINES = [
    (
        "teamtailor",
        "acme.teamtailor.com",
        "acme.teamtailor.com",
        "https://acme.teamtailor.com/jobs",
    ),
    (
        "niceboard",
        "avajobboard.niceboard.co",
        "avajobboard.niceboard.co",
        "https://avajobboard.niceboard.co/",
    ),
    (
        "smartjobboard",
        "jobs.rentalhousingjournal.com",
        "jobs.rentalhousingjournal.com",
        "https://jobs.rentalhousingjournal.com/",
    ),
    (
        "sapsuccessfactors",
        "careers.example.com",
        "careers.example.com",
        "https://careers.example.com/search/",
    ),
    (
        "avature",
        "careers.example.com/en",
        "careers.example.com",
        "https://careers.example.com/en/SearchJobs",
    ),
    ("gohire", "jobs.example.com", "jobs.example.com", "https://jobs.example.com/"),
    ("jobboardly", "jobs.example.com", "jobs.example.com", "https://jobs.example.com/"),
    ("jboardio", "jobs.example.com", "jobs.example.com", "https://jobs.example.com/"),
    ("jobiqo", "jobs.example.com", "jobs.example.com", "https://jobs.example.com/"),
    (
        "jobboardsoftwarecom",
        "jobs.example.com",
        "jobs.example.com",
        "https://jobs.example.com/en/jobs",
    ),
    ("jobboardhq", "jobs.example.com", "jobs.example.com", "https://jobs.example.com/search"),
    ("nodex", "jobs.example.com", "jobs.example.com", "https://jobs.example.com/search"),
    ("talenetic", "jobs.example.com", "jobs.example.com", "https://jobs.example.com/"),
    ("jobmount", "minnesotajobs.com", "minnesotajobs.com", "https://minnesotajobs.com/"),
    ("artha", "jobs.example.com", "jobs.example.com", "https://jobs.example.com/"),
]

# Wave 1b enterprise tenant hosts (ERR-D-2026-178): multi-label /
# vanity posting hosts exceed single-label suffix matching, so they
# resolve through the same tenant-host route. Each discovery rule
# returns the posting host as the tenant key.
WAVE1B_ENGINES = [
    (
        "workday",
        "acme.wd5.myworkdayjobs.com",
        "acme.wd5.myworkdayjobs.com",
        "https://acme.wd5.myworkdayjobs.com/External",
    ),
    (
        "oraclerecruiting",
        "acme.fa.us2.oraclecloud.com",
        "acme.fa.us2.oraclecloud.com",
        "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX",
    ),
    (
        "phenompeople",
        "careers.acme.com",
        "careers.acme.com",
        "https://careers.acme.com/",
    ),
]


def test_tenant_host_platforms_are_the_board_engines():
    assert tenant_host_platforms() == frozenset(
        {platform for platform, _host, _entry in ENGINES}
        | {platform for platform, _key, _host, _entry in WAVE23_ENGINES}
        | {platform for platform, _key, _host, _entry in WAVE1B_ENGINES}
    )


@pytest.mark.parametrize("platform,tenant_key,host,entry", WAVE23_ENGINES + WAVE1B_ENGINES)
def test_wave23_canonical_entry_resolves_exact_host_policy(platform, tenant_key, host, entry):
    policy = resolve_url_policy(platform, tenant_key, entry, tenant_validated=True)
    assert policy is not None
    assert policy.approved_hosts == frozenset({host})
    assert policy.board_hosts == frozenset({host})
    assert policy.approved_host_suffixes == frozenset()
    assert policy.require_https is True
    assert validate_source_url(f"https://{host}/job/1", policy=policy) is not None
    # A posting on any other host never validates under the exact-host policy.
    assert validate_source_url("https://evil.example.net/job/1", policy=policy) is None


@pytest.mark.parametrize("platform,tenant_key,host,entry", WAVE23_ENGINES)
def test_wave23_unvalidated_tenant_fails_closed(platform, tenant_key, host, entry):
    assert resolve_url_policy(platform, tenant_key, entry, tenant_validated=False) is None


@pytest.mark.parametrize("platform,tenant_key,host,entry", WAVE23_ENGINES)
def test_wave23_tenant_key_mismatch_fails_closed(platform, tenant_key, host, entry):
    assert resolve_url_policy(platform, "other.example.com", entry, tenant_validated=True) is None


@pytest.mark.parametrize("platform,host,entry", ENGINES)
def test_canonical_host_resolves_exact_host_policy(platform, host, entry):
    policy = resolve_url_policy(platform, host, entry, tenant_validated=True)
    assert policy is not None
    assert policy.approved_hosts == frozenset({host})
    assert policy.board_hosts == frozenset({host})
    assert policy.approved_host_suffixes == frozenset()
    assert policy.require_https is True
    assert validate_source_url(f"https://{host}/job/1", policy=policy) is not None


@pytest.mark.parametrize("platform,host,entry", ENGINES)
def test_unvalidated_tenant_fails_closed(platform, host, entry):
    assert resolve_url_policy(platform, host, entry, tenant_validated=False) is None


@pytest.mark.parametrize("platform,host,entry", ENGINES)
def test_tenant_key_mismatch_fails_closed(platform, host, entry):
    assert resolve_url_policy(platform, "other.example.com", entry, tenant_validated=True) is None


def test_alias_host_never_widens_policy():
    # JobKit alias rails.jobkit.io: onboarding canonicalizes to
    # jobs.rubyonrails.org. An entry_url still carrying the alias does
    # not match the canonical tenant_key → fail closed, never a suffix.
    assert (
        resolve_url_policy(
            "jobkit",
            "jobs.rubyonrails.org",
            "https://rails.jobkit.io/",
            tenant_validated=True,
        )
        is None
    )


@pytest.mark.parametrize(
    "entry",
    [
        "http://land8.com/",  # non-HTTPS entry
        "https://user:pass@land8.com/",  # userinfo
        "https://land8.com:8443/",  # non-default port
        "https://land8.com./",  # trailing dot
        "https://land8.com/?x=1",  # query
        "https://127.0.0.1/",  # IP literal
        "not-a-url",
        "",
    ],
)
def test_noncanonical_entry_urls_fail_closed(entry):
    assert resolve_url_policy("wpjobmanager", "land8.com", entry, tenant_validated=True) is None


def test_uppercase_host_canonicalizes():
    policy = resolve_url_policy(
        "wpjobmanager", "land8.com", "https://LAND8.COM/", tenant_validated=True
    )
    assert policy is not None
    assert policy.approved_hosts == frozenset({"land8.com"})


def test_deceptive_suffix_posting_rejected():
    policy = resolve_url_policy(
        "wpjobmanager", "land8.com", "https://land8.com/", tenant_validated=True
    )
    assert policy is not None
    assert validate_source_url("https://land8.com.evil.example.com/j", policy=policy) is None
    assert validate_source_url("https://evil-land8.com/j", policy=policy) is None
    assert validate_source_url("https://sub.land8.com/j", policy=policy) is None
    assert validate_source_url("http://land8.com/j", policy=policy) is None
    assert validate_source_url("https://land8.com:8443/j", policy=policy) is None


def test_fixed_policy_platforms_unchanged():
    for platform in ("greenhouse", "ashby", "trakstar", "eightfoldai"):
        resolved = resolve_url_policy(
            platform, "any-tenant", "https://anything.example.com/", tenant_validated=False
        )
        assert resolved is platform_url_policy(platform)


def test_unknown_platform_fails_closed():
    assert (
        resolve_url_policy(
            "unregistered-platform", "x", "https://x.example.com/", tenant_validated=True
        )
        is None
    )


def test_trakstar_legacy_recruiterbox_domain_accepted():
    policy = platform_url_policy("trakstar")
    assert policy is not None
    assert validate_source_url("https://acme.recruiterbox.com/jobs/1", policy=policy) is not None
    assert validate_source_url("https://acme.hire.trakstar.com/jobs/1", policy=policy) is not None
    # Deceptive multi-label host still rejected (single-label suffix rule).
    assert validate_source_url("https://a.b.recruiterbox.com/jobs/1", policy=policy) is None


def test_trakstar_legacy_posting_validates_for_persistence():
    from jobindex.connectors.base import RawPosting
    from jobindex.db.ingestion import validate_posting

    posting = RawPosting(
        external_id="legacy-1",
        title="Engineer",
        source_url="https://acme.recruiterbox.com/jobs/legacy-1",
        apply_urls=("https://acme.recruiterbox.com/jobs/legacy-1/apply",),
        description_html="<p>role</p>",
        raw={},
    )
    accepted, reason = validate_posting(posting, "trakstar")
    assert accepted is not None and reason is None
    assert accepted.apply_urls == ("https://acme.recruiterbox.com/jobs/legacy-1/apply",)
