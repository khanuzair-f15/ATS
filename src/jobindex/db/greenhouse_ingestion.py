"""Explicit Greenhouse ingestion. No dispatcher imports this module."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from html import unescape
from urllib.parse import urlsplit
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
from jobindex.connectors.context import classify_error
from jobindex.connectors.greenhouse import (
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
from jobindex.db.models import ChangeEvent, FetchRun, Job, JobOccurrence, Source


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
) -> None:
    jobs = {
        j.origin_external_id: j
        for j in await session.scalars(
            select(Job)
            .where(Job.origin_source_id == source.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    occurrences = {
        o.external_id: o
        for o in await session.scalars(
            select(JobOccurrence)
            .where(JobOccurrence.source_id == source.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    events: list[tuple[Job, JobOccurrence, str, str | None, str | None]] = []
    for key, post in posts.items():
        job, occurrence = jobs.get(key), occurrences.get(key)
        fresh = job is None
        if (job is None) != (occurrence is None) or (
            occurrence is not None and job is not None and occurrence.job_id != job.id
        ):
            raise ValueError("Existing posting identities disagree")
        if job is None or occurrence is None:
            job = Job(id=uuid4(), origin_source_id=source.id, origin_external_id=key)
            occurrence = JobOccurrence(id=uuid4(), job=job, source_id=source.id, external_id=key)
            session.add_all([job, occurrence])
        company = post.company_name or source.display_name or source.tenant_key
        published = _published(post)
        fields = {
            "title": post.title,
            "company": company,
            "description_html": post.description_html,
            "location_raw": post.location_raw,
            "apply_urls": _json(post.apply_urls),
            "posted_at": published.isoformat() if published else None,
        }
        previous = {
            "title": job.title,
            "company": job.company,
            "description_html": job.description_html,
            "location_raw": job.location_raw,
            "apply_urls": _json(occurrence.apply_urls or []),
            "posted_at": job.posted_at.astimezone(UTC).isoformat() if job.posted_at else None,
        }
        changed = False
        if not fresh:
            for name, value in fields.items():
                if value != previous[name]:
                    events.append((job, occurrence, name, previous[name], value))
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
        job.title, job.company, job.company_normalized = post.title, company, company.casefold()
        job.description_html = post.description_html
        job.description_text = unescape(post.description_html.replace("<br>", "\n"))
        job.location_raw, job.posted_at = post.location_raw, published
        job.apply_host = urlsplit(post.apply_urls[0]).hostname if post.apply_urls else None
        job.content_hash = hashlib.sha256(_json(fields).encode()).digest()
        job.last_checked_at = now
        if changed:
            job.last_changed_at = now
        job.status, job.stale_since_at = JobStatus.OPEN, None
        job.closure_evidence_at, job.closure_evidence_kind = None, None
        occurrence.title_as_posted, occurrence.location_as_posted = post.title, post.location_raw
        occurrence.source_url, occurrence.apply_urls = post.source_url, list(post.apply_urls)
        occurrence.raw_payload = {"posting": post.raw, "listing": post.listing_raw}
        occurrence.fetch_run_id, occurrence.last_seen_at, occurrence.is_live = run.id, now, True

    missing = [
        (jobs[k], o)
        for k, o in occurrences.items()
        if k not in posts and k in jobs and jobs[k].id == o.job_id
    ]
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
    for job, occurrence in missing:
        if job.id in candidates and job.id not in other_live:
            job.status = JobStatus.CLOSED
            job.closure_evidence_kind = ClosureEvidence.ABSENT_FROM_FULL_LISTING
            job.closure_evidence_at = job.last_changed_at = now
            run.jobs_closed += 1
            events.append((job, occurrence, "status", "stale", "closed"))
    for job, occurrence, field, before, after in events:
        _event(session, run, job, occurrence, field, before, after)


async def assess_greenhouse_listing(
    connector: GreenhouseConnector, source: Source, run: FetchRun
) -> dict[str, GreenhousePosting]:
    """Fetch and validate one listing, filling run metrics without database access."""
    try:
        page = await connector.list_page(connector.context.config.tenant)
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
            return posts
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
) -> FetchRun:
    """Fetch and persist one independently authorized board. Caller commits the transaction.

    The strict default requires no caller-owned transaction so HTTP I/O cannot occur inside
    one. ``allow_caller_transaction`` exists only for legacy caller/session fixtures that
    intentionally own the outer transaction; it does not make P55 fully repaired.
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
            Source.enabled.is_(True),
            Source.health.not_in((SourceHealth.DISABLED, SourceHealth.OPEN)),
            or_(Source.backoff_until.is_(None), Source.backoff_until <= func.now()),
            Source.tenant_status == TenantStatus.VALIDATED,
            literal_column("claimed_task_token").is_(None),
        )
        .execution_options(populate_existing=True)
    )

    bind = session.bind
    snapshot_engine: AsyncEngine | None = None
    if isinstance(bind, AsyncEngine):
        snapshot_engine = bind
    elif isinstance(bind, AsyncConnection):
        snapshot_engine = bind.engine

    # Capture an immutable scalar snapshot before any rollback / session close.
    # The ORM object expires once its session rolls back or closes, and later
    # detached attribute access raises DetachedInstanceError (defect at
    # greenhouse_ingestion.py:363/369).
    snapshot: tuple[UUID, str, str] | None = None
    if snapshot_engine is not None:
        snapshot_sessions = async_sessionmaker(
            snapshot_engine,
            expire_on_commit=False,
        )
        async with snapshot_sessions() as snapshot_session:
            source = await snapshot_session.scalar(source_query)
            if source is not None:
                snapshot = (source.id, source.tenant_key, source.entry_url)
            await snapshot_session.rollback()
    else:
        source = await session.scalar(source_query)
        if source is not None:
            snapshot = (source.id, source.tenant_key, source.entry_url)
        await session.rollback()
    if snapshot is None:
        raise ValueError("Source unavailable, ineligible or owned by another worker")

    config = connector.context.config
    tenant = config.tenant
    source_id, tenant_key, entry_url = snapshot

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

    # Load a live Source in the caller session for HTTP-driven ingestion. The
    # snapshot ORM object is detached after rollback and must not be used here.
    source = await session.scalar(source_query)
    if source is None:
        raise ValueError("Source unavailable, ineligible or owned by another worker")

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
    )

    posts = await assess_greenhouse_listing(connector, source, run)

    async with session.begin_nested():
        source = await session.scalar(
            select(Source)
            .where(
                Source.id == source_id,
                Source.platform_key == PLATFORM,
                Source.connector == PLATFORM,
                Source.enabled.is_(True),
                Source.health.not_in((SourceHealth.DISABLED, SourceHealth.OPEN)),
                or_(Source.backoff_until.is_(None), Source.backoff_until <= func.now()),
                Source.tenant_status == TenantStatus.VALIDATED,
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
            await persist_greenhouse_posts(session, source, run, posts, datetime.now(UTC))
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
