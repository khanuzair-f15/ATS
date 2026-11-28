"""Real PostgreSQL regression for benchmark COPY flush ordering."""

from __future__ import annotations

from pathlib import Path

import asyncpg
import pytest
from scripts.benchmark import generate_dataset as gd
from scripts.benchmark.config import native_postgres_dsn

from jobindex.settings import get_settings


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
        assert await real.fetchval("SELECT count(*) FROM job") == 0

        async def connect(_url: str) -> _RollbackOnlyConnection:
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
            "postgresql+asyncpg://jobindex@localhost:5432/jobindex_benchmark_disposable",
        )
        monkeypatch.setattr(gd.asyncpg, "connect", connect)

        distributions = await gd.generate()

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
