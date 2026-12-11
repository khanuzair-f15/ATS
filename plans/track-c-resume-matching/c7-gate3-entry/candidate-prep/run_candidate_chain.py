"""Track C candidate-prep: renumber dry-run vs E candidate @78f52bdb.

Candidate tree: ~/workspace/jobindex-q22/repo-integration-candidate
(local 5f93b86 == remote 78f52bdbdab316cf4689c7ebcb887c99a5bffb06,
branch integration-candidate-2026-12-10; snapshot ancestry differs,
contents are the preserved candidate).

Scratch A = candidate migrations as-is (C already renumbered
0043/0044/0045 onto F head 0042_f06_mf1_publication_policy, plus
candidate-side REVOKE/role-guard hardening).
Scratch B = candidate chain with the three C files regenerated from
the Track C worktree (0033/0034/0035) by pure renumbering onto the
candidate F head. A-vs-B schema parity isolates exactly the
candidate hardening delta; structural parity must be 0-diff.

Per engine (disposable PG16 port 55621 / PG17 port 55622):
explicit-revision upgrade of A step-by-step (0018 never applied),
upgrade of B to head, catalog parity A vs B, downgrade A to the F
head, re-upgrade A, parity vs first A dump.

Usage: venv python run_candidate_chain.py [--engine 16|17|both]
Writes chain_results_pg<engine>.json + parity dumps next to this file.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
WT = ENTRY.parents[2]
Q22 = WT.parents[1]
CAND = Q22 / "repo-integration-candidate"
SCRATCH = Q22 / "candprep-scratch"
VENV_PY = Q22 / "venv/bin/python"
BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
       17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
PORTS = {16: 55621, 17: 55622}  # final-assembly ports (was 55601/55602)

RENUMBER = [  # (C worktree file, candidate file, old id, new id)
    ("0033_c_skill_dictionary.py", "0043_c_skill_dictionary.py",
     "0033_c_skill_dictionary", "0043_c_skill_dictionary"),
    ("0034_c_skill_evidence.py", "0044_c_skill_evidence.py",
     "0034_c_skill_evidence", "0044_c_skill_evidence"),
    ("0035_c_epoch_suspect_atomicity.py", "0045_c_epoch_suspect_atomicity.py",
     "0035_c_epoch_suspect_atomicity", "0045_c_epoch_suspect_atomicity"),
    # B-CAND-01 route (b) fix (C worktree 0036 -> candidate 0046).
    ("0036_c_singleton_self_canonical.py", "0046_c_singleton_self_canonical.py",
     "0036_c_singleton_self_canonical", "0046_c_singleton_self_canonical"),
    # Epoch manager (C worktree 0037 -> candidate 0047; renumbered
    # from 0036 at final assembly 2026-12-11).
    ("0037_c_epoch_manager.py", "0047_c_epoch_manager.py",
     "0037_c_epoch_manager", "0047_c_epoch_manager"),
]
F_OLD, F_NEW = "f06_mf1_publication_policy", "0042_f06_mf1_publication_policy"


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print(r.stdout[-3000:]); print(r.stderr[-3000:])
        raise SystemExit(f"FAILED: {' '.join(map(str, cmd))}")
    return r


def server_cmd(engine, *args):
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    return ["runuser", "-u", "postgres", "--", "env", f"LD_LIBRARY_PATH={lib}",
            str(BIN[engine] / args[0]), *args[1:]]


def psql(engine, db, sql):
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    r = run(["runuser", "-u", "postgres", "--", "env", f"LD_LIBRARY_PATH={lib}",
             str(BIN[16] / "psql"), "-h", "127.0.0.1", "-p", str(PORTS[engine]),
             "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1", "-At",
             "-c", sql])
    return r.stdout.strip()


def parse_chain(verdir: Path) -> list[str]:
    downs = {}
    for f in verdir.glob("*.py"):
        t = f.read_text()
        m = re.search(r'^revision[^=\n]*=\s*"([^"]+)"', t, re.M)
        d = re.search(r'^down_revision[^=\n]*=\s*(?:"([^"]+)"|None)', t, re.M)
        if m:
            downs[m.group(1)] = d.group(1) if d and d.group(1) else None
    # Linear walk from the single non-0018 head backwards.
    heads = set(downs) - {d for d in downs.values() if d}
    assert heads == {"0018_task_e_eligibility_flag", "0047_c_epoch_manager"}, heads
    chain, cur = [], "0047_c_epoch_manager"
    while cur is not None:
        chain.append(cur)
        cur = downs[cur]
    chain.reverse()
    assert "0018_task_e_eligibility_flag" not in chain
    return chain


def build_trees() -> tuple[Path, Path, list[str]]:
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    trees = {}
    for name in ("A", "B"):
        tree = SCRATCH / f"tree{name}"
        (tree / "migrations").mkdir(parents=True)
        shutil.copy(CAND / "alembic.ini", tree / "alembic.ini")
        shutil.copy(CAND / "migrations/env.py", tree / "migrations/env.py")
        shutil.copy(CAND / "migrations/script.py.mako",
                    tree / "migrations/script.py.mako")
        shutil.copytree(CAND / "migrations/versions",
                        tree / "migrations/versions",
                        ignore=shutil.ignore_patterns("__pycache__"))
        trees[name] = tree
    # B: regenerate C files from the C worktree by pure renumbering.
    cver = WT / "migrations/versions"
    for old_f, new_f, old_id, new_id in RENUMBER:
        text = (cver / old_f).read_text()
        for o, n in [(F_OLD, F_NEW)] + [(r[2], r[3]) for r in RENUMBER]:
            text = text.replace(f'"{o}"', f'"{n}"')
        (trees["B"] / "migrations/versions" / new_f).write_text(text)
    chain = parse_chain(trees["A"] / "migrations/versions")
    assert parse_chain(trees["B"] / "migrations/versions") == chain
    return trees["A"], trees["B"], chain


def alembic(tree, engine, db, *args):
    env = dict(os.environ)
    env["JOBINDEX_DATABASE_URL"] = (
        f"postgresql+asyncpg://postgres@127.0.0.1:{PORTS[engine]}/{db}")
    env["PYTHONPATH"] = str(CAND / "src")
    return run([str(VENV_PY), "-m", "alembic", "-c",
                str(tree / "alembic.ini"), *args], env=env, cwd=str(tree)).stdout


def applied(engine, db):
    return [x for x in psql(engine, db,
            "SELECT version_num FROM alembic_version").splitlines() if x]


CATALOG_SQL = """
SELECT 'TABLE '||tablename FROM pg_tables WHERE schemaname='public'
UNION ALL SELECT 'COL '||table_name||'.'||column_name||' '||data_type||
  ' null='||is_nullable||' def='||coalesce(column_default,'-')
  FROM information_schema.columns WHERE table_schema='public'
UNION ALL SELECT 'CON '||conrelid::regclass::text||' '||conname||' '||
  pg_get_constraintdef(oid) FROM pg_constraint
  WHERE connamespace='public'::regnamespace
UNION ALL SELECT 'IDX '||indexdef FROM pg_indexes WHERE schemaname='public'
UNION ALL SELECT 'FN '||p.proname||'('||pg_get_function_identity_arguments(p.oid)||
  ') secdef='||p.prosecdef||' body='||md5(p.prosrc)
  FROM pg_proc p WHERE p.pronamespace='public'::regnamespace
UNION ALL SELECT 'TRG '||tgrelid::regclass::text||' '||tgname||' en='||tgenabled::text||
  ' '||pg_get_triggerdef(oid) FROM pg_trigger WHERE NOT tgisinternal
UNION ALL SELECT 'VIEW '||viewname||' '||md5(definition)
  FROM pg_views WHERE schemaname='public'
UNION ALL SELECT 'SEQ '||sequence_name FROM information_schema.sequences
  WHERE sequence_schema='public'
ORDER BY 1
"""

ACL_SQL = """
SELECT 'FNACL '||p.proname||' '||coalesce(p.proacl::text,'DEFAULT')
  FROM pg_proc p WHERE p.pronamespace='public'::regnamespace
UNION ALL SELECT 'TBLACL '||relname||' '||coalesce(relacl::text,'DEFAULT')
  FROM pg_class WHERE relnamespace='public'::regnamespace AND relkind='r'
ORDER BY 1
"""


def catalog(engine, db, sql):
    return psql(engine, db, sql)


def cluster(engine, action):
    data = SCRATCH / f"pg{engine}"
    if action == "init":
        shutil.rmtree(data, ignore_errors=True)
        data.mkdir(parents=True)
        run(["chown", "-R", "postgres:postgres", str(SCRATCH)])
        run(server_cmd(engine, "initdb", "-D", str(data), "-U", "postgres",
                       "--auth=trust", "-E", "UTF8"))
        run(server_cmd(engine, "pg_ctl", "-D", str(data), "-l",
                       str(data / "log"), "-o",
                       f"-p {PORTS[engine]} -h 127.0.0.1 -k /tmp", "start"))
    else:
        subprocess.run(server_cmd(engine, "pg_ctl", "-D", str(data),
                                  "-m", "immediate", "stop"),
                       capture_output=True)


ROLES = ("CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
         "CREATE ROLE service_role NOLOGIN; CREATE ROLE search_reader NOLOGIN; "
         "CREATE ROLE search_limiter NOLOGIN")


def run_engine(tree_a, tree_b, chain, engine):
    res = {"engine": engine, "chain": chain, "steps": []}
    cluster(engine, "init")
    try:
        psql(engine, "postgres", ROLES)  # cluster-global, once
        for db in ("cand_a", "cand_b"):
            psql(engine, "postgres", f"CREATE DATABASE {db}")
        for rev in chain:
            alembic(tree_a, engine, "cand_a", "upgrade", rev)
            got = applied(engine, "cand_a")
            assert got == [rev], f"A after {rev}: {got}"
            res["steps"].append({"upgrade": rev, "ok": True})
        print(f"[{engine}] A upgrade to {chain[-1]} OK ({len(chain)} steps)")
        alembic(tree_b, engine, "cand_b", "upgrade", chain[-1])
        assert applied(engine, "cand_b") == [chain[-1]]
        print(f"[{engine}] B upgrade to {chain[-1]} OK")
        cat_a, cat_b = catalog(engine, "cand_a", CATALOG_SQL), catalog(engine, "cand_b", CATALOG_SQL)
        acl_a, acl_b = catalog(engine, "cand_a", ACL_SQL), catalog(engine, "cand_b", ACL_SQL)
        (HERE / f"catalog_a_pg{engine}.txt").write_text(cat_a)
        (HERE / f"catalog_b_pg{engine}.txt").write_text(cat_b)
        res["structural_parity_AB"] = "0-diff" if cat_a == cat_b else "DIFF"
        res["acl_parity_AB"] = "0-diff" if acl_a == acl_b else "DIFF (candidate REVOKE hardening)"
        if cat_a != cat_b:
            sa, sb = set(cat_a.splitlines()), set(cat_b.splitlines())
            res["structural_only_A"] = sorted(sa - sb)[:20]
            res["structural_only_B"] = sorted(sb - sa)[:20]
        print(f"[{engine}] parity A/B structural={res['structural_parity_AB']} acl={res['acl_parity_AB']}")
        # Cycle A: downgrade to F head, re-upgrade, parity vs first dump.
        alembic(tree_a, engine, "cand_a", "downgrade", "0042_f06_mf1_publication_policy")
        assert applied(engine, "cand_a") == ["0042_f06_mf1_publication_policy"]
        n = psql(engine, "cand_a",
                 "SELECT count(*) FROM pg_tables WHERE tablename LIKE 'skill_%'")
        assert n == "0", n
        alembic(tree_a, engine, "cand_a", "upgrade", chain[-1])
        assert applied(engine, "cand_a") == [chain[-1]]
        cat_a2 = catalog(engine, "cand_a", CATALOG_SQL)
        res["cycle_parity_A"] = "0-diff" if cat_a2 == cat_a else "DIFF"
        print(f"[{engine}] A downgrade->0042->re-upgrade OK, cycle parity={res['cycle_parity_A']}")
        res["verdict"] = ("PASS" if res["structural_parity_AB"] == "0-diff"
                          and res["cycle_parity_A"] == "0-diff" else "FAIL")
    finally:
        cluster(engine, "stop")
    (HERE / f"chain_results_pg{engine}.json").write_text(json.dumps(res, indent=1))
    return res


def main():
    engines = [16, 17]
    if "--engine" in sys.argv:
        engines = [int(sys.argv[sys.argv.index("--engine") + 1])]
    tree_a, tree_b, chain = build_trees()
    print(f"chain ({len(chain)}): {' -> '.join(chain[-8:])}")
    for e in engines:
        r = run_engine(tree_a, tree_b, chain, e)
        print(f"PG{e}: {r['verdict']}")


if __name__ == "__main__":
    main()
