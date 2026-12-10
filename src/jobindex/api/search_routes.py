"""Public search API routes: GET /v1/jobs, /v1/jobs/{id}, /v1/sources, /v1/coverage.

Strictly follows the committed OpenAPI contract in docs/openapi.yaml and ADR 0006.
All responses use strict public projections (additionalProperties: false); no
private fields, internal UUIDs, original descriptions, HTML, raw payloads or
operational metadata are exposed.

Rate limiting is applied to all four endpoints. Production enforcement across
serverless instances requires a shared backend (not implemented here; reported
as a dependency in the API README).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, TypedDict, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Path, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.api.errors import (
    BadRequestError,
    NotFoundError,
    SearchRoute,
    ServiceUnavailableError,
    TooManyRequestsError,
    UnprocessableError,
    install_error_handlers,
)
from jobindex.api.rate_limit import RateLimiter, get_rate_limiter
from jobindex.api.search_cursor import (
    CursorError,
    _fingerprint,
    decode_cursor,
    encode_cursor,
)
from jobindex.api.search_models import (
    CoverageReport,
    Job,
    JobDetail,
    JobOccurrence,
    JobPage,
    Location,
    Salary,
    SalaryDomain,
    SearchParams,
    Source,
    SourceAttribution,
    SourceList,
    SourceParams,
)
from jobindex.db.enums import (
    EmploymentType as DBEmploymentType,
)
from jobindex.db.enums import (
    RemoteStatus as DBRemoteStatus,
)
from jobindex.db.enums import (
    SalaryPeriod as DBSalaryPeriod,
)
from jobindex.db.publication_policy import PublicationPolicy
from jobindex.db.publication_recording import (
    PublicationPolicyUnavailableError,
    load_effective_policy,
)
from jobindex.db.search import (
    OccurrenceRow,
    SearchResult,
    build_source_url_policies,
    get_canonical_job,
    get_occurrences_for_jobs,
    list_approved_sources,
    published_platform_count,
    resolve_approved_sources,
    resolve_url_policies,
    search_canonical_jobs,
)
from jobindex.db.search_session import get_search_session, run_readonly_with_retry
from jobindex.db.url_security import SOURCE_URL_POLICIES, SourceUrlPolicy
from jobindex.settings import get_search_settings


class _SearchKwargs(TypedDict):
    """Typed keyword bundle forwarded to ``search_canonical_jobs``."""

    policy: PublicationPolicy
    q: str | None
    company: str | None
    location: str | None
    platform: str | None
    remote: str | None
    employment_type: str | None
    salary_min: Decimal | None
    salary_currency: str | None
    salary_period: DBSalaryPeriod | None
    posted_after: datetime | None
    status: str | None
    sort: str
    limit: int
    last_sort_at: datetime | None
    last_id: UUID | None
    last_rank: str | None
    url_policies: dict[str, SourceUrlPolicy]


_JOBS_QUERY_PARAMS = frozenset(
    {
        "q",
        "company",
        "location",
        "platform",
        "remote",
        "employment_type",
        "salary_min",
        "salary_currency",
        "salary_period",
        "posted_after",
        "status",
        "sort",
        "limit",
        "cursor",
    }
)
_SOURCES_QUERY_PARAMS = frozenset({"platform", "limit", "cursor"})


async def _validate_query_params(
    request: Request,
    allowed_params: frozenset[str],
) -> None:
    """Reject unknown and repeated scalar query parameters with 422.

    FastAPI/Pydantic may not forward unknown query params to the model, so we
    check the raw query string directly. QueryParams._list preserves duplicate
    keys, which we use to detect repeated scalar parameters.
    """
    params = request.query_params
    # _list preserves all (key, value) pairs including duplicates.
    all_items = getattr(params, "_list", []) or []
    seen: dict[str, int] = {}
    for key, _value in all_items:
        seen[key] = seen.get(key, 0) + 1
    for key, count in seen.items():
        if key not in allowed_params:
            raise UnprocessableError(
                f"Unknown query parameter: {key}"
            )
        if count > 1:
            raise UnprocessableError(
                f"Repeated query parameter: {key}"
            )


async def _validate_jobs_query_params(request: Request) -> None:
    await _validate_query_params(request, _JOBS_QUERY_PARAMS)


async def _validate_sources_query_params(request: Request) -> None:
    await _validate_query_params(request, _SOURCES_QUERY_PARAMS)


router = APIRouter(prefix="/v1", route_class=SearchRoute)


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------


async def _get_search_session(
    settings: Annotated[Any, Depends(get_search_settings)],
) -> AsyncGenerator[AsyncSession, None]:
    """Yield a read-only search session, failing closed with 503 if unavailable."""
    try:
        settings.require_search_cursor_secret()
        # Handle test mocks that may not have require_search_database_url
        get_db_url = getattr(settings, "require_search_database_url", None)
        if get_db_url is None:
            # Test mock without require_search_database_url - use default
            from jobindex.settings import get_search_settings as _real_get_search_settings
            db_url = _real_get_search_settings().require_search_database_url()
        else:
            db_url = get_db_url()
        # Validate the URL is usable
        if not db_url or not db_url.strip():
            raise ValueError("Search database URL is empty")
    except ValueError as exc:
        raise ServiceUnavailableError("Search configuration unavailable.", retry_after=60) from exc
    async with AsyncExitStack() as stack:
        try:
            session = await stack.enter_async_context(get_search_session())
        except Exception as exc:
            raise ServiceUnavailableError("Search database unavailable.", retry_after=60) from exc
        try:
            yield session
        except (SQLAlchemyError, OSError) as exc:
            raise ServiceUnavailableError("Search database unavailable.", retry_after=60) from exc


async def rate_limit(
    request: Request,
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> None:
    """Apply per-client rate limiting. Returns 429 with Retry-After when exceeded.

    Stores the rate-limit result on request.state so route handlers can emit
    X-RateLimit-* headers on the response.
    """
    client_host = request.client.host if request.client else "anonymous"
    key = f"search:{client_host}"
    result = await limiter.acquire(key)
    request.state.rate_limit_result = result
    if not result.allowed:
        raise TooManyRequestsError(
            "Rate limit exceeded. Retry after the indicated interval.",
            retry_after=result.retry_after or 60,
        )


def _request_id() -> str:
    return str(uuid4())


async def _load_policy(session: AsyncSession) -> PublicationPolicy:
    """Load the record-backed effective policy inside the search txn.

    Per-request, same snapshot as the job data (SEC-26/31): a revoke
    committed before this attempt's snapshot is observed; one
    committed after may still be served by this attempt until its
    response completes (bounded in-flight window, never across
    requests). Load failure fails closed as 503 — never an empty
    policy success.
    """
    try:
        return await load_effective_policy(session)
    except PublicationPolicyUnavailableError as exc:
        raise ServiceUnavailableError(
            "publication policy unavailable", retry_after=60
        ) from exc


def _set_rate_limit_headers(response: Response, request: Request) -> None:
    """Emit publication-safety + X-RateLimit-* headers on success paths.

    ``Cache-Control: no-store`` (SEC-33): search/detail/source/coverage
    responses are publication-sensitive — a revoked source must not
    linger in any intermediary or browser cache.
    """
    response.headers["Cache-Control"] = "no-store"
    result = getattr(request.state, "rate_limit_result", None)
    if result is None:
        return
    response.headers["X-RateLimit-Limit"] = str(result.limit)
    response.headers["X-RateLimit-Remaining"] = str(result.remaining)
    response.headers["X-RateLimit-Reset"] = str(result.reset_seconds)


# ---------------------------------------------------------------------------
# Response builders
# ---------------------------------------------------------------------------


def _build_location(
    city_raw: str | None,
    region_raw: str | None,
    country_code: str | None,
    location_raw: str | None,
) -> Location | None:
    if all(v is None for v in (city_raw, region_raw, country_code, location_raw)):
        return None
    return Location(
        city=city_raw,
        region=region_raw,
        country_code=country_code,
        raw=location_raw,
    )


def _build_salary(
    salary_min: Decimal | None,
    salary_max: Decimal | None,
    salary_currency: str | None,
    salary_period: DBSalaryPeriod | None,
    salary_is_estimated: bool,
) -> Salary | None:
    domain = SalaryDomain(
        min=salary_min,
        max=salary_max,
        currency=salary_currency,
        period=salary_period,
        is_estimated=salary_is_estimated,
    )
    return domain.to_public()


def _group_attributions(
    occurrences: list[JobOccurrence],
) -> dict[str, list[JobOccurrence]]:
    """Group occurrences by source_key for source_attribution construction."""
    grouped: dict[str, list[JobOccurrence]] = {}
    for occ in occurrences:
        grouped.setdefault(occ.source_key, []).append(occ)
    return grouped


def _to_job_occurrence(row: OccurrenceRow) -> JobOccurrence:
    """Convert a repository OccurrenceRow to the public JobOccurrence model."""
    return JobOccurrence(
        source=row.platform_display_name,
        source_key=row.source_key,
        platform_key=row.platform_key,
        platform_display_name=row.platform_display_name,
        employer_display_name=row.employer_display_name,
        source_url=row.source_url or "",
        apply_url=row.apply_url if row.is_live else None,
        apply_urls=list(row.apply_urls) if row.is_live else [],
        title_as_posted=row.title_as_posted,
        location_as_posted=row.location_as_posted,
        first_seen_at=row.first_seen_at,
        last_seen_at=row.last_seen_at,
        is_active=row.is_live,
    )


def _build_source_attribution(
    source_key: str,
    occs: list[JobOccurrence],
) -> SourceAttribution:
    """Build a SourceAttribution from one source's occurrences.

    is_active is True when at least one live occurrence has a valid application
    URL. Inactive/historical occurrences return null apply_url and empty
    apply_urls per the contract.
    """
    live_eligible = [o for o in occs if o.is_active and o.apply_url is not None]
    is_active = len(live_eligible) > 0
    if is_active:
        primary = live_eligible[0]
        apply_url = primary.apply_url
        apply_urls = list(primary.apply_urls) if primary.apply_urls else []
    else:
        apply_url = None
        apply_urls = []
    latest = max(occs, key=lambda o: o.last_seen_at)
    return SourceAttribution(
        source=latest.source,
        source_key=source_key,
        platform_key=latest.platform_key,
        platform_display_name=latest.platform_display_name,
        employer_display_name=latest.employer_display_name,
        is_active=is_active,
        apply_url=apply_url,
        apply_urls=apply_urls,
        first_seen_at=min(o.first_seen_at for o in occs),
        last_seen_at=latest.last_seen_at,
    )


def _build_job(
    job_row: Any,
    occurrences_map: dict[str, list[JobOccurrence]],
) -> Job:
    """Build a public Job projection from a JobRow and its occurrences."""
    occs = occurrences_map.get(str(job_row.id), [])
    grouped = _group_attributions(occs)
    source_attribution = [
        _build_source_attribution(sk, o_list) for sk, o_list in grouped.items()
    ]

    apply_url: str | None = None
    for _sk, o_list in grouped.items():
        live = [o for o in o_list if o.is_active and o.apply_url is not None]
        if live:
            apply_url = live[0].apply_url
            break

    return Job(
        id=str(job_row.id),
        title=job_row.title,
        company=job_row.company,
        company_normalized=job_row.company_normalized,
        location=_build_location(
            job_row.city_raw,
            job_row.region_raw,
            job_row.country_code,
            job_row.location_raw,
        ),
        remote_status=DBRemoteStatus(job_row.remote_status)
        if job_row.remote_status
        else None,
        employment_type=DBEmploymentType(job_row.employment_type)
        if job_row.employment_type
        else None,
        salary=_build_salary(
            job_row.salary_min,
            job_row.salary_max,
            job_row.salary_currency,
            job_row.salary_period,
            job_row.salary_is_estimated,
        ),
        posted_at=job_row.posted_at,
        first_seen_at=job_row.first_seen_at,
        apply_url=apply_url,
        source_attribution=source_attribution,
        status="open",
    )


def _build_job_detail(
    job_row: Any,
    occurrences: list[JobOccurrence],
) -> JobDetail:
    """Build a public JobDetail projection from a JobRow and its occurrences."""
    grouped = _group_attributions(occurrences)
    source_attribution = [
        _build_source_attribution(sk, o_list) for sk, o_list in grouped.items()
    ]

    job_occurrences = [
        JobOccurrence(
            source=o.source,
            source_key=o.source_key,
            platform_key=o.platform_key,
            platform_display_name=o.platform_display_name,
            employer_display_name=o.employer_display_name,
            source_url=o.source_url or "",
            apply_url=o.apply_url,
            apply_urls=list(o.apply_urls) if o.apply_urls else [],
            title_as_posted=o.title_as_posted,
            location_as_posted=o.location_as_posted,
            first_seen_at=o.first_seen_at,
            last_seen_at=o.last_seen_at,
            is_active=o.is_active,
        )
        for o in occurrences
    ]

    apply_url: str | None = None
    for _sk, o_list in grouped.items():
        live = [o for o in o_list if o.is_active and o.apply_url is not None]
        if live:
            apply_url = live[0].apply_url
            break

    return JobDetail(
        id=str(job_row.id),
        title=job_row.title,
        company=job_row.company,
        company_normalized=job_row.company_normalized,
        location=_build_location(
            job_row.city_raw,
            job_row.region_raw,
            job_row.country_code,
            job_row.location_raw,
        ),
        remote_status=DBRemoteStatus(job_row.remote_status)
        if job_row.remote_status
        else None,
        employment_type=DBEmploymentType(job_row.employment_type)
        if job_row.employment_type
        else None,
        salary=_build_salary(
            job_row.salary_min,
            job_row.salary_max,
            job_row.salary_currency,
            job_row.salary_period,
            job_row.salary_is_estimated,
        ),
        posted_at=job_row.posted_at,
        first_seen_at=job_row.first_seen_at,
        apply_url=apply_url,
        source_attribution=source_attribution,
        status="open",
        occurrences=job_occurrences,
    )


def _build_source(source_row: Any) -> Source:
    return Source(
        key=source_row.source_key,
        platform_key=source_row.platform_key,
        platform_display_name=source_row.platform_display_name,
        employer_display_name=source_row.employer_display_name,
        original_source_url=source_row.original_source_url or "",
        primary_apply_url=source_row.primary_apply_url or "",
        publication_status="approved",
        live_occurrence_count=source_row.live_occurrence_count,
    )


# ---------------------------------------------------------------------------
# Route: GET /v1/jobs
# ---------------------------------------------------------------------------


@router.get(
    "/jobs",
    response_model=JobPage,
    tags=["jobs"],
    summary="Search open canonical jobs",
)
async def search_jobs(
    request: Request,
    response: Response,
    params: Annotated[SearchParams, Depends()],
    _query_validation: Annotated[None, Depends(_validate_jobs_query_params)],
    _rate_limit: Annotated[None, Depends(rate_limit)],
    session: Annotated[AsyncSession, Depends(_get_search_session)],
    request_id: Annotated[str | None, Header(alias="X-Request-Id")] = None,
) -> JobPage:
    """Search open canonical jobs with filters, sorting and signed cursor pagination.

    Returns HTTP 200 with an empty jobs array when no eligible matches exist.
    Rejects invalid limits (422), unknown and repeated scalar parameters (422),
    invalid parameter combinations (422), tampered/malformed/filter-mismatched
    cursors (400).
    """
    _ = request_id or _request_id()

    last_sort_at = None
    last_id = None
    last_rank = None
    sort = params.sort
    company_mode = "exact"

    if params.cursor is not None:
        settings = get_search_settings()
        try:
            secret = settings.require_search_cursor_secret()
        except ValueError as exc:
            raise ServiceUnavailableError(
                "search cursor secret is not configured",
                retry_after=60,
            ) from exc
        try:
            payload = decode_cursor(
                secret=secret,
                domain="jobs",
                cursor=params.cursor,
            )
        except CursorError as exc:
            raise BadRequestError(str(exc)) from exc
        # The signed cursor carries the company matching mode resolved on the
        # first page (exact, or trigram fallback). Restore it here so the mode
        # is preserved across cursor pages instead of being reset to "exact",
        # and use it for the filter fingerprint so cursor validation stays
        # consistent with the mode the cursor was issued under.
        company_mode = payload.company_mode
        current_filters = {
            "q": params.q,
            "company": params.company,
            "location": params.location,
            "platform": params.platform,
            "remote": params.remote,
            "employment_type": params.employment_type,
            "salary_min": params.salary_min,
            "salary_currency": params.salary_currency,
            "salary_period": params.salary_period,
            "posted_after": (
                params.posted_after.isoformat() if params.posted_after else None
            ),
            "status": params.status,
            "sort": params.sort,
            "limit": params.limit,
            "company_mode": company_mode,
        }
        current_fingerprint = _fingerprint(current_filters)
        if payload.filter_fingerprint != current_fingerprint:
            raise BadRequestError(
                "Cursor filter mismatch: cursor was issued for a different filter set."
            )
        sort = cast(Literal["relevance", "newest"], payload.sort)
        sort_keys = payload.sort_keys or []
        if sort == "relevance" and len(sort_keys) == 3:
            last_rank = str(sort_keys[0])
            last_sort_at_str = str(sort_keys[1])
            last_id_str = str(sort_keys[2])
        elif len(sort_keys) == 2:
            last_sort_at_str = str(sort_keys[0])
            last_id_str = str(sort_keys[1])
        else:
            raise BadRequestError("Malformed cursor: invalid sort keys.")
        try:
            last_sort_at = datetime.fromisoformat(last_sort_at_str)
            last_id = UUID(last_id_str)
        except (ValueError, AttributeError) as exc:
            raise BadRequestError("Malformed cursor: invalid sort keys.") from exc

    # The effective publication policy is loaded inside the bounded
    # operation, in the same transaction snapshot as the job data
    # (SEC-26/31): every attempt re-reads approvals/revocations
    # instead of reusing state resolved before a failure, and no
    # process-cached policy exists. Approved sources are then
    # resolved (id + platform_key + source_key) so the
    # platform-scoped subset and URL policies derive in Python
    # without a second query. (Q25 kept this bound-array resolution:
    # in-query array forms flipped the planner to bitmap/hashed-
    # subplan shapes at 500K.)
    #
    # The whole database operation — policy load, resolution, exact
    # search, company trigram fallback and occurrence fall-through —
    # runs inside run_readonly_with_retry so one shared monotonic
    # deadline bounds zero-retry and one-retry configurations alike,
    # and neither the fallback nor the fall-through can reset or
    # escape the budget.
    async def _op(s: Any) -> tuple[SearchResult, dict[Any, Any], str]:
        policy = await _load_policy(s)
        sources = await resolve_approved_sources(s, policy)
        approved_source_ids = [sid for sid, _, _ in sources]
        # Search mirror of the ingestion resolver (DEP-D-2026-12-08-01):
        # approved board-engine sources render links under the same
        # exact-host policy they persisted under. Explicit per-source
        # registrations win over resolver-derived policies.
        url_policies = {
            **await build_source_url_policies(s, approved_source_ids),
            **SOURCE_URL_POLICIES,
        }
        search_kwargs: _SearchKwargs = dict(
            policy=policy,
            q=params.q,
            company=params.company,
            location=params.location,
            platform=params.platform,
            remote=params.remote,
            employment_type=params.employment_type,
            salary_min=Decimal(params.salary_min) if params.salary_min else None,
            salary_currency=params.salary_currency,
            salary_period=params.salary_period,
            posted_after=params.posted_after,
            status=params.status,
            sort=sort,
            limit=params.limit,
            last_sort_at=last_sort_at,
            last_id=last_id,
            last_rank=last_rank,
            url_policies=url_policies,
        )
        mode = company_mode
        result = await search_canonical_jobs(
            session=s,
            approved_source_ids=approved_source_ids,
            approved_sources=sources,
            company_mode=mode,
            **search_kwargs,
        )
        # Contract (OpenAPI / ADR 0004): exact match on the normalized
        # company name first; trigram similarity fallback only when exact
        # matching yields no eligible matches, only on the first page.
        # Exact and fuzzy results are never mixed. The fallback shares
        # this attempt's session, authorization and deadline.
        if params.cursor is None and params.company and not result.jobs:
            mode = "fuzzy"
            result = await search_canonical_jobs(
                session=s,
                approved_source_ids=approved_source_ids,
                approved_sources=sources,
                company_mode=mode,
                **search_kwargs,
            )
        # Reuse the rows hydrated while validating pagination
        # candidates; only the rare fall-through (no rows carried back)
        # re-queries, on the same session with the same attempt's
        # authorization, inside the same deadline.
        occ_map = result.occurrences
        job_ids = [j.id for j in result.jobs]
        if job_ids and (
            occ_map is None or not all(jid in occ_map for jid in job_ids)
        ):
            try:
                occ_map = await get_occurrences_for_jobs(
                    s,
                    policy=policy,
                    job_ids=job_ids,
                    url_policies=url_policies,
                    approved_source_ids=approved_source_ids,
                )
            except ServiceUnavailableError:
                raise
            except TimeoutError:
                raise
            except Exception as exc:
                raise ServiceUnavailableError(
                    f"occurrence retrieval failed: {type(exc).__name__}",
                    retry_after=60,
                ) from exc
        return result, occ_map or {}, mode

    try:
        result, occ_map, company_mode = await run_readonly_with_retry(
            _op, first_session=session
        )
    except ServiceUnavailableError:
        raise
    except TimeoutError as exc:
        raise ServiceUnavailableError(
            "search deadline exceeded", retry_after=60
        ) from exc
    except Exception as exc:
        raise ServiceUnavailableError(
            f"search query failed: {type(exc).__name__}",
            retry_after=60,
        ) from exc

    occurrences_map: dict[str, list[JobOccurrence]] = {
        str(k): [_to_job_occurrence(v) for v in vs if v.source_url]
        for k, vs in occ_map.items()
    }

    jobs = [_build_job(j, occurrences_map) for j in result.jobs]
    if any(job.apply_url is None for job in jobs):
        raise ServiceUnavailableError("Job visibility changed during search.", retry_after=1)

    next_cursor: str | None = None
    if result.next_cursor_payload is not None:
        settings = get_search_settings()
        try:
            secret = settings.require_search_cursor_secret()
        except ValueError as exc:
            raise ServiceUnavailableError(
                "search cursor secret is not configured",
                retry_after=60,
            ) from exc
        last_job = result.jobs[-1]
        next_sort_keys: list[str | float] = []
        if sort == "relevance" and last_job.rank is not None:
            next_sort_keys = [last_job.rank, last_job.sort_at.isoformat(), str(last_job.id)]
        else:
            next_sort_keys = [last_job.sort_at.isoformat(), str(last_job.id)]
        try:
            next_cursor = encode_cursor(
                secret=secret,
                domain="jobs",
                filters={
                    "q": params.q,
                    "company": params.company,
                    "location": params.location,
                    "platform": params.platform,
                    "remote": params.remote,
                    "employment_type": params.employment_type,
                    "salary_min": params.salary_min,
                    "salary_currency": params.salary_currency,
                    "salary_period": params.salary_period,
                    "posted_after": (
                        params.posted_after.isoformat()
                        if params.posted_after
                        else None
                    ),
                    "status": params.status,
                    "sort": params.sort,
                    "limit": params.limit,
                    "company_mode": company_mode,
                },
                sort=sort,
                sort_keys=next_sort_keys,
                rank=last_job.rank,
                company_mode=company_mode,
                policy_fingerprint="",
            )
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc

    _set_rate_limit_headers(response, request)
    return JobPage(
        jobs=jobs,
        next_cursor=next_cursor,
        page_size=params.limit,
        total_returned=len(jobs),
    )


# ---------------------------------------------------------------------------
# Route: GET /v1/jobs/{id}
# ---------------------------------------------------------------------------


@router.get(
    "/jobs/{id}",
    response_model=JobDetail,
    tags=["jobs"],
    summary="Get a single open canonical job",
)
async def get_job(
    request: Request,
    response: Response,
    id: Annotated[str, Path(description="Canonical job id (UUID)")],
    _rate_limit: Annotated[None, Depends(rate_limit)],
    session: Annotated[AsyncSession, Depends(_get_search_session)],
    request_id: Annotated[str | None, Header(alias="X-Request-Id")] = None,
) -> JobDetail:
    """Retrieve one open canonical job by id.

    Uses the identical visibility policy as listing. Returns 400 for malformed
    UUIDs, 404 for unavailable/closed/noncanonical/publication-restricted jobs.
    """
    _ = request_id or _request_id()

    try:
        job_uuid = UUID(id)
    except (ValueError, AttributeError) as exc:
        raise BadRequestError("Malformed UUID: job id must be a valid UUID.") from exc

    async def _op(s: Any) -> tuple[Any, dict[Any, Any]]:
        # Load the effective policy and resolve approved sources fresh
        # on every attempt, in this attempt's snapshot.
        policy = await _load_policy(s)
        sources = await resolve_approved_sources(s, policy)
        approved_source_ids = [sid for sid, _, _ in sources]
        url_policies = resolve_url_policies(sources)
        try:
            job_row = await get_canonical_job(
                s,
                policy=policy,
                job_id=job_uuid,
                approved_source_ids=approved_source_ids,
            )
        except ServiceUnavailableError:
            raise
        except TimeoutError:
            raise
        except Exception as exc:
            raise ServiceUnavailableError(
                f"job retrieval failed: {type(exc).__name__}",
                retry_after=60,
            ) from exc
        if job_row is None:
            return None, {}
        try:
            occ_map = await get_occurrences_for_jobs(
                s,
                policy=policy,
                job_ids=[job_uuid],
                url_policies=url_policies,
                approved_source_ids=approved_source_ids,
            )
        except ServiceUnavailableError:
            raise
        except TimeoutError:
            raise
        except Exception as exc:
            raise ServiceUnavailableError(
                f"occurrence retrieval failed: {type(exc).__name__}",
                retry_after=60,
            ) from exc
        return job_row, occ_map

    try:
        job_row, occ_map = await run_readonly_with_retry(
            _op, first_session=session
        )
    except ServiceUnavailableError:
        raise
    except TimeoutError as exc:
        raise ServiceUnavailableError(
            "search deadline exceeded", retry_after=60
        ) from exc

    if job_row is None:
        raise NotFoundError("Job not found or not publicly eligible.")

    occurrences = [_to_job_occurrence(o) for o in occ_map.get(job_uuid, []) if o.source_url]
    if not any(o.is_active and o.apply_url for o in occurrences):
        raise NotFoundError("Job not found or not publicly eligible.")
    _set_rate_limit_headers(response, request)
    return _build_job_detail(job_row, occurrences)


# ---------------------------------------------------------------------------
# Route: GET /v1/sources
# ---------------------------------------------------------------------------


@router.get(
    "/sources",
    response_model=SourceList,
    tags=["sources"],
    summary="List published source platforms",
)
async def list_sources(
    request: Request,
    response: Response,
    params: Annotated[SourceParams, Depends()],
    _query_validation: Annotated[None, Depends(_validate_sources_query_params)],
    _rate_limit: Annotated[None, Depends(rate_limit)],
    session: Annotated[AsyncSession, Depends(_get_search_session)],
    request_id: Annotated[str | None, Header(alias="X-Request-Id")] = None,
) -> SourceList:
    """List published source platforms under the deny-by-default allowlist.

    Sources are ordered by key ASC. Rejects job cursors on this endpoint
    (source cursor domain only). live_occurrence_count is omitted when not
    accurately calculated.
    """
    _ = request_id or _request_id()

    last_source_key: str | None = None
    if params.cursor is not None:
        settings = get_search_settings()
        try:
            secret = settings.require_search_cursor_secret()
        except ValueError as exc:
            raise ServiceUnavailableError(
                "search cursor secret is not configured",
                retry_after=60,
            ) from exc
        try:
            payload = decode_cursor(
                secret=secret,
                domain="sources",
                cursor=params.cursor,
            )
        except CursorError as exc:
            raise BadRequestError(str(exc)) from exc
        filters = {"platform": params.platform, "limit": params.limit}
        if payload.filter_fingerprint != _fingerprint(filters):
            raise BadRequestError("Cursor filters differ from this source query.")
        sort_keys = payload.sort_keys or []
        if len(sort_keys) >= 1:
            last_source_key = str(sort_keys[0])

    async def _op(s: Any) -> tuple[Any, bool]:
        # Load the effective policy and resolve approved sources fresh
        # on every attempt, in this attempt's snapshot.
        policy = await _load_policy(s)
        sources = await resolve_approved_sources(s, policy)
        approved_source_ids = [sid for sid, _, _ in sources]
        try:
            return await list_approved_sources(
                s,
                policy=policy,
                platform=params.platform,
                limit=params.limit,
                last_source_key=last_source_key,
                url_policies={
                    **await build_source_url_policies(s, approved_source_ids),
                    **SOURCE_URL_POLICIES,
                },
                approved_source_ids=approved_source_ids,
            )
        except ServiceUnavailableError:
            raise
        except TimeoutError:
            raise
        except Exception as exc:
            raise ServiceUnavailableError(
                f"source listing failed: {type(exc).__name__}",
                retry_after=60,
            ) from exc

    try:
        sources, has_next = await run_readonly_with_retry(
            _op, first_session=session
        )
    except ServiceUnavailableError:
        raise
    except TimeoutError as exc:
        raise ServiceUnavailableError(
            "search deadline exceeded", retry_after=60
        ) from exc

    next_cursor: str | None = None
    if has_next and sources:
        settings = get_search_settings()
        try:
            secret = settings.require_search_cursor_secret()
        except ValueError as exc:
            raise ServiceUnavailableError(
                "search cursor secret is not configured",
                retry_after=60,
            ) from exc
        last_source = sources[-1]
        try:
            next_cursor = encode_cursor(
                secret=secret,
                domain="sources",
                filters={
                    "platform": params.platform,
                    "limit": params.limit,
                },
                sort="newest",
                sort_keys=[last_source.source_key],
                rank=None,
                company_mode="exact",
                policy_fingerprint="",
            )
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc

    _set_rate_limit_headers(response, request)
    return SourceList(
        sources=[_build_source(s) for s in sources],
        next_cursor=next_cursor,
        page_size=params.limit,
    )


# ---------------------------------------------------------------------------
# Route: GET /v1/coverage
# ---------------------------------------------------------------------------


@router.get(
    "/coverage",
    response_model=CoverageReport,
    tags=["coverage"],
    summary="Coverage report",
)
async def get_coverage(
    request: Request,
    response: Response,
    _rate_limit: Annotated[None, Depends(rate_limit)],
    session: Annotated[AsyncSession, Depends(_get_search_session)],
    request_id: Annotated[str | None, Header(alias="X-Request-Id")] = None,
) -> CoverageReport:
    """Aggregated public coverage statistics.

    Separately reports implemented, tested and live-verified coverage using
    dated, reviewed evidence. Platform coverage is a versioned evidence
    snapshot, not live database aggregation on every request. Live verification
    is not publication approval.

    Current historical live-verification evidence covers one Greenhouse platform
    and two employer tenants (Figma, Boulevard). Both remain excluded from public
    publication pending explicit approval.
    """
    _ = request_id or _request_id()

    from datetime import UTC, datetime

    from jobindex.platforms import PLATFORMS

    ats_platforms = sum(1 for p in PLATFORMS if p.family == "ats")
    job_boards = sum(1 for p in PLATFORMS if p.family == "board")
    total_platforms = len(PLATFORMS)

    async def _op(s: Any) -> int:
        policy = await _load_policy(s)
        return await published_platform_count(s, policy)

    try:
        platforms_covered = await run_readonly_with_retry(
            _op, first_session=session
        )
    except ServiceUnavailableError:
        raise
    except TimeoutError as exc:
        raise ServiceUnavailableError(
            "search deadline exceeded", retry_after=60
        ) from exc
    except Exception as exc:
        raise ServiceUnavailableError(
            f"coverage query failed: {type(exc).__name__}",
            retry_after=60,
        ) from exc

    now = datetime.now(UTC)
    report = CoverageReport(
        platforms_covered=platforms_covered,
        allowlist_state="deny_by_default",
        generated_at=now,
        required_ats_platforms=ats_platforms,
        required_job_boards=job_boards,
        required_total_platforms=total_platforms,
        implemented_platforms=1,
        tested_platforms=1,
        live_verified_platforms=1,
        live_verified_tenants=2,
        # S3_FINAL_ACCEPTANCE_REPORT.md records a calendar date.
        evidence_timestamp=datetime(2026, 11, 28, tzinfo=UTC),
        public_inventory_stats=None,
    )

    _set_rate_limit_headers(response, request)
    return report


# ---------------------------------------------------------------------------
# Error handler installation
# ---------------------------------------------------------------------------


def install_search_error_handlers(app: Any) -> None:
    """Install contract-compatible error handlers on the FastAPI app."""
    install_error_handlers(app)


__all__ = [
    "get_coverage",
    "get_job",
    "install_search_error_handlers",
    "list_sources",
    "router",
    "search_jobs",
]
