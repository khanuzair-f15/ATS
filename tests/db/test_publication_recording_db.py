"""Disposable-DB tests for publication approval recording (U-16).

Runs against a migrated disposable PostgreSQL (migration 0022 applied by
the test harness). Every platform/tenant/source key here is synthetic and
unique per test; no real source is approved. ``db_session`` rolls back its
outer transaction, so nothing persists between tests.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.db.enums import SourceHealth, TenantStatus, TransportClass
from jobindex.db.models import PublicationApprovalRecord, Source
from jobindex.db.publication_recording import (
    PublicationDecision,
    list_publication_records,
    load_publication_policy,
    record_publication_decision,
)
from jobindex.db.search import resolve_approved_source_ids, source_key_for

pytestmark = pytest.mark.db

T0 = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)


def _synthetic_keys() -> tuple[str, str, str]:
    """Unique synthetic (platform_key, tenant_key, source_key) per test."""
    suffix = uuid4().hex[:8]
    platform_key = f"pubtest{suffix}"
    tenant_key = f"tenant-{suffix}"
    return platform_key, tenant_key, source_key_for(platform_key, tenant_key)


async def _seed_platform(session: AsyncSession, platform_key: str) -> None:
    await session.execute(
        text(
            """
            INSERT INTO platform (
                key, display_name, family, class, wave, transport,
                auth_kind, coverage_state, coverage_reason, notes
            )
            VALUES (
                :key, 'Publication Test', 'ats', 'C1', 'S3', 'api_json',
                'none', 'outstanding', 'synthetic test platform', 'test'
            )
            ON CONFLICT (key) DO NOTHING
            """
        ),
        {"key": platform_key},
    )
    await session.flush()


async def _record(
    session: AsyncSession,
    platform_key: str,
    tenant_key: str,
    decision: PublicationDecision,
    *,
    decided_at: datetime = T0,
) -> PublicationApprovalRecord:
    return await record_publication_decision(
        session,
        platform_key=platform_key,
        tenant_key=tenant_key,
        decision=decision,
        decided_by="test-operator",
        evidence_ref="integration/evidence/publication/synthetic-test.md",
        rationale="synthetic disposable-DB test decision",
        decided_at=decided_at,
    )


async def test_record_and_load_policy_roundtrip(db_session: AsyncSession) -> None:
    platform_key, tenant_key, source_key = _synthetic_keys()
    await _seed_platform(db_session, platform_key)

    # No records for this source yet: deny by default.
    assert await list_publication_records(db_session, source_key=source_key) == []
    policy = await load_publication_policy(db_session)
    assert not policy.is_source_approved(source_key)

    record = await _record(
        db_session, platform_key, tenant_key, PublicationDecision.APPROVE
    )
    assert record.id is not None
    assert record.recorded_at is not None
    assert record.source_key == source_key

    policy = await load_publication_policy(db_session)
    assert policy.is_source_approved(source_key)


async def test_revoke_removes_approval_latest_wins(
    db_session: AsyncSession,
) -> None:
    platform_key, tenant_key, source_key = _synthetic_keys()
    await _seed_platform(db_session, platform_key)

    await _record(db_session, platform_key, tenant_key, PublicationDecision.APPROVE)
    await _record(
        db_session,
        platform_key,
        tenant_key,
        PublicationDecision.REVOKE,
        decided_at=T0 + timedelta(days=1),
    )
    policy = await load_publication_policy(db_session)
    assert not policy.is_source_approved(source_key)

    await _record(
        db_session,
        platform_key,
        tenant_key,
        PublicationDecision.APPROVE,
        decided_at=T0 + timedelta(days=2),
    )
    policy = await load_publication_policy(db_session)
    assert policy.is_source_approved(source_key)


async def test_audit_listing_is_chronological_and_filterable(
    db_session: AsyncSession,
) -> None:
    platform_key, tenant_key, source_key = _synthetic_keys()
    await _seed_platform(db_session, platform_key)

    await _record(
        db_session,
        platform_key,
        tenant_key,
        PublicationDecision.REVOKE,
        decided_at=T0 + timedelta(days=1),
    )
    await _record(db_session, platform_key, tenant_key, PublicationDecision.APPROVE)

    records = await list_publication_records(db_session, source_key=source_key)
    assert [r.decision for r in records] == ["approve", "revoke"]
    assert all(r.decided_by == "test-operator" for r in records)
    assert all(r.evidence_ref for r in records)


async def test_records_are_append_only(db_session: AsyncSession) -> None:
    platform_key, tenant_key, _ = _synthetic_keys()
    await _seed_platform(db_session, platform_key)
    record = await _record(
        db_session, platform_key, tenant_key, PublicationDecision.APPROVE
    )

    with pytest.raises(DBAPIError, match="append-only"):
        async with db_session.begin_nested():
            await db_session.execute(
                text(
                    "UPDATE publication_approval_record "
                    "SET decision = 'revoke' WHERE id = :id"
                ),
                {"id": record.id},
            )

    with pytest.raises(DBAPIError, match="append-only"):
        async with db_session.begin_nested():
            await db_session.execute(
                text("DELETE FROM publication_approval_record WHERE id = :id"),
                {"id": record.id},
            )


async def test_unregistered_platform_is_rejected(db_session: AsyncSession) -> None:
    """The platform FK stops decisions naming an unregistered platform."""
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await _record(
                db_session,
                f"pubtest{uuid4().hex[:8]}",  # never seeded
                "tenant-x",
                PublicationDecision.APPROVE,
            )


async def test_invalid_decision_is_rejected_by_check(
    db_session: AsyncSession,
) -> None:
    platform_key, tenant_key, source_key = _synthetic_keys()
    await _seed_platform(db_session, platform_key)

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                PublicationApprovalRecord(
                    platform_key=platform_key,
                    tenant_key=tenant_key,
                    source_key=source_key,
                    decision="maybe",
                    decided_by="test-operator",
                    evidence_ref="evidence/synthetic.md",
                    rationale="synthetic",
                )
            )
            await db_session.flush()


async def test_record_built_policy_resolves_source_ids(
    db_session: AsyncSession,
) -> None:
    """Search wiring: a record-built policy resolves through search.py."""
    platform_key, tenant_key, _ = _synthetic_keys()
    await _seed_platform(db_session, platform_key)
    source_id = uuid4()
    db_session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key=tenant_key,
            display_name="Synthetic Test Source",
            entry_url="https://example.invalid/board",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
            health=SourceHealth.HEALTHY,
        )
    )
    await db_session.flush()

    # Before any decision the synthetic source resolves to nothing.
    policy = await load_publication_policy(db_session)
    assert source_id not in await resolve_approved_source_ids(db_session, policy)

    await _record(db_session, platform_key, tenant_key, PublicationDecision.APPROVE)
    policy = await load_publication_policy(db_session)
    assert source_id in await resolve_approved_source_ids(db_session, policy)

    await _record(
        db_session,
        platform_key,
        tenant_key,
        PublicationDecision.REVOKE,
        decided_at=T0 + timedelta(days=1),
    )
    policy = await load_publication_policy(db_session)
    assert source_id not in await resolve_approved_source_ids(db_session, policy)
