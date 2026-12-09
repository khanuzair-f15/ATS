"""Conflict-free partition tests (C-3 amendment, 2026-12-09): pure, no DB.

Unknown-attribute bridges must not merge components carrying known
hard-attribute conflicts; the partition is deterministic and
ingestion-order independent; the 0.85 threshold and remote-location
exceptions are retained.
"""

from __future__ import annotations

import itertools
import random

from jobindex.db.enums import EmploymentType, RemoteStatus
from jobindex.dedup import (
    hard_conflict,
    is_duplicate,
    partition_conflict_free,
    title_tokens,
)
from jobindex.normalize import NormalizedPosting


def posting(
    title: str = "Senior Software Engineer",
    *,
    country: str | None = "US",
    city: str | None = "Austin",
    employment: EmploymentType = EmploymentType.FULL_TIME,
    remote: RemoteStatus = RemoteStatus.UNKNOWN,
) -> NormalizedPosting:
    return NormalizedPosting(
        title=title,
        company="Acme Inc",
        company_normalized="acme",
        city_raw=city,
        region_raw=None,
        country_code=country,
        location_raw=None,
        remote_status=remote,
        employment_type=employment,
        salary_min=None,
        salary_max=None,
        salary_currency=None,
        salary_period=None,
        salary_is_estimated=False,
        posted_at=None,
        description_text="",
    )


def _partition(postings: list[NormalizedPosting]) -> frozenset[frozenset[int]]:
    def sig(p: NormalizedPosting) -> tuple:
        return (
            p.company_normalized,
            title_tokens(p.title),
            p.country_code or None,
            p.employment_type,
            p.city_raw.casefold() if p.city_raw else None,
            p.remote_status,
        )

    sig_ids: dict[tuple, int] = {}
    sig_of = [sig_ids.setdefault(sig(p), len(sig_ids)) for p in postings]
    reps: dict[int, int] = {}
    for i, s in enumerate(sig_of):
        reps.setdefault(s, i)
    sig_neighbours = {
        s: frozenset(
            t for t, j in reps.items() if is_duplicate(postings[reps[s]], postings[j])
        )
        for s in reps
    }
    order_keys = [(f"{i:04d}",) for i in range(len(postings))]
    groups = partition_conflict_free(postings, sig_of, sig_neighbours, order_keys)
    return frozenset(frozenset(g) for g in groups)


def _assert_conflict_free(postings: list[NormalizedPosting], groups) -> None:
    for group in groups:
        for a, b in itertools.combinations(sorted(group), 2):
            assert not hard_conflict(postings[a], postings[b]), (a, b)


def test_unknown_bridge_never_merges_conflicting_sides() -> None:
    postings = [
        posting(country="US", city="Austin"),
        posting(country=None, city=None),  # bridge
        posting(country="CA", city="Toronto"),
    ]
    groups = _partition(postings)
    # CA side is signature-smallest: bridge attaches there; US separate.
    assert groups == frozenset({frozenset({1, 2}), frozenset({0})})
    _assert_conflict_free(postings, groups)


def test_partition_ingestion_order_independent() -> None:
    postings = [
        posting(country="US", city="Austin"),
        posting(country=None, city=None),
        posting(country="CA", city="Toronto"),
        posting(country="US", city="Austin"),
        posting(country=None, city="Austin"),
        posting(country="CA", city=None),
        posting(title="Data Engineer", country="US", city="Austin"),
        posting(title="Data Engineer", country=None, city=None),
        posting(title="Data Engineer", country="DE", city="Berlin"),
    ]
    base = _partition(postings)
    _assert_conflict_free(postings, base)
    rng = random.Random(20261209)  # noqa: S311 - seeded test shuffle
    for _ in range(40):
        perm = list(range(len(postings)))
        rng.shuffle(perm)
        shuffled = [postings[i] for i in perm]
        got = _partition(shuffled)
        remapped = frozenset(frozenset(perm[i] for i in g) for g in got)
        assert remapped == base


def test_remote_city_waiver_retained() -> None:
    postings = [
        posting(city="Austin", remote=RemoteStatus.REMOTE),
        posting(city="Denver", remote=RemoteStatus.REMOTE),
        posting(city="Denver", remote=RemoteStatus.ONSITE),
    ]
    groups = _partition(postings)
    assert groups == frozenset({frozenset({0, 1}), frozenset({2})})
    _assert_conflict_free(postings, groups)


def test_bridge_conflicting_with_every_side_stays_separate() -> None:
    # Bridge knows employment FULL_TIME; sides are PART_TIME in US/CA.
    # Pairwise the bridge duplicates neither side (employment block),
    # so it must remain its own group.
    postings = [
        posting(country="US", employment=EmploymentType.PART_TIME),
        posting(country=None, city=None, employment=EmploymentType.FULL_TIME),
        posting(country="CA", city="Toronto", employment=EmploymentType.PART_TIME),
    ]
    groups = _partition(postings)
    assert groups == frozenset({frozenset({0}), frozenset({1}), frozenset({2})})


def test_multi_bridge_chain_splits_at_conflict() -> None:
    # US - bridge1 - bridge2 - DE chain of pairwise duplicates.
    postings = [
        posting(country="US", city="Austin"),
        posting(country=None, city=None),
        posting(country=None, city=None, title="Senior Software Engineer Platform"),
        posting(country="DE", city="Berlin", title="Senior Software Engineer Platform"),
    ]
    groups = _partition(postings)
    _assert_conflict_free(postings, groups)
    group_of = {i: g for g in groups for i in g}
    assert group_of[0] is not group_of[3]


def test_co_membership_preserves_steal_union_but_not_conflict() -> None:
    # Steal case: A1 (Data) co-clustered with A2 (now Platform);
    # co-membership keeps the union when conflict-free.
    postings = [
        posting(title="Data Engineer"),
        posting(title="Platform Engineer"),
        posting(title="Platform Engineer"),
    ]
    groups = _partition(postings)
    assert groups == frozenset({frozenset({0}), frozenset({1, 2})})

    def sig(p: NormalizedPosting) -> tuple:
        return (
            p.company_normalized, title_tokens(p.title), p.country_code or None,
            p.employment_type, p.city_raw.casefold() if p.city_raw else None,
            p.remote_status,
        )

    sig_ids: dict[tuple, int] = {}
    sig_of = [sig_ids.setdefault(sig(p), len(sig_ids)) for p in postings]
    reps: dict[int, int] = {}
    for i, s in enumerate(sig_of):
        reps.setdefault(s, i)
    sig_neighbours = {
        s: frozenset(
            t for t, j in reps.items() if is_duplicate(postings[reps[s]], postings[j])
        )
        for s in reps
    }
    co = {sig_of[0]: frozenset({sig_of[1]}), sig_of[1]: frozenset({sig_of[0]})}
    groups = partition_conflict_free(
        postings, sig_of, sig_neighbours, [(f"{i}",) for i in range(3)],
        co_neighbours=co,
    )
    assert frozenset(frozenset(g) for g in groups) == frozenset({frozenset({0, 1, 2})})


def test_no_conflict_component_unchanged() -> None:
    postings = [posting() for _ in range(5)] + [
        posting(title="Data Engineer"),
        posting(title="Data Engineer", city=None),
    ]
    groups = _partition(postings)
    assert groups == frozenset({frozenset({0, 1, 2, 3, 4}), frozenset({5, 6})})
