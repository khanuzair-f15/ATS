"""Q26 retry-safety tests for the read-only search path.

Covers the shared whole-operation deadline, strict retry-count
validation, fresh authorization resolution per attempt, and the
non-retryable failure classes. All tests are offline: sessions are
fakes and no database is touched.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from jobindex.db import search_session
from jobindex.db.search_session import run_readonly_with_retry
from jobindex.settings import SearchSettings


class FakeSession:
    def __init__(self) -> None:
        self.closed = False


def _install_fakes(
    monkeypatch: pytest.MonkeyPatch,
    *,
    retries: int,
    budget_s: float,
    entry_delay_s: float = 0.0,
) -> list[FakeSession]:
    """Stub settings + session factory; return the sessions handed out."""
    stub = SimpleNamespace(
        search_read_retries=retries,
        search_deadline_budget_s=budget_s,
    )
    monkeypatch.setattr(search_session, "get_search_settings", lambda: stub)
    sessions: list[FakeSession] = []

    @asynccontextmanager
    async def fake_get_search_session() -> Any:
        if entry_delay_s:
            await asyncio.sleep(entry_delay_s)
        session = FakeSession()
        sessions.append(session)
        try:
            yield session
        finally:
            session.closed = True

    monkeypatch.setattr(search_session, "get_search_session", fake_get_search_session)
    return sessions


# ---------------------------------------------------------------------------
# Settings validation
# ---------------------------------------------------------------------------


def test_retry_count_validation() -> None:
    assert SearchSettings(search_read_retries=0).search_read_retries == 0
    assert SearchSettings(search_read_retries=1).search_read_retries == 1
    with pytest.raises(ValidationError):
        SearchSettings(search_read_retries=2)
    with pytest.raises(ValidationError):
        SearchSettings(search_read_retries=-1)


def test_deadline_budget_derivation() -> None:
    default = SearchSettings()
    assert default.search_deadline_budget_s == float(
        default.search_statement_timeout_s + default.search_connect_timeout_s
    )
    assert SearchSettings(search_deadline_s=30).search_deadline_budget_s == 30.0
    with pytest.raises(ValidationError):
        SearchSettings(search_deadline_s=-5)
    with pytest.raises(ValidationError):
        SearchSettings(search_statement_timeout_s=0)


def test_production_defaults_unchanged() -> None:
    settings = SearchSettings()
    assert settings.search_pool_pre_ping is True
    assert settings.search_pool_class == "nullpool"
    assert settings.search_read_retries == 0


# ---------------------------------------------------------------------------
# Retry behavior
# ---------------------------------------------------------------------------


async def test_zero_retries_disconnect_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    sessions = _install_fakes(monkeypatch, retries=0, budget_s=5.0)
    attempts = 0

    async def operation(_session: Any) -> None:
        nonlocal attempts
        attempts += 1
        raise ConnectionError("connection lost")

    with pytest.raises(ConnectionError):
        await run_readonly_with_retry(operation)
    assert attempts == 1
    assert len(sessions) == 1 and sessions[0].closed


async def test_one_retry_recovers_with_fresh_authorization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sessions = _install_fakes(monkeypatch, retries=1, budget_s=5.0)
    approved = {"ids": [1]}
    resolutions: list[tuple[Any, list[int]]] = []

    async def operation(session: Any) -> list[int]:
        # Mirror the route: resolve authorization inside the operation.
        sources = list(approved["ids"])
        resolutions.append((session, sources))
        if len(resolutions) == 1:
            approved["ids"] = [2]  # revocation/change between attempts
            raise ConnectionError("connection lost")
        return sources

    result = await run_readonly_with_retry(operation)
    assert result == [2]
    assert len(resolutions) == 2
    assert resolutions[0][0] is not resolutions[1][0]
    assert resolutions[0][1] == [1]
    assert len(sessions) == 2 and all(s.closed for s in sessions)


@pytest.mark.parametrize(
    "exc",
    [
        TimeoutError("statement timeout"),
        PermissionError("permission denied"),
        ValueError("invalid cursor"),
    ],
)
async def test_non_transient_failures_not_retried(
    monkeypatch: pytest.MonkeyPatch, exc: BaseException
) -> None:
    sessions = _install_fakes(monkeypatch, retries=1, budget_s=5.0)
    attempts = 0

    async def operation(_session: Any) -> None:
        nonlocal attempts
        attempts += 1
        raise exc

    with pytest.raises(type(exc)):
        await run_readonly_with_retry(operation)
    assert attempts == 1
    assert len(sessions) == 1 and sessions[0].closed


async def test_deadline_exhausted_before_first_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sessions = _install_fakes(monkeypatch, retries=1, budget_s=0.0)
    attempts = 0

    async def operation(_session: Any) -> None:
        nonlocal attempts
        attempts += 1

    with pytest.raises(TimeoutError):
        await run_readonly_with_retry(operation)
    assert attempts == 0
    assert sessions == []


async def test_deadline_bounds_slow_attempt_and_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sessions = _install_fakes(monkeypatch, retries=1, budget_s=0.1)
    attempts = 0

    async def operation(_session: Any) -> None:
        nonlocal attempts
        attempts += 1
        await asyncio.sleep(5)

    with pytest.raises(TimeoutError):
        await run_readonly_with_retry(operation)
    assert attempts == 1  # deadline exhaustion is not retried
    assert len(sessions) == 1 and sessions[0].closed


async def test_deadline_bounds_pool_acquisition(monkeypatch: pytest.MonkeyPatch) -> None:
    sessions = _install_fakes(monkeypatch, retries=1, budget_s=0.05, entry_delay_s=1.0)
    attempts = 0

    async def operation(_session: Any) -> None:
        nonlocal attempts
        attempts += 1

    with pytest.raises(TimeoutError):
        await run_readonly_with_retry(operation)
    assert attempts == 0
    assert sessions == []


async def test_deadline_not_reset_by_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    sessions = _install_fakes(monkeypatch, retries=1, budget_s=0.25)
    attempts = 0

    async def operation(_session: Any) -> None:
        nonlocal attempts
        attempts += 1
        await asyncio.sleep(0.2)
        raise ConnectionError("connection lost")

    with pytest.raises(TimeoutError):
        await run_readonly_with_retry(operation)
    # Attempt 1 consumed most of the budget; attempt 2 gets only the
    # remainder and is cut by the shared deadline, not a fresh budget.
    assert attempts == 2
    assert all(s.closed for s in sessions)


async def test_cancellation_propagates_without_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sessions = _install_fakes(monkeypatch, retries=1, budget_s=30.0)
    attempts = 0

    async def operation(_session: Any) -> None:
        nonlocal attempts
        attempts += 1
        await asyncio.sleep(30)

    task = asyncio.create_task(run_readonly_with_retry(operation))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert attempts == 1
    assert len(sessions) == 1 and sessions[0].closed


async def test_first_session_used_once_and_not_closed(monkeypatch):
    """Q27: first attempt uses the injected session; retry opens fresh."""
    handed_out = _install_fakes(monkeypatch, retries=1, budget_s=30.0)
    injected = object()  # no close(): helper must not close it
    seen: list = []

    async def operation(session):
        seen.append(session)
        if len(seen) == 1:
            raise ConnectionError("connection lost")
        return "ok"

    assert await run_readonly_with_retry(operation, first_session=injected) == "ok"
    assert seen[0] is injected
    assert seen[1] is handed_out[0]


async def test_first_session_zero_retry_deadline(monkeypatch):
    """Q27: zero-retry with an injected session is still deadline-bounded."""
    _install_fakes(monkeypatch, retries=0, budget_s=0.2)

    async def operation(session):
        await asyncio.sleep(2.0)
        return "late"

    with pytest.raises(TimeoutError):
        await run_readonly_with_retry(operation, first_session=object())
