"""NULL-aware keyset pagination for match ordering.

Frozen total order (Gate 1 freeze section 5, NULL policy accepted
2026-12-08)::

    final_score DESC, sort_at DESC NULLS LAST, id ASC

``sort_at`` is nullable: undated jobs sort after every dated job of equal
score. A naive ``(final_score, sort_at, id) < (...)`` row comparison is
wrong under SQL three-valued logic (comparisons with NULL yield UNKNOWN,
silently dropping the whole NULL region), so the predicate is expanded
explicitly for both cursor positions:

- cursor in the dated region: later rows are lower scores, or equal score
  with an earlier ``sort_at``, or equal score with ``sort_at IS NULL``
  (the entire NULL region follows), or equal score and ``sort_at`` with a
  larger ``id``;
- cursor in the NULL region: later rows are lower scores, or equal score
  with ``sort_at IS NULL`` and a larger ``id`` (dated rows of equal score
  all precede the cursor and must not reappear).

The pure-Python reference (``is_after`` / ``page_after``) implements the
same semantics and is proven equivalent to the SQL predicate on synthetic
rows, including on disposable PostgreSQL (db-marked tests). Per W1
evidence, a match page costs O(E) because the score is computed, not
indexed; keyset discipline here buys correctness (no duplicates for
unchanged rows, no OFFSET blow-up), not cheap pages.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

ORDER_BY_SQL = "final_score DESC, sort_at DESC NULLS LAST, id ASC"


@dataclass(frozen=True)
class MatchKey:
    """One row's position in the frozen match order."""

    score: int
    sort_at: datetime | None
    job_id: int


def sort_key(key: MatchKey) -> tuple[int, int, float, int]:
    """Return a Python sort key reproducing ``ORDER_BY_SQL`` ascending.

    Dated rows precede NULL rows within equal score; dated rows order by
    descending timestamp. Timestamps compare by epoch seconds so aware and
    naive datetimes never mix (callers pass aware UTC datetimes).
    """
    if key.sort_at is None:
        return (-key.score, 1, 0.0, key.job_id)
    ts = key.sort_at
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return (-key.score, 0, -ts.timestamp(), key.job_id)


def is_after(row: MatchKey, cursor: MatchKey) -> bool:
    """Return True iff ``row`` sorts strictly after ``cursor`` (SQL semantics)."""
    if row.score != cursor.score:
        return row.score < cursor.score
    if cursor.sort_at is None:
        # Cursor in the NULL region: only NULL rows with larger id follow.
        return row.sort_at is None and row.job_id > cursor.job_id
    if row.sort_at is None:
        # The whole NULL region follows every dated row of equal score.
        return True
    if row.sort_at != cursor.sort_at:
        return row.sort_at < cursor.sort_at
    return row.job_id > cursor.job_id


def page_after(rows: list[MatchKey], cursor: MatchKey | None, limit: int) -> list[MatchKey]:
    """Reference pagination: rows strictly after ``cursor``, ordered, capped."""
    if limit < 0:
        raise ValueError(f"limit must be >= 0, got {limit}")
    ordered = sorted(rows, key=sort_key)
    if cursor is not None:
        ordered = [r for r in ordered if is_after(r, cursor)]
    return ordered[:limit]


def keyset_predicate(cursor: MatchKey) -> tuple[str, tuple[object, ...]]:
    """Return ``(sql, params)`` selecting rows strictly after ``cursor``.

    SQL uses PostgreSQL ``$n`` placeholders over columns ``final_score``,
    ``sort_at`` and ``id``. Dated cursor: ``$1`` score, ``$2`` sort_at,
    ``$3`` id. NULL-region cursor: ``$1`` score, ``$2`` id. The predicate
    is a fragment to AND into a WHERE clause; pair it with
    ``ORDER BY`` + ``ORDER_BY_SQL`` and a LIMIT.
    """
    if cursor.sort_at is not None:
        sql = (
            "(final_score < $1"
            " OR (final_score = $1 AND (sort_at < $2 OR sort_at IS NULL"
            " OR (sort_at = $2 AND id > $3))))"
        )
        return sql, (cursor.score, cursor.sort_at, cursor.job_id)
    sql = "(final_score < $1 OR (final_score = $1 AND sort_at IS NULL AND id > $2))"
    return sql, (cursor.score, cursor.job_id)


def keyset_predicate_uuid(cursor: MatchKey) -> tuple[str, tuple[object, ...]]:
    """F-3B-7 pinned predicate typing for the real ``job.id`` uuid column.

    Identical SQL to :func:`keyset_predicate`, but the id parameter
    is bound as a ``uuid`` (decoded from the pinned cursor integer
    via ``cursor.decode_job_id``), never as a bare integer: the
    ``id > $n`` comparison must be uuid-typed in PostgreSQL. Integer
    order and PG uuid order coincide (both bytewise over the 16
    big-endian bytes), so the Python reference and the SQL predicate
    agree on ordering; the Gate 3c harness proves the equivalence on
    disposable PG16/PG17.
    """
    from jobindex.skills.matching.cursor import decode_job_id

    sql, params = keyset_predicate(cursor)
    return sql, (*params[:-1], decode_job_id(cursor.job_id))
