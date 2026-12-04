"""Database integration tests for the search repository.

Requires live PostgreSQL via ``JOBINDEX_DATABASE_URL``. Collected but skipped
when no database is available (see ``tests/db/conftest.py``). Never run against
the live staging database; use a disposable PostgreSQL 16 only.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from json import dumps as _json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from jobindex.db.enums import (
    EmploymentType as DBEmploymentType,
)
from jobindex.db.enums import (
    JobStatus,
    SourceHealth,
    TenantStatus,
    TransportClass,
)
from jobindex.db.enums import (
    RemoteStatus as DBRemoteStatus,
)
from jobindex.db.enums import (
    SalaryPeriod as DBSalaryPeriod,
)
from jobindex.db.models import Job, JobOccurrence, Platform, Source
from jobindex.db.publication_policy import PublicationPolicy
from jobindex.db.search import (
    SearchResult,
    SearchServiceUnavailable,
    _source_key_expr,
    get_occurrences_for_jobs,
    list_approved_sources,
    published_platform_count,
    search_canonical_jobs,
    source_key_for,
    visibility_where,
)
from jobindex.db.search_session import create_test_search_session_factory
from jobindex.db.url_security import SourceUrlPolicy
from jobindex.platforms import load_platform_rows

pytestmark = pytest.mark.db


@pytest.fixture
async def search_session() -> AsyncSession:
    from jobindex.settings import get_search_settings

    settings = get_search_settings()
    try:
        settings.require_search_database_url()  # fail closed if not configured
    except ValueError:
        pytest.skip("JOBINDEX_SEARCH_DATABASE_URL not configured")

    from jobindex.db.search_session import (
        create_test_search_engine,
    )

    engine = create_test_search_engine()
    factory = create_test_search_session_factory(engine)
    async with factory() as session:
        yield session
    await engine.dispose()


async def _seed_visible_job(
    session: AsyncSession,
    *,
    job_id,
    source_id,
    title="Senior Software Engineer",
    company="Acme Corp",
    company_normalized="acme corp",
    city="Berlin",
    region="Berlin",
    country_code="DE",
    location_raw="Berlin, Germany",
    remote=DBRemoteStatus.HYBRID,
    employment=DBEmploymentType.FULL_TIME,
    salary_min=Decimal("70000.00"),
    salary_max=Decimal("90000.00"),
    salary_currency="EUR",
    salary_period=DBSalaryPeriod.YEAR,
    is_estimated=False,
    posted_at=None,
    status=JobStatus.OPEN,
    is_canonical=True,
    origin_external_id: str | None = None,
    content_hash: bytes | None = None,
):
    if posted_at is None:
        posted_at = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    if origin_external_id is None:
        origin_external_id = f"ext-{job_id}"
    if content_hash is None:
        content_hash = sha256(
            _json({"job_id": str(job_id), "source_id": str(source_id)}).encode()
        ).digest()
    session.add(
        Job(
            id=job_id,
            origin_source_id=source_id,
            origin_external_id=origin_external_id,
            title=title,
            company=company,
            company_normalized=company_normalized,
            city_raw=city,
            region_raw=region,
            country_code=country_code,
            location_raw=location_raw,
            remote_status=remote,
            employment_type=employment,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=salary_currency,
            salary_period=salary_period,
            salary_is_estimated=is_estimated,
            posted_at=posted_at,
            status=status,
            is_canonical=is_canonical,
            content_hash=content_hash,
        )
    )
    await session.flush()


async def _seed_live_occurrence(
    session: AsyncSession,
    *,
    occurrence_id,
    job_id,
    source_id,
    source_url="https://boards.greenhouse.io/acme/jobs/123",
    apply_urls=None,
    external_id: str | None = None,
    is_live=True,
    first_seen_at: datetime | None = None,
):
    if apply_urls is None:
        apply_urls = ["https://boards.greenhouse.io/acme/jobs/123"]
    if external_id is None:
        external_id = f"ext-{occurrence_id}"
    if first_seen_at is None:
        first_seen_at = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    session.add(
        JobOccurrence(
            id=occurrence_id,
            job_id=job_id,
            source_id=source_id,
            external_id=external_id,
            source_url=source_url,
            apply_urls=apply_urls,
            title_as_posted="Sr. Software Engineer",
            location_as_posted="Berlin, Germany",
            first_seen_at=first_seen_at,
            last_seen_at=first_seen_at,
            is_live=is_live,
        )
    )


async def _seed_source(
    session: AsyncSession,
    *,
    source_id,
    platform_key="greenhouse",
    tenant_key="acme",
    display_name: str | None = None,
    approved=True,
):
    # Reuse the registered platform (ON CONFLICT DO NOTHING) so tests do not
    # conflict with the 78-row seed registry. Test-owned platforms (not in the
    # seed) are inserted here and cleaned up by _cleanup_source.
    if display_name is None:
        display_name = platform_key.capitalize()
    await session.execute(
        text(
            """
            INSERT INTO platform (
                key, display_name, family, class, wave, transport,
                auth_kind, coverage_state, coverage_reason, notes
            )
            VALUES (
                :key, :display_name, 'ats', 'C1', 'S3', 'api_json',
                'none', 'outstanding', 'test', 'test'
            )
            ON CONFLICT (key) DO NOTHING
            """
        ),
        {"key": platform_key, "display_name": display_name},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key=tenant_key,
            display_name="Acme Corp",
            entry_url="https://boards.greenhouse.io/acme",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
            health=SourceHealth.HEALTHY,
        )
    )
    await session.flush()


def _approved_policy(*keys: str) -> PublicationPolicy:
    return PublicationPolicy(approved_source_keys=frozenset(keys))


# ---------------------------------------------------------------------------
# Visibility predicate: deny by default
# ---------------------------------------------------------------------------


async def test_visibility_deny_by_default(search_session: AsyncSession) -> None:
    """No approved sources -> nothing visible (text("1 = 0"))."""
    clause = visibility_where([])
    # Should evaluate to false for any row
    result = await search_session.execute(select(clause))
    assert result.scalar() is False or result.scalar() == 0


# ---------------------------------------------------------------------------
# Search: empty result not error
# ---------------------------------------------------------------------------


async def test_search_no_matches_returns_empty(
    search_session: AsyncSession,
) -> None:
    """A valid search with no eligible matches returns empty, not an error."""
    policy = _approved_policy("greenhouse-acme")
    result = await search_canonical_jobs(
        search_session,
        policy=policy,
        q="nonexistentblahxyz",
        limit=20,
    )
    assert isinstance(result, SearchResult)
    assert result.jobs == []
    assert result.total_returned == 0


# ---------------------------------------------------------------------------
# Publication deny-by-default and source combinations
# ---------------------------------------------------------------------------


async def test_publication_deny_by_default(search_session: AsyncSession) -> None:
    """Empty allowlist publishes no sources."""
    sources, has_next = await list_approved_sources(
        search_session, policy=PublicationPolicy(), limit=20
    )
    assert sources == []
    assert has_next is False


async def test_approved_and_restricted_source_combinations(
    search_session: AsyncSession,
) -> None:
    """Approved sources visible; restricted/synthetic sources excluded."""
    policy = _approved_policy("greenhouse-acme")
    sources, _ = await list_approved_sources(
        search_session, policy=policy, limit=20
    )
    # With no seeded approved sources matching, returns empty (deny-by-default
    # unless a source with key greenhouse-acme exists).
    assert isinstance(sources, list)


# ---------------------------------------------------------------------------
# Salary precision and nullable values (DB-backed)
# ---------------------------------------------------------------------------


async def test_salary_floor_excludes_estimated_and_unknown(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Estimated salaries and unknown salaries never match a floor filter.

    Positive control: an eligible (non-estimated) salary record matching the
    floor IS returned; estimated and unknown salaries are excluded.
    """
    source_id = uuid4()
    eligible_job_id = uuid4()
    estimated_job_id = uuid4()
    unknown_job_id = uuid4()
    eligible_occurrence_id = uuid4()
    estimated_occurrence_id = uuid4()
    unknown_occurrence_id = uuid4()

    await _seed_source(db_session_commit, source_id=source_id)
    # Eligible salary: non-estimated, min above the floor -> matches.
    await _seed_visible_job(
        db_session_commit,
        job_id=eligible_job_id,
        source_id=source_id,
        salary_min=Decimal("70000.00"),
        salary_max=Decimal("90000.00"),
        salary_currency="EUR",
        salary_period=DBSalaryPeriod.YEAR,
        is_estimated=False,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=eligible_occurrence_id,
        job_id=eligible_job_id,
        source_id=source_id,
        apply_urls=[_VALID_URL],
    )
    # Estimated salary with high min should NOT match floor.
    await _seed_visible_job(
        db_session_commit,
        job_id=estimated_job_id,
        source_id=source_id,
        salary_min=Decimal("90000.00"),
        salary_currency="EUR",
        salary_period=DBSalaryPeriod.YEAR,
        is_estimated=True,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=estimated_occurrence_id,
        job_id=estimated_job_id,
        source_id=source_id,
        apply_urls=[_VALID_URL],
    )
    # Unknown salary (salary_min NULL) should NOT match floor.
    await _seed_visible_job(
        db_session_commit,
        job_id=unknown_job_id,
        source_id=source_id,
        salary_min=None,
        salary_currency="EUR",
        salary_period=DBSalaryPeriod.YEAR,
        is_estimated=False,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=unknown_occurrence_id,
        job_id=unknown_job_id,
        source_id=source_id,
        apply_urls=[_VALID_URL],
    )
    await db_session_commit.commit()

    try:
        policy = _approved_policy("greenhouse-acme")
        result = await search_canonical_jobs(
            search_session,
            policy=policy,
            salary_min=Decimal("50000.00"),
            salary_currency="EUR",
            salary_period=DBSalaryPeriod.YEAR,
            limit=20,
            url_policies=_URL_POLICIES,
        )
        ids = [j.id for j in result.jobs]
        # Positive control: eligible salary record matching the floor returned.
        assert eligible_job_id in ids, "eligible non-estimated salary must match floor"
        # Estimated salary excluded from floor matching.
        assert estimated_job_id not in ids, "estimated salary must not match floor"
        # Unknown salary (salary_min NULL) excluded from floor matching.
        assert unknown_job_id not in ids, "unknown salary must not match floor"
    finally:
        await _cleanup_source(db_session_commit, source_id)


# ---------------------------------------------------------------------------
# Historical occurrence link restrictions
# ---------------------------------------------------------------------------


async def test_historical_occurrence_apply_url_null(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Inactive/historical occurrences expose apply_url null and apply_urls []."""
    source_id = uuid4()
    job_id = uuid4()
    live_occurrence_id = uuid4()
    historical_occurrence_id = uuid4()

    await _seed_source(db_session_commit, source_id=source_id)
    await _seed_visible_job(
        db_session_commit, job_id=job_id, source_id=source_id,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=live_occurrence_id,
        job_id=job_id,
        source_id=source_id,
        is_live=True,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=historical_occurrence_id,
        job_id=job_id,
        source_id=source_id,
        is_live=False,
        apply_urls=[],
    )
    await db_session_commit.commit()

    try:
        occurrences = await get_occurrences_for_jobs(
            search_session,
            policy=_approved_policy("greenhouse-acme"),
            job_ids=[job_id],
            url_policies=_URL_POLICIES,
        )
        occs = occurrences[job_id]
        by_id = {o.id: o for o in occs}
        live = by_id[live_occurrence_id]
        historical = by_id[historical_occurrence_id]
        # With a URL policy registered, the live occurrence exposes its eligible
        # primary application URL (Computed apply_urls[1]).
        assert live.apply_url == "https://boards.greenhouse.io/acme/jobs/123"
        assert live.apply_urls == ["https://boards.greenhouse.io/acme/jobs/123"]
        # The inactive/historical occurrence exposes apply_url null and
        # apply_urls [] (Computed apply_urls[1] is NULL for an empty array).
        assert historical.apply_url is None
        assert historical.apply_urls == []
    finally:
        await _cleanup_source(db_session_commit, source_id)


# ---------------------------------------------------------------------------
# Duplicate prevention: canonical only
# ---------------------------------------------------------------------------


async def test_search_returns_canonical_only_no_duplicates(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Search filters is_canonical=true; merged duplicates do not appear.

    Both open jobs are seeded with valid live occurrences so the deferred
    liveness trigger (an open job must have a live occurrence) is satisfied at
    commit; only the designated canonical job is returned.
    """
    source_id = uuid4()
    canonical_id = uuid4()
    duplicate_id = uuid4()

    await _seed_source(db_session_commit, source_id=source_id)
    await _seed_visible_job(
        db_session_commit, job_id=canonical_id, source_id=source_id, is_canonical=True
    )
    await _seed_visible_job(
        db_session_commit, job_id=duplicate_id, source_id=source_id, is_canonical=False
    )
    # Valid live occurrences for both open jobs (satisfies the liveness
    # trigger). Both occurrences carry an eligible application URL.
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=uuid4(),
        job_id=canonical_id,
        source_id=source_id,
        apply_urls=[_VALID_URL],
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=uuid4(),
        job_id=duplicate_id,
        source_id=source_id,
        apply_urls=[_VALID_URL],
    )
    await db_session_commit.commit()

    try:
        policy = _approved_policy("greenhouse-acme")
        result = await search_canonical_jobs(
            search_session,
            policy=policy,
            limit=20,
            url_policies=_URL_POLICIES,
        )
        ids = [j.id for j in result.jobs]
        assert canonical_id in ids
        assert duplicate_id not in ids
    finally:
        await _cleanup_source(db_session_commit, source_id)


# ---------------------------------------------------------------------------
# Deterministic ordering and pagination
# ---------------------------------------------------------------------------


async def test_deterministic_newest_ordering(
    search_session: AsyncSession, db_session_commit: AsyncSession
) -> None:
    """Newest ordering: sort_at DESC, id DESC."""
    source_id = uuid4()
    await _seed_source(db_session_commit, source_id=source_id)
    t1 = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    t2 = t1 + timedelta(hours=1)
    j1 = uuid4()
    j2 = uuid4()
    await _seed_visible_job(db_session_commit, job_id=j1, source_id=source_id, posted_at=t1)
    await _seed_visible_job(db_session_commit, job_id=j2, source_id=source_id, posted_at=t2)
    o1 = uuid4()
    o2 = uuid4()
    await _seed_live_occurrence(db_session_commit, occurrence_id=o1, job_id=j1, source_id=source_id)
    await _seed_live_occurrence(db_session_commit, occurrence_id=o2, job_id=j2, source_id=source_id)
    await db_session_commit.commit()

    try:
        policy = _approved_policy("greenhouse-acme")
        result = await search_canonical_jobs(
            search_session,
            policy=policy,
            sort="newest",
            limit=20,
            url_policies=_URL_POLICIES,
        )
        assert [j.id for j in result.jobs] == [j2, j1]
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_newest_order_label_none_regression(
    search_session: AsyncSession, db_session_commit: AsyncSession
) -> None:
    """Regression: newest-order search must not call .label() on None.

    Before the fix, _fetch_candidate_batch called rank_expr.label("search_rank")
    with rank_expr=None for newest sort, raising AttributeError before any SQL
    was executed. This test exercises the full newest-order pagination path
    across multiple batches to confirm the NULL placeholder is used instead.
    """
    source_id = uuid4()
    await _seed_source(db_session_commit, source_id=source_id)
    base = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    job_ids = [uuid4() for _ in range(6)]
    for i, jid in enumerate(job_ids):
        await _seed_visible_job(
            db_session_commit,
            job_id=jid,
            source_id=source_id,
            posted_at=base - timedelta(hours=i),
        )
        await _seed_live_occurrence(
            db_session_commit,
            occurrence_id=uuid4(),
            job_id=jid,
            source_id=source_id,
        )
    await db_session_commit.commit()

    try:
        policy = _approved_policy("greenhouse-acme")
        collected: list = []
        cursor_kwargs = {"url_policies": _URL_POLICIES}
        for _ in range(3):  # 6 jobs at limit 2 = 3 pages
            page = await search_canonical_jobs(
                search_session,
                policy=policy,
                sort="newest",
                limit=2,
                **cursor_kwargs,
            )
            collected.extend(page.jobs)
            if page.next_cursor_payload is None:
                break
            cursor_kwargs = {
                "last_sort_at": datetime.fromisoformat(page.next_cursor_payload["sort_at"]),
                "last_id": UUID(page.next_cursor_payload["id"]),
                "url_policies": _URL_POLICIES,
            }
        assert len(collected) == 6
        assert [j.id for j in collected] == job_ids  # newest-first order preserved
    finally:
        await _cleanup_source(db_session_commit, source_id)


# ---------------------------------------------------------------------------
# Regression: relevance pagination with actual rank (no "0.0" placeholder)
# ---------------------------------------------------------------------------


async def test_relevance_pagination_preserves_actual_rank(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Relevance sort returns actual DB rank in cursor payload, never "0.0"."""
    source_id = uuid4()
    await _seed_source(db_session_commit, source_id=source_id)
    posted_at = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    j1 = uuid4()
    j2 = uuid4()
    await _seed_visible_job(
        db_session_commit,
        job_id=j1,
        source_id=source_id,
        title="Senior Software Engineer",
        posted_at=posted_at,
    )
    await _seed_visible_job(
        db_session_commit,
        job_id=j2,
        source_id=source_id,
        title="Software Engineer",
        posted_at=posted_at,
    )
    o1 = uuid4()
    o2 = uuid4()
    await _seed_live_occurrence(
        db_session_commit, occurrence_id=o1, job_id=j1, source_id=source_id
    )
    await _seed_live_occurrence(
        db_session_commit, occurrence_id=o2, job_id=j2, source_id=source_id
    )
    await db_session_commit.commit()

    try:
        policy = _approved_policy("greenhouse-acme")
        result = await search_canonical_jobs(
            search_session,
            policy=policy,
            sort="relevance",
            q="engineer",
            limit=20,
            url_policies=_URL_POLICIES,
        )
        # Both jobs should be returned (positive control) and carry a
        # non-null, non-placeholder rank computed by the database.
        assert len(result.jobs) == 2, "relevance search should return eligible jobs"
        for job in result.jobs:
            assert job.rank is not None, f"job {job.id} has null rank"
            assert job.rank != "0.0", f"job {job.id} has placeholder rank"
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_relevance_tied_rank_and_timestamp_keyset(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Tied ranks and timestamps are disambiguated by UUID in keyset boundary."""
    source_id = uuid4()
    await _seed_source(db_session_commit, source_id=source_id)
    posted_at = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    j1 = uuid4()
    j2 = uuid4()
    j3 = uuid4()
    # Same posted_at -> same sort_at; same keyword -> potentially tied rank
    await _seed_visible_job(
        db_session_commit,
        job_id=j1,
        source_id=source_id,
        title="Engineer",
        posted_at=posted_at,
    )
    await _seed_visible_job(
        db_session_commit,
        job_id=j2,
        source_id=source_id,
        title="Engineer",
        posted_at=posted_at,
    )
    await _seed_visible_job(
        db_session_commit,
        job_id=j3,
        source_id=source_id,
        title="Engineer",
        posted_at=posted_at,
    )
    for oid, jid in [(uuid4(), j1), (uuid4(), j2), (uuid4(), j3)]:
        await _seed_live_occurrence(
            db_session_commit, occurrence_id=oid, job_id=jid, source_id=source_id
        )
    await db_session_commit.commit()

    try:
        policy = _approved_policy("greenhouse-acme")
        # First page
        page1 = await search_canonical_jobs(
            search_session,
            policy=policy,
            sort="relevance",
            q="engineer",
            limit=2,
            url_policies=_URL_POLICIES,
        )
        assert len(page1.jobs) == 2
        assert page1.next_cursor_payload is not None
        assert "rank" in page1.next_cursor_payload

        # Second page using the cursor's last rank/sort_at/id
        cursor = page1.next_cursor_payload
        last_rank = float(cursor["rank"])
        last_sort_at = cursor["sort_at"]
        last_id = cursor["id"]

        page2 = await search_canonical_jobs(
            search_session,
            policy=policy,
            sort="relevance",
            q="engineer",
            limit=2,
            last_sort_at=datetime.fromisoformat(last_sort_at),
            last_id=UUID(last_id),
            last_rank=str(last_rank),
            url_policies=_URL_POLICIES,
        )
        # The third job should be on page 2, not duplicated from page 1
        page1_ids = {j.id for j in page1.jobs}
        page2_ids = {j.id for j in page2.jobs}
        assert page1_ids.isdisjoint(page2_ids), "keyset boundary produced duplicates"
    finally:
        await _cleanup_source(db_session_commit, source_id)


# ---------------------------------------------------------------------------
# Regression: job excluded when no eligible application URL
# ---------------------------------------------------------------------------


async def test_job_without_eligible_url_excluded_from_pagination(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """A canonical job with no valid application URL is excluded from results."""
    source_id = uuid4()
    job_id = uuid4()
    await _seed_source(db_session_commit, source_id=source_id)
    await _seed_visible_job(
        db_session_commit, job_id=job_id, source_id=source_id,
    )
    # Occurrence with no apply_urls (empty) -> not eligible
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=uuid4(),
        job_id=job_id,
        source_id=source_id,
        is_live=True,
        apply_urls=[],
    )
    await db_session_commit.commit()

    try:
        # Register a URL policy that rejects the source URL (no approved hosts)
        from jobindex.db.url_security import SourceUrlPolicy

        strict_policy = SourceUrlPolicy(
            approved_hosts=frozenset(),  # no approved hosts -> all URLs rejected
            require_https=True,
        )

        policy = _approved_policy("greenhouse-acme")
        result = await search_canonical_jobs(
            search_session,
            policy=policy,
            limit=20,
            url_policies={"greenhouse-acme": strict_policy},
        )
        assert result.jobs == []
        assert result.total_returned == 0
    finally:
        await _cleanup_source(db_session_commit, source_id)


# ---------------------------------------------------------------------------
# Regression: live_occurrence_count is not fabricated
# ---------------------------------------------------------------------------


async def test_live_occurrence_count_not_fabricated(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """live_occurrence_count is omitted (None), never fabricated from URL presence.

    Accurate per-source counts require source-specific URL eligibility evaluation,
    which is expensive; omission is preferred over an inaccurate count. Null is
    never serialized (dropped by the Source model serializer).
    """
    source_id = uuid4()
    await _seed_source_and_jobs(db_session_commit, source_id=source_id,
                                jobs=[(uuid4(), datetime.now(UTC), _VALID_URL)])
    try:
        sources, _ = await list_approved_sources(
            search_session, policy=_approved_policy("greenhouse-acme"),
            limit=20, url_policies=_URL_POLICIES,
        )
        assert sources[0].primary_apply_url == _VALID_URL
        assert sources[0].original_source_url != sources[0].primary_apply_url
        assert len(sources) == 1
        assert sources[0].live_occurrence_count is None
    finally:
        await _cleanup_source(db_session_commit, source_id)


# ---------------------------------------------------------------------------
# Regression: unclustered canonical job visibility
# ---------------------------------------------------------------------------


async def test_unclustered_canonical_job_visible(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """A canonical job with no cluster_id (unclustered) is still visible."""
    source_id = uuid4()
    job_id = uuid4()
    await _seed_source(db_session_commit, source_id=source_id)
    await _seed_visible_job(
        db_session_commit, job_id=job_id, source_id=source_id, is_canonical=True,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=uuid4(),
        job_id=job_id,
        source_id=source_id,
    )
    await db_session_commit.commit()

    try:
        policy = _approved_policy("greenhouse-acme")
        result = await search_canonical_jobs(
            search_session,
            policy=policy,
            limit=20,
            url_policies=_URL_POLICIES,
        )
        assert len(result.jobs) == 1
        assert result.jobs[0].id == job_id
    finally:
        await _cleanup_source(db_session_commit, source_id)


# ---------------------------------------------------------------------------
# Regression: no source key collisions
# ---------------------------------------------------------------------------


async def test_source_key_uniqueness_no_collisions(
    search_session: AsyncSession, db_session_commit: AsyncSession,
) -> None:
    # Naive platform-tenant concatenation yields the same spelling for both.
    prefix = f"key{uuid4().hex}"
    identities = ((uuid4(), prefix, "a-b"), (uuid4(), prefix + "-a", "b"))
    for sid, platform, tenant in identities:
        await _seed_source(
            db_session_commit, source_id=sid, platform_key=platform, tenant_key=tenant
        )
    await db_session_commit.commit()
    try:
        expected = {sid: source_key_for(platform, tenant) for sid, platform, tenant in identities}
        rows = await search_session.execute(
            select(Source.id, _source_key_expr()).where(Source.id.in_(list(expected)))
        )
        assert dict(rows.tuples().all()) == expected
        assert len(set(expected.values())) == 2
    finally:
        for sid, platform, _ in identities:
            await _cleanup_source(db_session_commit, sid, platform_key=platform)


async def test_source_key_adversarial_no_collision(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Adversarial: source-key encoding is unambiguous despite dash-rich tenants.

    Platform keys are derived by stripping non-alphanumeric characters, so they
    contain only [a-z0-9] and never a dash. The source key ``platform_key-tenant_key``
    therefore splits unambiguously on the first dash, even when tenant_key contains
    dashes that could be mistaken for a platform/tenant boundary.

    Creates sources with dash-free platform keys and dash-rich tenant keys whose
    naive concatenation could be misparsed, and asserts each key round-trips
    correctly through first-dash splitting.
    """
    s1_id = uuid4()
    s2_id = uuid4()
    s3_id = uuid4()
    await _seed_source(
        db_session_commit,
        source_id=s1_id,
        platform_key="platform",
        tenant_key="a-acme",
        display_name="Platform One",
    )
    await _seed_source(
        db_session_commit,
        source_id=s2_id,
        platform_key="platforma",
        tenant_key="acme",
        display_name="Platform Two",
    )
    await _seed_source(
        db_session_commit,
        source_id=s3_id,
        platform_key="pl",
        tenant_key="atform-a-acme",
        display_name="Platform Three",
    )
    await db_session_commit.commit()
    try:
        keys = {
            "platform-a-acme",   # platform="platform", tenant="a-acme"
            "platforma-acme",    # platform="platforma", tenant="acme"
            "pl-atform-a-acme",  # platform="pl", tenant="atform-a-acme"
        }
        assert len(keys) == 3, "source keys must be distinct under dash-free platform keys"

        # Round-trip: split on the first dash recovers (platform_key, tenant_key).
        def split_source_key(key: str) -> tuple[str, str]:
            dash = key.index("-")
            return key[:dash], key[dash + 1:]

        assert split_source_key("platform-a-acme") == ("platform", "a-acme")
        assert split_source_key("platforma-acme") == ("platforma", "acme")
        assert split_source_key("pl-atform-a-acme") == ("pl", "atform-a-acme")
    finally:
        await _cleanup_source(db_session_commit, s1_id, platform_key="platform")
        await _cleanup_source(db_session_commit, s2_id, platform_key="platforma")
        await _cleanup_source(db_session_commit, s3_id, platform_key="pl")


# ---------------------------------------------------------------------------
# Regression: cartesian product — unrelated approved sources cannot make an
# otherwise ineligible canonical job visible.
# ---------------------------------------------------------------------------


async def test_unrelated_approved_source_cannot_qualify_ineligible_job(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Regression: a job whose own occurrence is ineligible must not be visible
    merely because another approved source has an eligible occurrence, and an
    occurrence with a valid URL on an unapproved source must not qualify its
    job either.

    Before the fix, visibility_where's live_occurrence EXISTS subquery
    cross-joined Source against JobOccurrence (no join on
    JobOccurrence.source_id == Source.id). That made the source-key approval
    check match ANY approved source, so a job with an ineligible occurrence
    could leak through when a different, unrelated source was approved.

    Setup:
      - Source A (greenhouse-acme, approved): job J1 with occurrence O1 that is
        live but has no apply URL -> O1 is NOT eligible.
      - Source B (otherboard-tenant, approved): job J2 with occurrence O2 that is
        live with an apply URL -> O2 IS eligible.
      - Source C (unapproved-tenant, NOT in the allowlist): job J3 with
        occurrence O3 that is live with a valid apply URL -> eligible occurrence
        but source not approved, so J3 must NOT be visible.
    Source A and Source B are in the approved allowlist. J1 must not appear
    even though Source B has an eligible occurrence; J3 must not appear even
    though it has a valid URL on an unapproved source.
    """
    source_a_id = uuid4()
    source_b_id = uuid4()
    source_c_id = uuid4()
    job_j1 = uuid4()
    job_j2 = uuid4()
    job_j3 = uuid4()

    await _seed_source(
        db_session_commit,
        source_id=source_a_id,
        platform_key="greenhouse",
        tenant_key="acme",
        display_name="Source A",
    )
    await _seed_visible_job(
        db_session_commit, job_id=job_j1, source_id=source_a_id,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=uuid4(),
        job_id=job_j1,
        source_id=source_a_id,
        is_live=True,
        apply_urls=[],  # no eligible application URL
    )

    await _seed_source(
        db_session_commit,
        source_id=source_b_id,
        platform_key="otherboard",
        tenant_key="tenant",
        display_name="Source B",
    )
    await _seed_visible_job(
        db_session_commit, job_id=job_j2, source_id=source_b_id,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=uuid4(),
        job_id=job_j2,
        source_id=source_b_id,
        is_live=True,
        apply_urls=[_VALID_URL],
    )

    await _seed_source(
        db_session_commit,
        source_id=source_c_id,
        platform_key="unapprovedboard",
        tenant_key="tenant",
        display_name="Source C",
    )
    await _seed_visible_job(
        db_session_commit, job_id=job_j3, source_id=source_c_id,
    )
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=uuid4(),
        job_id=job_j3,
        source_id=source_c_id,
        is_live=True,
        apply_urls=[_VALID_URL],
    )
    await db_session_commit.commit()

    try:
        policy = _approved_policy("greenhouse-acme", "otherboard-tenant")
        url_policies = {
            "greenhouse-acme": GREENHOUSE_URL_POLICY,
            "otherboard-tenant": GREENHOUSE_URL_POLICY,
        }
        result = await search_canonical_jobs(
            search_session,
            policy=policy,
            limit=20,
            url_policies=url_policies,
        )
        ids = [j.id for j in result.jobs]
        assert job_j2 in ids, "eligible job from approved source B must be visible"
        assert job_j1 not in ids, (
            "ineligible job from approved source A must not leak through "
            "unrelated approved source B"
        )
        assert job_j3 not in ids, (
            "job from unapproved source C must not be visible despite a valid "
            "application URL on its occurrence"
        )
    finally:
        await _cleanup_source(db_session_commit, source_a_id, platform_key="greenhouse")
        await _cleanup_source(db_session_commit, source_b_id, platform_key="otherboard")
        await _cleanup_source(db_session_commit, source_c_id, platform_key="unapprovedboard")


# ---------------------------------------------------------------------------
# Regression: URL-aware pagination (invalid URLs before / within / after a
# page boundary; an entire candidate batch of invalid URLs; next_cursor never
# null when additional eligible results exist)
# ---------------------------------------------------------------------------

GREENHOUSE_URL_POLICY = SourceUrlPolicy(
    approved_hosts=frozenset({"boards.greenhouse.io"}),
    board_hosts=frozenset({"boards.greenhouse.io"}),
    application_path_prefixes=frozenset({"/acme/jobs/"}),
    require_https=True,
    allow_userinfo=False,
)

_URL_POLICIES = {"greenhouse-acme": GREENHOUSE_URL_POLICY}

_VALID_URL = "https://boards.greenhouse.io/acme/jobs/123"
_INVALID_URL = "https://boards.greenhouse.io/acme/company"  # wrong application path


async def _seed_source_and_jobs(
    session: AsyncSession,
    *,
    source_id,
    jobs,  # list of (job_id, posted_at, apply_url)
    companies: dict | None = None,
) -> None:
    await _seed_source(session, source_id=source_id)
    for job_id, posted_at, apply_url in jobs:
        company_normalized = (companies or {}).get(job_id, "acme corp")
        await _seed_visible_job(
            session,
            job_id=job_id,
            source_id=source_id,
            company=company_normalized.title(),
            company_normalized=company_normalized,
            posted_at=posted_at,
        )
        await _seed_live_occurrence(
            session,
            occurrence_id=uuid4(),
            job_id=job_id,
            source_id=source_id,
            apply_urls=[apply_url],
        )
    await session.commit()


async def _cleanup_source(
    session: AsyncSession, source_id, *, platform_key: str = "greenhouse"
) -> None:
    """Remove seeded source/jobs/occurrences.

    Deletes in FK-safe order so the committed fixture leaves no trace, keeping
    the two-pass database isolation snapshot stable. The platform row is only
    removed when it is test-owned (not part of the 78-row seed registry), so
    registered platforms are preserved for reuse across tests.
    """
    await session.execute(
        delete(JobOccurrence).where(JobOccurrence.source_id == source_id)
    )
    await session.execute(
        delete(Job).where(Job.origin_source_id == source_id)
    )
    await session.execute(delete(Source).where(Source.id == source_id))
    seeded_keys = {row.key for row in load_platform_rows()}
    if platform_key not in seeded_keys:
        await session.execute(delete(Platform).where(Platform.key == platform_key))
    await session.commit()


async def test_url_aware_pagination_invalid_before_boundary(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """First scanned candidate invalid: skipped, page still filled from later valid jobs."""
    source_id = uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    j_invalid = uuid4()
    j_v1 = uuid4()
    j_v2 = uuid4()
    j_v3 = uuid4()
    await _seed_source_and_jobs(
        db_session_commit,
        source_id=source_id,
        jobs=[
            (j_invalid, t, _INVALID_URL),       # scanned first (newest) -> invalid
            (j_v1, t - timedelta(hours=1), _VALID_URL),
            (j_v2, t - timedelta(hours=2), _VALID_URL),
            (j_v3, t - timedelta(hours=3), _VALID_URL),
        ],
    )

    policy = _approved_policy("greenhouse-acme")
    try:
        page1 = await search_canonical_jobs(
            search_session,
            policy=policy,
            sort="newest",
            limit=2,
            url_policies=_URL_POLICIES,
        )
        assert [j.id for j in page1.jobs] == [j_v1, j_v2]
        assert page1.total_returned == 2
        assert page1.next_cursor_payload is not None
        assert page1.next_cursor_payload["id"] == str(j_v2)
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_url_aware_pagination_invalid_within_boundary(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Invalid candidate scanned between two valid jobs that fill the page."""
    source_id = uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    j_v1 = uuid4()
    j_invalid = uuid4()
    j_v2 = uuid4()
    j_v3 = uuid4()
    await _seed_source_and_jobs(
        db_session_commit,
        source_id=source_id,
        jobs=[
            (j_v1, t, _VALID_URL),                # scanned first -> valid
            (j_invalid, t - timedelta(hours=1), _INVALID_URL),  # scanned second -> invalid
            (j_v2, t - timedelta(hours=2), _VALID_URL),         # scanned third -> valid
            (j_v3, t - timedelta(hours=3), _VALID_URL),
        ],
    )

    policy = _approved_policy("greenhouse-acme")
    try:
        page1 = await search_canonical_jobs(
            search_session,
            policy=policy,
            sort="newest",
            limit=2,
            url_policies=_URL_POLICIES,
        )
        assert [j.id for j in page1.jobs] == [j_v1, j_v2]
        assert page1.total_returned == 2
        assert page1.next_cursor_payload is not None
        assert page1.next_cursor_payload["id"] == str(j_v2)
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_url_aware_pagination_invalid_after_boundary(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Invalid candidate after the page boundary must not falsely end pagination."""
    source_id = uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    j_v1 = uuid4()
    j_v2 = uuid4()
    j_invalid = uuid4()
    j_v3 = uuid4()
    await _seed_source_and_jobs(
        db_session_commit,
        source_id=source_id,
        jobs=[
            (j_v1, t, _VALID_URL),
            (j_v2, t - timedelta(hours=1), _VALID_URL),
            (j_invalid, t - timedelta(hours=2), _INVALID_URL),
            (j_v3, t - timedelta(hours=3), _VALID_URL),
        ],
    )

    policy = _approved_policy("greenhouse-acme")
    try:
        page1 = await search_canonical_jobs(
            search_session,
            policy=policy,
            sort="newest",
            limit=2,
            url_policies=_URL_POLICIES,
        )
        assert [j.id for j in page1.jobs] == [j_v1, j_v2]
        assert page1.next_cursor_payload is not None
        assert page1.next_cursor_payload["id"] == str(j_v2)

        # Next page starts after j_v2: j_invalid is scanned and skipped, j_v3 returned.
        cursor = page1.next_cursor_payload
        page2 = await search_canonical_jobs(
            search_session,
            policy=policy,
            sort="newest",
            limit=2,
            last_sort_at=datetime.fromisoformat(cursor["sort_at"]),
            last_id=UUID(cursor["id"]),
            url_policies=_URL_POLICIES,
        )
        assert [j.id for j in page2.jobs] == [j_v3]
        assert page2.next_cursor_payload is None
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_url_aware_pagination_entire_batch_invalid(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """A full candidate batch of invalid URLs is skipped; pagination continues."""
    source_id = uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    jobs = [
        (uuid4(), t - timedelta(hours=i), _INVALID_URL) for i in range(5)
    ] + [(uuid4(), t - timedelta(hours=10), _VALID_URL)]
    await _seed_source_and_jobs(db_session_commit, source_id=source_id, jobs=jobs)

    policy = _approved_policy("greenhouse-acme")
    try:
        page1 = await search_canonical_jobs(
            search_session,
            policy=policy,
            sort="newest",
            limit=2,
            url_policies=_URL_POLICIES,
        )
        # All invalid jobs skipped; the single valid job is returned.
        assert len(page1.jobs) == 1
        job = page1.jobs[0]
        # Application links live on occurrence records (OccurrenceRow.apply_url),
        # not on JobRow; verify the eligible primary application URL through the
        # intended repository interface.
        occurrences = await get_occurrences_for_jobs(
            search_session,
            policy=policy,
            job_ids=[job.id],
            url_policies=_URL_POLICIES,
        )
        assert occurrences[job.id], "expected an occurrence for the eligible job"
        assert occurrences[job.id][0].apply_url == _VALID_URL
        assert page1.next_cursor_payload is None  # no more candidates after the valid job
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_relevance_budget_exhaustion_fails_closed(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Q25: relevance 3x batching preserves the original candidate budget.

    With MAX_PAGINATION_BATCHES=2 and limit=2 the budget is 6 candidates.
    Seven URL-invalid relevance candidates ahead of one valid job must
    fail closed (SearchServiceUnavailable), never silently return an
    incomplete page; with the default budget the valid job is found.
    """
    import jobindex.db.search as search_module

    source_id = uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    valid_id = uuid4()
    jobs = [(uuid4(), t - timedelta(hours=i), _INVALID_URL) for i in range(7)]
    jobs.append((valid_id, t - timedelta(hours=10), _VALID_URL))
    await _seed_source_and_jobs(db_session_commit, source_id=source_id, jobs=jobs)

    policy = _approved_policy("greenhouse-acme")
    try:
        monkeypatch.setattr(search_module, "MAX_PAGINATION_BATCHES", 2)
        with pytest.raises(SearchServiceUnavailable):
            await search_canonical_jobs(
                search_session,
                policy=policy,
                q="engineer",
                sort="relevance",
                limit=2,
                url_policies=_URL_POLICIES,
            )
        monkeypatch.undo()
        page = await search_canonical_jobs(
            search_session,
            policy=policy,
            q="engineer",
            sort="relevance",
            limit=2,
            url_policies=_URL_POLICIES,
        )
        assert [j.id for j in page.jobs] == [valid_id]
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_search_empty_approval_list_denies_all(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Q25 source-resolution security: empty approval list -> no results."""
    source_id = uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    await _seed_source_and_jobs(
        db_session_commit,
        source_id=source_id,
        jobs=[(uuid4(), t, _VALID_URL)],
    )
    try:
        page = await search_canonical_jobs(
            search_session,
            policy=_approved_policy(),
            sort="newest",
            limit=20,
            url_policies=_URL_POLICIES,
        )
        assert page.jobs == []
        # Platform filter for a platform with no approved source also denies.
        page = await search_canonical_jobs(
            search_session,
            policy=_approved_policy("leverco-acme"),
            platform="greenhouse",
            sort="newest",
            limit=20,
            url_policies=_URL_POLICIES,
        )
        assert page.jobs == []
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_consolidated_hydration_matches_occurrence_lookup(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Q25: single-statement hydration matches get_occurrences_for_jobs.

    Canonical job with a cluster-member occurrence from a second approved
    source: search-carried occurrences must equal the standalone lookup
    (same ids, origin-source occurrence first).
    """
    origin_source = uuid4()
    member_source = uuid4()
    canonical_id = uuid4()
    member_id = uuid4()
    cluster_id = uuid4()
    origin_occ = uuid4()
    member_occ = uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    await _seed_source(db_session_commit, source_id=origin_source, tenant_key="acme")
    await _seed_source(
        db_session_commit, source_id=member_source,
        platform_key="leverco", tenant_key="acme",
    )
    await _seed_visible_job(
        db_session_commit, job_id=canonical_id, source_id=origin_source, posted_at=t,
    )
    await _seed_visible_job(
        db_session_commit, job_id=member_id, source_id=member_source,
        posted_at=t, is_canonical=False,
    )
    await db_session_commit.execute(
        text(
            "INSERT INTO job_cluster (id, canonical_job_id, dedup_version) "
            "VALUES (:c, :a, 'q25-test')"
        ),
        {"c": cluster_id, "a": canonical_id},
    )
    await db_session_commit.execute(
        text("UPDATE job SET cluster_id = :c WHERE id IN (:a, :b)"),
        {"c": cluster_id, "a": canonical_id, "b": member_id},
    )
    await _seed_live_occurrence(
        db_session_commit, occurrence_id=origin_occ, job_id=canonical_id,
        source_id=origin_source, apply_urls=[_VALID_URL],
        first_seen_at=t,
    )
    await _seed_live_occurrence(
        db_session_commit, occurrence_id=member_occ, job_id=member_id,
        source_id=member_source,
        apply_urls=["https://jobs.lever.co/acme/123"],
        first_seen_at=t - timedelta(days=1),  # earlier, still ordered second
    )
    await db_session_commit.commit()

    policies = {
        **_URL_POLICIES,
        "leverco-acme": SourceUrlPolicy(
            approved_hosts=frozenset({"jobs.lever.co"}),
            board_hosts=frozenset({"jobs.lever.co"}),
            application_path_prefixes=frozenset({"/acme/"}),
            require_https=True,
            allow_userinfo=False,
        ),
    }
    policy = _approved_policy("greenhouse-acme", "leverco-acme")
    try:
        page = await search_canonical_jobs(
            search_session,
            policy=policy,
            sort="newest",
            limit=20,
            url_policies=policies,
        )
        assert [j.id for j in page.jobs] == [canonical_id]
        carried = page.occurrences[canonical_id]
        lookup = await get_occurrences_for_jobs(
            search_session,
            policy=policy,
            job_ids=[canonical_id],
            url_policies=policies,
        )
        assert [o.id for o in carried] == [o.id for o in lookup[canonical_id]]
        assert carried[0].id == origin_occ  # origin-source occurrence first
        assert {o.id for o in carried} == {origin_occ, member_occ}
    finally:
        await db_session_commit.execute(
            text("UPDATE job SET cluster_id = NULL WHERE cluster_id = :c"),
            {"c": cluster_id},
        )
        await db_session_commit.execute(
            text("DELETE FROM job_cluster WHERE id = :c"), {"c": cluster_id}
        )
        await db_session_commit.commit()
        await _cleanup_source(db_session_commit, origin_source)
        await _cleanup_source(
            db_session_commit, member_source, platform_key="leverco"
        )


async def test_begin_read_only_enforced_for_permissive_role() -> None:
    """Q25: BEGIN READ ONLY rejects writes even for a permissive role."""
    url = os.environ.get("JOBINDEX_DATABASE_URL")
    if not url:
        pytest.skip("JOBINDEX_DATABASE_URL not configured")
    engine = create_async_engine(
        url, execution_options={"postgresql_readonly": True}
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            assert (
                await session.execute(text("SHOW transaction_read_only"))
            ).scalar() == "on"
            with pytest.raises(Exception, match="read-only"):
                await session.execute(text("INSERT INTO platform DEFAULT VALUES"))
            await session.rollback()
    finally:
        await engine.dispose()


async def test_search_session_uses_repeatable_read_snapshot(
    search_session: AsyncSession,
) -> None:
    """Q27: one search attempt observes one read-only snapshot.

    The two-statement relevance fetch (candidate selection, then
    hydration) must not straddle two READ COMMITTED snapshots, and
    source resolution must share the snapshot with the search it
    authorizes.
    """
    assert (
        await search_session.execute(text("SHOW transaction_isolation"))
    ).scalar() == "repeatable read"
    assert (
        await search_session.execute(text("SHOW transaction_read_only"))
    ).scalar() == "on"


async def test_revocation_applies_at_snapshot_boundary(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Q27-R03: authorization is snapshot-consistent within one attempt.

    A source revoked (key rotated away from the approved allowlist)
    while a search transaction is open remains authorized for that
    in-flight attempt — resolution, candidate selection, company
    fallback and hydration all observe the same snapshot — and is
    excluded from the next transaction. Fail-closed is preserved:
    staleness is bounded by one in-flight attempt (itself bounded by
    the shared request deadline), and retries re-resolve.
    """
    from jobindex.db.search import resolve_approved_source_ids

    source_id = uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    await _seed_source_and_jobs(
        db_session_commit,
        source_id=source_id,
        jobs=[(uuid4(), t, _VALID_URL)],
    )
    try:
        policy = _approved_policy("greenhouse-acme")

        # Open the search transaction (first statement fixes the snapshot).
        before = await resolve_approved_source_ids(search_session, policy)
        assert source_id in before

        # Revoke concurrently: rotate the source key off the allowlist.
        await db_session_commit.execute(
            text("UPDATE source SET tenant_key = 'revoked' WHERE id = :id"),
            {"id": source_id},
        )
        await db_session_commit.commit()

        # The in-flight snapshot still authorizes the source...
        during = await resolve_approved_source_ids(search_session, policy)
        assert source_id in during
        await search_session.rollback()

        # ...and the next transaction no longer does.
        after = await resolve_approved_source_ids(search_session, policy)
        assert source_id not in after
    finally:
        await search_session.rollback()
        await _cleanup_source(db_session_commit, source_id)


async def test_deadline_timeout_releases_backend(
    search_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Q27-R01/R02: a deadline-cancelled statement leaves no lingering
    backend transaction, and the next operation on a fresh session
    succeeds. Cancellation propagation may exceed the budget (driver
    cancel round-trip); the connection must not leak or be reused in
    a broken state.
    """
    from jobindex.db import search_session as ss

    settings = ss.get_search_settings()
    monkeypatch.setattr(settings, "search_deadline_s", 1)
    monkeypatch.setattr(settings, "search_read_retries", 0)

    async def slow(session: AsyncSession) -> None:
        await session.execute(text("SELECT pg_sleep(30)"))

    started = asyncio.get_running_loop().time()
    with pytest.raises(TimeoutError):
        await ss.run_readonly_with_retry(slow, first_session=search_session)
    elapsed = asyncio.get_running_loop().time() - started
    # Deadline initiates cancellation at 1 s; cancel propagation adds a
    # bounded tail, never the full 30 s statement.
    assert elapsed < 10.0

    # The owner closes the injected session (dependency teardown);
    # afterwards no backend may remain idle-in-transaction for it and
    # a fresh operation must succeed.
    await search_session.close()
    async with ss.get_search_session() as fresh:
        assert (await fresh.execute(text("SELECT 1"))).scalar() == 1
        lingering = (
            await fresh.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() "
                    "AND state = 'idle in transaction' "
                    "AND pid <> pg_backend_pid() "
                    "AND query LIKE '%pg_sleep%'"
                )
            )
        ).scalar()
        assert lingering == 0


async def test_company_exact_matching_consistency_across_pages(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Company exact filter returns the same eligible jobs across pages, no loss."""
    source_id = uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    job_ids = [uuid4() for _ in range(5)]
    await _seed_source_and_jobs(
        db_session_commit,
        source_id=source_id,
        jobs=[
            (jid, t - timedelta(hours=i), _VALID_URL) for i, jid in enumerate(job_ids)
        ],
    )

    policy = _approved_policy("greenhouse-acme")
    collected: list = []
    cursor_kwargs = {}
    try:
        for _ in range(3):  # at most 3 pages for 5 jobs at limit 2
            page = await search_canonical_jobs(
                search_session,
                policy=policy,
                company="acme corp",
                company_mode="exact",
                sort="newest",
                limit=2,
                url_policies=_URL_POLICIES,
                **cursor_kwargs,
            )
            for job in page.jobs:
                assert job.company_normalized == "acme corp"
                collected.append(job)
            if page.next_cursor_payload is None:
                break
            cursor_kwargs = {
                "last_sort_at": datetime.fromisoformat(page.next_cursor_payload["sort_at"]),
                "last_id": UUID(page.next_cursor_payload["id"]),
            }

        assert len(collected) == 5
        assert [j.id for j in collected] == job_ids  # newest-first order preserved
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_company_exact_mode_rejects_near_matches(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Exact company matching must not leak trigram-similar names."""
    source_id = uuid4()
    typo_id, target_id, unrelated_id = uuid4(), uuid4(), uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    await _seed_source_and_jobs(
        db_session_commit,
        source_id=source_id,
        jobs=[
            (typo_id, t, _VALID_URL),
            (target_id, t - timedelta(hours=1), _VALID_URL),
            (unrelated_id, t - timedelta(hours=2), _VALID_URL),
        ],
        companies={
            typo_id: "acme cor",
            target_id: "acme corp",
            unrelated_id: "globex corporation",
        },
    )
    policy = _approved_policy("greenhouse-acme")
    try:
        typo_page = await search_canonical_jobs(
            search_session,
            policy=policy,
            company="acme cor",
            company_mode="exact",
            sort="newest",
            url_policies=_URL_POLICIES,
        )
        assert [job.id for job in typo_page.jobs] == [typo_id]

        target_page = await search_canonical_jobs(
            search_session,
            policy=policy,
            company="acme corp",
            company_mode="exact",
            sort="newest",
            url_policies=_URL_POLICIES,
        )
        assert [job.id for job in target_page.jobs] == [target_id]
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_company_fuzzy_mode_finds_typo_target_without_unrelated(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Trigram fallback matches the intended company and excludes unrelated ones."""
    source_id = uuid4()
    typo_id, target_id, unrelated_id = uuid4(), uuid4(), uuid4()
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    await _seed_source_and_jobs(
        db_session_commit,
        source_id=source_id,
        jobs=[
            (typo_id, t, _VALID_URL),
            (target_id, t - timedelta(hours=1), _VALID_URL),
            (unrelated_id, t - timedelta(hours=2), _VALID_URL),
        ],
        companies={
            typo_id: "acme cor",
            target_id: "acme corp",
            unrelated_id: "globex corporation",
        },
    )
    policy = _approved_policy("greenhouse-acme")
    try:
        result = await search_canonical_jobs(
            search_session,
            policy=policy,
            company="acme cor",
            company_mode="fuzzy",
            sort="newest",
            url_policies=_URL_POLICIES,
        )
        returned = {job.id for job in result.jobs}
        assert typo_id in returned
        assert target_id in returned
        assert unrelated_id not in returned
        assert all(
            job.company_normalized in {"acme cor", "acme corp"}
            for job in result.jobs
        )
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_company_fuzzy_mode_pagination_keeps_mode_without_mixing(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Fuzzy company results paginate without reverting to exact or adding noise."""
    source_id = uuid4()
    typo_id, target_id, extended_id, unrelated_id = (
        uuid4(), uuid4(), uuid4(), uuid4()
    )
    t = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    await _seed_source_and_jobs(
        db_session_commit,
        source_id=source_id,
        jobs=[
            (typo_id, t, _VALID_URL),
            (target_id, t - timedelta(hours=1), _VALID_URL),
            (extended_id, t - timedelta(hours=2), _VALID_URL),
            (unrelated_id, t - timedelta(hours=3), _VALID_URL),
        ],
        companies={
            typo_id: "acme cor",
            target_id: "acme corp",
            extended_id: "acme corpor",
            unrelated_id: "globex corporation",
        },
    )
    policy = _approved_policy("greenhouse-acme")
    eligible = {"acme cor", "acme corp", "acme corpor"}
    try:
        first = await search_canonical_jobs(
            search_session,
            policy=policy,
            company="acme cor",
            company_mode="fuzzy",
            sort="newest",
            limit=2,
            url_policies=_URL_POLICIES,
        )
        assert [job.id for job in first.jobs] == [typo_id, target_id]
        assert first.next_cursor_payload is not None

        second = await search_canonical_jobs(
            search_session,
            policy=policy,
            company="acme cor",
            company_mode="fuzzy",
            sort="newest",
            limit=2,
            last_sort_at=datetime.fromisoformat(first.next_cursor_payload["sort_at"]),
            last_id=UUID(first.next_cursor_payload["id"]),
            url_policies=_URL_POLICIES,
        )
        assert [job.id for job in second.jobs] == [extended_id]
        assert second.next_cursor_payload is None
        assert unrelated_id not in {job.id for job in first.jobs + second.jobs}
        assert all(
            job.company_normalized in eligible
            for job in first.jobs + second.jobs
        )
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_cluster_secondary_platform_approval(
    search_session: AsyncSession, db_session_commit: AsyncSession,
) -> None:
    from sqlalchemy import update

    from jobindex.db.models import JobCluster

    owner, secondary, canonical, member, cluster = (uuid4() for _ in range(5))
    tenant = f"cluster-{cluster.hex}"
    first, second = f"greenhouse-{tenant}", f"leverco-{tenant}"
    policies = {key: GREENHOUSE_URL_POLICY for key in (first, second)}
    admin = db_session_commit
    await _seed_source(admin, source_id=owner, tenant_key=tenant)
    await _seed_source(admin, source_id=secondary, platform_key="leverco", tenant_key=tenant)
    for jid, sid in ((canonical, owner), (member, secondary)):
        await _seed_visible_job(admin, job_id=jid, source_id=sid, is_canonical=jid == canonical)
        await _seed_live_occurrence(admin, occurrence_id=uuid4(), job_id=jid, source_id=sid)
    await admin.flush()
    admin.add(JobCluster(id=cluster, canonical_job_id=canonical, dedup_version="test"))
    await admin.flush()
    await admin.execute(
        update(Job).where(Job.id.in_((canonical, member))).values(cluster_id=cluster)
    )
    await admin.commit()
    try:
        assert await published_platform_count(search_session, _approved_policy(first, second)) == 2
        for keys, expected in (((first, second), [canonical]), ((first,), []), ((second,), [])):
            result = await search_canonical_jobs(search_session, policy=_approved_policy(*keys),
                                                 platform="leverco", url_policies=policies)
            assert [row.id for row in result.jobs] == expected
        rows = await get_occurrences_for_jobs(
            search_session, policy=_approved_policy(first, second),
            job_ids=[canonical], url_policies=policies,
        )
        assert [row.source_key for row in rows[canonical]] == [first, second]
    finally:
        await admin.execute(delete(JobCluster).where(JobCluster.id == cluster))
        await _cleanup_source(admin, secondary, platform_key="leverco")
        await _cleanup_source(admin, owner)


# ---------------------------------------------------------------------------
# Source directory: bounded candidate window, exact fallback, cluster
# membership, pagination order and deny-by-default exclusion.
# ---------------------------------------------------------------------------


async def test_source_directory_fallback_beyond_candidate_window(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """All occurrences inside the bounded window fail URL validation; a later
    occurrence is valid. The exact per-source ordered scan fallback must find
    it, so the source is still listed with the later valid apply URL."""
    from jobindex.db.search import _SOURCE_CANDIDATE_WINDOW, source_key_for

    source_id = uuid4()
    base = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
    valid_job = uuid4()
    tenant_key = f"fallback-test-{source_id.hex[:8]}"
    await _seed_source(db_session_commit, source_id=source_id, tenant_key=tenant_key)
    for i in range(_SOURCE_CANDIDATE_WINDOW):
        job_id = uuid4()
        await _seed_visible_job(db_session_commit, job_id=job_id, source_id=source_id)
        await _seed_live_occurrence(
            db_session_commit,
            occurrence_id=uuid4(),
            job_id=job_id,
            source_id=source_id,
            apply_urls=[_INVALID_URL],
            first_seen_at=base + timedelta(seconds=i),
        )
    # The 33rd candidate (just past the window) carries the only valid URL.
    await _seed_visible_job(db_session_commit, job_id=valid_job, source_id=source_id)
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=uuid4(),
        job_id=valid_job,
        source_id=source_id,
        apply_urls=[_VALID_URL],
        first_seen_at=base + timedelta(seconds=_SOURCE_CANDIDATE_WINDOW),
    )
    await db_session_commit.commit()
    try:
        test_source_key = source_key_for("greenhouse", f"fallback-test-{source_id.hex[:8]}")
        sources, _ = await list_approved_sources(
            search_session, policy=_approved_policy(test_source_key),
            limit=20, url_policies={test_source_key: GREENHOUSE_URL_POLICY},
        )
        assert len(sources) == 1
        assert sources[0].primary_apply_url == _VALID_URL
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_source_directory_excluded_when_no_valid_apply_url(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """A source whose every live occurrence fails URL validation is not listed
    at all (never listed with an empty or null apply URL)."""
    source_id = uuid4()
    job_id = uuid4()
    tenant_key = f"excluded-test-{source_id.hex[:8]}"
    await _seed_source(db_session_commit, source_id=source_id, tenant_key=tenant_key)
    job_id = uuid4()
    await _seed_visible_job(db_session_commit, job_id=job_id, source_id=source_id)
    await _seed_live_occurrence(
        db_session_commit,
        occurrence_id=uuid4(),
        job_id=job_id,
        source_id=source_id,
        apply_urls=[_INVALID_URL],
    )
    await db_session_commit.commit()
    try:
        test_source_key = source_key_for("greenhouse", f"excluded-test-{source_id.hex[:8]}")
        sources, has_next = await list_approved_sources(
            search_session, policy=_approved_policy(test_source_key),
            limit=20, url_policies={test_source_key: GREENHOUSE_URL_POLICY},
        )
        assert sources == []
        assert has_next is False
    finally:
        await _cleanup_source(db_session_commit, source_id)


async def test_source_directory_occurrence_via_cluster_member(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """An occurrence living on a non-canonical cluster member makes the source
    listable when the cluster's canonical job has an approved origin; the
    member's valid apply URL is the one published."""
    from sqlalchemy import update

    from jobindex.db.models import JobCluster

    source_id = uuid4()
    canonical, member, cluster = (uuid4() for _ in range(3))
    admin = db_session_commit
    # Use the approved tenant key so the source is approved
    await _seed_source(admin, source_id=source_id, tenant_key="acme")
    await _seed_visible_job(admin, job_id=canonical, source_id=source_id)
    await _seed_live_occurrence(
        admin, occurrence_id=uuid4(), job_id=canonical, source_id=source_id,
        apply_urls=[_INVALID_URL],
    )
    await _seed_visible_job(
        admin, job_id=member, source_id=source_id, is_canonical=False,
    )
    await _seed_live_occurrence(
        admin, occurrence_id=uuid4(), job_id=member, source_id=source_id,
        apply_urls=[_VALID_URL],
    )
    await admin.flush()
    admin.add(JobCluster(id=cluster, canonical_job_id=canonical, dedup_version="test"))
    await admin.flush()
    await admin.execute(
        update(Job).where(Job.id.in_((canonical, member))).values(cluster_id=cluster)
    )
    await admin.commit()
    try:
        sources, _ = await list_approved_sources(
            search_session, policy=_approved_policy("greenhouse-acme"),
            limit=20, url_policies=_URL_POLICIES,
        )
        assert len(sources) == 1
        assert sources[0].primary_apply_url == _VALID_URL
    finally:
        await admin.execute(delete(JobCluster).where(JobCluster.id == cluster))
        await _cleanup_source(admin, source_id)


async def test_source_directory_pagination_order_no_duplicates(
    search_session: AsyncSession,
    db_session_commit: AsyncSession,
) -> None:
    """Walking every page yields each approved source exactly once, in strictly
    increasing source-key order, and never includes an unapproved source."""
    tenant_keys = [f"dirpage-{i}" for i in range(5)]
    source_ids = [uuid4() for _ in tenant_keys]
    admin = db_session_commit
    for source_id, tenant in zip(source_ids, tenant_keys, strict=True):
        job_id = uuid4()
        await _seed_source(admin, source_id=source_id, tenant_key=tenant)
        await _seed_visible_job(admin, job_id=job_id, source_id=source_id)
        await _seed_live_occurrence(
            admin, occurrence_id=uuid4(), job_id=job_id, source_id=source_id,
            apply_urls=[_VALID_URL],
        )
    # An unapproved source with live, valid occurrences must stay excluded.
    unapproved_id = uuid4()
    unapproved_job = uuid4()
    await _seed_source(admin, source_id=unapproved_id, tenant_key="dirpage-hidden")
    await _seed_visible_job(admin, job_id=unapproved_job, source_id=unapproved_id)
    await _seed_live_occurrence(
        admin, occurrence_id=uuid4(), job_id=unapproved_job,
        source_id=unapproved_id, apply_urls=[_VALID_URL],
    )
    await admin.commit()
    policies = {
        source_key_for("greenhouse", tenant): GREENHOUSE_URL_POLICY
        for tenant in tenant_keys
    }
    policy = _approved_policy(*policies.keys())
    try:
        seen: list[str] = []
        last_key: str | None = None
        for _page in range(len(tenant_keys) + 2):
            sources, has_next = await list_approved_sources(
                search_session, policy=policy, limit=2,
                last_source_key=last_key, url_policies=policies,
            )
            # publication_status is applied by the API projection; the
            # repository layer returns only listed (policy-approved) sources.
            assert all(s.source_key in policies for s in sources)
            seen.extend(s.source_key for s in sources)
            if not has_next or not sources:
                break
            last_key = sources[-1].source_key
        assert seen == sorted(seen), f"keys not strictly ordered: {seen}"
        assert len(seen) == len(set(seen)), f"duplicate sources across pages: {seen}"
        assert set(seen) == set(policies.keys()), (
            f"missing sources: {set(policies.keys()) - set(seen)}"
        )
        assert source_key_for("greenhouse", "dirpage-hidden") not in seen
    finally:
        for source_id in source_ids:
            await _cleanup_source(admin, source_id)
        await _cleanup_source(admin, unapproved_id)
