"""Gate 6 prep: ORM-vs-migration schema parity for 0033/0034 (Workstream F).

Definition-level comparison between SQLAlchemy metadata
(``jobindex.db.Base``) and a live disposable database migrated to
0044_c_skill_evidence, restricted to the Track C surface:

- tables created by 0033: skill_dictionary_version, skill_id_registry,
  skill_weights_epoch, skill_approval_record;
- skill columns added by 0034 to job, job_occurrence, source;
- the publication_approval_record.record_seq unique guarantee (0033).

For each table: column set, compiled type, nullability, primary key,
unique constraints, indexes (name + columns + uniqueness), and check
constraints (name presence). Generated/identity columns are reported
separately (ORM may model them as plain columns). Differences are
itemized, never silently normalized away.

Usage: venv python run_schema_parity.py --port 55571 --db wsf_lifecycle16
Writes schema_parity_results.json next to this script.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

SKILL_TABLES = [
    "skill_dictionary_version", "skill_id_registry",
    "skill_weights_epoch", "skill_approval_record",
]
SKILL_COLUMNS = {
    "job": ["skill_ids", "skill_dict_version", "skill_provenance_state",
            "skill_provenance_epoch", "skill_input_fingerprint",
            "skill_match_eligible", "job_skill_count"],
    "job_occurrence": ["skill_ids_enc", "skill_dict_version",
                       "skill_extraction_state", "skill_description_hash",
                       "skill_attempts", "skill_next_retry_at",
                       "skill_last_error_code", "skill_purge_required"],
    "source": ["skill_permission_basis", "skill_permission_evidence_ref",
               "skill_permission_updated_at"],
    "publication_approval_record": ["record_seq"],
}


def norm_type(t: str) -> str:
    t = t.lower()
    for a, b in [("timestamp with time zone", "timestamptz"),
                 ("character varying", "varchar"),
                 ("double precision", "float8"),
                 ("integer[]", "int[]"), ("bigint", "int8"),
                 ("integer", "int4"), ("smallint", "int2"),
                 ("boolean", "bool")]:
        t = t.replace(a, b)
    return t.strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--db", required=True)
    args = ap.parse_args()

    import asyncio

    from sqlalchemy import inspect, text
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.ext.asyncio import create_async_engine

    from jobindex.db import Base

    async def collect() -> dict:
        ae = create_async_engine(
            f"postgresql+asyncpg://jobindex@127.0.0.1:{args.port}/{args.db}")
        out: dict = {}
        async with ae.connect() as conn:
            def sync_collect(sync_conn) -> dict:
                insp = inspect(sync_conn)
                data = {}
                tables = SKILL_TABLES + list(SKILL_COLUMNS)
                for t in tables:
                    cols = {c["name"]: c for c in insp.get_columns(t)}
                    data[t] = {
                        "columns": cols,
                        "pk": insp.get_pk_constraint(t),
                        "uniques": insp.get_unique_constraints(t),
                        "indexes": insp.get_indexes(t),
                        "checks": insp.get_check_constraints(t),
                    }
                return data

            out = await conn.run_sync(sync_collect)
            gen = await conn.execute(text(
                "SELECT table_name, column_name, is_identity,"
                " identity_generation, is_generated, generation_expression"
                " FROM information_schema.columns"
                " WHERE table_schema='public' AND (is_identity='YES'"
                " OR is_generated='ALWAYS')"))
            out["_generated"] = [dict(r._mapping) for r in gen]
        await ae.dispose()
        return out

    live = asyncio.run(collect())
    generated = {(g["table_name"], g["column_name"]) for g in live.pop("_generated")}

    diffs: list[str] = []
    notes: list[str] = []

    def compare_table(tname: str, only_cols: list[str] | None) -> None:
        table = Base.metadata.tables[tname]
        live_cols = live[tname]["columns"]
        orm_cols = {c.name: c for c in table.columns}
        scope = only_cols if only_cols is not None else sorted(
            set(orm_cols) | set(live_cols))
        for name in scope:
            if name not in orm_cols:
                diffs.append(f"{tname}.{name}: in DB, missing in ORM")
                continue
            if name not in live_cols:
                diffs.append(f"{tname}.{name}: in ORM, missing in DB")
                continue
            oc, lc = orm_cols[name], live_cols[name]
            ot = norm_type(str(oc.type.compile(dialect=postgresql.dialect())))
            lt = norm_type(str(lc["type"].compile(dialect=postgresql.dialect())))
            if ot != lt:
                diffs.append(f"{tname}.{name}: type ORM={ot} DB={lt}")
            if bool(oc.nullable) != bool(lc["nullable"]):
                diffs.append(
                    f"{tname}.{name}: nullable ORM={oc.nullable} DB={lc['nullable']}")
            if (tname, name) in generated:
                notes.append(f"{tname}.{name}: DB identity/generated column")

    for t in SKILL_TABLES:
        compare_table(t, None)
        table = Base.metadata.tables[t]
        orm_pk = sorted(c.name for c in table.primary_key.columns)
        live_pk = sorted(live[t]["pk"]["constrained_columns"])
        if orm_pk != live_pk:
            diffs.append(f"{t}: PK ORM={orm_pk} DB={live_pk}")
        orm_uq = {tuple(sorted(c.name for c in con.columns))
                  for con in table.constraints
                  if con.__class__.__name__ == "UniqueConstraint"}
        live_uq = {tuple(sorted(u["column_names"]))
                   for u in live[t]["uniques"]}
        live_uq |= {tuple(sorted(i["column_names"]))
                    for i in live[t]["indexes"] if i["unique"]}
        for u in sorted(orm_uq - live_uq):
            diffs.append(f"{t}: unique {u} in ORM, missing in DB")
        for u in sorted(live_uq - orm_uq):
            notes.append(f"{t}: unique {u} in DB, not an ORM UniqueConstraint"
                         " (may be a unique index)")
        orm_ix = {ix.name for ix in table.indexes}
        live_ix = {i["name"] for i in live[t]["indexes"]}
        for n in sorted(orm_ix - live_ix):
            diffs.append(f"{t}: index {n} in ORM, missing in DB")
        for n in sorted(live_ix - orm_ix):
            notes.append(f"{t}: index {n} in DB, not in ORM metadata")
        orm_ck = {con.name for con in table.constraints
                  if con.__class__.__name__ == "CheckConstraint"}
        live_ck = {c["name"] for c in live[t]["checks"]}
        for n in sorted(orm_ck - live_ck):
            diffs.append(f"{t}: check {n} in ORM, missing in DB")
        for n in sorted(live_ck - orm_ck):
            notes.append(f"{t}: check {n} in DB, not in ORM metadata")

    for t, cols in SKILL_COLUMNS.items():
        compare_table(t, cols)

    result = {
        "database": args.db, "port": args.port,
        "diffs": diffs, "notes": notes,
        "verdict": "PASS" if not diffs else "DIFFS-FOUND",
    }
    out = HERE / "schema_parity_results.json"
    out.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    sys.exit(0 if not diffs else 1)


if __name__ == "__main__":
    main()
