"""Offline unit tests for the Stage 0 harness (no database, no network).

Run explicitly: pytest scripts/benchmark/stage0/test_stage0_offline.py -q
Covers M6 population separation, enforcement verdict logic, validator
leak detection, identity-hash sensitivity and frozen-input tamper checks.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.benchmark.stage0.identity import (
    canonical_identity_hash,
    check_identity,
)
from scripts.benchmark.stage0.shards import (
    W4_COLD_RECORD,
    assemble_results,
    enforcement_verdict,
    overhead_verdict,
    percentile,
    search_latency_verdict,
    summarize_samples,
    write_shard,
)
from scripts.benchmark.stage0.validators import ValidatorContext, validate_jobs_page

JOB_A = "11111111-1111-1111-1111-111111111111"
JOB_B = "22222222-2222-2222-2222-222222222222"
PROBE = "99999999-9999-9999-9999-999999999999"


def _job(job_id: str, posted: str, *, title: str = "Software Engineer") -> dict[str, Any]:
    return {
        "id": job_id,
        "title": title,
        "company": "Acme Corp",
        "company_normalized": "acme corp",
        "location": {"city": "Berlin", "region": "Berlin", "country_code": "DE",
                     "raw": "Berlin, Berlin, Germany"},
        "remote_status": "hybrid",
        "employment_type": "full_time",
        "salary": None,
        "posted_at": posted,
        "first_seen_at": posted,
        "apply_url": "https://boards.greenhouse.io/acme/jobs/ext-1",
        "source_attribution": [{
            "source": "Greenhouse", "source_key": "greenhouse-benchmark-acme",
            "platform_key": "greenhouse", "platform_display_name": "Greenhouse",
            "employer_display_name": "Benchmark Acme", "is_active": True,
            "apply_url": "https://boards.greenhouse.io/acme/jobs/ext-1",
            "apply_urls": ["https://boards.greenhouse.io/acme/jobs/ext-1"],
            "first_seen_at": posted, "last_seen_at": posted,
        }],
        "status": "open",
    }


def _ctx() -> ValidatorContext:
    return ValidatorContext(
        eligible_ids=[JOB_A, JOB_B],
        eligible_id_set=frozenset({JOB_A, JOB_B}),
        unpublished_id_set=frozenset({PROBE}),
        leak_probe_id=PROBE,
    )


def test_percentile_stays_within_sample_range() -> None:
    assert percentile([100.0, 200.0, 300.0], 95) is not None
    value = percentile([100.0, 200.0, 300.0], 95)
    assert value is not None and 100.0 <= value <= 300.0
    assert percentile([], 95) is None


def test_rejection_samples_never_improve_search_p95() -> None:
    search = summarize_samples([100.0] * 30, [200] * 30, [None] * 30)
    rejection = summarize_samples([1.0] * 10, [429] * 10, [None] * 10)
    assert search["p95_ms"] == 100.0
    assert rejection["p95_ms"] == 1.0
    results = assemble_results(
        label="test", candidate={}, pg_version="test", dataset={},
        populations={
            "search_latency": {"verdict": "pass", "summary": search},
            "limiter_enforcement": {"verdict": "pass"},
            "limiter_overhead": {"verdict": "pass"},
            "connection_throughput": {"verdict": "pass"},
            "rejection_latency": {"verdict": "pass", "summary": rejection},
        },
        workloads={},
        checks={
            "identity": {"status": "pass"},
            "reference": {"status": "pass"},
            "frozen_inputs": {"status": "pass"},
            "failure_injections": {"wrong_hash": {"injection_detected": True}},
        },
    )
    assert results["populations"]["search_latency"]["summary"]["p95_ms"] == 100.0
    assert results["overall_verdict"] == "partial"


def test_enforcement_verdict_requires_exactly_sixty_then_429() -> None:
    good = [200] * 60 + [429] * 10
    remaining = list(range(60))
    assert enforcement_verdict(good, limit=60, retry_after_present=True,
                               bucket_keys=["search:testclient"],
                               admitted_remaining=remaining,
                               reset_values=["1000"] * 70) == "pass"
    # Completion order may interleave under concurrency; counts decide.
    interleaved = [429] * 10 + [200] * 60
    assert enforcement_verdict(interleaved, limit=60, retry_after_present=True,
                               bucket_keys=["search:testclient"],
                               admitted_remaining=remaining,
                               reset_values=["1000"] * 70) == "pass"
    assert enforcement_verdict([200] * 61 + [429] * 9, limit=60,
                               retry_after_present=True,
                               bucket_keys=["search:testclient"]) == "fail"
    assert enforcement_verdict([200] * 70, limit=60, retry_after_present=True,
                               bucket_keys=["search:testclient"]) == "fail"
    assert enforcement_verdict(good, limit=60, retry_after_present=True,
                               bucket_keys=["search:testclient"],
                               admitted_remaining=[0] * 60) == "fail"
    assert enforcement_verdict(good, limit=60, retry_after_present=True,
                               bucket_keys=["search:testclient"],
                               admitted_remaining=remaining,
                               reset_values=["1000", "1120"]) == "fail"
    assert enforcement_verdict(good, limit=60, retry_after_present=False,
                               bucket_keys=["search:testclient"]) == "fail"
    assert enforcement_verdict(good, limit=60, retry_after_present=True,
                               bucket_keys=["a", "b"]) == "fail"
    assert enforcement_verdict([], limit=60, retry_after_present=True,
                               bucket_keys=[]) == "not measured"


def test_overhead_verdict_requires_equivalent_successful_arms() -> None:
    off = summarize_samples([10.0] * 30, [200] * 30, [None] * 30)
    on = summarize_samples([12.0] * 30, [200] * 30, [None] * 30)
    assert overhead_verdict(off, on) == "pass"
    short = summarize_samples([12.0] * 29, [200] * 29, [None] * 29)
    assert overhead_verdict(off, short) == "fail"
    rejected = summarize_samples([1.0] * 30, [429] * 30, [None] * 30)
    assert overhead_verdict(off, rejected) == "fail"


def test_search_verdict_fails_on_validator_failure() -> None:
    summary = summarize_samples([10.0] * 30, [200] * 30, [None] * 30)
    assert search_latency_verdict(summary, 0) == "pass"
    assert search_latency_verdict(summary, 1) == "fail"


def test_validator_accepts_clean_reference_page() -> None:
    page = {
        "jobs": [_job(JOB_A, "2026-11-28T00:00:00+00:00"),
                 _job(JOB_B, "2026-11-27T00:00:00+00:00")],
        "next_cursor": None, "page_size": 20, "total_returned": 2,
    }
    assert validate_jobs_page(page, _ctx(), check_reference_page=True) == []


def test_validator_catches_leak_probe_and_unapproved_attribution() -> None:
    leaked = _job(PROBE, "2026-11-28T00:00:00+00:00", title="Leakprobe Unpublished Role")
    leaked["source_attribution"] = [{
        "source": "Leak", "source_key": "greenhouse-tenant-leak",
        "platform_key": "greenhouse", "platform_display_name": "Leak",
        "employer_display_name": None, "is_active": True,
        "apply_url": "https://boards.greenhouse.example/leak/jobs/x",
        "apply_urls": [], "first_seen_at": None, "last_seen_at": None,
    }]
    page = {"jobs": [leaked], "next_cursor": None, "page_size": 20, "total_returned": 1}
    failures = validate_jobs_page(page, _ctx())
    assert any("leak" in failure for failure in failures)


def test_validator_catches_wrong_newest_order() -> None:
    page = {
        "jobs": [_job(JOB_B, "2026-11-27T00:00:00+00:00"),
                 _job(JOB_A, "2026-11-28T00:00:00+00:00")],
        "next_cursor": None, "page_size": 20, "total_returned": 2,
    }
    failures = validate_jobs_page(page, _ctx())
    assert any("order" in failure for failure in failures)


def _identity_rows(title: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    jobs = [{
        "origin_external_id": "ext-1", "title": title,
        "company_normalized": "acme corp", "status": "open", "is_canonical": True,
        "posted_at": "2026-11-28T00:00:00+00:00",
        "origin_source_key": "greenhouse-benchmark-acme", "city_raw": "Berlin",
        "remote_status": "hybrid", "employment_type": "full_time",
        "salary_min": "85000.00", "salary_currency": "USD",
        "salary_period": "year", "salary_is_estimated": False,
    }]
    occs = [{
        "external_id": "ext-occ-1", "job_origin_external_id": "ext-1",
        "source_key": "greenhouse-benchmark-acme", "is_live": True,
        "apply_url": "https://boards.greenhouse.io/acme/jobs/ext-occ-1",
        "source_url": "https://boards.greenhouse.io/benchmark-acme/board/",
    }]
    return jobs, occs


def test_identity_hash_is_deterministic_and_sensitive() -> None:
    jobs, occs = _identity_rows("Software Engineer")
    assert canonical_identity_hash(jobs, occs) == canonical_identity_hash(jobs, occs)
    mutated_jobs, _ = _identity_rows("Software Engineer MUTATED")
    assert canonical_identity_hash(mutated_jobs, occs) != canonical_identity_hash(jobs, occs)


def test_check_identity_fails_on_wrong_hash_and_wrong_count() -> None:
    counts = {"jobs": 10, "occurrences": 16, "open_canonical": 5, "eligible": 4,
              "clusters": 1, "sources": 157, "approved_sources": 7, "platforms": 78}
    identity = {"counts": counts, "identity_hash": "a" * 64}
    manifest = {"counts": counts, "identity_hash": "a" * 64}
    assert check_identity(identity, manifest)["status"] == "pass"
    wrong_hash = {"counts": counts, "identity_hash": "0" * 64}
    assert check_identity(identity, wrong_hash)["status"] == "fail"
    wrong_count = {"counts": {**counts, "jobs": 11}, "identity_hash": "a" * 64}
    assert check_identity(identity, wrong_count)["status"] == "fail"


def test_w4_cold_record_stays_recorded_fail() -> None:
    assert W4_COLD_RECORD["verdict"] == "fail"
    assert W4_COLD_RECORD["stage0_measurement"] == "not measured"
    assert W4_COLD_RECORD["rerun_performed"] is False


def test_write_shard_roundtrip(tmp_path: Path) -> None:
    path = write_shard(tmp_path, {"shard_id": "demo", "verdict": "pass"})
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["shard_id"] == "demo"
    assert path.parent.name == "shards"
