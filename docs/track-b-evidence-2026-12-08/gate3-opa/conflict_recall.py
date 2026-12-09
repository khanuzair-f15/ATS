"""Recall / false-merge / false-split measurement for the C-3 amendment.

Ground-truth corpus: true duplicate groups (one real job cross-posted
with attribute drops to unknown) plus distinct same-title jobs in
conflicting countries/cities, linked by unknown-attribute bridges.
Compares the pre-amendment connected-components partition against
`partition_conflict_free` pair-counts. Pure/in-process; no DB.
"""

from __future__ import annotations

import itertools
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

from jobindex.db.enums import EmploymentType, RemoteStatus
from jobindex.dedup import is_duplicate, partition_conflict_free, title_tokens
from jobindex.normalize import NormalizedPosting

TITLES = [
    "Senior Software Engineer",
    "Backend Engineer Python",
    "Data Engineer",
    "Platform Engineer",
    "Machine Learning Engineer",
    "Product Manager",
    "Site Reliability Engineer",
    "Frontend Engineer React",
]
COUNTRIES = [("US", "Austin"), ("CA", "Toronto"), ("DE", "Berlin"), ("IN", "Bangalore")]


def posting(title, country, city, employment=EmploymentType.FULL_TIME,
            remote=RemoteStatus.UNKNOWN):
    return NormalizedPosting(
        title=title, company="Acme Inc", company_normalized="acme",
        city_raw=city, region_raw=None, country_code=country,
        location_raw=None, remote_status=remote,
        employment_type=employment, salary_min=None, salary_max=None,
        salary_currency=None, salary_period=None, salary_is_estimated=False,
        posted_at=None, description_text="",
    )


def build_corpus(seed: int = 20261209):
    """Return (postings, truth_group_of) with known ground truth."""
    rng = random.Random(seed)  # noqa: S311 - seeded corpus generation
    postings: list[NormalizedPosting] = []
    truth: list[int] = []
    group = 0
    # True duplicate groups: 3 postings of one job, attributes dropped
    # to unknown on some copies (cross-source variation).
    for title in TITLES:
        for country, city in COUNTRIES:
            variants = [
                (country, city),
                (country, None),
                (None, city),
                (None, None),
            ]
            for ctry, cty in variants[: rng.randint(2, 4)]:
                postings.append(posting(title, ctry, cty))
                truth.append(group)
            group += 1
    # Distinct jobs sharing a title across conflicting countries,
    # plus unknown bridges that are truth-members of one side.
    # Titles disjoint from the true-group section so distinct jobs
    # are pairwise distinguishable from true groups.
    for title in [
        "Quality Assurance Engineer",
        "Security Engineer",
        "Mobile Engineer Android",
        "DevOps Engineer",
    ]:
        for country, city in COUNTRIES[:3]:
            postings.append(posting(title, country, city))
            truth.append(group)
            postings.append(posting(title, None, None))  # bridge, truth: this side
            truth.append(group)
            group += 1
    return postings, truth


def old_partition(postings):
    parent = list(range(len(postings)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in itertools.combinations(range(len(postings)), 2):
        if is_duplicate(postings[a], postings[b]):
            parent[find(a)] = find(b)
    return [find(i) for i in range(len(postings))]


def new_partition(postings):
    def sig(p):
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
    order_keys = [(f"{i:04d}",) for i in range(len(postings))]
    groups = partition_conflict_free(postings, sig_of, sig_neighbours, order_keys)
    out = [0] * len(postings)
    for gi, g in enumerate(groups):
        for i in g:
            out[i] = gi
    return out


def pair_counts(truth, part):
    false_merge = false_split = true_pair = 0
    for a, b in itertools.combinations(range(len(truth)), 2):
        same_truth = truth[a] == truth[b]
        same_part = part[a] == part[b]
        if same_truth:
            true_pair += 1
            if not same_part:
                false_split += 1
        elif same_part:
            false_merge += 1
    return false_merge, false_split, true_pair


def main() -> None:
    postings, truth = build_corpus()
    old = old_partition(postings)
    new = new_partition(postings)
    old_fm, old_fs, true_pairs = pair_counts(truth, old)
    new_fm, new_fs, _ = pair_counts(truth, new)
    result = {
        "corpus_postings": len(postings),
        "truth_groups": len(set(truth)),
        "true_pairs": true_pairs,
        "old_connected_components": {"false_merges": old_fm, "false_splits": old_fs},
        "new_conflict_free": {"false_merges": new_fm, "false_splits": new_fs},
        "false_merges_prevented": old_fm - new_fm,
        "false_splits_introduced": new_fs - old_fs,
        "recall_old": 1 - old_fs / true_pairs,
        "recall_new": 1 - new_fs / true_pairs,
    }
    print(json.dumps(result, indent=2))
    Path(__file__).with_name("conflict_recall_results.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
