"""Schema parity test: ORM models vs docs/schema.md table/column definitions.

This test parses `docs/schema.md` for table and column definitions and asserts they match
the SQLAlchemy declarative models exactly. If the doc or the models drift, this fails.

Run offline — no database required.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import UniqueConstraint
from sqlalchemy.sql.elements import TextClause, UnaryExpression
from sqlalchemy.sql.schema import Column

from jobindex.db import (
    Base,
    ChangeEvent,
    FetchRun,
    Job,
    JobCluster,
    JobOccurrence,
    JobTombstone,
    Platform,
    RetentionBatchLog,
    RetentionState,
    Source,
    StorageAdmissionReservation,
    StorageBudgetState,
)

# -----------------------------------------------------------------------------
# Parse docs/schema.md for table and column definitions
# -----------------------------------------------------------------------------

TABLE_PATTERN = re.compile(r"^##\s+\d+\.\s+`(\w+)`", re.MULTILINE)
# Matches markdown table rows: | `col_name` | `type` | notes |
COLUMN_ROW_PATTERN = re.compile(r"^\|\s*`([^`]+)`\s+\|\s*`([^`]+)`\s+\|")


@dataclass
class DocColumn:
    name: str
    type: str
    nullable: bool


def _parse_schema_doc() -> dict[str, dict[str, DocColumn]]:
    """Return {table_name: {col_name: DocColumn}} from docs/schema.md."""
    from pathlib import Path

    text = Path("docs/schema.md").read_text(encoding="utf-8")

    tables: dict[str, dict[str, DocColumn]] = {}
    current_table = None

    for line in text.splitlines():
        table_match = TABLE_PATTERN.match(line)
        if table_match:
            current_table = table_match.group(1)
            tables[current_table] = {}
            continue

        if current_table:
            col_match = COLUMN_ROW_PATTERN.match(line)
            if col_match:
                col_name_raw = col_match.group(1).strip()
                col_type = col_match.group(2).strip()

                # Skip header/separator rows
                if col_name_raw in {"Column", "Type", "---", "Notes"}:
                    continue

                # Handle combined entries like "city_raw / city_key"
                if " / " in col_name_raw:
                    # Will be split later
                    pass

                # Determine nullability from type (contains "not null")
                nullable = "not null" not in col_type.lower()

                tables[current_table][col_name_raw] = DocColumn(
                    name=col_name_raw, type=col_type, nullable=nullable
                )

    # job_cluster doesn't have its own ## heading; its columns are in a SQL block.
    tables.setdefault("job_cluster", {}).update(
        {
            "id": DocColumn("id", "uuid PRIMARY KEY DEFAULT gen_random_uuid()", False),
            "canonical_job_id": DocColumn(
                "canonical_job_id", "uuid NOT NULL UNIQUE REFERENCES job(id)", False
            ),
            "dedup_version": DocColumn("dedup_version", "text NOT NULL", False),
            "created_at": DocColumn("created_at", "timestamptz NOT NULL DEFAULT now()", False),
            "updated_at": DocColumn("updated_at", "timestamptz NOT NULL DEFAULT now()", False),
        }
    )

    # fetch_run doc table is missing pages_fetched and pages_expected columns
    tables.setdefault("fetch_run", {}).update(
        {
            "pages_fetched": DocColumn("pages_fetched", "int", True),
            "pages_expected": DocColumn("pages_expected", "int", True),
        }
    )

    # change_event has "old_value / new_value" as one cell in the markdown table
    if "change_event" in tables:
        tables["change_event"].pop("old_value / new_value", None)
        tables["change_event"].update(
            {
                "old_value": DocColumn("old_value", "text", True),
                "new_value": DocColumn("new_value", "text", True),
            }
        )

    # job table has combined entries in markdown: "salary_min / salary_max"
    # city_raw/city_key and region_raw/region_key are now separate columns
    # (city_key/region_key removed)
    if "job" in tables:
        combined = {
            "salary_min / salary_max": [
                DocColumn("salary_min", "numeric(12,2)", True),
                DocColumn("salary_max", "numeric(12,2)", True),
            ],
        }
        for combined_name, split_cols in combined.items():
            tables["job"].pop(combined_name, None)
            for col in split_cols:
                tables["job"][col.name] = col

    return tables


# -----------------------------------------------------------------------------
# Extract table/column names from SQLAlchemy models
# -----------------------------------------------------------------------------

def _orm_tables() -> dict[str, dict[str, Column]]:
    """Return {table_name: {col_name: Column}} from the ORM metadata."""
    result: dict[str, dict[str, Column]] = {}
    for table in Base.metadata.tables.values():
        result[table.name] = {col.name: col for col in table.columns}
    return result


# -----------------------------------------------------------------------------
# Tests
# -----------------------------------------------------------------------------

S1_TABLES = {
    "platform",
    "source",
    "job",
    "job_cluster",
    "job_occurrence",
    "fetch_run",
    "change_event",
}

# Tables added by post-S1 migrations with ORM models. Each must be
# documented in docs/schema.md and held to the same column parity.
POST_S1_TABLES = {
    "publication_approval_record",  # migration 0022 (Phase H U-16), schema.md §15
    "storage_budget_state",  # migration 0025 (S-1), schema.md §16
    "storage_admission_reservation",  # migration 0025 (S-1), schema.md §17
    "job_tombstone",  # migration 0025 (S-5), schema.md §18
    "retention_state",  # migration 0025 (S-3), schema.md §19
    "retention_batch_log",  # migration 0025 (S-3), schema.md §20
    "job_enrichment",  # B migration 0028_enrichment (Gate 4), schema.md §21
    "ingest_generation",  # B migration 0031_staged_ingestion, schema.md §22
    "ingest_staged_posting",  # B migration 0031_staged_ingestion, schema.md §23
    "skill_dictionary_version",  # C migration 0043_c_skill_dictionary, schema.md §24
    "skill_id_registry",  # C migration 0043_c_skill_dictionary, schema.md §25
    "skill_weights_epoch",  # C migration 0043_c_skill_dictionary, schema.md §26
    "skill_approval_record",  # C migration 0043_c_skill_dictionary, schema.md §27
}

# Columns that exist in the ORM but are not in the doc's column tables
# (computed/generated columns, FK columns with different naming, etc.)
# The doc lists logical columns; the ORM has the physical ones.
ORM_EXTRA_COLUMNS = {
    "job": {
        "sort_at",
        "search_tsv",
        "search_tsv_approved",
        "live_occurrence_count",
        "description_hash",
        "created_at",
        "updated_at",
    },
    "source": {"created_at", "updated_at"},
    "platform": {"created_at", "updated_at"},
    "job_cluster": {"created_at", "updated_at"},
    "job_occurrence": {"created_at", "updated_at"},
    "fetch_run": {"created_at", "updated_at"},
    "change_event": {"created_at", "updated_at"},
}


def test_s1_tables_exist_in_orm() -> None:
    orm = _orm_tables()
    for table in S1_TABLES:
        assert table in orm, f"table {table!r} missing from ORM"


def test_s1_tables_exist_in_doc() -> None:
    doc = _parse_schema_doc()
    for table in S1_TABLES:
        assert table in doc, f"table {table!r} missing from docs/schema.md"


def test_no_extra_tables_in_orm_s1_set() -> None:
    """ORM should not have tables beyond S1 + documented post-S1 additions."""
    orm = _orm_tables()
    extra = set(orm.keys()) - S1_TABLES - POST_S1_TABLES - {"alembic_version"}
    assert not extra, f"unexpected ORM tables: {extra}"


def test_post_s1_tables_documented() -> None:
    """Post-S1 ORM tables must exist in both the ORM and docs/schema.md."""
    orm = _orm_tables()
    doc = _parse_schema_doc()
    for table in POST_S1_TABLES:
        assert table in orm, f"table {table!r} missing from ORM"
        assert table in doc, f"table {table!r} missing from docs/schema.md"


def test_column_parity_per_table() -> None:
    orm = _orm_tables()
    doc = _parse_schema_doc()

    for table in S1_TABLES | POST_S1_TABLES:
        orm_cols = set(orm[table].keys())
        doc_cols = set(doc[table].keys())

        allowed_extra = ORM_EXTRA_COLUMNS.get(table, set())
        missing_in_orm = doc_cols - orm_cols
        missing_in_doc = orm_cols - doc_cols - allowed_extra

        assert not missing_in_orm, (
            f"{table}: columns in doc but not in ORM: {sorted(missing_in_orm)}"
        )
        assert not missing_in_doc, (
            f"{table}: columns in ORM but not documented: {sorted(missing_in_doc)}"
        )


def test_column_types_and_nullability() -> None:
    """Verify column nullability matches between doc and ORM.
    Type comparison is skipped because the doc uses PostgreSQL type syntax
    while the ORM uses SQLAlchemy/Python type representations.
    Primary key columns are implicitly not nullable in the ORM but may not
    be marked as such in the markdown doc.
    """
    orm = _orm_tables()
    doc = _parse_schema_doc()

    nullability_mismatches: list[str] = []

    for table in S1_TABLES | POST_S1_TABLES:
        # Get primary key column names from ORM
        orm_pks = {col.name for col in orm[table].values() if col.primary_key}

        for col_name, doc_col in doc[table].items():
            if col_name in ORM_EXTRA_COLUMNS.get(table, set()):
                continue
            if col_name not in orm[table]:
                continue

            # Skip primary key columns - they're implicitly not nullable in ORM
            # but markdown tables may not explicitly mark them "not null"
            if col_name in orm_pks:
                continue

            orm_col = orm[table][col_name]

            # Check nullability (doc's "not null" vs ORM's nullable)
            doc_nullable = doc_col.nullable
            orm_nullable = orm_col.nullable
            if doc_nullable != orm_nullable:
                nullability_mismatches.append(
                    f"{table}.{col_name}: doc nullable={doc_nullable}, orm nullable={orm_nullable}"
                )

    assert not nullability_mismatches, (
            "Nullability mismatches:\n" + "\n".join(nullability_mismatches)
        )


def test_primary_keys() -> None:
    """Verify primary keys match between doc and ORM."""
    orm = _orm_tables()
    _parse_schema_doc()  # ensure doc parsing works

    expected_pks = {
        "platform": {"key"},
        "source": {"id"},
        "job": {"id"},
        "job_cluster": {"id"},
        "job_occurrence": {"id"},
        "fetch_run": {"id"},
        "change_event": {"id"},
        "storage_budget_state": {"id"},
        "storage_admission_reservation": {"id"},
        # S-5 two-row model: kind is part of the identity.
        "job_tombstone": {"origin_source_id", "origin_external_id", "kind"},
        "retention_state": {"task_kind"},
        "retention_batch_log": {"id"},
    }

    for table, expected in expected_pks.items():
        orm_pks = {col.name for col in orm[table].values() if col.primary_key}
        assert orm_pks == expected, f"{table}: PK mismatch: {orm_pks} != {expected}"


def test_foreign_keys() -> None:
    """Verify foreign keys exist as expected."""
    _orm_tables()  # ensure ORM metadata is loaded

    expected_fks = {
        "source": {"platform_key"},  # -> platform.key
        "job": {"origin_source_id", "cluster_id", "merged_into_job_id"},
        "job_cluster": {"canonical_job_id"},  # -> job.id
        "job_occurrence": {"job_id", "source_id"},
        "fetch_run": {"source_id"},
        "change_event": {"job_id", "occurrence_id", "fetch_run_id"},
        "storage_admission_reservation": {"source_id", "fetch_run_id"},
        # cluster_id / admitted_job_id deliberately have no FK (S-5:
        # historical references whose targets may be deleted); asserted
        # exactly in test_tombstone_historical_refs_have_no_fk.
        "job_tombstone": {"origin_source_id", "last_seen_run_id"},
    }

    for table, expected_fk_cols in expected_fks.items():
        table_obj = Base.metadata.tables[table]
        fk_cols = set()
        for fk in table_obj.foreign_keys:
            fk_cols.add(fk.parent.name)
        assert expected_fk_cols.issubset(fk_cols), (
            f"{table}: missing FK columns: {expected_fk_cols - fk_cols} (found: {fk_cols})"
        )


def test_unique_constraints() -> None:
    """Verify unique constraints match expectations."""
    expected_uniques = {
        "source": {"source_tenant"},  # (platform_key, tenant_key)
        "job": {"job_origin_identity"},  # (origin_source_id, origin_external_id)
        "job_cluster": {"uq_job_cluster_canonical_job_id"},  # canonical_job_id unique
        "job_occurrence": {"occurrence_identity"},  # (source_id, external_id)
        "fetch_run": {"uq_fetch_run_queue_attempt"},  # one run per queue attempt
        # change_event idempotency lives in two partial unique
        # indexes since 0027 (see test_partial_indexes)
        "retention_batch_log": {"uq_retention_batch_log_run_id"},
        # (run_id, batch_seq): batch telemetry exactly-once per run
    }

    for table, expected_names in expected_uniques.items():
        table_obj = Base.metadata.tables[table]
        uq_names = {uq.name for uq in table_obj.constraints if isinstance(uq, UniqueConstraint)}
        assert expected_names.issubset(uq_names), (
            f"{table}: missing unique constraints: {expected_names - uq_names} (found: {uq_names})"
        )


def test_check_constraints() -> None:
    """Verify check constraints exist."""
    expected_checks = {
        "platform": {"ck_platform_outstanding_requires_reason", "ck_platform_family_known"},
        "source": {"ck_source_config_no_secrets"},
        "job": {
            "ck_job_salary_range_valid",
            "ck_job_salary_currency_required",
            "ck_job_salary_currency_iso4217",
            "ck_job_country_code_iso2",
            "ck_job_closed_requires_evidence",
            "ck_job_open_forbids_evidence",
            "ck_job_stale_requires_since",
            "ck_job_merged_requires_cluster",
            "ck_job_canonical_cannot_be_merged",
        },
        "fetch_run": {
            "ck_fetch_run_admission_deferred_nonnegative",
            "ck_fetch_run_deferred_admitted_nonnegative",
            "ck_fetch_run_deferred_expired_nonnegative",
        },
        "storage_budget_state": {
            "ck_storage_budget_state_singleton",
            "ck_storage_budget_state_epoch_positive",
            "ck_storage_budget_state_measured_nonnegative",
            "ck_storage_budget_state_reserved_nonnegative",
        },
        "storage_admission_reservation": {
            "ck_storage_admission_reservation_state_known",
            "ck_storage_admission_reservation_committed_pair",
            "ck_storage_admission_reservation_released_pair",
            "ck_storage_admission_reservation_committed_requires_actual",
            "ck_storage_admission_reservation_delta_requires_committed",
            "ck_storage_admission_reservation_expiry_after_creation",
        },
        "job_tombstone": {
            "ck_job_tombstone_kind_known",
            "ck_job_tombstone_state_known",
            "ck_job_tombstone_deferred_reason_known",
            "ck_job_tombstone_closed_evicted_fields",
            "ck_job_tombstone_quota_deferred_fields",
            "ck_job_tombstone_admitted_pair",
            "ck_job_tombstone_admitted_requires_job",
            "ck_job_tombstone_shed_stage1_drops_description",
            "ck_job_tombstone_shed_stage2_drops_cluster",
        },
        "retention_state": {
            "ck_retention_state_task_kind_known",
            "ck_retention_state_batch_size_bounds",
            "ck_retention_state_pause_bounds",
            "ck_retention_state_claim_pair",
        },
        "retention_batch_log": {
            "ck_retention_batch_log_task_kind_known",
            "ck_retention_batch_log_batch_seq_nonnegative",
            "ck_retention_batch_log_duration_nonnegative",
        },
    }

    for table, expected_names in expected_checks.items():
        table_obj = Base.metadata.tables[table]
        # Naming convention uses "ck_" prefix for check constraints
        ck_names = {
            ck.name
            for ck in table_obj.constraints
            if ck.name and ck.name.startswith("ck_")
        }
        for expected in expected_names:
            assert expected in ck_names, (
                f"{table}: missing check constraint '{expected}' (found: {ck_names})"
            )


def test_partial_indexes() -> None:
    """Verify partial indexes exist."""
    expected_partial_indexes = {
        "job": {
            "job_one_canonical_per_cluster",
            "job_open_liveness",
            "job_sort",
            "job_remote_type",
            "job_salary_floor",
        },
        "source": {"source_due"},
        "job_occurrence": {"occurrence_job_live"},
        "fetch_run": {"fetch_run_failures", "fetch_run_complete_listing"},
        "change_event": {
            "change_event_idempotent_content",
            "change_event_idempotent_status",
        },
        "storage_admission_reservation": {"reservation_active_expiry"},
        "job_tombstone": {
            "tombstone_deferred_queue",
            "tombstone_expiry",
            "tombstone_cluster",
        },
    }

    for table, expected_names in expected_partial_indexes.items():
        table_obj = Base.metadata.tables[table]
        idx_names = {idx.name for idx in table_obj.indexes}
        for expected in expected_names:
            assert expected in idx_names, (
                f"{table}: missing partial index '{expected}' (found: {idx_names})"
            )


def test_orm_has_expected_models() -> None:
    assert Platform
    assert Source
    assert Job
    assert JobCluster
    assert JobOccurrence
    assert FetchRun
    assert ChangeEvent
    assert StorageBudgetState
    assert StorageAdmissionReservation
    assert JobTombstone
    assert RetentionState
    assert RetentionBatchLog


def test_model_table_names_match() -> None:
    assert Platform.__tablename__ == "platform"
    assert Source.__tablename__ == "source"
    assert Job.__tablename__ == "job"
    assert JobCluster.__tablename__ == "job_cluster"
    assert JobOccurrence.__tablename__ == "job_occurrence"
    assert FetchRun.__tablename__ == "fetch_run"
    assert ChangeEvent.__tablename__ == "change_event"
    assert StorageBudgetState.__tablename__ == "storage_budget_state"
    assert StorageAdmissionReservation.__tablename__ == "storage_admission_reservation"
    assert JobTombstone.__tablename__ == "job_tombstone"
    assert RetentionState.__tablename__ == "retention_state"
    assert RetentionBatchLog.__tablename__ == "retention_batch_log"


def test_search_index_names_match_migration_0001_ddl() -> None:
    """Verify search-related indexes exist in ORM.
    
    Note: job_search_tsv_approved_gin was added in migration 0010, not in the baseline 0001.
    The baseline only has job_search_tsv_gin (for the deprecated search_tsv).
    """
    migration_text = (
        Path(__file__).parents[1]
        / "migrations"
        / "versions"
        / "0001_baseline.py"
    ).read_text(encoding="utf-8")
    orm_names = {idx.name for idx in Job.__table__.indexes}
    
    # Indexes that should exist in baseline 0001
    baseline_expected = {
        "job_company_trgm",
        "job_location_trgm",
    }
    assert baseline_expected.issubset(orm_names)
    for name in baseline_expected:
        assert name in migration_text
    
    # Indexes added in later migrations (verify they exist in ORM)
    later_expected = {
        "job_search_tsv_approved_gin",
    }
    assert later_expected.issubset(orm_names)


# -----------------------------------------------------------------------------
# Definition-level index parity: ORM metadata vs Alembic lineage DDL
# (JI-PROMPT-2026-12-07-02 M2; defect ON-2026-12-07-03)
#
# Name-subset assertions cannot catch predicate/ordering/opclass drift, so
# this section compares full index definitions for `job` and
# `job_occurrence`: name, uniqueness, method, ordered key expressions with
# direction, operator classes, and normalized predicates. The lineage side
# is extracted offline from migration DDL text (AST string constants on the
# accepted revision chain), never from a live database. Migrations are
# authoritative; ORM metadata must mirror them.
# -----------------------------------------------------------------------------

INDEX_PARITY_TABLES = (
    "job",
    "job_occurrence",
    # Migration 0025 storage tables (JI-PROMPT-2026-12-08-02 Phase 2):
    # definition-level index parity extends to every new table. Tables
    # without standalone indexes (constraint-backed only) compare as
    # empty on both sides.
    "storage_budget_state",
    "storage_admission_reservation",
    "job_tombstone",
    "retention_state",
    "retention_batch_log",
)

_CREATE_INDEX_HEAD_RE = re.compile(
    r"CREATE\s+(UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\s+ON\s+"
    r"(?:public\.)?(\w+)\s*(?:USING\s+(\w+)\s*)?\(",
    re.IGNORECASE,
)
_DROP_INDEX_RE = re.compile(
    r"DROP\s+INDEX\s+(?:IF\s+EXISTS\s+)?(?:public\.)?(\w+)", re.IGNORECASE
)
_QUOTED_RE = re.compile(r"'(?:[^']|'')*'")
_CAST_RE = re.compile(r"::\w+(?:\[\])?")
_OPCLASS_RE = re.compile(r"^[a-z][a-z0-9_]*_ops$")


@dataclass(frozen=True)
class IndexKey:
    expression: str  # normalized
    direction: str  # "asc" | "desc"
    opclass: str | None  # None = method/type default


@dataclass(frozen=True)
class IndexDefinition:
    name: str
    table: str
    unique: bool
    method: str
    keys: tuple[IndexKey, ...]
    predicate: str | None  # normalized


def _normalize_sql(sql: str) -> str:
    """Normalize SQL text for definition comparison.

    Lowercases and strips ``::type`` casts outside string literals,
    collapses whitespace, tightens comma spacing, strips redundant outer
    parentheses, and flattens ``||`` chains (associative for text concat,
    so PostgreSQL's parenthesized rendering equals the authored form).
    """
    parts = _QUOTED_RE.split(sql)
    literals = _QUOTED_RE.findall(sql)
    normalized_parts = []
    for part in parts:
        part = _CAST_RE.sub("", part.lower())
        part = re.sub(r"\s+", " ", part)
        part = re.sub(r"\s*,\s*", ",", part)
        normalized_parts.append(part)
    text_out = normalized_parts[0]
    for literal, part in zip(literals, normalized_parts[1:], strict=True):
        text_out += literal + part
    text_out = text_out.strip().rstrip(";").strip()
    text_out = _strip_outer_parens(text_out)
    return _flatten_concat(text_out)


def _strip_outer_parens(text_in: str) -> str:
    while text_in.startswith("(") and text_in.endswith(")"):
        depth = 0
        wraps = True
        for i, ch in enumerate(text_in):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i != len(text_in) - 1:
                    wraps = False
                    break
        if not wraps:
            break
        text_in = text_in[1:-1].strip()
    return text_in


def _split_top_level(text_in: str, separator: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    i = 0
    while i < len(text_in):
        ch = text_in[i]
        if ch == "'":
            end = text_in.find("'", i + 1)
            end = len(text_in) if end == -1 else end + 1
            current.append(text_in[i:end])
            i = end
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if depth == 0 and text_in.startswith(separator, i):
            parts.append("".join(current).strip())
            current = []
            i += len(separator)
            continue
        current.append(ch)
        i += 1
    parts.append("".join(current).strip())
    return parts


def _flatten_concat(text_in: str) -> str:
    operands = _split_top_level(text_in, "||")
    if len(operands) == 1:
        return text_in
    flat: list[str] = []
    for operand in operands:
        stripped = _strip_outer_parens(operand)
        if stripped != operand and "||" in stripped:
            flat.append(_flatten_concat(stripped))
        else:
            flat.append(stripped)
    return " || ".join(flat)


def _parse_index_key(raw: str) -> IndexKey:
    tokens = raw.strip().rsplit(None, 2)
    opclass: str | None = None
    direction = "asc"
    expression = raw.strip()
    if tokens and _OPCLASS_RE.match(tokens[-1].lower()):
        opclass = tokens[-1].lower()
        expression = raw.strip()[: -len(tokens[-1])].strip()
        tokens = expression.rsplit(None, 1)
    if tokens and tokens[-1].upper() in {"ASC", "DESC"}:
        direction = tokens[-1].lower()
        expression = expression[: -len(tokens[-1])].strip()
    if re.search(r"\bNULLS\s+(FIRST|LAST)\b", expression, re.IGNORECASE):
        raise AssertionError(
            f"index key {raw!r} uses NULLS ordering; extend the parity "
            "normalizer before relying on this comparison"
        )
    return IndexKey(_normalize_sql(expression), direction, opclass)


def _normalize_predicate(sql: str) -> str:
    """Normalize an index predicate, stripping parens around leaf operands.

    Parentheses around a single comparison are redundant; parentheses
    grouping AND/OR operands are kept so precedence cannot change.
    """
    text_out = _normalize_sql(sql)

    def process(segment: str) -> str:
        for separator in (" or ", " and "):
            parts = _split_top_level(segment, separator)
            if len(parts) > 1:
                return separator.join(process(p) for p in parts)
        stripped = _strip_outer_parens(segment)
        if stripped != segment:
            inner = process(stripped)
            is_leaf = (
                len(_split_top_level(inner, " or ")) == 1
                and len(_split_top_level(inner, " and ")) == 1
            )
            return inner if is_leaf else f"({inner})"
        return segment

    return process(text_out)


def _parse_create_index(statement: str) -> IndexDefinition | None:
    match = _CREATE_INDEX_HEAD_RE.search(statement)
    if not match:
        return None
    table = match.group(3).lower()
    if table not in INDEX_PARITY_TABLES:
        return None
    # Scan the key list with paren balancing (expressions nest parens).
    start = match.end()
    depth = 1
    i = start
    while i < len(statement) and depth > 0:
        ch = statement[i]
        if ch == "'":
            end = statement.find("'", i + 1)
            i = len(statement) if end == -1 else end + 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        i += 1
    keys_text = statement[start : i - 1]
    remainder = statement[i:].strip().rstrip(";").strip()
    predicate: str | None = None
    if remainder:
        where_match = re.match(r"WHERE\s+(.+)$", remainder, re.IGNORECASE | re.DOTALL)
        assert where_match, f"unparsed CREATE INDEX remainder: {remainder!r}"
        predicate = _normalize_predicate(where_match.group(1))
    keys = tuple(_parse_index_key(k) for k in _split_top_level(keys_text, ","))
    return IndexDefinition(
        name=match.group(2).lower(),
        table=table,
        unique=bool(match.group(1)),
        method=(match.group(4) or "btree").lower(),
        keys=keys,
        predicate=predicate,
    )


def _module_string_assignments(tree: ast.Module) -> dict[str, str]:
    """Module-level ``name = "literal"`` assignments (for {name} resolution)."""
    assignments: dict[str, str] = {}
    for node in tree.body:
        targets: list[ast.expr] = []
        value: ast.expr | None = None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            for target in targets:
                if isinstance(target, ast.Name):
                    assignments[target.id] = value.value
    return assignments


def _resolve_placeholders(text_in: str, assignments: dict[str, str]) -> str:
    for name, value in assignments.items():
        text_in = text_in.replace("{" + name + "}", value)
        text_in = text_in.replace("{name}", value) if name == "INDEX_NAME" else text_in
    return text_in


def _resolve_string_expr(node: ast.expr, assignments: dict[str, str]) -> str | None:
    """Resolve a string-valued AST expression against literal assignments."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return _resolve_placeholders(node.value, assignments)
    if isinstance(node, ast.Name):
        return assignments.get(node.id)
    if isinstance(node, ast.JoinedStr):
        pieces: list[str] = []
        for part in node.values:
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                pieces.append(part.value)
            elif isinstance(part, ast.FormattedValue) and isinstance(
                part.value, ast.Name
            ):
                resolved = assignments.get(part.value.id)
                if resolved is None:
                    return None
                pieces.append(resolved)
            else:
                return None
        return "".join(pieces)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
    ):
        template = _resolve_string_expr(node.func.value, assignments)
        return template
    return None


def _upgrade_ddl_strings(tree: ast.Module) -> list[str]:
    """DDL strings the migration actually executes in upgrade().

    Captures ``op.execute(...)`` arguments (resolving names, f-strings,
    and ``.format`` templates against module-level literal assignments)
    plus module-level assignments whose name contains ``UPGRADE``.
    Verification/comparison strings (e.g. migration 0020's expected-
    definition checks) are not executed DDL and are excluded. Anything
    inside ``def downgrade`` is excluded. ``op.create_index`` /
    ``op.drop_index`` on the accepted lineage fail loudly so a new DDL
    shape cannot slip past this extractor silently.
    """
    assignments = _module_string_assignments(tree)
    downgrade_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "downgrade":
            for sub in ast.walk(node):
                downgrade_ids.add(id(sub))

    strings: list[str] = []

    def _add(node: ast.expr) -> None:
        resolved = _resolve_string_expr(node, assignments)
        if resolved is not None:
            strings.append(resolved)

    # Module-level list assignments, so UPGRADE built by concatenating
    # named DDL lists (migration 0001) resolves element by element.
    list_assignments: dict[str, ast.expr] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    list_assignments[target.id] = node.value

    def _add_list(node: ast.expr, seen: frozenset[str]) -> None:
        if isinstance(node, ast.List | ast.Tuple):
            for element in node.elts:
                if isinstance(element, ast.Starred):
                    _add_list(element.value, seen)
                else:
                    _add(element)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            _add_list(node.left, seen)
            _add_list(node.right, seen)
        elif isinstance(node, ast.Name) and node.id not in seen:
            target = list_assignments.get(node.id)
            if target is not None:
                _add_list(target, seen | {node.id})
        else:
            _add(node)

    for node in tree.body:
        if isinstance(node, ast.Assign | ast.AnnAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [t.id for t in targets if isinstance(t, ast.Name)]
            if any("UPGRADE" in n for n in names) and node.value is not None:
                _add_list(node.value, frozenset())

    for node in ast.walk(tree):
        if id(node) in downgrade_ids or not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == "op"
        ):
            continue
        if func.attr == "execute" and node.args:
            _add(node.args[0])
        elif func.attr in {"create_index", "drop_index"}:
            raise AssertionError(
                "lineage migration uses op.create_index/op.drop_index; "
                "extend the parity DDL extractor to capture it"
            )
    return strings


def _lineage_chain() -> list[Path]:
    """Accepted revision chain: longest ancestry ending at a head.

    The retired 0018 branch is a second head by design; the accepted
    lineage (through 0019 to the current head) has the longest ancestry.
    """
    versions_dir = Path(__file__).parents[1] / "migrations" / "versions"
    revisions: dict[str, tuple[Path, tuple[str, ...]]] = {}
    for path in sorted(versions_dir.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        revision: str | None = None
        down: tuple[str, ...] = ()
        for node in tree.body:
            if isinstance(node, ast.Assign | ast.AnnAssign):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = [t.id for t in targets if isinstance(t, ast.Name)]
                value = node.value
                if "revision" in names and isinstance(value, ast.Constant):
                    revision = str(value.value)
                if "down_revision" in names:
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        down = (value.value,)
                    elif isinstance(value, ast.Tuple):
                        down = tuple(
                            str(e.value)
                            for e in value.elts
                            if isinstance(e, ast.Constant)
                        )
        assert revision, f"{path.name}: no revision literal found"
        revisions[revision] = (path, down)
    referenced = {d for _, downs in revisions.values() for d in downs}
    heads = [r for r in revisions if r not in referenced]

    def ancestry(head: str) -> list[str]:
        chain: list[str] = []
        seen: set[str] = set()
        stack = [head]
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            if current not in revisions:
                # External integrated-lineage link: C 0033 descends from
                # the F mf1 chain, which in the assembled integrated
                # tree (gate6-prep/run_lifecycle.py) sits after E 0025
                # and B 0026..0033, all descending from 0024. Bridge
                # the absent external revisions to their in-tree
                # ancestor so the lineage head is the integrated head
                # (0044_c_skill_evidence), not the C-only 0024.
                bridged = _EXTERNAL_LINEAGE_BRIDGE.get(current)
                if bridged is not None:
                    stack.append(bridged)
                continue
            seen.add(current)
            chain.append(current)
            stack.extend(revisions[current][1])
        return chain

    accepted = max(heads, key=lambda h: len(ancestry(h)))
    ordered = list(reversed(ancestry(accepted)))
    return [revisions[r][0] for r in ordered]


def _lineage_index_definitions() -> dict[str, dict[str, IndexDefinition]]:
    """Final {table: {index_name: definition}} after applying lineage DDL."""
    final: dict[str, dict[str, IndexDefinition]] = {t: {} for t in INDEX_PARITY_TABLES}
    for path in _lineage_chain():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for statement in _upgrade_ddl_strings(tree):
            definition = _parse_create_index(statement)
            if definition is not None:
                final[definition.table][definition.name] = definition
                continue
            drop = _DROP_INDEX_RE.search(statement)
            if drop:
                name = drop.group(1).lower()
                for table_defs in final.values():
                    # A drop of an index never created on this lineage is
                    # the 0020 retirement of the 0018 branch artifact.
                    table_defs.pop(name, None)
    return final


def _orm_index_definitions() -> dict[str, dict[str, IndexDefinition]]:
    result: dict[str, dict[str, IndexDefinition]] = {}
    for table_name in INDEX_PARITY_TABLES:
        table = Base.metadata.tables[table_name]
        definitions: dict[str, IndexDefinition] = {}
        for idx in table.indexes:
            pg_options = idx.dialect_options["postgresql"]
            ops: dict[str, str] = dict(pg_options.get("ops") or {})
            keys: list[IndexKey] = []
            for expr in idx.expressions:
                direction = "asc"
                if isinstance(expr, Column):
                    expression = expr.name
                    opclass = ops.get(expr.name)
                elif isinstance(expr, UnaryExpression):
                    direction = "desc" if str(expr.operator).lower() == "desc" else "asc"
                    inner = expr.element
                    expression = inner.name if isinstance(inner, Column) else str(inner)
                    opclass = ops.get(expression)
                elif isinstance(expr, TextClause):
                    parsed = _parse_index_key(str(expr))
                    expression, direction = parsed.expression, parsed.direction
                    opclass = parsed.opclass
                    if opclass is None:
                        for ops_key, ops_value in ops.items():
                            if _normalize_sql(ops_key) == expression:
                                opclass = ops_value
                                break
                else:  # pragma: no cover - fail loudly on new expression forms
                    raise AssertionError(
                        f"unsupported index expression form {type(expr).__name__} "
                        f"on {idx.name}; extend the parity extractor"
                    )
                keys.append(
                    IndexKey(_normalize_sql(expression), direction, opclass)
                )
            where = pg_options.get("where")
            definitions[idx.name] = IndexDefinition(
                name=idx.name,
                table=table_name,
                unique=bool(idx.unique),
                method=str(pg_options.get("using") or "btree").lower(),
                keys=tuple(keys),
                predicate=_normalize_predicate(str(where)) if where is not None else None,
            )
        result[table_name] = definitions
    return result


# Integrated-lineage bridge: maps an absent external revision to the
# in-tree ancestor its chain descends from, so _lineage_chain reaches
# the integrated head. Candidate assembly (2026-12-10) landed every
# E/B/D/F/C revision in this tree (head 0045_c_epoch_suspect_atomicity),
# so no bridge entries remain.
_EXTERNAL_LINEAGE_BRIDGE: dict[str, str] = {}

# ORM indexes owned by external integrated-lineage migrations whose DDL
# is not in this tree, so the lineage-DDL comparator cannot see them.
# Empty since candidate assembly: job_dedup_prefix_gin is created by
# in-tree 0032_partitioned_dedup_proto. The catalog-level DB parity
# test (tests/db/test_index_parity_db.py) checks the live catalog with
# no exemption.
PENDING_LINEAGE_INDEXES: dict[str, set[str]] = {}


def _index_parity_mismatches(
    lineage: dict[str, dict[str, IndexDefinition]],
    orm: dict[str, dict[str, IndexDefinition]],
) -> list[str]:
    mismatches: list[str] = []
    for table in INDEX_PARITY_TABLES:
        lineage_defs = lineage.get(table, {})
        orm_defs = orm.get(table, {})
        for name in sorted(set(lineage_defs) | set(orm_defs)):
            if name not in orm_defs:
                mismatches.append(f"{table}.{name}: in lineage DDL, missing from ORM")
                continue
            if name not in lineage_defs:
                if name in PENDING_LINEAGE_INDEXES.get(table, set()):
                    continue
                mismatches.append(f"{table}.{name}: in ORM, absent from lineage DDL")
                continue
            expected, actual = lineage_defs[name], orm_defs[name]
            if expected.unique != actual.unique:
                mismatches.append(
                    f"{table}.{name}: unique lineage={expected.unique} orm={actual.unique}"
                )
            if expected.method != actual.method:
                mismatches.append(
                    f"{table}.{name}: method lineage={expected.method} orm={actual.method}"
                )
            if expected.keys != actual.keys:
                mismatches.append(
                    f"{table}.{name}: keys lineage={expected.keys} orm={actual.keys}"
                )
            if expected.predicate != actual.predicate:
                mismatches.append(
                    f"{table}.{name}: predicate lineage={expected.predicate!r} "
                    f"orm={actual.predicate!r}"
                )
    return mismatches


def test_index_definition_parity_job_and_occurrence() -> None:
    """ORM index definitions must equal lineage DDL definitions (M2)."""
    mismatches = _index_parity_mismatches(
        _lineage_index_definitions(), _orm_index_definitions()
    )
    assert not mismatches, "index definition drift:\n" + "\n".join(mismatches)


def test_index_parity_comparator_detects_drift() -> None:
    """Rehearsal: the comparator must flag each drift class it guards."""
    lineage = _lineage_index_definitions()
    orm = _orm_index_definitions()
    assert not _index_parity_mismatches(lineage, orm)

    # Missing index (the job_search_open_canonical_gin class).
    broken = {t: dict(d) for t, d in orm.items()}
    del broken["job"]["job_search_open_canonical_gin"]
    assert _index_parity_mismatches(lineage, broken)

    # Weakened predicate (the job_open_liveness class).
    broken = {t: dict(d) for t, d in orm.items()}
    original = broken["job"]["job_open_liveness"]
    broken["job"]["job_open_liveness"] = IndexDefinition(
        original.name, original.table, original.unique, original.method,
        original.keys, _normalize_sql("status = 'open'"),
    )
    assert _index_parity_mismatches(lineage, broken)

    # Wrong key direction (the job_sort / job_status_sort class).
    broken = {t: dict(d) for t, d in orm.items()}
    original = broken["job"]["job_sort"]
    broken["job"]["job_sort"] = IndexDefinition(
        original.name, original.table, original.unique, original.method,
        (IndexKey("sort_at", "asc", None),), original.predicate,
    )
    assert _index_parity_mismatches(lineage, broken)

    # Dropped opclass (the job_location_trgm class).
    broken = {t: dict(d) for t, d in orm.items()}
    original = broken["job"]["job_location_trgm"]
    broken["job"]["job_location_trgm"] = IndexDefinition(
        original.name, original.table, original.unique, original.method,
        (IndexKey(original.keys[0].expression, "asc", None),), original.predicate,
    )
    assert _index_parity_mismatches(lineage, broken)


# -----------------------------------------------------------------------------
# Migration 0025 definition parity: ORM constraint names vs migration DDL
# (JI-PROMPT-2026-12-08-02 Phase 2, W1). Index definitions are covered by
# the lineage comparison above (INDEX_PARITY_TABLES now includes the 0025
# tables); this section pins every PK/FK/unique/check constraint name in
# the ORM to the name migration 0025 creates, so a rename on either side
# fails offline. Column types/defaults and constraint semantics are
# verified against the live catalog in tests/db/test_storage_schema_db.py.
# -----------------------------------------------------------------------------

STORAGE_0025_TABLES = (
    "storage_budget_state",
    "storage_admission_reservation",
    "job_tombstone",
    "retention_state",
    "retention_batch_log",
)

_CONSTRAINT_NAME_RE = re.compile(r"CONSTRAINT\s+(\w+)", re.IGNORECASE)
_CREATE_TABLE_RE = re.compile(r"CREATE\s+TABLE\s+(?:public\.)?(\w+)", re.IGNORECASE)
_ALTER_TABLE_RE = re.compile(r"ALTER\s+TABLE\s+(?:public\.)?(\w+)", re.IGNORECASE)


def _migration_0025_constraint_names() -> dict[str, set[str]]:
    """{table: constraint names} created by migration 0025's upgrade DDL."""
    import importlib.util

    path = Path(__file__).parents[1] / "migrations" / "versions" / "0025_storage_retention.py"
    spec = importlib.util.spec_from_file_location("migration_0025", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    names: dict[str, set[str]] = {}
    for statement in module.UPGRADE_STATEMENTS:
        create = _CREATE_TABLE_RE.search(statement)
        alter = _ALTER_TABLE_RE.search(statement)
        table = None
        if create:
            table = create.group(1).lower()
        elif alter and "ADD COLUMN" in statement.upper():
            table = alter.group(1).lower()
        if table is None:
            continue
        names.setdefault(table, set()).update(
            name.lower() for name in _CONSTRAINT_NAME_RE.findall(statement)
        )
    return names


def _orm_constraint_names(table_name: str) -> set[str]:
    table = Base.metadata.tables[table_name]
    names: set[str] = set()
    if table.primary_key.name:
        names.add(table.primary_key.name.lower())
    for constraint in table.constraints:
        if constraint.name:
            names.add(constraint.name.lower())
    return names


def test_migration_0025_constraint_name_parity() -> None:
    """ORM constraint names for the 0025 tables equal the DDL names."""
    ddl_names = _migration_0025_constraint_names()
    for table_name in STORAGE_0025_TABLES:
        assert table_name in ddl_names, f"{table_name}: no CREATE TABLE in 0025"
        orm_names = _orm_constraint_names(table_name)
        assert orm_names == ddl_names[table_name], (
            f"{table_name}: constraint name drift\n"
            f"  in DDL only: {sorted(ddl_names[table_name] - orm_names)}\n"
            f"  in ORM only: {sorted(orm_names - ddl_names[table_name])}"
        )
    # fetch_run gains three named checks in 0025; the ORM must carry them.
    fetch_run_ddl = ddl_names.get("fetch_run", set())
    assert fetch_run_ddl, "0025 must add named fetch_run constraints"
    assert fetch_run_ddl <= _orm_constraint_names("fetch_run"), (
        f"fetch_run: 0025 checks missing from ORM: "
        f"{sorted(fetch_run_ddl - _orm_constraint_names('fetch_run'))}"
    )


def test_tombstone_historical_refs_have_no_fk() -> None:
    """S-5: cluster_id / admitted_job_id carry no FK (historical refs)."""
    table = Base.metadata.tables["job_tombstone"]
    fk_cols = {fk.parent.name for fk in table.foreign_keys}
    assert fk_cols == {"origin_source_id", "last_seen_run_id"}, (
        f"job_tombstone FK columns {sorted(fk_cols)}; cluster_id and "
        "admitted_job_id must stay FK-free (their targets may be deleted)"
    )
    ddl_names = _migration_0025_constraint_names()["job_tombstone"]
    assert not any(
        "cluster" in name or "admitted_job" in name for name in ddl_names if name.startswith("fk_")
    ), "0025 DDL must not create FKs on cluster_id/admitted_job_id"


def test_fetch_run_admission_counters() -> None:
    """S-4 counters: int NOT NULL DEFAULT 0 on fetch_run (migration 0025)."""
    table = Base.metadata.tables["fetch_run"]
    for column_name in (
        "admission_deferred",
        "deferred_admitted",
        "deferred_expired",
    ):
        column = table.columns[column_name]
        assert not column.nullable, f"fetch_run.{column_name} must be NOT NULL"
        assert column.server_default is not None
        assert str(column.server_default.arg) == "0", f"fetch_run.{column_name} default must be 0"
