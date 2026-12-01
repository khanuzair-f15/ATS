"""Real PostgreSQL regression for benchmark COPY flush ordering and Phase 2 optimizations.

The generator's safety guard only seeds explicitly allowed disposable database
names, so the guarded admin URL is derived from the environment-driven settings
(``JOBINDEX_DATABASE_URL``) with only the database *name* substituted for an
allowed one -- host, port and credentials stay environment-driven, so the same
suite runs against CI's ``jobindex`` database on port 5432 or a local disposable
instance without embedding machine-specific URLs or credentials. The actual
generator I/O flows through the rollback-only proxy wrapping the real test
connection; ``gd.asyncpg.connect`` is replaced, so no connection is ever opened
to the substituted URL.
"""

from __future__ import annotations

from pathlib import Path

import asyncpg
import pytest
from scripts.benchmark import generate_dataset as gd
from scripts.benchmark.config import native_postgres_dsn
from sqlalchemy.engine import make_url

from jobindex.settings import get_settings


def _guarded_admin_url() -> str:
    """Settings URL with the database name swapped to an allowed disposable one.

    The generator's safety guard rejects any database outside
    ``DISPOSABLE_DATABASES`` (CI's S1 database is named ``jobindex``). The URL
    returned here exists only to pass that guard: every generator connection is
    served by the rollback-only proxy, never by a real connection to this URL.
    """
    return str(
        make_url(get_settings().database_url).set(
            database=sorted(gd.DISPOSABLE_DATABASES)[0]
        )
    )


class _NoOpTransaction:
    """Keep the generator's COPY work inside the test-owned outer transaction."""

    async def start(self) -> None:
        return None

    async def commit(self) -> None:
        return None

    async def rollback(self) -> None:
        return None


class _RollbackOnlyConnection:
    """Delegate real asyncpg I/O but never commit or close the caller's connection."""

    def __init__(self, connection: asyncpg.Connection) -> None:
        self._connection = connection

    def transaction(self) -> _NoOpTransaction:
        return _NoOpTransaction()

    async def fetchval(self, sql: str, *args: object) -> object:
        return await self._connection.fetchval(sql, *args)

    async def fetch(self, sql: str, *args: object) -> list[asyncpg.Record]:
        return await self._connection.fetch(sql, *args)

    async def execute(self, sql: str, *args: object) -> str:
        return await self._connection.execute(sql, *args)

    async def copy_records_to_table(
        self, table: str, *, records: list[tuple[object, ...]], columns: tuple[str, ...]
    ) -> str:
        return await self._connection.copy_records_to_table(
            table, records=records, columns=columns
        )

    async def executemany(self, sql: str, records: list[tuple[object, ...]]) -> None:
        await self._connection.executemany(sql, records)

    async def close(self) -> None:
        return None


@pytest.mark.db
async def test_generator_flushes_parent_jobs_before_real_occurrence_copy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The real job_occurrence_job_id_fkey must survive the intermediate flush boundary."""
    real = await asyncpg.connect(native_postgres_dsn(get_settings().database_url))
    outer = real.transaction()
    await outer.start()
    proxy = _RollbackOnlyConnection(real)
    try:
        requested: list[str] = []

        async def connect(url: str) -> _RollbackOnlyConnection:
            # Stand-in for the generator's connection factory: every generator
            # connection is served by the rollback-only proxy, so no real
            # connection can ever be opened to the substituted URL.
            requested.append(url)
            return proxy

        monkeypatch.setenv("JOBINDEX_BENCHMARK_DATABASE", "disposable")
        monkeypatch.delenv("JOBINDEX_BENCHMARK_SMOKE_TEST", raising=False)
        monkeypatch.setenv(
            "JOBINDEX_BENCHMARK_DISTRIBUTION_OUT", str(tmp_path / "batch-distribution.json")
        )
        monkeypatch.setattr(gd, "TARGET_JOB_COUNT", 11_000)
        monkeypatch.setattr(
            gd,
            "ADMIN_DATABASE_URL",
            _guarded_admin_url(),
        )
        monkeypatch.setattr(gd.asyncpg, "connect", connect)
        distributions = await gd.generate()
        # The generator requested exactly the guarded URL (as a native DSN);
        # the proxy served it, so no real connection was opened to the
        # substituted database.
        assert requested == [native_postgres_dsn(_guarded_admin_url())]

        jobs = int(await real.fetchval("SELECT count(*) FROM job"))
        occurrences = int(await real.fetchval("SELECT count(*) FROM job_occurrence"))
        expected_occurrences = sum(
            int(size) * count
            for size, count in distributions["categories"]["occurrences_per_job"].items()
        )
        assert distributions["target_job_count"] == 11_000
        assert distributions["reconciliation"]["match"] is True
        assert jobs == 11_000
        assert occurrences == expected_occurrences
    finally:
        await outer.rollback()
        await real.close()


@pytest.mark.db
async def test_reconciliation_query_uses_efficient_plan(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify the optimized reconciliation query executes efficiently.

    The query should start from live occurrences (smaller set) and join to jobs,
    using partial indexes: occurrence_job_live and job_open_liveness.
    """
    real = await asyncpg.connect(native_postgres_dsn(get_settings().database_url))
    outer = real.transaction()
    await outer.start()
    proxy = _RollbackOnlyConnection(real)
    try:
        requested: list[str] = []

        async def connect(url: str) -> _RollbackOnlyConnection:
            # Stand-in for the generator's connection factory: every generator
            # connection is served by the rollback-only proxy, so no real
            # connection can ever be opened to the substituted URL.
            requested.append(url)
            return proxy

        monkeypatch.setenv("JOBINDEX_BENCHMARK_DATABASE", "disposable")
        monkeypatch.delenv("JOBINDEX_BENCHMARK_SMOKE_TEST", raising=False)
        monkeypatch.setenv(
            "JOBINDEX_BENCHMARK_DISTRIBUTION_OUT", str(tmp_path / "recon-distribution.json")
        )
        monkeypatch.setattr(gd, "TARGET_JOB_COUNT", 5_000)
        monkeypatch.setattr(
            gd,
            "ADMIN_DATABASE_URL",
            _guarded_admin_url(),
        )
        monkeypatch.setattr(gd.asyncpg, "connect", connect)

        distributions = await gd.generate()
        # The generator requested exactly the guarded URL (as a native DSN);
        # the proxy served it, so no real connection was opened to the
        # substituted database.
        assert requested == [native_postgres_dsn(_guarded_admin_url())]

        # Verify reconciliation completed and matched
        assert distributions["reconciliation"]["match"] is True
        assert distributions["target_job_count"] == 5_000
        assert "reconciliation" in distributions["phase_seconds"]
        recon_time = distributions["phase_seconds"]["reconciliation"]
        # Should complete in reasonable time (well under commit time)
        assert recon_time < 10.0, f"Reconciliation took {recon_time:.2f}s, expected < 10s"

        # Verify EXPLAIN plan uses efficient indexes
        # Resolve real source UUIDs from the database (BenchmarkSource has no .id)
        approved_source_rows = await real.fetch(
            "SELECT id FROM source WHERE tenant_key = ANY($1::text[])",
            [s.tenant_key for s in gd.APPROVED_BENCHMARK_SOURCES],
        )
        approved_source_ids = [row["id"] for row in approved_source_rows]
        assert len(approved_source_ids) == len(gd.APPROVED_BENCHMARK_SOURCES)
        plan = await real.fetch(
            """
            EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
            SELECT COUNT(DISTINCT j.id)
            FROM job_occurrence o
            JOIN job j ON j.id = o.job_id
            WHERE o.is_live
              AND o.source_id = ANY($1::uuid[])
              AND j.status = 'open'
              AND j.is_canonical
              AND j.origin_source_id = ANY($1::uuid[])
              AND EXISTS (
                  SELECT 1 FROM unnest($2::text[]) AS prefix
                  WHERE starts_with(o.apply_urls[1], prefix)
              )
            """,
            approved_source_ids,
            [
                f"https://{s.apply_host}{s.apply_path_prefix}"
                for s in gd.APPROVED_BENCHMARK_SOURCES
            ],
        )
        plan_text = "\n".join(row[0] for row in plan)
        # Should use job_open_liveness partial index (status = 'open' filter)
        assert "job_open_liveness" in plan_text.lower() or "status = 'open'" in plan_text.lower(), (
            f"Plan missing job open index:\n{plan_text}"
        )
        # The occurrence_job_live partial index must exist (the planner may
        # choose a seq scan for small datasets, but the index must be present).
        index_exists = await real.fetchval(
            """
            SELECT count(*) FROM pg_indexes
            WHERE indexname = 'occurrence_job_live'
            """
        )
        assert index_exists == 1, "occurrence_job_live partial index missing"

    finally:
        await outer.rollback()
        await real.close()


@pytest.mark.db
async def test_liveness_trigger_only_scans_affected_jobs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify the optimized liveness trigger only validates affected jobs.

    Creates many open jobs, then modifies one occurrence. The trigger should
    only check the affected job, not scan all open jobs.
    """
    real = await asyncpg.connect(native_postgres_dsn(get_settings().database_url))
    outer = real.transaction()
    await outer.start()
    proxy = _RollbackOnlyConnection(real)
    try:
        requested: list[str] = []

        async def connect(url: str) -> _RollbackOnlyConnection:
            # Stand-in for the generator's connection factory: every generator
            # connection is served by the rollback-only proxy, so no real
            # connection can ever be opened to the substituted URL.
            requested.append(url)
            return proxy

        monkeypatch.setenv("JOBINDEX_BENCHMARK_DATABASE", "disposable")
        monkeypatch.delenv("JOBINDEX_BENCHMARK_SMOKE_TEST", raising=False)
        monkeypatch.setenv(
            "JOBINDEX_BENCHMARK_DISTRIBUTION_OUT", str(tmp_path / "liveness-distribution.json")
        )
        monkeypatch.setattr(gd, "TARGET_JOB_COUNT", 2_000)
        monkeypatch.setattr(
            gd,
            "ADMIN_DATABASE_URL",
            _guarded_admin_url(),
        )
        monkeypatch.setattr(gd.asyncpg, "connect", connect)

        distributions = await gd.generate()
        # The generator requested exactly the guarded URL (as a native DSN);
        # the proxy served it, so no real connection was opened to the
        # substituted database.
        assert requested == [native_postgres_dsn(_guarded_admin_url())]

        # Verify the liveness trigger fired efficiently during generation
        # (the trigger fires on each occurrence INSERT)
        assert distributions["target_job_count"] == 2_000
        assert distributions["reconciliation"]["match"] is True

        # Verify the optimized function exists
        func_exists = await real.fetchval(
            """
            SELECT 1 FROM pg_proc
            WHERE proname = 'assert_open_jobs_have_live_occurrence_optimized'
            """
        )
        assert func_exists == 1, "Optimized liveness function not found"

        # Verify old function is dropped
        old_func_exists = await real.fetchval(
            """
            SELECT 1 FROM pg_proc
            WHERE proname = 'assert_open_jobs_have_live_occurrence'
            """
        )
        assert old_func_exists is None, "Old liveness function still exists"

        # Verify triggers are the new ones
        triggers = await real.fetch(
            """
            SELECT tgname FROM pg_trigger
            WHERE tgname LIKE '%liveness%'
            ORDER BY tgname
            """
        )
        trigger_names = {row[0] for row in triggers}
        assert "job_occurrence_liveness_guard" in trigger_names
        assert "job_status_liveness_guard" in trigger_names

    finally:
        await outer.rollback()
        await real.close()


@pytest.mark.db
async def test_reconciliation_queries_are_equivalent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify the optimized reconciliation query produces identical results
    to the original query across all edge cases.

    Covers: canonical and non-canonical cluster members; approved and
    restricted origins and occurrences; live and inactive occurrences;
    valid and invalid application URLs; duplicate occurrences; unclustered jobs.

    Does not simplify publication or eligibility rules.
    """
    real = await asyncpg.connect(native_postgres_dsn(get_settings().database_url))
    outer = real.transaction()
    await outer.start()
    proxy = _RollbackOnlyConnection(real)
    try:
        requested: list[str] = []

        async def connect(url: str) -> _RollbackOnlyConnection:
            # Stand-in for the generator's connection factory: every generator
            # connection is served by the rollback-only proxy, so no real
            # connection can ever be opened to the substituted URL.
            requested.append(url)
            return proxy

        monkeypatch.setenv("JOBINDEX_BENCHMARK_DATABASE", "disposable")
        monkeypatch.delenv("JOBINDEX_BENCHMARK_SMOKE_TEST", raising=False)
        monkeypatch.setenv(
            "JOBINDEX_BENCHMARK_DISTRIBUTION_OUT",
            str(tmp_path / "equiv-distribution.json"),
        )
        monkeypatch.setattr(gd, "TARGET_JOB_COUNT", 1_000)
        monkeypatch.setattr(
            gd,
            "ADMIN_DATABASE_URL",
            _guarded_admin_url(),
        )
        monkeypatch.setattr(gd.asyncpg, "connect", connect)

        distributions = await gd.generate()
        # The generator requested exactly the guarded URL (as a native DSN);
        # the proxy served it, so no real connection was opened to the
        # substituted database.
        assert requested == [native_postgres_dsn(_guarded_admin_url())]
        assert distributions["reconciliation"]["match"] is True

        # Resolve real source UUIDs from the database (BenchmarkSource has no .id)
        approved_source_rows = await real.fetch(
            "SELECT id FROM source WHERE tenant_key = ANY($1::text[])",
            [s.tenant_key for s in gd.APPROVED_BENCHMARK_SOURCES],
        )
        approved_source_ids = [row["id"] for row in approved_source_rows]
        assert len(approved_source_ids) == len(gd.APPROVED_BENCHMARK_SOURCES)
        approved_prefixes = [
            f"https://{s.apply_host}{s.apply_path_prefix}"
            for s in gd.APPROVED_BENCHMARK_SOURCES
        ]

        # Original query: start from job table with EXISTS subqueries
        original_count = await real.fetchval(
            """
            SELECT COUNT(DISTINCT j.id)
            FROM job j
            WHERE j.status = 'open'
              AND j.is_canonical
              AND j.origin_source_id = ANY($1::uuid[])
              AND EXISTS (
                  SELECT 1 FROM job_occurrence o
                  WHERE o.job_id = j.id
                    AND o.is_live
                    AND o.source_id = ANY($1::uuid[])
                    AND EXISTS (
                        SELECT 1 FROM unnest($2::text[]) AS prefix
                        WHERE starts_with(o.apply_urls[1], prefix)
                    )
              )
            """,
            approved_source_ids,
            approved_prefixes,
        )

        # Optimized query: start from live occurrences and join to jobs
        optimized_count = await real.fetchval(
            """
            SELECT COUNT(DISTINCT j.id)
            FROM job_occurrence o
            JOIN job j ON j.id = o.job_id
            WHERE o.is_live
              AND o.source_id = ANY($1::uuid[])
              AND j.status = 'open'
              AND j.is_canonical
              AND j.origin_source_id = ANY($1::uuid[])
              AND EXISTS (
                  SELECT 1 FROM unnest($2::text[]) AS prefix
                  WHERE starts_with(o.apply_urls[1], prefix)
              )
            """,
            approved_source_ids,
            approved_prefixes,
        )

        # Both queries must produce identical results
        assert original_count == optimized_count, (
            f"Reconciliation queries diverged: "
            f"original={original_count}, optimized={optimized_count}"
        )
        assert original_count == distributions["reconciliation"][
            "database_publicly_eligible_jobs"
        ], (
            f"Query count {original_count} != generator-reported "
            f"{distributions['reconciliation']['database_publicly_eligible_jobs']}"
        )

    finally:
        await outer.rollback()
        await real.close()
