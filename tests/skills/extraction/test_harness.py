"""Harness tests: denominators, zero-denominator, CI, verdicts, split."""

import json
from pathlib import Path

from jobindex.skills.extraction.dictionary import AliasIndex
from jobindex.skills.extraction.harness import (
    Metric,
    Verdict,
    evaluate,
    wilson_interval,
    write_outputs,
)
from jobindex.skills.extraction.split import split_postings
from jobindex.skills.extraction.synthetic import (
    build_synthetic_dictionary,
    generate,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "synthetic_v1"


def test_wilson_interval_known_values() -> None:
    lo, hi = wilson_interval(50, 100)  # type: ignore[misc]
    assert abs(lo - 0.4038) < 0.001 and abs(hi - 0.5962) < 0.001
    assert wilson_interval(0, 0) is None
    lo, hi = wilson_interval(10, 10)  # type: ignore[misc]
    assert 0.72 < lo < 0.73 and hi == 1.0


def test_zero_denominator_not_measured() -> None:
    metric = Metric("x", 0, 0, 0.85, postings=100, min_postings=30)
    assert metric.verdict is Verdict.NOT_MEASURED
    assert metric.value is None


def test_support_gate_not_measured() -> None:
    metric = Metric("x", 10, 10, 0.85, postings=5, min_postings=30)
    assert metric.verdict is Verdict.NOT_MEASURED


def test_kappa_gate_not_measured() -> None:
    metric = Metric("x", 100, 100, 0.85, postings=100, min_postings=30, kappa=0.5)
    assert metric.verdict is Verdict.NOT_MEASURED


def test_pass_fragile_and_fail() -> None:
    fragile = Metric("x", 10, 10, 0.90, postings=50, min_postings=30)
    assert fragile.verdict is Verdict.PASS_FRAGILE
    solid = Metric("x", 100, 100, 0.90, postings=50, min_postings=30)
    assert solid.verdict is Verdict.PASS
    failing = Metric("x", 50, 100, 0.90, postings=50, min_postings=30)
    assert failing.verdict is Verdict.FAIL
    upper = Metric("fp", 20, 100, 0.10, postings=50, min_postings=30, upper_bound=True)
    assert upper.verdict is Verdict.FAIL


def test_synthetic_counts_meet_rg2_shape() -> None:
    posts = generate()
    assert sum(len(p.negated_mentions) for p in posts) >= 75
    assert sum(1 for p in posts if p.language == "de") >= 50
    assert sum(1 for p in posts if p.language == "nl") >= 50
    near_dup = {p.cluster_id for p in posts if p.cluster_id.startswith("cl-neardup")}
    assert len(near_dup) >= 15
    for token in ("go", "c", "r", "java"):
        assert sum(1 for p in posts if token in p.ambiguity_tokens) >= 75


def test_generation_deterministic() -> None:
    first = [p.to_json() for p in generate()]
    second = [p.to_json() for p in generate()]
    assert first == second


def test_split_leakage_zero_on_fixture_subset() -> None:
    posts = generate()[:400]  # bounded runtime; full split is fixture-verified
    result = split_postings(posts)
    assert result.leakage["passed"] is True
    assert result.leakage["straddling_groups"] == 0
    assert result.leakage["cross_split_grouping_violations"] == 0


def test_fixture_manifest_leakage_and_supports() -> None:
    manifest = json.loads((FIXTURES / "split_manifest.json").read_text())
    assert manifest["leakage"]["passed"] is True
    assert manifest["leakage"]["cross_split_grouping_violations"] == 0
    held = [g for g in manifest["groups"] if g["split"] == "heldout"]
    held_postings = sum(len(g["posting_ids"]) for g in held)
    assert held_postings >= 400


def test_fixture_reports_deterministic_and_labelled() -> None:
    for name in ("v1_report_calibration", "v1_report_heldout"):
        report = json.loads((FIXTURES / f"{name}.json").read_text())
        assert report["evidence_label"] == "simulated (synthetic)"
        assert "not measured" in report["launch_v1_status"]
        assert report["exit_code"] == 0
        assert all(m["verdict"] == "pass" for m in report["metrics"])


def test_evaluate_deterministic_bytes(tmp_path: Path) -> None:
    posts = generate()[:60]
    index = AliasIndex.from_records(build_synthetic_dictionary())
    report_a, rows_a = evaluate(posts, index, split_name="calibration")
    report_b, rows_b = evaluate(posts, index, split_name="calibration")
    write_outputs(report_a, rows_a, tmp_path / "a")
    write_outputs(report_b, rows_b, tmp_path / "b")
    assert (tmp_path / "a" / "v1_report.json").read_bytes() == (
        tmp_path / "b" / "v1_report.json"
    ).read_bytes()
    assert (tmp_path / "a" / "predictions.jsonl").read_bytes() == (
        tmp_path / "b" / "predictions.jsonl"
    ).read_bytes()
