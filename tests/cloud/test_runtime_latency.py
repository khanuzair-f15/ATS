"""Virtual elapsed time, actual asyncio deadline/cancellation and transaction exits."""

import asyncio
import json
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from jobindex.cloud import strategy_worker as worker


@pytest.mark.parametrize(
    "fault",
    [
        "checkout",
        "admission",
        "sql_chain",
        "near_deadline",
        "record_timeout",
        "record_disconnect",
        "lost_fence",
    ],
)
async def test_latency_boundary(fault, monkeypatch, capsys):
    loop = asyncio.get_running_loop()
    origin = loop.time()
    offset = 0.0
    monkeypatch.setattr(loop, "time", lambda: origin + offset)
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "1")
    session = MagicMock()
    transitions = []
    task = dict(id=9, attempts=1, run_id=uuid4(), source_id=uuid4(), claim_token=uuid4())
    fid = str(uuid4())

    @asynccontextmanager
    async def transaction():
        transitions.append("begin")
        try:
            yield
        except BaseException:
            transitions.append("rollback")
            raise
        else:
            transitions.append("commit")

    session.begin = transaction

    async def acquire():
        nonlocal offset
        if fault == "checkout":
            offset += 9
            await asyncio.Event().wait()

    session.connection = acquire

    async def execute(*args):
        nonlocal offset
        if fault == "sql_chain":
            offset += 3
            if offset >= 8:
                await asyncio.Event().wait()

    session.execute = execute

    async def reserve(*args):
        nonlocal offset
        if fault == "admission":
            offset += 9
            await asyncio.Event().wait()
        offset += 4
        return task, fid

    async def finish(*args):
        nonlocal offset
        if fault == "near_deadline":
            offset += 3.75
            await asyncio.sleep(0)
            return {"success": True, "retried": False, "reason": "complete"}
        if fault == "lost_fence":
            raise worker.LostClaim("private")
        offset += 5
        await asyncio.Event().wait()

    async def fence(*args):
        nonlocal offset
        if fault == "record_timeout":
            offset += 2.1
            await asyncio.Event().wait()
        raise OperationalError("private", {}, RuntimeError("private"))

    monkeypatch.setattr(worker, "_recover", AsyncMock(return_value=0))
    monkeypatch.setattr(worker, "_reserve", reserve)
    monkeypatch.setattr(worker, "_finish", finish)
    monkeypatch.setattr(worker, "_fence", fence)
    if fault == "near_deadline":
        assert (await worker.run_strategy_dispatch(session, "private"))["succeeded"] == 1
        assert transitions == ["begin", "commit", "begin", "commit"]
    else:
        expected = {"record_disconnect": OperationalError, "lost_fence": worker.LostClaim}
        with pytest.raises(expected.get(fault, TimeoutError)):
            await worker.run_strategy_dispatch(session, "private")
        assert transitions[-1] == "rollback"
    raw = capsys.readouterr().out
    assert "private" not in raw and str(task["claim_token"]) not in raw
    rows = [json.loads(line) for line in raw.splitlines()]

    def find(stage, outcome):
        return next(r for r in rows if (r["stage"], r["outcome"]) == (stage, outcome))

    if fault in ("checkout", "admission", "sql_chain"):
        stage = {
            "checkout": "db.acquire",
            "admission": "dispatch.reserve",
            "sql_chain": "limits.execute.idle",
        }[fault]
        assert find(stage, "error")["exception_type"] == "CancelledError"
        assert find("admission.rollback", "context_unwound")["remaining_ms"] == 0
        assert not any(r["stage"] == "recorder" for r in rows)
    elif fault == "near_deadline":
        result = find("task", "succeeded")
        assert result["remaining_ms"] == 250
        assert result["fetch_run_id"] == fid
    elif fault == "lost_fence":
        assert find("execution", "lost_fence")["reason"] == "lost_claim"
    else:
        assert find("execution", "failed")["reason"] == "worker_timeout"
        assert find("execution.rollback", "context_unwound")["exception_type"] == "CancelledError"
        assert find("recorder", "started")["remaining_ms"] > 1900
        outcome = "timeout" if fault == "record_timeout" else "record_failed"
        assert find("recorder", outcome)["fetch_run_id"] == fid
