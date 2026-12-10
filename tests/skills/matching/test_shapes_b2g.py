"""C3 tests: Shape B2g guarded wide pre-rank vs accepted floors.

Thresholds are the accepted 2026-12-08 floors (R@20>=0.95, R@100>=0.90,
R@500>=0.85, capped-sequence overlap>=0.75), untouched. Frozen Shape B
fails mixed10/max200/mixed20/common_rare_pair on this corpus family;
B2g must pass every class below on both seeds. Shape A exactness at
broader candidate sets is asserted here at the Python level and proved
against PostgreSQL in the C3 benchmark (bench_c3.py).
"""

from __future__ import annotations

import pytest

from jobindex.skills.matching import shapes


def broad_classes(corpus: shapes.Corpus) -> dict[str, tuple[int, ...]]:
    rare10 = shapes.rare_skills(corpus, 10)
    rare1 = shapes.rare_skills(corpus, 1)
    mixed20 = (*shapes.MIXED10, 60, 120, 250, 500, 900, 1500, 2600, 3800, 4500, 6000)
    return {
        **shapes.query_classes(corpus),
        "common5": (1, 2, 3, 4, 5),
        "common20": tuple(range(1, 21)),
        "mixed20": mixed20,
        "rare10": rare10,
        "single_rare": rare1,
        "max200b": tuple(range(21, 221)),
        "common_rare_pair": (1, *rare1),
    }


@pytest.fixture(scope="module", params=[20261208, 20261209])
def corpus(request: pytest.FixtureRequest) -> shapes.Corpus:
    return shapes.generate_corpus(125_000, seed=request.param)


def test_shape_a_exact_on_broad_classes(corpus: shapes.Corpus) -> None:
    for name, skills in broad_classes(corpus).items():
        reference = shapes.reference_uncapped(corpus, skills)
        assert shapes.shape_a(corpus, skills) == reference[: shapes.CAP], name


def test_b2g_passes_accepted_floors_on_broad_classes(corpus: shapes.Corpus) -> None:
    for name, skills in broad_classes(corpus).items():
        m = shapes.b2g_metrics(corpus, skills)
        assert m.r20 >= shapes.THRESHOLD_R20, (name, m)
        assert m.r100 >= shapes.THRESHOLD_R100, (name, m)
        assert m.r500 >= shapes.THRESHOLD_R500, (name, m)
        assert m.seq_overlap >= shapes.THRESHOLD_OVERLAP, (name, m)
        assert m.passes, (name, m)


def test_b2g_broad_candidate_sets_are_genuinely_bounded(corpus: shapes.Corpus) -> None:
    classes = broad_classes(corpus)
    for name in ("common", "single", "common5", "common20", "max200", "max200b"):
        m = shapes.b2g_metrics(corpus, classes[name])
        assert m.candidates >= 25_000, (name, m.candidates)
        assert m.bounded, name


def test_b2g_width_at_least_cap_is_exact_when_e_within_width() -> None:
    small = shapes.generate_corpus(3_000, seed=42)
    skills = shapes.query_classes(small)["common"]
    reference = shapes.reference_uncapped(small, skills)
    assert shapes.shape_b2g(small, skills) == reference[: shapes.CAP]


def test_b2g_deterministic() -> None:
    small = shapes.generate_corpus(5_000, seed=7)
    skills = shapes.query_classes(small)["mixed10"]
    assert shapes.shape_b2g(small, skills) == shapes.shape_b2g(small, skills)
