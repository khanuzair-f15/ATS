"""Correctness validators for Stage 0 (BENCHMARK_PACK §5.2).

HTTP 200 is not correctness. Every measured response runs collect-all
validators: result-set sanity, publication enforcement (no unpublished
or leak-probe row in any response), attribution/URL integrity, newest
ordering, and — for the W1 first page — exact equality against an
independent SQL reference implementing the visibility predicate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from scripts.benchmark.config import APPROVED_BENCHMARK_SOURCES, BENCHMARK_SOURCE_KEYS
from scripts.benchmark.generate_dataset import BENCHMARK_APPLY_URL_PREFIXES
from scripts.benchmark.run_benchmark import _job_text, _jobs

SAFE_APPLY_PREFIXES = BENCHMARK_APPLY_URL_PREFIXES
LEAK_PROBE_MARKER = "leakprobe"


@dataclass
class ValidatorContext:
    """Reference state validators check responses against."""

    eligible_ids: list[str] = field(default_factory=list)  # newest order
    eligible_id_set: frozenset[str] = frozenset()
    unpublished_id_set: frozenset[str] = frozenset()
    leak_probe_id: str = ""
    approved_source_keys: frozenset[str] = BENCHMARK_SOURCE_KEYS


def _parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _sort_key(job: dict[str, Any]) -> tuple[datetime, str] | None:
    sort_at = _parse_dt(job.get("posted_at")) or _parse_dt(job.get("first_seen_at"))
    if sort_at is None:
        return None
    return (sort_at, str(job.get("id") or ""))


def validate_jobs_page(
    page: dict[str, Any],
    ctx: ValidatorContext,
    *,
    expect_nonempty: bool = True,
    keyword: str | None = None,
    check_newest_order: bool = True,
    check_reference_page: bool = False,
) -> list[str]:
    """Collect-all validation of one /v1/jobs page. Empty list means pass."""
    failures: list[str] = []
    jobs = _jobs(page)
    if page.get("total_returned") != len(jobs):
        failures.append(
            f"total_returned={page.get('total_returned')} != len(jobs)={len(jobs)}"
        )
    if expect_nonempty and not jobs:
        failures.append("expected a non-empty page, got zero jobs")
    ids = [str(job.get("id") or "") for job in jobs]
    if len(ids) != len(set(ids)):
        failures.append("duplicate job ids within page")
    for job in jobs:
        job_id = str(job.get("id") or "")
        if ctx.eligible_id_set and job_id not in ctx.eligible_id_set:
            failures.append(f"job {job_id} is not in the eligible reference set (leak)")
        if job_id in ctx.unpublished_id_set:
            failures.append(f"unpublished job {job_id} leaked into results")
        if ctx.leak_probe_id and job_id == ctx.leak_probe_id:
            failures.append("leak-probe job leaked into results")
        text = _job_text(job)
        if LEAK_PROBE_MARKER in text:
            failures.append(f"leak-probe token present in job {job_id}")
        if job.get("status") != "open":
            failures.append(f"job {job_id} status is not open")
        apply_url = job.get("apply_url")
        if not isinstance(apply_url, str) or not apply_url.startswith(SAFE_APPLY_PREFIXES):
            failures.append(f"job {job_id} apply_url missing or outside approved prefixes")
        attributions = job.get("source_attribution")
        if not isinstance(attributions, list) or not attributions:
            failures.append(f"job {job_id} has no source attribution")
        else:
            for attr in attributions:
                if not isinstance(attr, dict):
                    failures.append(f"job {job_id} attribution is not an object")
                    continue
                if attr.get("source_key") not in ctx.approved_source_keys:
                    failures.append(
                        f"job {job_id} attribution source {attr.get('source_key')} "
                        "is not publication-approved (leak)"
                    )
            if not any(
                isinstance(attr, dict) and attr.get("is_active") and attr.get("apply_url")
                for attr in attributions
            ):
                failures.append(f"job {job_id} has no active attribution with apply_url")
        if keyword:
            for token in keyword.lower().split():
                if token not in text:
                    failures.append(f"job {job_id} does not match keyword token {token!r}")
    if check_newest_order and len(jobs) > 1:
        keys = [_sort_key(job) for job in jobs]
        if any(key is None for key in keys):
            failures.append("newest ordering cannot be verified (missing sort timestamp)")
        else:
            ordered = [key for key in keys if key is not None]
            if ordered != sorted(ordered, reverse=True):
                failures.append("jobs are not in newest (sort_at desc, id desc) order")
    if check_reference_page:
        expected = ctx.eligible_ids[: len(jobs)]
        if ids != expected:
            failures.append(
                "page ids do not equal the independent SQL reference first page"
            )
    return failures


def validate_zero_page(page: dict[str, Any]) -> list[str]:
    """W17: a zero-result search must return an empty page, not an error."""
    failures: list[str] = []
    if page.get("jobs") != []:
        failures.append("zero-result page must contain an empty jobs array")
    if page.get("total_returned") != 0:
        failures.append("zero-result page total_returned must be 0")
    return failures


def validate_job_detail(detail: dict[str, Any], ctx: ValidatorContext) -> list[str]:
    """Multi-source detail: eligible id, >=2 occurrences, >=2 approved sources."""
    failures: list[str] = []
    job_id = str(detail.get("id") or "")
    if ctx.eligible_id_set and job_id not in ctx.eligible_id_set:
        failures.append(f"detail job {job_id} is not in the eligible reference set (leak)")
    if ctx.leak_probe_id and job_id == ctx.leak_probe_id:
        failures.append("leak-probe job returned by detail route")
    occurrences = detail.get("occurrences")
    if not isinstance(occurrences, list) or len(occurrences) < 2:
        failures.append("detail must carry at least two occurrences")
        occurrences = occurrences if isinstance(occurrences, list) else []
    source_keys = {
        occ.get("source_key") for occ in occurrences if isinstance(occ, dict)
    }
    if len(source_keys) < 2:
        failures.append("detail occurrences must span at least two sources")
    for occ in occurrences:
        if not isinstance(occ, dict):
            failures.append("detail occurrence is not an object")
            continue
        if occ.get("source_key") not in ctx.approved_source_keys:
            failures.append(
                f"detail occurrence source {occ.get('source_key')} is not approved (leak)"
            )
        if occ.get("is_active") and not occ.get("apply_url"):
            failures.append("active detail occurrence missing apply_url")
    return failures


def validate_sources_page(page: dict[str, Any], ctx: ValidatorContext) -> list[str]:
    failures: list[str] = []
    sources = page.get("sources")
    if not isinstance(sources, list) or not sources:
        return ["sources page must be non-empty"]
    for source in sources:
        if not isinstance(source, dict):
            failures.append("source entry is not an object")
            continue
        if source.get("key") not in ctx.approved_source_keys:
            failures.append(f"source {source.get('key')} is not publication-approved (leak)")
        if source.get("publication_status") != "approved":
            failures.append(f"source {source.get('key')} publication_status is not approved")
    return failures


def validate_coverage(cov: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    if cov.get("allowlist_state") != "deny_by_default":
        failures.append("coverage allowlist_state must be deny_by_default")
    for key in ("platforms_covered", "required_total_platforms"):
        value = cov.get(key)
        if not isinstance(value, int) or value <= 0:
            failures.append(f"coverage {key} must be a positive integer")
    return failures


async def reference_eligible_ids(conn: Any, approved_ids: list[Any]) -> list[str]:
    """Independent SQL reference: publicly eligible ids in newest order.

    Replicates the visibility predicate (open + canonical + approved
    origin + eligible live occurrence on an approved source, own or via
    a non-canonical cluster member) with URL-policy prefix and board-URL
    checks, ordered by sort_at desc, id desc.
    """
    prefixes = [prefix + "%" for prefix in BENCHMARK_APPLY_URL_PREFIXES]
    rows = await conn.fetch(
        """
        SELECT j.id::text AS id FROM job j
        WHERE j.status = 'open' AND j.is_canonical = true
          AND j.origin_source_id = ANY($1::uuid[])
          AND (
            EXISTS (
              SELECT 1 FROM job_occurrence o
              JOIN source s ON s.id = o.source_id
              WHERE o.job_id = j.id AND o.is_live = true
                AND o.source_id = ANY($1::uuid[])
                AND o.apply_urls[1] LIKE ANY($2::text[])
                AND o.source_url LIKE (s.entry_url || '%')
            )
            OR EXISTS (
              SELECT 1 FROM job m
              JOIN job_occurrence o ON o.job_id = m.id
              JOIN source s ON s.id = o.source_id
              WHERE m.cluster_id = j.cluster_id AND m.is_canonical = false
                AND o.is_live = true
                AND o.source_id = ANY($1::uuid[])
                AND o.apply_urls[1] LIKE ANY($2::text[])
                AND o.source_url LIKE (s.entry_url || '%')
            )
          )
        ORDER BY j.sort_at DESC, j.id DESC
        """,
        approved_ids,
        prefixes,
    )
    return [str(row["id"]) for row in rows]


async def unpublished_job_ids(conn: Any, eligible_ids: list[str]) -> frozenset[str]:
    """Every job id outside the eligible reference set (leak watchlist)."""
    rows = await conn.fetch("SELECT id::text AS id FROM job")
    eligible = set(eligible_ids)
    return frozenset(str(row["id"]) for row in rows if str(row["id"]) not in eligible)


APPROVED_SOURCE_COUNT = len(APPROVED_BENCHMARK_SOURCES)
