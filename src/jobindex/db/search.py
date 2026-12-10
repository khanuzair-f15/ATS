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
from types import SimpleNamespace
from typing import Any
from uuid import UUID

from sqlalchemy import (
    DateTime,
    Float,
    Uuid,
    and_,
    any_,
    bindparam,
    cast,
    exists,
    false,
    func,
    null,
    or_,
    select,
    text,
    true,
    tuple_,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, load_only

from jobindex.db.enums import SalaryPeriod as DBSalaryPeriod
from jobindex.db.enums import TenantStatus
from jobindex.db.models import Job, JobOccurrence, Platform, Source
from jobindex.db.publication_policy import PublicationPolicy
from jobindex.db.url_policies import resolve_url_policy
from jobindex.db.url_security import (
    SOURCE_URL_POLICIES,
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
    # Occurrence rows already hydrated while validating pagination candidates,
    # keyed by canonical job id. The API route reuses these instead of issuing a
    # second identical hydration query for the same job ids (~30ms per page).
    occurrences: dict[UUID, list[OccurrenceRow]] | None = None


# ---------------------------------------------------------------------------
# Visibility predicate (shared by listing and detail)
# ---------------------------------------------------------------------------


def _source_key_expr() -> Any:
    # Escape the platform segment before adding the first literal separator.
    platform = func.replace(func.replace(Source.platform_key, "%", "%25"), "-", "%2D")
    return func.concat(platform, "-", Source.tenant_key)


def _any_ids(values: list[Any]) -> Any:
    """``column = ANY(values)`` over a bound array (approved-source id list).

    SQLAlchemy accepts a plain Python list here and binds it as one array
    parameter (rendered ``= ANY ($1)``); the typing stubs only accept a column
    expression, hence the single contained ignore.
    """
    return any_(values)  # type: ignore[arg-type]


def source_key_for(platform: str, tenant: str) -> str:
    return platform.replace("%", "%25").replace("-", "%2D") + "-" + tenant


async def build_source_url_policies(
    session: AsyncSession,
    approved_source_ids: list[Any],
) -> dict[str, SourceUrlPolicy]:
    """Per-source URL policies for approved sources (search mirror).

    One resolver, two consumers (DEP-D-2026-12-08-01, D7 §5.2.3):
    ingestion and search both derive policies through
    ``resolve_url_policy``, so an approved board-engine source's jobs
    render links under the same exact-host policy they persisted
    under. Sources whose policy cannot be resolved are omitted —
    their links stay suppressed (fail-closed at read). Only
    publication-approved sources reach this builder; approval itself
    stays with the publication policy.
    """
    if not approved_source_ids:
        return {}
    stmt = select(
        Source.platform_key, Source.tenant_key, Source.entry_url, Source.tenant_status
    ).where(Source.id.in_(approved_source_ids))
    result = await session.execute(stmt)
    policies: dict[str, SourceUrlPolicy] = {}
    for platform_key, tenant_key, entry_url, tenant_status in result.all():
        resolved = resolve_url_policy(
            platform_key,
            tenant_key,
            entry_url,
            tenant_validated=tenant_status is TenantStatus.VALIDATED,
        )
        if resolved is not None:
            policies[source_key_for(platform_key, tenant_key)] = resolved
    return policies


async def resolve_approved_source_ids(
    session: AsyncSession,
    policy: PublicationPolicy,
    platform: str | None = None,
) -> list[Any]:
    """Resolve approved source keys to source IDs once per request.

    Returns a list of source UUIDs for sources whose keys are in the
    publication policy's approved allowlist. The result can be reused
    across multiple queries within the same request to avoid repeated
    SELECTs on the source table.

    With ``platform``, only sources of that platform are returned — used by
    the platform filter to probe occurrence source ids directly (Q13).

    Uses a parameterized PostgreSQL query to push the approved-key
    filtering into the database, avoiding a full table scan and Python-side
    filtering.
    """
    approved = list(policy.approved_keys)
    if not approved:
        return []

    # Build the source_key expression in PostgreSQL to match the Python
    # source_key_for logic: platform_key.replace("%", "%25").replace("-", "%2D") + "-" + tenant_key
    source_key_expr = func.concat(
        func.replace(func.replace(Source.platform_key, "%", "%25"), "-", "%2D"),
        "-",
        Source.tenant_key,
    )

    # Use a parameterized IN clause with the approved keys
    stmt = select(Source.id).where(source_key_expr.in_(approved))
    if platform:
        stmt = stmt.where(Source.platform_key == platform)
    result = await session.execute(stmt)
    return [row[0] for row in result.all()]


async def resolve_approved_sources(
    session: AsyncSession,
    policy: PublicationPolicy,
) -> list[tuple[Any, str, str]]:
    """Resolve approved sources once, returning (id, platform_key, source_key).

    One query serves the general approved-id list, any platform-scoped
    subset (derived in Python), and URL-policy resolution keyed by
    source_key.
    """
    approved = list(policy.approved_keys)
    if not approved:
        return []
    source_key_expr = func.concat(
        func.replace(func.replace(Source.platform_key, "%", "%25"), "-", "%2D"),
        "-",
        Source.tenant_key,
    )
    stmt = select(Source.id, Source.platform_key, Source.tenant_key).where(
        source_key_expr.in_(approved)
    )
    result = await session.execute(stmt)
    return [
        (row[0], row[1], source_key_for(row[1], row[2])) for row in result.all()
    ]


def resolve_url_policies(
    sources: list[tuple[Any, str, str]],
) -> dict[str, SourceUrlPolicy]:
    """Build source_key -> URL policy from the authoritative registry.

    The platform registry (``url_policies.PLATFORM_URL_POLICIES``) is
    the source of truth; an explicit ``SOURCE_URL_POLICIES`` entry for
    a source_key overrides it (test seam / per-source tightening).
    Sources with no policy are omitted: deny by default (SEC-27).
    """
    from jobindex.db.url_policies import platform_url_policy

    policies: dict[str, SourceUrlPolicy] = {}
    for _source_id, platform_key, source_key in sources:
        policy = SOURCE_URL_POLICIES.get(source_key) or platform_url_policy(
            platform_key
        )
        if policy is not None:
            policies[source_key] = policy
    return policies


def _member_condition(member: Any) -> Any:
    return or_(member.id == Job.id, member.cluster_id == Job.cluster_id)


_SOURCE_PROJECTION = load_only(Source.id, Source.platform_key, Source.tenant_key,
                               Source.display_name, Source.entry_url, raiseload=True)
_PLATFORM_PROJECTION = load_only(Platform.key, Platform.display_name, raiseload=True)


def visibility_where(
    approved_source_keys: list[str],
    approved_source_ids: list[Any] | None = None,
) -> Any:
    """Shared visibility predicate for listing and detail operations.

    A canonical job is publicly visible only when:
    - job.status = 'open' and job.is_canonical = true (designated canonical identity;
      unclustered canonical jobs with cluster_id IS NULL still qualify)
    - the canonical origin source independently satisfies the publication policy
    - at least one eligible live occurrence exists with an approved application URL
      (eligible application URL exists before the job is selected for pagination)
    - synthetic validation records excluded (their source is not approved)

    Uses direct source_id comparisons (approved_source_ids) instead of the
    computed source-key expression to avoid per-row string manipulation and
    sequential scans on the source table (P11/P30/P36-P38/P41/P42).

    The OR EXISTS approach uses correlated subqueries with memoization,
    allowing early termination due to LIMIT.

    FK-exact probe shape: both EXISTS branches filter
    ``source_id = ANY(...)`` on the occurrence directly.
    ``job_occurrence.source_id`` is a NOT NULL FK to ``source.id``, so
    joining ``source`` to filter ``s.id = ANY(ids)`` is exactly
    equivalent — the join adds and removes no rows. The probe shape
    lets PostgreSQL evaluate each EXISTS per candidate row via the
    ``occurrence_job_live`` partial index (measured: newest page 1 at
    500K jobs drops from ~420 ms to ~0.1 ms at zero parallel workers
    because no hashed subplan of all ~418K eligible occurrences is
    materialized). Q27 re-measured the alternative hashed-subplan
    shape (Q04) against the candidate-first relevance fetch: parity
    at 500K in the cloud VM, probe marginally faster at 125K, so the
    hashed shape was removed.

    Note: The Task E eligibility-flag experiment (migration 0018) is isolated.
    Production always uses the dynamic EXISTS predicate; no benchmark-derived
    stored authorization verdict is consulted in the live query path.
    """
    if not approved_source_keys:
        # Deny by default: nothing is visible.
        return text("1 = 0")

    if approved_source_ids is None:
        # Backward compatibility: caller didn't provide source IDs.
        # Compute them from the approved keys (less efficient).
        # This path is for old callers only; new callers should pass approved_source_ids.
        raise TypeError(
            "visibility_where() requires approved_source_ids argument for efficient "
            "direct source_id comparisons. Pass the result of resolve_source_keys()."
        )

    # Canonical origin independently approved. A direct column comparison is
    # exactly equivalent to joining `source` (origin_source_id is NOT NULL, and
    # a NULL origin drops out of `= ANY` just as it drops out of the EXISTS) and
    # lets the planner treat it as a cheap row filter instead of driving a
    # bitmap scan over `job_origin_identity` for every approved source.
    # The bound-array form is load-bearing (Q25): in-query array forms
    # (LATERAL array_agg, IN-subplan, unnest) all flipped the planner to
    # bitmap/hashed-subplan shapes (598-1225 ms vs 28 ms bound-array plan
    # for combined filters at 500K), so approved ids stay pre-resolved.
    origin_approved = Job.origin_source_id == _any_ids(approved_source_ids)

    # At least one eligible live occurrence with a non-null primary apply URL.
    # URL host/policy validation is applied in the repository layer after fetch;
    # the SQL predicate ensures a URL is present before pagination selection.
    # Case 1: the canonical job itself has an eligible live occurrence.
    # Uses the occurrence_job_live partial index on (job_id) WHERE is_live.
    own_live_occurrence = exists(
        select(JobOccurrence.id).correlate(Job)
        .where(
            and_(
                JobOccurrence.job_id == Job.id,
                JobOccurrence.is_live,
                JobOccurrence.apply_urls[1].is_not(None),
                JobOccurrence.source_id == _any_ids(approved_source_ids),
            )
        )
    )

    # Case 2: a non-canonical cluster member of this canonical job has an
    # eligible live occurrence. Correlates on Job.cluster_id; finds cluster
    # members via the job_cluster_members partial index and their live
    # occurrences via occurrence_job_live. Avoids the OR join filter that
    # previously rejected hundreds of millions of row combinations (P11/P30/P36-P38/P41/P42).
    # Q27: FK-exact probe shape like Case 1 — `job_occurrence.source_id`
    # is a NOT NULL FK, so `source_id = ANY(approved_ids)` is exactly
    # equivalent to joining `source` and filtering `source.id = ANY(...)`;
    # the join only added a per-probe source lookup (platform workload).
    member_job = aliased(Job)
    cluster_live_occurrence = exists(
        select(JobOccurrence.id).correlate(Job)
        .join(member_job, and_(
            member_job.cluster_id == Job.cluster_id,
            member_job.is_canonical == false(),
            member_job.id == JobOccurrence.job_id,
        ))
        .where(
            and_(
                JobOccurrence.is_live,
                JobOccurrence.apply_urls[1].is_not(None),
                JobOccurrence.source_id == _any_ids(approved_source_ids),
            )
        )
    )

    return and_(
        Job.status == "open",
        Job.is_canonical,
        origin_approved,
        or_(own_live_occurrence, cluster_live_occurrence),
    )


def _is_visibility_condition(cond: Any) -> bool:
    """Check if a condition is the visibility predicate (contains EXISTS subqueries)."""
    cond_str = str(cond).lower()
    return 'exists' in cond_str and 'job_occurrence' in cond_str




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


def _platform_condition(
    platform: str | None,
    approved_source_ids: list[Any],
    platform_source_ids: list[Any] | None = None,
) -> Any:
    """Filter jobs by platform through eligible secondary occurrences.

    A job matches when at least one approved live occurrence on the given
    platform exists, either on the canonical job itself or on a cluster
    member. Splits the previous OR join filter (which rejected hundreds of
    millions of row combinations) into two indexed EXISTS clauses. Uses
    direct source_id comparisons instead of the computed source-key
    expression to avoid per-row string manipulation (P11/P30/P36-P38/P41/P42).

    Q13 (2026-12-03): when ``platform_source_ids`` is supplied (the approved
    source ids pre-resolved for this platform), both branches probe
    ``jo.source_id = ANY(...)`` directly with no ``JOIN source``. Exactly
    equivalent — ``job_occurrence.source_id`` is a NOT NULL FK, so the join
    contributed only the ``platform_key = P AND id = ANY(approved)`` filter,
    which is folded into the pre-resolved id list. Measured at 500K jobs,
    zero workers: platform page 1 drops from ~590 ms (join shape forces a
    full source-driven subplan) to ~0.1 ms (per-row probes). An empty
    platform-scoped list denies (no approved source on that platform).
    """
    if not platform:
        return text("1 = 1")

    if platform_source_ids is not None:
        if not platform_source_ids:
            # No approved source on this platform: nothing can match.
            return text("1 = 0")
        own = exists(
            select(JobOccurrence.id).correlate(Job)
            .where(
                and_(
                    JobOccurrence.job_id == Job.id,
                    JobOccurrence.is_live,
                    JobOccurrence.source_id == _any_ids(platform_source_ids),
                )
            )
        )
        member_job = aliased(Job)
        cluster = exists(
            select(JobOccurrence.id).correlate(Job)
            .join(member_job, and_(
                member_job.cluster_id == Job.cluster_id,
                member_job.is_canonical == false(),
                member_job.id == JobOccurrence.job_id,
            ))
            .where(
                and_(
                    JobOccurrence.is_live,
                    JobOccurrence.source_id == _any_ids(platform_source_ids),
                )
            )
        )
        return or_(own, cluster)

    # Legacy join shape (no pre-resolved platform ids supplied).
    # Case 1: the canonical job itself has an eligible live occurrence on the platform.
    own = exists(
        select(JobOccurrence.id).correlate(Job)
        .join(Source, JobOccurrence.source_id == Source.id)
        .where(
            and_(
                JobOccurrence.job_id == Job.id,
                JobOccurrence.is_live,
                Source.platform_key == platform,
                Source.id == _any_ids(approved_source_ids),
            )
        )
    )

    # Case 2: a non-canonical cluster member has an eligible live occurrence on the platform.
    member_job = aliased(Job)
    cluster = exists(
        select(JobOccurrence.id).correlate(Job)
        .join(member_job, and_(
            member_job.cluster_id == Job.cluster_id,
            member_job.is_canonical == false(),
            member_job.id == JobOccurrence.job_id,
        ))
        .join(Source, JobOccurrence.source_id == Source.id)
        .where(
            and_(
                JobOccurrence.is_live,
                Source.platform_key == platform,
                Source.id == _any_ids(approved_source_ids),
            )
        )
    )

    return or_(own, cluster)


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
            # Row-comparison keyset boundary. Lexicographically identical to the
            # previous OR chain (rank < lr OR (rank = lr AND sort_at < ls) OR
            # (rank = lr AND sort_at = ls AND id < li)); all three columns are
            # ordered DESC and non-null, so the tuple form is exactly equivalent.
            # (Q04: lets the planner push the boundary into the sort index for
            # the newest keyset; for relevance the rank column is computed, so
            # the boundary is evaluated per candidate as before.)
            rank_cursor_param = cast(bindparam("last_rank"), Float())
            stmt = stmt.where(
                tuple_(rank_expr, Job.sort_at, Job.id)
                < tuple_(
                    rank_cursor_param,
                    bindparam("last_sort_at", type_=DateTime(timezone=True)),
                    bindparam("last_id", type_=Uuid(as_uuid=True)),
                )
            )
            exec_params["last_rank"] = float(last_rank)
            exec_params["last_sort_at"] = last_sort_at
            exec_params["last_id"] = last_id
        else:
            last_sort_at, last_id = after
            # Row-comparison boundary: identical semantics to the previous
            # OR chain, but the planner pushes it into the (sort_at DESC,
            # id DESC) index instead of filtering ~100K pre-boundary rows
            # per page (Q04: deep keyset at 500K jobs 570ms -> 0.1ms).
            stmt = stmt.where(
                tuple_(Job.sort_at, Job.id)
                < tuple_(
                    bindparam("last_sort_at", type_=DateTime(timezone=True)),
                    bindparam("last_id", type_=Uuid(as_uuid=True)),
                )
            )
            exec_params["last_sort_at"] = last_sort_at
            exec_params["last_id"] = last_id

    stmt = stmt.order_by(*order_by).limit(batch_size)
    result = await session.execute(stmt, exec_params)
    return list(result.all())


def _keyset_boundary(
    stmt: Any, *, sort: str, after: tuple[Any, ...], rank_expr: Any,
    exec_params: dict[str, Any],
) -> Any:
    """Apply the keyset resume boundary (shared by both batch fetches)."""
    if sort == "relevance" and len(after) == 3:
        last_rank, last_sort_at, last_id = after
        rank_cursor_param = cast(bindparam("last_rank"), Float())
        stmt = stmt.where(
            tuple_(rank_expr, Job.sort_at, Job.id)
            < tuple_(
                rank_cursor_param,
                bindparam("last_sort_at", type_=DateTime(timezone=True)),
                bindparam("last_id", type_=Uuid(as_uuid=True)),
            )
        )
        exec_params["last_rank"] = float(last_rank)
        exec_params["last_sort_at"] = last_sort_at
        exec_params["last_id"] = last_id
    else:
        last_sort_at, last_id = after
        stmt = stmt.where(
            tuple_(Job.sort_at, Job.id)
            < tuple_(
                bindparam("last_sort_at", type_=DateTime(timezone=True)),
                bindparam("last_id", type_=Uuid(as_uuid=True)),
            )
        )
        exec_params["last_sort_at"] = last_sort_at
        exec_params["last_id"] = last_id
    return stmt


def _build_occurrence_row(
    occurrence: Any, source: Any, platform_row: Any,
    url_policies: dict[str, SourceUrlPolicy],
) -> OccurrenceRow:
    """Project one hydrated occurrence row with URL-policy validation."""
    source_key = source_key_for(source.platform_key, source.tenant_key)
    policy_for_source = url_policies.get(source_key)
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
        source_url_valid = False
    return OccurrenceRow(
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
        url_valid=source_url_valid and len(apply_urls_valid) > 0,
    )


def _occurrence_columns() -> list[Any]:
    """Occurrence hydration projection shared by both batch fetchers."""
    return [
        JobOccurrence.id.label("o_id"),
        JobOccurrence.job_id.label("o_job_id"),
        JobOccurrence.source_id.label("o_source_id"),
        JobOccurrence.source_url.label("o_source_url"),
        JobOccurrence.apply_urls.label("o_apply_urls"),
        JobOccurrence.title_as_posted.label("o_title_as_posted"),
        JobOccurrence.location_as_posted.label("o_location_as_posted"),
        JobOccurrence.first_seen_at.label("o_first_seen_at"),
        JobOccurrence.last_seen_at.label("o_last_seen_at"),
        JobOccurrence.is_live.label("o_is_live"),
        Source.platform_key.label("s_platform_key"),
        Source.tenant_key.label("s_tenant_key"),
        Source.display_name.label("s_display_name"),
        Platform.display_name.label("p_display_name"),
    ]


def _assemble_batch(
    rows: Any,
    *,
    candidate_order: list[UUID] | None,
    rank_by_id: dict[UUID, Any],
    url_policies: dict[str, SourceUrlPolicy],
) -> tuple[list[Any], dict[UUID, list[OccurrenceRow]]]:
    """Assemble (batch, occurrences_map) from hydration rows.

    With ``candidate_order`` the batch follows that order exactly
    (two-statement relevance fetch); otherwise first-seen row order
    (single-statement fetch, whose ORDER BY already encodes it).
    """
    jobs_by_id: dict[UUID, Any] = {}
    occurrences_map: dict[UUID, list[OccurrenceRow]] = {}
    order: list[UUID] = []
    for row in rows:
        m = row._mapping
        job_id = m["c_id"]
        if job_id not in jobs_by_id:
            jobs_by_id[job_id] = SimpleNamespace(
                id=m["c_id"], title=m["c_title"], company=m["c_company"],
                company_normalized=m["c_company_normalized"],
                city_raw=m["c_city_raw"], region_raw=m["c_region_raw"],
                country_code=m["c_country_code"], location_raw=m["c_location_raw"],
                remote_status=m["c_remote_status"],
                employment_type=m["c_employment_type"],
                salary_min=m["c_salary_min"], salary_max=m["c_salary_max"],
                salary_currency=m["c_salary_currency"],
                salary_period=m["c_salary_period"],
                salary_is_estimated=m["c_salary_is_estimated"],
                posted_at=m["c_posted_at"], first_seen_at=m["c_first_seen_at"],
                sort_at=m["c_sort_at"], origin_source_id=m["c_origin_source_id"],
                is_canonical=m["c_is_canonical"], status=m["c_status"],
                cluster_id=m["c_cluster_id"],
            )
            occurrences_map[job_id] = []
            order.append(job_id)
        if m["o_id"] is not None:
            occurrence = SimpleNamespace(
                id=m["o_id"], job_id=m["o_job_id"], source_id=m["o_source_id"],
                source_url=m["o_source_url"], apply_urls=m["o_apply_urls"],
                title_as_posted=m["o_title_as_posted"],
                location_as_posted=m["o_location_as_posted"],
                first_seen_at=m["o_first_seen_at"],
                last_seen_at=m["o_last_seen_at"], is_live=m["o_is_live"],
            )
            source = SimpleNamespace(
                platform_key=m["s_platform_key"], tenant_key=m["s_tenant_key"],
                display_name=m["s_display_name"],
            )
            platform_row = SimpleNamespace(display_name=m["p_display_name"])
            occurrences_map[job_id].append(
                _build_occurrence_row(occurrence, source, platform_row, url_policies)
            )
    final_order = candidate_order if candidate_order is not None else order
    batch = [
        (jobs_by_id[job_id], rank_by_id.get(job_id))
        for job_id in final_order
        if job_id in jobs_by_id
    ]
    return batch, occurrences_map


async def _fetch_batch_with_occurrences(
    session: AsyncSession,
    *,
    conditions: list[Any],
    order_by: list[Any],
    rank_expr: Any,
    sort: str,
    after: tuple[Any, ...] | None,
    batch_size: int,
    exec_params: dict[str, Any],
    approved_source_ids: list[Any],
    url_policies: dict[str, SourceUrlPolicy],
) -> tuple[list[Any], dict[UUID, list[OccurrenceRow]]]:
    """Fetch one candidate batch AND its occurrence hydration in ONE statement.

    Q25 consolidation: the candidate CTE applies the identical
    conditions, keyset boundary, ordering and LIMIT as
    _fetch_candidate_batch; the member_map join replicates
    get_occurrences_for_jobs exactly (same member expansion, same
    approved-source filter, same occurrence ordering). Candidates already
    satisfy the visibility predicate in this snapshot, so hydration's
    visible-target re-check is redundant here.
    Returns (batch, occurrences_map) with batch rows (job, rank) in
    candidate order.
    """
    rank_select = (
        rank_expr.label("search_rank")
        if rank_expr is not None
        else null().label("search_rank")
    )
    cand_stmt = select(
        *_SEARCH_JOB_COLUMNS,
        Job.cluster_id,
        rank_select,
    ).where(true() if not conditions else and_(*conditions))
    if after is not None:
        cand_stmt = _keyset_boundary(
            cand_stmt, sort=sort, after=after, rank_expr=rank_expr,
            exec_params=exec_params,
        )
    candidates = (
        cand_stmt.order_by(*order_by).limit(batch_size).cte("candidates")
    )

    # Set-based occurrence expansion in the same statement: a member_map
    # CTE (canonical job plus non-canonical cluster members, identical to
    # get_occurrences_for_jobs' UNION member map) joined once against
    # job_occurrence. The approved-source filter sits in the JOIN's ON
    # clause so candidates with no approved occurrence are preserved.
    # (Q25 P2: replaces a per-candidate LATERAL form whose subplan
    # overhead regressed the combined workload at concurrency 8.)
    member = aliased(Job)
    member_map = (
        select(
            candidates.c.id.label("canonical_id"),
            candidates.c.id.label("member_id"),
        )
        .union(
            select(candidates.c.id, member.id).where(
                member.cluster_id.is_not(None),
                member.is_canonical == false(),
                member.cluster_id == candidates.c.cluster_id,
            )
        )
        .cte("member_map")
    )
    occ_cols = _occurrence_columns()

    stmt = select(
        candidates.c.id.label("c_id"),
        candidates.c.title.label("c_title"),
        candidates.c.company.label("c_company"),
        candidates.c.company_normalized.label("c_company_normalized"),
        candidates.c.city_raw.label("c_city_raw"),
        candidates.c.region_raw.label("c_region_raw"),
        candidates.c.country_code.label("c_country_code"),
        candidates.c.location_raw.label("c_location_raw"),
        candidates.c.remote_status.label("c_remote_status"),
        candidates.c.employment_type.label("c_employment_type"),
        candidates.c.salary_min.label("c_salary_min"),
        candidates.c.salary_max.label("c_salary_max"),
        candidates.c.salary_currency.label("c_salary_currency"),
        candidates.c.salary_period.label("c_salary_period"),
        candidates.c.salary_is_estimated.label("c_salary_is_estimated"),
        candidates.c.posted_at.label("c_posted_at"),
        candidates.c.first_seen_at.label("c_first_seen_at"),
        candidates.c.sort_at.label("c_sort_at"),
        candidates.c.origin_source_id.label("c_origin_source_id"),
        candidates.c.is_canonical.label("c_is_canonical"),
        candidates.c.status.label("c_status"),
        candidates.c.cluster_id.label("c_cluster_id"),
        candidates.c.search_rank.label("c_search_rank"),
        *occ_cols,
    )
    stmt = stmt.select_from(candidates)
    stmt = (
        stmt.outerjoin(member_map, member_map.c.canonical_id == candidates.c.id)
        .outerjoin(
            JobOccurrence,
            and_(
                JobOccurrence.job_id == member_map.c.member_id,
                JobOccurrence.source_id == _any_ids(approved_source_ids),
            ),
        )
        .outerjoin(Source, JobOccurrence.source_id == Source.id)
        .outerjoin(Platform, Source.platform_key == Platform.key)
        .order_by(
            # Candidate sort keys are unique (id tiebreak), so ordering by
            # them reproduces candidate order exactly without a window fn.
            candidates.c.search_rank.desc(),
            candidates.c.sort_at.desc(),
            candidates.c.id.desc(),
            (JobOccurrence.source_id == candidates.c.origin_source_id).desc(),
            JobOccurrence.first_seen_at,
            JobOccurrence.id,
        )
    )
    result = await session.execute(stmt, exec_params)
    rows = result.all()
    rank_by_id = {row._mapping["c_id"]: row._mapping["c_search_rank"] for row in rows}
    return _assemble_batch(
        rows,
        candidate_order=None,
        rank_by_id=rank_by_id,
        url_policies=url_policies,
    )


async def _fetch_relevance_batch(
    session: AsyncSession,
    *,
    conditions: list[Any],
    order_by: list[Any],
    rank_expr: Any,
    after: tuple[Any, ...] | None,
    batch_size: int,
    exec_params: dict[str, Any],
    approved_source_ids: list[Any],
    url_policies: dict[str, SourceUrlPolicy],
) -> tuple[list[Any], dict[UUID, list[OccurrenceRow]]]:
    """Fetch one relevance candidate batch in two statements (Q27).

    Statement 1 selects narrow candidate rows (id, sort_at, cluster_id,
    rank) under the identical conditions, keyset boundary, ordering
    and LIMIT as the consolidated fetch, with probe-shape visibility
    evaluated per GIN-reduced candidate. Statement 2 hydrates job
    columns and occurrences for exactly those ids via the same
    member_map expansion. Semantics (candidate set, ordering,
    hydration, URL validation downstream) are unchanged; measured
    statement time at 125K drops from 440-475 ms (JIT off) / ~2.5 s
    (JIT on) to ~180 ms, because eligibility is probed per candidate
    instead of materialized for the whole corpus and the simpler
    statements incur negligible JIT compilation. The extra statement
    costs one round trip (~21 ms at 20 ms RTT).
    """
    rank_select = rank_expr.label("search_rank")
    cand_stmt = select(
        Job.id.label("id"),
        Job.sort_at.label("sort_at"),
        Job.cluster_id.label("cluster_id"),
        rank_select,
    ).where(true() if not conditions else and_(*conditions))
    if after is not None:
        cand_stmt = _keyset_boundary(
            cand_stmt, sort="relevance", after=after, rank_expr=rank_expr,
            exec_params=exec_params,
        )
    cand_stmt = cand_stmt.order_by(*order_by).limit(batch_size)
    cand_result = await session.execute(cand_stmt, exec_params)
    candidates = cand_result.all()
    if not candidates:
        return [], {}
    candidate_order = [row._mapping["id"] for row in candidates]
    rank_by_id = {row._mapping["id"]: row._mapping["search_rank"] for row in candidates}

    cand_ids = (
        select(Job.id.label("id"), Job.cluster_id.label("cluster_id"))
        .where(Job.id == _any_ids(candidate_order))
        .cte("cand_ids")
    )
    member = aliased(Job)
    member_map = (
        select(
            cand_ids.c.id.label("canonical_id"),
            cand_ids.c.id.label("member_id"),
        )
        .union(
            select(cand_ids.c.id, member.id).where(
                member.cluster_id.is_not(None),
                member.is_canonical == false(),
                member.cluster_id == cand_ids.c.cluster_id,
            )
        )
        .cte("member_map")
    )
    stmt = select(
        Job.id.label("c_id"),
        Job.title.label("c_title"),
        Job.company.label("c_company"),
        Job.company_normalized.label("c_company_normalized"),
        Job.city_raw.label("c_city_raw"),
        Job.region_raw.label("c_region_raw"),
        Job.country_code.label("c_country_code"),
        Job.location_raw.label("c_location_raw"),
        Job.remote_status.label("c_remote_status"),
        Job.employment_type.label("c_employment_type"),
        Job.salary_min.label("c_salary_min"),
        Job.salary_max.label("c_salary_max"),
        Job.salary_currency.label("c_salary_currency"),
        Job.salary_period.label("c_salary_period"),
        Job.salary_is_estimated.label("c_salary_is_estimated"),
        Job.posted_at.label("c_posted_at"),
        Job.first_seen_at.label("c_first_seen_at"),
        Job.sort_at.label("c_sort_at"),
        Job.origin_source_id.label("c_origin_source_id"),
        Job.is_canonical.label("c_is_canonical"),
        Job.status.label("c_status"),
        Job.cluster_id.label("c_cluster_id"),
        *_occurrence_columns(),
    )
    stmt = (
        stmt.select_from(Job)
        .join(cand_ids, cand_ids.c.id == Job.id)
        .outerjoin(member_map, member_map.c.canonical_id == Job.id)
        .outerjoin(
            JobOccurrence,
            and_(
                JobOccurrence.job_id == member_map.c.member_id,
                JobOccurrence.source_id == _any_ids(approved_source_ids),
            ),
        )
        .outerjoin(Source, JobOccurrence.source_id == Source.id)
        .outerjoin(Platform, Source.platform_key == Platform.key)
        .order_by(
            (JobOccurrence.source_id == Job.origin_source_id).desc(),
            JobOccurrence.first_seen_at,
            JobOccurrence.id,
        )
    )
    result = await session.execute(stmt, {})
    return _assemble_batch(
        result.all(),
        candidate_order=candidate_order,
        rank_by_id=rank_by_id,
        url_policies=url_policies,
    )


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
    approved_source_ids: list[Any] | None = None,
    approved_sources: list[tuple[Any, str, str]] | None = None,
) -> SearchResult:
    """Search open canonical jobs with keyset pagination.

    Pages canonical job IDs before hydrating occurrences to avoid over-fetching
    and to keep the keyset boundary on the canonical job set.

    The complete relevance keyset boundary (rank, sort_at, id) is applied when
    sort=relevance; newest uses (sort_at, id). The rank is computed by the
    database and preserved losslessly as a string in the cursor payload.

    If approved_source_ids is provided, it is used directly to avoid
    re-resolving source keys within the same request.
    """
    _approved_sources: list[tuple[Any, str, str]] | None = approved_sources
    approved = list(policy.approved_keys)
    if approved_source_ids is None:
        # Resolve to bound ids (one statement). Q25 tested in-query array
        # forms (LATERAL array_agg / IN-subplan / unnest) to save this
        # round trip; every form flipped the planner to bitmap or
        # hashed-subplan shapes costing 570-1200 ms at 500K, so the
        # bound-array resolution stays (see visibility_where).
        _approved_sources = await resolve_approved_sources(session, policy)
        approved_source_ids = [sid for sid, _, _ in _approved_sources]
    # Q27 re-measured the visibility shapes (Q04 had favoured the
    # hashable-subplan shape for relevance): probe and hashable shapes
    # are at parity at 500K in the cloud VM (70-78 s cache-bound), and
    # the probe shape is marginally faster at 125K. The measured
    # relevance win comes from candidate-first selection (narrow
    # candidate statement + separate hydration, see
    # _fetch_relevance_batch): 175-192 ms vs 440-475 ms statement time
    # at 125K with JIT off, and ~60 s vs ~75 s at 500K. The probe
    # shape is therefore used for every sort; semantics are identical
    # (equivalence-verified).
    conditions = [visibility_where(approved, approved_source_ids)]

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
        # Q13: resolve the platform-scoped approval once per request so both
        # platform EXISTS branches probe source ids directly (no JOIN source).
        # Derive the platform subset from the single resolution when present.
        if _approved_sources is not None:
            platform_source_ids = [sid for sid, pk, _ in _approved_sources if pk == platform]
            conditions.append(_platform_condition(
                platform, approved_source_ids, platform_source_ids))
        else:
            platform_source_ids = await resolve_approved_source_ids(
                session, policy, platform=platform)
            conditions.append(_platform_condition(
                platform, approved_source_ids, platform_source_ids))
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
    hydrated: dict[UUID, list[OccurrenceRow]] = {}
    # Relevance scans in 3x batches so URL-validation rejections rarely
    # force a second full rank scan. The total candidate budget
    # (MAX_PAGINATION_BATCHES * (limit+1)) is preserved exactly: fetches
    # are capped at the remaining budget, and the fail-closed boundary is
    # unchanged.
    batch_size = (limit + 1) * 3 if sort == "relevance" else limit + 1
    candidate_budget = MAX_PAGINATION_BATCHES * (limit + 1)
    candidates_examined = 0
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

    while not candidates_exhausted and candidates_examined < candidate_budget:
        fetch_size = min(batch_size, candidate_budget - candidates_examined)

        if sort == "relevance":
            batch, occurrences_map = await _fetch_relevance_batch(
                session,
                conditions=conditions,
                order_by=order_by,
                rank_expr=rank_expr,
                after=last_keyset,
                batch_size=fetch_size,
                exec_params=exec_params,
                approved_source_ids=approved_source_ids,
                url_policies=url_policies or {},
            )
        else:
            batch, occurrences_map = await _fetch_batch_with_occurrences(
                session,
                conditions=conditions,
                order_by=order_by,
                rank_expr=rank_expr,
                sort=sort,
                after=last_keyset,
                batch_size=fetch_size,
                exec_params=exec_params,
                approved_source_ids=approved_source_ids,
                url_policies=url_policies or {},
            )
        candidates_examined += len(batch)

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
        if len(batch) < fetch_size:
            candidates_exhausted = True

        # Occurrences were hydrated by the same statement (Q25); validate
        # each candidate in order, collecting eligible jobs until the page
        # is full.

        for db_row in batch:
            job: Job = db_row[0]
            rank_value: str | None = (
                str(db_row[1]) if db_row[1] is not None else None
            )
            occs = occurrences_map.get(job.id, [])
            # Keep the full hydrated row set for the route's public projection so
            # it never has to re-run the identical hydration query.
            hydrated[job.id] = occs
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
        candidates_examined >= candidate_budget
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
        occurrences=hydrated or None,
    )


async def get_canonical_job(
    session: AsyncSession,
    *,
    policy: PublicationPolicy,
    job_id: UUID,
    approved_source_ids: list[Any] | None = None,
) -> JobRow | None:
    """Retrieve one visible canonical job by id (shared visibility predicate).

    If approved_source_ids is provided, it is used directly to avoid
    re-resolving source keys within the same request.
    """
    if approved_source_ids is None:
        approved_source_ids = await resolve_approved_source_ids(session, policy)
    approved = list(policy.approved_keys)
    stmt = (
        select(Job)
        .options(load_only(*_SEARCH_JOB_COLUMNS))
        .where(
            and_(
                Job.id == job_id,
                visibility_where(approved, approved_source_ids),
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
    approved_source_ids: list[Any] | None = None,
) -> dict[UUID, list[OccurrenceRow]]:
    """Retrieve approved occurrences for the given jobs, across cluster members.

    Every occurrence is independently allowlisted against the publication policy;
    synthetic validation records are excluded because their source is not approved.
    Source-specific URL security is applied: occurrences whose source URL or
    application URLs fail validation are marked url_valid=False.

    If approved_source_ids is provided, it is used directly to avoid
    re-resolving source keys within the same request.
    """
    if not job_ids:
        return {}

    if approved_source_ids is None:
        approved_source_ids = await resolve_approved_source_ids(session, policy)
    approved = list(policy.approved_keys)
    if not approved:
        return {jid: [] for jid in job_ids}

    url_policies = url_policies or {}

    # Resolve the visible target set once, restricted to the requested ids.
    #
    # Applying the shared visibility predicate to this small target set gives the
    # exact same security semantics as correlating it across every (Job x cluster
    # member) join row, but the EXISTS subqueries are then evaluated for a handful
    # of rows instead of ~1M combinations (P07/P09/P42/P43/P45).
    target = (
        select(
            Job.id.label("canonical_id"),
            Job.cluster_id,
            Job.origin_source_id,
        )
        .where(
            Job.id.in_(job_ids),
            visibility_where(approved, approved_source_ids),
        )
        .subquery("visible_target")
    )

    # Canonical id -> every job row whose occurrences belong to that identity.
    # The previous single OR join (`member.id = job.id OR
    # member.cluster_id = job.cluster_id`) forced a materialised sequential scan
    # of `job` for every target row; the UNION lets PostgreSQL use job_pkey for
    # the identity itself and the job_cluster_members partial index for members.
    #
    # Q11 fix (2026-12-03): the member branch now filters `is_canonical = false`.
    # Without it the branch could not match the `job_cluster_members` partial
    # index (WHERE is_canonical = false AND cluster_id IS NOT NULL) and
    # PostgreSQL scanned all ~500K job rows per hydration (~370 ms measured at
    # 500K jobs). The canonical member row is already produced by the first
    # UNION branch (canonical_id AS member_id), so the filtered UNION is exactly
    # equivalent — the unfiltered branch's canonical row was UNION-deduped.
    member = aliased(Job)
    member_map = (
        select(
            target.c.canonical_id,
            target.c.canonical_id.label("member_id"),
            target.c.origin_source_id,
        )
        .union(
            select(
                target.c.canonical_id,
                member.id.label("member_id"),
                target.c.origin_source_id,
            )
            .where(
                member.cluster_id.is_not(None),
                member.is_canonical == false(),
                member.cluster_id == target.c.cluster_id,
            )
        )
        .subquery("member_map")
    )

    stmt = (
        select(member_map.c.canonical_id, JobOccurrence, Source, Platform)
        .select_from(member_map)
        .join(JobOccurrence, JobOccurrence.job_id == member_map.c.member_id)
        .options(load_only(*_SEARCH_OCCURRENCE_COLUMNS), _SOURCE_PROJECTION, _PLATFORM_PROJECTION)
        .join(Source, JobOccurrence.source_id == Source.id)
        .join(Platform, Source.platform_key == Platform.key)
        .where(Source.id == _any_ids(approved_source_ids))
        .order_by(
            member_map.c.canonical_id,
            (JobOccurrence.source_id == member_map.c.origin_source_id).desc(),
            JobOccurrence.first_seen_at,
            JobOccurrence.id,
        )
    )
    result = await session.execute(stmt)
    grouped: dict[UUID, list[OccurrenceRow]] = {jid: [] for jid in job_ids}
    for canonical_id, occurrence, source, platform_row in result.all():
        grouped[canonical_id].append(
            _build_occurrence_row(occurrence, source, platform_row, url_policies)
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
                JobOccurrence.is_live,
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


# Number of live occurrences examined per source before falling back to an
# unbounded ordered scan. In practice the first occurrence of a source has the
# same host/policy shape as any other, so one row almost always resolves it.
_SOURCE_CANDIDATE_WINDOW = 32


def _source_occurrence_visibility(approved_source_ids: list[Any]) -> Any:
    """Occurrence-level identity visibility, probed on indexed keys only.

    The directory needs to know, for one occurrence, whether the occurrence's
    job has a publicly visible canonical identity: either the job itself is that
    identity, or it belongs to a cluster whose canonical job is. Written as two
    sibling ``EXISTS`` branches, PostgreSQL decorrelated each one into a hashed
    subplan over the whole ``job`` table, so the ordered occurrence scan never
    stopped early (517,645,406 row comparisons, 47.8s at 50K jobs — P46).
    Nesting the cluster probe inside the job ``EXISTS`` instead gives a
    correlated nested loop: one ``job_pkey`` probe per occurrence plus one
    ``job_one_canonical_per_cluster`` probe, so the ``LIMIT`` is reached after a
    few dozen index tuples.
    """
    canonical = aliased(Job)
    cluster_identity = (
        select(canonical.id)
        .where(
            canonical.cluster_id == Job.cluster_id,
            canonical.is_canonical,
            canonical.status == "open",
            canonical.origin_source_id == _any_ids(approved_source_ids),
        )
        .correlate(Job)
        .exists()
    )
    return (
        select(Job.id)
        .where(
            Job.id == JobOccurrence.job_id,
            or_(
                and_(
                    Job.is_canonical,
                    Job.status == "open",
                    Job.origin_source_id == _any_ids(approved_source_ids),
                ),
                and_(
                    Job.cluster_id.is_not(None),
                    cluster_identity,
                ),
            ),
        )
        .correlate(JobOccurrence)
        .exists()
    )


def _source_candidate_occurrences(
    source_id: Any, approved_source_ids: list[Any], limit: int | None
) -> Any:
    """Live, identity-visible occurrences of one source in canonical order."""
    stmt = (
        select(JobOccurrence.source_url, JobOccurrence.apply_urls)
        .where(
            JobOccurrence.source_id == source_id,
            JobOccurrence.is_live,
            JobOccurrence.apply_urls[1].is_not(None),
            _source_occurrence_visibility(approved_source_ids),
        )
        .order_by(JobOccurrence.first_seen_at, JobOccurrence.id)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    return stmt


def _publishable_apply_url(
    occurrence_url: str | None,
    links: Any,
    rules: SourceUrlPolicy,
) -> str | None:
    if not validate_source_url(occurrence_url, policy=rules):
        return None
    safe = validate_application_urls(list(links or []), policy=rules)
    return safe[0] if safe else None


def _directory_candidate_windows(conditions: list[Any], approved_source_ids: list[Any]) -> Any:
    """Bounded candidate occurrences per approved source, in source-key order.

    The ``LIMIT`` lives *inside* the lateral so PostgreSQL walks a source's live
    occurrences in index order and stops after ``_SOURCE_CANDIDATE_WINDOW``
    identity-visible rows. A top-level ``LIMIT`` cannot do that: the planner
    scans every occurrence of the source for the outer predicate, then sorts.
    The lateral form turns the 50K path from 47.8s (517M join-filter
    rejections) into a few milliseconds, with one query for the whole page.
    """
    window = (
        select(
            JobOccurrence.source_url.label("occurrence_url"),
            JobOccurrence.apply_urls.label("occurrence_apply_urls"),
            JobOccurrence.first_seen_at.label("occurrence_first_seen_at"),
            JobOccurrence.id.label("occurrence_id"),
        )
        .where(
            JobOccurrence.source_id == Source.id,
            JobOccurrence.is_live,
            JobOccurrence.apply_urls[1].is_not(None),
            _source_occurrence_visibility(approved_source_ids),
        )
        .order_by(JobOccurrence.first_seen_at, JobOccurrence.id)
        .limit(_SOURCE_CANDIDATE_WINDOW)
        .correlate(Source)
        .lateral("source_window")
    )
    return (
        select(
            Source.id,
            Source.platform_key,
            Source.tenant_key,
            Source.display_name,
            Source.entry_url,
            Platform.display_name,
            window.c.occurrence_url,
            window.c.occurrence_apply_urls,
        )
        .select_from(Source)
        .join(Platform, Source.platform_key == Platform.key)
        .join(window, true())
        .where(*conditions)
        .order_by(
            _source_key_expr(),
            window.c.occurrence_first_seen_at,
            window.c.occurrence_id,
        )
    )


async def _scan_source_first_apply_url(
    session: AsyncSession,
    *,
    source_id: Any,
    approved_source_ids: list[Any],
    rules: SourceUrlPolicy,
) -> str | None:
    """Exact scan: first eligible occurrence of one source, no window bound.

    Only used when every occurrence in the bounded candidate window failed URL
    validation. It can never hide a valid occurrence further down the source,
    so the directory result is identical to the previous full-stream scan; the
    common case simply never reaches this path.
    """
    stmt = _source_candidate_occurrences(source_id, approved_source_ids, None)
    stream = await session.stream(stmt.execution_options(yield_per=64))
    try:
        async for occurrence_url, links in stream:
            apply_url = _publishable_apply_url(occurrence_url, links, rules)
            if apply_url is not None:
                return apply_url
    finally:
        await stream.close()
    return None


async def list_approved_sources(
    session: AsyncSession,
    *,
    policy: PublicationPolicy,
    platform: str | None = None,
    limit: int = 20,
    last_source_key: str | None = None,
    url_policies: dict[str, SourceUrlPolicy] | None = None,
    approved_source_ids: list[Any] | None = None,
) -> tuple[list[SourceRow], bool]:
    """List approved sources in stable order by source key ASC.

    Has-next detected by fetching limit + 1.
    live_occurrence_count is omitted (None): accurate per-source counts require
    source-specific URL eligibility evaluation, which is expensive; omission is
    preferred over an inaccurate count derived from `apply_urls[1] IS NOT NULL`
    alone (that condition does not prove URL eligibility).

    If approved_source_ids is provided, it is used directly to avoid
    re-resolving source keys within the same request.
    """
    if approved_source_ids is None:
        approved_source_ids = await resolve_approved_source_ids(session, policy)
    approved = list(policy.approved_keys)
    if not approved:
        return [], False

    source_key = _source_key_expr()
    conditions = [Source.id == _any_ids(approved_source_ids)]
    if platform:
        conditions.append(Source.platform_key == platform)
    if last_source_key:
        conditions.append(source_key > last_source_key)

    if not url_policies:
        return [], False

    # One query returns, for every approved source in key order, at most
    # `_SOURCE_CANDIDATE_WINDOW` live, identity-visible occurrences. The page is
    # then assembled in Python because URL eligibility is policy-specific and
    # cannot be expressed in SQL. Work is proportional to the number of sources
    # plus a small per-source window, not to the total occurrence count (P46).
    candidate_stmt = _directory_candidate_windows(conditions, approved_source_ids)
    grouped: dict[Any, dict[str, Any]] = {}
    for (
        source_id,
        platform_key,
        tenant_key,
        display_name,
        entry_url,
        platform_display,
        occurrence_url,
        links,
    ) in (await session.execute(candidate_stmt)).all():
        slot = grouped.setdefault(
            source_id,
            {
                "platform_key": platform_key,
                "tenant_key": tenant_key,
                "display_name": display_name,
                "entry_url": entry_url,
                "platform_display": platform_display,
                "occurrences": [],
            },
        )
        slot["occurrences"].append((occurrence_url, links))

    sources: list[SourceRow] = []
    for source_id, slot in grouped.items():
        key = source_key_for(slot["platform_key"], slot["tenant_key"])
        rules = url_policies.get(key)
        if rules is None or not validate_source_url(slot["entry_url"], policy=rules):
            continue
        apply_url = None
        for occurrence_url, links in slot["occurrences"]:
            apply_url = _publishable_apply_url(occurrence_url, links, rules)
            if apply_url is not None:
                break
        if apply_url is None and len(slot["occurrences"]) >= _SOURCE_CANDIDATE_WINDOW:
            # Window saturated without a policy-eligible URL: fall back to the
            # exact ordered scan for this source (rare).
            apply_url = await _scan_source_first_apply_url(
                session,
                source_id=source_id,
                approved_source_ids=approved_source_ids,
                rules=rules,
            )
        if apply_url is None:
            continue
        sources.append(
            SourceRow(
                key,
                slot["platform_key"],
                slot["platform_display"],
                slot["display_name"],
                slot["entry_url"],
                apply_url,
            )
        )
        if len(sources) > limit:
            break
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
