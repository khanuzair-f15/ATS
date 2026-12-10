from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from jobindex.api.monitoring import run_extract
from jobindex.cloud import strategy_worker, worker


@pytest.mark.parametrize(
    "flag,auth,expected", [(None, True, 403), ("true", True, 403), ("1", False, 401)]
)
async def test_explicit_mode_needs_secret_and_exact_server_flag(monkeypatch, flag, auth, expected):
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "fixture")
    if flag is None:
        monkeypatch.delenv("JOBINDEX_REAL_EXTRACTION", raising=False)
    else:
        monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", flag)
    req = MagicMock(headers={"authorization": "Bearer fixture"} if auth else {})
    req.body = AsyncMock(return_value=b'{"mode": "strategy", "JOBINDEX_REAL_EXTRACTION": "1"}')
    req.json = AsyncMock(return_value={"mode": "strategy", "JOBINDEX_REAL_EXTRACTION": "1"})
    session = MagicMock()
    with pytest.raises(HTTPException) as exc:
        await run_extract(req, session)
    assert exc.value.status_code == expected
    session.begin.assert_not_called()


@pytest.mark.parametrize("mode", [None, "strategy"])
async def test_default_calls_synthetic_even_when_flag_enabled(monkeypatch, mode):
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "fixture")
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "1")
    req = MagicMock(headers={"authorization": "Bearer fixture"})
    req.body = AsyncMock(
        return_value=(
            b'{"mode": "strategy", "worker_id": "test"}'
            if mode
            else b'{"mode": null, "worker_id": "test"}'
        )
    )
    req.json = AsyncMock(return_value={"mode": mode, "worker_id": "test"})
    synth, real = AsyncMock(return_value="synthetic"), AsyncMock(return_value="strategy")
    monkeypatch.setattr(worker, "run_dispatch", synth)
    monkeypatch.setattr(strategy_worker, "run_strategy_dispatch", real)
    assert await run_extract(req, MagicMock()) == (mode or "synthetic")
    assert (synth.await_count, real.await_count) == ((0, 1) if mode else (1, 0))


@pytest.mark.parametrize("recorder_available", [True, False])
async def test_endpoint_post_admission_fault(monkeypatch, recorder_available, capsys):
    import json
    from datetime import UTC, datetime
    from uuid import uuid4

    import httpx

    from jobindex.api.app import create_app
    from jobindex.db.session import get_session

    app = create_app()
    db = MagicMock()
    db.connection = AsyncMock()
    db.execute = AsyncMock()
    db.scalar = AsyncMock(return_value=datetime.now(UTC))

    async def fake_db():
        yield db

    app.dependency_overrides[get_session] = fake_db
    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "fixture")
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "1")
    task = dict(id=11, run_id=uuid4(), source_id=uuid4(), claim_token=uuid4(), attempts=1)
    fid = str(uuid4())
    monkeypatch.setattr(strategy_worker, "_reserve", AsyncMock(return_value=(task, fid)))
    monkeypatch.setattr(strategy_worker, "_recover", AsyncMock(return_value=0))
    monkeypatch.setattr(strategy_worker, "_finish", AsyncMock(side_effect=RuntimeError("private")))
    finalize = AsyncMock(side_effect=None if recorder_available else RuntimeError("private"))
    monkeypatch.setattr(strategy_worker.queue, "finalize_fetch_run", finalize)
    monkeypatch.setattr(strategy_worker.queue, "retry_task", AsyncMock(return_value=False))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://fixture",
    ) as client:
        response = await client.post(
            "/api/extract", json={"mode": "strategy"}, headers={"Authorization": "Bearer fixture"}
        )
    assert response.status_code == (200 if recorder_available else 503)
    assert "private" not in response.text
    if recorder_available:
        assert response.json()["failed"] == 1
    assert finalize.await_args.args == (db, fid, str(task["claim_token"]))
    assert db.begin.call_count == 3
    raw = capsys.readouterr().out
    assert "private" not in raw and str(task["claim_token"]) not in raw
    records = [json.loads(line) for line in raw.splitlines()]
    assert len({r["invocation"] for r in records}) == 1
    assert any(r["stage"] == "authentication" for r in records)
    if not recorder_available:
        assert any(r["stage"] == "recorder" and r["outcome"] == "record_failed" for r in records)
        assert records[-1]["reason"] == "inspect_attempt" and records[-1]["fetch_run_id"] == fid


@pytest.mark.parametrize("auth", [False, True])
async def test_maintenance_endpoint_independent_of_dispatch(monkeypatch, auth):
    from uuid import uuid4

    import httpx

    from jobindex.api.app import create_app

    monkeypatch.setenv("JOBINDEX_CRON_SECRET", "fixture")
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "0")
    monkeypatch.setenv(
        "JOBINDEX_DATABASE_URL",
        "postgresql+asyncpg://jobindex:jobindex@127.0.0.1:5432/jobindex_test_disposable",
    )
    monkeypatch.setenv("JOBINDEX_ENVIRONMENT", "development")
    recover = AsyncMock(return_value={"recovered": 0})
    monkeypatch.setattr(strategy_worker, "recover_attempt", recover)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://fixture"
    ) as client:
        response = await client.post(
            "/api/maintenance/strategy/3/preview",
            params={k: str(uuid4()) for k in ("source_id", "run_id", "fetch_run_id")},
            headers={"Authorization": "Bearer fixture"} if auth else {},
        )
    assert response.status_code == (200 if auth else 401)
    assert recover.await_count == int(auth)
    if auth:
        assert recover.await_args.kwargs == {"execute": False}
