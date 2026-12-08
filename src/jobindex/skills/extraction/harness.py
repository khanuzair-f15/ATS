"""V1 metric harness with accepted enforcement definitions (Gate 2, T2).

Thresholds are the binding values accepted by Uzair 2026-12-08
01:55/01:56 IST (Gate 1 freeze section 9). Enforcement, defined before
evaluation:

- precision = TP/(TP+FP), recall = TP/(TP+FN) per class, micro-averaged
  over skill instances. TP: predicted skill in gold required-or-
  preferred; FN: gold required skill not predicted (W2 section 5.3).
- boilerplate FP rate = FP predictions on boilerplate-tagged postings /
  total predictions on boilerplate-tagged postings; per-source: same
  restricted to that source's postings.
- negation suppression = correctly suppressed gold negated mentions /
  gold negated mentions.
- ambiguity P/R per token restricted to that token's skill predictions
  and gold within token-tagged postings.
- multilingual P/R per language; EN-parity gap = |EN metric - language
  metric| in percentage points, for precision and recall.
- zero denominator => "not measured" (never pass, never 0/0 = pass).
- support gates: >= 30 postings per class (and per ambiguity token),
  >= 20 postings per language and per source; insufficient support =>
  not measured. Cohen's kappa < 0.60 => not measured (synthetic gold
  is kappa = 1.0 by construction and labelled as such).
- 95% Wilson score intervals for every proportion metric.
- verdicts: pass = point estimate meets floor AND support met AND
  kappa gate met; pass_fragile = pass conditions met but the Wilson
  lower bound is below the floor (not launch-passing; needs more
  support); fail = point estimate below floor with support met;
  not_measured = support/kappa/denominator gate unmet.
- exit codes: 0 = all measured classes pass; 1 = a measured class
  fails; 2 = a class is not measured or pass_fragile.

Synthetic results are simulated evidence and are NOT production V1
evidence; launch V1 remains not measured until permitted real captures
exist (M23: 0 classes permitted today).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from jobindex.skills.extraction.dictionary import AliasIndex, MatchType
from jobindex.skills.extraction.engine import ENGINE_VERSION, EngineConfig, extract
from jobindex.skills.extraction.synthetic import SKILLS, SyntheticPosting

HARNESS_VERSION = "t2-harness-1"
THRESHOLD_TABLE_VERSION = "v1-accepted-2026-12-08"
Z_95 = 1.959964

MIN_CLASS_POSTINGS = 30
MIN_TOKEN_POSTINGS = 30
MIN_LANGUAGE_POSTINGS = 20
MIN_SOURCE_POSTINGS = 20
KAPPA_FLOOR = 0.60

FLOORS = {
    "overall_precision": 0.85,
    "overall_recall": 0.75,
    "boilerplate_precision": 0.90,
    "boilerplate_fp_rate_max": 0.10,
    "negation_suppression": 0.90,
    "ambiguity_precision": 0.90,
    "ambiguity_recall": 0.70,
    "multilingual_precision": 0.80,
    "multilingual_recall": 0.60,
    "en_parity_gap_pp_max": 15.0,
}

# Gate 2 ambiguity tokens (synthetic gold tags). C4 generalizes
# per-token reporting: tokens are the union of these tags and every
# ambiguous first key in the evaluated index (context_required /
# exact_case_sensitive / context-carrying records), so a token shared
# by several skills (e.g. dictionary v2 ``python``) reports once with
# posting-level counts over its skill set.
_TOKEN_SKILLS = {"go": 4, "c": 5, "r": 9, "java": 2}


def ambiguity_token_skills(index: AliasIndex) -> dict[str, set[int]]:
    """Map ambiguity token -> skill ids, from gold tags and the index."""
    mapping: dict[str, set[int]] = {tok: {sid} for tok, sid in _TOKEN_SKILLS.items()}
    for record in index.records:
        if (
            record.match_type
            in (MatchType.CONTEXT_REQUIRED, MatchType.EXACT_CASE_SENSITIVE)
            or record.context is not None
        ):
            mapping.setdefault(record.keys[0], set()).add(record.skill_id)
    return mapping


class Verdict(StrEnum):
    PASS = "pass"  # noqa: S105 (verdict name, not a credential)
    PASS_FRAGILE = "pass_fragile"  # noqa: S105
    FAIL = "fail"
    NOT_MEASURED = "not_measured"


def wilson_interval(successes: int, total: int) -> tuple[float, float] | None:
    """95% Wilson score interval; None for a zero denominator."""
    if total <= 0:
        return None
    p = successes / total
    z2 = Z_95 * Z_95
    denom = 1 + z2 / total
    centre = (p + z2 / (2 * total)) / denom
    half = Z_95 * math.sqrt(p * (1 - p) / total + z2 / (4 * total * total)) / denom
    return (round(max(0.0, centre - half), 12), round(min(1.0, centre + half), 12))


@dataclass
class Metric:
    name: str
    numerator: int
    denominator: int
    floor: float
    postings: int
    min_postings: int
    gold_instances: int = 0
    predicted_instances: int = 0
    kappa: float = 1.0
    upper_bound: bool = False  # True when the floor is a maximum (FP rate)
    value: float | None = field(init=False, default=None)
    ci: tuple[float, float] | None = field(init=False, default=None)
    verdict: Verdict = field(init=False, default=Verdict.NOT_MEASURED)
    reason: str = field(init=False, default="")

    def __post_init__(self) -> None:
        self.evaluate()

    def evaluate(self) -> None:
        if self.denominator <= 0:
            self.verdict, self.reason = Verdict.NOT_MEASURED, "zero denominator"
            return
        self.value = self.numerator / self.denominator
        self.ci = wilson_interval(self.numerator, self.denominator)
        if self.postings < self.min_postings:
            self.verdict = Verdict.NOT_MEASURED
            self.reason = f"support {self.postings} < {self.min_postings} postings"
            return
        if self.kappa < KAPPA_FLOOR:
            self.verdict = Verdict.NOT_MEASURED
            self.reason = f"kappa {self.kappa:.2f} < {KAPPA_FLOOR:.2f}"
            return
        assert self.ci is not None and self.value is not None
        if self.upper_bound:
            meets = self.value <= self.floor
            fragile = meets and self.ci[1] > self.floor
        else:
            meets = self.value >= self.floor
            fragile = meets and self.ci[0] < self.floor
        if not meets:
            self.verdict, self.reason = Verdict.FAIL, "point estimate below floor"
        elif fragile:
            self.verdict = Verdict.PASS_FRAGILE
            self.reason = "Wilson bound crosses floor; more support required"
        else:
            self.verdict, self.reason = Verdict.PASS, ""

    def to_json(self) -> dict[str, object]:
        return {
            "name": self.name,
            "value": None if self.value is None else round(self.value, 4),
            "numerator": self.numerator,
            "denominator": self.denominator,
            "floor": self.floor,
            "upper_bound": self.upper_bound,
            "ci95": None if self.ci is None else [round(self.ci[0], 4), round(self.ci[1], 4)],
            "support_postings": self.postings,
            "min_postings": self.min_postings,
            "gold_instances": self.gold_instances,
            "predicted_instances": self.predicted_instances,
            "kappa": self.kappa,
            "verdict": str(self.verdict),
            "reason": self.reason,
        }


@dataclass
class _Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    postings: int = 0
    gold: int = 0
    predicted: int = 0


def _pr_counts(postings: list[SyntheticPosting], predicted: dict[str, set[int]]) -> _Counts:
    counts = _Counts(postings=len(postings))
    for p in postings:
        pred = predicted[p.posting_id]
        gold_ok = set(p.gold_required) | set(p.gold_preferred)
        counts.tp += len(pred & gold_ok)
        counts.fp += len(pred - gold_ok)
        counts.fn += len(set(p.gold_required) - pred)
        counts.gold += len(p.gold_required)
        counts.predicted += len(pred)
    return counts


def _pr_metrics(prefix: str, counts: _Counts, p_floor: float, r_floor: float,
                min_postings: int, kappa: float) -> list[Metric]:
    return [
        Metric(f"{prefix}_precision", counts.tp, counts.tp + counts.fp, p_floor,
               counts.postings, min_postings, counts.gold, counts.predicted, kappa),
        Metric(f"{prefix}_recall", counts.tp, counts.tp + counts.fn, r_floor,
               counts.postings, min_postings, counts.gold, counts.predicted, kappa),
    ]


def evaluate(
    postings: list[SyntheticPosting],
    index: AliasIndex,
    *,
    split_name: str,
    kappa: float = 1.0,
    kappa_label: str = "synthetic gold: kappa=1.0 by construction",
    config: EngineConfig | None = None,
) -> tuple[dict[str, object], list[dict[str, object]]]:
    """Run extraction over *postings* and compute every V1 metric."""
    predicted: dict[str, set[int]] = {}
    predicted_required: dict[str, set[int]] = {}
    negated_pred: dict[str, set[int]] = {}
    prediction_rows: list[dict[str, object]] = []
    for p in postings:
        result = extract(p.text, index, config)
        predicted_required[p.posting_id] = result.required_skill_ids
        predicted[p.posting_id] = result.skill_ids
        negated_pred[p.posting_id] = {m.skill_id for m in result.negated}
        prediction_rows.append({
            "posting_id": p.posting_id,
            "predicted_skill_ids": sorted(result.skill_ids),
            "evidence": [
                {"skill_id": e.skill_id, "alias": e.alias_text, "start": e.start,
                 "end": e.end, "section": str(e.section),
                 "requirement_level": str(e.requirement_level)}
                for e in result.evidence
            ],
            "negated_skill_ids": sorted(negated_pred[p.posting_id]),
            "boilerplate_suppressed_skill_ids": sorted(
                {m.skill_id for m in result.boilerplate_suppressed}
            ),
        })

    metrics: list[Metric] = []
    overall = _pr_counts(postings, predicted)
    metrics += _pr_metrics("overall", overall, FLOORS["overall_precision"],
                           FLOORS["overall_recall"], MIN_CLASS_POSTINGS, kappa)

    boiler = [p for p in postings if "boilerplate" in p.failure_tags]
    b_counts = _pr_counts(boiler, predicted)
    metrics.append(Metric(
        "boilerplate_precision", b_counts.tp, b_counts.tp + b_counts.fp,
        FLOORS["boilerplate_precision"], b_counts.postings, MIN_CLASS_POSTINGS,
        b_counts.gold, b_counts.predicted, kappa))
    metrics.append(Metric(
        "boilerplate_fp_rate", b_counts.fp, b_counts.predicted,
        FLOORS["boilerplate_fp_rate_max"], b_counts.postings, MIN_CLASS_POSTINGS,
        b_counts.gold, b_counts.predicted, kappa, upper_bound=True))
    for source in sorted({p.source for p in boiler}):
        subset = [p for p in boiler if p.source == source]
        s_counts = _pr_counts(subset, predicted)
        metrics.append(Metric(
            f"boilerplate_fp_rate[{source}]", s_counts.fp, s_counts.predicted,
            FLOORS["boilerplate_fp_rate_max"], s_counts.postings, MIN_SOURCE_POSTINGS,
            s_counts.gold, s_counts.predicted, kappa, upper_bound=True))

    neg_postings = [p for p in postings if p.negated_mentions]
    gold_neg = sum(len(p.negated_mentions) for p in neg_postings)
    suppressed = sum(
        1
        for p in neg_postings
        for m in p.negated_mentions
        if m.skill_id in negated_pred[p.posting_id]
        and m.skill_id not in predicted[p.posting_id]
    )
    metrics.append(Metric(
        "negation_suppression", suppressed, gold_neg,
        FLOORS["negation_suppression"], len(neg_postings), MIN_CLASS_POSTINGS,
        gold_neg, sum(len(predicted[p.posting_id]) for p in neg_postings), kappa))

    for token, skill_ids in sorted(ambiguity_token_skills(index).items()):
        subset = [p for p in postings if token in p.ambiguity_tokens]
        if not subset:
            continue
        tp = sum(1 for p in subset if predicted[p.posting_id] & skill_ids
                 and predicted[p.posting_id] & skill_ids
                 & (set(p.gold_required) | set(p.gold_preferred)))
        fp = sum(1 for p in subset if predicted[p.posting_id] & skill_ids
                 and not predicted[p.posting_id] & skill_ids
                 & (set(p.gold_required) | set(p.gold_preferred)))
        fn = sum(1 for p in subset if set(p.gold_required) & skill_ids
                 and not predicted[p.posting_id] & skill_ids)
        gold_n = sum(1 for p in subset if set(p.gold_required) & skill_ids)
        pred_n = sum(1 for p in subset if predicted[p.posting_id] & skill_ids)
        metrics += _pr_metrics(f"ambiguity[{token}]",
                               _Counts(tp, fp, fn, len(subset), gold_n, pred_n),
                               FLOORS["ambiguity_precision"],
                               FLOORS["ambiguity_recall"], MIN_TOKEN_POSTINGS, kappa)

    en_counts = _pr_counts([p for p in postings if p.language == "en"], predicted)
    en_p = en_counts.tp / (en_counts.tp + en_counts.fp) if en_counts.tp + en_counts.fp else None
    en_r = en_counts.tp / (en_counts.tp + en_counts.fn) if en_counts.tp + en_counts.fn else None
    for language in sorted({p.language for p in postings if p.language != "en"}):
        subset = [p for p in postings if p.language == language]
        counts = _pr_counts(subset, predicted)
        metrics += _pr_metrics(f"multilingual[{language}]", counts,
                               FLOORS["multilingual_precision"],
                               FLOORS["multilingual_recall"], MIN_LANGUAGE_POSTINGS, kappa)
        lang_p = counts.tp / (counts.tp + counts.fp) if counts.tp + counts.fp else None
        lang_r = counts.tp / (counts.tp + counts.fn) if counts.tp + counts.fn else None
        for label, en_val, lang_val in (("precision", en_p, lang_p), ("recall", en_r, lang_r)):
            gap_metric = Metric(
                f"en_parity_gap_{label}[{language}]", 0, 1,
                FLOORS["en_parity_gap_pp_max"], len(subset), MIN_LANGUAGE_POSTINGS,
                counts.gold, counts.predicted, kappa, upper_bound=True)
            if en_val is None or lang_val is None:
                gap_metric.value, gap_metric.ci = None, None
                gap_metric.verdict = Verdict.NOT_MEASURED
                gap_metric.reason = "zero denominator in EN or language metric"
            else:
                gap_pp = abs(en_val - lang_val) * 100
                gap_metric.value = round(gap_pp, 2)
                gap_metric.ci = None
                if len(subset) < MIN_LANGUAGE_POSTINGS or kappa < KAPPA_FLOOR:
                    gap_metric.verdict = Verdict.NOT_MEASURED
                    gap_metric.reason = "support/kappa gate unmet"
                elif gap_pp <= FLOORS["en_parity_gap_pp_max"]:
                    gap_metric.verdict, gap_metric.reason = Verdict.PASS, ""
                else:
                    gap_metric.verdict = Verdict.FAIL
                    gap_metric.reason = "EN-parity gap above 15pp"
            metrics.append(gap_metric)

    # Informational only (C4): required/preferred level accuracy over
    # correctly predicted skills. No accepted V1 floor exists for this
    # distinction, so it never affects verdicts or the exit code.
    level_correct = level_total = req_as_pref = pref_as_req = 0
    for p in postings:
        pred = predicted[p.posting_id]
        pred_req = predicted_required[p.posting_id]
        for sid in pred & set(p.gold_required):
            level_total += 1
            if sid in pred_req:
                level_correct += 1
            else:
                req_as_pref += 1
        for sid in pred & set(p.gold_preferred):
            level_total += 1
            if sid not in pred_req:
                level_correct += 1
            else:
                pref_as_req += 1
    level_ci = wilson_interval(level_correct, level_total)
    informational: dict[str, object] = {
        "requirement_level_accuracy": {
            "correct": level_correct,
            "total": level_total,
            "accuracy": (
                None if level_total == 0 else round(level_correct / level_total, 4)
            ),
            "ci95": (
                None
                if level_ci is None
                else [round(level_ci[0], 4), round(level_ci[1], 4)]
            ),
            "required_predicted_preferred": req_as_pref,
            "preferred_predicted_required": pref_as_req,
            "gated": False,
        }
    }

    verdicts = [m.verdict for m in metrics]
    if Verdict.FAIL in verdicts:
        exit_code = 1
    elif Verdict.NOT_MEASURED in verdicts or Verdict.PASS_FRAGILE in verdicts:
        exit_code = 2
    else:
        exit_code = 0
    report: dict[str, object] = {
        "harness_version": HARNESS_VERSION,
        "engine_version": ENGINE_VERSION,
        "dictionary_version": index.dictionary_version,
        "threshold_table_version": THRESHOLD_TABLE_VERSION,
        "split": split_name,
        "evidence_label": "simulated (synthetic)",
        "launch_v1_status": "not measured (no permitted real captures; M23 0 classes)",
        "kappa": kappa,
        "kappa_label": kappa_label,
        "postings": len(postings),
        "skills_in_dictionary": len(SKILLS),
        "exit_code": exit_code,
        "metrics": [m.to_json() for m in metrics],
        "informational": informational,
    }
    return report, prediction_rows


def render_markdown(report: dict[str, object]) -> str:
    lines = [
        f"# V1 report — {report['split']} split (synthetic)",
        "",
        f"- Evidence label: **{report['evidence_label']}** — synthetic results are "
        "not production V1 evidence.",
        f"- Launch V1 status: {report['launch_v1_status']}.",
        f"- Harness {report['harness_version']}, engine {report['engine_version']}, "
        f"thresholds {report['threshold_table_version']}.",
        f"- Postings: {report['postings']}; kappa: {report['kappa']} "
        f"({report['kappa_label']}).",
        f"- Exit code: {report['exit_code']} (0 pass / 1 fail / 2 not measured).",
        "",
        "| Metric | Value | 95% Wilson CI | Floor | Support (postings/gold/pred) | Verdict |",
        "|---|---|---|---|---|---|",
    ]
    metrics = report["metrics"]
    assert isinstance(metrics, list)
    for m in metrics:
        value = "n/a" if m["value"] is None else f"{m['value']:.4f}"
        ci = "n/a" if m["ci95"] is None else f"[{m['ci95'][0]:.3f}, {m['ci95'][1]:.3f}]"
        floor = f"≤{m['floor']}" if m["upper_bound"] else f"≥{m['floor']}"
        support = (
            f"{m['support_postings']}/{m['gold_instances']}/{m['predicted_instances']}"
        )
        verdict = m["verdict"] + (f" ({m['reason']})" if m["reason"] else "")
        lines.append(f"| {m['name']} | {value} | {ci} | {floor} | {support} | {verdict} |")
    informational = report.get("informational")
    if isinstance(informational, dict):
        level = informational.get("requirement_level_accuracy")
        if isinstance(level, dict):
            acc = "n/a" if level["accuracy"] is None else f"{level['accuracy']:.4f}"
            ci = (
                "n/a"
                if level["ci95"] is None
                else f"[{level['ci95'][0]:.3f}, {level['ci95'][1]:.3f}]"
            )
            lines += [
                "",
                "## Informational (not gated; no accepted V1 floor)",
                "",
                f"- Requirement-level accuracy: {acc} ({level['correct']}/"
                f"{level['total']}), 95% Wilson CI {ci}; "
                f"required→preferred {level['required_predicted_preferred']}, "
                f"preferred→required {level['preferred_predicted_required']}.",
            ]
    lines.append("")
    return "\n".join(lines)


def write_outputs(
    report: dict[str, object],
    prediction_rows: list[dict[str, object]],
    out_dir: Path,
    stem: str = "v1_report",
) -> int:
    """Write v1_report.json/.md + predictions.jsonl deterministically."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{stem}.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (out_dir / f"{stem}.md").write_text(render_markdown(report), encoding="utf-8")
    (out_dir / "predictions.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in prediction_rows),
        encoding="utf-8",
    )
    exit_code = report["exit_code"]
    assert isinstance(exit_code, int)
    return exit_code
