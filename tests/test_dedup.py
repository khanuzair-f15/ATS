"""Dedup tests (contract C-3): pure, no DB.

Same job cross-posted must merge; distinct jobs at the same company must
not; different companies never merge; canonical choice is deterministic.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from jobindex.connectors.base import RawPosting
from jobindex.connectors.greenhouse import GreenhousePosting, _description
from jobindex.dedup import (
    CanonicalCandidate,
    blocking_key,
    choose_canonical,
    is_duplicate,
    match_score,
    title_fingerprint,
)
from jobindex.normalize import NormalizedPosting, normalize_posting

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "greenhouse"


def normalized(
    title: str = "Software Engineer",
    company: str = "Acme Inc",
    location: str | None = "Austin, TX",
    **overrides: object,
) -> NormalizedPosting:
    fields: dict[str, object] = {
        "external_id": "1",
        "title": title,
        "source_url": "https://example.com/jobs/1",
        "apply_urls": (),
        "location_raw": location,
        "raw": {"company_name": company},
    }
    fields.update(overrides)
    return normalize_posting(RawPosting(**fields))  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Fingerprint and blocking
# ---------------------------------------------------------------------------


def test_title_fingerprint_normalizes_variants() -> None:
    assert title_fingerprint("Sr. Software Engineer") == title_fingerprint(
        "Senior Software Engineer"
    )
    assert title_fingerprint("Engineer II") == title_fingerprint("Engineer 2")
    assert title_fingerprint("Backend Engineer (Remote)") == title_fingerprint("Engineer, Backend")
    assert title_fingerprint("  SOFTWARE   ENGINEER ") == "engineer software"
    assert title_fingerprint("") == ""


def test_blocking_key_groups_same_company_and_title() -> None:
    a = normalized(company="Acme, Inc.")
    b = normalized(company="ACME LLC", title="Engineer, Software")
    assert blocking_key(a) == blocking_key(b)
    other = normalized(company="Globex")
    assert blocking_key(a) != blocking_key(other)


# ---------------------------------------------------------------------------
# Duplicate decisions
# ---------------------------------------------------------------------------


def test_same_job_cross_posted_merges() -> None:
    a = normalized()
    b = normalized(company="ACME LLC", location="Austin, Texas")
    assert is_duplicate(a, b)
    assert match_score(a, b) == 1.0


def test_cross_posted_title_variants_merge() -> None:
    a = normalized(title="Sr. Backend Engineer")
    b = normalized(title="Senior Backend Engineer (Remote)", location="Remote - US")
    assert is_duplicate(a, b)


def test_different_company_never_merges() -> None:
    a = normalized(company="Acme")
    b = normalized(company="Globex")
    assert not is_duplicate(a, b)
    assert match_score(a, b) == 0.0


def test_unknown_company_never_merges() -> None:
    a = normalized(company="")
    b = normalized(company="")
    assert a.company_normalized == ""
    assert not is_duplicate(a, b)


@pytest.mark.parametrize(
    "other_title",
    [
        "Product Manager",
        "Senior Software Engineer",  # seniority differs: distinct role
        "Software Engineer, Backend",  # subset title: conservative no-merge
        "Frontend Engineer",
        "Software Engineering Manager",
    ],
)
def test_distinct_jobs_same_company_do_not_merge(other_title: str) -> None:
    assert not is_duplicate(normalized(), normalized(title=other_title))


def test_conflicting_country_blocks_merge() -> None:
    a = normalized(location="Austin, TX")
    b = normalized(location="Berlin, Germany")
    assert not is_duplicate(a, b)
    assert match_score(a, b) < 0.85


def test_conflicting_employment_type_blocks_merge() -> None:
    a = normalized(raw={"company_name": "Acme", "employment_type": "Full-time"})
    b = normalized(raw={"company_name": "Acme", "employment_type": "Contract"})
    assert not is_duplicate(a, b)


def test_conflicting_city_blocks_merge() -> None:
    a = normalized(location="Austin, TX")
    b = normalized(location="Denver, CO")
    assert not is_duplicate(a, b)


def test_remote_jobs_with_different_hub_cities_merge() -> None:
    a = normalized(location="Remote - Austin, TX")
    b = normalized(location="Remote - Denver, CO")
    assert a.remote_status.value == "remote"
    assert is_duplicate(a, b)


def test_remote_vs_onsite_blocks_merge() -> None:
    a = normalized(location="Remote - US")
    b = normalized(location="On-site - Austin, TX")
    assert not is_duplicate(a, b)


def test_threshold_parameter_is_honored() -> None:
    a = normalized(title="Software Engineer")
    b = normalized(title="Senior Software Engineer")
    assert not is_duplicate(a, b)  # similarity 2/3 < 0.85
    assert is_duplicate(a, b, threshold=0.6)


def test_match_score_ordering_and_bounds() -> None:
    base = normalized()
    identical = normalized()
    similar = normalized(title="Software Engineer, Platform")
    unrelated = normalized(title="Data Analyst")
    assert match_score(base, identical) > match_score(base, similar)
    assert match_score(base, similar) > match_score(base, unrelated)
    for other in (identical, similar, unrelated):
        assert 0.0 <= match_score(base, other) <= 1.0


# ---------------------------------------------------------------------------
# Canonical choice
# ---------------------------------------------------------------------------

T1 = datetime(2026, 1, 1, tzinfo=UTC)
T2 = datetime(2026, 2, 1, tzinfo=UTC)


def candidate(
    cid: str, *, live: bool = True, first_seen: datetime = T1, description: str = "x"
) -> CanonicalCandidate:
    return CanonicalCandidate(
        id=cid, is_live=live, first_seen_at=first_seen, description_text=description
    )


def test_choose_canonical_prefers_live_then_earliest() -> None:
    candidates = [
        candidate("a", live=False, first_seen=T1),
        candidate("b", live=True, first_seen=T2),
        candidate("c", live=True, first_seen=T1),
    ]
    assert candidates[choose_canonical(candidates)].id == "c"


def test_choose_canonical_prefers_richest_description_then_lowest_id() -> None:
    candidates = [
        candidate("b", description="short"),
        candidate("a", description="a much richer description"),
        candidate("c", description="a much richer description"),
    ]
    assert candidates[choose_canonical(candidates)].id == "a"


def test_choose_canonical_is_deterministic_under_shuffle() -> None:
    candidates = [
        candidate("b", description="rich description here"),
        candidate("a", description="rich description here"),
        candidate("c", live=False, description="rich description here"),
    ]
    first = candidates[choose_canonical(candidates)].id
    shuffled = [candidates[2], candidates[0], candidates[1]]
    assert shuffled[choose_canonical(shuffled)].id == first == "a"
    assert choose_canonical(candidates) == choose_canonical(candidates)


def test_choose_canonical_accepts_mappings_and_objects() -> None:
    mappings = [
        {"id": "x", "live_occurrence_count": 0, "first_seen_at": T1, "description_len": 99},
        {"id": "y", "live_occurrence_count": 2, "first_seen_at": T2, "description_len": 1},
    ]
    assert mappings[choose_canonical(mappings)]["id"] == "y"
    objects = [
        SimpleNamespace(id="x", status="closed", first_seen_at=T1, description_text="rich"),
        SimpleNamespace(id="y", status="open", first_seen_at=T2, description_text=""),
    ]
    assert objects[choose_canonical(objects)].id == "y"


def test_choose_canonical_accepts_ingestion_carrier_shape() -> None:
    # Track D's carrier: job_id / has_live_occurrence / description_length.
    carriers = [
        SimpleNamespace(
            job_id="x", has_live_occurrence=False, first_seen_at=T1, description_length=99
        ),
        SimpleNamespace(
            job_id="y", has_live_occurrence=True, first_seen_at=T2, description_length=1
        ),
        SimpleNamespace(
            job_id="z",
            has_live_occurrence=True,
            first_seen_at=T2,
            description_length=50,
            normalized=SimpleNamespace(description_text="ignored: length wins"),
        ),
    ]
    assert carriers[choose_canonical(carriers)].job_id == "z"


def test_choose_canonical_empty_raises() -> None:
    with pytest.raises(ValueError, match="at least one candidate"):
        choose_canonical([])


# ---------------------------------------------------------------------------
# Greenhouse fixture cross-post
# ---------------------------------------------------------------------------


def _greenhouse_normalized(job: dict[str, object], location: str) -> NormalizedPosting:
    posting = GreenhousePosting(
        external_id=str(job["id"]),
        title=str(job["title"]).strip(),
        source_url=f"https://job-boards.greenhouse.io/atlas/jobs/{job['id']}",
        apply_urls=(),
        description_html=_description(job.get("content")),  # type: ignore[arg-type]
        location_raw=location,
        posted_at_raw=None,
        updated_at_raw=job.get("updated_at"),  # type: ignore[arg-type]
        internal_job_id=None,
        company_name="Atlas",
        departments=(),
        offices=(),
        raw=job,
        tenant_key="atlas",
        source_id="atlas",
    )
    return normalize_posting(posting)


def test_greenhouse_cross_post_merges_but_distinct_roles_do_not() -> None:
    body = json.loads((FIXTURES / "atlas.json").read_text(encoding="utf-8"))
    original = _greenhouse_normalized(body["jobs"][0], "London")
    cross_post = _greenhouse_normalized(body["jobs"][0], "London, UK")
    distinct = _greenhouse_normalized(body["jobs"][1], "London")  # "Engineer II"
    assert is_duplicate(original, cross_post)
    assert not is_duplicate(original, distinct)
