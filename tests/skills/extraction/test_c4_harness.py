"""C4: harness per-token reporting, informational levels, fresh partition.

Synthetic only; every report stays labelled simulated and launch V1
stays not measured. The fresh partition (generator/split seed
20261209) is the M26 independent evaluation set for v2 behaviours:
v2 was tuned on integration findings, not on held-out results, and
the original held-out split remains an untouched v1 regression.
"""

import json
from pathlib import Path

from jobindex.skills.extraction.dictionary import (
    AliasIndex,
    AliasRecord,
    ContextRule,
    MatchType,
)
from jobindex.skills.extraction.harness import (
    Verdict,
    ambiguity_token_skills,
    evaluate,
)
from jobindex.skills.extraction.synthetic import (
    SyntheticPosting,
    build_synthetic_dictionary,
    generate,
)

FIXTURES_V2 = Path(__file__).parent.parent / "fixtures" / "synthetic_v2"


def _posting(pid: str, text: str, required: tuple[int, ...],
             preferred: tuple[int, ...] = (), tokens: tuple[str, ...] = ()) -> SyntheticPosting:
    return SyntheticPosting(
        posting_id=pid, title="Engineer", company="Company 01 GmbH",
        source="board_a", language="en", cluster_id=f"cl-{pid}", text=text,
        gold_required=list(required), gold_preferred=list(preferred),
        ambiguity_tokens=list(tokens),
    )


def test_ambiguity_tokens_derived_from_index() -> None:
    index = AliasIndex.from_records(build_synthetic_dictionary())
    mapping = ambiguity_token_skills(index)
    assert mapping["go"] == {4}
    assert mapping["c"] == {5}
    assert mapping["r"] == {9}
    assert mapping["java"] == {2}
    # Context-required watchlist tokens join the report set.
    assert mapping["python"] == {1}
    assert mapping["swift"] == {11}
    assert mapping["excel"] == {23}


def test_multi_skill_token_reports_once() -> None:
    records = [
        AliasRecord(14, "postgresql", MatchType.TOKEN),
        AliasRecord(601, "python", MatchType.CONTEXT_REQUIRED,
                    ContextRule(neighbours=frozenset({"scripting"}), any_tech_skill=True)),
        AliasRecord(602, "python", MatchType.CONTEXT_REQUIRED,
                    ContextRule(neighbours=frozenset({"scripting"}), any_tech_skill=True)),
    ]
    index = AliasIndex.from_records(records, dictionary_version=2)
    postings = [
        _posting(f"p{i}", "Requirements\n- Python scripting and PostgreSQL.",
                 (601, 14), tokens=("python",))
        for i in range(35)
    ] + [
        _posting(f"n{i}", "Requirements\n- A python in the garden.",
                 (), tokens=("python",))
        for i in range(5)
    ]
    report, _rows = evaluate(postings, index, split_name="c4-unit")
    metrics = {m["name"]: m for m in report["metrics"]}  # type: ignore[union-attr]
    assert metrics["ambiguity[python]_precision"]["value"] == 1.0
    assert metrics["ambiguity[python]_recall"]["value"] == 1.0
    assert metrics["ambiguity[python]_precision"]["support_postings"] == 40
    assert report["dictionary_version"] == 2


def test_per_token_zero_support_not_measured() -> None:
    index = AliasIndex.from_records(build_synthetic_dictionary())
    postings = [
        _posting(f"p{i}", "Requirements\n- Python experience.", (1,), tokens=("go",))
        for i in range(5)
    ]
    report, _rows = evaluate(postings, index, split_name="c4-unit")
    metrics = {m["name"]: m for m in report["metrics"]}  # type: ignore[union-attr]
    assert metrics["ambiguity[go]_precision"]["verdict"] == Verdict.NOT_MEASURED
    assert report["exit_code"] == 2  # not measured never passes


def test_requirement_level_informational_accuracy() -> None:
    index = AliasIndex.from_records(build_synthetic_dictionary(), dictionary_version=2)
    postings = [
        _posting("a", "Requirements\n- Python experience.\n\nNice to have\n- Docker.",
                 (1,), preferred=(16,)),
        _posting("b", "Requirements\n- Python experience. Docker is a plus.",
                 (1,), preferred=(16,)),
        # Gold says Docker preferred; text states it as required.
        _posting("c", "Requirements\n- Docker required.", (), preferred=(16,)),
    ]
    report, _rows = evaluate(postings, index, split_name="c4-unit")
    level = report["informational"]["requirement_level_accuracy"]  # type: ignore[index]
    assert level["total"] == 5
    assert level["correct"] == 4
    assert level["preferred_predicted_required"] == 1
    assert level["required_predicted_preferred"] == 0
    assert level["gated"] is False


def test_fresh_partition_fixtures_leakage_and_labels() -> None:
    manifest = json.loads((FIXTURES_V2 / "split_manifest.json").read_text())
    assert manifest["rng_seed"] == 20261209
    assert manifest["leakage"]["passed"] is True
    assert manifest["leakage"]["cross_split_grouping_violations"] == 0
    for name in ("v1_report_heldout_v2engine", "v1_report_calibration_v2engine"):
        report = json.loads((FIXTURES_V2 / f"{name}.json").read_text())
        assert report["evidence_label"] == "simulated (synthetic)"
        assert "not measured" in report["launch_v1_status"]
        assert report["dictionary_version"] == 2
        metrics = {m["name"]: m for m in report["metrics"]}
        # Core classes and the four Gate 2 ambiguity tokens pass.
        core = [
            "overall_precision", "overall_recall", "boilerplate_precision",
            "boilerplate_fp_rate", "negation_suppression",
        ]
        assert all(metrics[n]["verdict"] == "pass" for n in core)
        for token in ("go", "c", "r", "java"):
            assert metrics[f"ambiguity[{token}]_precision"]["verdict"] == "pass"
            assert metrics[f"ambiguity[{token}]_recall"]["verdict"] == "pass"
        # Watchlist tokens carry only 24 gold tags in the synthetic
        # set: per-token support < 30 after splitting, so they are
        # honestly not measured (exit 2), never passed on thin support.
        watchlist = [
            m for m in report["metrics"]
            if m["name"].startswith("ambiguity[")
            and m["name"].split("[")[1].split("]")[0]
            in {"excel", "ruby", "rust", "spring", "swift"}
        ]
        assert watchlist and all(
            m["verdict"] == "not_measured" for m in watchlist
        )
        assert report["exit_code"] == 2
        assert report["informational"]["requirement_level_accuracy"]["gated"] is False


def test_fresh_partition_generation_is_independent() -> None:
    fresh_ids = {p.posting_id for p in generate(seed=20261209)}
    original_ids = {p.posting_id for p in generate()}
    assert fresh_ids  # ids are seed-scoped; texts differ by construction
    fresh_texts = {p.text for p in generate(seed=20261209)[:50]}
    original_texts = {p.text for p in generate()[:50]}
    assert fresh_texts != original_texts
    assert len(fresh_ids) == len(generate(seed=20261209))
    assert original_ids
