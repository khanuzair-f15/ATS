"""Explicit Greenhouse ingestion. No dispatcher imports this module."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, literal_column, or_, select, text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
)

from jobindex.connectors.base import ListingPage, closure_eligible
from jobindex.connectors.context import (
    DETAIL_REQUEST_ALLOWANCE_S,
    DeadlineExceeded,
    DetailCounters,
    classify_error,
    derive_detail_budget,
    parse_retry_after,
    persistence_reserve_s,
)
from jobindex.connectors.greenhouse import (
    API,
    PLATFORM,
    GreenhouseConnector,
    GreenhousePosting,
    InvalidListing,
    discover_board,
)
from jobindex.db.enums import (
    ClosureEvidence,
    ErrorClass,
    FetchOutcome,
    JobStatus,
    SourceHealth,
    TenantStatus,
)
from jobindex.db.models import ChangeEvent, FetchRun, Job, JobCluster, JobOccurrence, Source
from jobindex.db.retention import (
    AdmissionContext,
    AdmissionFencedError,
    AdmissionPlan,
    apply_tombstone_repost,
    expire_deferred_for_complete_listing,
    lock_rejoin_clusters,
    lookup_tombstones,
    record_deferred_posting,
    reserve_admission,
    true_up_reservation,
    validate_persist_claim,
)
from jobindex.normalize import NormalizedPosting, normalize_posting
from jobindex.skills.worker import (
    extract_occurrences,
    is_singleton_self_canonical,
    load_runtime,
    recompute_jobs,
)


def _published(post: GreenhousePosting) -> datetime | None:
    if post.posted_at_raw is None:
        return None
    instant = datetime.fromisoformat(post.posted_at_raw)
    if instant.utcoffset() is None:
        raise ValueError("Publication time lacks an offset")
    return instant.astimezone(UTC)


def _json(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    encoded.encode("utf-8")
    if re.search(r"(?<!\\)(?:\\\\)*\\u0000", encoded):
        raise ValueError("NUL in posting")
    return encoded


def _validate(page: ListingPage, source: Source) -> tuple[dict[str, GreenhousePosting], int]:
    return validate_greenhouse_posts(page, source.id, source.tenant_key)


def validate_greenhouse_posts(
    page: ListingPage, source_id: UUID, tenant_key: str
) -> tuple[dict[str, GreenhousePosting], int]:
    posts: dict[str, GreenhousePosting] = {}
    rejected = 0
    for item in page.postings:
        if not isinstance(item, GreenhousePosting):
            rejected += 1
            continue
        raw_id = item.raw.get("id")
        if (
            item.platform_key != PLATFORM
            or item.source_id != str(source_id)
            or item.tenant_key != tenant_key
            or type(raw_id) is not int
            or raw_id <= 0
            or str(raw_id) != item.external_id
            or not item.title.strip()
            or item.source_url
            != f"https://job-boards.greenhouse.io/{tenant_key}/jobs/{raw_id}"
        ):
            rejected += 1
            continue
        try:
            _published(item)
            _json(
                [
                    item.raw,
                    item.listing_raw,
                    item.title,
                    item.description_html,
                    item.company_name,
                    item.apply_urls,
                    item.location_raw,
                ]
            )
        except (TypeError, ValueError, OverflowError):
            rejected += 1
            continue
        if posts.setdefault(item.external_id, item) != item:
            rejected += 1
    return posts, rejected


def _audit_value(value: str | None) -> str | None:
    # The idempotency index includes new_value; large descriptions exceed btree entry limits.
    if value is not None and len(value.encode()) > 512:
        return "sha256:" + hashlib.sha256(value.encode()).hexdigest()
    return value


def _normalized(post: GreenhousePosting, company: str) -> NormalizedPosting:
    """Canonical fields for one posting (WS2 D5/G3 normalization backfill).

    Salary/remote/employment come from the connector's metadata-derived
    raw fields plus the payload scan inside `normalize_posting`; location
    components come from `location.name`, falling back to the first office
    name when Greenhouse omits it. The verbatim `location_raw` persisted
    on the job stays `post.location_raw` either way.
    """
    candidate = post
    if post.location_raw is None and post.offices:
        candidate = replace(post, location_raw=post.offices[0])
    return normalize_posting(candidate, company_fallback=company)


def _normalized_fields(normalized: NormalizedPosting) -> dict[str, object]:
    """Job columns fed by normalization, in audit order."""
    return {
        "company_normalized": normalized.company_normalized,
        "city_raw": normalized.city_raw,
        "region_raw": normalized.region_raw,
        "country_code": normalized.country_code,
        "remote_status": normalized.remote_status,
        "employment_type": normalized.employment_type,
        "salary_min": normalized.salary_min,
        "salary_max": normalized.salary_max,
        "salary_currency": normalized.salary_currency,
        "salary_period": normalized.salary_period,
        "salary_is_estimated": normalized.salary_is_estimated,
    }


def _audit_text(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def _event(
    session: AsyncSession,
    run: FetchRun,
    job: Job,
    occurrence: JobOccurrence,
    field: str,
    before: str | None,
    after: str | None,
) -> None:
    session.add(
        ChangeEvent(
            job_id=job.id,
            occurrence_id=occurrence.id,
            fetch_run_id=run.id,
            field=field,
            old_value=_audit_value(before),
            new_value=_audit_value(after),
        )
    )


async def persist_greenhouse_posts(
    session: AsyncSession,
    source: Source,
    run: FetchRun,
    posts: dict[str, GreenhousePosting],
    now: datetime,
    *,
    admission_plan: AdmissionPlan | None = None,
) -> None:
    """Persist one complete Greenhouse listing (complete-listing only).

    With ``admission_plan`` (Track E Phase 3 S-1/S-4), new postings the
    plan denies are recorded as quota_deferred tombstones instead of
    creating jobs; existing jobs are never gated and identity mismatches
    keep the pre-admission raise semantics (never deferred). Processing
    order under a plan: existing/mismatch first, then admitted deferred
    re-presentations oldest-first, then brand-new admitted in listing
    order, then denied postings sorted by external_id (deferred
    tombstone writes stay ordered at lock position 7). The reservation
    is trued up last (position 8); a fenced-out true-up raises so the
    caller aborts the persist transaction. Deferred vanish-expiry runs
    on every complete listing, plan or not. Callers that reserved a
    plan must call ``finalize_admission`` after their transaction
    commits or rolls back.
    """
    # Persist-time claim validation (E-R05): share-lock the queue row
    # at the merged-order position before job locks; a stale worker
    # aborts and the caller finalizes committed=False.
    if admission_plan is not None and not await validate_persist_claim(
        session, task_id=admission_plan.task_id, claim_token=admission_plan.claim_token
    ):
        raise AdmissionFencedError(
            "persist claim fenced out (claim stolen or task not running)",
            admission_plan,
        )
    # B29: dedup company advisory before job locks (lock order:
    # advisory -> job rows -> cluster rows).
    from jobindex.db.ingestion import _lock_dedup_companies

    await _lock_dedup_companies(
        session,
        {
            _normalized(
                post, post.company_name or source.display_name or source.tenant_key
            ).company_normalized
            for post in posts.values()
        },
    )
    jobs = {
        j.origin_external_id: j
        for j in await session.scalars(
            select(Job)
            .where(Job.origin_source_id == source.id)
            .order_by(Job.origin_external_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    # Tombstone lookup for unknown identities (retention §7.4): jobs are
    # locked (position 3); rejoin clusters lock next (position 4),
    # before occurrence locks (position 5).
    tombstone_hits = await lookup_tombstones(
        session,
        source_id=source.id,
        external_ids=[key for key in posts if key not in jobs],
    )
    rejoin_canonicals = await lock_rejoin_clusters(session, tombstone_hits)
    occurrences = {
        o.external_id: o
        for o in await session.scalars(
            select(JobOccurrence)
            .where(JobOccurrence.source_id == source.id)
            .order_by(JobOccurrence.external_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    events: list[tuple[Job, JobOccurrence, str, str | None, str | None]] = []
    fresh_count = 0
    deferred_count = 0
    overflow_count = 0
    ordered_keys = list(posts)
    if admission_plan is not None:
        existing_keys: list[str] = []
        deferred_admitted_keys: list[str] = []
        brand_new_keys: list[str] = []
        denied_keys: list[str] = []
        for key in posts:
            job, occurrence = jobs.get(key), occurrences.get(key)
            mismatch = (job is None) != (occurrence is None) or (
                job is not None and occurrence is not None and occurrence.job_id != job.id
            )
            if mismatch or job is not None:
                # Existing jobs are never gated; mismatches keep the
                # raise below and are never deferred.
                existing_keys.append(key)
                continue
            decision = admission_plan.decision_for(key, is_existing=False)
            if decision.identity_mismatch:
                existing_keys.append(key)
            elif decision.admitted and decision.deferred_representation:
                deferred_admitted_keys.append(key)
            elif decision.admitted:
                brand_new_keys.append(key)
            else:
                denied_keys.append(key)
        deferred_admitted_keys.sort(
            key=lambda key: (
                admission_plan.decision_for(key, is_existing=False).first_deferred_at
                or datetime.max.replace(tzinfo=UTC),
                key,
            )
        )
        denied_keys.sort()
        ordered_keys = existing_keys + deferred_admitted_keys + brand_new_keys + denied_keys
    enrichment_observations: list[Any] = []
    enrichment_closed_ids: list[Any] = []
    # PERF-2026-12-08-04: the Greenhouse path must invoke dedup
    # equivalently to the generic path (touched = fresh/changed/
    # reopened; unchanged re-evaluated only on stale dedup_version).
    dedup_touched: list[Job] = []
    dedup_version_check: list[Job] = []
    skill_items: list[tuple[JobOccurrence, str, bool]] = []
    skill_touched: list[Job] = []
    for key in ordered_keys:
        post = posts[key]
        job, occurrence = jobs.get(key), occurrences.get(key)
        fresh = job is None
        _prev_desc_hash = job.description_hash if job is not None else None
        _prev_status = job.status if job is not None else None
        if (job is None) != (occurrence is None) or (
            occurrence is not None and job is not None and occurrence.job_id != job.id
        ):
            raise ValueError("Existing posting identities disagree")
        company = post.company_name or source.display_name or source.tenant_key
        published = _published(post)
        normalized = _normalized(post, company)
        description_html = post.description_html
        # Description hash over the normalized text, identical to
        # the generic path: the skill hash pin (16-byte prefix) and
        # the 0035 derivation compare against this value, so hashing
        # raw HTML here would make every Greenhouse job underivable.
        incoming_desc_hash = (
            hashlib.sha256(normalized.description_text.encode("utf-8")).digest()
            if normalized.description_text
            else None
        )
        fields = {
            "title": post.title,
            "company": company,
            "description_html": description_html,
            "location_raw": post.location_raw,
            "apply_urls": _json(post.apply_urls),
            "posted_at": published.isoformat() if published else None,
        }
        # content_hash stays over the raw `fields` only (WS2 D5): normalized
        # fields are excluded so the backfill and metadata-only changes do
        # not churn hashes for otherwise unchanged postings.
        content_hash = hashlib.sha256(_json(fields).encode()).digest()
        if fresh and admission_plan is not None:
            decision = admission_plan.decision_for(key, is_existing=False)
            if not decision.admitted and not decision.identity_mismatch:
                if decision.overflow:
                    # E-R02: beyond the record cap; explicit overflow
                    # accounting at finalize, no tombstone row. The
                    # key stays in `posts` (seen for closure logic).
                    overflow_count += 1
                    continue
                # Denied new posting: record the deferred tombstone with
                # the hashes the fresh-job path would have stored; no
                # job/occurrence is created. The key stays in `posts`,
                # so absence/closure logic below still treats it as seen.
                await record_deferred_posting(
                    session,
                    plan=admission_plan,
                    external_id=key,
                    content_hash=content_hash,
                    description_hash=incoming_desc_hash,
                    fetch_run_id=run.id,
                    now=now,
                )
                run.admission_deferred += 1
                deferred_count += 1
                continue
        if job is None or occurrence is None:
            hit = tombstone_hits.get(key)
            if hit is not None and hit.closed_evicted is not None:
                # Repost of an evicted identity: restore first_seen_at
                # at INSERT (the guard trigger forbids UPDATE).
                job = Job(
                    id=uuid4(),
                    origin_source_id=source.id,
                    origin_external_id=key,
                    first_seen_at=hit.closed_evicted.first_seen_at,
                )
            else:
                job = Job(id=uuid4(), origin_source_id=source.id, origin_external_id=key)
            occurrence = JobOccurrence(id=uuid4(), job=job, source_id=source.id, external_id=key)
            session.add_all([job, occurrence])
            fresh_count += 1
            if hit is not None:
                outcome = await apply_tombstone_repost(
                    session,
                    job=job,
                    hit=hit,
                    canonical_by_cluster=rejoin_canonicals,
                    now=now,
                    content_hash=content_hash,
                    description_hash=incoming_desc_hash,
                    fetch_run_id=run.id,
                )
                if outcome.deferred_consumed:
                    run.deferred_admitted += 1
        previous = {
            "title": job.title,
            "company": job.company,
            "description_hash": job.description_hash.hex() if job.description_hash else None,
            "location_raw": job.location_raw,
            "apply_urls": _json(occurrence.apply_urls or []),
            "posted_at": job.posted_at.astimezone(UTC).isoformat() if job.posted_at else None,
        }
        changed = False
        if not fresh:
            for name, value in fields.items():
                if name == "description_html":
                    # Compare via hash to avoid storing full description in change_event
                    if incoming_desc_hash != job.description_hash:
                        events.append((
                            job,
                            occurrence,
                            "description_hash",
                            previous["description_hash"],
                            incoming_desc_hash.hex() if incoming_desc_hash else None,
                        ))
                        changed = True
                elif value != previous[name]:
                    events.append((job, occurrence, name, previous[name], value))
                    changed = True
            # Normalized-field changes (incl. the D5 backfill from
            # unknown/NULL) count as updates with per-field events.
            for name, normalized_value in _normalized_fields(normalized).items():
                before = getattr(job, name)
                if normalized_value != before:
                    events.append(
                        (job, occurrence, name, _audit_text(before), _audit_text(normalized_value))
                    )
                    changed = True
        if fresh or job.status != JobStatus.OPEN:
            events.append((job, occurrence, "status", None if fresh else job.status, "open"))
            changed = True
        if fresh:
            run.jobs_new += 1
        elif changed:
            run.jobs_updated += 1
        else:
            run.jobs_unchanged += 1
        job.title, job.company = post.title, company
        # B36 prototype partition key (see ingestion._persist_accepted).
        from jobindex.dedup import prefix_tokens, title_tokens

        job.dedup_prefix = list(prefix_tokens(post.title))
        job.dedup_token_count = len(title_tokens(post.title))
        for name, normalized_value in _normalized_fields(normalized).items():
            setattr(job, name, normalized_value)
        # Transient description processing: persist only hash
        job.description_hash = incoming_desc_hash
        job.location_raw, job.posted_at = post.location_raw, published
        job.content_hash = content_hash
        job.last_checked_at = now
        if changed:
            job.last_changed_at = now
        job.status, job.stale_since_at = JobStatus.OPEN, None
        job.closure_evidence_at, job.closure_evidence_kind = None, None
        occurrence.title_as_posted, occurrence.location_as_posted = post.title, post.location_raw
        occurrence.source_url, occurrence.apply_urls = post.source_url, list(post.apply_urls)
        # raw_payload no longer persisted (transient processing)
        occurrence.fetch_run_id, occurrence.last_seen_at, occurrence.is_live = run.id, now, True
        if changed:
            dedup_touched.append(job)
        elif job.cluster_id is not None:
            dedup_version_check.append(job)
        from jobindex.cloud.enrichment import Observation as _EnrichmentObservation

        enrichment_observations.append(
            _EnrichmentObservation(
                job=job, prev_description_hash=_prev_desc_hash, prev_status=_prev_status
            )
        )
        # Gate 3c shared extraction hook input (contract v1: the
        # Greenhouse listing carries the description; detail fetches
        # enrich pay only, so the route counts as fetched).
        skill_items.append((occurrence, normalized.description_text, True))
        skill_touched.append(job)

    missing = [
        (jobs[k], o)
        for k, o in occurrences.items()
        if k not in posts and k in jobs and jobs[k].id == o.job_id
    ]
    # C-4 mass-closure guard input (PERF-2026-12-10-04): live
    # occurrences before this run's absences are applied, matching
    # the generic path's live_before.
    live_before = sum(1 for o in occurrences.values() if o.is_live)
    for _, occurrence in missing:
        occurrence.is_live = False
    # Flush these absences before looking for surviving occurrences, including aliases.
    await session.flush()
    other_live = set(
        await session.scalars(
            select(JobOccurrence.job_id)
            .join(Job)
            .where(
                Job.origin_source_id == source.id,
                JobOccurrence.is_live.is_(True),
            )
        )
    )
    for job, occurrence in missing:
        if job.status == JobStatus.OPEN and job.id not in other_live:
            job.status, job.stale_since_at, job.last_changed_at = JobStatus.STALE, now, now
            run.jobs_stale += 1
            events.append((job, occurrence, "status", "open", "stale"))
    await session.flush()
    candidates = set(
        await session.scalars(
            text(
                "SELECT c.id FROM job_closure_candidates c JOIN job j ON j.id = c.id "
                "WHERE j.origin_source_id = :source"
            ),
            {"source": source.id},
        )
    )
    closable = [
        (job, occurrence)
        for job, occurrence in missing
        if job.id in candidates and job.id not in other_live
    ]
    # Mass-closure guard (C-4, PERF-2026-12-10-04): identical
    # semantics to the generic _evaluate_closures — when closures
    # would exceed max(10, 50% of live), only jobs already
    # confirmed absent by a previous consecutive complete run may
    # close now; the rest stay STALE for the next complete run.
    threshold = max(10, math.ceil(0.5 * live_before))
    if len(closable) > threshold:
        prev_complete_at = await session.scalar(
            select(func.max(FetchRun.started_at)).where(
                FetchRun.source_id == source.id,
                FetchRun.listing_complete.is_(True),
                FetchRun.outcome == FetchOutcome.SUCCESS,
                FetchRun.id != run.id,
            )
        )
        closable = [
            (job, occurrence)
            for job, occurrence in closable
            if prev_complete_at is not None
            and job.stale_since_at is not None
            and prev_complete_at > job.stale_since_at
        ]
    for job, occurrence in closable:
        job.status = JobStatus.CLOSED
        job.closure_evidence_kind = ClosureEvidence.ABSENT_FROM_FULL_LISTING
        job.closure_evidence_at = job.last_changed_at = now
        run.jobs_closed += 1
        enrichment_closed_ids.append(job.id)
        events.append((job, occurrence, "status", "stale", "closed"))
    # Vanish-rule expiry for deferred identities absent from this
    # complete listing (S-4 §6.4). Runs plan or not: deferred rows may
    # exist from prior gated runs. Denied postings are in `posts`, so
    # they count as seen and are never expired by their own run.
    run.deferred_expired += await expire_deferred_for_complete_listing(
        session,
        source_id=source.id,
        seen_external_ids=set(posts),
        refresh_tier=str(source.refresh_tier),
        now=now,
    )
    for job, occurrence, field, before, after in events:
        _event(session, run, job, occurrence, field, before, after)
    # PERF-2026-12-08-04 fix: dedup assignment identical to the
    # generic path (shared _assign_dedup incl. B15 union semantics).
    if dedup_version_check:
        from jobindex.db.ingestion import DEDUP_VERSION

        stale_clusters = set(
            await session.scalars(
                select(JobCluster.id).where(
                    JobCluster.id.in_([j.cluster_id for j in dedup_version_check]),
                    JobCluster.dedup_version != DEDUP_VERSION,
                )
            )
        )
        dedup_touched.extend(
            j for j in dedup_version_check if j.cluster_id in stale_clusters
        )
    from jobindex.db.ingestion import _assign_dedup

    await _assign_dedup(session, dedup_touched)
    # Gate 4: enrichment transitions + immediate follow-up enqueue
    # inside this persist transaction (CONTRACT_V1 §1-§3).
    from jobindex.cloud.enrichment import observe_listing

    await observe_listing(
        session,
        source=source,
        observations=enrichment_observations,
        closed_job_ids=enrichment_closed_ids,
        now=now,
    )
    await session.flush()
    # Gate 3c: extraction after normalization + canonical recompute,
    # inside the persist transaction (same hook as the generic path).
    skill_runtime = await load_runtime(session)
    await extract_occurrences(
        session, source=source, items=skill_items, runtime=skill_runtime, now=now
    )
    if skill_runtime is not None:
        # B-CAND-01 route (b): fire for each touched job's cluster
        # canonical, or the job itself when it is canonical or a
        # clusterless singleton (self-canonical). A touched merge
        # loser therefore recomputes its canonical, never itself.
        canonical_ids = set()
        for job in skill_touched:
            if job.cluster_id is not None:
                cluster = await session.get(JobCluster, job.cluster_id)
                if cluster is not None:
                    canonical_ids.add(cluster.canonical_job_id)
            elif job.is_canonical or is_singleton_self_canonical(job):
                canonical_ids.add(job.id)
        if canonical_ids:
            await recompute_jobs(session, sorted(canonical_ids, key=str), skill_runtime)
    if admission_plan is not None:
        # True-up last (reservation lock position last): a
        # fenced-out reservation aborts the persist so
        # unaccounted jobs never commit.
        trued = await true_up_reservation(
            session,
            admission_plan,
            actual_new_jobs=fresh_count,
            actual_new_occurrences=fresh_count,
            actual_deferred=deferred_count,
            accepted_count=len(posts),
            actual_deferred_overflow=overflow_count,
        )
        if not trued:
            raise AdmissionFencedError(
                "admission reservation true-up fenced out", admission_plan
            )
        run.deferred_overflow = overflow_count


# Pay-enrichment detail calls per run, mirroring the generic ingestion
# detail budget (db/ingestion.py DEFAULT_DETAIL_BUDGET).
DETAIL_BUDGET = 20


async def _enrich_pay(
    connector: GreenhouseConnector,
    source: Source,
    posts: dict[str, GreenhousePosting],
    *,
    deadline: float | None = None,
    detail_budget: int = DETAIL_BUDGET,
    counters: DetailCounters | None = None,
) -> dict[str, GreenhousePosting]:
    """Fill missing salaries via pay-transparency detail calls (spec §6).

    Bounded per run and limited to postings lacking salary after the
    metadata fallback. The listing is already proven complete at this
    point, so a detail failure (or a detailed posting that no longer
    validates) keeps the listing posting and never affects closure
    evidence — the same failure posture as the generic detail path.

    Deadline discipline (PERF-2026-12-07-02/03): the effective budget
    is derived from remaining time minus the persistence reserve, the
    configured rate and live limiter state; each call is re-checked
    against the deadline; an upstream 429 stops enrichment for the run
    (remaining postings counted skipped) and propagates Retry-After
    through ``counters.retry_after_seconds``. Detail calls run with a
    single total attempt (context detail posture).
    """
    tenant = connector.context.config.tenant
    enriched = dict(posts)
    eligible = [post for post in posts.values() if post.salary_raw is None]
    budget = max(0, detail_budget)
    deadline_bound = False
    if deadline is not None and budget > 0 and eligible:
        available, rate, burst = await connector.context.rate_snapshot(
            f"{API}/{tenant.tenant_key}/jobs"
        )
        derived = derive_detail_budget(
            now=time.monotonic(),
            deadline=deadline,
            reserve_s=persistence_reserve_s(len(posts)),
            allowance_s=DETAIL_REQUEST_ALLOWANCE_S,
            rate_per_second=rate,
            available_tokens=available,
            burst=burst,
            cap=budget,
        )
        deadline_bound = derived < budget
        budget = derived
    reserve_s = persistence_reserve_s(len(posts))
    for index, post in enumerate(eligible):
        remaining_eligible = len(eligible) - index
        if budget <= 0:
            if counters is not None:
                # Exhaustion of a deadline-derived budget is a deadline
                # deferral; exhaustion of the fixed cap is a skip.
                if deadline_bound:
                    counters.deadline_deferred += remaining_eligible
                else:
                    counters.skipped += remaining_eligible
            break
        if deadline is not None and time.monotonic() + DETAIL_REQUEST_ALLOWANCE_S > (
            deadline - reserve_s
        ):
            if counters is not None:
                counters.deadline_deferred += remaining_eligible
            break
        budget -= 1
        if counters is not None:
            counters.attempted += 1
        try:
            detailed = await connector.fetch_detail(tenant, post)
        except DeadlineExceeded:
            if counters is not None:
                counters.deadline_deferred += remaining_eligible
            break
        except Exception as exc:
            if counters is not None:
                counters.failed += 1
            if classify_error(exc) is ErrorClass.RATE_LIMITED:
                if counters is not None:
                    counters.skipped += remaining_eligible - 1
                    if isinstance(exc, httpx.HTTPStatusError):
                        header = exc.response.headers.get("retry-after")
                        if header:
                            counters.retry_after_seconds = parse_retry_after(header)
                break
            continue
        validated, rejected = validate_greenhouse_posts(
            ListingPage((detailed,)), source.id, source.tenant_key
        )
        if not rejected and post.external_id in validated:
            enriched[post.external_id] = validated[post.external_id]
            if counters is not None:
                counters.succeeded += 1
        elif counters is not None:
            counters.failed += 1
    return enriched


async def assess_greenhouse_listing(
    connector: GreenhouseConnector,
    source: Source,
    run: FetchRun,
    *,
    deadline: float | None = None,
    detail_budget: int = DETAIL_BUDGET,
    counters: DetailCounters | None = None,
) -> dict[str, GreenhousePosting]:
    """Fetch and validate one listing, filling run metrics without database access."""
    if deadline is not None:
        connector.context.deadline = deadline
    try:
        page = await connector.list_page(connector.context.config.tenant)
    except DeadlineExceeded:
        # The mandatory listing itself could not fit the task budget:
        # a retryable failure (worker backoff applies), never a
        # falsely complete run.
        run.outcome = FetchOutcome.FAILURE
        run.error_class = ErrorClass.TRANSIENT
        run.error_detail = "listing deadline exceeded"
        return {}
    except (ValueError, httpx.HTTPError) as exc:
        run.outcome = FetchOutcome.FAILURE
        run.error_class = (
            classify_error(exc) if isinstance(exc, httpx.HTTPError) else ErrorClass.PARSE
        )
        run.error_detail = type(exc).__name__
        if isinstance(exc, InvalidListing):
            run.jobs_found, run.jobs_rejected = exc.discovered, exc.rejected
            run.pages_fetched = 1
        if isinstance(exc, httpx.HTTPStatusError):
            run.http_status = exc.response.status_code
            if exc.response.status_code == 429 and counters is not None:
                header = exc.response.headers.get("retry-after")
                if header:
                    counters.retry_after_seconds = parse_retry_after(header)
    else:
        posts, run.jobs_rejected = _validate(page, source)
        run.jobs_found = len({p.external_id for p in page.postings})
        run.pages_fetched = 1
        run.listing_complete = (
            closure_eligible(connector.completeness)
            and page.is_last
            and page.next_cursor is None
            and not run.jobs_rejected
            and len(posts) >= source.expected_min_jobs
        )
        if run.listing_complete:
            run.outcome, run.error_class = FetchOutcome.SUCCESS, ErrorClass.NONE
            return await _enrich_pay(
                connector,
                source,
                posts,
                deadline=deadline,
                detail_budget=detail_budget,
                counters=counters,
            )
        else:
            run.outcome, run.error_class = FetchOutcome.PARTIAL, ErrorClass.PARSE
            run.error_detail = "Incomplete, rejected or below expected minimum"
    return {}


async def ingest_greenhouse(
    session: AsyncSession,
    source_id: UUID,
    connector: GreenhouseConnector,
    *,
    allow_caller_transaction: bool = False,
    deadline: float | None = None,
    detail_budget: int = DETAIL_BUDGET,
    counters: DetailCounters | None = None,
    admission_context: AdmissionContext | None = None,
) -> FetchRun:
    """Fetch and persist one independently authorized board. Caller commits the transaction.

    The strict default requires no caller-owned transaction so HTTP I/O cannot occur inside
    one. ``allow_caller_transaction`` exists only for legacy caller/session fixtures that
    intentionally own the outer transaction; it does not make P55 fully repaired.

    With ``admission_context`` (Track E Phase 3), a complete listing
    reserves S-1 admission in its own transaction before persist and
    the plan gates new-job creation inside persist. The plan and
    context are exposed as transient attributes ``run._admission_plan``
    / ``run._admission_context`` (plan is None when no reservation was
    made, e.g. an incomplete listing); after committing or rolling
    back the caller transaction the caller MUST call
    ``finalize_admission(run._admission_context, run._admission_plan,
    committed=...)`` whenever the plan is not None. If this function
    raises after reserving, no run is returned and the reservation is
    left to its TTL expiry sweep. Without a context, behavior is
    unchanged (deferred vanish-expiry still runs in persist).
    """
    if session.in_transaction() and not allow_caller_transaction:
        raise RuntimeError(
            "ingest_greenhouse requires a transaction-free AsyncSession before network I/O"
        )

    source_query = (
        select(Source)
        .where(
            Source.id == source_id,
            Source.platform_key == PLATFORM,
            Source.connector == PLATFORM,
            Source.health.not_in((SourceHealth.DISABLED, SourceHealth.OPEN)),
            or_(Source.backoff_until.is_(None), Source.backoff_until <= func.now()),
            literal_column("claimed_task_token").is_(None),
        )
        .execution_options(populate_existing=True)
    )

    # When the caller owns the transaction, its session holds uncommitted
    # changes that a separate snapshot connection cannot see. Query the
    # caller's session directly so eligibility reflects those changes.
    # Caller-owned path delegates enabled/tenant_status eligibility to the
    # caller. Strict path uses the same eligibility query.
    snapshot: tuple[UUID, str, str, int] | None = None
    source: Source | None = None
    if allow_caller_transaction:
        # Caller owns the transaction: its uncommitted changes are visible
        # only on its own session (a separate snapshot connection cannot see
        # them). Query directly so eligibility reflects those changes.
        source = await session.scalar(source_query)
        if source is not None:
            snapshot = (source.id, source.tenant_key, source.entry_url, source.expected_min_jobs)
    else:
        # Strict path: no caller-owned transaction. Use a short-lived snapshot
        # session on a separate connection so the caller's session stays
        # transaction-free until after HTTP. The ORM object expires once the
        # snapshot session rolls back, so we capture scalars, not the object.
        # Strict path additionally requires enabled=True and
        # tenant_status=VALIDATED (caller-owned path delegates eligibility to
        # the caller).
        strict_source_query = source_query.where(
            Source.enabled.is_(True),
            Source.tenant_status == TenantStatus.VALIDATED,
        )
        bind = session.bind
        snapshot_engine: AsyncEngine | None = None
        if isinstance(bind, AsyncEngine):
            snapshot_engine = bind
        elif isinstance(bind, AsyncConnection):
            snapshot_engine = bind.engine
        if snapshot_engine is not None:
            snapshot_sessions = async_sessionmaker(
                snapshot_engine,
                expire_on_commit=False,
            )
            async with snapshot_sessions() as snapshot_session:
                source = await snapshot_session.scalar(strict_source_query)
                if source is not None:
                    snapshot = (
                        source.id,
                        source.tenant_key,
                        source.entry_url,
                        source.expected_min_jobs,
                    )
                await snapshot_session.rollback()
        # Fallback: if the snapshot could not see the source (e.g. the caller's
        # session holds an uncommitted outer transaction), query the caller's
        # session directly. It can see its own connection's data. Roll back any
        # savepoint created so the session stays transaction-free for HTTP.
        if snapshot is None:
            source = await session.scalar(strict_source_query)
            if source is not None:
                snapshot = (
                    source.id,
                    source.tenant_key,
                    source.entry_url,
                    source.expected_min_jobs,
                )
            await session.rollback()
    if snapshot is None:
        raise ValueError("Source unavailable, ineligible or owned by another worker")

    config = connector.context.config
    tenant = config.tenant
    source_id, tenant_key, entry_url, expected_min_jobs = snapshot

    def connector_owns_source(
        candidate_id: UUID, candidate_tenant_key: str, candidate_entry_url: str
    ) -> bool:
        return (
            config.platform_key == PLATFORM
            and config.source_id == str(candidate_id)
            and tenant.tenant_key == candidate_tenant_key
            and discover_board(candidate_entry_url).tenant_key == tenant.tenant_key
            and discover_board(tenant.entry_url).tenant_key == tenant.tenant_key
        )

    if not connector_owns_source(source_id, tenant_key, entry_url):
        raise ValueError("Connector does not own this source")

    # Lightweight source view for the HTTP-driven listing assessment. It
    # carries only the scalars the assessment needs (id, tenant_key,
    # expected_min_jobs) and does not require a live ORM object or an active
    # database transaction on the caller's session. HTTP must run while the
    # caller's session is transaction-free (strict path) or within the
    # caller-owned transaction (allow_caller_transaction path).
    http_source = SimpleNamespace(
        id=source_id,
        tenant_key=tenant_key,
        expected_min_jobs=expected_min_jobs,
    )

    started = datetime.now(UTC)
    run = FetchRun(
        id=uuid4(),
        source_id=source_id,
        started_at=started,
        worker_id="greenhouse-ingestion",
        jobs_new=0,
        jobs_updated=0,
        jobs_unchanged=0,
        jobs_rejected=0,
        jobs_stale=0,
        jobs_closed=0,
        jobs_found=0,
        pages_expected=1,
        pages_fetched=0,
        listing_complete=False,
        admission_deferred=0,
        deferred_admitted=0,
        deferred_expired=0,
    )
    # Transient admission wiring for the caller's finalize hook (see
    # docstring); not mapped columns.
    run._admission_plan = None  # type: ignore[attr-defined]
    run._admission_context = admission_context  # type: ignore[attr-defined]

    # External HTTP runs here with NO active transaction on the caller's
    # session (strict path). No database I/O occurs between this point and
    # the persistence block below.
    posts = await assess_greenhouse_listing(
        connector,
        cast(Source, http_source),
        run,
        deadline=deadline,
        detail_budget=detail_budget,
        counters=counters,
    )

    # begin_nested() works whether or not a transaction is already active:
    # with db_session (savepoint fixture) it creates a savepoint within the
    # outer transaction; with db_session_commit it begins a new transaction.
    async with session.begin_nested():
        source = await session.scalar(
            select(Source)
            .where(
                Source.id == source_id,
                Source.platform_key == PLATFORM,
                Source.connector == PLATFORM,
                Source.enabled.is_(True),
                Source.tenant_status == TenantStatus.VALIDATED,
                Source.health.not_in((SourceHealth.DISABLED, SourceHealth.OPEN)),
                or_(Source.backoff_until.is_(None), Source.backoff_until <= func.now()),
                literal_column("claimed_task_token").is_(None),
            )
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        if (
            source is None
            or not connector_owns_source(source.id, source.tenant_key, source.entry_url)
        ):
            raise ValueError("Source unavailable, ineligible or owned by another worker")

        session.add(run)
        if run.listing_complete:
            admission_plan: AdmissionPlan | None = None
            if admission_context is not None:
                # Reserve in its own transaction before persist takes
                # job locks. The run row is not committed yet, so the
                # reservation records fetch_run_id=NULL unless the
                # caller set context.fetch_run_committed.
                admission_plan = await reserve_admission(
                    admission_context,
                    source_id=source.id,
                    fetch_run_id=run.id,
                    external_ids=list(posts.keys()),
                )
                run._admission_plan = admission_plan  # type: ignore[attr-defined]
            await persist_greenhouse_posts(
                session,
                source,
                run,
                posts,
                datetime.now(UTC),
                admission_plan=admission_plan,
            )
        run.finished_at = datetime.now(UTC)
        run.duration_ms = int((run.finished_at - started).total_seconds() * 1000)
        source.last_attempt_at = started
        if run.outcome == FetchOutcome.SUCCESS:
            source.health, source.consecutive_failures = SourceHealth.HEALTHY, 0
            source.last_success_at = run.finished_at
        else:
            source.health = SourceHealth.DEGRADED
            source.consecutive_failures += 1
        await session.flush()
    return run
