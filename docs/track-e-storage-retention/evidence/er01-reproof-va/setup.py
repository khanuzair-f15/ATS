"""E-R01 VA re-proof DB setup without psql (libpq-free path).

Usage: setup.py <port>. Fresh DB, E chain to explicit 0026,
S11 skill components + VA delta applied via asyncpg.
"""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import asyncpg

PORT = int(sys.argv[1])
DB = "jobindex_er01_va_reproof"
REPO = Path.home() / "workspace/jobindex-q22/repo-ji02-storage"
C = Path.home() / ("workspace/jobindex-q22/worktrees/track-c-resume-matching-05/"
                   "plans/track-c-resume-matching/c7-gate3-entry")


async def main() -> None:
    admin = await asyncpg.connect(host="127.0.0.1", port=PORT,
                                  user="postgres", database="postgres")
    await admin.execute(f'DROP DATABASE IF EXISTS {DB}')
    await admin.execute(f'CREATE DATABASE {DB}')
    await admin.close()
    env = dict(os.environ)
    env.update({
        "JOBINDEX_DATABASE_URL": f"postgresql+asyncpg://postgres@127.0.0.1:{PORT}/{DB}",
        "JOBINDEX_SEARCH_DATABASE_URL":
            f"postgresql+asyncpg://search_reader:search_reader@127.0.0.1:{PORT}/{DB}",
        "JOBINDEX_SEARCH_CURSOR_SECRET": "test-secret",
        "NO_PROXY": "localhost,127.0.0.1",
        "PYTHONPATH": f"{REPO}:{REPO}/src",
    })
    subprocess.run(
        [str(Path.home() / "workspace/jobindex-q22/venv/bin/alembic"),
         "upgrade", "0026_fetch_run_deferred_overflow"],
        cwd=REPO, env=env, check=True, capture_output=True)
    def strip_meta(sql: str) -> str:
        return "\n".join(
            line for line in sql.splitlines()
            if not line.lstrip().startswith("\\"))

    s11 = (C / "s11/design/s11_schema.sql").read_text()
    section = strip_meta(
        s11[s11.index("CREATE TABLE public.skill_dictionary_version"):])
    va = strip_meta((C / "va/schema/va_schema_delta.sql").read_text())
    conn = await asyncpg.connect(host="127.0.0.1", port=PORT,
                                 user="postgres", database=DB)
    await conn.execute("CREATE EXTENSION IF NOT EXISTS intarray")
    await conn.execute(section)
    await conn.execute(va)
    rev = await conn.fetchval("SELECT version_num FROM alembic_version")
    enc = await conn.fetchval(
        "SELECT count(*) FROM information_schema.columns "
        "WHERE table_name='job_occurrence' AND column_name='skill_ids_enc'")
    await conn.close()
    print(f"setup ok port={PORT} revision={rev} skill_ids_enc={enc}")


if __name__ == "__main__":
    asyncio.run(main())
