"""Unit tests for Phase H Track B contract pieces (no database).

C-1 RawPosting extension, C-6 URL policy registration, generic posting
validation, and the normalizer's honesty rules as consumed by ingestion.
"""

from __future__ import annotations

from jobindex.connectors.base import ListingPage, RawPosting
from jobindex.connectors.greenhouse import GreenhousePosting
from jobindex.db.ingestion import validate_posting
from jobindex.db.url_policies import platform_url_policy, register_platform_policies
from jobindex.normalize import normalize_posting


def _posting(**overrides) -> RawPosting:
    values = {
        "external_id": "42",
        "title": "Engineer",
        "source_url": "https://job-boards.greenhouse.io/acme/jobs/42",
        "apply_urls": ("https://job-boards.greenhouse.io/acme/jobs/42/apply",),
    }
    values.update(overrides)
    return RawPosting(**values)


def test_raw_posting_phase_h_fields_default_none():
    posting = _posting()
    assert posting.company_raw is None
    assert posting.employment_type_raw is None
    assert posting.remote_raw is None
    assert posting.updated_at_raw is None


def test_greenhouse_posting_still_constructs_with_base_defaults():
    posting = GreenhousePosting(
        external_id="42",
        title="Engineer",
        source_url="https://job-boards.greenhouse.io/acme/jobs/42",
        apply_urls=(),
        tenant_key="acme",
        source_id="src-1",
        internal_job_id=42,
        company_name="Acme",
        updated_at_raw="2026-12-01T00:00:00Z",
        departments=(),
        offices=(),
    )
    assert posting.updated_at_raw == "2026-12-01T00:00:00Z"
    assert posting.company_raw is None


def test_listing_page_proof_fields_default_none():
    page = ListingPage(postings=())
    assert page.total_expected is None
    assert page.http_status is None


def test_greenhouse_url_policy_registered():
    register_platform_policies()
    policy = platform_url_policy("greenhouse")
    assert policy is not None
    assert "job-boards.greenhouse.io" in policy.approved_hosts
    assert platform_url_policy("no-such-platform") is None


def test_validate_posting_accepts_greenhouse_url():
    accepted, reason = validate_posting(_posting(), "greenhouse")
    assert accepted is not None and reason is None


def test_validate_posting_rejects_per_posting():
    accepted, reason = validate_posting(_posting(title="  "), "greenhouse")
    assert accepted is None and reason == "missing_title"
    accepted, reason = validate_posting(
        _posting(source_url="https://evil.example.com/jobs/42"), "greenhouse"
    )
    assert accepted is None and reason == "invalid_source_url"
    accepted, reason = validate_posting(_posting(), "unregistered-platform")
    assert accepted is None and reason == "no_url_policy"


def test_validate_posting_filters_bad_apply_urls_without_rejecting():
    accepted, reason = validate_posting(
        _posting(
            apply_urls=(
                "https://job-boards.greenhouse.io/acme/jobs/42/apply",
                "javascript:alert(1)",
            )
        ),
        "greenhouse",
    )
    assert reason is None
    assert accepted is not None
    assert accepted.apply_urls == ("https://job-boards.greenhouse.io/acme/jobs/42/apply",)


def test_normalizer_salary_requires_evidence():
    honest = normalize_posting(_posting(salary_raw="competitive"))
    assert honest.salary_min is None and honest.salary_currency is None
    parsed = normalize_posting(_posting(salary_raw="$100k - $120k per year"))
    assert parsed.salary_min == 100000
    assert parsed.salary_max == 120000
    assert parsed.salary_currency == "USD"


def test_normalizer_naive_timestamp_is_none():
    normalized = normalize_posting(_posting(posted_at_raw="2026-12-01T10:00:00"))
    assert normalized.posted_at is None
    aware = normalize_posting(_posting(posted_at_raw="2026-12-01T10:00:00Z"))
    assert aware.posted_at is not None
