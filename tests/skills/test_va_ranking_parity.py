"""Differential ranking parity for VA (workstream 1).

VA changes only how occurrence evidence is stored (int[] -> delta-varint
bytea); the job-level union that feeds matching must be bit-identical.
This test builds a shapes corpus, splits every job's skills across
synthetic occurrences, derives the job union two ways -- directly from
the occurrence lists, and through occurrence encode -> decode -> union
-- and asserts identical unions, identical per-job Shape A scores, and
identical Shape A / reference orderings for every query class.
"""

from __future__ import annotations

from jobindex.skills import occurrence_codec as codec
from jobindex.skills.matching import idf, shapes

N_JOBS = 4_000


def _occurrences(job: shapes.Job) -> list[list[int]]:
    """Split a job's skills round-robin over 1-3 occurrences (sorted each).

    Every fifth job also gets an empty occurrence (the
    success_none_recognized shape, enc = b"") to exercise the empty
    path inside the union.
    """
    n_occ = 1 + (job.job_id % 3)
    occs: list[list[int]] = [[] for _ in range(n_occ)]
    for position, sid in enumerate(job.skill_ids):
        occs[position % n_occ].append(sid)
    if job.job_id % 5 == 0:
        occs.append([])
    return occs


def _direct_union(occs: list[list[int]]) -> tuple[int, ...]:
    return tuple(sorted({sid for occ in occs for sid in occ}))


def _va_union(occs: list[list[int]]) -> tuple[int, ...]:
    decoded = [codec.decode(codec.encode(occ)) for occ in occs]
    return tuple(sorted({sid for occ in decoded for sid in occ}))


def _scores(corpus: shapes.Corpus, user_skills: tuple[int, ...]) -> dict[int, int]:
    user_set = frozenset(user_skills)
    user_w = sum(corpus.weight(sid) for sid in user_skills)
    scores: dict[int, int] = {}
    for job in corpus.jobs:
        if not job.eligible or user_set.isdisjoint(job.skill_ids):
            continue
        matched_w = sum(corpus.weight(sid) for sid in job.skill_ids if sid in user_set)
        scores[job.job_id] = idf.score(matched_w, user_w, len(job.skill_ids))
    return scores


def test_va_union_matches_direct_union_and_ranking() -> None:
    corpus = shapes.generate_corpus(N_JOBS)

    va_jobs: list[shapes.Job] = []
    encoded_bytes = 0
    int32_bytes = 0
    for job in corpus.jobs:
        occs = _occurrences(job)
        direct = _direct_union(occs)
        va = _va_union(occs)
        assert direct == job.skill_ids  # the split itself is lossless
        assert va == direct
        encoded_bytes += sum(len(codec.encode(occ)) for occ in occs)
        int32_bytes += 4 * sum(len(occ) for occ in occs)
        va_jobs.append(
            shapes.Job(
                job_id=job.job_id,
                skill_ids=va,
                sort_at=job.sort_at,
                eligible=job.eligible,
            )
        )
    # VA's purpose: the encoded evidence is smaller than the int32 form.
    assert encoded_bytes < int32_bytes

    va_corpus = shapes.Corpus(
        jobs=tuple(va_jobs),
        weights=corpus.weights,
        df=corpus.df,
        n_eligible=corpus.n_eligible,
        seed=corpus.seed,
        universe=corpus.universe,
    )

    for name, user_skills in shapes.query_classes(corpus).items():
        assert _scores(va_corpus, user_skills) == _scores(corpus, user_skills), name
        assert shapes.shape_a(va_corpus, user_skills) == shapes.shape_a(corpus, user_skills), name
        assert shapes.reference_uncapped(va_corpus, user_skills) == shapes.reference_uncapped(
            corpus, user_skills
        ), name
