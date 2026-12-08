"""Grouped calibration/held-out split with leakage check (W2 section 1).

Split unit = connected component of canonical-cluster membership union
near-duplicate grouping. Near-duplicates: word 5-gram shingle Jaccard
>= 0.80; short texts (< 40 shingles) use token-set Jaccard >= 0.90;
secondary rule: identical normalized (title, company) with token-set
Jaccard >= 0.70 (flagged for audit). Assignment is group-level
iterative stratification at 60/40 with a fixed seed. The leakage check
must return 0 straddling groups and 0 cross-split pairs meeting the
grouping criteria.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import unicodedata
from dataclasses import dataclass, field

from jobindex.skills.extraction.synthetic import SyntheticPosting

SPLIT_METHOD_VERSION = "w2-split-1"
STOPWORD_VERSION = "en-stopwords-1"
SHINGLE_SIZE = 5
PRIMARY_THRESHOLD = 0.80
SHORT_TOKEN_THRESHOLD = 0.90
SECONDARY_THRESHOLD = 0.70
SHORT_SHINGLE_LIMIT = 40
CALIBRATION_RATIO = 0.60
SPLIT_SEED = 20261208

_STOPWORDS = frozenset({
    "the", "a", "an", "and", "or", "of", "to", "in", "for", "with", "on",
    "at", "by", "is", "are", "will", "you", "we", "our", "your", "this",
    "that", "as", "be", "have", "has", "from", "it", "its", "who",
    "what", "all", "can", "work", "team", "role",
})
_KEEP_SINGLE = frozenset({"c", "r"})
_NON_TOKEN = re.compile(r"[^\w+#.]+", re.UNICODE)


def _split_tokens(text: str) -> list[str]:
    """W2 section 1.2(a) normalization for near-duplicate detection."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    raw = _NON_TOKEN.sub(" ", normalized).split()
    tokens: list[str] = []
    for tok in raw:
        tok = tok.strip(".")
        if not tok or tok.isdigit():
            continue
        if len(tok) == 1 and tok not in _KEEP_SINGLE:
            continue
        if tok in _STOPWORDS:
            continue
        tokens.append(tok)
    return tokens


def _shingles(tokens: list[str]) -> set[tuple[str, ...]]:
    return {
        tuple(tokens[i : i + SHINGLE_SIZE])
        for i in range(len(tokens) - SHINGLE_SIZE + 1)
    }


def _jaccard(a: set[object], b: set[object]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


@dataclass
class _Prepared:
    posting: SyntheticPosting
    tokens: list[str]
    token_set: set[str]
    shingles: set[tuple[str, ...]]
    title_company: tuple[str, str]


def _prepare(posting: SyntheticPosting) -> _Prepared:
    tokens = _split_tokens(posting.text)
    title_company = (
        " ".join(_split_tokens(posting.title)),
        " ".join(_split_tokens(posting.company)),
    )
    return _Prepared(posting, tokens, set(tokens), _shingles(tokens), title_company)


def similarity(a: _Prepared, b: _Prepared) -> tuple[float, str]:
    """Pairwise similarity and the grouping rule it satisfies, if any."""
    if min(len(a.shingles), len(b.shingles)) < SHORT_SHINGLE_LIMIT:
        sim = _jaccard(a.token_set, b.token_set)  # type: ignore[arg-type]
        if sim >= SHORT_TOKEN_THRESHOLD:
            return sim, "primary"
    else:
        sim = _jaccard(a.shingles, b.shingles)  # type: ignore[arg-type]
        if sim >= PRIMARY_THRESHOLD:
            return sim, "primary"
    token_sim = _jaccard(a.token_set, b.token_set)  # type: ignore[arg-type]
    if a.title_company == b.title_company and token_sim >= SECONDARY_THRESHOLD:
        return token_sim, "secondary"
    return sim, ""


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


@dataclass
class SplitGroup:
    group_id: str
    posting_ids: list[str]
    cluster_ids: list[str]
    platforms: list[str]
    languages: list[str]
    proxy_tags: list[str]
    grouping_rules: list[str]
    min_pairwise_similarity: float
    split: str = ""


@dataclass
class SplitResult:
    groups: list[SplitGroup]
    assignment: dict[str, str]  # posting_id -> calibration|heldout
    leakage: dict[str, object] = field(default_factory=dict)


def _prefix_pairs(
    sets: list[set[object]], threshold: float
) -> set[tuple[int, int]]:
    """Exact Jaccard-threshold candidate pairs via prefix filtering.

    Two sets with Jaccard >= t share at least one element among their
    prefixes of length |s| - ceil(t*|s|) + 1 under a global frequency
    order, so indexing prefixes only is an exact superset filter.
    """
    import math

    frequency: dict[object, int] = {}
    for s in sets:
        for item in s:
            frequency[item] = frequency.get(item, 0) + 1
    index: dict[object, list[int]] = {}
    for i, s in enumerate(sets):
        ordered = sorted(s, key=lambda x: (frequency[x], str(x)))
        prefix_len = len(ordered) - math.ceil(threshold * len(ordered)) + 1
        for item in ordered[: max(prefix_len, 0)]:
            index.setdefault(item, []).append(i)
    pairs: set[tuple[int, int]] = set()
    for members in index.values():
        for x, a in enumerate(members):
            for b in members[x + 1 :]:
                pairs.add((min(a, b), max(a, b)))
    return pairs


def _candidate_pairs(prepared: list[_Prepared]) -> set[tuple[int, int]]:
    """Pairs that could meet a grouping rule (exact candidate superset)."""
    candidates = _prefix_pairs(
        [set(p.shingles) for p in prepared], PRIMARY_THRESHOLD
    )
    # Short-text rule: pairs involving a short posting, size-filtered
    # (Jaccard >= 0.90 requires a size ratio >= 0.90).
    for i, prep in enumerate(prepared):
        if len(prep.shingles) >= SHORT_SHINGLE_LIMIT:
            continue
        for j, other in enumerate(prepared):
            if i == j:
                continue
            a, b = len(prep.token_set), len(other.token_set)
            if a and b and min(a, b) / max(a, b) >= SHORT_TOKEN_THRESHOLD:
                candidates.add((min(i, j), max(i, j)))
    tc_index: dict[tuple[str, str], list[int]] = {}
    for i, prep in enumerate(prepared):
        tc_index.setdefault(prep.title_company, []).append(i)
    for members in tc_index.values():
        for x, a in enumerate(members):
            for b in members[x + 1 :]:
                candidates.add((min(a, b), max(a, b)))
    return candidates


def build_groups(postings: list[SyntheticPosting]) -> list[SplitGroup]:
    """Connected components over cluster membership + near-duplicates."""
    prepared = [_prepare(p) for p in postings]
    uf = _UnionFind(len(postings))
    rules: dict[tuple[int, int], str] = {}
    sims: dict[tuple[int, int], float] = {}
    by_cluster: dict[str, list[int]] = {}
    for i, p in enumerate(postings):
        by_cluster.setdefault(p.cluster_id, []).append(i)
    for members in by_cluster.values():
        for j in members[1:]:
            uf.union(members[0], j)
            rules[(min(members[0], j), max(members[0], j))] = "cluster"
    for i, j in sorted(_candidate_pairs(prepared)):
        sim, rule = similarity(prepared[i], prepared[j])
        sims[(i, j)] = sim
        if rule:
            uf.union(i, j)
            rules.setdefault((i, j), rule)
    components: dict[int, list[int]] = {}
    for i in range(len(postings)):
        components.setdefault(uf.find(i), []).append(i)
    groups: list[SplitGroup] = []
    for root in sorted(components):
        members = sorted(components[root])
        member_sims = [
            sims.get((a, b)) or similarity(prepared[a], prepared[b])[0]
            for x, a in enumerate(members)
            for b in members[x + 1 :]
        ]
        groups.append(
            SplitGroup(
                group_id=f"g{root:04d}",
                posting_ids=[postings[i].posting_id for i in members],
                cluster_ids=sorted({postings[i].cluster_id for i in members}),
                platforms=sorted({postings[i].source for i in members}),
                languages=sorted({postings[i].language for i in members}),
                proxy_tags=sorted(
                    {t for i in members for t in postings[i].failure_tags}
                    | {f"amb:{t}" for i in members for t in postings[i].ambiguity_tokens}
                ),
                grouping_rules=sorted(
                    {
                        rules[(a, b)]
                        for x, a in enumerate(members)
                        for b in members[x + 1 :]
                        if (a, b) in rules
                    }
                ),
                min_pairwise_similarity=min(member_sims) if member_sims else 1.0,
            )
        )
    return groups


def assign_split(
    groups: list[SplitGroup], seed: int = SPLIT_SEED
) -> dict[str, str]:
    """Group-level iterative stratification, 60/40, fixed seed.

    Groups are processed largest-first within a seeded shuffle; each
    group goes to the split whose current stratum counts (language,
    proxy tags, platform) are furthest below their 60/40 targets.
    """
    rng = random.Random(seed)  # noqa: S311 (fixed-seed split assignment)
    order = list(groups)
    rng.shuffle(order)
    order.sort(key=lambda g: -len(g.posting_ids))

    def strata(g: SplitGroup) -> list[str]:
        return (
            [f"lang:{x}" for x in g.languages]
            + [f"tag:{x}" for x in g.proxy_tags]
            + [f"src:{x}" for x in g.platforms]
        )

    totals: dict[str, int] = {}
    for g in groups:
        for s in strata(g):
            totals[s] = totals.get(s, 0) + len(g.posting_ids)
    counts: dict[str, dict[str, int]] = {"calibration": {}, "heldout": {}}
    sizes = {"calibration": 0, "heldout": 0}
    total_postings = sum(len(g.posting_ids) for g in groups)
    assignment: dict[str, str] = {}
    for g in order:
        def deficit(split: str, g: SplitGroup = g) -> float:
            ratio = CALIBRATION_RATIO if split == "calibration" else 1 - CALIBRATION_RATIO
            score = (ratio * total_postings - sizes[split]) / total_postings
            for s in strata(g):
                score += (ratio * totals[s] - counts[split].get(s, 0)) / max(totals[s], 1)
            return score

        chosen = "calibration" if deficit("calibration") >= deficit("heldout") else "heldout"
        g.split = chosen
        sizes[chosen] += len(g.posting_ids)
        for s in strata(g):
            counts[chosen][s] = counts[chosen].get(s, 0) + len(g.posting_ids)
        for pid in g.posting_ids:
            assignment[pid] = chosen
    return assignment


def leakage_check(
    postings: list[SyntheticPosting], result: SplitResult
) -> dict[str, object]:
    """W2 section 1.5 leakage check; every violation count must be 0."""
    prepared_list = [_prepare(p) for p in postings]
    index_of = {p.posting_id: i for i, p in enumerate(postings)}
    by_id = {p.posting_id: p for p in postings}
    straddling = [
        g.group_id
        for g in result.groups
        if len({result.assignment[pid] for pid in g.posting_ids}) > 1
    ]
    cal = [pid for pid, s in result.assignment.items() if s == "calibration"]
    held = [pid for pid, s in result.assignment.items() if s == "heldout"]
    cross_sims: list[tuple[float, str, str, str]] = []
    violations = 0
    for i, j in sorted(_candidate_pairs(prepared_list)):
        a, b = postings[i].posting_id, postings[j].posting_id
        if result.assignment[a] == result.assignment[b]:
            continue
        sim, rule = similarity(prepared_list[i], prepared_list[j])
        cross_sims.append((sim, a, b, rule))
        if rule:
            violations += 1
    _ = index_of
    cross_sims.sort(reverse=True)
    cal_clusters = {by_id[pid].cluster_id for pid in cal}
    held_clusters = {by_id[pid].cluster_id for pid in held}
    cal_hashes = {by_id[pid].description_hash for pid in cal}
    held_hashes = {by_id[pid].description_hash for pid in held}
    cluster_overlap = len(cal_clusters & held_clusters)
    hash_overlap = len(cal_hashes & held_hashes)
    passed = (
        not straddling and violations == 0 and cluster_overlap == 0 and hash_overlap == 0
    )
    return {
        "passed": passed,
        "straddling_groups": len(straddling),
        "cross_split_grouping_violations": violations,
        "cluster_overlap": cluster_overlap,
        "description_hash_overlap": hash_overlap,
        "max_cross_split_similarity": cross_sims[0][0] if cross_sims else 0.0,
        "top_cross_split": [
            {"similarity": round(sim, 4), "a": a, "b": b, "rule": rule}
            for sim, a, b, rule in cross_sims[:10]
        ],
    }


def split_postings(
    postings: list[SyntheticPosting], seed: int = SPLIT_SEED
) -> SplitResult:
    groups = build_groups(postings)
    assignment = assign_split(groups, seed=seed)
    result = SplitResult(groups=groups, assignment=assignment)
    result.leakage = leakage_check(postings, result)
    return result


def manifest_json(
    postings: list[SyntheticPosting], result: SplitResult, seed: int = SPLIT_SEED
) -> str:
    """Deterministic split manifest (W2 section 1.4 fields)."""
    inventory = hashlib.sha256(
        "\n".join(sorted(p.description_hash for p in postings)).encode("utf-8")
    ).hexdigest()
    payload = {
        "method_version": SPLIT_METHOD_VERSION,
        "stopword_version": STOPWORD_VERSION,
        "shingle_size": SHINGLE_SIZE,
        "primary_threshold": PRIMARY_THRESHOLD,
        "short_token_threshold": SHORT_TOKEN_THRESHOLD,
        "secondary_threshold": SECONDARY_THRESHOLD,
        "short_shingle_limit": SHORT_SHINGLE_LIMIT,
        "calibration_ratio": CALIBRATION_RATIO,
        "rng_seed": seed,
        "inventory_snapshot_hash": inventory,
        "leakage": result.leakage,
        "groups": [
            {
                "group_id": g.group_id,
                "posting_ids": g.posting_ids,
                "cluster_ids": g.cluster_ids,
                "platforms": g.platforms,
                "languages": g.languages,
                "proxy_tags": g.proxy_tags,
                "grouping_rules": g.grouping_rules,
                "min_pairwise_similarity": round(g.min_pairwise_similarity, 4),
                "split": g.split,
            }
            for g in result.groups
        ],
    }
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"
