"""Catalog-level parity + constraint behaviour for migration 0025.

JI-PROMPT-2026-12-08-02 Phase 2 (Track E, W1). The offline parity test
(``tests/test_schema_parity.py``) compares ORM definitions against
migration DDL text; this DB test compares them against the live catalog
of a migration-built disposable database and exercises the schema's
behavioural obligations:

- column definitions (type, nullability, default, identity) for every
  0025 table and the three ``fetch_run`` counters;
- constraint name/type sets (PK/FK/unique/check) per table;
- RLS enabled with no policies and PUBLIC/Data-API revokes (0021/0022
  posture);
- migration seeds (budget singleton epoch 1, retention rows unclaimed);
- T-S5-01 kind-conditional constraint negatives with valid counterparts,
  dual-row identity coexistence, and kind-scoped expiry isolation
  (schema-level T-S5-04);
- S-1/S-3 schema negatives (singleton, reservation pairs, controller
  bounds, batch-log uniqueness);
- T-S5-05/T-S2-04 complete-set accounting: per-kind/state counts sum to
  the total and relation bytes decompose exactly into heap + indexes +
  toast (drift-tolerance behaviour belongs to S-1 Phase 3).

Requires the target database to be migration-built at the lineage head
(0025); ``test_index_parity_db.test_database_at_lineage_head`` guards
that. All tests use savepoint isolation (``db_session``), so no rows
persist between tests.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from tests.test_schema_parity import _normalize_sql

from jobindex.db import Base
from jobindex.db.enums import TenantStatus, TransportClass
from jobindex.db.models import Source

pytestmark = pytest.mark.db

STORAGE_TABLES = (
    "storage_budget_state",
    "storage_admission_reservation",
    "job_tombstone",
    "retention_state",
    "retention_batch_log",
)

_PLATFORM_KEY = "storage0025test"
_NOW = datetime(2026, 12, 8, tzinfo=UTC)
_HASH = b"\x11" * 32
_DESC_HASH = b"\x22" * 32


async def _make_source(session: AsyncSession) -> uuid.UUID:
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, "
            "transport, auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'Storage 0025 Test', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": _PLATFORM_KEY},
    )
    source_id = uuid.uuid4()
    session.add(
        Source(
            id=source_id,
            platform_key=_PLATFORM_KEY,
            tenant_key=f"tenant-{source_id.hex[:8]}",
            display_name="Storage 0025 Tenant",
            entry_url="https://storage0025.example.com/careers",
            transport_class=TransportClass.API_JSON,
            connector=_PLATFORM_KEY,
            tenant_status=TenantStatus.VALIDATED,
        )
    )
    await session.flush()
    return source_id


def _closed_evicted_row(source_id: uuid.UUID, external_id: str) -> dict:
    return {
        "origin_source_id": source_id,
        "origin_external_id": external_id,
        "kind": "closed_evicted",
        "state": "active",
        "content_hash": _HASH,
        "description_hash": _DESC_HASH,
        "cluster_id": uuid.uuid4(),
        "was_canonical": True,
        "closure_evidence_kind": "absent_from_full_listing",
        "closure_evidence_at": _NOW,
        "first_seen_at": _NOW - timedelta(days=90),
        "change_event_count": 3,
        "last_change_at": _NOW,
        "first_deferred_at": None,
        "last_seen_at": None,
        "last_seen_run_id": None,
        "seen_count": 0,
        "deferred_reason": None,
        "quota_snapshot": None,
        "admitted_job_id": None,
        "admitted_at": None,
        "expires_at": _NOW + timedelta(days=3 * 365),
        "shed_stage": 0,
        "shed_at": None,
        "created_at": _NOW,
        "updated_at": _NOW,
    }


def _quota_deferred_row(source_id: uuid.UUID, external_id: str) -> dict:
    return {
        "origin_source_id": source_id,
        "origin_external_id": external_id,
        "kind": "quota_deferred",
        "state": "active",
        "content_hash": _HASH,
        "description_hash": _DESC_HASH,
        "cluster_id": None,
        "was_canonical": None,
        "closure_evidence_kind": None,
        "closure_evidence_at": None,
        "first_seen_at": None,
        "change_event_count": None,
        "last_change_at": None,
        "first_deferred_at": _NOW,
        "last_seen_at": _NOW,
        "last_seen_run_id": None,
        "seen_count": 1,
        "deferred_reason": "source_quota",
        "quota_snapshot": '{"quota_bytes": 1048576, "retained_bytes": 1048576}',
        "admitted_job_id": None,
        "admitted_at": None,
        "expires_at": _NOW + timedelta(days=30),
        "shed_stage": 0,
        "shed_at": None,
        "created_at": _NOW,
        "updated_at": _NOW,
    }


_TOMBSTONE_INSERT = text(
    """
    INSERT INTO job_tombstone (
        origin_source_id, origin_external_id, kind, state, content_hash,
        description_hash, cluster_id, was_canonical, closure_evidence_kind,
        closure_evidence_at, first_seen_at, change_event_count,
        last_change_at, first_deferred_at, last_seen_at, last_seen_run_id,
        seen_count, deferred_reason, quota_snapshot, admitted_job_id,
        admitted_at, expires_at, shed_stage, shed_at, created_at, updated_at
    ) VALUES (
        :origin_source_id, :origin_external_id, :kind, :state, :content_hash,
        :description_hash, :cluster_id, :was_canonical,
        CAST(:closure_evidence_kind AS closure_evidence),
        :closure_evidence_at, :first_seen_at, :change_event_count,
        :last_change_at, :first_deferred_at, :last_seen_at, :last_seen_run_id,
        :seen_count, :deferred_reason, CAST(:quota_snapshot AS jsonb),
        :admitted_job_id, :admitted_at, :expires_at, :shed_stage, :shed_at,
        :created_at, :updated_at
    )
    """
)


async def _expect_constraint(
    session: AsyncSession, statement, params: dict, constraint: str
) -> None:
    """The statement must fail with the named constraint (savepoint-scoped)."""
    with pytest.raises(IntegrityError) as excinfo:
        async with session.begin_nested():
            await session.execute(statement, params)
    orig = getattr(excinfo.value, "orig", None)
    actual = getattr(orig, "constraint_name", None)
    if actual is not None:
        assert actual == constraint, f"expected {constraint}, got {actual}"
    else:  # pragma: no cover - driver without constraint_name
        assert constraint in str(excinfo.value)


# -----------------------------------------------------------------------------
# Catalog parity: columns, constraints, indexes (indexes via test_index_parity_db)
# -----------------------------------------------------------------------------

_TYPE_SYNONYMS = {
    "float": "double precision",
    "double precision": "double precision",
    "timestamp with time zone": "timestamp with time zone",
}


def _orm_type_name(column) -> str:  # type: ignore[no-untyped-def]
    compiled = str(column.type.compile(dialect=postgresql.dialect())).lower()
    return _TYPE_SYNONYMS.get(compiled, compiled)


def _orm_default(column) -> str | None:  # type: ignore[no-untyped-def]
    if column.server_default is None or column.identity is not None:
        # Identity columns carry no pg_attrdef default; the identity kind
        # itself is compared separately.
        return None
    return _normalize_sql(str(column.server_default.arg))


_CATALOG_COLUMNS_SQL = """
SELECT a.attname AS name,
       format_type(a.atttypid, a.atttypmod) AS type_name,
       a.attnotnull AS not_null,
       pg_get_expr(d.adbin, d.adrelid) AS default_expr,
       a.attidentity AS identity_kind
FROM pg_attribute a
LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE a.attrelid = CAST(:table AS regclass)
  AND a.attnum > 0 AND NOT a.attisdropped
"""


async def _catalog_columns(engine: AsyncEngine, table: str) -> dict[str, dict]:
    async with engine.connect() as conn:
        rows = (await conn.execute(text(_CATALOG_COLUMNS_SQL), {"table": f"public.{table}"})).all()

    def _identity(value) -> str:  # type: ignore[no-untyped-def]
        if isinstance(value, bytes):  # asyncpg returns char(1) as bytes
            value = value.decode(errors="ignore")
        return (value or "").strip("\x00")

    return {
        row.name: {
            "type": row.type_name.lower(),
            "not_null": bool(row.not_null),
            "default": (_normalize_sql(row.default_expr) if row.default_expr else None),
            "identity": _identity(row.identity_kind),
        }
        for row in rows
    }


def _column_mismatches(table: str, catalog: dict[str, dict]) -> list[str]:
    orm_table = Base.metadata.tables[table]
    mismatches: list[str] = []
    orm_names = {col.name for col in orm_table.columns}
    if set(catalog) != orm_names:
        mismatches.append(
            f"{table}: columns catalog-only={sorted(set(catalog) - orm_names)} "
            f"orm-only={sorted(orm_names - set(catalog))}"
        )
    for column in orm_table.columns:
        if column.name not in catalog:
            continue
        actual = catalog[column.name]
        expected_type = _orm_type_name(column)
        if actual["type"] != expected_type:
            mismatches.append(
                f"{table}.{column.name}: type catalog={actual['type']} orm={expected_type}"
            )
        expected_not_null = not column.nullable
        if actual["not_null"] != expected_not_null:
            mismatches.append(
                f"{table}.{column.name}: not_null catalog={actual['not_null']} "
                f"orm={expected_not_null}"
            )
        expected_default = _orm_default(column)
        if actual["default"] != expected_default:
            mismatches.append(
                f"{table}.{column.name}: default catalog={actual['default']!r} "
                f"orm={expected_default!r}"
            )
        expected_identity = "a" if column.identity is not None and column.identity.always else ""
        if actual["identity"] != expected_identity:
            mismatches.append(
                f"{table}.{column.name}: identity catalog={actual['identity']!r} "
                f"orm={expected_identity!r}"
            )
    return mismatches


async def test_storage_column_parity(db_engine: AsyncEngine) -> None:
    """Every 0025 column matches the ORM definition in the live catalog."""
    mismatches: list[str] = []
    for table in STORAGE_TABLES:
        mismatches.extend(_column_mismatches(table, await _catalog_columns(db_engine, table)))
    assert not mismatches, "column drift:\n" + "\n".join(mismatches)


async def test_fetch_run_counter_column_parity(db_engine: AsyncEngine) -> None:
    """The three S-4 fetch_run counters match their ORM definitions."""
    catalog = await _catalog_columns(db_engine, "fetch_run")
    orm_table = Base.metadata.tables["fetch_run"]
    mismatches: list[str] = []
    for name in ("admission_deferred", "deferred_admitted", "deferred_expired"):
        assert name in catalog, f"fetch_run.{name} missing from catalog"
        column = orm_table.columns[name]
        actual = catalog[name]
        if actual["type"] != _orm_type_name(column):
            mismatches.append(f"fetch_run.{name}: type {actual['type']}")
        if actual["not_null"] != (not column.nullable):
            mismatches.append(f"fetch_run.{name}: not_null {actual['not_null']}")
        if actual["default"] != _orm_default(column):
            mismatches.append(f"fetch_run.{name}: default {actual['default']!r}")
    assert not mismatches, "fetch_run counter drift:\n" + "\n".join(mismatches)


_CONSTRAINT_TYPE_BY_ORM = {"p": "p", "f": "f", "u": "u", "c": "c"}


def _orm_constraint_set(table: str) -> set[tuple[str, str]]:
    orm_table = Base.metadata.tables[table]
    result: set[tuple[str, str]] = set()
    if orm_table.primary_key.name:
        result.add((orm_table.primary_key.name.lower(), "p"))
    for fk in orm_table.foreign_key_constraints:
        if fk.name:
            result.add((fk.name.lower(), "f"))
    from sqlalchemy import CheckConstraint, UniqueConstraint

    for constraint in orm_table.constraints:
        if not constraint.name:
            continue
        if isinstance(constraint, UniqueConstraint):
            result.add((constraint.name.lower(), "u"))
        elif isinstance(constraint, CheckConstraint):
            result.add((constraint.name.lower(), "c"))
    return result


async def test_storage_constraint_parity(db_engine: AsyncEngine) -> None:
    """PK/FK/unique/check name+type sets match the ORM for every 0025 table."""
    async with db_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT c.relname AS table_name, con.conname, con.contype "
                    "FROM pg_constraint con "
                    "JOIN pg_class c ON c.oid = con.conrelid "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relname = ANY(:tables) "
                    "AND con.contype IN ('p', 'f', 'u', 'c')"
                ),
                {"tables": list(STORAGE_TABLES)},
            )
        ).all()
    catalog: dict[str, set[tuple[str, str]]] = {t: set() for t in STORAGE_TABLES}
    for row in rows:
        contype = row.contype
        if isinstance(contype, bytes):  # asyncpg returns char(1) as bytes
            contype = contype.decode()
        catalog[row.table_name].add((row.conname.lower(), contype))
    mismatches: list[str] = []
    for table in STORAGE_TABLES:
        orm_set = _orm_constraint_set(table)
        if catalog[table] != orm_set:
            mismatches.append(
                f"{table}: catalog-only={sorted(catalog[table] - orm_set)} "
                f"orm-only={sorted(orm_set - catalog[table])}"
            )
    assert not mismatches, "constraint drift:\n" + "\n".join(mismatches)


async def test_fetch_run_counter_constraints(db_engine: AsyncEngine) -> None:
    """The 0025+0026 fetch_run counter checks exist in the catalog as checks."""
    async with db_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT conname, contype FROM pg_constraint "
                    "WHERE conrelid = 'public.fetch_run'::regclass "
                    "AND conname LIKE 'ck_fetch_run_%_nonnegative'"
                )
            )
        ).all()
    found = {
        (
            row.conname,
            row.contype.decode() if isinstance(row.contype, bytes) else row.contype,
        )
        for row in rows
    }
    expected = {
        ("ck_fetch_run_admission_deferred_nonnegative", "c"),
        ("ck_fetch_run_deferred_admitted_nonnegative", "c"),
        ("ck_fetch_run_deferred_expired_nonnegative", "c"),
        ("ck_fetch_run_deferred_overflow_nonnegative", "c"),
    }
    assert found == expected, f"fetch_run counter checks: {sorted(found)}"


async def test_storage_rls_and_revokes(db_engine: AsyncEngine) -> None:
    """RLS on, zero policies, no PUBLIC/Data-API privileges (0021/0022)."""
    async with db_engine.connect() as conn:
        rls_rows = (
            await conn.execute(
                text(
                    "SELECT relname, relrowsecurity FROM pg_class "
                    "WHERE relnamespace = 'public'::regnamespace "
                    "AND relname = ANY(:tables)"
                ),
                {"tables": list(STORAGE_TABLES)},
            )
        ).all()
        assert {row.relname for row in rls_rows} == set(STORAGE_TABLES)
        for row in rls_rows:
            assert row.relrowsecurity, f"{row.relname}: RLS not enabled"

        # 0047 (INT-06b RLS decision): storage tables carry deny-by-grant
        # worker policies as a second wall; no policy may name PUBLIC or
        # a Data API role. (Supersedes the 0025-era zero-policy pin.)
        policy_rows = (
            await conn.execute(
                text(
                    "SELECT tablename, policyname, roles FROM pg_policies "
                    "WHERE schemaname = 'public' AND tablename = ANY(:tables)"
                ),
                {"tables": list(STORAGE_TABLES)},
            )
        ).all()
        for prow in policy_rows:
            roles = {str(r) for r in prow.roles}
            assert roles <= {"jobindex_worker"}, (
                f"{prow.tablename}/{prow.policyname}: unexpected roles {roles}"
            )

        public_grants = (
            await conn.execute(
                text(
                    "SELECT c.relname FROM pg_class c, "
                    "aclexplode(c.relacl) acl "
                    "WHERE c.relnamespace = 'public'::regnamespace "
                    "AND c.relname = ANY(:tables) AND acl.grantee = 0"
                ),
                {"tables": list(STORAGE_TABLES)},
            )
        ).all()
        assert not public_grants, (
            f"PUBLIC privileges remain on: {[r.relname for r in public_grants]}"
        )

        roles = (
            (
                await conn.execute(
                    text(
                        "SELECT rolname FROM pg_roles WHERE rolname IN "
                        "('anon', 'authenticated', 'search_reader')"
                    )
                )
            )
            .scalars()
            .all()
        )
        for role in roles:
            for table in STORAGE_TABLES:
                for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    allowed = (
                        await conn.execute(
                            text("SELECT has_table_privilege(:role, :table, :priv)"),
                            {
                                "role": role,
                                "table": f"public.{table}",
                                "priv": privilege,
                            },
                        )
                    ).scalar_one()
                    assert not allowed, f"{role} has {privilege} on {table}; 0025 revokes it"


async def test_budget_state_seed(db_session: AsyncSession) -> None:
    """Epoch-1 singleton seeded in-migration from pg_database_size."""
    rows = (
        await db_session.execute(
            text(
                "SELECT id, epoch, measured_db_bytes, measured_at, "
                "relation_bytes, reserved_bytes, drift_bytes, drift_at "
                "FROM storage_budget_state"
            )
        )
    ).all()
    assert len(rows) == 1, f"budget singleton rows: {len(rows)}"
    row = rows[0]
    assert row.id == 1
    assert row.epoch == 1
    assert row.measured_db_bytes > 0
    assert row.measured_at is not None
    assert row.reserved_bytes == 0
    assert row.drift_bytes == 0
    assert row.drift_at is None
    assert "job_tombstone" in row.relation_bytes
    assert "storage_admission_reservation" in row.relation_bytes
    assert row.relation_bytes["job_tombstone"] > 0


async def test_retention_state_seed(db_session: AsyncSession) -> None:
    """One unclaimed row per task kind, controller defaults, no horizons."""
    rows = (
        await db_session.execute(
            text(
                "SELECT task_kind, run_id, claim_token, batch_size, pause_ms, "
                "consecutive_clean, batch_seq, horizon_approved_days, "
                "horizon_unapproved_days FROM retention_state ORDER BY task_kind"
            )
        )
    ).all()
    assert [row.task_kind for row in rows] == [
        "p1_evict",
        "p2_prune",
        "tombstone_shed",
    ]
    for row in rows:
        assert row.run_id is None and row.claim_token is None
        assert row.batch_size == 50
        assert row.pause_ms == 250
        assert row.consecutive_clean == 0
        assert row.batch_seq == 0
        assert row.horizon_approved_days is None
        assert row.horizon_unapproved_days is None


# -----------------------------------------------------------------------------
# T-S5-01 kind-conditional negatives + valid counterparts
# -----------------------------------------------------------------------------


async def test_tombstone_valid_rows_and_dual_row_identity(
    db_session: AsyncSession,
) -> None:
    """Valid closed_evicted + quota_deferred rows coexist for one identity."""
    source_id = await _make_source(db_session)
    await db_session.execute(_TOMBSTONE_INSERT, _closed_evicted_row(source_id, "ext-dual"))
    await db_session.execute(_TOMBSTONE_INSERT, _quota_deferred_row(source_id, "ext-dual"))
    # Valid shed stages on a second closed_evicted identity.
    stage1 = _closed_evicted_row(source_id, "ext-shed1")
    stage1.update(description_hash=None, shed_stage=1, shed_at=_NOW)
    await db_session.execute(_TOMBSTONE_INSERT, stage1)
    stage2 = _closed_evicted_row(source_id, "ext-shed2")
    stage2.update(description_hash=None, cluster_id=None, shed_stage=2, shed_at=_NOW)
    await db_session.execute(_TOMBSTONE_INSERT, stage2)
    # Valid admitted transition shape (job id + timestamp together).
    admitted = _quota_deferred_row(source_id, "ext-admitted")
    admitted.update(state="admitted", admitted_job_id=uuid.uuid4(), admitted_at=_NOW)
    await db_session.execute(_TOMBSTONE_INSERT, admitted)

    rows = (
        await db_session.execute(
            text(
                "SELECT kind, state, count(*) AS n FROM job_tombstone "
                "WHERE origin_source_id = :sid GROUP BY kind, state "
                "ORDER BY kind, state"
            ),
            {"sid": source_id},
        )
    ).all()
    assert [(r.kind, r.state, r.n) for r in rows] == [
        ("closed_evicted", "active", 3),
        ("quota_deferred", "active", 1),
        ("quota_deferred", "admitted", 1),
    ]


async def test_tombstone_kind_conditional_negatives(
    db_session: AsyncSession,
) -> None:
    """T-S5-01: every conflation insert is rejected by its named constraint."""
    source_id = await _make_source(db_session)

    cases: list[tuple[dict, str]] = []

    row = _closed_evicted_row(source_id, "neg-1")
    row["closure_evidence_kind"] = None
    cases.append((row, "ck_job_tombstone_closed_evicted_fields"))

    row = _closed_evicted_row(source_id, "neg-2")
    row["closure_evidence_at"] = None
    cases.append((row, "ck_job_tombstone_closed_evicted_fields"))

    row = _closed_evicted_row(source_id, "neg-3")
    row["was_canonical"] = None
    cases.append((row, "ck_job_tombstone_closed_evicted_fields"))

    row = _closed_evicted_row(source_id, "neg-4")
    row["first_seen_at"] = None
    cases.append((row, "ck_job_tombstone_closed_evicted_fields"))

    row = _closed_evicted_row(source_id, "neg-5")
    row["deferred_reason"] = "source_quota"
    cases.append((row, "ck_job_tombstone_closed_evicted_fields"))

    row = _closed_evicted_row(source_id, "neg-6")
    row["quota_snapshot"] = "{}"
    cases.append((row, "ck_job_tombstone_closed_evicted_fields"))

    row = _quota_deferred_row(source_id, "neg-7")
    row["closure_evidence_kind"] = "manual"
    row["closure_evidence_at"] = _NOW
    cases.append((row, "ck_job_tombstone_quota_deferred_fields"))

    row = _quota_deferred_row(source_id, "neg-8")
    row["was_canonical"] = False
    cases.append((row, "ck_job_tombstone_quota_deferred_fields"))

    row = _quota_deferred_row(source_id, "neg-9")
    row["deferred_reason"] = None
    cases.append((row, "ck_job_tombstone_quota_deferred_fields"))

    row = _quota_deferred_row(source_id, "neg-10")
    row["quota_snapshot"] = None
    cases.append((row, "ck_job_tombstone_quota_deferred_fields"))

    row = _quota_deferred_row(source_id, "neg-11")
    row.update(description_hash=None, shed_stage=1, shed_at=_NOW)
    cases.append((row, "ck_job_tombstone_quota_deferred_fields"))

    row = _quota_deferred_row(source_id, "neg-12")
    row.update(state="admitted", admitted_job_id=uuid.uuid4())  # no admitted_at
    cases.append((row, "ck_job_tombstone_admitted_pair"))

    row = _quota_deferred_row(source_id, "neg-13")
    row.update(state="admitted", admitted_at=_NOW)  # no admitted_job_id
    cases.append((row, "ck_job_tombstone_admitted_requires_job"))

    row = _closed_evicted_row(source_id, "neg-14")
    row.update(shed_stage=1, shed_at=_NOW)  # description_hash still present
    cases.append((row, "ck_job_tombstone_shed_stage1_drops_description"))

    row = _closed_evicted_row(source_id, "neg-15")
    row.update(description_hash=None, shed_stage=2, shed_at=_NOW)  # cluster kept
    cases.append((row, "ck_job_tombstone_shed_stage2_drops_cluster"))

    row = _closed_evicted_row(source_id, "neg-16")
    row["kind"] = "archived"
    cases.append((row, "ck_job_tombstone_kind_known"))

    row = _closed_evicted_row(source_id, "neg-17")
    row["expires_at"] = row["created_at"]
    cases.append((row, "ck_job_tombstone_expires_after_created"))

    row = _quota_deferred_row(source_id, "neg-18")
    row["deferred_reason"] = "operator_pause"
    cases.append((row, "ck_job_tombstone_deferred_reason_known"))

    for params, constraint in cases:
        await _expect_constraint(db_session, _TOMBSTONE_INSERT, params, constraint)


async def test_tombstone_kind_scoped_expiry_isolation(
    db_session: AsyncSession,
) -> None:
    """T-S5-04 (schema level): expiring the deferred row leaves the
    closed_evicted row for the same identity byte-identical."""
    source_id = await _make_source(db_session)
    await db_session.execute(_TOMBSTONE_INSERT, _closed_evicted_row(source_id, "ext-scope"))
    await db_session.execute(_TOMBSTONE_INSERT, _quota_deferred_row(source_id, "ext-scope"))

    async def _closed_row() -> tuple:
        row = (
            await db_session.execute(
                text(
                    "SELECT origin_source_id, origin_external_id, kind, state, "
                    "content_hash, description_hash, cluster_id, was_canonical, "
                    "closure_evidence_kind::text, closure_evidence_at, "
                    "first_seen_at, change_event_count, last_change_at, "
                    "first_deferred_at, last_seen_at, last_seen_run_id, "
                    "seen_count, deferred_reason, quota_snapshot, "
                    "admitted_job_id, admitted_at, expires_at, shed_stage, "
                    "shed_at, created_at, updated_at FROM job_tombstone "
                    "WHERE origin_source_id = :sid "
                    "AND origin_external_id = 'ext-scope' "
                    "AND kind = 'closed_evicted'"
                ),
                {"sid": source_id},
            )
        ).one()
        return tuple(row)

    before = await _closed_row()
    updated = (
        await db_session.execute(
            text(
                "UPDATE job_tombstone SET state = 'expired' "
                "WHERE origin_source_id = :sid "
                "AND origin_external_id = 'ext-scope' "
                "AND kind = 'quota_deferred' AND state = 'active' "
                "RETURNING origin_external_id"
            ),
            {"sid": source_id},
        )
    ).all()
    assert len(updated) == 1
    assert await _closed_row() == before


# -----------------------------------------------------------------------------
# S-1 / S-3 schema negatives
# -----------------------------------------------------------------------------

_RESERVATION_INSERT = text(
    """
    INSERT INTO storage_admission_reservation (
        source_id, fetch_run_id, worker_id, claim_token, state, epoch,
        est_new_jobs, est_new_occurrences, est_deferred, est_bytes,
        actual_new_jobs, actual_new_occurrences, actual_bytes,
        created_at, expires_at, committed_at, delta_applied_at, released_at
    ) VALUES (
        :source_id, NULL, 'w1', 'tok', :state, 1,
        10, 10, 0, 36240,
        :actual_new_jobs, :actual_new_occurrences, :actual_bytes,
        :created_at, :expires_at, :committed_at, :delta_applied_at,
        :released_at
    ) RETURNING id
    """
)


def _reservation_params(source_id: uuid.UUID, **overrides) -> dict:
    params = {
        "source_id": source_id,
        "state": "active",
        "actual_new_jobs": None,
        "actual_new_occurrences": None,
        "actual_bytes": None,
        "created_at": _NOW,
        "expires_at": _NOW + timedelta(seconds=180),
        "committed_at": None,
        "delta_applied_at": None,
        "released_at": None,
    }
    params.update(overrides)
    return params


async def test_reservation_schema_negatives(db_session: AsyncSession) -> None:
    source_id = await _make_source(db_session)

    # Valid active + committed shapes.
    await db_session.execute(_RESERVATION_INSERT, _reservation_params(source_id))
    await db_session.execute(
        _RESERVATION_INSERT,
        _reservation_params(
            source_id,
            state="committed",
            actual_new_jobs=9,
            actual_new_occurrences=10,
            actual_bytes=34000,
            committed_at=_NOW,
            delta_applied_at=_NOW,
        ),
    )
    # Reconciled keeps committed_at (reconciliation re-labels committed).
    await db_session.execute(
        _RESERVATION_INSERT,
        _reservation_params(
            source_id,
            state="reconciled",
            actual_new_jobs=9,
            actual_new_occurrences=10,
            actual_bytes=34000,
            committed_at=_NOW,
        ),
    )

    cases = [
        (
            _reservation_params(source_id, state="committed", committed_at=_NOW),  # no actual_bytes
            "ck_storage_admission_reservation_committed_requires_actual",
        ),
        (
            _reservation_params(source_id, committed_at=_NOW),  # active + committed_at
            "ck_storage_admission_reservation_committed_pair",
        ),
        (
            _reservation_params(source_id, state="released"),  # no released_at
            "ck_storage_admission_reservation_released_pair",
        ),
        (
            _reservation_params(source_id, delta_applied_at=_NOW),  # delta pre-commit
            "ck_storage_admission_reservation_delta_requires_committed",
        ),
        (
            _reservation_params(source_id, expires_at=_NOW - timedelta(seconds=1)),
            "ck_storage_admission_reservation_expiry_after_creation",
        ),
        (
            _reservation_params(source_id, state="pending"),
            "ck_storage_admission_reservation_state_known",
        ),
    ]
    for params, constraint in cases:
        await _expect_constraint(db_session, _RESERVATION_INSERT, params, constraint)


async def test_budget_singleton_negative(db_session: AsyncSession) -> None:
    await _expect_constraint(
        db_session,
        text(
            "INSERT INTO storage_budget_state "
            "(id, measured_db_bytes, measured_at) VALUES (2, 0, now())"
        ),
        {},
        "ck_storage_budget_state_singleton",
    )


async def test_retention_state_negatives(db_session: AsyncSession) -> None:
    cases = [
        (
            "UPDATE retention_state SET batch_size = 10 WHERE task_kind = 'p1_evict'",
            "ck_retention_state_batch_size_bounds",
        ),
        (
            "UPDATE retention_state SET batch_size = 1001 WHERE task_kind = 'p1_evict'",
            "ck_retention_state_batch_size_bounds",
        ),
        (
            "UPDATE retention_state SET pause_ms = 50 WHERE task_kind = 'p1_evict'",
            "ck_retention_state_pause_bounds",
        ),
        (
            "UPDATE retention_state SET run_id = gen_random_uuid() WHERE task_kind = 'p1_evict'",
            "ck_retention_state_claim_pair",
        ),
        (
            "INSERT INTO retention_state (task_kind) VALUES ('vacuum_full')",
            "ck_retention_state_task_kind_known",
        ),
    ]
    for sql, constraint in cases:
        await _expect_constraint(db_session, text(sql), {}, constraint)


async def test_batch_log_negatives(db_session: AsyncSession) -> None:
    run_id = uuid.uuid4()
    insert = text(
        "INSERT INTO retention_batch_log "
        "(task_kind, run_id, batch_seq, batch_size_before, batch_size_after, "
        "duration_ms) VALUES ('p2_prune', :run_id, :seq, 50, 50, :duration)"
    )
    await db_session.execute(insert, {"run_id": run_id, "seq": 1, "duration": 10})
    await _expect_constraint(
        db_session,
        insert,
        {"run_id": run_id, "seq": 1, "duration": 10},
        "uq_retention_batch_log_run_id",
    )
    await _expect_constraint(
        db_session,
        insert,
        {"run_id": run_id, "seq": 2, "duration": -1},
        "ck_retention_batch_log_duration_nonnegative",
    )


async def test_fetch_run_counter_defaults_and_negatives(
    db_session: AsyncSession,
) -> None:
    source_id = await _make_source(db_session)
    row = (
        await db_session.execute(
            text(
                "INSERT INTO fetch_run (source_id) VALUES (:sid) "
                "RETURNING admission_deferred, deferred_admitted, deferred_expired"
            ),
            {"sid": source_id},
        )
    ).one()
    assert (row.admission_deferred, row.deferred_admitted, row.deferred_expired) == (
        0,
        0,
        0,
    )
    await _expect_constraint(
        db_session,
        text("INSERT INTO fetch_run (source_id, admission_deferred) VALUES (:sid, -1)"),
        {"sid": source_id},
        "ck_fetch_run_admission_deferred_nonnegative",
    )


# -----------------------------------------------------------------------------
# T-S5-05 / T-S2-04 complete-set accounting
# -----------------------------------------------------------------------------


async def test_tombstone_complete_set_accounting(
    db_session: AsyncSession,
) -> None:
    """Per-kind/state counts sum to the total; shed consistency sweeps
    clean; relation bytes decompose exactly (heap + indexes + toast)."""
    source_id = await _make_source(db_session)
    for index in range(3):
        await db_session.execute(
            _TOMBSTONE_INSERT, _closed_evicted_row(source_id, f"acct-c-{index}")
        )
    for index in range(2):
        await db_session.execute(
            _TOMBSTONE_INSERT, _quota_deferred_row(source_id, f"acct-d-{index}")
        )
    admitted = _quota_deferred_row(source_id, "acct-d-admitted")
    admitted.update(state="admitted", admitted_job_id=uuid.uuid4(), admitted_at=_NOW)
    await db_session.execute(_TOMBSTONE_INSERT, admitted)

    counts = (
        await db_session.execute(
            text(
                "SELECT kind, state, count(*) AS n FROM job_tombstone "
                "WHERE origin_source_id = :sid GROUP BY kind, state"
            ),
            {"sid": source_id},
        )
    ).all()
    total = (
        await db_session.execute(
            text("SELECT count(*) FROM job_tombstone WHERE origin_source_id = :sid"),
            {"sid": source_id},
        )
    ).scalar_one()
    assert sum(row.n for row in counts) == total == 6
    by_kind = {}
    for row in counts:
        by_kind[row.kind] = by_kind.get(row.kind, 0) + row.n
    assert by_kind == {"closed_evicted": 3, "quota_deferred": 3}

    # Shed/field consistency over the complete set (not a sample).
    violations = (
        await db_session.execute(
            text(
                "SELECT count(*) FROM job_tombstone WHERE "
                "(shed_stage = 1 AND description_hash IS NOT NULL) OR "
                "(shed_stage = 2 AND cluster_id IS NOT NULL) OR "
                "(kind = 'quota_deferred' AND shed_stage <> 0) OR "
                "(state = 'admitted') <> (admitted_at IS NOT NULL)"
            )
        )
    ).scalar_one()
    assert violations == 0

    # Relation byte decomposition is exact: total = heap forks (main +
    # fsm + vm + init) + indexes + toast. Fork pages appear once the
    # table has churned (W3 eviction/rejoin tests run before this file),
    # so main-fork-only heap understates the total.
    sizes = (
        await db_session.execute(
            text(
                "SELECT pg_total_relation_size('public.job_tombstone') AS total, "
                "pg_relation_size('public.job_tombstone', 'main') "
                "+ pg_relation_size('public.job_tombstone', 'fsm') "
                "+ pg_relation_size('public.job_tombstone', 'vm') "
                "+ pg_relation_size('public.job_tombstone', 'init') AS heap, "
                "pg_indexes_size('public.job_tombstone') AS indexes, "
                "COALESCE((SELECT pg_total_relation_size(reltoastrelid) "
                "FROM pg_class "
                "WHERE oid = 'public.job_tombstone'::regclass "
                "AND reltoastrelid <> 0), 0) AS toast"
            )
        )
    ).one()
    assert sizes.total > 0
    assert sizes.total == sizes.heap + sizes.indexes + sizes.toast
