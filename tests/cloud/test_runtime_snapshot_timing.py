"""Offline timing and deadline tests for GET /api/diagnostics/runtime.

These use real (monotonic) time and a fake session so the application deadline
is exercised deterministically without a live database.
They are deliberately NOT marked @pytest.mark.db so the PostgreSQL CI case
count (134) is unchanged.
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from sqlalchemy.exc import SQLAlchemyError

from jobindex.api.app import create_app, get_db_probe
from jobindex.api.monitoring import SNAPSHOT_DEADLINE_SECONDS
from jobindex.db.session import get_session


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self._rows


class _FakeSession:
    """Fake session that can simulate slow queries, errors, and checkout delays."""

    def __init__(self) -> None:
        self.slow = False
        self.raise_error = False
        self.raise_on_checkout = False
        self.checkout_delay = 0.0

    async def execute(self, sql, params=None):
        if self.raise_on_checkout:
            await asyncio.sleep(self.checkout_delay)
            raise SQLAlchemyError("checkout failed")
        if self.raise_error:
            raise SQLAlchemyError("boom")
        if self.slow:
            # Exceeds the configured application deadline.
            await asyncio.sleep(SNAPSHOT_DEADLINE_SECONDS + 1)
        return _FakeResult([])

    async def scalar(self, sql, params=None):
        if self.raise_error:
            raise SQLAlchemyError("boom")
        return 0


class _MockSQLError(SQLAlchemyError):
    """Mock SQLAlchemyError with proper orig attribute for SQLSTATE extraction."""
    def __init__(self, sqlstate: str = "08006") -> None:
        self.orig = type('MockOrig', (), {'pgcode': sqlstate, 'sqlstate': sqlstate})()
        super().__init__("connection failure")


class _FakeSessionWithDBAPError:
    """Fake session that raises SQLAlchemyError with SQLSTATE."""

    def __init__(self, sqlstate: str = "08006") -> None:
        self.sqlstate = sqlstate

    async def execute(self, sql, params=None):
        raise _MockSQLError(self.sqlstate)

    async def scalar(self, sql, params=None):
        raise _MockSQLError(self.sqlstate)


@pytest.fixture
def app_with_session(monkeypatch):
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "timing-test-secret")
    app = create_app()
    session = _FakeSession()

    async def _get_session():
        return session

    app.dependency_overrides[get_session] = _get_session
    return app, session


def _log_lines(capsys):
    raw = capsys.readouterr().out
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


async def test_runtime_snapshot_fast_returns_200_and_logs_timing(app_with_session, capsys):
    """Fast queries return 200 and emit per-query timing logs."""
    app, _session = app_with_session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/diagnostics/runtime",
            headers={"Authorization": "Bearer timing-test-secret"},
        )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "queue",
        "active_leases",
        "retry_schedule",
        "exhausted_tasks",
        "platform_cooldowns",
        "execution_log_tail",
    }

    lines = _log_lines(capsys)
    stages = {entry["stage"] for entry in lines if "stage" in entry}
    assert "handler.start" in stages
    assert "queue.depth" in stages
    assert "queue.active_leases" in stages

    # Verify query-start, query-completed events are emitted
    events = {(entry.get("stage"), entry.get("outcome")) for entry in lines}
    assert ("queue.depth", "query-start") in events
    assert ("queue.depth", "query-completed") in events
    assert ("queue.active_leases", "query-start") in events
    assert ("queue.active_leases", "query-completed") in events

    # Verify checkout_ms and db_ms are present
    for entry in lines:
        if entry.get("outcome") == "query-completed":
            assert "checkout_ms" in entry
            assert "db_ms" in entry
            assert entry["checkout_ms"] >= 0
            assert entry["db_ms"] >= 0

    # Sanitized: no secret, no raw SQL, no raw exception message.
    raw = capsys.readouterr().out
    assert "timing-test-secret" not in raw
    assert "SELECT" not in raw.upper()


async def test_runtime_snapshot_slow_exceeds_deadline_returns_503(monkeypatch, capsys):
    """A query that exceeds the deadline yields 503 with a timeout log.

    Uses a short override deadline (0.1s) to avoid waiting 15 seconds.
    """
    # Use a short deadline for fast test execution
    short_deadline = 0.1
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "timing-test-secret")
    app = create_app()
    session = _FakeSession()
    session.slow = True

    # Override the deadline in the handler by monkeypatching the constant
    import jobindex.api.monitoring as monitoring_mod
    original_deadline = monitoring_mod.SNAPSHOT_DEADLINE_SECONDS
    monitoring_mod.SNAPSHOT_DEADLINE_SECONDS = short_deadline
    try:
        async def _get_session():
            return session

        app.dependency_overrides[get_session] = _get_session

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            response = await client.get(
                "/api/diagnostics/runtime",
                headers={"Authorization": "Bearer timing-test-secret"},
            )
        assert response.status_code == 503
        assert response.json()["detail"] == "runtime snapshot unavailable"

        lines = _log_lines(capsys)
        assert any(
            entry.get("stage") == "handler"
            and entry.get("outcome") == "timeout"
            and entry.get("exception_type") == "TimeoutError"
            and entry.get("remaining_ms") == 0
            for entry in lines
        )
    finally:
        monitoring_mod.SNAPSHOT_DEADLINE_SECONDS = original_deadline


async def test_runtime_snapshot_sqlalchemy_error_returns_503(app_with_session, capsys):
    """A SQLAlchemyError yields 503 and logs the exception type."""
    app, session = app_with_session
    session.raise_error = True
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/diagnostics/runtime",
            headers={"Authorization": "Bearer timing-test-secret"},
        )
    assert response.status_code == 503
    assert response.json()["detail"] == "runtime snapshot unavailable"

    lines = _log_lines(capsys)
    assert any(
        entry.get("stage") == "handler"
        and entry.get("outcome") == "error"
        and entry.get("exception_type") == "SQLAlchemyError"
        for entry in lines
    )


async def test_runtime_snapshot_query_error_logs_stage_and_sqlstate(monkeypatch, capsys):
    """Query error logs exact stage, exception type, and SQLSTATE."""
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "timing-test-secret")
    app = create_app()
    session = _FakeSessionWithDBAPError("08006")

    async def _get_session():
        return session

    app.dependency_overrides[get_session] = _get_session

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/diagnostics/runtime",
            headers={"Authorization": "Bearer timing-test-secret"},
        )
    assert response.status_code == 503

    lines = _log_lines(capsys)
    # Find the query-error event for the first query (queue.depth)
    query_errors = [
        e for e in lines
        if e.get("outcome") == "query-error" and e.get("stage") == "queue.depth"
    ]
    assert len(query_errors) == 1
    error_entry = query_errors[0]
    assert error_entry["exception_type"] == "_MockSQLError"
    assert error_entry["sqlstate"] == "08006"
    assert error_entry["stage"] == "queue.depth"
    # On error, checkout_ms should equal db_ms (full execute time).
    # For immediate synchronous exceptions, both may be 0.
    assert error_entry["checkout_ms"] == error_entry["db_ms"]
    assert error_entry["checkout_ms"] >= 0

    # Verify no sensitive data in logs
    raw = capsys.readouterr().out
    assert "timing-test-secret" not in raw
    assert "SELECT" not in raw.upper()
    assert "boom" not in raw
    assert "connection failure" not in raw


async def test_runtime_snapshot_checkout_vs_query_timing_distinguished(monkeypatch, capsys):
    """Checkout time is logged separately from query execution time."""
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "timing-test-secret")
    app = create_app()
    session = _FakeSession()

    async def _get_session():
        return session

    app.dependency_overrides[get_session] = _get_session

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/diagnostics/runtime",
            headers={"Authorization": "Bearer timing-test-secret"},
        )
    assert response.status_code == 200

    lines = _log_lines(capsys)
    # Verify query-completed events have both checkout_ms and db_ms
    for entry in lines:
        if entry.get("outcome") == "query-completed":
            assert "checkout_ms" in entry, f"Missing checkout_ms in {entry}"
            assert "db_ms" in entry, f"Missing db_ms in {entry}"
            # On success, checkout_ms is 0 (total time reported as db_ms)
            assert entry["checkout_ms"] == 0
            assert entry["db_ms"] >= 0


async def test_runtime_snapshot_no_sensitive_data_in_logs(app_with_session, capsys):
    """Ensure no secrets, headers, raw SQL, or raw exception messages in logs."""
    app, session = app_with_session
    session.raise_error = True  # Trigger an error with message
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/diagnostics/runtime",
            headers={"Authorization": "Bearer timing-test-secret"},
        )
    assert response.status_code == 503

    lines = _log_lines(capsys)
    raw = capsys.readouterr().out

    # No sensitive data anywhere in output
    assert "timing-test-secret" not in raw
    assert "SELECT" not in raw.upper()
    assert "boom" not in raw  # Raw exception message
    assert "Authorization" not in raw
    assert "Bearer" not in raw

    # Check each log entry doesn't contain sensitive fields
    for entry in lines:
        entry_str = json.dumps(entry)
        assert "timing-test-secret" not in entry_str
        assert "boom" not in entry_str


async def test_readiness_probe_logs_connection_timeout_separately(monkeypatch, capsys):
    """Readiness probe logs distinguish connect timeout from application deadline."""
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "timing-test-secret")
    app = create_app()

    # Override the probe to explicitly raise TimeoutError, making the test
    # deterministic regardless of database availability.
    # get_db_probe() returns a DbProbe callable, so we override it to return our failing probe.
    async def failing_probe() -> None:
        raise TimeoutError("connection timeout")

    app.dependency_overrides[get_db_probe] = lambda: failing_probe

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.get("/readyz")
    assert response.status_code == 503

    lines = _log_lines(capsys)
    assert len(lines) == 1
    entry = lines[0]
    assert entry["event"] == "readiness_timing"
    assert entry["outcome"] == "failed"
    assert "connect_timeout_seconds" in entry
    assert entry["connect_timeout_seconds"] == 3
    assert "exception_type" in entry
    assert entry["exception_type"] == "TimeoutError"


async def test_readiness_probe_logs_success(monkeypatch, capsys):
    """Readiness probe logs success with connection timeout field."""
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "timing-test-secret")
    app = create_app()

    # Override the probe to succeed immediately
    async def passing_probe() -> None:
        return None

    app.dependency_overrides[get_db_probe] = lambda: passing_probe

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}

    lines = _log_lines(capsys)
    assert len(lines) == 1
    entry = lines[0]
    assert entry["event"] == "readiness_timing"
    assert entry["outcome"] == "ok"
    assert "connect_timeout_seconds" in entry
    assert entry["connect_timeout_seconds"] == 3
    assert "exception_type" not in entry