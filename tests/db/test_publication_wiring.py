"""WS-A acceptance suite: record-backed publication wiring, no overrides.

JI-PROMPT-2026-12-08-06 Workstream A (SEC-26…33, F-KS-01…07).
These tests exercise the actual application wiring: routes load the
effective policy from ``publication_effective_policy`` per request,
URL policies resolve from the platform registry, and approvals are
real append-only records. No policy dependency overrides and no
manual URL-policy registry population anywhere in this file.

Requires disposable PostgreSQL (16 or 17) migrated to the M-F1 head
with CI search-role grants applied (search_reader view SELECT, base
record table denied). Each test uses a unique tenant so append-only
record history never interferes across tests.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from json import dumps as _json
from uuid import uuid4

import pytest
from sqlalchemy import delete, event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.api.app import create_local_search_app
from jobindex.db.enums import (
    EmploymentType as DBEmploymentType,
    JobStatus,
    RemoteStatus as DBRemoteStatus,
    SalaryPeriod as DBSalaryPeriod,
    SourceHealth,
    TenantStatus,
    TransportClass,
)
from jobindex.db.models import Job, JobOccurrence, Source
from jobindex.db.publication_recording import (
    build_policy_from_records,
    list_publication_records,
    load_effective_policy,
    record_publication_decision,
)
from jobindex.db.search import source_key_for

pytestmark = pytest.mark.db

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def local_search(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBINDEX_SEARCH_LIMITER_MODE", "local")


def _tenant() -> str:
    return f"wsa{uuid4().hex[:12]}"


def _url(tenant: str, n: int = 123) -> str:
    return f"https://boards.greenhouse.io/{tenant}/jobs/{n}"


async def _seed_source(
    session: AsyncSession,
    *,
    tenant: str,
    enabled: bool = True,
    tenant_status: TenantStatus = TenantStatus.VALIDATED,
) -> object:
    source_id = uuid4()
    session.add(
        Source(
            id=source_id,
            platform_key="greenhouse",
            tenant_key=tenant,
            display_name=f"WS-A {tenant}",
            entry_url=f"https://boards.greenhouse.io/{tenant}",
            transport_class=TransportClass.API_JSON,
            connector="greenhouse",
            tenant_status=tenant_status,
            health=SourceHealth.HEALTHY,
            enabled=enabled,
        )
    )
    await session.flush()
    return source_id


async def _seed_job(
    session: AsyncSession,
    *,
    source_id: object,
    tenant: str,
    title: str = "WS-A Engineer",
) -> object:
    job_id = uuid4()
    session.add(
        Job(
            id=job_id,
            origin_source_id=source_id,
            origin_external_id=f"ext-{job_id}",
            title=title,
            company="WS-A Corp",
            company_normalized="ws-a corp",
            city_raw="Berlin",
            region_raw="Berlin",
            country_code="DE",
            location_raw="Berlin, Germany",
            remote_status=DBRemoteStatus.HYBRID,
            employment_type=DBEmploymentType.FULL_TIME,
            salary_min=Decimal("70000.00"),
            salary_max=Decimal("90000.00"),
            salary_currency="EUR",
            salary_period=DBSalaryPeriod.YEAR,
            salary_is_estimated=False,
            posted_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
            status=JobStatus.OPEN,
            is_canonical=True,
            content_hash=sha256(
                _json({"job_id": str(job_id), "source_id": str(source_id)}).encode()
            ).digest(),
        )
    )
    await session.flush()
    return job_id


async def _seed_occurrence(
    session: AsyncSession,
    *,
    job_id: object,
    source_id: object,
    tenant: str,
    apply_url: str | None = None,
    is_live: bool = True,
) -> object:
    occurrence_id = uuid4()
    url = apply_url if apply_url is not None else _url(tenant)
    session.add(
        JobOccurrence(
            id=occurrence_id,
            job_id=job_id,
            source_id=source_id,
            external_id=f"ext-{occurrence_id}",
            source_url=url,
            apply_urls=[url],
            title_as_posted="WS-A Engineer",
            location_as_posted="Berlin, Germany",
            first_seen_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
            last_seen_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
            is_live=is_live,
        )
    )
    await session.flush()
    return occurrence_id


async def _decide(
    session: AsyncSession,
    tenant: str,
    decision: str,
    *,
    decided_at: datetime | None = None,
) -> None:
    await record_publication_decision(
        session,
        platform_key="greenhouse",
        tenant_key=tenant,
        decision=decision,
        decided_by="ws-a-test",
        evidence_ref="ws-a-acceptance",
        rationale="ws-a acceptance",
        decided_at=decided_at,
    )
    await session.commit()


async def _cleanup(
    session: AsyncSession, source_ids: list[object]
) -> None:
    for source_id in source_ids:
        await session.execute(
            delete(JobOccurrence).where(JobOccurrence.source_id == source_id)
        )
    for source_id in source_ids:
        await session.execute(delete(Job).where(Job.origin_source_id == source_id))
    for source_id in source_ids:
        await session.execute(delete(Source).where(Source.id == source_id))
    await session.commit()


def _app():
    from jobindex.settings import get_search_settings

    app = create_local_search_app()

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "test-secret"

        def require_search_database_url(self) -> str:
            return os.environ["JOBINDEX_SEARCH_DATABASE_URL"]

    app.dependency_overrides[get_search_settings] = lambda: _Settings()
    return app


async def _client():
    from httpx import ASGITransport, AsyncClient

    return AsyncClient(transport=ASGITransport(app=_app()), base_url="http://test")


async def _seed_visible(
    session: AsyncSession, tenant: str, **source_kwargs: object
) -> tuple[object, object]:
    source_id = await _seed_source(session, tenant=tenant, **source_kwargs)  # type: ignore[arg-type]
    job_id = await _seed_job(session, source_id=source_id, tenant=tenant)
    await _seed_occurrence(session, job_id=job_id, source_id=source_id, tenant=tenant)
    await session.commit()
    return source_id, job_id


# ---------------------------------------------------------------------------
# Positive / negative controls + revocation (F-KS-01/02/05)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_approved_source_visible_everywhere(
    db_session_commit: AsyncSession,
) -> None:
    tenant = _tenant()
    source_id, job_id = await _seed_visible(db_session_commit, tenant)
    try:
        async with await _client() as client:
            # Unapproved negative control first: invisible everywhere.
            resp = await client.get("/v1/jobs")
            assert resp.status_code == 200
            assert all(j["id"] != str(job_id) for j in resp.json()["jobs"])
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 404

            await _decide(db_session_commit, tenant, "approve")

            resp = await client.get("/v1/jobs")
            assert resp.status_code == 200
            assert any(j["id"] == str(job_id) for j in resp.json()["jobs"])
            detail = await client.get(f"/v1/jobs/{job_id}")
            assert detail.status_code == 200
            sources = await client.get("/v1/sources")
            assert any(
                s["key"] == source_key_for("greenhouse", tenant)
                for s in sources.json()["sources"]
            )
    finally:
        await _decide(db_session_commit, tenant, "revoke")
        await _cleanup(db_session_commit, [source_id])


@pytest.mark.asyncio
async def test_revoke_effective_next_request_and_detail(
    db_session_commit: AsyncSession,
) -> None:
    tenant = _tenant()
    source_id, job_id = await _seed_visible(db_session_commit, tenant)
    await _decide(db_session_commit, tenant, "approve")
    try:
        async with await _client() as client:
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 200
            await _decide(db_session_commit, tenant, "revoke")
            # Very next request observes the revoke (no cached policy).
            resp = await client.get("/v1/jobs")
            assert resp.status_code == 200
            assert all(j["id"] != str(job_id) for j in resp.json()["jobs"])
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 404
    finally:
        await _cleanup(db_session_commit, [source_id])


@pytest.mark.asyncio
async def test_cursor_continuation_after_revoke(
    db_session_commit: AsyncSession,
) -> None:
    tenant = _tenant()
    source_id = await _seed_source(db_session_commit, tenant=tenant)
    job_ids = []
    for n in (1, 2):
        job_id = await _seed_job(
            db_session_commit, source_id=source_id, tenant=tenant,
            title=f"WS-A Engineer {n}",
        )
        await _seed_occurrence(
            db_session_commit, job_id=job_id, source_id=source_id,
            tenant=tenant, apply_url=_url(tenant, n),
        )
        job_ids.append(job_id)
    await db_session_commit.commit()
    await _decide(db_session_commit, tenant, "approve")
    try:
        async with await _client() as client:
            page1 = await client.get("/v1/jobs?limit=1")
            assert page1.status_code == 200
            cursor = page1.json()["next_cursor"]
            assert cursor
            await _decide(db_session_commit, tenant, "revoke")
            page2 = await client.get(f"/v1/jobs?limit=1&cursor={cursor}")
            # Pre-revoke cursor: 200, revoked source excluded, no 500.
            assert page2.status_code == 200
            assert page2.json()["jobs"] == []
    finally:
        await _cleanup(db_session_commit, [source_id])


@pytest.mark.asyncio
async def test_mixed_source_cluster_and_origin_revocation(
    db_session_commit: AsyncSession,
) -> None:
    tenant_a, tenant_b = _tenant(), _tenant()
    source_a = await _seed_source(db_session_commit, tenant=tenant_a)
    source_b = await _seed_source(db_session_commit, tenant=tenant_b)
    job_id = await _seed_job(
        db_session_commit, source_id=source_a, tenant=tenant_a
    )
    await _seed_occurrence(
        db_session_commit, job_id=job_id, source_id=source_a, tenant=tenant_a
    )
    await _seed_occurrence(
        db_session_commit, job_id=job_id, source_id=source_b, tenant=tenant_b
    )
    await db_session_commit.commit()
    await _decide(db_session_commit, tenant_a, "approve")
    await _decide(db_session_commit, tenant_b, "approve")
    try:
        async with await _client() as client:
            detail = await client.get(f"/v1/jobs/{job_id}")
            assert detail.status_code == 200
            keys = {
                o["source_key"] for o in detail.json()["occurrences"]
            }
            assert keys == {
                source_key_for("greenhouse", tenant_a),
                source_key_for("greenhouse", tenant_b),
            }
            # Revoke the non-origin occurrence source: job survives on A.
            await _decide(db_session_commit, tenant_b, "revoke")
            detail = await client.get(f"/v1/jobs/{job_id}")
            assert detail.status_code == 200
            keys = {o["source_key"] for o in detail.json()["occurrences"]}
            assert keys == {source_key_for("greenhouse", tenant_a)}
            # Revoke the canonical origin: job invisible even though B
            # is re-approved (origin must independently satisfy policy).
            await _decide(db_session_commit, tenant_b, "approve")
            await _decide(db_session_commit, tenant_a, "revoke")
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 404
    finally:
        await _decide(db_session_commit, tenant_a, "revoke")
        await _decide(db_session_commit, tenant_b, "revoke")
        await _cleanup(db_session_commit, [source_a, source_b])


@pytest.mark.asyncio
async def test_url_invalid_occurrence_excluded_sibling_serves(
    db_session_commit: AsyncSession,
) -> None:
    tenant = _tenant()
    source_id = await _seed_source(db_session_commit, tenant=tenant)
    job_id = await _seed_job(
        db_session_commit, source_id=source_id, tenant=tenant
    )
    await _seed_occurrence(
        db_session_commit, job_id=job_id, source_id=source_id, tenant=tenant
    )
    await _seed_occurrence(
        db_session_commit, job_id=job_id, source_id=source_id, tenant=tenant,
        apply_url="https://evil.example.com/jobs/9",
    )
    await db_session_commit.commit()
    await _decide(db_session_commit, tenant, "approve")
    try:
        async with await _client() as client:
            detail = await client.get(f"/v1/jobs/{job_id}")
            assert detail.status_code == 200
            urls = [o["apply_url"] for o in detail.json()["occurrences"]]
            assert urls == [_url(tenant)]
    finally:
        await _decide(db_session_commit, tenant, "revoke")
        await _cleanup(db_session_commit, [source_id])


# ---------------------------------------------------------------------------
# Ordering, republication, synthetic exclusion (F-KS-03/04)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_backdated_and_duplicate_approvals(
    db_session_commit: AsyncSession,
) -> None:
    tenant = _tenant()
    source_id, job_id = await _seed_visible(db_session_commit, tenant)
    try:
        await _decide(db_session_commit, tenant, "approve", decided_at=T0)
        await _decide(
            db_session_commit, tenant, "approve",
            decided_at=T0 + timedelta(hours=1),
        )
        async with await _client() as client:
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 200
            await _decide(
                db_session_commit, tenant, "revoke",
                decided_at=T0 + timedelta(days=2),
            )
            # Backdated approve recorded after the revoke: still revoked.
            await _decide(
                db_session_commit, tenant, "approve",
                decided_at=T0 + timedelta(days=1),
            )
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 404
            # Fresh approve (newer decision) legitimately re-approves.
            await _decide(
                db_session_commit, tenant, "approve",
                decided_at=T0 + timedelta(days=3),
            )
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 200
    finally:
        await _decide(db_session_commit, tenant, "revoke")
        await _cleanup(db_session_commit, [source_id])


@pytest.mark.asyncio
async def test_synthetic_source_never_publishable(
    db_session_commit: AsyncSession,
) -> None:
    tenant = "__wsa_validation__"
    source_id, job_id = await _seed_visible(db_session_commit, tenant)
    try:
        # Write path rejects synthetic approvals outright.
        with pytest.raises(ValueError, match="synthetic"):
            await _decide(db_session_commit, tenant, "approve")
        await db_session_commit.rollback()
        # Simulate a pre-CHECK erroneous record: drop the constraint,
        # insert, re-add NOT VALID. The view must still exclude it.
        await db_session_commit.execute(
            text(
                "ALTER TABLE publication_approval_record DROP CONSTRAINT "
                "ck_publication_approval_record_tenant_not_synthetic"
            )
        )
        await db_session_commit.execute(
            text(
                "INSERT INTO publication_approval_record "
                "(platform_key, tenant_key, source_key, decision, decided_by, "
                "evidence_ref, rationale) VALUES ('greenhouse', :t, :k, "
                "'approve', 'test', 'test', 'erroneous')"
            ),
            {"t": tenant, "k": source_key_for("greenhouse", tenant)},
        )
        await db_session_commit.execute(
            text(
                "ALTER TABLE publication_approval_record ADD CONSTRAINT "
                "ck_publication_approval_record_tenant_not_synthetic "
                "CHECK (tenant_key !~ '^__.*__$') NOT VALID"
            )
        )
        await db_session_commit.commit()
        async with await _client() as client:
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 404
            resp = await client.get("/v1/jobs")
            assert all(j["id"] != str(job_id) for j in resp.json()["jobs"])
    finally:
        # Remove the erroneous record and restore the validated CHECK.
        await db_session_commit.execute(
            text(
                "ALTER TABLE publication_approval_record DISABLE TRIGGER "
                "publication_approval_record_no_update_delete"
            )
        )
        await db_session_commit.execute(
            text(
                "DELETE FROM publication_approval_record WHERE tenant_key = :t"
            ),
            {"t": tenant},
        )
        await db_session_commit.execute(
            text(
                "ALTER TABLE publication_approval_record ENABLE TRIGGER "
                "publication_approval_record_no_update_delete"
            )
        )
        await db_session_commit.execute(
            text(
                "ALTER TABLE publication_approval_record VALIDATE CONSTRAINT "
                "ck_publication_approval_record_tenant_not_synthetic"
            )
        )
        await db_session_commit.commit()
        await _cleanup(db_session_commit, [source_id])


# ---------------------------------------------------------------------------
# Fail-closed behaviour, headers, role isolation (F-KS-06/07, SEC-33)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_no_store_headers_on_all_response_classes(
    db_session_commit: AsyncSession,
) -> None:
    tenant = _tenant()
    source_id, job_id = await _seed_visible(db_session_commit, tenant)
    await _decide(db_session_commit, tenant, "approve")
    try:
        async with await _client() as client:
            ok = await client.get(f"/v1/jobs/{job_id}")
            assert ok.status_code == 200
            assert ok.headers["cache-control"] == "no-store"
            missing = await client.get(f"/v1/jobs/{uuid4()}")
            assert missing.status_code == 404
            assert missing.headers["cache-control"] == "no-store"
            invalid = await client.get("/v1/jobs?limit=999")
            assert invalid.status_code == 422
            assert invalid.headers["cache-control"] == "no-store"
            listing = await client.get("/v1/jobs")
            assert listing.headers["cache-control"] == "no-store"
    finally:
        await _decide(db_session_commit, tenant, "revoke")
        await _cleanup(db_session_commit, [source_id])


@pytest.mark.asyncio
async def test_policy_view_missing_fails_closed_503(
    db_session_commit: AsyncSession,
) -> None:
    tenant = _tenant()
    source_id, job_id = await _seed_visible(db_session_commit, tenant)
    await _decide(db_session_commit, tenant, "approve")
    try:
        await db_session_commit.execute(
            text("DROP VIEW public.publication_effective_policy")
        )
        await db_session_commit.commit()
        async with await _client() as client:
            resp = await client.get("/v1/jobs")
            # Fail closed: 503, never a 200 empty-policy success.
            assert resp.status_code == 503
            assert resp.headers["cache-control"] == "no-store"
    finally:
        # Recreate the view exactly as M-F1 defines it.
        await db_session_commit.execute(
            text(
                """
                CREATE VIEW public.publication_effective_policy
                WITH (security_barrier = true) AS
                SELECT latest.source_key, latest.platform_key
                FROM (
                    SELECT DISTINCT ON (r.source_key)
                        r.source_key, r.platform_key, r.decision,
                        r.decided_at, r.recorded_at
                    FROM public.publication_approval_record AS r
                    WHERE r.tenant_key !~ '^__.*__$'
                    ORDER BY r.source_key, r.decided_at DESC,
                             r.recorded_at DESC, r.record_seq DESC
                ) AS latest
                WHERE latest.decision = 'approve'
                  AND NOT EXISTS (
                      SELECT 1
                      FROM public.publication_approval_record AS conflict
                      WHERE conflict.source_key = latest.source_key
                        AND conflict.decided_at = latest.decided_at
                        AND conflict.recorded_at = latest.recorded_at
                        AND conflict.decision <> latest.decision
                  )
                """
            )
        )
        await db_session_commit.execute(
            text(
                "ALTER VIEW public.publication_effective_policy "
                "OWNER TO publication_policy_owner"
            )
        )
        await db_session_commit.execute(
            text(
                "REVOKE ALL ON TABLE public.publication_effective_policy "
                "FROM PUBLIC"
            )
        )
        await db_session_commit.execute(
            text(
                "GRANT SELECT ON TABLE public.publication_effective_policy "
                "TO search_reader"
            )
        )
        await db_session_commit.commit()
        async with await _client() as client:
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 200
        await _decide(db_session_commit, tenant, "revoke")
        await _cleanup(db_session_commit, [source_id])


@pytest.mark.asyncio
async def test_search_reader_role_isolation(
    db_engine: object,
) -> None:
    """search_reader: view positive control, base table exact 42501."""
    from sqlalchemy.ext.asyncio import create_async_engine

    search_url = os.environ["JOBINDEX_SEARCH_DATABASE_URL"]
    engine = create_async_engine(search_url)
    try:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT source_key, platform_key "
                        "FROM publication_effective_policy LIMIT 1"
                    )
                )
            ).all()
            assert isinstance(rows, list)
            # Base table: exact SQLSTATE 42501 (not 42P01).
            with pytest.raises(DBAPIError) as excinfo:
                await conn.execute(
                    text("SELECT source_key FROM publication_approval_record")
                )
            assert excinfo.value.orig.sqlstate == "42501"  # type: ignore[union-attr]
            await conn.rollback()
            # View exposes no approval metadata columns.
            with pytest.raises(DBAPIError) as excinfo:
                await conn.execute(
                    text("SELECT decided_by FROM publication_effective_policy")
                )
            assert excinfo.value.orig.sqlstate == "42703"  # type: ignore[union-attr]
            await conn.rollback()
            # No write access through the view.
            with pytest.raises(DBAPIError):
                await conn.execute(
                    text(
                        "INSERT INTO publication_effective_policy "
                        "(source_key, platform_key) VALUES ('x-y', 'x')"
                    )
                )
            await conn.rollback()
    finally:
        await engine.dispose()


# ---------------------------------------------------------------------------
# Snapshot semantics, retry re-resolution, extraction separation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_snapshot_semantics_and_multiworker_bound(
    db_session_commit: AsyncSession,
) -> None:
    """Revocation bound: post-commit transactions see it; in-flight
    snapshots finish on their snapshot; never across requests."""
    from sqlalchemy.ext.asyncio import create_async_engine

    tenant = _tenant()
    source_id, job_id = await _seed_visible(db_session_commit, tenant)
    await _decide(db_session_commit, tenant, "approve")
    engine = create_async_engine(os.environ["JOBINDEX_SEARCH_DATABASE_URL"])
    try:
        async with engine.connect() as worker1:
            await worker1.execute(text("BEGIN ISOLATION LEVEL REPEATABLE READ"))
            policy1 = await load_effective_policy(worker1)  # type: ignore[arg-type]
            assert policy1.is_source_approved(
                source_key_for("greenhouse", tenant)
            )
            # Revoke commits while worker1's snapshot is open.
            await _decide(db_session_commit, tenant, "revoke")
            # In-flight snapshot still sees its consistent state...
            policy1b = await load_effective_policy(worker1)  # type: ignore[arg-type]
            assert policy1b.is_source_approved(
                source_key_for("greenhouse", tenant)
            )
            await worker1.rollback()
        # ...but every transaction starting after the commit sees it.
        async with engine.connect() as worker2:
            policy2 = await load_effective_policy(worker2)  # type: ignore[arg-type]
            assert not policy2.is_source_approved(
                source_key_for("greenhouse", tenant)
            )
        async with await _client() as client:
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 404
    finally:
        await engine.dispose()
        await _cleanup(db_session_commit, [source_id])


@pytest.mark.asyncio
async def test_retry_reresolves_policy(
    db_session_commit: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A disconnect retry re-loads policy in its fresh snapshot."""
    from jobindex.db import search_session as ss

    tenant = _tenant()
    source_id, job_id = await _seed_visible(db_session_commit, tenant)
    await _decide(db_session_commit, tenant, "approve")

    class _Settings:
        search_read_retries = 1
        search_deadline_budget_s = 30.0

        def require_search_database_url(self) -> str:
            return os.environ["JOBINDEX_SEARCH_DATABASE_URL"]

        def require_search_pool_class(self) -> str:
            return "nullpool"

        search_connect_timeout_s = 3.0
        search_statement_timeout_s = 10.0
        search_pool_size = 5
        search_max_overflow = 5
        search_pool_pre_ping = True
        search_pool_recycle_s = 1800

    monkeypatch.setattr(ss, "get_search_settings", lambda: _Settings())
    monkeypatch.setattr(
        "jobindex.db.search_session.get_search_settings", lambda: _Settings()
    )
    attempts: list[bool] = []

    async def operation(session: AsyncSession) -> bool:
        policy = await load_effective_policy(session)
        approved = policy.is_source_approved(
            source_key_for("greenhouse", tenant)
        )
        attempts.append(approved)
        if len(attempts) == 1:
            # Revoke lands, then the attempt disconnects: the retry
            # must re-resolve and observe the revocation.
            await _decide(db_session_commit, tenant, "revoke")
            raise ConnectionError("connection lost")
        return approved

    try:
        result = await ss.run_readonly_with_retry(operation)
        assert attempts == [True, False]
        assert result is False
    finally:
        await _cleanup(db_session_commit, [source_id])


@pytest.mark.asyncio
async def test_extraction_enablement_is_not_publication(
    db_session_commit: AsyncSession,
) -> None:
    """enabled=false / candidate tenant: approved source still visible.

    Publication permission comes from records only (F-KS-05); the
    kill-switch is a revoke record, not source disablement.
    """
    tenant = _tenant()
    source_id, job_id = await _seed_visible(
        db_session_commit,
        tenant,
        enabled=False,
        tenant_status=TenantStatus.CANDIDATE,
    )
    await _decide(db_session_commit, tenant, "approve")
    try:
        async with await _client() as client:
            assert (await client.get(f"/v1/jobs/{job_id}")).status_code == 200
    finally:
        await _decide(db_session_commit, tenant, "revoke")
        await _cleanup(db_session_commit, [source_id])


# ---------------------------------------------------------------------------
# View/fold parity + query-count bound
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_view_matches_python_fold(
    db_session_commit: AsyncSession,
) -> None:
    """Effective-policy view ≡ build_policy_from_records on shared sets."""
    tenants = [_tenant() for _ in range(4)]
    ambiguous = _tenant()
    try:
        await _decide(db_session_commit, tenants[0], "approve", decided_at=T0)
        await _decide(db_session_commit, tenants[1], "approve", decided_at=T0)
        await _decide(
            db_session_commit, tenants[1], "revoke",
            decided_at=T0 + timedelta(days=1),
        )
        await _decide(
            db_session_commit, tenants[2], "revoke", decided_at=T0
        )
        await _decide(
            db_session_commit, tenants[3], "approve",
            decided_at=T0 + timedelta(days=2),
        )
        await _decide(
            db_session_commit, tenants[3], "approve",
            decided_at=T0 + timedelta(days=1),
        )
        # Ambiguous group: identical decided_at + recorded_at, conflict.
        for decision in ("approve", "revoke"):
            await db_session_commit.execute(
                text(
                    "INSERT INTO publication_approval_record "
                    "(platform_key, tenant_key, source_key, decision, "
                    "decided_by, decided_at, evidence_ref, rationale, "
                    "recorded_at) VALUES ('greenhouse', :t, :k, :d, "
                    "'test', :ts, 'test', 'ambiguous', :ts)"
                ),
                {
                    "t": ambiguous,
                    "k": source_key_for("greenhouse", ambiguous),
                    "d": decision,
                    "ts": T0 + timedelta(days=1),
                },
            )
        await db_session_commit.commit()

        view_keys = {
            row[0]
            for row in (
                await db_session_commit.execute(
                    text("SELECT source_key FROM publication_effective_policy")
                )
            ).all()
        }
        records = await list_publication_records(db_session_commit, limit=100000)
        fold_keys = set(build_policy_from_records(records).approved_keys)
        assert view_keys == fold_keys
        assert source_key_for("greenhouse", tenants[0]) in view_keys
        assert source_key_for("greenhouse", tenants[1]) not in view_keys
        assert source_key_for("greenhouse", ambiguous) not in view_keys
    finally:
        for tenant in [*tenants, ambiguous]:
            await _decide(db_session_commit, tenant, "revoke")


@pytest.mark.asyncio
async def test_policy_load_is_one_statement(
    db_session_commit: AsyncSession,
) -> None:
    """Policy load adds exactly one statement to a search request."""
    tenant = _tenant()
    source_id, job_id = await _seed_visible(db_session_commit, tenant)
    await _decide(db_session_commit, tenant, "approve")
    statements: list[str] = []

    def _count(conn: object, cursor: object, statement: str, *args: object) -> None:
        statements.append(statement)

    from sqlalchemy import Engine

    event.listen(Engine, "before_cursor_execute", _count)
    try:
        async with await _client() as client:
            resp = await client.get("/v1/jobs")
            assert resp.status_code == 200
    finally:
        event.remove(Engine, "before_cursor_execute", _count)
        await _decide(db_session_commit, tenant, "revoke")
        await _cleanup(db_session_commit, [source_id])
    policy_statements = [
        s for s in statements if "publication_effective_policy" in s
    ]
    assert len(policy_statements) == 1
    assert len(statements) <= 12
