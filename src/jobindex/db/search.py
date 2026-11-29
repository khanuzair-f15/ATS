"""Repository-level read operations for the public search path.

All queries are parameterized (no string interpolation of user input). The search
path uses the independent read-only search session and never touches the operational
extraction tables beyond the public projections they support.

Starts from the existing schema and indexes; creates no migrations. Potential
query-performance limitations (approved-field-only keyword search, raw location
matching at 500k rows) are identified for later measurement in S4-D.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Float,
    and_,
    bindparam,
    cast,
    exists,
    func,
    null,
    or_,
    select,
    text,
    true,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, load_only

from jobindex.db.enums import SalaryPeriod as DBSalaryPeriod
from jobindex.db.models import Job, JobOccurrence, Platform, Source
from jobindex.db.publication_policy import PublicationPolicy
from jobindex.db.url_security import (
    SourceUrlPolicy,
    validate_application_urls,
    validate_source_url,
)

# Trigram similarity floor for the company fallback (ADR 0004).
COMPANY_TRIGRAM_FLOOR = 0.6

# Execution budget for URL-aware pagination.
#
# The keyset scan proceeds in bounded batches. When invalid URLs remove jobs
# from a page, scanning continues into the next batch. If the budget is
# exhausted before the page can be filled and completion confirmed, the caller
# must return a temporary service failure (503) rather than falsely reporting
# that the result set is complete.
MAX_PAGINATION_BATCHES = 10


class SearchServiceUnavailable(RuntimeError):
    """Raised when URL-aware pagination exhausts its execution budget.

    The route layer maps this to HTTP 503 Service Unavailable. Failing closed
    is required: never return a null next_cursor when additional eligible
    results may exist.
    """


# ---------------------------------------------------------------------------
# Domain rows returned by the repository
# ---------------------------------------------------------------------------


@dataclass
class JobRow:
    id: UUID
    title: str
    company: str
    company_normalized: str | None
    city_raw: str | None
    region_raw: str | None
    country_code: str | None
    location_raw: str | None
    remote_status: str
    employment_type: str
    salary_min: Decimal | None
    salary_max: Decimal | None
    salary_currency: str | None
    salary_period: str
    salary_is_estimated: bool
    posted_at: datetime | None
    first_seen_at: datetime
    sort_at: datetime
    origin_source_id: UUID
    is_canonical: bool
    status: str
    rank: str | None = None  # lossless relevance rank string; None for newest sort


@dataclass
class OccurrenceRow:
    id: UUID
    job_id: UUID
    source_id: UUID
    source_key: str
    platform_key: str
    platform_display_name: str
    employer_display_name: str | None
    source_url: str | None
    apply_url: str | None
    apply_urls: list[str]
    title_as_posted: str
    location_as_posted: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    is_live: bool
    url_valid: bool = True  # False when URL failed source-specific validation


@dataclass
class SourceRow:
    source_key: str
    platform_key: str
    platform_display_name: str
    employer_display_name: str | None
    original_source_url: str | None
    primary_apply_url: str | None
    live_occurrence_count: int | None = None  # None = omitted (not fabricated)


# Columns the search_reader role is permitted to read. Search queries must
# select ONLY these columns; full ORM entity selection would request forbidden
# columns (description_text, salary_raw, content_hash, search_tsv, raw_payload,
# ...) and fail with a PostgreSQL permission error under the restricted search
# role. JobRow reads exactly this set, so nothing else is ever accessed.
_SEARCH_JOB_COLUMNS = [
    Job.id,
    Job.title,
    Job.company,
    Job.company_normalized,
    Job.city_raw,
    Job.region_raw,
    Job.country_code,
    Job.location_raw,
    Job.remote_status,
    Job.employment_type,
    Job.salary_min,
    Job.salary_max,
    Job.salary_currency,
    Job.salary_period,
    Job.salary_is_estimated,
    Job.posted_at,
    Job.first_seen_at,
    Job.sort_at,
    Job.origin_source_id,
    Job.is_canonical,
    Job.status,
]

# Columns the search_reader role is permitted to read on job_occurrence.
# Forbidden columns (fetch_run_id, external_id, salary_raw_as_posted,
# raw_payload_ref, raw_payload, last_verified_at, last_verification_status)
# are never selected.
_SEARCH_OCCURRENCE_COLUMNS = [
    JobOccurrence.id,
    JobOccurrence.job_id,
    JobOccurrence.source_id,
    JobOccurrence.source_url,
    JobOccurrence.apply_urls,
    JobOccurrence.apply_url,
    JobOccurrence.title_as_posted,
    JobOccurrence.location_as_posted,
    JobOccurrence.first_seen_at,
    JobOccurrence.last_seen_at,
    JobOccurrence.is_live,
]


@dataclass
class SearchResult:
    jobs: list[JobRow]
    next_cursor_payload: dict[str, Any] | None
    total_returned: int


# ---------------------------------------------------------------------------
# Visibility predicate (shared by listing and detail)
# ---------------------------------------------------------------------------


def _source_key_expr() -> Any:
    # Escape the platform segment before adding the first literal separator.
    platform = func.replace(func.replace(Source.platform_key, "%", "%25"), "-", "%2D")
    return func.concat(platform, "-", Source.tenant_key)


def source_key_for(platform: str, tenant: str) -> str:
    return platform.replace("%", "%25").replace("-", "%2D") + "-" + tenant


def _member_condition(member: Any) -> Any:
    return or_(member.id == Job.id, member.cluster_id == Job.cluster_id)


_SOURCE_PROJECTION = load_only(Source.id, Source.platform_key, Source.tenant_key,
                               Source.display_name, Source.entry_url, raiseload=True)
_PLATFORM_PROJECTION = load_only(Platform.key, Platform.display_name, raiseload=True)


def visibility_where(approved_source_keys: list[str]) -> Any:
    """Shared visibility predicate for listing and detail operations.

    A canonical job is publicly visible only when:
    - job.status = 'open' and job.is_canonical = true (designated canonical identity;
      unclustered canonical jobs with cluster_id IS NULL still qualify)
    - the canonical origin source independently satisfies the publication policy
    - at least one eligible live occurrence exists with an approved application URL
      (eligible application URL exists before the job is selected for pagination)
    - synthetic validation records excluded (their source is not approved)
    """
    if not approved_source_keys:
        # Deny by default: nothing is visible.
        return text("1 = 0")

    approved = tuple(approved_source_keys)
    source_key = _source_key_expr()

    # Canonical origin independently approved.
    origin_approved = exists(
        select(Source.id).correlate(Job).where(
            and_(
                Source.id == Job.origin_source_id,
                source_key.in_(approved),
            )
        )
    )

    # At least one eligible live occurrence with a non-null primary apply URL.
    # URL host/policy validation is applied in the repository layer after fetch;
    # the SQL predicate ensures a URL is present before pagination selection.
    # Source must be joined so the source-key approval check is correlated
    # against JobOccurrence.source_id (avoids a cartesian product between
    # source and job_occurrence).
    member = aliased(Job)
    live_occurrence = exists(
        select(JobOccurrence.id).correlate(Job)
        .join(member, member.id == JobOccurrence.job_id)
        .join(Source, JobOccurrence.source_id == Source.id)
        .where(
            and_(
                _member_condition(member),
                JobOccurrence.is_live.is_(True),
                JobOccurrence.apply_urls[1].is_not(None),
                _occurrence_source_approved_expr(approved),
            )
        )
    )

    return and_(
        Job.status == "open",
        Job.is_canonical.is_(True),
        origin_approved,
        live_occurrence,
    )


def _occurrence_source_approved_expr(approved: tuple[str, ...]) -> Any:
    source_key = _source_key_expr()
    return source_key.in_(approved)


# ---------------------------------------------------------------------------
# Keyword search over approved fields only
# ---------------------------------------------------------------------------


def _approved_text_expression() -> Any:
    """tsvector input over approved indexed fields only (no description_text)."""
    return func.concat(
        func.coalesce(Job.title, ""),
        " ",
        func.coalesce(Job.company, ""),
        " ",
        func.coalesce(Job.company_normalized, ""),
        " ",
        func.coalesce(Job.city_raw, ""),
        " ",
        func.coalesce(Job.region_raw, ""),
        " ",
        func.coalesce(Job.country_code, ""),
        " ",
        func.coalesce(Job.location_raw, ""),
    )


def _keyword_condition(q: str) -> Any:
    """Parameterized keyword match over approved fields only.

    Combines the stored approved-field tsvector (`search_tsv_approved`, which
    excludes description_text) with plainto_tsquery, plus pg_trgm similarity on
    raw location and company. The stored vector is indexed by
    `job_search_tsv_approved_gin`, so the `@@` match can use a GIN index scan
    instead of recomputing to_tsvector per candidate (P08/P22).
    """
    tsquery = func.plainto_tsquery("english", q)
    fts_match = Job.search_tsv_approved.op("@@")(tsquery)
    location_trigram = Job.location_raw.op("%")(q)
    company_trigram = Job.company.op("%")(q)
    return or_(fts_match, location_trigram, company_trigram)


# ---------------------------------------------------------------------------
# Filter builders
# ---------------------------------------------------------------------------


def _salary_condition(
    salary_min: Decimal | None,
    salary_currency: str | None,
    salary_period: DBSalaryPeriod | None,
) -> Any:
    """Salary-floor condition: matching currency and period only, non-estimated.

    Unknown salary (salary_min NULL) never matches. Estimated salaries excluded.
    No FX conversion or annualization.
    """
    if salary_min is None or salary_currency is None or salary_period is None:
        return text("1 = 1")
    return and_(
        Job.salary_currency == salary_currency,
        Job.salary_period == salary_period.value,
        Job.salary_min.is_not(None),
        Job.salary_is_estimated.is_(False),
        Job.salary_min >= salary_min,
    )


def _platform_condition(platform: str | None, approved: list[str]) -> Any:
    """Filter jobs by platform through eligible secondary occurrences.

    A job matches when at least one approved live occurrence on the given
    platform exists. Uses EXISTS to avoid duplicate canonical rows from the
    occurrence join.
    """
    if not platform:
        return text("1 = 1")
    member = aliased(Job)
    return exists(
        select(JobOccurrence.id).correlate(Job)
        .join(member, member.id == JobOccurrence.job_id)
        .join(Source, JobOccurrence.source_id == Source.id)
        .where(
            and_(
                _member_condition(member),
                JobOccurrence.is_live.is_(True),
                Source.platform_key == platform,
                _occurrence_source_approved_expr(tuple(approved)),
            )
        )
    )


# ---------------------------------------------------------------------------
# Keyset boundary helpers for URL-aware pagination
# ---------------------------------------------------------------------------


def _keyset_of(job: Any, rank_value: Any) -> tuple[Any, ...]:
    """The keyset tuple for a candidate row (for advancing the scan boundary)."""
    if hasattr(job, "sort_at"):
        sort_value = job.sort_at
        id_value = job.id
    else:
        sort_value = job[0].sort_at
        id_value = job[0].id
    if rank_value is not None:
        return (rank_value, sort_value, id_value)
    return (sort_value, id_value)


async def _fetch_candidate_batch(
    session: AsyncSession,
    *,
    conditions: list[Any],
    order_by: list[Any],
    rank_expr: Any,
    sort: str,
    after: tuple[Any, ...] | None,
    batch_size: int,
    exec_params: dict[str, Any],
) -> list[Any]:
    """Fetch one bounded batch of candidate (Job, rank) rows after `after`.

    `after` is a keyset tuple to resume scanning from. Returns SQLAlchemy rows
    where each row is (Job, rank_value).
    """
    # Restrict to search_reader-permitted columns so the restricted search role
    # can execute the query without a PostgreSQL permission error on forbidden
    # columns (e.g. description_text, content_hash, search_tsv).
    # For newest sort, rank_expr is None; use a NULL placeholder so the row
    # shape stays consistent (Job, rank_or_None).
    rank_select = (
        rank_expr.label("search_rank")
        if rank_expr is not None
        else null().label("search_rank")
    )
    stmt = (
        select(Job, rank_select)
        .options(load_only(*_SEARCH_JOB_COLUMNS))
        .where(true() if not conditions else and_(*conditions))
    )

    if after is not None:
        if sort == "relevance" and len(after) == 3:
            last_rank, last_sort_at, last_id = after
            rank_cursor_param = cast(bindparam("last_rank"), Float())
            stmt = stmt.where(
                or_(
                    rank_expr < rank_cursor_param,
                    and_(
                        rank_expr == rank_cursor_param,
                        Job.sort_at < last_sort_at,
                    ),
                    and_(
                        rank_expr == rank_cursor_param,
                        Job.sort_at == last_sort_at,
                        Job.id < last_id,
                    ),
                )
            )
            exec_params["last_rank"] = float(last_rank)
        else:
            last_sort_at, last_id = after
            stmt = stmt.where(
                or_(
                    Job.sort_at < last_sort_at,
                    and_(Job.sort_at == last_sort_at, Job.id < last_id),
                )
            )

    stmt = stmt.order_by(*order_by).limit(batch_size)
    result = await session.execute(stmt, exec_params)
    return list(result.all())


# ---------------------------------------------------------------------------
# Repository operations
# ---------------------------------------------------------------------------


async def search_canonical_jobs(
    session: AsyncSession,
    *,
    policy: PublicationPolicy,
    q: str | None = None,
    company: str | None = None,
    location: str | None = None,
    platform: str | None = None,
    remote: str | None = None,
    employment_type: str | None = None,
    salary_min: Decimal | None = None,
    salary_currency: str | None = None,
    salary_period: DBSalaryPeriod | None = None,
    posted_after: datetime | None = None,
    status: str | None = None,
    sort: str = "newest",
    limit: int = 20,
    last_sort_at: datetime | None = None,
    last_id: UUID | None = None,
    last_rank: str | None = None,
    company_mode: str = "exact",
    url_policies: dict[str, SourceUrlPolicy] | None = None,
) -> SearchResult:
    """Search open canonical jobs with keyset pagination.

    Pages canonical job IDs before hydrating occurrences to avoid over-fetching
    and to keep the keyset boundary on the canonical job set.

    The complete relevance keyset boundary (rank, sort_at, id) is applied when
    sort=relevance; newest uses (sort_at, id). The rank is computed by the
    database and preserved losslessly as a string in the cursor payload.
    """
    approved = list(policy.approved_keys)
    conditions = [visibility_where(approved)]

    if q:
        conditions.append(_keyword_condition(q))
    if company:
        normalized = company.strip()
        if company_mode == "exact":
            conditions.append(Job.company_normalized == normalized)
        else:
            conditions.append(
                or_(
                    Job.company_normalized == normalized,
                    func.similarity(Job.company_normalized, normalized)
                    >= COMPANY_TRIGRAM_FLOOR,
                )
            )
    if location:
        conditions.append(
            or_(
                func.similarity(func.coalesce(Job.city_raw, ""), location)
                >= COMPANY_TRIGRAM_FLOOR,
                func.similarity(func.coalesce(Job.region_raw, ""), location)
                >= COMPANY_TRIGRAM_FLOOR,
                func.similarity(func.coalesce(Job.country_code, ""), location)
                >= COMPANY_TRIGRAM_FLOOR,
                Job.location_raw.op("%")(location),
            )
        )
    if platform:
        conditions.append(_platform_condition(platform, approved))
    if remote:
        conditions.append(Job.remote_status == remote)
    if employment_type:
        conditions.append(Job.employment_type == employment_type)
    if salary_min is not None:
        conditions.append(
            _salary_condition(salary_min, salary_currency, salary_period)
        )
    if posted_after is not None:
        conditions.append(Job.posted_at >= posted_after)
    if status:
        conditions.append(Job.status == status)

    # Relevance rank expression (computed by the database; used for ordering
    # and for the complete keyset boundary). The identical expression is used
    # for ordering, the keyset boundary, and the returned rank value.
    rank_label = "search_rank"
    if sort == "relevance":
        assert q is not None
        rank_expr = func.ts_rank_cd(
            Job.search_tsv_approved,
            func.plainto_tsquery("english", q),
        ).label(rank_label)
        order_by = [
            rank_expr.desc(),
            Job.sort_at.desc(),
            Job.id.desc(),
        ]
    else:
        rank_expr = None
        order_by = [Job.sort_at.desc(), Job.id.desc()]

    # URL-aware pagination in bounded batches.
    #
    # Invalid URLs remove jobs after candidate selection, so a single
    # limit+1 fetch is not sufficient to guarantee a full page of eligible
    # jobs. We scan ordered candidates in bounded batches, hydrate and
    # validate each, and keep scanning until the page is filled, candidates
    # are exhausted, or the execution budget is spent.
    eligible: list[JobRow] = []
    batches_used = 0
    batch_size = limit + 1
    candidates_exhausted = False

    exec_params: dict[str, Any] = {}

    # Reconstruct the resume keyset from the cursor values (newest: sort_at/id;
    # relevance: rank/sort_at/id). Scanning resumes strictly after this point.
    last_keyset: tuple[Any, ...] | None = None
    if last_sort_at is not None and last_id is not None:
        if sort == "relevance" and last_rank is not None:
            last_keyset = (last_rank, last_sort_at, last_id)
        else:
            last_keyset = (last_sort_at, last_id)

    while not candidates_exhausted and batches_used < MAX_PAGINATION_BATCHES:
        batches_used += 1

        batch = await _fetch_candidate_batch(
            session,
            conditions=conditions,
            order_by=order_by,
            rank_expr=rank_expr,
            sort=sort,
            after=last_keyset,
            batch_size=batch_size,
            exec_params=exec_params,
        )

        if not batch:
            candidates_exhausted = True
            break

        # Advance the scan boundary to the last candidate examined in this
        # batch so the next batch continues from here (never re-examines).
        last_batch = batch[-1]
        last_job = last_batch[0]
        last_rank_value = (
            str(last_batch[1]) if last_batch[1] is not None else None
        )
        last_keyset = _keyset_of(last_job, last_rank_value)

        # A short batch means there are no more candidates beyond this one.
        if len(batch) < batch_size:
            candidates_exhausted = True

        # Hydrate and validate each candidate in order, collecting eligible
        # jobs until the page is full.
        job_ids = [row[0].id for row in batch]
        occurrences_map = await get_occurrences_for_jobs(
            session,
            policy=policy,
            job_ids=job_ids,
            url_policies=url_policies or {},
        )

        for db_row in batch:
            job: Job = db_row[0]
            rank_value: str | None = (
                str(db_row[1]) if db_row[1] is not None else None
            )
            occs = occurrences_map.get(job.id, [])
            valid_occs = [o for o in occs if o.is_live and o.url_valid
                          and (platform is None or o.platform_key == platform)]
            if not valid_occs:
                # No eligible application URL — skip this candidate, keep
                # scanning the ordered candidates.
                continue
            eligible.append(
                JobRow(
                    id=job.id,
                    title=job.title,
                    company=job.company,
                    company_normalized=job.company_normalized,
                    city_raw=job.city_raw,
                    region_raw=job.region_raw,
                    country_code=job.country_code,
                    location_raw=job.location_raw,
                    remote_status=job.remote_status.value,
                    employment_type=job.employment_type.value,
                    salary_min=job.salary_min,
                    salary_max=job.salary_max,
                    salary_currency=job.salary_currency,
                    salary_period=job.salary_period.value,
                    salary_is_estimated=job.salary_is_estimated,
                    posted_at=job.posted_at,
                    first_seen_at=job.first_seen_at,
                    sort_at=job.sort_at,
                    origin_source_id=job.origin_source_id,
                    is_canonical=job.is_canonical,
                    status=job.status.value,
                    rank=rank_value,
                )
            )
            if len(eligible) > limit:
                break

        if len(eligible) > limit:
            break

    # Decide completion and the next cursor.
    #
    # has_next is True only when the page is full AND there may be more
    # eligible candidates beyond the last returned job. Candidates remain
    # unexamined only when the last batch was full (batch_size rows fetched);
    # a short batch means candidates are exhausted. Never return a null
    # next_cursor when additional eligible results may exist.
    has_next = len(eligible) > limit

    # Budget exhausted without being able to confirm completion: fail closed
    # with a temporary service failure rather than falsely reporting completion.
    if (
        batches_used >= MAX_PAGINATION_BATCHES
        and not candidates_exhausted
        and not has_next
    ):
        raise SearchServiceUnavailable(
            "search pagination execution budget exhausted; unable to confirm result completeness"
        )

    eligible = eligible[:limit]
    total_returned = len(eligible)

    next_payload = None
    if has_next and eligible:
        last = eligible[-1]
        next_payload = {
            "sort_at": last.sort_at.isoformat(),
            "id": str(last.id),
        }
        if sort == "relevance" and last.rank is not None:
            next_payload["rank"] = last.rank

    return SearchResult(
        jobs=eligible,
        next_cursor_payload=next_payload,
        total_returned=total_returned,
    )


async def get_canonical_job(
    session: AsyncSession,
    *,
    policy: PublicationPolicy,
    job_id: UUID,
) -> JobRow | None:
    """Retrieve one visible canonical job by id (shared visibility predicate)."""
    approved = list(policy.approved_keys)
    stmt = (
        select(Job)
        .options(load_only(*_SEARCH_JOB_COLUMNS))
        .where(
            and_(
                Job.id == job_id,
                visibility_where(approved),
            )
        )
    )
    result = await session.execute(stmt)
    row = result.scalar_one_or_none()
    if row is None:
        return None
    return _job_row(row)


async def get_occurrences_for_jobs(
    session: AsyncSession,
    *,
    policy: PublicationPolicy,
    job_ids: list[UUID],
    url_policies: dict[str, SourceUrlPolicy] | None = None,
) -> dict[UUID, list[OccurrenceRow]]:
    """Retrieve approved occurrences for the given jobs, across cluster members.

    Every occurrence is independently allowlisted against the publication policy;
    synthetic validation records are excluded because their source is not approved.
    Source-specific URL security is applied: occurrences whose source URL or
    application URLs fail validation are marked url_valid=False.
    """
    if not job_ids:
        return {}

    approved = list(policy.approved_keys)
    if not approved:
        return {jid: [] for jid in job_ids}

    url_policies = url_policies or {}

    member = aliased(Job)
    stmt = (
        select(Job.id, JobOccurrence, Source, Platform)
        .select_from(Job).join(member, _member_condition(member))
        .join(JobOccurrence, JobOccurrence.job_id == member.id)
        .options(load_only(*_SEARCH_OCCURRENCE_COLUMNS), _SOURCE_PROJECTION, _PLATFORM_PROJECTION)
        .join(Source, JobOccurrence.source_id == Source.id)
        .join(Platform, Source.platform_key == Platform.key)
        .where(
            and_(
                Job.id.in_(job_ids),
                visibility_where(approved),
                _occurrence_source_approved_expr(tuple(approved)),
            )
        )
        .order_by(Job.id, (JobOccurrence.source_id == Job.origin_source_id).desc(),
                  JobOccurrence.first_seen_at, JobOccurrence.id)
    )
    result = await session.execute(stmt)
    grouped: dict[UUID, list[OccurrenceRow]] = {jid: [] for jid in job_ids}
    for canonical_id, occurrence, source, platform_row in result.all():
        source_key = source_key_for(source.platform_key, source.tenant_key)
        policy_for_source = url_policies.get(source_key)

        # Validate source URL and application URLs against the source policy.
        source_url_valid = True
        apply_urls_valid: list[str] = []
        if policy_for_source is not None:
            source_url_valid = (
                validate_source_url(occurrence.source_url, policy=policy_for_source)
                is not None
            )
            apply_urls_valid = validate_application_urls(
                list(occurrence.apply_urls or []), policy=policy_for_source
            )
        else:
            # No URL policy registered -> no approved URLs -> occurrence not valid.
            source_url_valid = False

        url_valid = source_url_valid and len(apply_urls_valid) > 0

        grouped[canonical_id].append(
            OccurrenceRow(
                id=occurrence.id,
                job_id=occurrence.job_id,
                source_id=occurrence.source_id,
                source_key=source_key,
                platform_key=source.platform_key,
                platform_display_name=platform_row.display_name,
                employer_display_name=source.display_name,
                source_url=occurrence.source_url if source_url_valid else None,
                apply_url=(apply_urls_valid[0] if apply_urls_valid else None),
                apply_urls=apply_urls_valid,
                title_as_posted=occurrence.title_as_posted,
                location_as_posted=occurrence.location_as_posted,
                first_seen_at=occurrence.first_seen_at,
                last_seen_at=occurrence.last_seen_at,
                is_live=occurrence.is_live,
                url_valid=url_valid,
            )
        )
    return grouped


async def count_live_occurrences_for_sources(
    session: AsyncSession,
    *,
    policy: PublicationPolicy,
    source_keys: list[str],
) -> dict[str, int]:
    """Count eligible live occurrences per approved source key.

    Bounded COUNT query; returns 0 for sources with no eligible occurrences.
    Used for live_occurrence_count (never fabricated).
    """
    if not source_keys:
        return {}

    approved = list(policy.approved_keys)
    if not approved:
        return {key: 0 for key in source_keys}

    # Only count sources that are both requested and approved.
    requested_approved = [k for k in source_keys if k in approved]
    if not requested_approved:
        return {key: 0 for key in source_keys}

    stmt = (
        select(
            _source_key_expr().label("source_key"),
            func.count(JobOccurrence.id).label("cnt"),
        )
        .join(JobOccurrence, JobOccurrence.source_id == Source.id)
        .where(
            and_(
                JobOccurrence.is_live.is_(True),
                JobOccurrence.apply_urls[1].is_not(None),
                _source_key_expr().in_(requested_approved),
            )
        )
        .group_by("source_key")
    )
    result = await session.execute(stmt)
    counts = {key: 0 for key in source_keys}
    for source_key, cnt in result.all():
        counts[source_key] = int(cnt)
    return counts


async def list_approved_sources(
    session: AsyncSession,
    *,
    policy: PublicationPolicy,
    platform: str | None = None,
    limit: int = 20,
    last_source_key: str | None = None,
    url_policies: dict[str, SourceUrlPolicy] | None = None,
) -> tuple[list[SourceRow], bool]:
    """List approved sources in stable order by source key ASC.

    Has-next detected by fetching limit + 1.
    live_occurrence_count is omitted (None): accurate per-source counts require
    source-specific URL eligibility evaluation, which is expensive; omission is
    preferred over an inaccurate count derived from `apply_urls[1] IS NOT NULL`
    alone (that condition does not prove URL eligibility).
    """
    approved = list(policy.approved_keys)
    if not approved:
        return [], False

    source_key = _source_key_expr()
    conditions = [source_key.in_(tuple(approved))]
    if platform:
        conditions.append(Source.platform_key == platform)
    if last_source_key:
        conditions.append(source_key > last_source_key)

    if not url_policies:
        return [], False
    member = aliased(Job)
    candidates = (select(Source, Platform, JobOccurrence.source_url, JobOccurrence.apply_urls)
                  .select_from(Source).join(Platform, Source.platform_key == Platform.key)
                  .join(JobOccurrence, JobOccurrence.source_id == Source.id)
                  .join(member, member.id == JobOccurrence.job_id)
                  .join(Job, _member_condition(member))
                  .options(_SOURCE_PROJECTION, _PLATFORM_PROJECTION)
                  .where(*conditions, JobOccurrence.is_live.is_(True), visibility_where(approved))
                  .order_by(source_key, JobOccurrence.first_seen_at, JobOccurrence.id))
    sources: list[SourceRow] = []
    stream = await session.stream(candidates.execution_options(yield_per=64))
    try:
        async for source, platform_row, occurrence_url, links in stream:
            key = source_key_for(source.platform_key, source.tenant_key)
            if sources and key == sources[-1].source_key:
                continue
            rules = url_policies.get(key)
            if rules is None or not validate_source_url(source.entry_url, policy=rules):
                continue
            if not validate_source_url(occurrence_url, policy=rules):
                continue
            safe = validate_application_urls(list(links or []), policy=rules)
            if safe:
                sources.append(SourceRow(key, source.platform_key, platform_row.display_name,
                                         source.display_name, source.entry_url, safe[0]))
                if len(sources) > limit:
                    break
    finally:
        await stream.close()
    return sources[:limit], len(sources) > limit


async def get_source_attribution(
    session: AsyncSession, *, policy: PublicationPolicy, source_key: str,
    url_policies: dict[str, SourceUrlPolicy] | None = None,
) -> SourceRow | None:
    if source_key not in policy.approved_keys:
        return None
    rows, _ = await list_approved_sources(
        session, policy=policy, url_policies=url_policies, limit=len(policy.approved_keys)
    )
    return next((row for row in rows if row.source_key == source_key), None)


async def published_platform_count(session: AsyncSession, policy: PublicationPolicy) -> int:
    if not policy.approved_keys:
        return 0
    from jobindex.platforms import PLATFORMS

    count = await session.scalar(select(func.count(func.distinct(Source.platform_key))).where(
        _source_key_expr().in_(policy.approved_keys),
        Source.platform_key.in_([p.key for p in PLATFORMS]),
    ))
    return int(count or 0)


def _job_row(job: Job) -> JobRow:
    return JobRow(
        id=job.id,
        title=job.title,
        company=job.company,
        company_normalized=job.company_normalized,
        city_raw=job.city_raw,
        region_raw=job.region_raw,
        country_code=job.country_code,
        location_raw=job.location_raw,
        remote_status=job.remote_status.value,
        employment_type=job.employment_type.value,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        salary_period=job.salary_period.value,
        salary_is_estimated=job.salary_is_estimated,
        posted_at=job.posted_at,
        first_seen_at=job.first_seen_at,
        sort_at=job.sort_at,
        origin_source_id=job.origin_source_id,
        is_canonical=job.is_canonical,
        status=job.status.value,
        rank=None,
    )
