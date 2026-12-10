"""Deduplication: blocking, scoring, canonical choice (contract C-3).

Pure decision functions over `NormalizedPosting`. Dedup never deletes
occurrences; ingestion uses these decisions to assign `job.cluster_id`,
`job.is_canonical`, and `job.merged_into_job_id`. Conservative by design:
different `company_normalized` (or an unknown company on either side) is
never a duplicate, and conflicting country / employment type / city blocks
a merge even when titles match exactly.

C-3 amendment (Uzair, 2026-12-09): component-level conflict-freedom.
The 0.85 direct-match threshold and the remote-location exceptions are
unchanged, but a cluster (component) must contain no pair of members
with a known hard-attribute conflict (country, employment type, city,
remote-vs-onsite). An unknown-attribute bridge job — pairwise duplicate
of two mutually conflicting sides — must not merge those sides; it
attaches to at most one conflict-free side under the deterministic
partition policy in `partition_conflict_free`, or stays unclustered.
Existing clusters that already contain conflicts are reconciled by
re-partitioning whenever dedup touches any member.

Measured trade-off on the supplied synthetic ground-truth corpus
(125 postings, 132 true pairs): false merges 530 -> 53, false splits
0 -> 35, recall 1.000 -> 0.735. Synthetic-corpus evidence only —
not proof of production matching quality.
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


def prefix_tokens(title: str, *, threshold: float = 0.85) -> tuple[str, ...]:
    """Partition prefix of a title (B36 partitioned-dedup prototype).

    Prefix-filter theorem: for ANY fixed global token order, two
    token sets with Jaccard >= threshold have intersecting prefixes
    of length |X| - ceil(threshold*|X|) + 1 (a matching pair shares
    >= ceil(threshold*max(|A|,|B|)) tokens, so at most
    |X| - ceil(threshold*|X|) tokens of X can precede the first
    shared token). Production V3fix orders by pool frequency; the
    partitioned design orders lexicographically so the prefix is
    computable per job at write time, without a pool scan, and can
    be stored as the partition key. Exactness is identical; only
    candidate-set sizes differ.
    """
    import math

    toks = _title_tokens(title)
    if not toks:
        return ()
    keep = len(toks) - math.ceil(threshold * len(toks)) + 1
    return tuple(sorted(toks)[: max(1, keep)])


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
        score = score + (1 - score) * 0.1 if a.employment_type is b.employment_type else score * 0.5
    if a.remote_status is not RemoteStatus.UNKNOWN and b.remote_status is not RemoteStatus.UNKNOWN:
        if a.remote_status is b.remote_status:
            score = score + (1 - score) * 0.05
        elif {a.remote_status, b.remote_status} == {RemoteStatus.REMOTE, RemoteStatus.ONSITE}:
            score *= 0.7
    return min(1.0, max(0.0, score))


def is_duplicate(a: NormalizedPosting, b: NormalizedPosting, *, threshold: float = 0.85) -> bool:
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


def hard_conflict(a: NormalizedPosting, b: NormalizedPosting) -> bool:
    """Known hard-attribute conflict between two postings (C-3).

    True iff some dimension is known on both sides and disagrees:
    country, employment type, city (waived when both are remote —
    the remote-location exception), or remote-vs-onsite status.
    Unknown attributes never conflict. This is exactly the conflict
    half of `is_duplicate_with_tokens`, exposed for component-level
    conflict-freedom checks.
    """
    if a.country_code and b.country_code and a.country_code != b.country_code:
        return True
    if (
        a.employment_type is not EmploymentType.UNKNOWN
        and b.employment_type is not EmploymentType.UNKNOWN
        and a.employment_type is not b.employment_type
    ):
        return True
    if _city_conflict(a, b):
        return True
    return {a.remote_status, b.remote_status} == {RemoteStatus.REMOTE, RemoteStatus.ONSITE}


# ---------------------------------------------------------------------------
# Conflict-free component partition (C-3 amendment, 2026-12-09)
# ---------------------------------------------------------------------------

_UNKNOWN_SORT = "\uffff"  # unknowns sort after every known value


def _profile_signature(n: NormalizedPosting) -> tuple[str, str, str, str]:
    return (
        n.country_code or _UNKNOWN_SORT,
        n.employment_type.value
        if n.employment_type is not EmploymentType.UNKNOWN
        else _UNKNOWN_SORT,
        n.city_raw.casefold() if n.city_raw else _UNKNOWN_SORT,
        n.remote_status.value if n.remote_status is not RemoteStatus.UNKNOWN else _UNKNOWN_SORT,
    )


def _unknown_dimensions(n: NormalizedPosting) -> int:
    return sum(
        (
            not n.country_code,
            n.employment_type is EmploymentType.UNKNOWN,
            not n.city_raw,
            n.remote_status is RemoteStatus.UNKNOWN,
        )
    )


class _GroupProfile:
    """Merged known-attribute profile of a conflict-free group.

    Pairwise conflict-freedom of the merged group is decidable from
    this summary: country/employment conflict iff two distinct known
    values meet; remote conflict iff REMOTE and ONSITE both appear;
    city conflict iff two distinct known cities meet without both
    members being remote (tracked via `nonremote_cities`).
    """

    __slots__ = ("cities", "country", "employment", "has_onsite", "has_remote", "nonremote_cities")

    def __init__(self) -> None:
        self.country: str | None = None
        self.employment: EmploymentType | None = None
        self.cities: set[str] = set()
        self.nonremote_cities: set[str] = set()
        self.has_remote = False
        self.has_onsite = False

    def accepts(self, n: NormalizedPosting) -> bool:
        """True iff adding `n` keeps the group pairwise conflict-free."""
        if n.country_code and self.country and n.country_code != self.country:
            return False
        if (
            n.employment_type is not EmploymentType.UNKNOWN
            and self.employment is not None
            and n.employment_type is not self.employment
        ):
            return False
        if n.remote_status is RemoteStatus.REMOTE and self.has_onsite:
            return False
        if n.remote_status is RemoteStatus.ONSITE and self.has_remote:
            return False
        if n.city_raw:
            city = n.city_raw.casefold()
            if n.remote_status is RemoteStatus.REMOTE:
                # Conflicts only with a non-remote member in another city.
                if self.nonremote_cities - {city}:
                    return False
            elif self.cities - {city}:
                return False
        return True

    def add(self, n: NormalizedPosting) -> None:
        if n.country_code:
            self.country = n.country_code
        if n.employment_type is not EmploymentType.UNKNOWN:
            self.employment = n.employment_type
        if n.city_raw:
            city = n.city_raw.casefold()
            self.cities.add(city)
            if n.remote_status is not RemoteStatus.REMOTE:
                self.nonremote_cities.add(city)
        if n.remote_status is RemoteStatus.REMOTE:
            self.has_remote = True
        elif n.remote_status is RemoteStatus.ONSITE:
            self.has_onsite = True

    def signature(self) -> tuple[str, str, str, str]:
        remote = (
            RemoteStatus.REMOTE.value
            if self.has_remote
            else RemoteStatus.ONSITE.value
            if self.has_onsite
            else _UNKNOWN_SORT
        )
        return (
            self.country or _UNKNOWN_SORT,
            self.employment.value if self.employment is not None else _UNKNOWN_SORT,
            ",".join(sorted(self.cities)) or _UNKNOWN_SORT,
            remote,
        )


def _profiles_compatible(p: _GroupProfile, q: _GroupProfile) -> bool:
    """True iff every cross pair between two conflict-free groups is
    conflict-free (exact on the merged-profile summaries)."""
    if p.country and q.country and p.country != q.country:
        return False
    if p.employment is not None and q.employment is not None and p.employment is not q.employment:
        return False
    if (p.has_remote and q.has_onsite) or (p.has_onsite and q.has_remote):
        return False
    # City: a cross pair conflicts iff the cities differ and the
    # pair is not both-remote.
    if any(q.cities - {c} for c in p.nonremote_cities):
        return False
    if any(p.cities - {c} for c in q.nonremote_cities):
        return False
    return True


def partition_conflict_free(
    postings: Sequence[NormalizedPosting],
    sig_of: Sequence[int],
    sig_neighbours: Mapping[int, frozenset[int]],
    order_keys: Sequence[tuple[str, ...]],
    co_neighbours: Mapping[int, frozenset[int]] | None = None,
) -> list[list[int]]:
    """Partition duplicate-linked postings into conflict-free groups.

    Deterministic policy (C-3 amendment): edges between signatures
    are processed Kruskal-style — duplicate edges first, then
    existing-cluster co-membership edges (`co_neighbours`), each
    class in order of (smaller endpoint profile signature, larger
    endpoint profile signature, signature indices). An edge unions
    its two groups iff the merged group stays pairwise
    conflict-free, otherwise the edge is skipped. Co-membership is
    weaker connectivity than duplication: it preserves unions whose
    duplicate link moved (the PERF-03 steal case) but never keeps a
    conflicting pre-amendment cluster together, because duplicate
    edges are processed first and conflict-forming co-membership
    edges are skipped. Postings sharing a signature always stay
    together (identical profiles and duplicate edges, so this is
    without loss). An unknown-attribute bridge between two mutually
    conflicting sides therefore attaches to exactly one side — the
    side reached by the earliest-processed edge, i.e. the
    signature-smallest conflict-free side — and never merges the
    sides; a bridge whose every edge would create a conflict stays
    in its own group. The result depends only on attributes and
    edges, never on ingestion order. Groups are returned ordered by
    (merged-profile signature, smallest member order key), members
    ordered by `order_keys`.
    """
    sigs = sorted(set(sig_of))
    rep: dict[int, int] = {}
    for i, s in enumerate(sig_of):
        rep.setdefault(s, i)
    profiles: dict[int, _GroupProfile] = {}
    for s in sigs:
        profile = _GroupProfile()
        profile.add(postings[rep[s]])
        profiles[s] = profile
    parent: dict[int, int] = {s: s for s in sigs}
    group_profile: dict[int, _GroupProfile] = dict(profiles)

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _edges(neighbours: Mapping[int, frozenset[int]]) -> set[tuple[int, int]]:
        out: set[tuple[int, int]] = set()
        for s in sigs:
            for t in neighbours.get(s, frozenset()):
                if t in profiles and t != s:
                    out.add((min(s, t), max(s, t)))
        return out

    def edge_key(edge: tuple[int, int]) -> tuple[tuple[str, ...], tuple[str, ...], int, int]:
        a, b = edge
        pa, pb = profiles[a].signature(), profiles[b].signature()
        return (min(pa, pb), max(pa, pb), a, b)

    ordered_edges = sorted(_edges(sig_neighbours), key=edge_key)
    if co_neighbours:
        ordered_edges += sorted(_edges(co_neighbours), key=edge_key)

    for a, b in ordered_edges:
        ra, rb = find(a), find(b)
        if ra == rb:
            continue
        if not _profiles_compatible(group_profile[ra], group_profile[rb]):
            continue
        # Union by smaller root index (deterministic shape); merge
        # the profile summaries directly (exact, O(1)).
        root, other = (ra, rb) if ra < rb else (rb, ra)
        parent[other] = root
        merged = group_profile[root]
        src = group_profile[other]
        merged.country = merged.country or src.country
        merged.employment = merged.employment or src.employment
        merged.cities |= src.cities
        merged.nonremote_cities |= src.nonremote_cities
        merged.has_remote = merged.has_remote or src.has_remote
        merged.has_onsite = merged.has_onsite or src.has_onsite
    members_by_root: dict[int, list[int]] = {}
    for i, s in enumerate(sig_of):
        members_by_root.setdefault(find(s), []).append(i)
    groups = [sorted(members, key=lambda i: order_keys[i]) for members in members_by_root.values()]
    groups.sort(
        key=lambda g: (
            group_profile[find(sig_of[g[0]])].signature(),
            order_keys[g[0]],
        )
    )
    return groups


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
    "hard_conflict",
    "is_duplicate",
    "is_duplicate_with_tokens",
    "match_score",
    "partition_conflict_free",
    "prefix_tokens",
    "title_fingerprint",
    "title_tokens",
    "token_similarity",
]
