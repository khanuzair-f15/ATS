"""Catalog-level index parity: ORM metadata vs migration-built database.

JI-PROMPT-2026-12-07-02 R1 (defect ON-2026-12-07-03). The offline parity
test (``tests/test_schema_parity.py``) compares ORM definitions against
migration DDL text; this DB test compares them against the live catalog
(``pg_index``/``pg_indexes``) of a migration-built disposable database and
additionally asserts that an autogenerate comparison scoped to
``job``/``job_occurrence`` indexes is empty. Catalog comparison catches
rendering-level drift that text comparison normalizes away, and catches
predicate drift that autogenerate alone misses (autogenerate did not flag
the weakened ``job_open_liveness`` predicate measured 2026-12-07).

Placement: ``tests/db/`` so the check runs under the existing
``@pytest.mark.db`` safety guards (``_assert_safe_test_dsn``) and the S1
DB test path, instead of a standalone script that would bypass both.

Requires the target database to be migration-built at the lineage head
(``alembic upgrade <head-revision>``); the test fails with the observed
revision otherwise. Constraint-backed indexes (primary keys, unique
constraints) are excluded here: they are constraint parity, covered by
the offline schema-parity tests.
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from tests.test_schema_parity import (
    INDEX_PARITY_TABLES,
    IndexDefinition,
    IndexKey,
    _lineage_chain,
    _normalize_predicate,
    _normalize_sql,
    _orm_index_definitions,
)

pytestmark = pytest.mark.db

_CATALOG_INDEXES_SQL = """
SELECT i.relname AS index_name,
       t.relname AS table_name,
       ix.indisunique AS is_unique,
       am.amname AS method,
       pg_get_expr(ix.indpred, ix.indrelid) AS predicate
FROM pg_index ix
JOIN pg_class i ON i.oid = ix.indexrelid
JOIN pg_class t ON t.oid = ix.indrelid
JOIN pg_am am ON am.oid = i.relam
JOIN pg_namespace n ON n.oid = t.relnamespace
WHERE n.nspname = 'public'
  AND t.relname = ANY(:tables)
  AND NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid = ix.indexrelid)
ORDER BY t.relname, i.relname
"""

_CATALOG_KEYS_SQL = """
SELECT i.relname AS index_name,
       t.relname AS table_name,
       k.ord AS position,
       pg_get_indexdef(ix.indexrelid, k.ord::int, true) AS key_expr,
       opc.opcname AS opclass,
       opc.opcdefault AS opclass_is_default,
       (ix.indoption[k.ord - 1] & 1) = 1 AS is_desc,
       (ix.indoption[k.ord - 1] & 2) = 2 AS nulls_first
FROM pg_index ix
JOIN pg_class i ON i.oid = ix.indexrelid
JOIN pg_class t ON t.oid = ix.indrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
CROSS JOIN LATERAL generate_series(1, ix.indnatts) AS k(ord)
JOIN pg_opclass opc ON opc.oid = ix.indclass[k.ord - 1]
WHERE n.nspname = 'public'
  AND t.relname = ANY(:tables)
  AND NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid = ix.indexrelid)
ORDER BY t.relname, i.relname, k.ord
"""


def _expected_head_revision() -> str:
    head_path = _lineage_chain()[-1]
    match = re.search(
        r'^revision[^=]*=\s*"([^"]+)"',
        head_path.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert match, f"no revision literal in {head_path.name}"
    return match.group(1)


async def _catalog_index_definitions(
    engine: AsyncEngine,
) -> dict[str, dict[str, IndexDefinition]]:
    tables = list(INDEX_PARITY_TABLES)
    async with engine.connect() as conn:
        index_rows = (
            await conn.execute(text(_CATALOG_INDEXES_SQL), {"tables": tables})
        ).all()
        key_rows = (
            await conn.execute(text(_CATALOG_KEYS_SQL), {"tables": tables})
        ).all()

    keys_by_index: dict[tuple[str, str], list[IndexKey]] = {}
    for row in key_rows:
        # PostgreSQL default NULLS ordering: NULLS FIRST for DESC, LAST
        # for ASC. Anything else means explicit NULLS ordering entered
        # the lineage and the ORM comparison must model it explicitly.
        assert row.nulls_first == row.is_desc, (
            f"{row.table_name}.{row.index_name} key {row.position}: "
            f"non-default NULLS ordering (desc={row.is_desc}, "
            f"nulls_first={row.nulls_first}); extend the parity model"
        )
        keys_by_index.setdefault((row.table_name, row.index_name), []).append(
            IndexKey(
                expression=_normalize_sql(row.key_expr),
                direction="desc" if row.is_desc else "asc",
                opclass=None if row.opclass_is_default else row.opclass,
            )
        )

    definitions: dict[str, dict[str, IndexDefinition]] = {
        table: {} for table in INDEX_PARITY_TABLES
    }
    for row in index_rows:
        definitions[row.table_name][row.index_name] = IndexDefinition(
            name=row.index_name,
            table=row.table_name,
            unique=bool(row.is_unique),
            method=row.method,
            keys=tuple(keys_by_index.get((row.table_name, row.index_name), [])),
            predicate=(
                _normalize_predicate(row.predicate) if row.predicate else None
            ),
        )
    return definitions


def _catalog_mismatches(
    catalog: dict[str, dict[str, IndexDefinition]],
    orm: dict[str, dict[str, IndexDefinition]],
) -> list[str]:
    mismatches: list[str] = []
    for table in INDEX_PARITY_TABLES:
        catalog_defs = catalog.get(table, {})
        orm_defs = orm.get(table, {})
        for name in sorted(set(catalog_defs) | set(orm_defs)):
            if name not in orm_defs:
                mismatches.append(f"{table}.{name}: in catalog, missing from ORM")
                continue
            if name not in catalog_defs:
                mismatches.append(f"{table}.{name}: in ORM, absent from catalog")
                continue
            expected, actual = catalog_defs[name], orm_defs[name]
            if expected.unique != actual.unique:
                mismatches.append(
                    f"{table}.{name}: unique catalog={expected.unique} orm={actual.unique}"
                )
            if expected.method != actual.method:
                mismatches.append(
                    f"{table}.{name}: method catalog={expected.method} orm={actual.method}"
                )
            if expected.keys != actual.keys:
                mismatches.append(
                    f"{table}.{name}: keys catalog={expected.keys} orm={actual.keys}"
                )
            if expected.predicate != actual.predicate:
                mismatches.append(
                    f"{table}.{name}: predicate catalog={expected.predicate!r} "
                    f"orm={actual.predicate!r}"
                )
    return mismatches


async def test_database_at_lineage_head(db_engine: AsyncEngine) -> None:
    """The parity database must be migration-built at the lineage head."""
    async with db_engine.connect() as conn:
        revisions = [
            row[0]
            for row in (
                await conn.execute(text("SELECT version_num FROM alembic_version"))
            ).all()
        ]
    expected = _expected_head_revision()
    assert revisions == [expected], (
        f"database revisions {revisions} != lineage head [{expected}]; "
        f"build the disposable database with `alembic upgrade {expected}`"
    )


async def test_catalog_index_definitions_match_orm(db_engine: AsyncEngine) -> None:
    """pg_index definitions for job/job_occurrence must equal ORM metadata."""
    catalog = await _catalog_index_definitions(db_engine)
    orm = _orm_index_definitions()
    mismatches = _catalog_mismatches(catalog, orm)
    assert not mismatches, "catalog index drift:\n" + "\n".join(mismatches)


async def test_autogenerate_index_diff_empty(db_engine: AsyncEngine) -> None:
    """Autogenerate scoped to job/job_occurrence indexes must be empty.

    Uses the same compare options as ``migrations/env.py``. Diffs outside
    the index scope (tables without ORM models, unrelated columns or
    constraints) are pre-existing and reported in the failure message
    context only; this test asserts the index scope exclusively.
    """
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from jobindex.db import Base

    def _flatten(diffs: list) -> list:
        flat: list = []
        for diff in diffs:
            if isinstance(diff, list):
                flat.extend(_flatten(diff))
            else:
                flat.append(diff)
        return flat

    def _compare(sync_conn) -> list:  # type: ignore[no-untyped-def]
        context = MigrationContext.configure(
            sync_conn,
            opts={"compare_type": True, "compare_server_default": True},
        )
        return _flatten(compare_metadata(context, Base.metadata))

    async with db_engine.connect() as conn:
        diffs = await conn.run_sync(_compare)

    index_ops = []
    other_ops = []
    for diff in diffs:
        op_name = diff[0]
        target = diff[1] if len(diff) > 1 else None
        table_name = getattr(getattr(target, "table", None), "name", None)
        if "index" in op_name and table_name in INDEX_PARITY_TABLES:
            index_ops.append(diff)
        else:
            other_ops.append(diff)

    assert not index_ops, (
        "autogenerate proposes job/job_occurrence index changes:\n"
        + "\n".join(repr(op)[:300] for op in index_ops)
        + f"\n({len(other_ops)} out-of-scope diffs exist and are not asserted here)"
    )
