"""Build integrated Gate C schema DBs (E 0025+0026 + B 0026/0027/0029).

Renumbering record (test-only; B worktrees untouched):
- E migrations 0001..0026 copied verbatim from this worktree
  (0026_fetch_run_deferred_overflow, Decision-4 Task 5, chains on
  0025_storage_retention; the integrated ORM requires its column).
- B 0026_limiter copied from track-b-wal-opt (B14 tree, preserved
  4bf5cd04; blob 7e903ff6 verified vs remote);
  down_revision patched in the COPY only: "0024_s7_coverage" ->
  "0026_fetch_run_deferred_overflow" (file 15 required change 1,
  updated for E's Decision-4 0026 taking the slot after 0025 —
  file 24 §8 allocation recommendation).
- B 0027_enrichment copied verbatim (down_revision 0026_limiter).
- B14 WAL trim: preserved as 0029_limiter_wal_opt (remote blob
  e56c8481; = local 0028 file with only revision/down_revision
  renumbered, diff-verified). COPY patches revision ->
  "0029_limiter_wal_opt", down_revision stays "0027_enrichment"
  (provisional test chain 0024->0025->0026_fetch_run_deferred_overflow
  ->0026_limiter->0027->0029; remote
  down_revision 0028_cluster_canonical_fix belongs to the full
  integration chain).
- Roles anon/authenticated/search_reader/search_limiter pre-created
  (0027 REVOKE is unconditional; 0025/0026 revokes are role-guarded).
Explicit-revision upgrades only (bare `upgrade head` forbidden);
downgrade/re-upgrade cycle + RLS/revoke parity verified per build.

Usage: python tests/db/gatec_schema_fixture.py
Creates e_gatec_pg16 (:55436) and e_gatec_pg17 (:55437).
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys

E = pathlib.Path(__file__).resolve().parents[2]
B = pathlib.Path.home() / "workspace/jobindex-q22/worktrees/track-b-wal-opt"
WORK = pathlib.Path("/tmp/gatec-migrations")


def build_dir() -> pathlib.Path:
    if WORK.exists():
        shutil.rmtree(WORK)
    shutil.copytree(E / "migrations", WORK)
    for name in ("0026_limiter.py", "0027_enrichment.py"):
        shutil.copy(B / "migrations/versions" / name, WORK / "versions" / name)
    shutil.copy(B / "migrations/versions/0028_limiter_wal_opt.py",
                WORK / "versions/0029_limiter_wal_opt.py")
    p = WORK / "versions/0026_limiter.py"
    s = p.read_text()
    assert 'down_revision = "0024_s7_coverage"' in s
    p.write_text(s.replace('down_revision = "0024_s7_coverage"',
                           'down_revision = "0026_fetch_run_deferred_overflow"'))
    p29 = WORK / "versions/0029_limiter_wal_opt.py"
    s29 = p29.read_text()
    assert 'revision = "0028_limiter_wal_opt"' in s29
    p29.write_text(s29.replace('revision = "0028_limiter_wal_opt"',
                               'revision = "0029_limiter_wal_opt"'))
    ini = pathlib.Path("/tmp/gatec-alembic.ini")
    ini.write_text(
        "[alembic]\n"
        f"script_location = {WORK}\n"
        f"prepend_sys_path = {E / 'src'}\n"
        "path_separator = os\nsqlalchemy.url =\n\n"
        "[loggers]\nkeys = root,sqlalchemy,alembic\n\n"
        "[handlers]\nkeys = console\n\n[formatters]\nkeys = generic\n\n"
        "[logger_root]\nlevel = WARNING\nhandlers = console\nqualname =\n\n"
        "[logger_sqlalchemy]\nlevel = WARNING\nhandlers = console\nqualname = sqlalchemy.engine\n\n"
        "[logger_alembic]\nlevel = INFO\nhandlers = console\nqualname = alembic\n\n"
        "[handler_console]\nclass = StreamHandler\nargs = (sys.stderr,)\nlevel = NOTSET\nformatter = generic\n\n"
        "[formatter_generic]\nformat = %(levelname)-5.5s [%(name)s] %(message)s\ndatefmt = %H:%M:%S\n"
    )
    return ini


def psql(port: int, db: str, sql: str) -> str:
    env = dict(os.environ)
    # PG16 psql speaks to both clusters (PG17 psql/libpq pair mismatches).
    env["LD_LIBRARY_PATH"] = str(
        pathlib.Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    )
    exe = str(pathlib.Path.home()
              / "workspace/pg16root/usr/lib/postgresql/16/bin/psql")
    r = subprocess.run(
        [exe, "-h", "127.0.0.1", "-p", str(port), "-U", "jobindex",
         "-d", db, "-v", "ON_ERROR_STOP=1", "-tc", sql],
        capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise SystemExit(f"psql {port}/{db} failed: {r.stderr}")
    return r.stdout.strip()


def alembic(ini: pathlib.Path, url: str, *args: str) -> None:
    env = dict(os.environ)
    env["JOBINDEX_DATABASE_URL"] = url
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    env["PYTHONPATH"] = str(E / "src")
    r = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ini), *args],
        capture_output=True, text=True, env=env, cwd=str(E))
    print("  alembic", " ".join(args), "->", r.returncode)
    if r.returncode != 0:
        print((r.stdout + r.stderr)[-2000:])
        raise SystemExit("alembic failed")


ROLES = ("DO $$ BEGIN "
         "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF; "
         "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF; "
         "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='search_reader') THEN CREATE ROLE search_reader NOLOGIN; END IF; "
         "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='search_limiter') THEN CREATE ROLE search_limiter NOLOGIN; END IF; "
         "END $$;")


def build(port: int, db: str, ini: pathlib.Path) -> None:
    print(f"=== port {port} db {db} ===")
    psql(port, "postgres", f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
    psql(port, "postgres", f"CREATE DATABASE {db}")
    psql(port, db, ROLES)
    url = f"postgresql+asyncpg://jobindex@127.0.0.1:{port}/{db}"
    for rev in ("0024_s7_coverage", "0025_storage_retention",
                "0026_fetch_run_deferred_overflow", "0026_limiter",
                "0027_enrichment", "0029_limiter_wal_opt"):
        alembic(ini, url, "upgrade", rev)
    print(" current:", psql(port, db, "SELECT version_num FROM alembic_version"))
    alembic(ini, url, "downgrade", "0024_s7_coverage")
    print(" after downgrade:", psql(port, db, "SELECT version_num FROM alembic_version"),
          "| rate_domain exists:",
          psql(port, db, "SELECT to_regclass('public.rate_domain') IS NOT NULL"))
    for rev in ("0025_storage_retention", "0026_fetch_run_deferred_overflow",
                "0026_limiter", "0027_enrichment", "0029_limiter_wal_opt"):
        alembic(ini, url, "upgrade", rev)
    print(" after re-upgrade:", psql(port, db, "SELECT version_num FROM alembic_version"))


def parity(port: int, db: str) -> None:
    print(f"--- parity {db} :{port} ---")
    q = ("SELECT relname || ' rls=' || relrowsecurity FROM pg_class "
         "WHERE relnamespace='public'::regnamespace AND relname IN "
         "('rate_domain','rate_reservation','rate_waiter','job_enrichment',"
         "'storage_budget_state','storage_admission_reservation','job_tombstone') "
         "ORDER BY relname")
    print(psql(port, db, q))
    q2 = ("SELECT count(*) FROM pg_policies WHERE schemaname='public' AND tablename IN "
          "('rate_domain','rate_reservation','rate_waiter','job_enrichment')")
    print(" policies on B tables (expect 0):", psql(port, db, q2))
    for role in ("anon", "authenticated", "search_reader", "search_limiter"):
        q3 = (f"SELECT has_table_privilege('{role}','public.rate_domain','SELECT'), "
              f"has_table_privilege('{role}','public.rate_reservation','INSERT'), "
              f"has_table_privilege('{role}','public.job_enrichment','SELECT'), "
              f"has_table_privilege('{role}','public.job_tombstone','SELECT')")
        print(f" {role} privileges (expect f|f|f|f):", psql(port, db, q3))


if __name__ == "__main__":
    ini = build_dir()
    build(55436, "e_gatec_pg16", ini)
    build(55437, "e_gatec_pg17", ini)
    parity(55436, "e_gatec_pg16")
    parity(55437, "e_gatec_pg17")
    print("SCHEMA BUILD OK")
