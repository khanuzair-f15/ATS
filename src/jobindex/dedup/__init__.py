"""Deduplication: blocking, scoring, canonical choice (contract C-3).

Pure decision functions over `NormalizedPosting`. Dedup never deletes
occurrences; ingestion uses these decisions to assign `job.cluster_id`,
`job.is_canonical`, and `job.merged_into_job_id`. Conservative by design:
different `company_normalized` (or an unknown company on either side) is
never a duplicate, and conflicting country / employment type / city blocks
a merge even when titles match exactly.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from jobindex.db.enums import EmploymentType, RemoteStatus
from jobindex.normalize import NormalizedPosting

_TOKEN_MAP = {"sr": "senior", "jr": "junior", "ii": "2", "iii": "3", "iv": "4"}
_DROP_TOKENS = {"the", "a", "an", "and", "of", "for", "remote", "hybrid", "onsite", "level", "lvl"}


def _title_tokens(title: str) -> frozenset[str]:
    folded = unicodedata.normalize("NFKD", title.casefold())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    tokens = set()
    for token in re.findall(r"\w+", folded, flags=re.UNICODE):
        token = _TOKEN_MAP.get(token, token)
        if token not in _DROP_TOKENS:
            tokens.add(token)
    return frozenset(tokens)


def title_fingerprint(title: str) -> str:
    """Order-insensitive normalized title tokens, space-joined and sorted."""
    return " ".join(sorted(_title_tokens(title)))


def blocking_key(n: NormalizedPosting) -> str:
    """Candidate-grouping key: normalized company + title fingerprint."""
    return f"{n.company_normalized}|{title_fingerprint(n.title)}"


def title_tokens(title: str) -> frozenset[str]:
    """Public tokenization (V3fix): callers cache per title/job once."""
    return _title_tokens(title)


def token_similarity(tokens_a: frozenset[str], tokens_b: frozenset[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def _title_similarity(a: NormalizedPosting, b: NormalizedPosting) -> float:
    return token_similarity(_title_tokens(a.title), _title_tokens(b.title))


def _same_company(a: NormalizedPosting, b: NormalizedPosting) -> bool:
    return bool(a.company_normalized) and a.company_normalized == b.company_normalized


def _city_conflict(a: NormalizedPosting, b: NormalizedPosting) -> bool:
    if not a.city_raw or not b.city_raw:
        return False
    if a.city_raw.casefold() == b.city_raw.casefold():
        return False
    # Two remote postings tagged with different hub cities can be one job.
    return not (a.remote_status is RemoteStatus.REMOTE and b.remote_status is RemoteStatus.REMOTE)


def match_score(a: NormalizedPosting, b: NormalizedPosting) -> float:
    """Blended duplicate likelihood in [0, 1] for ranking candidates.

    Title token-set (Jaccard) similarity is the base; agreeing location /
    employment / remote signals raise it toward 1, conflicting ones scale
    it down. Different or unknown companies score 0.
    """
    if not _same_company(a, b):
        return 0.0
    score = _title_similarity(a, b)
    if score == 0.0:
        return 0.0
    if a.country_code and b.country_code:
        score = score + (1 - score) * 0.25 if a.country_code == b.country_code else score * 0.4
    if a.city_raw and b.city_raw:
        if a.city_raw.casefold() == b.city_raw.casefold():
            score = score + (1 - score) * 0.15
        elif not (
            a.remote_status is RemoteStatus.REMOTE and b.remote_status is RemoteStatus.REMOTE
        ):
            score *= 0.6
    if (
        a.employment_type is not EmploymentType.UNKNOWN
        and b.employment_type is not EmploymentType.UNKNOWN
    ):
        score = (
            score + (1 - score) * 0.1 if a.employment_type is b.employment_type else score * 0.5
        )
    if a.remote_status is not RemoteStatus.UNKNOWN and b.remote_status is not RemoteStatus.UNKNOWN:
        if a.remote_status is b.remote_status:
            score = score + (1 - score) * 0.05
        elif {a.remote_status, b.remote_status} == {RemoteStatus.REMOTE, RemoteStatus.ONSITE}:
            score *= 0.7
    return min(1.0, max(0.0, score))


def is_duplicate(
    a: NormalizedPosting, b: NormalizedPosting, *, threshold: float = 0.85
) -> bool:
    """Conservative duplicate decision (contract C-3).

    Requires the same non-empty `company_normalized` and title similarity
    at or above `threshold`, with no conflicting country, employment type,
    city (unless both remote), or remote-vs-onsite status when both sides
    are known.
    """
    return is_duplicate_with_tokens(
        a, b, _title_tokens(a.title), _title_tokens(b.title), threshold=threshold
    )


def is_duplicate_with_tokens(
    a: NormalizedPosting,
    b: NormalizedPosting,
    tokens_a: frozenset[str],
    tokens_b: frozenset[str],
    *,
    threshold: float = 0.85,
) -> bool:
    """`is_duplicate` with precomputed title tokens (V3fix).

    Decision-identical to `is_duplicate`: same company gate, same
    Jaccard threshold, same conflict rules; only tokenization is
    hoisted to the caller so each title is tokenized once per call.
    """
    if not _same_company(a, b):
        return False
    if token_similarity(tokens_a, tokens_b) < threshold:
        return False
    if a.country_code and b.country_code and a.country_code != b.country_code:
        return False
    if (
        a.employment_type is not EmploymentType.UNKNOWN
        and b.employment_type is not EmploymentType.UNKNOWN
        and a.employment_type is not b.employment_type
    ):
        return False
    if _city_conflict(a, b):
        return False
    return {a.remote_status, b.remote_status} != {RemoteStatus.REMOTE, RemoteStatus.ONSITE}


# ---------------------------------------------------------------------------
# Canonical choice
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CanonicalCandidate:
    """One cluster member as seen by `choose_canonical`.

    Ingestion may pass these, ORM `Job` rows, or mappings with equivalent
    keys (`id`/`job_id`, `is_live`/`live_occurrence_count`/`status`,
    `first_seen_at`/`first_seen`, `description_text`/`description_len`).
    """

    id: object
    is_live: bool
    first_seen_at: datetime | None
    description_text: str = ""


def _get(candidate: object, *names: str) -> object:
    for name in names:
        if isinstance(candidate, Mapping):
            if name in candidate:
                return candidate[name]
        elif hasattr(candidate, name):
            return getattr(candidate, name)
    return None


def _is_live(candidate: object) -> bool:
    live = _get(candidate, "is_live", "has_live_occurrence")
    if isinstance(live, bool):
        return live
    count = _get(candidate, "live_occurrence_count")
    if isinstance(count, int) and not isinstance(count, bool):
        return count > 0
    status = _get(candidate, "status")
    value = getattr(status, "value", status)
    return isinstance(value, str) and value.casefold() in {"open", "live"}


def _first_seen(candidate: object) -> datetime:
    value = _get(candidate, "first_seen_at", "first_seen")
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return datetime.max.replace(tzinfo=UTC)


def _description_len(candidate: object) -> int:
    length = _get(candidate, "description_len", "description_length")
    if isinstance(length, int) and not isinstance(length, bool):
        return length
    text = _get(candidate, "description_text", "description")
    if isinstance(text, str):
        return len(text)
    normalized = _get(candidate, "normalized")
    if normalized is not None:
        nested = _get(normalized, "description_text", "description")
        if isinstance(nested, str):
            return len(nested)
    return 0


def choose_canonical(candidates: Sequence[object]) -> int:
    """Index of the canonical cluster member, deterministically.

    Preference order: live occurrence, earliest first_seen, richest
    description, lowest id, then lowest index.
    """
    if not candidates:
        raise ValueError("choose_canonical requires at least one candidate")

    def sort_key(index: int) -> tuple[bool, datetime, int, bool, str, int]:
        candidate = candidates[index]
        cid = _get(candidate, "id", "job_id")
        return (
            not _is_live(candidate),
            _first_seen(candidate),
            -_description_len(candidate),
            cid is None,
            "" if cid is None else str(cid),
            index,
        )

    return min(range(len(candidates)), key=sort_key)


__all__ = [
    "CanonicalCandidate",
    "blocking_key",
    "choose_canonical",
    "is_duplicate",
    "is_duplicate_with_tokens",
    "match_score",
    "title_fingerprint",
    "title_tokens",
    "token_similarity",
]
