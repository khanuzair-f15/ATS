"""PostgreSQL integration tests for the runtime diagnostics endpoint.

These tests run against a live database (marked @pytest.mark.db) and exercise
``GET /api/diagnostics/runtime`` against the real ``serverless_task_queue``,
``platform`` and ``serverless_execution_log`` tables. They skip cleanly when no
PostgreSQL is reachable.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from conftest import _ensure_platform
from jobindex.api.monitoring import router
from jobindex.db import Source
from jobindex.db.enums import TransportClass
from jobindex.db.session import get_session

pytestmark = pytest.mark.db

LEASE_TTL_SECONDS = 900


async def _make_source(
    session,
    *,
    platform_key: str = "diag_platform",
    tenant_key: str = "diag_tenant",
) -> Source:
    await _ensure_platform(session, platform_key=platform_key)
    source = Source(
        platform_key=platform_key,
        tenant_key=tenant_key,
        display_name="Diag Test Tenant",
        entry_url=f"https://{tenant_key}.example.com/careers",
        transport_class=TransportClass.API_JSON,
        connector=platform_key,
        tenant_status="validated",
        health="healthy",
    )
    session.add(source)
    await session.flush()
    return source


async def _insert_task(
    session,
    source_id,
    *,
    state: str = "pending",
    claim_token: str | None = None,
    worker_id: str | None = None,
    attempts: int = 1,
    max_attempts: int = 3,
    next_claim_at: datetime | None = None,
    heartbeat_at: datetime | None = None,
    task_kind: str = "refresh",
) -> int:
    result = await session.execute(
        text(
            """
            INSERT INTO serverless_task_queue
              (source_id, run_id, task_kind, state, claim_token, claimed_by,
               claimed_at, heartbeat_at, attempts, max_attempts, next_claim_at, payload)
            VALUES
              (:source_id, :run_id, :task_kind, :state, :claim_token, :worker_id,
               now(), :heartbeat_at, :attempts, :max_attempts,
               COALESCE(:next_claim_at, now()), '{}'::jsonb)
            RETURNING id
            """
        ),
        {
            "source_id": str(source_id),
            "run_id": str(uuid4()),
            "task_kind": task_kind,
            "state": state,
            "claim_token": claim_token,
            "worker_id": worker_id,
            "heartbeat_at": heartbeat_at,
            "attempts": attempts,
            "max_attempts": max_attempts,
            "next_claim_at": next_claim_at,
        },
    )
    row = result.scalar_one()
    return int(row)


async def _insert_log(session, task_id, run_id, event: str, detail: str = "{}") -> None:
    await session.execute(
        text(
            """
            INSERT INTO serverless_execution_log
              (task_id, run_id, worker_id, event, detail, created_at)
            VALUES
              (:task_id, :run_id, :worker_id, :event, CAST(:detail AS jsonb), now())
            """
        ),
        {
            "task_id": task_id,
            "run_id": str(run_id) if run_id is not None else None,
            "worker_id": "worker-test",
            "event": event,
            "detail": detail,
        },
    )


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "diag-test-secret")


async def _client(session: AsyncSession):
    app = FastAPI()
    app.include_router(router)

    async def test_session() -> AsyncSession:
        return session

    app.dependency_overrides[get_session] = test_session

    return app


async def test_diagnostics_runtime_queue_depth(db_session) -> None:
    """Queue depth counts tasks grouped by state."""
    source = await _make_source(db_session, tenant_key="diag_depth")
    await _insert_task(db_session, source.id, state="pending")
    other = await _make_source(db_session, tenant_key="diag_other")
    await _insert_task(db_session, other.id, state="running")
    await _insert_task(db_session, source.id, state="failed")
    await _insert_task(db_session, source.id, state="succeeded")
    await _insert_task(db_session, source.id, state="abandoned")
    await db_session.commit()

    app = await _client(db_session)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/diagnostics/runtime",
            headers={"Authorization": "Bearer diag-test-secret"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["queue"] == {
        "pending": 1,
        "running": 1,
        "succeeded": 1,
        "failed": 1,
        "abandoned": 1,
    }


async def test_diagnostics_runtime_active_lease_uses_ttl(db_session) -> None:
    """Only running tasks with a heartbeat within the TTL count as active leases."""
    source = await _make_source(db_session, tenant_key="diag_lease")
    # Active lease: recent heartbeat.
    active_id = await _insert_task(
        db_session,
        source.id,
        state="running",
        claim_token=str(uuid4()),
        worker_id="worker-a",
        heartbeat_at=datetime.now(UTC),
    )
    other = await _make_source(db_session, tenant_key="diag_expired")
    # Expired lease: heartbeat older than the TTL -> not active.
    await _insert_task(
        db_session,
        other.id,
        state="running",
        claim_token=str(uuid4()),
        worker_id="worker-b",
        heartbeat_at=datetime.now(UTC) - timedelta(hours=1),
    )
    await db_session.commit()

    app = await _client(db_session)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/diagnostics/runtime",
            headers={"Authorization": "Bearer diag-test-secret"},
        )
    assert response.status_code == 200
    body = response.json()
    assert len(body["active_leases"]) == 1
    assert body["active_leases"][0]["task_id"] == active_id
    assert "worker_id" not in body["active_leases"][0]
    assert body["active_leases"][0]["ttl_seconds"] == LEASE_TTL_SECONDS


async def test_diagnostics_runtime_retry_schedule_and_exhausted(db_session) -> None:
    """Failed tasks with attempts remaining appear in the retry schedule;
    exhausted ones are counted separately."""
    source = await _make_source(db_session, tenant_key="diag_retry")
    # Retryable: attempts < max_attempts.
    await _insert_task(db_session, source.id, state="pending", attempts=1, max_attempts=3)
    # Exhausted: attempts >= max_attempts.
    await _insert_task(db_session, source.id, state="failed", attempts=3, max_attempts=3)
    await db_session.commit()

    app = await _client(db_session)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/diagnostics/runtime",
            headers={"Authorization": "Bearer diag-test-secret"},
        )
    assert response.status_code == 200
    body = response.json()
    assert len(body["retry_schedule"]) == 1
    assert body["retry_schedule"][0]["attempts"] == 1
    assert body["retry_schedule"][0]["max_attempts"] == 3
    assert body["exhausted_tasks"] == 1


async def test_diagnostics_runtime_platform_cooldowns(db_session) -> None:
    """Platforms with a cooldown or held lease are reported."""
    source = await _make_source(db_session, tenant_key="diag_cooldown")
    await _insert_task(db_session, source.id, state="pending")
    await db_session.execute(
        text(
            """
            UPDATE platform
            SET strategy_cooldown_until = now() + interval '10 minutes',
                strategy_next_at = now() + interval '2 seconds'
            WHERE key = :key
            """
        ),
        {"key": "diag_platform"},
    )
    await db_session.commit()

    app = await _client(db_session)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/diagnostics/runtime",
            headers={"Authorization": "Bearer diag-test-secret"},
        )
    assert response.status_code == 200
    body = response.json()
    assert len(body["platform_cooldowns"]) == 1
    assert body["platform_cooldowns"][0]["platform_key"] == "diag_platform"
    assert body["platform_cooldowns"][0]["lease_held"] is False


async def test_diagnostics_runtime_execution_log_tail(db_session) -> None:
    """Recent execution log entries are returned newest first."""
    source = await _make_source(db_session, tenant_key="diag_log")
    task_id = await _insert_task(db_session, source.id, state="succeeded")
    await _insert_log(db_session, task_id, uuid4(), "claimed")
    await _insert_log(db_session, task_id, uuid4(), "succeeded")
    await db_session.commit()

    app = await _client(db_session)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/diagnostics/runtime",
            headers={"Authorization": "Bearer diag-test-secret"},
        )
    assert response.status_code == 200
    body = response.json()
    assert all("detail" not in e and "worker_id" not in e for e in body["execution_log_tail"])
    events = [entry["event"] for entry in body["execution_log_tail"]]
    assert "claimed" in events and "succeeded" in events
    assert len([e for e in events if e in ("claimed", "succeeded")]) == 2


async def test_diagnostics_runtime_requires_secret(db_session, monkeypatch) -> None:
    """Missing cron secret is fail-closed."""
    monkeypatch.delenv("JOBINDEX_CRON_SECRET", raising=False)
    app = await _client(db_session)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/diagnostics/runtime")
    assert response.status_code == 503
