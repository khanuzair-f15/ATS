"""Privilege hardening matrix (SEC-06/07/21, D6/M5; JI-PROMPT-2026-12-08-06 WS-C).

Runs against a disposable database migrated through
``0040_f06_mf4_operational_roles``. Every negative asserts the exact
SQLSTATE 42501 (insufficient_privilege): a missing relation or
function (42P01/42883) is a failed test, never enforcement evidence.

Role context is established with SET ROLE from the owner connection;
RLS policies and grants apply to the assumed role. Direct LOGIN
connections are exercised by the WS-C evidence harness.
"""
from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

pytestmark = pytest.mark.db

INSUFFICIENT_PRIVILEGE = "42501"


def _sqlstate(exc: DBAPIError) -> str | None:
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


async def _as_role(engine: AsyncEngine, role: str, statement: str) -> None:
    async with engine.connect() as connection:
        await connection.execute(text(f"SET ROLE {role}"))
        await connection.execute(text(statement))
        await connection.rollback()


async def _expect_42501(engine: AsyncEngine, role: str, statement: str) -> None:
    with pytest.raises(DBAPIError) as excinfo:
        await _as_role(engine, role, statement)
    assert _sqlstate(excinfo.value) == INSUFFICIENT_PRIVILEGE, (
        f"{role} executing {statement!r} raised "
        f"{_sqlstate(excinfo.value)}, expected 42501"
    )


# --- search_reader -------------------------------------------------------


async def test_reader_positive_projection(db_engine: AsyncEngine) -> None:
    await _as_role(db_engine, "search_reader", "SELECT id, title FROM job LIMIT 1")
    await _as_role(db_engine, "search_reader", "SELECT key FROM platform LIMIT 1")
    await _as_role(db_engine, "search_reader", "SELECT id, source_url FROM job_occurrence LIMIT 1")


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT config FROM source LIMIT 1",
        "SELECT origin_external_id FROM job LIMIT 1",
        "SELECT content_hash FROM job LIMIT 1",
        "SELECT external_id FROM job_occurrence LIMIT 1",
        "SELECT * FROM publication_approval_record LIMIT 1",
        "SELECT * FROM search_rate_limit_bucket LIMIT 1",
        "SELECT * FROM fetch_run LIMIT 1",
        "SELECT * FROM change_event LIMIT 1",
        "SELECT * FROM serverless_task_queue LIMIT 1",
        "UPDATE job SET title = title WHERE false",
        "INSERT INTO platform (key, display_name) VALUES ('x', 'x')",
        "SELECT dispatch_serverless_tasks(1)",
        "SELECT * FROM job_closure_candidates LIMIT 1",
    ],
)
async def test_reader_negatives_42501(db_engine: AsyncEngine, statement: str) -> None:
    await _expect_42501(db_engine, "search_reader", statement)


# --- search_limiter --------------------------------------------------------


async def test_limiter_positive_bucket(db_engine: AsyncEngine) -> None:
    await _as_role(
        db_engine,
        "search_limiter",
        "INSERT INTO search_rate_limit_bucket (key, window_start, count) "
        "VALUES ('wsc-test', now(), 1) ON CONFLICT DO NOTHING",
    )


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT id FROM job LIMIT 1",
        "SELECT * FROM publication_approval_record LIMIT 1",
        "SELECT dispatch_serverless_tasks(1)",
    ],
)
async def test_limiter_negatives_42501(db_engine: AsyncEngine, statement: str) -> None:
    await _expect_42501(db_engine, "search_limiter", statement)


# --- jobindex_worker -------------------------------------------------------


async def test_worker_positive_operations(db_engine: AsyncEngine) -> None:
    await _as_role(db_engine, "jobindex_worker", "SELECT id FROM job LIMIT 1")
    await _as_role(db_engine, "jobindex_worker", "SELECT id FROM job_closure_candidates LIMIT 1")
    await _as_role(db_engine, "jobindex_worker", "SELECT dispatch_serverless_tasks(1)")
    # Platform seed + worker record insert in one rolled-back
    # transaction so the shared test database is never polluted.
    async with db_engine.connect() as connection:
        await connection.execute(
            text(
                "INSERT INTO platform (key, display_name, family, class, wave, "
                "coverage_reason) VALUES ('wsc', 'wsc', 'ats', 'C1', 'wsc', 'wsc') "
                "ON CONFLICT DO NOTHING"
            )
        )
        await connection.execute(text("SET ROLE jobindex_worker"))
        await connection.execute(
            text(
                "INSERT INTO publication_approval_record "
                "(platform_key, tenant_key, source_key, decision, decided_by, "
                "evidence_ref, rationale) "
                "VALUES ('wsc', 'wsc', 'wsc/wsc', 'revoke', 'wsc-test', 'wsc', 'wsc')"
            )
        )
        await connection.rollback()


@pytest.mark.parametrize(
    "statement",
    [
        # Append-only: rewrite denied at privilege level.
        "UPDATE publication_approval_record SET decision = 'approve' WHERE false",
        "DELETE FROM publication_approval_record WHERE false",
        # Limiter bucket is not worker surface.
        "SELECT * FROM search_rate_limit_bucket LIMIT 1",
        # DDL denied.
        "CREATE TABLE wsc_forbidden (id int)",
        "ALTER TABLE job ADD COLUMN wsc_forbidden int",
        "DROP TABLE job",
    ],
)
async def test_worker_negatives_42501(db_engine: AsyncEngine, statement: str) -> None:
    await _expect_42501(db_engine, "jobindex_worker", statement)


# --- jobindex_readiness -----------------------------------------------------


async def test_readiness_positive(db_engine: AsyncEngine) -> None:
    await _as_role(db_engine, "jobindex_readiness", "SELECT 1")
    await _as_role(db_engine, "jobindex_readiness", "SELECT version_num FROM alembic_version")


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT id FROM job LIMIT 1",
        "SELECT key FROM platform LIMIT 1",
        "SELECT * FROM publication_approval_record LIMIT 1",
        "SELECT dispatch_serverless_tasks(1)",
    ],
)
async def test_readiness_negatives_42501(db_engine: AsyncEngine, statement: str) -> None:
    await _expect_42501(db_engine, "jobindex_readiness", statement)


# --- PUBLIC / function surface (SEC-07) ------------------------------------


async def test_no_public_execute_on_functions(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT p.proname FROM pg_proc p "
                    "JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "WHERE n.nspname = 'public' "
                    "AND has_function_privilege('public', p.oid, 'EXECUTE') "
                    # Extension-owned functions (intarray, pg_trgm, ...)
                    # carry their extension's ACL; the hardening
                    # contract covers application functions.
                    "AND NOT EXISTS (SELECT 1 FROM pg_depend d "
                    "WHERE d.objid = p.oid AND d.deptype = 'e')"
                )
            )
        ).scalars().all()
    assert rows == [], f"PUBLIC retains EXECUTE on: {rows}"


async def test_closure_view_security_invoker(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        options = (
            await connection.execute(
                text(
                    "SELECT reloptions FROM pg_class "
                    "WHERE relname = 'job_closure_candidates'"
                )
            )
        ).scalar_one()
    assert options is not None and "security_invoker=true" in options


async def test_rls_enabled_with_policies(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT c.relname, c.relrowsecurity, "
                    "(SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind = 'r'"
                )
            )
        ).all()
    by_table = {row[0]: (row[1], row[2]) for row in rows}
    for table in ("platform", "source", "job", "job_occurrence"):
        enabled, policies = by_table[table]
        assert enabled, f"RLS not enabled on {table}"
        assert policies >= 2, f"{table} missing reader+worker policies"
