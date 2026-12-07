from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from scripts import ingest_greenhouse_once as runner
from sqlalchemy import inspect

from jobindex.connectors.context import ConnectorContext
from jobindex.db.enums import TenantStatus
from jobindex.db.models import Source

REF = "a" * 20
ARGS = [
    "--source-id",
    str(runner.SOURCE_ID),
    "--board-url",
    runner.BOARD_URL,
    "--confirm-board",
    runner.BOARD,
    "--confirm-project",
    REF,
]


def test_commit_requires_exact_flag_and_both_confirmations():
    assert not runner.arguments(ARGS).commit
    assert runner.arguments([*ARGS, "--commit"]).commit
    for args in (ARGS[:-2], ARGS[:4] + ARGS[6:], [*ARGS, "--comm"]):
        with pytest.raises(SystemExit):
            runner.arguments(args)
    for index in (1, 3, 5):
        args = ARGS.copy()
        args[index] = "00000000-0000-0000-0000-000000000000" if index == 1 else "other"
        with pytest.raises(runner.Refused):
            runner.arguments(args)


@pytest.mark.parametrize("host", [f"db.{REF}.supabase.co", "aws-0-us-east-1.pooler.supabase.com"])
def test_project_validation(host):
    dsn = f"postgresql+asyncpg://postgres.{REF}@{host}:5432/postgres"
    runner.verify_project(dsn, REF)
    for wrong in (
        dsn + "?host=localhost",
        dsn.replace(host, host + ".example.org"),
        dsn.replace(REF, "b" * 20),
    ):
        with pytest.raises(runner.Refused):
            runner.verify_project(wrong, REF)


@pytest.mark.parametrize("status", [200, 403])
async def test_preview_is_read_only_and_uses_shared_listing_validation(monkeypatch, status):
    session = MagicMock()
    session.in_transaction.return_value = False
    session.execute = AsyncMock()
    session.begin.return_value.__aenter__ = AsyncMock()
    session.begin.return_value.__aexit__ = AsyncMock()
    source = Source(
        id=runner.SOURCE_ID,
        tenant_key=runner.BOARD,
        enabled=False,
        tenant_status=TenantStatus.CANDIDATE,
        rate_limit_rps=1,
        max_concurrency=1,
        expected_min_jobs=1,
    )
    session.scalar = AsyncMock(return_value=source)
    requests = []

    def respond(request):
        requests.append(request)
        # Pay-enrichment detail calls follow a successful listing whose
        # posting lacks salary; they are not listing attempts.
        if request.url.path.endswith("/jobs/12"):
            return httpx.Response(200, json={"id": 12, "title": "Test"})
        return httpx.Response(
            status, json={"jobs": [{"id": 12, "title": "Test"}], "meta": {"total": 1}}
        )

    async def enter(ctx):
        ctx._client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        return ctx

    monkeypatch.setattr(ConnectorContext, "__aenter__", enter)
    run = await runner.run_once(session, commit=False)
    listing_requests = [r for r in requests if r.url.path.endswith("/jobs")]
    assert len(listing_requests) == 1 and run.jobs_found == int(status == 200)
    assert len(requests) == (2 if status == 200 else 1)
    assert run.listing_complete == (status == 200) and inspect(run).transient
    assert not source.enabled and source.tenant_status == TenantStatus.CANDIDATE
    assert run.jobs_new == run.jobs_updated == run.jobs_closed == 0
    assert str(session.execute.await_args.args[0]) == "SET TRANSACTION READ ONLY"
    session.add.assert_not_called()
    session.flush.assert_not_called()


def test_driver_exception_is_redacted(monkeypatch, capsys):
    monkeypatch.setattr(runner, "execute", AsyncMock(side_effect=RuntimeError("sensitive-value")))
    assert runner.main(ARGS) == 1
    assert "sensitive-value" not in str(capsys.readouterr())


@pytest.mark.parametrize("outcome,code", [("success", 0), ("failure", 1), ("partial", 1)])
async def test_cli_reports_result_and_exit_code(outcome, code, monkeypatch, capsys):
    import json
    from types import SimpleNamespace

    from jobindex.db.models import FetchRun

    dsn = f"postgresql+asyncpg://private_user@db.{REF}.supabase.co/postgres"
    monkeypatch.setattr(runner, "get_settings", lambda: SimpleNamespace(database_url=dsn))
    monkeypatch.setattr(runner, "get_session_factory", MagicMock())
    monkeypatch.setattr(runner, "dispose_engine", AsyncMock())
    result = FetchRun(
        outcome=outcome,
        listing_complete=(code == 0),
        jobs_found=2,
        jobs_new=0,
        jobs_updated=0,
        jobs_unchanged=0,
        jobs_rejected=int(code != 0),
        jobs_stale=0,
        jobs_closed=0,
    )
    monkeypatch.setattr(runner, "run_once", AsyncMock(return_value=result))
    assert await runner.execute(runner.arguments(ARGS)) == code
    output = capsys.readouterr().out
    assert "private_user" not in output and "supabase.co" not in output
    summary = json.loads(output)
    assert summary["mode"] == "dry-run" and summary["outcome"] == outcome
    assert summary["discovered"] == 2 and summary["rejected"] == int(code != 0)
