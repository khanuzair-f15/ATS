"""Retire experimental 0018 eligibility flag (linear after 0019).

0018's maintain_job_eligibility() cluster UPDATE is uncorrelated (no
job.id = j.id predicate): one occurrence write rewrites is_eligible for
every open canonical job (Q22 Phase E reproduction: 2,000/2,000 flipped,
1,109 unrelated). Writer coverage is also incomplete (reopen, cluster
reassignment, source key renames) and the measured benefit of the stored
flag was ~0. The accepted deployment lineage is 0019; 0018 is retired,
not repaired.

This migration never applies 0018. It inspects the complete 0018
machinery set (column, both triggers, all three functions, partial
index, marker table) and fails closed on any partial or inconsistent
state instead of silently claiming cleanup from one column check:

- No machinery present (0019 lineage): no-op.
- Complete machinery present (a database that ran experimental 0018
  and was then moved to the 0019 lineage): drop the machinery and
  record the retirement in a marker table.
- Partial machinery, or marker/machinery inconsistency: raise, leaving
  the database unchanged (PostgreSQL transactional DDL).

Downgrade is explicitly irreversible once a retirement has happened:
recreating the defective 0018 triggers on a serving database is less
safe than restoring the pre-upgrade backup, and recomputed eligibility
values would not be an exact restoration of prior data. On databases
where no retirement happened (marker absent) downgrade is a no-op.

Deployment procedure:

1. Take a protected backup (pg_dump) before upgrading any database
   that carries the 0018 machinery.
2. Database at 0019: ``alembic upgrade 0020_retire_0018``.
3. Database at experimental 0018 (separate Alembic head): quiesce
   traffic, back up, run ``alembic downgrade 0017_search_performance_indexes``
   (0018's own downgrade drops its machinery), then
   ``alembic upgrade 0020_retire_0018``, then verify the complete
   applied revision set is exactly ``{0020_retire_0018}``.
4. Recovery from a failed or unwanted retirement: restore the
   pre-upgrade backup; do not stamp an incompatible schema.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020_retire_0018"
down_revision = "0019_combined_filter_index"
branch_labels = None
depends_on = None

_MARKER = "_migration_0020_state"
# trigger name -> (relation, function, exact tgtype bits, UPDATE OF column or None)
# tgtype bits: ROW=1, BEFORE=2, INSERT=4, DELETE=8, UPDATE=16.
_TRIGGERS = {
    "trg_job_occurrence_eligibility": (
        "job_occurrence",
        "maintain_job_eligibility",
        29,  # AFTER INSERT OR UPDATE OR DELETE FOR EACH ROW
        None,
    ),
    "trg_source_eligibility": (
        "source",
        "maintain_job_eligibility_on_source",
        17,  # AFTER UPDATE FOR EACH ROW
        "enabled",  # UPDATE OF enabled
    ),
}
# function name -> (nargs, first-arg type or None, return type, language,
#                   volatility, md5(prosrc) of the 0018 body)
_FUNCTIONS = {
    "maintain_job_eligibility": (
        0, None, "trigger", "plpgsql", "v",
        "e45d426326562e8791d2e897f4e4e724",
    ),
    "maintain_job_eligibility_on_source": (
        0, None, "trigger", "plpgsql", "v",
        "368c7873b14d8fcdadcf0078086028c6",
    ),
    "compute_job_eligibility": (
        1, "uuid", "boolean", "sql", "s",
        "6fe8f5d9f28ee50fd59d89e02b63020c",
    ),
}
_INDEX = "job_eligible_open_canonical"
_INDEX_DEF = (
    "CREATE INDEX job_eligible_open_canonical ON public.job USING btree (id) "
    "WHERE (is_eligible AND (status = 'open'::job_status) AND is_canonical)"
)
_INDEX_0019_DEF = (
    "CREATE INDEX job_remote_type_sort ON public.job USING btree "
    "(remote_status, employment_type, sort_at DESC, id DESC) "
    "WHERE ((status = 'open'::job_status) AND is_canonical)"
)


def _machinery_state(bind) -> dict[str, bool]:
    """Presence of every 0018 artifact (fail-closed inspection).

    Objects are identified precisely — schema, owning relation, trigger
    function, function signature and index definition — so an unrelated
    object that merely shares a name is never counted as 0018 machinery
    (and never dropped). Anything ambiguous reads as missing machinery
    and fails closed in upgrade().
    """
    state: dict[str, bool] = {}
    # Column: boolean NOT NULL DEFAULT false, exactly as 0018 created it.
    state["column:is_eligible"] = bool(
        bind.execute(
            sa.text(
                "SELECT 1 FROM pg_attribute a "
                "JOIN pg_class c ON c.oid = a.attrelid "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "LEFT JOIN pg_attrdef d "
                "ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
                "WHERE n.nspname='public' AND c.relname='job' "
                "AND a.attname='is_eligible' "
                "AND a.atttypid = 'boolean'::regtype::oid "
                "AND a.attnotnull AND NOT a.attisdropped "
                "AND pg_get_expr(d.adbin, d.adrelid) = 'false'"
            )
        ).scalar()
    )
    for trigger, (relation, function, tgtype, update_of) in _TRIGGERS.items():
        if update_of is None:
            query = sa.text(
                "SELECT 1 FROM pg_trigger t "
                "JOIN pg_class c ON c.oid = t.tgrelid "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_proc p ON p.oid = t.tgfoid "
                "JOIN pg_namespace pn ON pn.oid = p.pronamespace "
                "WHERE t.tgname = :n AND NOT t.tgisinternal "
                "AND n.nspname = 'public' AND c.relname = :rel "
                "AND pn.nspname = 'public' AND p.proname = :fn "
                "AND p.pronargs = 0 "
                "AND p.prorettype = 'trigger'::regtype::oid "
                "AND t.tgtype = :tgtype AND t.tgenabled = 'O' "
                "AND t.tgqual IS NULL AND t.tgattr::text = ''"
            )
            params = {
                "n": trigger, "rel": relation, "fn": function,
                "tgtype": tgtype,
            }
        else:
            query = sa.text(
                "SELECT 1 FROM pg_trigger t "
                "JOIN pg_class c ON c.oid = t.tgrelid "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_proc p ON p.oid = t.tgfoid "
                "JOIN pg_namespace pn ON pn.oid = p.pronamespace "
                "JOIN pg_attribute a ON a.attrelid = c.oid "
                "AND a.attname = :updof "
                "WHERE t.tgname = :n AND NOT t.tgisinternal "
                "AND n.nspname = 'public' AND c.relname = :rel "
                "AND pn.nspname = 'public' AND p.proname = :fn "
                "AND p.pronargs = 0 "
                "AND p.prorettype = 'trigger'::regtype::oid "
                "AND t.tgtype = :tgtype AND t.tgenabled = 'O' "
                "AND t.tgqual IS NULL "
                "AND t.tgattr::text = a.attnum::text"
            )
            params = {
                "n": trigger, "rel": relation, "fn": function,
                "tgtype": tgtype, "updof": update_of,
            }
        state[f"trigger:{trigger}"] = bool(bind.execute(query, params).scalar())
    for function, (nargs, argtype, rettype, lang, vol, body_md5) in _FUNCTIONS.items():
        if argtype:
            query = sa.text(
                "SELECT 1 FROM pg_proc p "
                "JOIN pg_namespace n ON p.pronamespace = n.oid "
                "JOIN pg_language l ON l.oid = p.prolang "
                "WHERE n.nspname='public' AND p.proname = :n "
                "AND p.pronargs = :nargs "
                "AND p.proargtypes[0] = 'uuid'::regtype::oid "
                "AND p.prorettype = CAST(:rettype AS regtype)::oid "
                "AND l.lanname = :lang AND p.provolatile::text = :vol "
                "AND md5(p.prosrc) = :md5 "
                "AND p.proowner = (SELECT oid FROM pg_roles "
                "WHERE rolname = current_user)"
            )
        else:
            query = sa.text(
                "SELECT 1 FROM pg_proc p "
                "JOIN pg_namespace n ON p.pronamespace = n.oid "
                "JOIN pg_language l ON l.oid = p.prolang "
                "WHERE n.nspname='public' AND p.proname = :n "
                "AND p.pronargs = :nargs "
                "AND p.prorettype = CAST(:rettype AS regtype)::oid "
                "AND l.lanname = :lang AND p.provolatile::text = :vol "
                "AND md5(p.prosrc) = :md5 "
                "AND p.proowner = (SELECT oid FROM pg_roles "
                "WHERE rolname = current_user)"
            )
        state[f"function:{function}"] = bool(
            bind.execute(
                query,
                {
                    "n": function, "nargs": nargs, "rettype": rettype,
                    "lang": lang, "vol": vol, "md5": body_md5,
                },
            ).scalar()
        )
    # Index: exact deparsed definition, not a substring match, and the
    # index must be valid, ready and live — an invalid index left by a
    # failed concurrent build deparses identically but cannot serve
    # queries, so it is not the machinery 0018 created (Q27-R18).
    state[f"index:{_INDEX}"] = bool(
        bind.execute(
            sa.text(
                "SELECT 1 FROM pg_class i "
                "JOIN pg_namespace n ON n.oid = i.relnamespace "
                "JOIN pg_index ix ON ix.indexrelid = i.oid "
                "WHERE n.nspname='public' AND i.relname = :n "
                "AND pg_get_indexdef(i.oid) = :def "
                "AND ix.indisvalid AND ix.indisready AND ix.indislive"
            ),
            {"n": _INDEX, "def": _INDEX_DEF},
        ).scalar()
    )
    # Marker: a real base table (not a view) named _migration_0020_state.
    state[f"marker:{_MARKER}"] = bool(
        bind.execute(
            sa.text(
                "SELECT 1 FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname='public' AND c.relname = :n "
                "AND c.relkind IN ('r', 'p', 'v', 'm', 'f')"
            ),
            {"n": _MARKER},
        ).scalar()
    )
    # Marker shape: base table with exactly one column,
    # retired_0018 boolean NOT NULL.
    state[f"marker_shape:{_MARKER}"] = bool(
        bind.execute(
            sa.text(
                "SELECT 1 FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname='public' AND c.relname = :n "
                "AND c.relkind = 'r' "
                "AND (SELECT count(*) FROM pg_attribute a "
                "WHERE a.attrelid = c.oid AND a.attnum > 0 "
                "AND NOT a.attisdropped) = 1 "
                "AND EXISTS (SELECT 1 FROM pg_attribute a "
                "WHERE a.attrelid = c.oid AND a.attname='retired_0018' "
                "AND a.atttypid = 'boolean'::regtype::oid AND a.attnotnull)"
            ),
            {"n": _MARKER},
        ).scalar()
    )
    return state


def _named_objects(bind) -> set[str]:
    """Every public-schema object carrying a 0018 name, identified or not.

    Exact identification (_machinery_state) answers "is this the object
    0018 created?". This scan answers "does anything with a 0018 name
    exist at all?". An object that carries the name but fails exact
    identification is malformed machinery — possibly live (a trigger
    with a WHEN clause still fires) — and must fail closed, never read
    as absent (Q27-R18).
    """
    named: set[str] = set()
    rows = bind.execute(
        sa.text(
            "SELECT 'column:is_eligible' FROM pg_attribute a "
            "JOIN pg_class c ON c.oid = a.attrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname='public' AND c.relname='job' "
            "AND a.attname='is_eligible' AND NOT a.attisdropped "
            "UNION ALL "
            "SELECT 'trigger:' || t.tgname FROM pg_trigger t "
            "JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE NOT t.tgisinternal AND n.nspname='public' "
            "AND t.tgname IN ('trg_job_occurrence_eligibility',"
            "'trg_source_eligibility') "
            "UNION ALL "
            "SELECT 'function:' || p.proname FROM pg_proc p "
            "JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname='public' "
            "AND p.proname IN ('maintain_job_eligibility',"
            "'maintain_job_eligibility_on_source',"
            "'compute_job_eligibility') "
            "UNION ALL "
            "SELECT 'index:job_eligible_open_canonical' FROM pg_class i "
            "JOIN pg_namespace n ON n.oid = i.relnamespace "
            "WHERE n.nspname='public' AND i.relname='job_eligible_open_canonical' "
            "AND i.relkind IN ('i', 'I')"
        )
    ).all()
    named.update(r[0] for r in rows)
    # Duplicates under one name are also unrecognized: exact
    # identification finds the genuine object, but a second trigger
    # with the same name on another relation, or an extra function
    # overload, would survive the schema-qualified drops below and
    # stay live. Count by name and flag any surplus (Q27-R18/R20).
    dup_rows = bind.execute(
        sa.text(
            "SELECT 'trigger:' || t.tgname || chr(58) || 'duplicate' "
            "FROM pg_trigger t "
            "JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE NOT t.tgisinternal AND n.nspname='public' "
            "AND t.tgname IN ('trg_job_occurrence_eligibility',"
            "'trg_source_eligibility') "
            "GROUP BY t.tgname HAVING count(*) > 1 "
            "UNION ALL "
            "SELECT 'function:' || p.proname || chr(58) || 'overload' "
            "FROM pg_proc p "
            "JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname='public' "
            "AND p.proname IN ('maintain_job_eligibility',"
            "'maintain_job_eligibility_on_source',"
            "'compute_job_eligibility') "
            "GROUP BY p.proname HAVING count(*) > 1"
        )
    ).all()
    named.update(r[0] for r in dup_rows)
    return named


def _wrong_schema_machinery(bind) -> list[str]:
    """0018-named objects outside the public schema.

    0018 created its machinery unqualified, landing in the first schema
    of the migration search_path (public in every supported setup).
    Same-named objects elsewhere are ambiguous: fail closed instead of
    silently no-oping past possibly-live defective triggers.
    """
    rows = bind.execute(
        sa.text(
            "SELECT 'trigger:' || t.tgname || '@' || n.nspname "
            "FROM pg_trigger t "
            "JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE NOT t.tgisinternal AND n.nspname <> 'public' "
            "AND t.tgname IN ('trg_job_occurrence_eligibility',"
            "'trg_source_eligibility') "
            "UNION ALL "
            "SELECT 'function:' || p.proname || '@' || n.nspname "
            "FROM pg_proc p "
            "JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname NOT IN ('public', 'pg_catalog',"
            "'information_schema') "
            "AND p.proname IN ('maintain_job_eligibility',"
            "'maintain_job_eligibility_on_source',"
            "'compute_job_eligibility') "
            "UNION ALL "
            "SELECT 'index:' || i.relname || '@' || n.nspname "
            "FROM pg_class i "
            "JOIN pg_namespace n ON n.oid = i.relnamespace "
            "WHERE i.relkind = 'i' AND n.nspname <> 'public' "
            "AND i.relname = 'job_eligible_open_canonical' "
            "UNION ALL "
            "SELECT 'column:is_eligible@' || n.nspname "
            "FROM pg_attribute a "
            "JOIN pg_class c ON c.oid = a.attrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relname = 'job' AND a.attname = 'is_eligible' "
            "AND n.nspname <> 'public'"
        )
    ).all()
    return sorted(r[0] for r in rows)


def upgrade() -> None:
    bind = op.get_bind()
    # Revision-set guard: this migration is defined only from the 0019
    # lineage. Any other stamped set (0018 head, multiple heads,
    # unknown revisions) is a supervised-repair state, not an upgrade.
    version_table = bind.execute(
        sa.text(
            "SELECT 1 FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname='public' AND c.relname='alembic_version' "
            "AND c.relkind = 'r'"
        )
    ).scalar()
    revisions = (
        sorted(
            r[0]
            for r in bind.execute(
                sa.text("SELECT version_num FROM public.alembic_version")
            ).all()
        )
        if version_table
        else []
    )
    # An absent/empty version table means this same run is building the
    # lineage sequentially (fresh database); the exact-0019-index check
    # below then proves 0019 just ran. A populated table must show
    # exactly the 0019 lineage.
    if revisions not in ([], ["0019_combined_filter_index"]):
        raise RuntimeError(
            "0020 upgrade requires the applied revision set to be exactly "
            f"{{0019_combined_filter_index}}; found {revisions}. "
            "Reconcile the branch state under supervision (see the "
            "hosted migration checklist) instead of upgrading blindly."
        )
    # The 0019 index must exist with its exact definition and be valid,
    # ready and live; its absence (or an invalid leftover) means the
    # 0019 lineage claim is false.
    if not bind.execute(
        sa.text(
            "SELECT 1 FROM pg_class i "
            "JOIN pg_namespace n ON n.oid = i.relnamespace "
            "JOIN pg_index ix ON ix.indexrelid = i.oid "
            "WHERE n.nspname='public' AND i.relname='job_remote_type_sort' "
            "AND pg_get_indexdef(i.oid) = :def "
            "AND ix.indisvalid AND ix.indisready AND ix.indislive"
        ),
        {"def": _INDEX_0019_DEF},
    ).scalar():
        raise RuntimeError(
            "0019 index job_remote_type_sort is missing or has an "
            "unexpected definition; refusing to treat this database as "
            "the 0019 lineage. Inspect manually or restore the backup."
        )
    wrong_schema = _wrong_schema_machinery(bind)
    if wrong_schema:
        raise RuntimeError(
            "0018-named objects exist outside the public schema "
            f"({wrong_schema}); refusing to proceed on an ambiguous "
            "schema. Inspect manually or restore the pre-upgrade backup."
        )
    state = _machinery_state(bind)
    machinery = {
        k: v
        for k, v in state.items()
        if not k.startswith("marker:") and not k.startswith("marker_shape:")
    }
    marker = state[f"marker:{_MARKER}"]
    present = sorted(k for k, v in machinery.items() if v)
    missing = sorted(k for k, v in machinery.items() if not v)
    # Name-presence guard (Q27-R18): an object carrying a 0018 name that
    # fails exact identification is malformed machinery, not absent
    # machinery. Without this, a complete-but-altered machinery set
    # (e.g. triggers with WHEN clauses, replaced function bodies) would
    # read as "never existed" and this migration would silently no-op
    # past live defective triggers.
    named = _named_objects(bind)
    unrecognized = sorted(named - set(present))
    if unrecognized:
        raise RuntimeError(
            "Objects carrying 0018 names exist but do not match the exact "
            f"0018 definitions ({unrecognized}); refusing to classify "
            "malformed machinery as absent. Inspect manually or restore "
            "the pre-upgrade backup."
        )
    # An empty revision set is only legitimate while this same run is
    # building the lineage sequentially, where 0018 machinery cannot
    # exist. Machinery with no stamped revision means the version table
    # was tampered with; refuse.
    if not revisions and named:
        raise RuntimeError(
            "0018 machinery is present but the applied revision set is "
            "empty; the version table does not describe this schema. "
            "Reconcile under supervision instead of upgrading blindly."
        )

    if marker and not state[f"marker_shape:{_MARKER}"]:
        raise RuntimeError(
            f"0020 marker {_MARKER} exists but is not a base table with "
            "exactly one retired_0018 boolean NOT NULL column; refusing "
            "to proceed on an unrecognized schema. Inspect manually or "
            "restore the pre-upgrade backup."
        )
    if marker and present:
        raise RuntimeError(
            "0020 retirement marker exists but 0018 machinery is present "
            f"({present}); refusing to proceed on an inconsistent schema. "
            "Restore the pre-upgrade backup or inspect manually."
        )
    if marker:
        rows = bind.execute(
            sa.text("SELECT retired_0018 FROM public._migration_0020_state")
        ).all()
        if len(rows) != 1 or rows[0][0] is not True:
            raise RuntimeError(
                f"0020 marker table {_MARKER} has unexpected contents "
                f"({rows!r}); refusing to proceed."
            )
        return  # Retirement already recorded; nothing left to drop.
    if not present:
        return  # 0019 lineage: 0018 machinery never existed here.
    if missing:
        raise RuntimeError(
            "Partial 0018 machinery detected; refusing to claim cleanup. "
            f"Present: {present}. Missing: {missing}. "
            "Inspect the schema manually and restore from backup if needed."
        )

    # Complete machinery: retire it and record the fact. Objects were
    # identified by relation/signature above, so these schema-qualified
    # drops can only hit the verified 0018 artifacts.
    op.execute("DROP TRIGGER trg_source_eligibility ON public.source")
    op.execute("DROP TRIGGER trg_job_occurrence_eligibility ON public.job_occurrence")
    op.execute("DROP FUNCTION public.maintain_job_eligibility_on_source()")
    op.execute("DROP FUNCTION public.maintain_job_eligibility()")
    op.execute("DROP FUNCTION public.compute_job_eligibility(uuid)")
    op.execute(f"DROP INDEX public.{_INDEX}")
    # Schema-qualified throughout (Q27-R19): an unqualified marker or
    # column drop would resolve through the migration session's
    # search_path and could create/drop objects in the wrong schema.
    op.drop_column("job", "is_eligible", schema="public")
    op.execute(
        "CREATE TABLE public._migration_0020_state (retired_0018 boolean NOT NULL)"
    )
    op.execute("INSERT INTO public._migration_0020_state VALUES (true)")


def downgrade() -> None:
    bind = op.get_bind()
    state = _machinery_state(bind)
    if not state[f"marker:{_MARKER}"]:
        return  # No retirement happened on this database; schema is 0019's.
    raise RuntimeError(
        "0020 retirement of experimental 0018 is irreversible: downgrading "
        "would recreate defective eligibility triggers. Restore the "
        "pre-upgrade backup to return to the 0018 schema."
    )
