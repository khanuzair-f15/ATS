"""Scoring shapes A/B over a frozen synthetic corpus (W1 classes).

Shape A (score-all-then-cap): score every candidate exactly, order by the
frozen total order, cap at 5,000. Shape A must reproduce the uncapped
reference prefix exactly.

Shape B (W1 pre-rank): rank candidates by overlap count
``cardinality(skill_ids & user_ids)`` descending (ties: ``sort_at DESC
NULLS LAST, id ASC``), keep the first 5,000, then rescore exactly and
order. Shape B is conditional: it is acceptable only where every
applicable recall + capped-sequence-overlap threshold holds (accepted
2026-12-08: R@20 >= 0.95, R@100 >= 0.90, R@500 >= 0.85, overlap >= 0.75).

The corpus generator mirrors W1's ``gen.py`` (seed 20261208, Zipf-like
popularity with nested top-20 commons) with two stated differences: job
``sort_at`` is NULL for ~3% of jobs (W1 had none; NULLS LAST is now
accepted and must be exercised), and weights use the accepted
``idf1000_ln_v1`` formula (W1 used ``round(1000*ln + 1000)``). Candidate
counts therefore track W1 closely but need not match it exactly.
"""

from __future__ import annotations

import bisect
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from jobindex.skills.matching import idf
from jobindex.skills.matching.keyset import MatchKey, sort_key

CAP = 5000
DEFAULT_SEED = 20261208
DEFAULT_UNIVERSE = 14000

THRESHOLD_R20 = 0.95
THRESHOLD_R100 = 0.90
THRESHOLD_R500 = 0.85
THRESHOLD_OVERLAP = 0.75

_TOPP: dict[int, float] = {
    1: 0.25, 2: 0.19, 3: 0.15, 4: 0.12, 5: 0.10, 6: 0.09, 7: 0.08, 8: 0.07,
    9: 0.065, 10: 0.06, 11: 0.055, 12: 0.05, 13: 0.047, 14: 0.044, 15: 0.041,
    16: 0.038, 17: 0.036, 18: 0.034, 19: 0.032, 20: 0.03,
}

MIXED10: tuple[int, ...] = (21, 45, 90, 180, 350, 700, 1200, 2000, 3200, 5000)


@dataclass(frozen=True)
class Job:
    job_id: int
    skill_ids: tuple[int, ...]
    sort_at: datetime | None
    eligible: bool


@dataclass(frozen=True)
class Corpus:
    jobs: tuple[Job, ...]
    weights: dict[int, int]
    df: dict[int, int]
    n_eligible: int
    seed: int
    universe: int

    def weight(self, skill_id: int) -> int:
        return idf.weight_of(self.weights, skill_id, self.n_eligible)


def _draw_count(rng: random.Random) -> int:
    u = rng.random()
    if u < 0.30:
        return max(0, min(12, round(rng.gauss(4.26, 1.8))))
    if u < 0.75:
        return max(1, min(20, round(rng.gauss(8.38, 2.6))))
    return max(3, min(30, round(rng.gauss(13.92, 3.4))))


def generate_corpus(
    n_jobs: int = 125_000,
    *,
    seed: int = DEFAULT_SEED,
    universe: int = DEFAULT_UNIVERSE,
    null_sort_fraction: float = 0.03,
) -> Corpus:
    """Generate the frozen synthetic corpus deterministically from ``seed``."""
    rng = random.Random(seed)  # noqa: S311 - seeded synthetic corpus, not cryptographic
    raw = [1.0 / ((r + 5) ** 0.95) for r in range(1, universe + 1)]
    total = sum(raw)
    cdf: list[float] = []
    acc = 0.0
    for w in raw:
        acc += w / total
        cdf.append(acc)
    lo = cdf[19]

    def draw_skill() -> int:
        return bisect.bisect_left(cdf, lo + rng.random() * (1 - lo)) + 1

    base = datetime(2026, 6, 1, tzinfo=UTC)
    jobs: list[Job] = []
    for job_id in range(1, n_jobs + 1):
        k = _draw_count(rng)
        skills: set[int] = set()
        z = rng.random()
        nested = rng.random() < 0.85
        for rank, p in _TOPP.items():
            if len(skills) >= k:
                break
            include = (z < p) if nested else (rng.random() < p)
            if include:
                skills.add(rank)
        tries = 0
        while len(skills) < k and tries < k * 4 + 10:
            skills.add(draw_skill())
            tries += 1
        if len(skills) > k:
            skills = set(rng.sample(sorted(skills), k))
        eligible = rng.random() < 0.90
        sort_at: datetime | None
        if rng.random() < null_sort_fraction:
            sort_at = None
        else:
            sort_at = base + timedelta(days=rng.random() * 180, seconds=rng.random() * 86400)
        jobs.append(
            Job(
                job_id=job_id,
                skill_ids=tuple(sorted(skills)),
                sort_at=sort_at,
                eligible=eligible,
            )
        )

    df: dict[int, int] = {}
    n_eligible = 0
    for job in jobs:
        if job.eligible:
            n_eligible += 1
            for sid in job.skill_ids:
                df[sid] = df.get(sid, 0) + 1
    weights = idf.weights_for(df, n_eligible)
    return Corpus(
        jobs=tuple(jobs),
        weights=weights,
        df=df,
        n_eligible=n_eligible,
        seed=seed,
        universe=universe,
    )


def rare_skills(corpus: Corpus, count: int = 3) -> tuple[int, ...]:
    """Pick the ``count`` skills whose df is closest to 0.1% of eligible jobs."""
    target = 0.001 * corpus.n_eligible
    ranked = sorted(
        ((abs(df - target), sid) for sid, df in corpus.df.items() if df > 0),
    )
    return tuple(sorted(sid for _, sid in ranked[:count]))


def query_classes(corpus: Corpus) -> dict[str, tuple[int, ...]]:
    """Return the five W1 query classes for ``corpus`` (rare is corpus-derived)."""
    return {
        "common": (1, 2, 3),
        "mixed10": MIXED10,
        "rare": rare_skills(corpus),
        "single": (1,),
        "max200": tuple(range(1, 201)),
    }


def _user_weight(corpus: Corpus, user_skills: tuple[int, ...]) -> int:
    return sum(corpus.weight(sid) for sid in user_skills)


def _candidates(corpus: Corpus, user_set: frozenset[int]) -> list[Job]:
    return [
        job
        for job in corpus.jobs
        if job.eligible and not user_set.isdisjoint(job.skill_ids)
    ]


def _scored_keys(
    corpus: Corpus, jobs: list[Job], user_set: frozenset[int], user_w: int
) -> list[MatchKey]:
    keys: list[MatchKey] = []
    for job in jobs:
        matched_w = sum(corpus.weight(sid) for sid in job.skill_ids if sid in user_set)
        value = idf.score(matched_w, user_w, len(job.skill_ids))
        keys.append(MatchKey(score=value, sort_at=job.sort_at, job_id=job.job_id))
    return keys


def reference_uncapped(corpus: Corpus, user_skills: tuple[int, ...]) -> list[int]:
    """Brute-force uncapped reference: score all candidates, full order, no cap."""
    user_set = frozenset(user_skills)
    user_w = _user_weight(corpus, user_skills)
    keys = _scored_keys(corpus, _candidates(corpus, user_set), user_set, user_w)
    keys.sort(key=sort_key)
    return [k.job_id for k in keys]


def shape_a(corpus: Corpus, user_skills: tuple[int, ...], cap: int = CAP) -> list[int]:
    """Shape A: exact full scoring, then cap (must equal the reference prefix)."""
    user_set = frozenset(user_skills)
    user_w = _user_weight(corpus, user_skills)
    keys = _scored_keys(corpus, _candidates(corpus, user_set), user_set, user_w)
    keys.sort(key=sort_key)
    return [k.job_id for k in keys[:cap]]


def shape_b(corpus: Corpus, user_skills: tuple[int, ...], cap: int = CAP) -> list[int]:
    """Shape B: overlap-count pre-rank to ``cap``, exact rescore, frozen order."""
    user_set = frozenset(user_skills)
    user_w = _user_weight(corpus, user_skills)
    candidates = _candidates(corpus, user_set)

    def pre_rank_key(job: Job) -> tuple[int, int, float, int]:
        overlap = sum(1 for sid in job.skill_ids if sid in user_set)
        probe = MatchKey(score=overlap, sort_at=job.sort_at, job_id=job.job_id)
        return sort_key(probe)

    candidates.sort(key=pre_rank_key)
    keys = _scored_keys(corpus, candidates[:cap], user_set, user_w)
    keys.sort(key=sort_key)
    return [k.job_id for k in keys]


# C3 guarded wide pre-rank (Shape B2g). Frozen Shape B fails the accepted
# floors on mixed10/max200-class queries (overlap-count boundary drops
# high-weight matches). B2g widens the pre-rank pool and guards rare
# high-weight skills whose holders overlap-count ties would drop:
# pool = overlap-top-WIDTH  UNION  rare-skill holders top-RARE_POOL_CAP
# by (rare matched weight DESC, sort_at DESC NULLS LAST, id ASC),
# rare = df < RARE_DF_FRACTION * N. Exact rescore, cap. Measured on the
# frozen corpus (C3): passes every accepted floor on all W1 + broader
# classes, both seeds; conditional like Shape B (Gate 4/5 re-proof
# required before production use).
B2G_WIDTH = 20_000
B2G_RARE_DF_FRACTION = 0.02
B2G_RARE_POOL_CAP = 5000


def shape_b2g(
    corpus: Corpus,
    user_skills: tuple[int, ...],
    cap: int = CAP,
    width: int = B2G_WIDTH,
) -> list[int]:
    """Shape B2g: guarded wide overlap pre-rank, exact rescore, cap."""
    user_set = frozenset(user_skills)
    user_w = _user_weight(corpus, user_skills)
    candidates = _candidates(corpus, user_set)

    def pre_rank_key(job: Job) -> tuple[int, int, float, int]:
        overlap = sum(1 for sid in job.skill_ids if sid in user_set)
        probe = MatchKey(score=overlap, sort_at=job.sort_at, job_id=job.job_id)
        return sort_key(probe)

    ranked = sorted(candidates, key=pre_rank_key)
    pool: dict[int, Job] = {j.job_id: j for j in ranked[:width]}
    threshold = B2G_RARE_DF_FRACTION * corpus.n_eligible
    rare_set = frozenset(s for s in user_skills if corpus.df.get(s, 0) < threshold)
    if rare_set:
        holders = [j for j in candidates if not rare_set.isdisjoint(j.skill_ids)]

        def rare_key(job: Job) -> tuple[int, int, float, int]:
            rare_mw = sum(corpus.weight(sid) for sid in job.skill_ids if sid in rare_set)
            probe = MatchKey(score=rare_mw, sort_at=job.sort_at, job_id=job.job_id)
            return sort_key(probe)

        holders.sort(key=rare_key)
        for j in holders[:B2G_RARE_POOL_CAP]:
            pool[j.job_id] = j
    keys = _scored_keys(corpus, list(pool.values()), user_set, user_w)
    keys.sort(key=sort_key)
    return [k.job_id for k in keys[:cap]]


@dataclass(frozen=True)
class B2gMetrics:
    candidates: int
    bounded: bool
    r20: float
    r100: float
    r500: float
    seq_overlap: float

    @property
    def passes(self) -> bool:
        return (
            self.r20 >= THRESHOLD_R20
            and self.r100 >= THRESHOLD_R100
            and self.r500 >= THRESHOLD_R500
            and self.seq_overlap >= THRESHOLD_OVERLAP
        )


def b2g_metrics(corpus: Corpus, user_skills: tuple[int, ...], cap: int = CAP) -> B2gMetrics:
    """Compute Shape B2g metrics for one query class against the reference."""
    reference = reference_uncapped(corpus, user_skills)
    e = len(reference)
    got = shape_b2g(corpus, user_skills, cap)
    denom = min(cap, e)
    overlap = (len(set(got) & set(reference[:cap])) / denom) if denom else 1.0
    return B2gMetrics(
        candidates=e,
        bounded=e > cap,
        r20=_recall_at(20, got, reference, e),
        r100=_recall_at(100, got, reference, e),
        r500=_recall_at(500, got, reference, e),
        seq_overlap=overlap,
    )


@dataclass(frozen=True)
class ClassMetrics:
    candidates: int
    bounded: bool
    r20: float
    r100: float
    r500: float
    seq_overlap: float
    a_prefix_exact: bool
    b_top20_exact: bool

    @property
    def b_passes(self) -> bool:
        return (
            self.r20 >= THRESHOLD_R20
            and self.r100 >= THRESHOLD_R100
            and self.r500 >= THRESHOLD_R500
            and self.seq_overlap >= THRESHOLD_OVERLAP
        )


def _recall_at(k: int, got: list[int], reference: list[int], e: int) -> float:
    denom = min(k, e)
    if denom == 0:
        return 1.0
    return len(set(got[:k]) & set(reference[:k])) / denom


def class_metrics(corpus: Corpus, user_skills: tuple[int, ...], cap: int = CAP) -> ClassMetrics:
    """Compute shape A/B metrics for one query class against the reference."""
    reference = reference_uncapped(corpus, user_skills)
    e = len(reference)
    a_ids = shape_a(corpus, user_skills, cap)
    b_ids = shape_b(corpus, user_skills, cap)
    denom = min(cap, e)
    overlap = (len(set(b_ids) & set(reference[:cap])) / denom) if denom else 1.0
    return ClassMetrics(
        candidates=e,
        bounded=e > cap,
        r20=_recall_at(20, b_ids, reference, e),
        r100=_recall_at(100, b_ids, reference, e),
        r500=_recall_at(500, b_ids, reference, e),
        seq_overlap=overlap,
        a_prefix_exact=(a_ids == reference[:cap]),
        b_top20_exact=(b_ids[:20] == reference[:20]),
    )
