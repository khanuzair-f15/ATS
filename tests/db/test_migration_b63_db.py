"""B63 migration-chain invariants at integrated head 0045 (Workstream E/F).

Catalog-level assertions on a migration-built disposable database:
RLS deny-by-default on Track B tables, the 0029 partial dispatch
index (and intentional absence of the pre-0029 source index), the
0028 canonical constraint triggers, and zero PUBLIC privileges.
Roles created after the chain applies must gain nothing (guarded
REVOKEs + empty default ACLs); the privilege matrix itself is
verified by the B63 evidence run
(docs/track-b-evidence-2026-12-08/gate5/MIGRATION_VERIFICATION.md).
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

B_TABLES = (
    "rate_domain",
    "rate_reservation",
    "rate_waiter",
    "job_enrichment",
    "ingest_generation",
    "ingest_staged_posting",
)


@pytest.mark.db
async def test_b63_head_revision(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as conn:
        rev = (
            await conn.execute(text("SELECT version_num FROM alembic_version"))
        ).scalar_one()
    assert rev == "0045_c_epoch_suspect_atomicity"


@pytest.mark.db
async def test_b63_rls_enabled_no_public_privileges(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT relname, relrowsecurity FROM pg_class "
                    "WHERE relname = ANY(:tables)"
                ),
                {"tables": list(B_TABLES)},
            )
        ).all()
        assert {r.relname for r in rows} == set(B_TABLES)
        assert all(r.relrowsecurity for r in rows)
        for table in B_TABLES:
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                granted = (
                    await conn.execute(
                        text("SELECT has_table_privilege('public', :t, :p)"),
                        {"t": f"public.{table}", "p": priv},
                    )
                ).scalar_one()
                assert granted is False, f"PUBLIC holds {priv} on {table}"


@pytest.mark.db
async def test_b63_index_and_trigger_state(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as conn:
        idx = {
            r.indexname: r.indexdef
            for r in (
                await conn.execute(
                    text(
                        "SELECT indexname, indexdef FROM pg_indexes "
                        "WHERE schemaname = 'public' AND tablename LIKE 'rate_%'"
                    )
                )
            ).all()
        }
        # 0029 WAL optimization: partial dispatch index replaces the
        # full one; the source index is intentionally dropped.
        assert "WHERE" in idx["rate_reservation_dispatch_idx"]
        assert "rate_reservation_source_idx" not in idx
        trigs = {
            r.tgname
            for r in (
                await conn.execute(
                    text(
                        "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal "
                        "AND tgname LIKE '%canonical%'"
                    )
                )
            ).all()
        }
        assert {"cluster_has_canonical", "job_cluster_membership_canonical"} <= trigs
        fk = (
            await conn.execute(
                text(
                    "SELECT count(*) FROM pg_constraint "
                    "WHERE conname = 'fk_ingest_generation_lone_reservation'"
                )
            )
        ).scalar_one()
        # B58: 0033 adds the FK only where E's canonical table
        # already exists (integration order E 0025 -> B 0026..0035).
        # On a B-chain-only database the FK is legitimately absent;
        # the re-cycle below proves it appears once E's table is
        # present before 0033 runs.
        e_table = (
            await conn.execute(
                text(
                    "SELECT to_regclass('public.storage_admission_reservation') "
                    "IS NOT NULL"
                )
            )
        ).scalar_one()
        assert fk in (0, 1)
        if fk == 1:
            assert e_table is True
    if fk == 0:
        # Seed E's table, re-apply 0033, and require the FK; then
        # restore head. Alembic env reads JOBINDEX_DATABASE_URL.
        # Subprocess: migrations/env.py drives asyncio.run, which
        # cannot nest inside this test's event loop.
        import subprocess
        import sys

        from tests.db.conftest import _E_S1_DDL

        def _alembic(*args: str) -> None:
            proc = subprocess.run(  # noqa: S603 - fixed argv, test-local
                [sys.executable, "-m", "alembic", *args],
                capture_output=True,
                text=True,
                timeout=300,
            )
            assert proc.returncode == 0, proc.stderr[-2000:]

        _alembic("downgrade", "0033_staging_bound")
        async with db_engine.connect() as conn:
            for stmt in _E_S1_DDL:
                await conn.execute(text(stmt))
            await conn.commit()
        _alembic("upgrade", "0036_reconcile_sweep")
        async with db_engine.connect() as conn:
            fk_after = (
                await conn.execute(
                    text(
                        "SELECT count(*) FROM pg_constraint "
                        "WHERE conname = 'fk_ingest_generation_lone_reservation'"
                    )
                )
            ).scalar_one()
        assert fk_after == 1
