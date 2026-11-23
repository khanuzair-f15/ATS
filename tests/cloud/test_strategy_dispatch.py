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
    req.json = AsyncMock(return_value={"mode": mode, "worker_id": "test"})
    synth, real = AsyncMock(return_value="synthetic"), AsyncMock(return_value="strategy")
    monkeypatch.setattr(worker, "run_dispatch", synth)
    monkeypatch.setattr(strategy_worker, "run_strategy_dispatch", real)
    assert await run_extract(req, MagicMock()) == (mode or "synthetic")
    assert (synth.await_count, real.await_count) == ((0, 1) if mode else (1, 0))
