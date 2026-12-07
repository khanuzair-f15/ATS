"""Offline tests for NULLS LAST keyset pagination (T3 work item 2).

The Python reference is checked against brute-force sort-and-slice over
synthetic rows covering the dated->NULL transition, all-NULL pages and
mixed pages. SQL equivalence on real PostgreSQL lives in the db-marked
tests (test_db_pg.py); here the generated SQL text is pinned structurally.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

from jobindex.skills.matching.keyset import (
    ORDER_BY_SQL,
    MatchKey,
    is_after,
    keyset_predicate,
    page_after,
    sort_key,
)

BASE = datetime(2026, 11, 1, tzinfo=UTC)


def row(score: int, day: int | None, job_id: int) -> MatchKey:
    return MatchKey(
        score=score,
        sort_at=None if day is None else BASE + timedelta(days=day),
        job_id=job_id,
    )


def walk(rows: list[MatchKey], page_size: int) -> list[int]:
    """Walk all pages via the reference; return the concatenated job ids."""
    seen: list[int] = []
    cursor: MatchKey | None = None
    while True:
        page = page_after(rows, cursor, page_size)
        if not page:
            return seen
        seen.extend(r.job_id for r in page)
        cursor = page[-1]


def test_order_by_sql_is_the_frozen_order() -> None:
    assert ORDER_BY_SQL == "final_score DESC, sort_at DESC NULLS LAST, id ASC"


def test_dated_to_null_transition_boundary() -> None:
    rows = [
        row(100, 5, 1),
        row(100, 3, 2),
        row(100, None, 3),
        row(100, None, 4),
        row(90, 9, 5),
    ]
    ordered = sorted(rows, key=sort_key)
    assert [r.job_id for r in ordered] == [1, 2, 3, 4, 5]
    # Page ending exactly at the last dated row: next page starts in NULLs.
    assert [r.job_id for r in page_after(rows, row(100, 3, 2), 10)] == [3, 4, 5]
    # Page ending inside the NULL region: dated rows never reappear.
    assert [r.job_id for r in page_after(rows, row(100, None, 3), 10)] == [4, 5]


def test_all_null_pages() -> None:
    rows = [row(50, None, i) for i in (3, 1, 2)] + [row(60, None, 9)]
    assert walk(rows, 2) == [9, 1, 2, 3]
    assert walk(rows, 1) == [9, 1, 2, 3]


def test_mixed_pages_walk_equals_full_order() -> None:
    rng = random.Random(20261208)  # noqa: S311 - seeded synthetic rows
    rows = [
        MatchKey(
            score=rng.choice([0, 100, 250, 500, 500, 900]),
            sort_at=None if rng.random() < 0.3 else BASE + timedelta(days=rng.randrange(30)),
            job_id=i,
        )
        for i in range(1, 301)
    ]
    expected = [r.job_id for r in sorted(rows, key=sort_key)]
    for page_size in (1, 2, 7, 20, 64, 500):
        assert walk(rows, page_size) == expected


def test_is_after_matches_sort_position() -> None:
    rng = random.Random(7)  # noqa: S311 - seeded synthetic rows
    rows = [
        MatchKey(
            score=rng.choice([10, 20, 20]),
            sort_at=None if rng.random() < 0.4 else BASE + timedelta(days=rng.randrange(5)),
            job_id=i,
        )
        for i in range(1, 80)
    ]
    ordered = sorted(rows, key=sort_key)
    for i, cursor in enumerate(ordered):
        for j, candidate in enumerate(ordered):
            assert is_after(candidate, cursor) == (j > i)


def test_score_dominates_null_region() -> None:
    # A lower-score dated row still follows a higher-score NULL row.
    assert is_after(row(90, 9, 5), row(100, None, 4))
    assert not is_after(row(100, 9, 5), row(90, None, 4))


def test_equal_timestamp_tiebreaks_on_id() -> None:
    rows = [row(100, 5, 3), row(100, 5, 1), row(100, 5, 2)]
    assert walk(rows, 1) == [1, 2, 3]


def test_empty_and_exhausted_pages() -> None:
    rows = [row(100, 5, 1)]
    assert page_after(rows, row(100, 5, 1), 10) == []
    assert page_after([], None, 10) == []
    assert page_after(rows, None, 0) == []


def test_sql_predicate_dated_cursor_has_explicit_null_branch() -> None:
    sql, params = keyset_predicate(row(8123, 5, 42))
    assert "sort_at IS NULL" in sql
    assert "final_score < $1" in sql
    assert "sort_at < $2" in sql
    assert "id > $3" in sql
    assert params == (8123, BASE + timedelta(days=5), 42)


def test_sql_predicate_null_cursor_excludes_dated_rows() -> None:
    sql, params = keyset_predicate(row(8123, None, 42))
    assert "sort_at IS NULL" in sql
    assert "sort_at <" not in sql  # no dated comparison in the NULL branch
    assert params == (8123, 42)
