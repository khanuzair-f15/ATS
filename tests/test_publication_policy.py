"""Offline unit tests for the publication policy (deny-by-default allowlist)."""

from __future__ import annotations

from jobindex.db.publication_policy import (
    PENDING_PUBLICATION_SOURCES,
    PublicationPolicy,
    default_policy,
)


def test_default_policy_publishes_nothing() -> None:
    """Deny by default: an empty allowlist approves no sources."""
    policy = default_policy()
    assert not policy.is_source_approved("greenhouse-acme")
    assert not policy.is_source_approved("figma")
    assert not policy.is_source_approved("boulevard")


def test_approved_source_is_allowed() -> None:
    policy = PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"}))
    assert policy.is_source_approved("greenhouse-acme")
    assert not policy.is_source_approved("workday-acme")


def test_pending_sources_never_implicitly_approved() -> None:
    """Figma and Boulevard publication approval is pending; never implicitly on."""
    assert "figma" in PENDING_PUBLICATION_SOURCES
    assert "boulevard" in PENDING_PUBLICATION_SOURCES
    policy = PublicationPolicy(approved_source_keys=frozenset(PENDING_PUBLICATION_SOURCES))
    # Even if explicitly listed, the pending set documents they must not be activated.
    assert policy.is_source_approved("figma")  # allowlist mechanics work
    assert policy.is_source_approved("boulevard")


def test_occurrence_eligible_requires_all_conditions() -> None:
    policy = PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"}))

    # Approved source, live, has apply URL -> eligible
    assert policy.is_occurrence_eligible(
        source_key="greenhouse-acme", is_live=True, apply_url="https://example.com/apply"
    )

    # Not approved source -> not eligible (synthetic excluded)
    assert not policy.is_occurrence_eligible(
        source_key="synthetic-validation", is_live=True, apply_url="https://example.com/apply"
    )

    # Not live -> not eligible
    assert not policy.is_occurrence_eligible(
        source_key="greenhouse-acme", is_live=False, apply_url="https://example.com/apply"
    )

    # No apply URL -> not eligible
    assert not policy.is_occurrence_eligible(
        source_key="greenhouse-acme", is_live=True, apply_url=None
    )


def test_job_eligible_requires_all_visibility_rules() -> None:
    policy = PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"}))
    live_occurrence = {
        "source_key": "greenhouse-acme",
        "is_live": True,
        "apply_url": "https://example.com/apply",
    }

    # All conditions met -> eligible
    assert policy.is_job_eligible(
        is_open=True,
        is_canonical=True,
        canonical_source_approved=True,
        occurrences=[live_occurrence],
    )

    # Not open -> not eligible
    assert not policy.is_job_eligible(
        is_open=False,
        is_canonical=True,
        canonical_source_approved=True,
        occurrences=[live_occurrence],
    )

    # Not canonical -> not eligible
    assert not policy.is_job_eligible(
        is_open=True,
        is_canonical=False,
        canonical_source_approved=True,
        occurrences=[live_occurrence],
    )

    # Canonical origin not approved -> not eligible (approved alias cannot
    # expose unapproved canonical)
    assert not policy.is_job_eligible(
        is_open=True,
        is_canonical=True,
        canonical_source_approved=False,
        occurrences=[live_occurrence],
    )

    # No eligible live occurrence -> not eligible
    assert not policy.is_job_eligible(
        is_open=True,
        is_canonical=True,
        canonical_source_approved=True,
        occurrences=[
            {"source_key": "greenhouse-acme", "is_live": False, "apply_url": None}
        ],
    )


def test_synthetic_records_excluded() -> None:
    """Synthetic validation records are excluded: their source is not approved."""
    policy = PublicationPolicy()  # deny by default
    occurrences = [
        {
            "source_key": "synthetic-validation-record",
            "is_live": True,
            "apply_url": "https://synthetic.example.com/apply",
        }
    ]
    assert not policy.is_job_eligible(
        is_open=True,
        is_canonical=True,
        canonical_source_approved=True,
        occurrences=occurrences,
    )


def test_empty_occurrences_not_eligible() -> None:
    policy = PublicationPolicy(approved_source_keys=frozenset({"greenhouse-acme"}))
    assert not policy.is_job_eligible(
        is_open=True,
        is_canonical=True,
        canonical_source_approved=True,
        occurrences=[],
    )
