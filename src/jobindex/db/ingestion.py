"""Generic, platform-agnostic ingestion (Phase H C-4).

One engine persists any connector's listing: per-posting validation
(WS2 D2 — a bad posting is rejected and counted, never fatal to the
board), normalization via the C-2 contract, Job/JobOccurrence upserts,
dedup assignment via the C-3 contract, and lifecycle transitions
(stale/close) under the C-4 completeness and mass-closure rules.
Greenhouse keeps its existing module untouched; ``ingest_dispatch``
routes greenhouse sources to that path and everything else here.

Normalization and dedup decisions come from the C-2/C-3 contract
packages (``jobindex.normalize`` / ``jobindex.dedup``); this module
owns only the DB-facing helpers (validation, upserts, cluster
assignment, lifecycle transitions).

Transaction ownership: callers own the transaction and commit. Ingestion
runs in three phases — fetch (listing pages), detail (optional
enrichment), persist — and only the persist phase touches the
database, so no transaction or row lock is held across upstream HTTP
waits (PERF-2026-12-07-02). The persist phase is one transaction
segment: row locks are taken at ``load_existing`` and held to the
caller's commit. The whole run is bounded by a monotonic deadline;
optional detail work stops at the deadline minus a persistence
reserve, while an incomplete mandatory listing is never reported
complete (it resumes via ``next_cursor``).
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.connectors.base import Connector, RawPosting, Tenant, closure_eligible
from jobindex.connectors.context import (
    DETAIL_REQUEST_ALLOWANCE_S,
    DeadlineExceeded,
    DetailCounters,
    classify_error,
    derive_detail_budget,
    parse_retry_after,
    persistence_reserve_s,
)
from jobindex.db.enums import (
    ClosureEvidence,
    ErrorClass,
    FetchOutcome,
    JobStatus,
    VerificationStatus,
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
from jobindex.db.url_policies import platform_url_policy
from jobindex.db.url_security import validate_application_urls, validate_source_url
from jobindex.dedup import CanonicalCandidate, blocking_key, choose_canonical, is_duplicate
from jobindex.normalize import NormalizedPosting, normalize_posting

DEDUP_VERSION = "phase-h-v1"
DEFAULT_DETAIL_BUDGET = 20

# ---------------------------------------------------------------------------
# Validation (per-posting rejection, WS2 D2)
# ---------------------------------------------------------------------------


def _json_safe(value: object) -> bool:
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
        encoded.encode("utf-8")
    except (TypeError, ValueError, OverflowError):
        return False
    return "\x00" not in encoded


def validate_posting(
    posting: RawPosting, platform_key: str
) -> tuple[RawPosting | None, str | None]:
    """Validate one posting generically.

    Returns ``(posting, None)`` when acceptable (apply URLs filtered to
    policy-safe ones) or ``(None, reason)`` when the posting is rejected.
    Rejection is per-posting: it never fails the listing (WS2 D2).
    """
    if not isinstance(posting.external_id, str) or not posting.external_id.strip():
        return None, "missing_external_id"
    if not posting.title or not posting.title.strip():
        return None, "missing_title"
    policy = platform_url_policy(platform_key)
    if policy is None:
        return None, "no_url_policy"
    if validate_source_url(posting.source_url, policy=policy) is None:
        return None, "invalid_source_url"
    if not _json_safe([posting.raw, posting.title, posting.description_html]):
        return None, "unsafe_payload"
    safe_apply = validate_application_urls(list(posting.apply_urls), policy=policy)
    if tuple(safe_apply) != tuple(posting.apply_urls):
        posting = replace(posting, apply_urls=tuple(safe_apply))
    return posting, None


# ---------------------------------------------------------------------------
# Ingestion result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IngestionResult:
    fetch_run_id: Any
    outcome: FetchOutcome
    listing_complete: bool
    jobs_found: int
    jobs_new: int
    jobs_updated: int
    jobs_unchanged: int
    jobs_rejected: int
    jobs_stale: int
    jobs_closed: int
    pages_fetched: int
    pages_expected: int | None
    next_cursor: str | None
    seen_external_ids: frozenset[str]
    error_class: ErrorClass
    error_detail: str | None
    http_status: int | None
    retry_after_seconds: float | None = None
    closures_deferred: int = 0
    detail_fetches: int = 0
    # Optional-detail accounting (PERF-2026-12-07-03); detail_fetches
    # remains as the attempted count for compatibility.
    detail_attempted: int = 0
    detail_succeeded: int = 0
    detail_failed: int = 0
    detail_skipped: int = 0
    detail_deadline_deferred: int = 0
    # Track E Phase 3 admission/deferred accounting (S-1/S-4).
    admission_deferred: int = 0
    deferred_admitted: int = 0
    deferred_expired: int = 0
    # E-R02: denied identities beyond the deferred record cap,
    # accounted as explicit overflow (no tombstone row written).
    deferred_overflow: int = 0
    accounting_stale: bool = False
    admission_reservation_id: int | None = None
    admission_persist_duration_ms: float | None = None
    admission_plan: AdmissionPlan | None = None

    @property
    def resumable(self) -> bool:
        return self.next_cursor is not None and not self.listing_complete


@dataclass
class _Counters:
    found: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: int = 0
    stale: int = 0
    closed: int = 0
    closures_deferred: int = 0
    detail_fetches: int = 0
    admission_deferred: int = 0
    deferred_admitted: int = 0
    deferred_expired: int = 0
    deferred_overflow: int = 0


def _audit_value(value: str | None) -> str | None:
    if value is not None and len(value.encode()) > 512:
        return "sha256:" + hashlib.sha256(value.encode()).hexdigest()
    return value


def _audit_text(value: object) -> str | None:
    # Mirrors greenhouse_ingestion._audit_text so both persist paths
    # render normalized-field audit values identically (E-R11).
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


# Job columns fed by normalization, in audit order (E-R11: the generic
# path previously updated these silently while the Greenhouse path
# emitted per-field change_events; both paths now emit identically).
_NORMALIZED_AUDIT_FIELDS = (
    "company_normalized",
    "city_raw",
    "region_raw",
    "country_code",
    "remote_status",
    "employment_type",
    "salary_min",
    "salary_max",
    "salary_currency",
    "salary_period",
    "salary_is_estimated",
)


def _event(
    pending: list[ChangeEvent],
    run: FetchRun,
    job: Job,
    occurrence: JobOccurrence,
    field_name: str,
    before: str | None,
    after: str | None,
) -> None:
    # Collected, not added: ChangeEvent has no ORM relationship to Job,
    # so the unit of work cannot order its INSERT after a fresh Job's.
    # Callers flush jobs/occurrences first, then add the pending events.
    pending.append(
        ChangeEvent(
            job_id=job.id,
            occurrence_id=occurrence.id,
            fetch_run_id=run.id,
            field=field_name,
            old_value=_audit_value(before),
            new_value=_audit_value(after),
        )
    )


def _content_hash(n: NormalizedPosting, posting: RawPosting) -> bytes:
    payload = {
        "title": n.title,
        "company": n.company,
        "company_normalized": n.company_normalized,
        "city_raw": n.city_raw,
        "region_raw": n.region_raw,
        "country_code": n.country_code,
        "location_raw": n.location_raw,
        "remote_status": str(n.remote_status),
        "employment_type": str(n.employment_type),
        "salary_min": str(n.salary_min) if n.salary_min is not None else None,
        "salary_max": str(n.salary_max) if n.salary_max is not None else None,
        "salary_currency": n.salary_currency,
        "salary_period": str(n.salary_period),
        "salary_is_estimated": n.salary_is_estimated,
        "posted_at": n.posted_at.isoformat() if n.posted_at else None,
        "description_text": n.description_text,
        "source_url": posting.source_url,
        "apply_urls": list(posting.apply_urls),
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).digest()


# ---------------------------------------------------------------------------
# Dedup assignment (C-3 DB-facing helper)
# ---------------------------------------------------------------------------


def _job_normalized(job: Job) -> NormalizedPosting:
    return NormalizedPosting(
        title=job.title,
        company=job.company,
        company_normalized=job.company_normalized,
        city_raw=job.city_raw,
        region_raw=job.region_raw,
        country_code=job.country_code,
        location_raw=job.location_raw,
        remote_status=job.remote_status,
        employment_type=job.employment_type,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        salary_period=job.salary_period,
        salary_is_estimated=job.salary_is_estimated,
        posted_at=job.posted_at,
        description_text="",
    )


async def _assign_dedup(session: AsyncSession, touched: list[Job]) -> None:
    """Cluster touched jobs with existing duplicates; never delete occurrences."""
    if not touched:
        return
    await session.flush()
    for job in touched:
        if job.status is JobStatus.CLOSED:
            continue
        job_n = _job_normalized(job)
        candidates = list(
            await session.scalars(
                select(Job).where(
                    Job.company_normalized == job.company_normalized,
                    Job.id != job.id,
                    Job.status != JobStatus.CLOSED,
                )
            )
        )
        match: Job | None = None
        for candidate in candidates:
            cand_n = _job_normalized(candidate)
            if blocking_key(cand_n) != blocking_key(job_n):
                # Blocking is a pre-filter; same-company candidates outside
                # the block still get scored so near-duplicate titles with
                # different leading tokens are not missed.
                pass
            if is_duplicate(job_n, cand_n):
                match = candidate
                break
        if match is None:
            continue
        cluster_id = match.cluster_id or job.cluster_id
        if cluster_id is None:
            # Choose the canonical member before inserting the cluster:
            # the deferred cluster_has_canonical trigger evaluates the
            # INSERT event's canonical_job_id at commit, so inserting
            # with a provisional canonical and updating it later in the
            # same transaction can fail at commit.
            members = [job, match]
        else:
            members = list(
                await session.scalars(
                    select(Job).where(
                        (Job.cluster_id == cluster_id) | (Job.id.in_([job.id, match.id]))
                    )
                )
            )
        live_ids = set(
            await session.scalars(
                select(JobOccurrence.job_id).where(
                    JobOccurrence.job_id.in_([m.id for m in members]),
                    JobOccurrence.is_live.is_(True),
                )
            )
        )
        cand_objs = [
            CanonicalCandidate(
                id=m.id,
                is_live=m.id in live_ids,
                first_seen_at=m.first_seen_at,
                # Description text is transient (hash only); presence of a
                # hash is the richness signal available at this layer.
                description_text="x" if m.description_hash else "",
            )
            for m in members
        ]
        canonical = members[choose_canonical(cand_objs)]
        if cluster_id is None:
            cluster = JobCluster(
                id=uuid4(), canonical_job_id=canonical.id, dedup_version=DEDUP_VERSION
            )
            session.add(cluster)
            await session.flush()
            cluster_id = cluster.id
        # Clear the previous canonical first so the one-canonical-per-cluster
        # unique index never sees two canonical rows mid-update.
        for member in members:
            member.cluster_id = cluster_id
            member.is_canonical = False
            member.merged_into_job_id = canonical.id if member.id != canonical.id else None
        await session.flush()
        canonical.is_canonical = True
        canonical.merged_into_job_id = None
        cluster_row = await session.get(JobCluster, cluster_id)
        if cluster_row is not None:
            cluster_row.canonical_job_id = canonical.id
        await session.flush()


# ---------------------------------------------------------------------------
# Core ingestion
# ---------------------------------------------------------------------------


async def ingest_listing(
    session: AsyncSession,
    *,
    source: Source,
    connector: Connector,
    tenant: Tenant | None = None,
    run: FetchRun | None = None,
    start_cursor: str | None = None,
    seen_external_ids: Any = (),
    rejected_before: int = 0,
    deadline: float | None = None,
    max_pages: int | None = None,
    detail_budget: int = DEFAULT_DETAIL_BUDGET,
    now: datetime | None = None,
    defer_finalize: bool = False,
    admission_context: AdmissionContext | None = None,
) -> IngestionResult:
    """Ingest one listing (or one resumable segment of it) for ``source``.

    Pages are persisted incrementally so a budget stop keeps progress;
    ``next_cursor`` + ``seen_external_ids`` in the result let the worker
    resume pagination instead of restarting. Absence-based stale/close
    transitions run only on provably complete listings (C-4).

    With ``defer_finalize`` the fetch run's outcome/finished_at are left
    unset so the queue worker can finalize it through the claim-fenced
    SQL (which requires ``outcome IS NULL``); counts are still written
    and returned.

    With ``admission_context`` (Track E Phase 3), new-job admission is
    reserved before persist locks and trued up inside the persist
    transaction; the caller applies/releases the reservation after its
    commit/rollback via ``finalize_admission``. Without a context the
    legacy ungated path is preserved for direct callers/tests.
    """
    started_wall = now or datetime.now(UTC)
    started_mono = time.monotonic()
    tenant = tenant or Tenant(source.tenant_key, source.entry_url, source.discovery_url)

    counters = _Counters()
    detail_counters = DetailCounters()
    pending_events: list[ChangeEvent] = []
    seen: set[str] = {str(x) for x in seen_external_ids}
    discovered_ids: set[str] = set(seen)
    jobs: dict[str, Job] | None = None
    occurrences: dict[str, JobOccurrence] | None = None
    touched: list[Job] = []
    pages_fetched = 0
    total_expected: int | None = None
    http_status: int | None = None
    error_class = ErrorClass.NONE
    error_detail: str | None = None
    retry_after: float | None = None
    exhausted = False
    next_cursor: str | None = start_cursor
    cursor = start_cursor

    context = getattr(connector, "context", None)
    if context is not None and deadline is not None:
        context.deadline = deadline

    # -- Fetch phase: listing pages only; no database access, so no
    # transaction or lock is held across HTTP (PERF-2026-12-07-02).
    validated: list[RawPosting] = []
    while True:
        # Always fetch at least one page per invocation so a zero/expired
        # budget still makes progress instead of checkpointing forever.
        if pages_fetched > 0 and deadline is not None and time.monotonic() >= deadline:
            next_cursor = cursor
            break
        if max_pages is not None and pages_fetched >= max_pages:
            next_cursor = cursor
            break
        try:
            page = await connector.list_page(tenant, cursor)
        except DeadlineExceeded:
            if pages_fetched > 0:
                # Budget stop mid-pagination: resumable, never complete.
                next_cursor = cursor
            else:
                error_class = ErrorClass.TRANSIENT
                error_detail = "listing deadline exceeded"
                next_cursor = cursor
            break
        except Exception as exc:  # connector/HTTP failure: incomplete, never closes
            error_class = (
                classify_error(exc)
                if isinstance(exc, httpx.HTTPError)
                else (ErrorClass.PARSE if isinstance(exc, ValueError) else ErrorClass.TRANSIENT)
            )
            error_detail = type(exc).__name__
            if isinstance(exc, httpx.HTTPStatusError):
                http_status = exc.response.status_code
                header = exc.response.headers.get("retry-after")
                retry_after = parse_retry_after(header) if header else None
            next_cursor = cursor
            break
        pages_fetched += 1
        http_status = page.http_status if page.http_status is not None else 200
        if page.total_expected is not None:
            total_expected = page.total_expected

        for raw_posting in page.postings:
            counters.found += 1
            posting, _reason = validate_posting(raw_posting, source.platform_key)
            if posting is None:
                counters.rejected += 1
                continue
            if posting.external_id in discovered_ids:
                counters.rejected += 1
                continue
            discovered_ids.add(posting.external_id)
            validated.append(posting)

        if page.is_last or page.next_cursor is None:
            exhausted = True
            next_cursor = None
            break
        if page.next_cursor == cursor:
            error_class = ErrorClass.PARSE
            error_detail = "pagination cursor did not advance"
            next_cursor = cursor
            break
        cursor = page.next_cursor
        next_cursor = cursor

    # -- Detail phase: optional description enrichment (WS2 D4),
    # deadline-bounded with a persistence reserve; failures keep the
    # listing row. Still no database access.
    reserve_s = persistence_reserve_s(len(validated))
    eligible = [
        i for i, posting in enumerate(validated) if not posting.description_html.strip()
    ]
    budget = max(0, detail_budget)
    deadline_bound = False
    if deadline is not None and budget > 0 and eligible:
        if context is not None:
            # Limiter state for the detail host; the source URL host is
            # the approximation available here — per-call deadline
            # checks below remain the hard guarantee.
            available, rate, burst = await context.rate_snapshot(
                validated[eligible[0]].source_url
            )
        else:
            available, rate, burst = 1.0, 0.5, 1.0
        derived = derive_detail_budget(
            now=time.monotonic(),
            deadline=deadline,
            reserve_s=reserve_s,
            allowance_s=DETAIL_REQUEST_ALLOWANCE_S,
            rate_per_second=rate,
            available_tokens=available,
            burst=burst,
            cap=budget,
        )
        deadline_bound = derived < budget
        budget = derived
    detailed_by_index: dict[int, RawPosting] = {}
    for position, index in enumerate(eligible):
        remaining_eligible = len(eligible) - position
        if budget <= 0:
            if deadline_bound:
                detail_counters.deadline_deferred += remaining_eligible
            else:
                detail_counters.skipped += remaining_eligible
            break
        if deadline is not None and time.monotonic() + DETAIL_REQUEST_ALLOWANCE_S > (
            deadline - reserve_s
        ):
            detail_counters.deadline_deferred += remaining_eligible
            break
        budget -= 1
        detail_counters.attempted += 1
        counters.detail_fetches += 1
        try:
            detailed = await connector.fetch_detail(tenant, validated[index])
        except DeadlineExceeded:
            detail_counters.deadline_deferred += remaining_eligible
            break
        except Exception as exc:
            detail_counters.failed += 1
            if classify_error(exc) is ErrorClass.RATE_LIMITED:
                detail_counters.skipped += remaining_eligible - 1
                if isinstance(exc, httpx.HTTPStatusError):
                    header = exc.response.headers.get("retry-after")
                    if header:
                        detail_counters.retry_after_seconds = parse_retry_after(header)
                break
            continue
        if detailed is not None:
            revalidated, _ = validate_posting(detailed, source.platform_key)
            if (
                revalidated is not None
                and revalidated.external_id == validated[index].external_id
            ):
                detailed_by_index[index] = revalidated
                detail_counters.succeeded += 1
                continue
        detail_counters.failed += 1
    accepted: list[tuple[RawPosting, bool]] = [
        (detailed_by_index.get(i, posting), i in detailed_by_index)
        for i, posting in enumerate(validated)
    ]
    if detail_counters.retry_after_seconds is not None:
        retry_after = max(retry_after or 0.0, detail_counters.retry_after_seconds)

    # -- Persist phase: the database transaction begins here. Row locks
    # (load_existing FOR UPDATE) are taken now and held to commit.
    if run is None:
        run = FetchRun(
            id=uuid4(),
            source_id=source.id,
            started_at=started_wall,
            worker_id="generic-ingestion",
            jobs_new=0,
            jobs_updated=0,
            jobs_unchanged=0,
            jobs_rejected=0,
            jobs_stale=0,
            jobs_closed=0,
            jobs_found=0,
            listing_complete=False,
        )
        session.add(run)
        await session.flush()

    admission_plan: AdmissionPlan | None = None
    if admission_context is not None and accepted:
        admission_plan = await reserve_admission(
            admission_context,
            source_id=source.id,
            fetch_run_id=run.id,
            external_ids=[posting.external_id for posting, _verified in accepted],
        )

    # Persist-time claim validation (E-R05): re-read the live queue
    # claim at the merged-order position before job locks and hold a
    # share lock on the queue row to commit. A stale worker aborts
    # here; the caller rolls back and finalizes committed=False.
    # Runs even with no accepted postings (closure/stale writes below
    # are persist writes too).
    if admission_context is not None and not await validate_persist_claim(
        session,
        task_id=admission_context.task_id,
        claim_token=admission_context.claim_token,
    ):
        raise AdmissionFencedError(
            "persist claim fenced out (claim stolen or task not running)",
            admission_plan,
        )

    live_before = int(
        await session.scalar(
            select(func.count())
            .select_from(JobOccurrence)
            .where(JobOccurrence.source_id == source.id, JobOccurrence.is_live.is_(True))
        )
        or 0
    )

    async def load_jobs() -> None:
        nonlocal jobs
        if jobs is not None:
            return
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

    async def load_occurrences() -> None:
        nonlocal occurrences
        if occurrences is not None:
            return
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

    async def load_existing() -> None:
        await load_jobs()
        await load_occurrences()

    seen.update(posting.external_id for posting, _verified in accepted)
    if accepted:
        await load_jobs()
        assert jobs is not None
        # Tombstone lookup for unknown identities (retention §7.4):
        # jobs are locked (position 3); rejoin clusters lock next
        # (position 4), before occurrence locks (position 5).
        tombstone_hits = await lookup_tombstones(
            session,
            source_id=source.id,
            external_ids=[
                posting.external_id
                for posting, _verified in accepted
                if posting.external_id not in jobs
            ],
        )
        rejoin_canonicals = await lock_rejoin_clusters(session, tombstone_hits)
        await load_occurrences()
        assert occurrences is not None
        ordered_accepted = accepted
        if admission_plan is not None:
            existing_items: list[tuple[RawPosting, bool]] = []
            deferred_admitted_items: list[tuple[RawPosting, bool]] = []
            brand_new_items: list[tuple[RawPosting, bool]] = []
            deferred_items: list[tuple[RawPosting, bool]] = []
            for item in accepted:
                ext = item[0].external_id
                job = jobs.get(ext)
                occurrence = occurrences.get(ext)
                mismatch = (job is None) != (occurrence is None) or (
                    job is not None
                    and occurrence is not None
                    and occurrence.job_id != job.id
                )
                if mismatch or job is not None:
                    existing_items.append(item)
                    continue
                decision = admission_plan.decision_for(ext, is_existing=False)
                if decision.identity_mismatch:
                    existing_items.append(item)
                elif decision.admitted and decision.deferred_representation:
                    deferred_admitted_items.append(item)
                elif decision.admitted:
                    brand_new_items.append(item)
                else:
                    deferred_items.append(item)
            deferred_admitted_items.sort(
                key=lambda item: (
                    admission_plan.decision_for(
                        item[0].external_id, is_existing=False
                    ).first_deferred_at
                    or datetime.max.replace(tzinfo=UTC),
                    item[0].external_id,
                )
            )
            deferred_items.sort(key=lambda item: item[0].external_id)
            ordered_accepted = (
                existing_items + deferred_admitted_items + brand_new_items + deferred_items
            )
        persist_now = datetime.now(UTC)
        for posting, verified in ordered_accepted:
            normalized = normalize_posting(
                posting,
                company_fallback=source.display_name or source.tenant_key,
            )
            job = jobs.get(posting.external_id)
            occurrence = occurrences.get(posting.external_id)
            fresh = job is None
            if (job is None) != (occurrence is None) or (
                occurrence is not None and job is not None and occurrence.job_id != job.id
            ):
                counters.rejected += 1
                continue
            desc_hash = (
                hashlib.sha256(normalized.description_text.encode("utf-8")).digest()
                if normalized.description_text
                else None
            )
            new_hash = _content_hash(normalized, posting)
            if job is None and admission_plan is not None:
                decision = admission_plan.decision_for(
                    posting.external_id, is_existing=False
                )
                if not decision.admitted and not decision.identity_mismatch:
                    if decision.overflow:
                        # E-R02: beyond the record cap; counted as
                        # explicit overflow at finalize, no row.
                        counters.deferred_overflow += 1
                        continue
                    await record_deferred_posting(
                        session,
                        plan=admission_plan,
                        external_id=posting.external_id,
                        content_hash=new_hash,
                        description_hash=desc_hash,
                        fetch_run_id=run.id,
                        now=persist_now,
                    )
                    counters.admission_deferred += 1
                    continue
            if job is None or occurrence is None:
                hit = tombstone_hits.get(posting.external_id)
                if hit is not None and hit.closed_evicted is not None:
                    # Repost of an evicted identity: restore first_seen_at
                    # at INSERT (the guard trigger forbids UPDATE).
                    job = Job(
                        id=uuid4(),
                        origin_source_id=source.id,
                        origin_external_id=posting.external_id,
                        first_seen_at=hit.closed_evicted.first_seen_at,
                    )
                else:
                    job = Job(
                        id=uuid4(),
                        origin_source_id=source.id,
                        origin_external_id=posting.external_id,
                    )
                occurrence = JobOccurrence(
                    id=uuid4(), job=job, source_id=source.id, external_id=posting.external_id
                )
                session.add_all([job, occurrence])
                if hit is not None:
                    outcome_repost = await apply_tombstone_repost(
                        session,
                        job=job,
                        hit=hit,
                        canonical_by_cluster=rejoin_canonicals,
                        now=persist_now,
                        content_hash=new_hash,
                        description_hash=desc_hash,
                        fetch_run_id=run.id,
                    )
                    if outcome_repost.deferred_consumed:
                        counters.deferred_admitted += 1
                jobs[posting.external_id] = job
                occurrences[posting.external_id] = occurrence
            changed = fresh or job.content_hash != new_hash or job.status is not JobStatus.OPEN
            if not fresh and job.title != normalized.title:
                _event(
                    pending_events, run, job, occurrence, "title", job.title, normalized.title
                )
            if not fresh and job.company != normalized.company:
                _event(
                    pending_events,
                    run,
                    job,
                    occurrence,
                    "company",
                    job.company,
                    normalized.company,
                )
            if not fresh and job.description_hash != desc_hash:
                _event(
                    pending_events,
                    run,
                    job,
                    occurrence,
                    "description_hash",
                    job.description_hash.hex() if job.description_hash else None,
                    desc_hash.hex() if desc_hash else None,
                )
            if not fresh and job.location_raw != normalized.location_raw:
                _event(
                    pending_events,
                    run,
                    job,
                    occurrence,
                    "location_raw",
                    job.location_raw,
                    normalized.location_raw,
                )
            if not fresh and list(occurrence.apply_urls or []) != list(posting.apply_urls):
                _event(
                    pending_events,
                    run,
                    job,
                    occurrence,
                    "apply_urls",
                    json.dumps(list(occurrence.apply_urls or [])),
                    json.dumps(list(posting.apply_urls)),
                )
            prev_posted = job.posted_at.astimezone(UTC).isoformat() if job.posted_at else None
            new_posted = normalized.posted_at.isoformat() if normalized.posted_at else None
            if not fresh and prev_posted != new_posted:
                _event(
                    pending_events, run, job, occurrence, "posted_at", prev_posted, new_posted
                )
            if not fresh:
                # Normalized-field changes (salary, location components,
                # remote/employment) emit per-field events exactly as
                # the Greenhouse path does (E-R11).
                for audit_field in _NORMALIZED_AUDIT_FIELDS:
                    before = getattr(job, audit_field)
                    after = getattr(normalized, audit_field)
                    if after != before:
                        _event(
                            pending_events,
                            run,
                            job,
                            occurrence,
                            audit_field,
                            _audit_text(before),
                            _audit_text(after),
                        )
            if fresh or job.status is not JobStatus.OPEN:
                _event(
                    pending_events,
                    run,
                    job,
                    occurrence,
                    "status",
                    None if fresh else str(job.status),
                    "open",
                )
            if fresh:
                counters.new += 1
            elif changed:
                counters.updated += 1
            else:
                counters.unchanged += 1
            job.title = normalized.title
            job.company = normalized.company
            job.company_normalized = normalized.company_normalized
            job.city_raw = normalized.city_raw
            job.region_raw = normalized.region_raw
            job.country_code = normalized.country_code
            job.location_raw = normalized.location_raw
            job.remote_status = normalized.remote_status
            job.employment_type = normalized.employment_type
            job.salary_min = normalized.salary_min
            job.salary_max = normalized.salary_max
            job.salary_currency = normalized.salary_currency
            job.salary_period = normalized.salary_period
            job.salary_is_estimated = normalized.salary_is_estimated
            job.posted_at = normalized.posted_at
            job.description_hash = desc_hash
            job.content_hash = new_hash
            job.last_checked_at = persist_now
            if changed:
                job.last_changed_at = persist_now
            job.status = JobStatus.OPEN
            job.stale_since_at = None
            job.closure_evidence_kind = None
            job.closure_evidence_at = None
            occurrence.title_as_posted = posting.title
            occurrence.location_as_posted = posting.location_raw
            occurrence.source_url = posting.source_url
            occurrence.apply_urls = list(posting.apply_urls)
            occurrence.fetch_run_id = run.id
            occurrence.last_seen_at = persist_now
            occurrence.is_live = True
            if verified:
                occurrence.last_verified_at = persist_now
                occurrence.last_verification_status = VerificationStatus.OK
            touched.append(job)
        await session.flush()
        session.add_all(pending_events)
        pending_events.clear()
        await session.flush()

    # Discovered counts every distinct posting the listing presented:
    # accepted (seen) + rejected, across resumed segments.
    discovered_total = len(seen) + counters.rejected + rejected_before
    listing_complete = bool(
        exhausted
        and error_class is ErrorClass.NONE
        and closure_eligible(connector.completeness)
        and (total_expected is None or discovered_total == total_expected)
    )
    if (
        exhausted
        and error_class is ErrorClass.NONE
        and total_expected is not None
        and discovered_total != total_expected
    ):
        error_class = ErrorClass.PARSE
        error_detail = "listing total did not reconcile"

    if listing_complete:
        await load_existing()
        assert jobs is not None and occurrences is not None
        # Publish this run as complete evidence before consulting the
        # closure view (which requires a successful complete run started
        # after stale_since_at) — the same ordering the Greenhouse path
        # uses. With defer_finalize the outcome returns to NULL after
        # the closure phase so the worker's fenced finalize still owns it.
        run.listing_complete = True
        run.outcome = FetchOutcome.SUCCESS
        await session.flush()
        close_now = datetime.now(UTC)
        absent = [
            (jobs[k], o)
            for k, o in occurrences.items()
            if k not in seen and k in jobs and jobs[k].id == o.job_id and o.is_live
        ]
        for _, occurrence in absent:
            occurrence.is_live = False
        await session.flush()
        other_live = set(
            await session.scalars(
                select(JobOccurrence.job_id)
                .join(Job)
                .where(Job.origin_source_id == source.id, JobOccurrence.is_live.is_(True))
            )
        )
        absent_jobs = [(j, o) for j, o in absent if j.id not in other_live]
        for job, occurrence in absent_jobs:
            if job.status is JobStatus.OPEN:
                job.status = JobStatus.STALE
                job.stale_since_at = close_now
                job.last_changed_at = close_now
                counters.stale += 1
                _event(pending_events, run, job, occurrence, "status", "open", "stale")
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
        closable = [(j, o) for j, o in absent_jobs if j.id in candidates]
        # Also consider previously-staled jobs still absent (not in `absent`
        # because their occurrence was already non-live): they are closure
        # candidates too when the view admits them.
        stale_absent = [
            (jobs[k], o)
            for k, o in occurrences.items()
            if k not in seen
            and k in jobs
            and jobs[k].id == o.job_id
            and jobs[k].id in candidates
            and jobs[k].id not in other_live
            and all(jobs[k].id != j.id for j, _ in closable)
        ]
        closable.extend(stale_absent)
        threshold = max(10, math.ceil(0.5 * live_before))
        if len(closable) > threshold:
            # Mass-closure guard (C-4): only jobs already confirmed absent
            # by a previous consecutive complete run may close now; the
            # rest stay STALE until the next complete run confirms them.
            prev_complete_at = await session.scalar(
                select(func.max(FetchRun.started_at)).where(
                    FetchRun.source_id == source.id,
                    FetchRun.listing_complete.is_(True),
                    FetchRun.outcome == FetchOutcome.SUCCESS,
                    FetchRun.id != run.id,
                )
            )
            confirmed, deferred = [], []
            for job, occurrence in closable:
                if (
                    prev_complete_at is not None
                    and job.stale_since_at is not None
                    and prev_complete_at > job.stale_since_at
                ):
                    confirmed.append((job, occurrence))
                else:
                    deferred.append((job, occurrence))
            counters.closures_deferred = len(deferred)
            closable = confirmed
        for job, occurrence in closable:
            job.status = JobStatus.CLOSED
            job.closure_evidence_kind = ClosureEvidence.ABSENT_FROM_FULL_LISTING
            job.closure_evidence_at = close_now
            job.last_changed_at = close_now
            counters.closed += 1
            _event(pending_events, run, job, occurrence, "status", "stale", "closed")
        session.add_all(pending_events)
        pending_events.clear()
        await session.flush()

    if listing_complete:
        counters.deferred_expired += await expire_deferred_for_complete_listing(
            session,
            source_id=source.id,
            seen_external_ids=seen,
            refresh_tier=str(source.refresh_tier),
            now=datetime.now(UTC),
        )

    await _assign_dedup(session, touched)

    if admission_plan is not None:
        trued = await true_up_reservation(
            session,
            admission_plan,
            actual_new_jobs=counters.new,
            actual_new_occurrences=counters.new,
            actual_deferred=counters.admission_deferred,
            accepted_count=len(accepted),
            actual_deferred_overflow=counters.deferred_overflow,
        )
        if not trued:
            raise AdmissionFencedError(
                "admission reservation true-up fenced out", admission_plan
            )

    if error_class is not ErrorClass.NONE:
        outcome = (
            FetchOutcome.FAILURE
            if pages_fetched == 0 and counters.found == 0
            else FetchOutcome.PARTIAL
        )
    elif listing_complete or exhausted:
        outcome = FetchOutcome.SUCCESS
    else:
        outcome = FetchOutcome.PARTIAL
        error_class = ErrorClass.TRANSIENT
        error_detail = error_detail or "run budget exhausted; resumable"

    finished = datetime.now(UTC)
    if defer_finalize:
        # Undo the provisional outcome published for the closure view;
        # the worker's claim-fenced finalize requires outcome IS NULL.
        run.outcome = None
        run.finished_at = None
    else:
        run.outcome = outcome
        run.finished_at = finished
        run.duration_ms = int((time.monotonic() - started_mono) * 1000)
    run.error_class = error_class
    run.error_detail = error_detail
    run.http_status = http_status
    run.jobs_found = counters.found
    run.jobs_new = counters.new
    run.jobs_updated = counters.updated
    run.jobs_unchanged = counters.unchanged
    run.jobs_rejected = counters.rejected
    run.jobs_stale = counters.stale
    run.jobs_closed = counters.closed
    run.admission_deferred = counters.admission_deferred
    run.deferred_admitted = counters.deferred_admitted
    run.deferred_expired = counters.deferred_expired
    run.deferred_overflow = counters.deferred_overflow
    run.pages_fetched = pages_fetched
    run.pages_expected = pages_fetched if exhausted else None
    run.listing_complete = listing_complete
    await session.flush()

    return IngestionResult(
        fetch_run_id=run.id,
        outcome=outcome,
        listing_complete=listing_complete,
        jobs_found=counters.found,
        jobs_new=counters.new,
        jobs_updated=counters.updated,
        jobs_unchanged=counters.unchanged,
        jobs_rejected=counters.rejected,
        jobs_stale=counters.stale,
        jobs_closed=counters.closed,
        pages_fetched=pages_fetched,
        pages_expected=run.pages_expected,
        next_cursor=next_cursor,
        seen_external_ids=frozenset(seen),
        error_class=error_class,
        error_detail=error_detail,
        http_status=http_status,
        retry_after_seconds=retry_after,
        closures_deferred=counters.closures_deferred,
        detail_fetches=counters.detail_fetches,
        detail_attempted=detail_counters.attempted,
        detail_succeeded=detail_counters.succeeded,
        detail_failed=detail_counters.failed,
        detail_skipped=detail_counters.skipped,
        detail_deadline_deferred=detail_counters.deadline_deferred,
        admission_deferred=counters.admission_deferred,
        deferred_admitted=counters.deferred_admitted,
        deferred_expired=counters.deferred_expired,
        deferred_overflow=counters.deferred_overflow,
        accounting_stale=bool(admission_plan.accounting_stale) if admission_plan else False,
        admission_reservation_id=admission_plan.reservation_id if admission_plan else None,
        admission_persist_duration_ms=(
            admission_plan.persist_duration_ms if admission_plan else None
        ),
        admission_plan=admission_plan,
    )


async def ingest_dispatch(
    session: AsyncSession,
    *,
    source: Source,
    connector: Connector,
    tenant: Tenant | None = None,
    run: FetchRun | None = None,
    **kwargs: Any,
) -> IngestionResult:
    """Route greenhouse to its existing path; everything else to generic.

    The greenhouse branch reuses ``assess_greenhouse_listing`` +
    ``persist_greenhouse_posts`` with the caller's fetch run, so its
    validation/lifecycle behavior is exactly the existing module's.
    """
    if source.platform_key == "greenhouse":
        from jobindex.db.greenhouse_ingestion import (
            DETAIL_BUDGET,
            assess_greenhouse_listing,
            persist_greenhouse_posts,
        )

        deadline = kwargs.get("deadline")
        detail_counters = DetailCounters()
        if run is None:
            run = FetchRun(
                id=uuid4(),
                source_id=source.id,
                started_at=datetime.now(UTC),
                worker_id="greenhouse-ingestion",
                listing_complete=False,
            )
            # Added but not flushed: the listing assessment is HTTP-only
            # and must not open the database transaction (PERF-02).
            session.add(run)
        posts = await assess_greenhouse_listing(
            connector,  # type: ignore[arg-type]
            source,
            run,
            deadline=deadline,
            detail_budget=kwargs.get("detail_budget", DETAIL_BUDGET),
            counters=detail_counters,
        )
        admission_plan: AdmissionPlan | None = None
        admission_context = kwargs.get("admission_context")
        if run.listing_complete:
            if admission_context is not None and posts:
                admission_plan = await reserve_admission(
                    admission_context,
                    source_id=source.id,
                    fetch_run_id=run.id,
                    external_ids=list(posts.keys()),
                )
            await persist_greenhouse_posts(
                session,
                source,
                run,
                posts,
                datetime.now(UTC),
                admission_plan=admission_plan,
            )
        outcome = run.outcome or FetchOutcome.FAILURE
        if kwargs.get("defer_finalize"):
            # Leave outcome/finished_at for the worker's fenced finalize.
            run.outcome = None
            run.finished_at = None
        else:
            run.finished_at = datetime.now(UTC)
        await session.flush()
        return IngestionResult(
            fetch_run_id=run.id,
            outcome=outcome,
            listing_complete=bool(run.listing_complete),
            jobs_found=run.jobs_found,
            jobs_new=run.jobs_new,
            jobs_updated=run.jobs_updated,
            jobs_unchanged=run.jobs_unchanged,
            jobs_rejected=run.jobs_rejected,
            jobs_stale=run.jobs_stale,
            jobs_closed=run.jobs_closed,
            pages_fetched=run.pages_fetched or 0,
            pages_expected=run.pages_expected,
            next_cursor=None,
            seen_external_ids=frozenset(posts),
            error_class=run.error_class,
            error_detail=run.error_detail,
            http_status=run.http_status,
            retry_after_seconds=detail_counters.retry_after_seconds,
            detail_fetches=detail_counters.attempted,
            detail_attempted=detail_counters.attempted,
            detail_succeeded=detail_counters.succeeded,
            detail_failed=detail_counters.failed,
            detail_skipped=detail_counters.skipped,
            detail_deadline_deferred=detail_counters.deadline_deferred,
            admission_deferred=int(run.admission_deferred or 0),
            deferred_admitted=int(run.deferred_admitted or 0),
            deferred_expired=int(run.deferred_expired or 0),
            deferred_overflow=(
                int(
                    admission_plan.actual_deferred_overflow
                    if admission_plan.actual_deferred_overflow is not None
                    else admission_plan.deferred_overflow
                )
                if admission_plan else 0
            ),
            accounting_stale=bool(admission_plan.accounting_stale) if admission_plan else False,
            admission_reservation_id=admission_plan.reservation_id if admission_plan else None,
            admission_persist_duration_ms=(
                admission_plan.persist_duration_ms if admission_plan else None
            ),
            admission_plan=admission_plan,
        )
    return await ingest_listing(
        session, source=source, connector=connector, tenant=tenant, run=run, **kwargs
    )


__all__ = [
    "DEDUP_VERSION",
    "DEFAULT_DETAIL_BUDGET",
    "IngestionResult",
    "ingest_dispatch",
    "ingest_listing",
    "validate_posting",
]
