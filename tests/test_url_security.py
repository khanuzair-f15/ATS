"""Offline unit tests for source-specific URL security validation."""

from __future__ import annotations

from jobindex.db.url_security import (
    SourceUrlPolicy,
    UrlSecurityError,
    parse_and_validate_url,
    register_url_policy,
    validate_application_urls,
    validate_source_url,
)

GREENHOUSE_POLICY = SourceUrlPolicy(
    approved_hosts=frozenset({"boards.greenhouse.io", "job-boards.greenhouse.io"}),
    board_hosts=frozenset({"boards.greenhouse.io"}),
    application_path_prefixes=frozenset({"/acme/jobs/"}),
    require_https=True,
    allow_userinfo=False,
)


def test_valid_https_application_url() -> None:
    register_url_policy("greenhouse-acme", GREENHOUSE_POLICY)
    parsed = parse_and_validate_url(
        "https://boards.greenhouse.io/acme/jobs/123",
        policy=GREENHOUSE_POLICY,
        is_application_url=True,
    )
    assert parsed is not None
    assert parsed.scheme == "https"
    assert parsed.host == "boards.greenhouse.io"
    assert parsed.is_board_url is True
    assert parsed.path == "/acme/jobs/123"


def test_http_url_rejected() -> None:
    try:
        parse_and_validate_url(
            "http://boards.greenhouse.io/acme/jobs/123",
            policy=GREENHOUSE_POLICY,
            is_application_url=True,
        )
        raise AssertionError("expected UrlSecurityError for http URL")
    except UrlSecurityError:
        pass


def test_javascript_scheme_rejected() -> None:
    try:
        parse_and_validate_url(
            "javascript:alert(1)",
            policy=GREENHOUSE_POLICY,
        )
        raise AssertionError("expected UrlSecurityError for javascript scheme")
    except UrlSecurityError:
        pass


def test_userinfo_rejected() -> None:
    try:
        parse_and_validate_url(
            "https://user:pass@boards.greenhouse.io/acme/jobs/123",
            policy=GREENHOUSE_POLICY,
        )
        raise AssertionError("expected UrlSecurityError for userinfo")
    except UrlSecurityError:
        pass


def test_unapproved_host_rejected() -> None:
    try:
        parse_and_validate_url(
            "https://evil.example.com/jobs/123",
            policy=GREENHOUSE_POLICY,
        )
        raise AssertionError("expected UrlSecurityError for unapproved host")
    except UrlSecurityError:
        pass


def test_deceptive_hostname_suffix_rejected() -> None:
    """evil.com.greenhouse.io is NOT greenhouse.io."""
    try:
        parse_and_validate_url(
            "https://evil.com.greenhouse.io/acme/jobs/123",
            policy=GREENHOUSE_POLICY,
        )
        raise AssertionError("expected UrlSecurityError for deceptive host")
    except UrlSecurityError:
        pass


def test_unapproved_port_rejected() -> None:
    try:
        parse_and_validate_url(
            "https://boards.greenhouse.io:8443/acme/jobs/123",
            policy=GREENHOUSE_POLICY,
        )
        raise AssertionError("expected UrlSecurityError for unapproved port")
    except UrlSecurityError:
        pass


def test_application_url_wrong_path_rejected() -> None:
    """Application URL must start with /jobs/ on Greenhouse."""
    try:
        parse_and_validate_url(
            "https://boards.greenhouse.io/acme/company",
            policy=GREENHOUSE_POLICY,
            is_application_url=True,
        )
        raise AssertionError("expected UrlSecurityError for wrong path")
    except UrlSecurityError:
        pass


def test_board_url_without_application_path_ok() -> None:
    """Board URLs (not application URLs) don't need /jobs/ prefix."""
    parsed = parse_and_validate_url(
        "https://boards.greenhouse.io/acme",
        policy=GREENHOUSE_POLICY,
        is_application_url=False,
    )
    assert parsed is not None
    assert parsed.is_board_url is True


def test_none_url_returns_none() -> None:
    assert parse_and_validate_url(None, policy=GREENHOUSE_POLICY) is None


def test_validate_application_urls_drops_invalid() -> None:
    """Invalid URLs are silently dropped from the list."""
    safe = validate_application_urls(
        [
            "https://boards.greenhouse.io/acme/jobs/123",
            "javascript:alert(1)",
            "http://boards.greenhouse.io/acme/jobs/456",
        ],
        policy=GREENHOUSE_POLICY,
    )
    assert safe == ["https://boards.greenhouse.io/acme/jobs/123"]


def test_validate_source_url_invalid_returns_none() -> None:
    assert (
        validate_source_url("http://evil.example.com", policy=GREENHOUSE_POLICY)
        is None
    )
    assert (
        validate_source_url("https://boards.greenhouse.io/acme", policy=GREENHOUSE_POLICY)
        is not None
    )


def test_no_policy_means_no_approved_urls() -> None:
    """Deny by default: source with no approved hosts rejects all URLs."""
    try:
        parse_and_validate_url(
            "https://boards.greenhouse.io/acme/jobs/123",
            policy=SourceUrlPolicy(approved_hosts=frozenset()),
            is_application_url=True,
        )
        raise AssertionError("expected UrlSecurityError for unapproved host")
    except UrlSecurityError:
        pass


def test_tenant_suffix_policy_single_label_only() -> None:
    from jobindex.db.url_security import SourceUrlPolicy, validate_source_url

    policy = SourceUrlPolicy(
        approved_host_suffixes=frozenset({".jobs.personio.com"}),
        require_https=True,
    )
    assert validate_source_url("https://acme.jobs.personio.com/job/1", policy=policy)
    assert validate_source_url("https://evil.acme.jobs.personio.com/job/1", policy=policy) is None
    assert validate_source_url("https://jobs.personio.com/job/1", policy=policy) is None
    assert (
        validate_source_url("https://acme.jobs.personio.com.evil.com/job/1", policy=policy)
        is None
    )
    assert validate_source_url("http://acme.jobs.personio.com/job/1", policy=policy) is None
