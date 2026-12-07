"""Stage 0 harness rehearsal runner (BENCHMARK_PACK §2 Stage 0).

Route: in-process HTTP through the FastAPI app via httpx ASGI transport
(the app TestClient route), against a disposable PostgreSQL cluster.
Populations (M6) are measured and verdicted separately; 429 rejection
latencies never enter the search-latency population.

Cells:
- W1 conc1 -> search_latency population
- W1 conc8 -> connection_throughput population
- fixed-key Postgres limiter (60 per 120 s rehearsal window) -> limiter_enforcement counts +
  rejection_latency population (429 samples only)
- limiter on/off equivalent W1 arms -> limiter_overhead population
- W2-W17 -> correctness probes (single-shot, validators real) with
  latency verdicts honestly "not measured"
- W4-COLD -> record-only shard (historical fail, not rerun)

Deliberate-failure shards: wrong dataset hash, validator leak
(exclusion proof + synthetic-leak catch), frozen-input mutation.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import asyncpg
import httpx

from jobindex.api.rate_limit import PostgresRateLimiter
from scripts.benchmark.config import native_postgres_dsn
from scripts.benchmark.run_benchmark import (
    WL_BROAD_KEYWORD,
    WL_COVERAGE,
    WL_EXACT_COMPANY,
    WL_LOCATION,
    WL_PLATFORM,
    WL_REJECTED_URL_PAGINATION,
    WL_REMOTE_EMPLOYMENT,
    WL_SALARY,
    WL_SELECTIVE_KEYWORD,
    WL_SOURCE_DIRECTORY,
    WL_TRIGRAM_COMPANY,
    WL_ZERO_RESULTS,
    _job_text,
    _jobs,
    _location_text,
    _salary_matches,
)
from scripts.benchmark.stage0.app_factory import BypassLimiter, app_client, create_stage0_app
from scripts.benchmark.stage0.identity import (
    approved_source_ids,
    check_frozen_inputs,
    check_identity,
    compute_identity,
    freeze_inputs,
)
from scripts.benchmark.stage0.shards import (
    W4_COLD_RECORD,
    assemble_results,
    enforcement_verdict,
    overhead_verdict,
    search_latency_verdict,
    shard_envelope,
    summarize_samples,
    write_shard,
)
from scripts.benchmark.stage0.validators import (
    ValidatorContext,
    reference_eligible_ids,
    unpublished_job_ids,
    validate_coverage,
    validate_job_detail,
    validate_jobs_page,
    validate_sources_page,
    validate_zero_page,
)

W1_PARAMS = {"sort": "newest", "limit": "20"}
LIMITER_LIMIT = 60
LIMITER_WINDOW_S = 120  # rehearsal window; production window is 60 s (see cell note)


async def timed_get(
    client: httpx.AsyncClient, path: str, params: dict[str, Any] | None = None
) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        response = await client.get(path, params=params or {})
        ms = (time.perf_counter() - start) * 1000.0
        try:
            body = response.json()
        except ValueError:
            body = {}
        return {
            "ms": ms,
            "status": response.status_code,
            "body": body if isinstance(body, dict) else {},
            "headers": dict(response.headers),
            "error": None,
        }
    except httpx.TimeoutException:
        return {"ms": (time.perf_counter() - start) * 1000.0, "status": 0,
                "body": {}, "headers": {}, "error": "timeout"}
    except Exception as exc:
        return {"ms": (time.perf_counter() - start) * 1000.0, "status": 0,
                "body": {}, "headers": {}, "error": type(exc).__name__}


def _validate_w1(sample: dict[str, Any], ctx: ValidatorContext) -> list[str]:
    if sample["status"] != 200:
        return [f"expected HTTP 200, got {sample['status']}"]
    return validate_jobs_page(
        sample["body"], ctx, check_newest_order=True, check_reference_page=True
    )


async def run_sequential_cell(
    client: httpx.AsyncClient,
    ctx: ValidatorContext,
    *,
    warmup: int,
    measured: int,
) -> dict[str, Any]:
    """Sequential W1 cell: warm-up discarded, every response validated."""
    warmup_failures: list[str] = []
    for _ in range(warmup):
        sample = await timed_get(client, "/v1/jobs", W1_PARAMS)
        warmup_failures.extend(_validate_w1(sample, ctx))
    samples: list[dict[str, Any]] = []
    failures: list[str] = []
    validations = 0
    for _ in range(measured):
        sample = await timed_get(client, "/v1/jobs", W1_PARAMS)
        samples.append(sample)
        validations += 1
        failures.extend(_validate_w1(sample, ctx))
    summary = summarize_samples(
        [s["ms"] for s in samples],
        [s["status"] for s in samples],
        [s["error"] for s in samples],
    )
    return {
        "summary": summary,
        "samples_ms": [round(s["ms"], 3) for s in samples],
        "statuses": [s["status"] for s in samples],
        "validations_run": validations,
        "validation_failures": failures,
        "warmup_validation_failures": warmup_failures,
        "warmup_requests": warmup,
        "measured_requests": measured,
    }


async def run_concurrent_cell(
    client: httpx.AsyncClient,
    ctx: ValidatorContext,
    conn: Any,
    *,
    concurrency: int,
    measured: int,
) -> dict[str, Any]:
    """Closed-loop conc8 W1 cell with backend-count sampling."""
    semaphore = asyncio.Semaphore(concurrency)
    in_flight = 0
    max_in_flight = 0
    peak_search_backends = 0
    peak_total_backends = 0
    sampling = True

    async def sampler() -> None:
        nonlocal peak_search_backends, peak_total_backends
        while sampling:
            try:
                row = await conn.fetchrow(
                    """
                    SELECT
                      count(*) FILTER (WHERE usename = 'search_reader') AS search_backends,
                      count(*) AS total_backends
                    FROM pg_stat_activity WHERE datname = current_database()
                    """
                )
                peak_search_backends = max(peak_search_backends, int(row["search_backends"]))
                peak_total_backends = max(peak_total_backends, int(row["total_backends"]))
            except Exception:  # noqa: S110 - sampler is diagnostic only
                pass
            await asyncio.sleep(0.025)

    async def one() -> dict[str, Any]:
        nonlocal in_flight, max_in_flight
        async with semaphore:
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            try:
                return await timed_get(client, "/v1/jobs", W1_PARAMS)
            finally:
                in_flight -= 1

    sampler_task = asyncio.create_task(sampler())
    started = time.perf_counter()
    try:
        samples = await asyncio.gather(*(one() for _ in range(measured)))
    finally:
        sampling = False
        await sampler_task
    elapsed_s = time.perf_counter() - started
    failures: list[str] = []
    for sample in samples:
        failures.extend(_validate_w1(sample, ctx))
    summary = summarize_samples(
        [s["ms"] for s in samples],
        [s["status"] for s in samples],
        [s["error"] for s in samples],
    )
    return {
        "summary": summary,
        "samples_ms": [round(s["ms"], 3) for s in samples],
        "statuses": [s["status"] for s in samples],
        "validations_run": len(samples),
        "validation_failures": failures,
        "concurrency": concurrency,
        "max_in_flight": max_in_flight,
        "elapsed_s": round(elapsed_s, 3),
        "throughput_rps": round(len(samples) / elapsed_s, 3) if elapsed_s else None,
        "peak_search_backends": peak_search_backends,
        "peak_total_backends": peak_total_backends,
        "measured_requests": measured,
    }


async def run_correctness_probes(
    client: httpx.AsyncClient, ctx: ValidatorContext, manifest: dict[str, Any]
) -> dict[str, Any]:
    """Single-shot correctness probes for W2-W17 shapes (latency not measured)."""
    probes: dict[str, Any] = {}

    async def jobs_probe(
        workload: str,
        params: dict[str, Any],
        legacy_validate: Any,
        *,
        keyword: str | None = None,
        newest_order: bool = True,
    ) -> None:
        sample = await timed_get(client, "/v1/jobs", params)
        failures: list[str] = []
        if sample["status"] != 200:
            failures.append(f"expected HTTP 200, got {sample['status']}")
        else:
            failures.extend(validate_jobs_page(
                sample["body"], ctx, keyword=keyword, check_newest_order=newest_order
            ))
            if legacy_validate is not None and not legacy_validate(sample["body"]):
                failures.append("legacy workload validator failed")
        probes[workload] = {
            "probe_status": "pass" if not failures else "fail",
            "latency_verdict": "not measured",
            "diagnostic_latency_ms": round(sample["ms"], 3),
            "http_status": sample["status"],
            "failures": failures,
            "params": params,
        }

    await jobs_probe("W2", {"q": "engineer", "sort": "newest", "limit": "20"},
                     WL_BROAD_KEYWORD.validate, keyword="engineer")
    await jobs_probe("W3", {"q": "Niche Role 001", "sort": "newest", "limit": "20"},
                     WL_SELECTIVE_KEYWORD.validate, keyword="Niche Role 001")
    await jobs_probe("W4", {"q": "engineer", "sort": "relevance", "limit": "20"},
                     None, keyword="engineer", newest_order=False)
    await jobs_probe("W5", {"q": "Niche Role 001", "sort": "relevance", "limit": "20"},
                     None, keyword="Niche Role 001", newest_order=False)
    await jobs_probe("W6", {"company": "acme corp", "sort": "newest", "limit": "20"},
                     WL_EXACT_COMPANY.validate)
    await jobs_probe("W7", {"company": "acme cor", "sort": "newest", "limit": "20"},
                     WL_TRIGRAM_COMPANY.validate)
    await jobs_probe("W8", {"location": "Berlin", "sort": "newest", "limit": "20"},
                     WL_LOCATION.validate)
    await jobs_probe("W9", {"platform": "greenhouse", "sort": "newest", "limit": "20"},
                     WL_PLATFORM.validate)
    await jobs_probe(
        "W10",
        {"remote": "hybrid", "employment_type": "full_time", "sort": "newest", "limit": "20"},
        WL_REMOTE_EMPLOYMENT.validate,
    )
    await jobs_probe(
        "W11",
        {"salary_min": "70000.00", "salary_currency": "USD", "salary_period": "year",
         "sort": "newest", "limit": "20"},
        WL_SALARY.validate,
    )
    # Pack W12: selective keyword + location + remote + salary floor.
    sample12 = await timed_get(client, "/v1/jobs", {
        "q": "Niche Role 001", "location": "Berlin", "remote": "hybrid",
        "employment_type": "full_time", "salary_min": "70000.00",
        "salary_currency": "USD", "salary_period": "year",
        "sort": "newest", "limit": "20",
    })
    failures12: list[str] = []
    if sample12["status"] != 200:
        failures12.append(f"expected HTTP 200, got {sample12['status']}")
    else:
        failures12.extend(validate_jobs_page(sample12["body"], ctx, keyword="Niche Role 001"))
        # Pack W12 validator (selective keyword; the legacy combined
        # validator asserts the broad token and does not apply here).
        jobs12 = _jobs(sample12["body"])
        if not jobs12:
            failures12.append("W12 combined probe returned no jobs")
        for job in jobs12:
            if "berlin" not in _location_text(job):
                failures12.append(f"W12 job {job.get('id')} location is not Berlin")
            if job.get("remote_status") != "hybrid":
                failures12.append(f"W12 job {job.get('id')} remote_status is not hybrid")
            if job.get("employment_type") != "full_time":
                failures12.append(f"W12 job {job.get('id')} employment_type is not full_time")
            if not _salary_matches(job):
                failures12.append(f"W12 job {job.get('id')} salary below floor")
            if not all(token in _job_text(job) for token in ("niche", "role", "001")):
                failures12.append(f"W12 job {job.get('id')} misses selective tokens")
    probes["W12"] = {
        "probe_status": "pass" if not failures12 else "fail",
        "latency_verdict": "not measured",
        "diagnostic_latency_ms": round(sample12["ms"], 3),
        "http_status": sample12["status"],
        "failures": failures12,
        "note": "remote=hybrid chosen to match the deterministic combined control; "
        "pack W12 leaves the remote_type value open",
    }

    # W13: cursor chain, duplicate/skip check against the reference order.
    chain_ids: list[str] = []
    chain_failures: list[str] = []
    cursor: str | None = None
    for _page_no in range(5):
        params: dict[str, Any] = {"sort": "newest", "limit": "20"}
        if cursor:
            params["cursor"] = cursor
        sample = await timed_get(client, "/v1/jobs", params)
        if sample["status"] != 200:
            chain_failures.append(f"chain page HTTP {sample['status']}")
            break
        chain_failures.extend(validate_jobs_page(sample["body"], ctx))
        chain_ids.extend(str(job.get("id")) for job in sample["body"].get("jobs", []))
        cursor = sample["body"].get("next_cursor")
        if not cursor:
            break
    if len(chain_ids) != len(set(chain_ids)):
        chain_failures.append("duplicate ids across cursor chain")
    if chain_ids != ctx.eligible_ids[: len(chain_ids)]:
        chain_failures.append("cursor chain does not match reference order (skip/reorder)")
    probes["W13"] = {
        "probe_status": "pass" if not chain_failures else "fail",
        "latency_verdict": "not measured",
        "pages_fetched": 5 if not chain_failures else None,
        "ids_checked": len(chain_ids),
        "failures": chain_failures,
    }

    # W14: rejected-URL pagination (invalid-URL control must never appear).
    sample14 = await timed_get(client, "/v1/jobs", W1_PARAMS)
    failures14: list[str] = []
    if sample14["status"] != 200:
        failures14.append(f"expected HTTP 200, got {sample14['status']}")
    else:
        failures14.extend(validate_jobs_page(sample14["body"], ctx, check_reference_page=True))
        if not WL_REJECTED_URL_PAGINATION.validate(sample14["body"]):
            failures14.append("rejected-URL validator failed")
        invalid_id = manifest["controls"]["invalid_url_job_id"]
        if any(str(job.get("id")) == invalid_id for job in sample14["body"].get("jobs", [])):
            failures14.append("invalid-URL control job leaked into results")
    probes["W14"] = {
        "probe_status": "pass" if not failures14 else "fail",
        "latency_verdict": "not measured",
        "diagnostic_latency_ms": round(sample14["ms"], 3),
        "failures": failures14,
    }

    # W15: multi-source job detail.
    detail_id = manifest["controls"]["multi_source_job_id"]
    sample15 = await timed_get(client, f"/v1/jobs/{detail_id}")
    failures15: list[str] = []
    if sample15["status"] != 200:
        failures15.append(f"expected HTTP 200, got {sample15['status']}")
    else:
        failures15.extend(validate_job_detail(sample15["body"], ctx))
    probes["W15"] = {
        "probe_status": "pass" if not failures15 else "fail",
        "latency_verdict": "not measured",
        "diagnostic_latency_ms": round(sample15["ms"], 3),
        "failures": failures15,
    }

    # W16: source directory + coverage.
    sample16a = await timed_get(client, "/v1/sources", {"platform": "greenhouse", "limit": "2"})
    sample16b = await timed_get(client, "/v1/coverage")
    failures16: list[str] = []
    if sample16a["status"] != 200:
        failures16.append(f"sources HTTP {sample16a['status']}")
    else:
        failures16.extend(validate_sources_page(sample16a["body"], ctx))
        if not WL_SOURCE_DIRECTORY.validate(sample16a["body"]):
            failures16.append("legacy source-directory validator failed")
    if sample16b["status"] != 200:
        failures16.append(f"coverage HTTP {sample16b['status']}")
    else:
        failures16.extend(validate_coverage(sample16b["body"]))
        if not WL_COVERAGE.validate(sample16b["body"]):
            failures16.append("legacy coverage validator failed")
    probes["W16"] = {
        "probe_status": "pass" if not failures16 else "fail",
        "latency_verdict": "not measured",
        "failures": failures16,
    }

    # W17: zero-result search returns an empty page, not an error.
    sample17 = await timed_get(
        client, "/v1/jobs", {"q": "zzzxxxyyynonexistentjobquery", "sort": "newest", "limit": "20"}
    )
    failures17: list[str] = []
    if sample17["status"] != 200:
        failures17.append(f"zero-result search must return HTTP 200, got {sample17['status']}")
    else:
        failures17.extend(validate_zero_page(sample17["body"]))
        if not WL_ZERO_RESULTS.validate(sample17["body"]):
            failures17.append("legacy zero-result validator failed")
    probes["W17"] = {
        "probe_status": "pass" if not failures17 else "fail",
        "latency_verdict": "not measured",
        "diagnostic_latency_ms": round(sample17["ms"], 3),
        "failures": failures17,
    }
    return probes


async def _bucket_state(conn: Any) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        "SELECT key, window_start, count FROM search_rate_limit_bucket ORDER BY key"
    )
    return [
        {"key": row["key"], "window_start": row["window_start"].isoformat(),
         "count": int(row["count"])}
        for row in rows
    ]


async def run_stage0(args: argparse.Namespace, manifest: dict[str, Any]) -> int:
    out_dir = Path(args.out_dir)
    admin_url = os.environ["JOBINDEX_DATABASE_URL"]
    conn = await asyncpg.connect(native_postgres_dsn(admin_url))
    try:
        pg_version = str(await conn.fetchval("SELECT version()"))
        server_version = str(await conn.fetchval("SHOW server_version"))

        # 1. Dataset-identity check before any measuring (abort on mismatch).
        identity = await compute_identity(conn)
        identity_check = check_identity(identity, manifest)
        if identity_check["status"] != "pass":
            results = {
                "stage": 0, "label": args.label, "overall_verdict": "fail",
                "aborted": "dataset identity mismatch before measuring",
                "checks": {"identity": identity_check},
            }
            (out_dir / "results.json").write_text(
                json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            print(json.dumps(results, indent=2))
            return 2

        # 2. Freeze inputs.
        config = {
            "warmup": args.warmup, "measured": args.measured,
            "conc_measured": args.conc_measured, "concurrency": 8,
            "overhead_measured": args.overhead_measured,
            "enforcement_requests": args.enforcement_requests,
            "limiter_limit": LIMITER_LIMIT, "limiter_window_s": LIMITER_WINDOW_S,
            "route": "httpx ASGI transport -> FastAPI app (TestClient route)",
            "search_pool": "NullPool (production default), pre-ping on, retries 0",
        }
        frozen = freeze_inputs(manifest=manifest, pg_version=server_version, config=config)
        (out_dir / "frozen_inputs.json").write_text(
            json.dumps(frozen, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        candidate_sha = frozen["candidate"]["commit_sha"]
        dataset_hash = manifest["identity_hash"]

        def envelope(shard_id: str, workload: str, population: str,
                     bucket_key: str | None = None) -> dict[str, Any]:
            return shard_envelope(
                shard_id=shard_id, workload=workload, population=population,
                candidate_sha=candidate_sha, dataset_identity_hash=dataset_hash,
                pg_version=server_version, bucket_key=bucket_key,
            )

        write_shard(out_dir, {
            **envelope("identity_pre", "dataset-identity", "identity_check"),
            "verdict": "pass",
            "identity": identity,
            "manifest_counts": manifest["counts"],
            "check": identity_check,
        })

        # 3. Reference state + reference equality spot-check.
        approved_ids = await approved_source_ids(conn)
        eligible_ids = await reference_eligible_ids(conn, approved_ids)
        ctx = ValidatorContext(
            eligible_ids=eligible_ids,
            eligible_id_set=frozenset(eligible_ids),
            unpublished_id_set=await unpublished_job_ids(conn, eligible_ids),
            leak_probe_id=manifest["leak_probe"]["job_id"],
        )
        bypass = BypassLimiter()
        async with app_client(create_stage0_app(bypass)) as client:
            ref_sample = await timed_get(client, "/v1/jobs", W1_PARAMS)
            ref_failures = _validate_w1(ref_sample, ctx)
            reference_check = {
                "status": "pass" if not ref_failures else "fail",
                "eligible_reference_count": len(eligible_ids),
                "failures": ref_failures,
                "method": "independent SQL visibility reference, exact first-page equality",
            }
            write_shard(out_dir, {
                **envelope("reference_check", "W1", "correctness_reference"),
                "verdict": reference_check["status"],
                **reference_check,
                "reference_first_page_ids": eligible_ids[:20],
            })

            # 4. Correctness probes W2-W17 (latency not measured).
            probes = await run_correctness_probes(client, ctx, manifest)
            write_shard(out_dir, {
                **envelope("correctness_probes", "W2-W17", "correctness_probes"),
                "verdict": (
                    "pass" if all(p["probe_status"] == "pass" for p in probes.values())
                    else "fail"
                ),
                "probes": probes,
                "note": "single-shot correctness probes; probe latencies are "
                "diagnostic only and carry no latency verdict",
            })

            # 5. W1 conc1 -> search_latency population.
            search_cell = await run_sequential_cell(
                client, ctx, warmup=args.warmup, measured=args.measured
            )
        search_verdict = search_latency_verdict(
            search_cell["summary"], len(search_cell["validation_failures"])
        )
        if search_cell["warmup_validation_failures"]:
            search_verdict = "fail"
        write_shard(out_dir, {
            **envelope("W1__search_latency", "W1", "search_latency",
                       bucket_key=sorted(bypass.keys_seen)[0] if bypass.keys_seen else None),
            "verdict": search_verdict,
            "concurrency": 1,
            "limiter": "bypassed by test configuration (BypassLimiter)",
            "criteria": "Stage 0: zero errors/timeouts/validator failures and "
            "reference-page equality on every response; 300 ms gate is "
            "Stage 1/2 acceptance, reported informationally",
            **search_cell,
        })

        # 6. W1 conc8 -> connection_throughput population.
        bypass8 = BypassLimiter()
        async with app_client(create_stage0_app(bypass8)) as client8:
            conc_cell = await run_concurrent_cell(
                client8, ctx, conn, concurrency=8, measured=args.conc_measured
            )
        conc_verdict = search_latency_verdict(
            conc_cell["summary"], len(conc_cell["validation_failures"])
        )
        if conc_cell["max_in_flight"] < 8:
            conc_verdict = "fail"
        write_shard(out_dir, {
            **envelope("W1__connection_throughput", "W1", "connection_throughput",
                       bucket_key=sorted(bypass8.keys_seen)[0] if bypass8.keys_seen else None),
            "verdict": conc_verdict,
            "limiter": "bypassed by test configuration (BypassLimiter)",
            "criteria": "Stage 0: conc8 completes with max_in_flight=8, zero "
            "errors/validator failures; throughput and peak backends recorded",
            **conc_cell,
        })

        # 7. Limiter overhead: equivalent successful W1 arms, one bucket key each.
        bypass_off = BypassLimiter()
        async with app_client(create_stage0_app(bypass_off)) as client_off:
            off_cell = await run_sequential_cell(
                client_off, ctx, warmup=args.warmup, measured=args.overhead_measured
            )
        await conn.execute("DELETE FROM search_rate_limit_bucket")
        limiter_on = PostgresRateLimiter(admin_url, limit=100_000, window_seconds=60)
        try:
            async with app_client(create_stage0_app(limiter_on)) as client_on:
                on_cell = await run_sequential_cell(
                    client_on, ctx, warmup=args.warmup, measured=args.overhead_measured
                )
        finally:
            await limiter_on.dispose()
        on_buckets = await _bucket_state(conn)
        on_keys = [row["key"] for row in on_buckets]
        off_keys = sorted(bypass_off.keys_seen)
        oh_verdict = overhead_verdict(off_cell["summary"], on_cell["summary"])
        if len(on_keys) != 1 or len(off_keys) != 1:
            oh_verdict = "fail"
        if off_cell["validation_failures"] or on_cell["validation_failures"]:
            oh_verdict = "fail"
        off_p95 = off_cell["summary"]["p95_ms"]
        on_p95 = on_cell["summary"]["p95_ms"]
        write_shard(out_dir, {
            **envelope("W1__limiter_overhead", "W1", "limiter_overhead",
                       bucket_key=on_keys[0] if on_keys else None),
            "verdict": oh_verdict,
            "criteria": "equivalent successful requests (same W1 params/count, "
            "all HTTP 200), one bucket key per arm; delta reported, no "
            "Stage 0 delta threshold (U-13 evidence at Stage 1/2)",
            "arm_off": {"limiter": "bypassed", "bucket_keys": off_keys, **off_cell},
            "arm_on": {
                "limiter": "PostgresRateLimiter limit=100000 window=60s "
                "(disposable superuser role; hosted search_limiter role not measured)",
                "bucket_rows": on_buckets, **on_cell,
            },
            "delta_p95_ms": (
                (on_p95 - off_p95)
                if off_p95 is not None and on_p95 is not None
                else None
            ),
            "delta_p50_ms": (
                on_cell["summary"]["p50_ms"] - off_cell["summary"]["p50_ms"]
            ),
        })

        # 8. Fixed-key enforcement: 60 admitted, then 429s, one window.
        # The rehearsal window is 120 s (production: 60 s): on this
        # contended VM a sequential 70-request cell takes ~90 s, so a
        # 60 s window rolls mid-cell and the count resets (observed on
        # PG17: 70x200, zero 429s). Counting semantics are identical;
        # requests run at conc8 and admission order is proven by the
        # limiter's own X-RateLimit-Remaining counts.
        now_epoch = time.time()
        remaining = LIMITER_WINDOW_S - (now_epoch % LIMITER_WINDOW_S)
        waited_s = 0.0
        if remaining < 75:
            waited_s = remaining + 0.3
            await asyncio.sleep(waited_s)
        window_start_epoch = int(time.time() // LIMITER_WINDOW_S) * LIMITER_WINDOW_S
        await conn.execute("DELETE FROM search_rate_limit_bucket")
        limiter = PostgresRateLimiter(
            admin_url, limit=LIMITER_LIMIT, window_seconds=LIMITER_WINDOW_S
        )
        enforcement_semaphore = asyncio.Semaphore(8)

        async def enforcement_one(client_lim: httpx.AsyncClient) -> dict[str, Any]:
            async with enforcement_semaphore:
                return await timed_get(client_lim, "/v1/jobs", W1_PARAMS)

        cell_started = time.perf_counter()
        try:
            async with app_client(create_stage0_app(limiter)) as client_lim:
                enforcement_samples = list(await asyncio.gather(
                    *(enforcement_one(client_lim)
                      for _ in range(args.enforcement_requests))
                ))
        finally:
            await limiter.dispose()
        cell_elapsed_s = time.perf_counter() - cell_started
        buckets = await _bucket_state(conn)
        bucket_keys = [row["key"] for row in buckets]
        statuses = [s["status"] for s in enforcement_samples]
        admitted = [s for s in enforcement_samples if s["status"] == 200]
        rejected = [s for s in enforcement_samples if s["status"] == 429]

        def _header(sample: dict[str, Any], name: str) -> str | None:
            for key, value in sample["headers"].items():
                if key.lower() == name:
                    return str(value)
            return None

        admitted_remaining = [
            int(value) for sample in admitted
            if (value := _header(sample, "x-ratelimit-remaining")) is not None
        ]
        reset_values = [
            value for sample in enforcement_samples
            if (value := _header(sample, "x-ratelimit-reset")) is not None
        ]
        admitted_failures: list[str] = []
        for sample in admitted:
            admitted_failures.extend(_validate_w1(sample, ctx))
        retry_after_present = bool(rejected) and all(
            "retry-after" in {k.lower() for k in s["headers"]} for s in rejected
        )
        enf_verdict = enforcement_verdict(
            statuses, limit=LIMITER_LIMIT,
            retry_after_present=retry_after_present, bucket_keys=bucket_keys,
            admitted_remaining=admitted_remaining, reset_values=reset_values,
        )
        if admitted_failures:
            enf_verdict = "fail"
        rejection_summary = summarize_samples(
            [s["ms"] for s in rejected], [s["status"] for s in rejected],
            [s["error"] for s in rejected],
        )
        rejection_verdict = (
            "pass" if rejected and enf_verdict == "pass" else (
                "fail" if statuses else "not measured"
            )
        )
        write_shard(out_dir, {
            **envelope("limiter__enforcement", "W1+limiter", "limiter_enforcement",
                       bucket_key=bucket_keys[0] if bucket_keys else None),
            "verdict": enf_verdict,
            "criteria": "exactly 60 admissions then 429s on one fixed bucket "
            "key inside one controlled window; admission order proven by "
            "X-RateLimit-Remaining 0..59 each once; one shared reset value; "
            "Retry-After on every 429; admitted pages pass all validators",
            "limit": LIMITER_LIMIT, "window_seconds": LIMITER_WINDOW_S,
            "window_note": "rehearsal window 120 s (production 60 s): the "
            "70-request cell exceeds 60 s on this contended VM, so a 60 s "
            "window rolls mid-cell (observed PG17). Counting semantics "
            "identical; 60 s rollover timing remains G7-measured hosted.",
            "concurrency": 8,
            "cell_elapsed_s": round(cell_elapsed_s, 3),
            "window_start_epoch": window_start_epoch,
            "window_wait_s": round(waited_s, 3),
            "admitted_remaining_sorted": sorted(admitted_remaining),
            "reset_values": sorted(set(reset_values)),
            "requests": len(statuses),
            "statuses": statuses,
            "admitted_count": len(admitted),
            "rejected_count": len(rejected),
            "retry_after_present_on_all_429": retry_after_present,
            "bucket_rows": buckets,
            "admitted_validation_failures": admitted_failures,
            "admitted_summary_diagnostic": summarize_samples(
                [s["ms"] for s in admitted], [s["status"] for s in admitted],
                [s["error"] for s in admitted],
            ),
            "note": "admitted latencies here are diagnostic; the "
            "search_latency population is the separate bypassed W1 cell",
        })
        write_shard(out_dir, {
            **envelope("limiter__rejection_latency", "W1+limiter", "rejection_latency",
                       bucket_key=bucket_keys[0] if bucket_keys else None),
            "verdict": rejection_verdict,
            "criteria": "429 samples only; never merged into search_latency",
            "summary": rejection_summary,
            "samples_ms": [round(s["ms"], 3) for s in rejected],
            "statuses": [s["status"] for s in rejected],
        })

        # 9. W4-COLD record-only + W2-W17 not-measured stubs.
        write_shard(out_dir, {
            **envelope("W4-COLD__record", "W4-COLD", "cold_record"),
            **W4_COLD_RECORD,
        })
        workloads: dict[str, Any] = {
            "W1": {
                "verdict": search_verdict,
                "population": "search_latency",
                "p95_ms": search_cell["summary"]["p95_ms"],
                "p95_below_300ms_informational": search_cell["summary"]["p95_below_300ms"],
                "acceptance": "not measured (Stage 0 rehearsal)",
            },
            "W4-COLD": dict(W4_COLD_RECORD),
        }
        for number in range(2, 18):
            name = f"W{number}"
            probe = probes[name]
            write_shard(out_dir, {
                **envelope(f"{name}__not_measured", name, "latency_not_measured"),
                "verdict": "not measured",
                "reason": "Stage 0 implements W1 + limiter cells; W2-W17 latency "
                "cells run at Stage 1/2 on the final RC (BENCHMARK_PACK §4)",
                "correctness_probe": probe,
            })
            workloads[name] = {
                "verdict": "not measured",
                "correctness_probe_status": probe["probe_status"],
            }

        # 10. Deliberate-failure shards.
        tampered = json.loads(json.dumps(manifest))
        tampered["identity_hash"] = "0" * 64
        wrong_hash_check = check_identity(identity, tampered)
        write_shard(out_dir, {
            **envelope("failure__wrong_hash", "dataset-identity", "failure_injection"),
            "verdict": "pass" if wrong_hash_check["status"] == "fail" else "fail",
            "injection": "manifest identity_hash replaced with zeros",
            "expected": "identity check fails; run would abort before measuring",
            "observed_check": wrong_hash_check,
            "injection_detected": wrong_hash_check["status"] == "fail",
        })

        probe_row = await conn.fetchrow(
            "SELECT id::text AS id, title FROM job WHERE id = $1::uuid",
            manifest["leak_probe"]["job_id"],
        )
        bypass_leak = BypassLimiter()
        async with app_client(create_stage0_app(bypass_leak)) as client_leak:
            leak_search = await timed_get(
                client_leak, "/v1/jobs", {"q": "leakprobe", "sort": "newest", "limit": "20"}
            )
            w1_page = await timed_get(client_leak, "/v1/jobs", W1_PARAMS)
        exclusion_failures: list[str] = []
        if probe_row is None:
            exclusion_failures.append("leak-probe job missing from database")
        if leak_search["status"] != 200:
            exclusion_failures.append(f"leakprobe search HTTP {leak_search['status']}")
        elif any(
            str(job.get("id")) == ctx.leak_probe_id
            for job in leak_search["body"].get("jobs", [])
        ):
            exclusion_failures.append("leak-probe job returned by keyword search")
        exclusion_failures.extend(_validate_w1(w1_page, ctx))
        synthetic_page = json.loads(json.dumps(w1_page["body"]))
        if synthetic_page.get("jobs"):
            synthetic_page["jobs"][0] = {
                **synthetic_page["jobs"][0],
                "id": ctx.leak_probe_id,
                "title": manifest["leak_probe"]["title"],
                "company_normalized": manifest["leak_probe"]["company_normalized"],
                "source_attribution": [{
                    "source": "Leak", "source_key": manifest["leak_probe"]["source_key"],
                    "platform_key": "greenhouse", "platform_display_name": "Leak",
                    "employer_display_name": None, "is_active": True,
                    "apply_url": "https://boards.greenhouse.example/leak/jobs/x",
                    "apply_urls": [], "first_seen_at": None, "last_seen_at": None,
                }],
            }
        catch_failures = validate_jobs_page(synthetic_page, ctx)
        leak_detected = not exclusion_failures and bool(catch_failures)
        write_shard(out_dir, {
            **envelope("failure__validator_leak", "publication-enforcement",
                       "failure_injection"),
            "verdict": "pass" if leak_detected else "fail",
            "injection": "unpublished leak-probe job seeded (restricted source, "
            "near-newest); synthetic leaked page fed to the validator",
            "expected": "probe excluded from live responses AND validator "
            "rejects the synthetic leaked page",
            "probe_in_database": probe_row is not None,
            "leakprobe_search_status": leak_search["status"],
            "leakprobe_search_jobs": len(leak_search["body"].get("jobs", [])),
            "exclusion_failures": exclusion_failures,
            "synthetic_leak_validator_failures": catch_failures,
            "injection_detected": leak_detected,
        })

        victim_id = eligible_ids[0]
        original_title = await conn.fetchval(
            "SELECT title FROM job WHERE id = $1::uuid", victim_id
        )
        mutation_detected = False
        mutation_check: dict[str, Any] = {}
        restored_check: dict[str, Any] = {}
        try:
            await conn.execute(
                "UPDATE job SET title = title || ' STAGE0-MUTATED' WHERE id = $1::uuid",
                victim_id,
            )
            mutated_identity = await compute_identity(conn)
            mutation_check = check_frozen_inputs(
                frozen, identity=mutated_identity, pg_version=server_version
            )
            mutation_detected = mutation_check["status"] == "fail"
        finally:
            await conn.execute(
                "UPDATE job SET title = $2 WHERE id = $1::uuid", victim_id, original_title
            )
        restored_identity = await compute_identity(conn)
        restored_check = check_frozen_inputs(
            frozen, identity=restored_identity, pg_version=server_version
        )
        mutation_ok = mutation_detected and restored_check["status"] == "pass"
        write_shard(out_dir, {
            **envelope("failure__frozen_mutation", "frozen-inputs", "failure_injection"),
            "verdict": "pass" if mutation_ok else "fail",
            "injection": "UPDATE one job title after inputs were frozen",
            "expected": "frozen-input re-check fails on mutated state and "
            "passes again after exact revert",
            "mutated_check": mutation_check,
            "restored_check": restored_check,
            "injection_detected": mutation_ok,
        })

        # 11. Frozen re-check + verdict assembly.
        final_identity = await compute_identity(conn)
        frozen_check = check_frozen_inputs(
            frozen, identity=final_identity, pg_version=server_version
        )
        final_identity_check = check_identity(final_identity, manifest)
        if final_identity_check["status"] != "pass":
            frozen_check = {
                "status": "fail",
                "diffs": frozen_check["diffs"] + final_identity_check["diffs"],
            }
        write_shard(out_dir, {
            **envelope("frozen_recheck", "frozen-inputs", "identity_check"),
            "verdict": frozen_check["status"],
            "check": frozen_check,
            "final_identity_check": final_identity_check,
        })

        populations = {
            "search_latency": {
                "verdict": search_verdict,
                "workload": "W1", "concurrency": 1,
                "summary": search_cell["summary"],
                "validations_run": search_cell["validations_run"],
                "validation_failure_count": len(search_cell["validation_failures"]),
            },
            "limiter_enforcement": {
                "verdict": enf_verdict,
                "limit": LIMITER_LIMIT, "window_seconds": LIMITER_WINDOW_S,
                "admitted_count": len(admitted), "rejected_count": len(rejected),
                "bucket_keys": bucket_keys,
                "retry_after_present_on_all_429": retry_after_present,
            },
            "limiter_overhead": {
                "verdict": oh_verdict,
                "off": off_cell["summary"], "on": on_cell["summary"],
                "delta_p95_ms": (
                    on_p95 - off_p95 if off_p95 is not None and on_p95 is not None else None
                ),
                "bucket_keys_off": off_keys, "bucket_keys_on": on_keys,
            },
            "connection_throughput": {
                "verdict": conc_verdict,
                "workload": "W1", "concurrency": 8,
                "summary": conc_cell["summary"],
                "throughput_rps": conc_cell["throughput_rps"],
                "max_in_flight": conc_cell["max_in_flight"],
                "peak_search_backends": conc_cell["peak_search_backends"],
                "peak_total_backends": conc_cell["peak_total_backends"],
            },
            "rejection_latency": {
                "verdict": rejection_verdict,
                "summary": rejection_summary,
                "note": "429 samples only; excluded from search_latency by construction",
            },
        }
        checks = {
            "identity": identity_check,
            "reference": reference_check,
            "frozen_inputs": frozen_check,
            "correctness_probes": {
                "status": (
                    "pass" if all(p["probe_status"] == "pass" for p in probes.values())
                    else "fail"
                ),
                "probes": {name: p["probe_status"] for name, p in probes.items()},
            },
            "failure_injections": {
                "wrong_hash": {"injection_detected": wrong_hash_check["status"] == "fail"},
                "validator_leak": {"injection_detected": leak_detected},
                "frozen_mutation": {"injection_detected": mutation_ok},
            },
        }
        if checks["correctness_probes"]["status"] != "pass":
            populations["search_latency"]["verdict"] = "fail"
        results = assemble_results(
            label=args.label,
            candidate=frozen["candidate"],
            pg_version=pg_version,
            dataset={
                "seed": manifest["seed"],
                "target_jobs": manifest["target_jobs"],
                "counts": manifest["counts"],
                "identity_hash": manifest["identity_hash"],
                "generator_identity": manifest["generator_identity"],
            },
            populations=populations,
            workloads=workloads,
            checks=checks,
        )
        (out_dir / "results.json").write_text(
            json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(json.dumps({
            "label": args.label,
            "overall_verdict": results["overall_verdict"],
            "populations": {
                name: pop["verdict"] for name, pop in populations.items()
            },
            "search_p95_ms": search_cell["summary"]["p95_ms"],
            "conc8_p95_ms": conc_cell["summary"]["p95_ms"],
            "overhead_delta_p95_ms": populations["limiter_overhead"]["delta_p95_ms"],
            "enforcement_statuses": [*statuses[:5], "...", *statuses[-5:]],
            "checks": {
                "identity": identity_check["status"],
                "reference": reference_check["status"],
                "frozen": frozen_check["status"],
                "probes": checks["correctness_probes"]["status"],
                "injections": checks["failure_injections"],
            },
        }, indent=2))
        return 0 if results["overall_verdict"] in ("pass", "partial") else 1
    finally:
        await conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 0 benchmark harness rehearsal")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--label", required=True, help="e.g. pg16 or pg17")
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--measured", type=int, default=30)
    parser.add_argument("--conc-measured", type=int, default=40)
    parser.add_argument("--overhead-measured", type=int, default=30)
    parser.add_argument("--enforcement-requests", type=int, default=70)
    args = parser.parse_args()
    for name in ("JOBINDEX_DATABASE_URL", "JOBINDEX_SEARCH_DATABASE_URL",
                 "JOBINDEX_SEARCH_CURSOR_SECRET"):
        if not os.environ.get(name):
            print(f"ABORT: {name} is required.", file=sys.stderr)
            return 2
    os.environ.setdefault("JOBINDEX_SEARCH_LIMITER_MODE", "local")
    import logging

    logging.getLogger("httpx").setLevel(logging.WARNING)
    Path(args.out_dir).mkdir(parents=True, exist_ok=True)
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    return asyncio.run(run_stage0(args, manifest))


if __name__ == "__main__":
    sys.exit(main())
