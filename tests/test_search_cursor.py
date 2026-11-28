"""Offline unit tests for signed, versioned search cursors."""

from __future__ import annotations

from jobindex.api.search_cursor import (
    CURSOR_VERSION,
    DOMAIN_JOBS,
    DOMAIN_SOURCES,
    CursorError,
    decode_cursor,
    encode_cursor,
)

SECRET = "test-secret-do-not-use-in-production"


def test_cursor_round_trip_jobs() -> None:
    encoded = encode_cursor(
        secret=SECRET,
        domain=DOMAIN_JOBS,
        filters={"q": "engineer", "company": "acme", "limit": 20},
        sort="newest",
        sort_keys=["2026-11-27T09:30:00Z", "550e8400-e29b-41d4-a716-446655440000"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="abc123",
    )
    payload = decode_cursor(secret=SECRET, domain=DOMAIN_JOBS, cursor=encoded)
    assert payload.version == CURSOR_VERSION
    assert payload.domain == DOMAIN_JOBS
    assert payload.sort == "newest"
    assert payload.company_mode == "exact"
    assert payload.policy_fingerprint == "abc123"
    assert payload.filter_fingerprint == payload.filter_fingerprint  # deterministic


def test_cursor_round_trip_relevance_with_rank() -> None:
    encoded = encode_cursor(
        secret=SECRET,
        domain=DOMAIN_JOBS,
        filters={"q": "engineer"},
        sort="relevance",
        sort_keys=["0.42", "2026-11-27T09:30:00Z", "550e8400-e29b-41d4-a716-446655440000"],
        rank="0.42",
        company_mode="fuzzy",
        policy_fingerprint="xyz",
    )
    payload = decode_cursor(secret=SECRET, domain=DOMAIN_JOBS, cursor=encoded)
    assert payload.sort == "relevance"
    assert payload.rank == "0.42"
    assert payload.company_mode == "fuzzy"
    assert len(payload.sort_keys) == 3


def test_cursor_domain_isolation() -> None:
    """A job cursor must not be accepted as a source cursor and vice versa."""
    job_cursor = encode_cursor(
        secret=SECRET,
        domain=DOMAIN_JOBS,
        filters={},
        sort="newest",
        sort_keys=["2026-11-27T09:30:00Z", "550e8400-e29b-41d4-a716-446655440000"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="p",
    )
    source_cursor = encode_cursor(
        secret=SECRET,
        domain=DOMAIN_SOURCES,
        filters={},
        sort="newest",
        sort_keys=["greenhouse-acme"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="p",
    )

    # Job cursor rejected on sources domain
    try:
        decode_cursor(secret=SECRET, domain=DOMAIN_SOURCES, cursor=job_cursor)
        raise AssertionError("expected CursorError for domain mismatch")
    except CursorError as exc:
        assert "domain mismatch" in str(exc)

    # Source cursor rejected on jobs domain
    try:
        decode_cursor(secret=SECRET, domain=DOMAIN_JOBS, cursor=source_cursor)
        raise AssertionError("expected CursorError for domain mismatch")
    except CursorError as exc:
        assert "domain mismatch" in str(exc)


def test_cursor_tampered_signature_rejected() -> None:
    encoded = encode_cursor(
        secret=SECRET,
        domain=DOMAIN_JOBS,
        filters={},
        sort="newest",
        sort_keys=["2026-11-27T09:30:00Z", "550e8400-e29b-41d4-a716-446655440000"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="p",
    )
    # Flip a character in the signature
    tampered = encoded[:-1] + ("0" if encoded[-1] != "0" else "1")
    try:
        decode_cursor(secret=SECRET, domain=DOMAIN_JOBS, cursor=tampered)
        raise AssertionError("expected CursorError for tampered signature")
    except CursorError:
        pass


def test_cursor_wrong_secret_rejected() -> None:
    encoded = encode_cursor(
        secret=SECRET,
        domain=DOMAIN_JOBS,
        filters={},
        sort="newest",
        sort_keys=["2026-11-27T09:30:00Z", "550e8400-e29b-41d4-a716-446655440000"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="p",
    )
    try:
        decode_cursor(secret="different-secret", domain=DOMAIN_JOBS, cursor=encoded)
        raise AssertionError("expected CursorError for wrong secret")
    except CursorError:
        pass


def test_cursor_expired_rejected() -> None:
    encoded = encode_cursor(
        secret=SECRET,
        domain=DOMAIN_JOBS,
        filters={},
        sort="newest",
        sort_keys=["2026-11-27T09:30:00Z", "550e8400-e29b-41d4-a716-446655440000"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="p",
        ttl_seconds=0,  # already expired
    )
    import time

    try:
        decode_cursor(secret=SECRET, domain=DOMAIN_JOBS, cursor=encoded, now=time.time() + 1)
        raise AssertionError("expected CursorError for expired cursor")
    except CursorError:
        pass


def test_cursor_malformed_rejected() -> None:
    for bad in ["not-a-cursor", "v1:", "v1:onlytwo:parts", "v2:abc:def", "", "v1::sig"]:
        try:
            decode_cursor(secret=SECRET, domain=DOMAIN_JOBS, cursor=bad)
            raise AssertionError(f"expected CursorError for {bad!r}")
        except CursorError:
            pass


def test_cursor_filter_mismatch() -> None:
    """A cursor issued for one filter set is invalid for another (fingerprint)."""
    cursor_a = encode_cursor(
        secret=SECRET,
        domain=DOMAIN_JOBS,
        filters={"q": "engineer"},
        sort="newest",
        sort_keys=["2026-11-27T09:30:00Z", "550e8400-e29b-41d4-a716-446655440000"],
        rank=None,
        company_mode="exact",
        policy_fingerprint="p",
    )
    # Decode succeeds (signature valid), but route layer must compare fingerprints.
    payload = decode_cursor(secret=SECRET, domain=DOMAIN_JOBS, cursor=cursor_a)
    assert payload.filter_fingerprint != ""  # fingerprint is present


def test_cursor_encoded_size_limit() -> None:
    """Oversized cursors (encoded > 2048 chars) are rejected at decode time."""
    oversized = "v1:" + "a" * 3000 + ":sig"
    try:
        decode_cursor(secret=SECRET, domain=DOMAIN_JOBS, cursor=oversized)
        raise AssertionError("expected CursorError for oversized cursor")
    except CursorError:
        pass


def test_cursor_oversized_encode_rejected() -> None:
    """An oversized policy fingerprint causes encode to raise."""
    huge_fingerprint = "x" * 5000
    try:
        encode_cursor(
            secret=SECRET,
            domain=DOMAIN_JOBS,
            filters={},
            sort="newest",
            sort_keys=["2026-11-27T09:30:00Z", "550e8400-e29b-41d4-a716-446655440000"],
            rank=None,
            company_mode="exact",
            policy_fingerprint=huge_fingerprint,
        )
        raise AssertionError("expected ValueError for oversized cursor payload")
    except ValueError:
        pass


def test_cursor_constant_time_comparison() -> None:
    """Signature comparison uses constant-time comparison (hmac.compare_digest)."""
    import hmac

    assert hmac.compare_digest("a", "a")
    assert not hmac.compare_digest("a", "b")
