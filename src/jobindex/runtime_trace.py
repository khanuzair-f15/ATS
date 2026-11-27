"""Request-local strategy diagnostics. Emit only explicitly selected scalar fields."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import AsyncIterator, Awaitable, Iterator
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID, uuid4

import httpx
from sqlalchemy.exc import (
    DBAPIError,
    IntegrityError,
    InterfaceError,
    OperationalError,
    SQLAlchemyError,
)
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class Trace:
    started: float
    deadline: float
    invocation: str
    task_id: int | None = None
    attempt: int | None = None
    queue_run_id: str | None = None
    fetch_run_id: str | None = None
    failed_stage: str | None = None
    failure_identity: int | None = None


_current: ContextVar[Trace | None] = ContextVar("strategy_trace", default=None)


@contextmanager
def invocation(seconds: float, *, started: float | None = None) -> Iterator[Trace]:
    now = asyncio.get_running_loop().time()
    if existing := _current.get():
        existing.deadline = now + seconds
        yield existing
        return
    trace = Trace(now if started is None else started, now + seconds, uuid4().hex)
    token = _current.set(trace)
    try:
        yield trace
    finally:
        _current.reset(token)


def identify(task_id: int, attempt: int, queue_run: UUID, fetch_run: str | None = None) -> None:
    if trace := _current.get():
        trace.task_id, trace.attempt = task_id, attempt
        trace.queue_run_id = str(UUID(str(queue_run)))
        trace.fetch_run_id = str(UUID(fetch_run)) if fetch_run else None


def event(
    stage: str,
    outcome: str,
    *,
    start: float | None = None,
    db: bool = False,
    exc: BaseException | None = None,
    reason: str | None = None,
    status: int | None = None,
    measured_ms: int | None = None,
    session: AsyncSession | None = None,
) -> None:
    try:
        trace = _current.get()
        if trace is None:
            return
        now = asyncio.get_running_loop().time()
        duration = round((now - start) * 1000) if start is not None else measured_ms
        # No exception strings, caller-provided identifiers, SQL, headers or payloads.
        kind = None
        if exc is not None:
            for cls in (
                asyncio.CancelledError,
                TimeoutError,
                IntegrityError,
                InterfaceError,
                OperationalError,
                DBAPIError,
                SQLAlchemyError,
                httpx.TimeoutException,
                httpx.HTTPStatusError,
                httpx.TransportError,
                ImportError,
                ConnectionError,
                ValueError,
                RuntimeError,
                Exception,
                BaseException,
            ):
                if isinstance(exc, cls):
                    kind = cls.__name__
                    break
        line = dict(
            event="strategy_runtime",
            invocation=trace.invocation,
            stage=stage,
            outcome=outcome,
            elapsed_ms=round((now - trace.started) * 1000),
            remaining_ms=max(0, round((trace.deadline - now) * 1000)),
            duration_ms=duration,
            db_ms=duration if db else None,
            task_id=trace.task_id,
            attempt=trace.attempt,
            queue_run_id=trace.queue_run_id,
            fetch_run_id=trace.fetch_run_id,
            exception_type=kind,
            session_active=bool(session.is_active) if session is not None else None,
            in_transaction=bool(session.in_transaction()) if session is not None else None,
            invalidated=exc.connection_invalidated if isinstance(exc, DBAPIError) else None,
            reason=reason,
            http_status=status,
        )
        print(json.dumps(line, separators=(",", ":")), file=sys.stdout, flush=True)
    except Exception:
        return  # Diagnostic sink and session inspection are best effort.


@contextmanager
def span(stage: str, *, db: bool = False) -> Iterator[None]:
    trace = _current.get()
    if trace is None:
        yield
        return
    start = asyncio.get_running_loop().time()
    event(stage, "started")
    try:
        yield
    except BaseException as exc:
        if trace.failure_identity != id(exc):
            trace.failed_stage, trace.failure_identity = stage, id(exc)
        event(stage, "error", start=start, db=db, exc=exc, reason="stage_failed")
        raise
    else:
        event(stage, "completed", start=start, db=db)


async def measured[T](stage: str, work: Awaitable[T], *, db: bool = True) -> T:
    with span(stage, db=db):
        return await work


@asynccontextmanager
async def transaction(session: AsyncSession, phase: str) -> AsyncIterator[None]:
    loop = asyncio.get_running_loop()
    action, start = "begin", loop.time()
    body_error: BaseException | None = None
    try:
        event(phase, "started")
        async with session.begin():
            try:
                yield
            except BaseException as exc:
                body_error = exc
                action, start = "rollback", loop.time()
                event(phase + ".rollback", "started", exc=exc)
                raise
            else:
                action, start = "commit", loop.time()
                event(phase + ".commit", "started")
    except BaseException as exc:
        # Context exit re-raises the body exception after rollback. On transport or
        # commit errors only the client-side outcome is knowable.
        outcome = "context_unwound" if exc is body_error else "unknown"
        if trace := _current.get():
            if outcome == "unknown":
                trace.failed_stage, trace.failure_identity = phase + "." + action, id(exc)
        event(phase + "." + action, outcome, start=start, db=True, exc=exc, session=session)
        raise
    else:
        event(phase + ".commit", "completed", start=start, db=True)
