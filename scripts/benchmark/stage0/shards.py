"""Shard writer and per-population verdict assembly (M6 separation).

Populations are never merged: successful-search latency, fixed-key
rate-limit enforcement, limiter overhead on equivalent successful
requests, connection/throughput and 429 rejection latency each carry
their own samples, percentiles and verdict. Fast 429 rejections must
never enter or improve the search p95.
"""

from __future__ import annotations

import json
from pathlib import Path
from statistics import mean
from typing import Any

from scripts.benchmark.run_benchmark import _percentile

ENVIRONMENT_LABEL = "measured-disposable (Stage 0 rehearsal)"
P95_GATE_MS = 300.0

POPULATIONS = (
    "search_latency",
    "limiter_enforcement",
    "limiter_overhead",
    "connection_throughput",
    "rejection_latency",
)

# W4-COLD: the standing cold first-request relevance timeout is a
# recorded fail (Phase G, measured). Stage 0 records it verbatim and
# does not rerun it as a pass; warm W4 results never close it.
W4_COLD_RECORD: dict[str, Any] = {
    "workload": "W4-COLD",
    "verdict": "fail",
    "stage0_measurement": "not measured",
    "historical_record": (
        "Cold first-request relevance timeout recorded as fail in Phase G "
        "(measured). Carried verbatim into the promotion record and the "
        "U-06 decision until W4-COLD passes under the BENCHMARK_PACK §4 "
        "cold protocol (>=5 independent cold restarts) on a frozen "
        "candidate. Stage 0 does not rerun it."
    ),
    "rerun_performed": False,
}


def percentile(values: list[float], p: float) -> float | None:
    """Inclusive linear-interpolation percentile (Q27 method, reused)."""
    return _percentile(values, p)


def summarize_samples(
    samples_ms: list[float],
    statuses: list[int],
    errors: list[str | None],
) -> dict[str, Any]:
    """Per-population latency summary. Raw samples stay in the shard."""
    histogram: dict[str, int] = {}
    for status in statuses:
        histogram[str(status)] = histogram.get(str(status), 0) + 1
    return {
        "count": len(samples_ms),
        "p50_ms": percentile(samples_ms, 50),
        "p95_ms": percentile(samples_ms, 95),
        "p99_ms": percentile(samples_ms, 99),
        "min_ms": min(samples_ms) if samples_ms else None,
        "max_ms": max(samples_ms) if samples_ms else None,
        "mean_ms": mean(samples_ms) if samples_ms else None,
        "error_count": sum(1 for error in errors if error),
        "timeout_count": sum(1 for error in errors if error == "timeout"),
        "status_histogram": histogram,
        "p95_below_300ms": (
            percentile(samples_ms, 95) < P95_GATE_MS if samples_ms else None
        ),
    }


def search_latency_verdict(summary: dict[str, Any], validator_failures: int) -> str:
    """Stage 0 rehearsal verdict: protocol + correctness, not acceptance.

    The 300 ms acceptance gate binds Stage 1/2 on the final RC; Stage 0
    reports p95_below_300ms informationally and never claims acceptance.
    """
    if summary["count"] == 0:
        return "not measured"
    if summary["error_count"] or summary["timeout_count"] or validator_failures:
        return "fail"
    if set(summary["status_histogram"]) != {"200"}:
        return "fail"
    return "pass"


def enforcement_verdict(
    statuses: list[int],
    *,
    limit: int,
    retry_after_present: bool,
    bucket_keys: list[str],
    admitted_remaining: list[int] | None = None,
    reset_values: list[str] | None = None,
) -> str:
    """Fixed-key enforcement: exactly `limit` admissions, then 429s, one key.

    Admission order is established by the limiter's own count
    (X-RateLimit-Remaining values 0..limit-1, each exactly once), not
    by response completion order: under concurrency a 429 may complete
    before a slow admitted search. All responses must share one window
    reset value, proving the cell stayed inside a single window.
    """
    if not statuses:
        return "not measured"
    if statuses.count(200) != limit:
        return "fail"
    if statuses.count(429) != len(statuses) - limit:
        return "fail"
    if set(statuses) - {200, 429}:
        return "fail"
    if admitted_remaining is not None and sorted(admitted_remaining) != list(range(limit)):
        return "fail"
    if reset_values is not None and len(set(reset_values)) != 1:
        return "fail"
    if not retry_after_present:
        return "fail"
    if len(bucket_keys) != 1:
        return "fail"
    return "pass"


def overhead_verdict(off: dict[str, Any], on: dict[str, Any]) -> str:
    """Overhead measurement validity: equivalent successful arms only."""
    if off["count"] == 0 or on["count"] == 0:
        return "not measured"
    if off["count"] != on["count"]:
        return "fail"
    if set(off["status_histogram"]) != {"200"} or set(on["status_histogram"]) != {"200"}:
        return "fail"
    if off["error_count"] or on["error_count"]:
        return "fail"
    return "pass"


def write_shard(out_dir: Path, shard: dict[str, Any]) -> Path:
    """Write one JSON shard (one cell / one population) atomically."""
    shards_dir = out_dir / "shards"
    shards_dir.mkdir(parents=True, exist_ok=True)
    path = shards_dir / f"{shard['shard_id']}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(shard, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def shard_envelope(
    *,
    shard_id: str,
    workload: str,
    population: str,
    candidate_sha: str,
    dataset_identity_hash: str,
    pg_version: str,
    bucket_key: str | None = None,
) -> dict[str, Any]:
    """Common shard fields (BENCHMARK_PACK §5.4 subset for Stage 0)."""
    return {
        "shard_id": shard_id,
        "workload": workload,
        "population": population,
        "environment": ENVIRONMENT_LABEL,
        "acceptance_eligible": False,
        "candidate_sha": candidate_sha,
        "dataset_identity_hash": dataset_identity_hash,
        "pg_version": pg_version,
        "bucket_key": bucket_key,
        "percentile_method": "inclusive_linear_interpolation",
    }


def assemble_results(
    *,
    label: str,
    candidate: dict[str, Any],
    pg_version: str,
    dataset: dict[str, Any],
    populations: dict[str, Any],
    workloads: dict[str, Any],
    checks: dict[str, Any],
) -> dict[str, Any]:
    """Assemble results.json. Populations stay separate; no merged p95."""
    measured_verdicts = [
        populations[name]["verdict"]
        for name in POPULATIONS
        if populations.get(name, {}).get("verdict") in ("pass", "fail")
    ]
    checks_ok = all(
        checks.get(name, {}).get("status") == "pass"
        for name in ("identity", "reference", "frozen_inputs")
    )
    injections = checks.get("failure_injections", {})
    injections_ok = bool(injections) and all(
        item.get("injection_detected") is True for item in injections.values()
    )
    all_measured_pass = measured_verdicts and all(
        v == "pass" for v in measured_verdicts
    )
    if all_measured_pass and checks_ok and injections_ok:
        # W2-W17 latency and W4-COLD remain not measured / recorded fail,
        # so the rehearsal verdict is partial by design, never a full pass.
        overall = "partial"
    elif any(v == "fail" for v in measured_verdicts) or not checks_ok or not injections_ok:
        overall = "fail"
    else:
        overall = "not measured"
    return {
        "stage": 0,
        "label": label,
        "environment": ENVIRONMENT_LABEL,
        "acceptance_eligible": False,
        "acceptance_note": (
            "Stage 0 is harness/method evidence on disposable infrastructure. "
            "Acceptance (p95 <300 ms at conc 1/8, 20 ms RTT, >=100 requests/cell "
            "on the final RC) is not measured here."
        ),
        "candidate": candidate,
        "pg_version": pg_version,
        "dataset": dataset,
        "populations": populations,
        "workloads": workloads,
        "checks": checks,
        "overall_verdict": overall,
        "remaining_not_measured": [
            "W2-W17 latency cells (correctness probes only at Stage 0)",
            "W4-COLD cold protocol (recorded fail carried; not rerun)",
            "B-500K and B-HOSTED acceptance (U-06, final RC)",
            "Pool configs A-E comparison (U-13 evidence)",
            "20 ms added-RTT acceptance condition",
            "Matching workloads M-W1..M-W5 (Track C Gate 1 spec pending)",
        ],
    }
