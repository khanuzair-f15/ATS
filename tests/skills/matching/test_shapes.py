"""Offline tests for scoring shapes A/B (T3 work item 4).

Runs against the frozen 125K synthetic corpus (seed 20261208) so the
mixed10/max200 classes have E > 5,000 and shape B is genuinely exercised.
Shape A must equal the uncapped reference prefix exactly; shape B metrics
are computed against the accepted thresholds and reported honestly —
mixed10/max200 are expected to FAIL capped-sequence overlap on W1-like
data, and this suite asserts the measured verdicts rather than lowering
any threshold.
"""

from __future__ import annotations

import pytest

from jobindex.skills.matching import shapes


@pytest.fixture(scope="module")
def corpus() -> shapes.Corpus:
    return shapes.generate_corpus(125_000)


@pytest.fixture(scope="module")
def metrics(corpus: shapes.Corpus) -> dict[str, shapes.ClassMetrics]:
    return {
        name: shapes.class_metrics(corpus, skills)
        for name, skills in shapes.query_classes(corpus).items()
    }


def test_corpus_is_deterministic_and_sized(corpus: shapes.Corpus) -> None:
    assert len(corpus.jobs) == 125_000
    assert corpus.seed == 20261208
    assert 105_000 < corpus.n_eligible < 120_000
    again = shapes.generate_corpus(2_000)
    twice = shapes.generate_corpus(2_000)
    assert again.jobs == twice.jobs
    assert again.weights == twice.weights


def test_corpus_has_null_sort_at_rows(corpus: shapes.Corpus) -> None:
    nulls = sum(1 for j in corpus.jobs if j.sort_at is None)
    assert 0.01 < nulls / len(corpus.jobs) < 0.06


def test_candidate_counts_track_w1(metrics: dict[str, shapes.ClassMetrics]) -> None:
    # W1 measured: common 31,622 / mixed10 8,925 / rare 317 / single 27,787
    # / max200 103,157. Same generator family; allow distribution drift.
    assert 25_000 < metrics["common"].candidates < 40_000
    assert 5_000 < metrics["mixed10"].candidates < 15_000
    assert metrics["rare"].candidates < 1_000
    assert 20_000 < metrics["single"].candidates < 35_000
    assert 90_000 < metrics["max200"].candidates < 115_000
    assert metrics["rare"].bounded is False
    assert all(metrics[n].bounded for n in ("common", "mixed10", "single", "max200"))


def test_shape_a_equals_uncapped_reference_prefix(
    metrics: dict[str, shapes.ClassMetrics],
) -> None:
    for name, m in metrics.items():
        assert m.a_prefix_exact, f"shape A diverged from reference for {name}"


def test_shape_a_sequence_equality_direct(corpus: shapes.Corpus) -> None:
    for skills in shapes.query_classes(corpus).values():
        reference = shapes.reference_uncapped(corpus, skills)
        assert shapes.shape_a(corpus, skills) == reference[: shapes.CAP]


def test_shape_b_equals_a_when_not_bounded(corpus: shapes.Corpus) -> None:
    rare = shapes.query_classes(corpus)["rare"]
    assert shapes.shape_b(corpus, rare) == shapes.shape_a(corpus, rare)


def test_shape_b_recall_thresholds(metrics: dict[str, shapes.ClassMetrics]) -> None:
    # Measured on this corpus (accepted idf1000_ln_v1 weights): R@20 and
    # R@100 pass every class; mixed10 R@500 = 0.818 FAILS the 0.85 floor
    # (W1 measured 0.870 with its different round()+1000 weights). The
    # threshold is binding and is not adjusted; the verdict is asserted.
    for name, m in metrics.items():
        assert m.r20 >= shapes.THRESHOLD_R20, f"{name} R@20 {m.r20:.3f}"
        assert m.r100 >= shapes.THRESHOLD_R100, f"{name} R@100 {m.r100:.3f}"
    for name in ("common", "rare", "single", "max200"):
        assert metrics[name].r500 >= shapes.THRESHOLD_R500, name
    assert metrics["mixed10"].r500 < shapes.THRESHOLD_R500


def test_shape_b_overlap_verdicts_are_honest(
    metrics: dict[str, shapes.ClassMetrics],
) -> None:
    # Accepted correction: single (W1 0.802) passes the 0.75 floor;
    # mixed10 (W1 0.604) and max200 (W1 0.659) fail it. Assert the
    # verdict pattern on this corpus without touching the floor.
    assert metrics["rare"].seq_overlap == 1.0
    assert metrics["common"].seq_overlap >= shapes.THRESHOLD_OVERLAP
    assert metrics["single"].seq_overlap >= shapes.THRESHOLD_OVERLAP
    assert metrics["mixed10"].seq_overlap < shapes.THRESHOLD_OVERLAP
    assert metrics["max200"].seq_overlap < shapes.THRESHOLD_OVERLAP
    assert metrics["mixed10"].b_passes is False
    assert metrics["max200"].b_passes is False
    assert metrics["common"].b_passes is True
    assert metrics["single"].b_passes is True
    assert metrics["rare"].b_passes is True


def test_shape_b_top20_exact_on_this_corpus(
    metrics: dict[str, shapes.ClassMetrics],
) -> None:
    for name, m in metrics.items():
        assert m.b_top20_exact, f"{name} top-20 diverged"


def test_determinism_repeated_runs(corpus: shapes.Corpus) -> None:
    skills = shapes.query_classes(corpus)["common"]
    first = shapes.shape_b(corpus, skills)
    for _ in range(3):
        assert shapes.shape_b(corpus, skills) == first


def test_small_corpus_shapes_agree_with_brute_force() -> None:
    small = shapes.generate_corpus(3_000, seed=42)
    for skills in shapes.query_classes(small).values():
        reference = shapes.reference_uncapped(small, skills)
        assert shapes.shape_a(small, skills, cap=50) == reference[:50]
        b = shapes.shape_b(small, skills, cap=50)
        assert len(b) == min(50, len(reference))
        assert set(b) <= set(reference)
