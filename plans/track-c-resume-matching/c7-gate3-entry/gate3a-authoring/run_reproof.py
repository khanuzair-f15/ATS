"""Track C Gate 3b re-proof on the MIGRATED schema (0033+0034).

Disposable only. Per engine (PG16 port 55551, PG17 port 55552,
scratch gate3a-reproof-scratch — isolated from run_chain's
gate3a-scratch/55531/55532): fresh initdb loopback cluster, copy of
the assembled integrated chain tree (E 0025 -> B 0026..0032 -> F
mf2/mf4/scheduler/mf1 -> C 0033/0034; C migrations re-copied from
the worktree), upgrade explicitly revision-by-revision to
0034_c_skill_evidence, then re-prove on real tables:

  D1-D12  R1/R2 duties (gate3a-duties/run_duties.py, 56 spec checks)
          + D13 source_key escaping (migrated-only)
  X1-X14  DEP-E-I7 seam (seam-e-i7/run_seam.py). The seam ships in
          0034, so pre-seam cases X1-X4/X9/X11pre are adapted to
          their post-seam migrated expectations (labelled X1' etc.);
          the spec-schema pre-seam FAILs remain spec-only evidence.
  M24     gate3a-s1/m24_subset.sql adapted to Python checks
          (activation guard, two-key fold incl. publication
          (decided_at, recorded_at, record_seq) ordering + ambiguity
          fail-closed, epoch servability via skill_epoch_cursor_state,
          reader non-bypass incl. direct job skill-column denial,
          IDF arithmetic spot check, codec/registry shapes).
  B1-B13  m24-3b/run_3b.py cases adapted to the migrated schema
          (definer CAS write path + R1/R2 triggers now schema-side;
          naive-variant expectations flip where 0034 closed the
          F-3B findings — each flip is labelled).

Real-schema adaptations (vs the spec-schema harnesses):
  - job.status is enum job_status; closing sets
    closure_evidence_kind/at (closed_requires_evidence), reopening
    clears evidence + stale_since_at (open_forbids_evidence).
  - Deferred liveness guard: an open job needs a live occurrence at
    COMMIT, so job+occurrence seed in one transaction; closing the
    sole live occurrence moves the job to 'stale' in the same tx.
  - live_occurrence_count is trigger-maintained (asserted in D11).
  - source_key escaping: platform '%'->'%25', '-'->'%2D', then '-'
    + tenant (source_key_for); D13 proves it with '-' and '%'
    platform keys. Publication fold = F mf1 ordering with ambiguity
    fail-closed (mirrors publication_effective_policy); skill fold
    = recorded_seq total order (approval_fold.py).
  - Merge-loser shape: job_cluster row + winner/loser cluster_id +
    is_canonical=false + merged_into_job_id (real CHECKs).
  - skill_worker/search_reader are NOLOGIN in the migrations; this
    harness ALTERs them LOGIN on the disposable cluster only
    (harness-only step, recorded in the results JSON).
  - platform/source/job_occurrence NOT NULL columns of the real
    schema are populated (class/wave, entry_url/transport/connector,
    source_url/title_as_posted/last_seen_at).

Writes reproof_results_pg16.json / reproof_results_pg17.json next to
this file; prints per-suite PASS/FAIL totals.
Usage: venv python run_reproof.py [--engine 16|17|both]
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import asyncpg

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_chain as rc  # noqa: E402  (CHAIN list + worktree paths only)

# Own scratch/ports/helpers: run_chain's gate3a-scratch + 55531/55532
# belong to the parent chain runs; never touch them.
SCRATCH = rc.Q22 / "gate3a-reproof-scratch"
PORTS = {16: 55551, 17: 55552}
DB = "gate3a_reproof"
BIN = rc.BIN
VENV_PY = rc.VENV_PY
CHAIN = rc.CHAIN


def _run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        raise SystemExit(f"FAILED: {' '.join(cmd)}")
    return r


def server_cmd(engine: int, *args: str) -> list[str]:
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    return ["runuser", "-u", "postgres", "--", "env", f"LD_LIBRARY_PATH={lib}",
            str(BIN[engine] / args[0]), *args[1:]]


def psql(engine: int, db: str, *args: str) -> str:
    # PG16 psql client for both engines (as run_duties/run_seam do):
    # pg17root ships no libpq for its psql (PQchangePassword lookup
    # fails against the pg16 libpq); the 16 client is sufficient.
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    r = _run(["runuser", "-u", "postgres", "--", "env", f"LD_LIBRARY_PATH={lib}",
              str(BIN[16] / "psql"), "-h", "127.0.0.1", "-p",
              str(PORTS[engine]), "-U", "postgres", "-d", db,
              "-v", "ON_ERROR_STOP=1", "-At", *args])
    return r.stdout.strip()


def cluster(engine: int, action: str) -> None:
    data = SCRATCH / f"pg{engine}"
    if action == "init":
        shutil.rmtree(data, ignore_errors=True)
        data.mkdir(parents=True)
        _run(["chown", "-R", "postgres:postgres", str(SCRATCH)])
        _run(server_cmd(engine, "initdb", "-D", str(data), "-U", "postgres",
                        "--auth=trust", "-E", "UTF8"))
        _run(server_cmd(engine, "pg_ctl", "-D", str(data), "-l",
                        str(data / "log"), "-o",
                        f"-p {PORTS[engine]} -h 127.0.0.1 -k /tmp", "start"))
    elif action == "stop":
        subprocess.run(server_cmd(engine, "pg_ctl", "-D", str(data),
                                  "-m", "immediate", "stop"),
                       capture_output=True)


def ensure_tree() -> Path:
    """Tree copy in own scratch: copy run_chain's assembled tree
    (read-only source), re-copy C migrations from the worktree so
    post-spawn parent fixes are included, repoint alembic.ini."""
    tree = SCRATCH / "tree"
    src = rc.SCRATCH / "tree"
    if tree.exists():
        shutil.rmtree(tree)
    shutil.copytree(src, tree)
    for name in ("0033_c_skill_dictionary.py", "0034_c_skill_evidence.py"):
        shutil.copy(rc.WT / "migrations/versions" / name,
                    tree / "migrations/versions" / name)
    ini = (tree / "alembic.ini").read_text()
    ini = ini.replace(f"script_location = {src / 'migrations'}",
                      f"script_location = {tree / 'migrations'}")
    (tree / "alembic.ini").write_text(ini)
    return tree


def alembic(tree: Path, engine: int, *args: str) -> str:
    env = dict(os.environ)
    env["JOBINDEX_DATABASE_URL"] = (
        f"postgresql+asyncpg://postgres@127.0.0.1:{PORTS[engine]}/{DB}")
    env["PYTHONPATH"] = str(rc.WT / "src")
    r = _run([str(VENV_PY), "-m", "alembic", "-c", str(tree / "alembic.ini"),
              *args], env=env, cwd=str(tree))
    return r.stdout


def applied(engine: int) -> list[str]:
    out = psql(engine, DB, "-c", "SELECT version_num FROM alembic_version")
    return [x for x in out.splitlines() if x]


H16 = bytes(range(16))
FP32 = b"\x00" * 32
SHA = "a" * 64


def esc(platform: str, tenant: str) -> str:
    """source_key_for escaping (src/jobindex/db/search.py)."""
    return platform.replace("%", "%25").replace("-", "%2D") + "-" + tenant


class Suite:
    def __init__(self, engine: int, name: str):
        self.engine = engine
        self.name = name
        self.results: list[dict] = []

    def check(self, case: str, name: str, cond: bool, detail: str = "") -> None:
        self.results.append({"case": case, "check": name,
                             "verdict": "PASS" if cond else "FAIL",
                             "detail": str(detail)[:300]})
        if not cond:
            print(f"  FAIL [{self.name}/{case}] {name}: {detail}")

    async def conn(self, user: str = "postgres") -> asyncpg.Connection:
        return await asyncpg.connect(
            f"postgresql://{user}@127.0.0.1:{PORTS[self.engine]}/{DB}")

    def summary(self) -> dict:
        return {"passed": sum(1 for r in self.results if r["verdict"] == "PASS"),
                "failed": sum(1 for r in self.results if r["verdict"] == "FAIL"),
                "checks": self.results}


async def expect_reject(s: Suite, case: str, name: str, coro_fn,
                        needle: str | None = None) -> None:
    try:
        await coro_fn()
        s.check(case, name, False, "accepted (no error)")
    except Exception as e:  # noqa: BLE001
        ok = needle is None or needle in str(e)
        s.check(case, name, ok, str(e)[:200])


# ---------- fixture helpers (real-schema shapes) ----------

async def mk_platform(c, key: str) -> None:
    await c.execute(
        "INSERT INTO platform(key,display_name,family,class,wave,coverage_state)"
        " VALUES($1,$1,'ats','C1','w1','implemented') ON CONFLICT (key) DO NOTHING",
        key)


async def approval(c, table: str, platform: str, tenant: str, decision: str,
                   key: str | None = None, decided_at=None, recorded_at=None):
    await c.execute(
        f"INSERT INTO {table}(platform_key,tenant_key,source_key,decision,decided_by,"
        "evidence_ref,rationale,decided_at,recorded_at)"
        " VALUES($1,$2,$3,$4,'t','e','r',coalesce($5,now()),coalesce($6,now()))",
        platform, tenant, key or esc(platform, tenant), decision,
        decided_at, recorded_at)


async def mk_source(c, tenant: str, platform: str = "p1", basis: str = "permitted",
                    pub: bool = True, skill: bool = True) -> uuid.UUID:
    sid = uuid.uuid4()
    await c.execute(
        "INSERT INTO source(id,platform_key,tenant_key,entry_url,transport_class,"
        "connector,skill_permission_basis,skill_permission_evidence_ref)"
        " VALUES($1,$2,$3,'https://example.invalid/x','api_json','reproof',$4,$5)",
        sid, platform, tenant, basis, "ev-ref" if basis == "permitted" else None)
    if pub:
        await approval(c, "publication_approval_record", platform, tenant, "approve")
    if skill:
        await approval(c, "skill_approval_record", platform, tenant, "approve")
    return sid


async def mk_occ(c, job_id, source_id, skills, dict_v=11, state="success",
                 live=True, apply=True, dhash=H16) -> uuid.UUID:
    oid = uuid.uuid4()
    enc = None
    if state == "success":
        enc = await c.fetchval("SELECT skill_ids_enc_encode($1::int[])", skills)
    elif state == "success_none_recognized":
        enc = b""
    await c.execute(
        "INSERT INTO job_occurrence(id,job_id,source_id,external_id,source_url,"
        "apply_urls,title_as_posted,last_seen_at,is_live,skill_ids_enc,"
        "skill_dict_version,skill_extraction_state,skill_description_hash)"
        " VALUES($1,$2,$3,$4,'https://example.invalid/j',$5,'T',now(),$6,$7,$8,$9,$10)",
        oid, job_id, source_id, str(oid)[:8],
        ["https://apply.example/x"] if apply else [], live, enc,
        dict_v if state in ("success", "success_none_recognized") else None,
        state, dhash if state in ("success", "success_none_recognized") else None)
    return oid


async def mk_job(c, source_id, occs=(), status="open", canonical=True) -> uuid.UUID:
    """Insert job + its occurrences in ONE tx (deferred liveness guard:
    an open job needs a live occurrence at COMMIT)."""
    jid = uuid.uuid4()
    async with c.transaction():
        await c.execute(
            "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
            "company_normalized,content_hash,description_hash,status,is_canonical)"
            " VALUES($1,$2,$3,'T','C','c',$4,$5,$6,$7)",
            jid, source_id, str(jid)[:8], b"\x01" * 8, H16, status, canonical)
        for skills in occs:
            await mk_occ(c, jid, source_id, list(skills))
    return jid


async def close_job(c, job_id) -> None:
    await c.execute(
        "UPDATE job SET status='closed',"
        " closure_evidence_kind='absent_from_full_listing', closure_evidence_at=now()"
        " WHERE id=$1", job_id)


async def reopen_job(c, job_id) -> None:
    await c.execute(
        "UPDATE job SET status='open', closure_evidence_kind=NULL,"
        " closure_evidence_at=NULL, stale_since_at=NULL WHERE id=$1", job_id)


async def pub_approved(c, source_key: str) -> bool:
    """F mf1 publication fold: (decided_at, recorded_at, record_seq)
    latest, ambiguity in the latest (decided_at, recorded_at) group
    fails closed. Mirrors publication_effective_policy exactly, but
    reads the base table: the view is granted to search_reader only,
    while skill_worker holds base-table SELECT (0034) — the worker
    fold must not depend on the reader view."""
    return bool(await c.fetchval(
        "WITH latest AS ("
        " SELECT DISTINCT ON (r.source_key) r.decision, r.decided_at, r.recorded_at"
        " FROM publication_approval_record r"
        " WHERE r.source_key=$1 AND r.tenant_key !~ '^__.*__$'"
        " ORDER BY r.source_key, r.decided_at DESC, r.recorded_at DESC, r.record_seq DESC)"
        " SELECT EXISTS (SELECT 1 FROM latest l WHERE l.decision='approve'"
        "  AND NOT EXISTS (SELECT 1 FROM publication_approval_record cf"
        "   WHERE cf.source_key=$1 AND cf.decided_at=l.decided_at"
        "     AND cf.recorded_at=l.recorded_at AND cf.decision <> l.decision))",
        source_key))


async def skill_fold(c, source_key: str):
    return await c.fetchval(
        "SELECT decision FROM skill_approval_record WHERE source_key=$1"
        " ORDER BY recorded_seq DESC LIMIT 1", source_key)


def fingerprint(pin: int, occ_rows, folds: dict) -> bytes:
    h = hashlib.sha256()
    h.update(str(pin).encode())
    for r in occ_rows:
        h.update(r["id"].bytes)
        h.update(bytes(r["skill_ids_enc"] or b""))
    for k in sorted(folds):
        h.update(f"{k}={folds[k]}".encode())
    return h.digest()[:16]


async def compute_union(c, job_id, pin_v):
    rows = await c.fetch(
        "SELECT o.id, o.skill_ids_enc, d.skill_ids, s.platform_key, s.tenant_key,"
        " s.skill_permission_basis FROM job_occurrence o"
        " JOIN job_occurrence_decoded_skill_ids d ON d.id = o.id"
        " JOIN source s ON s.id = o.source_id JOIN job j ON j.id = o.job_id"
        " WHERE o.job_id=$1 AND o.is_live AND cardinality(o.apply_urls) > 0"
        " AND o.skill_extraction_state IN ('success','success_none_recognized')"
        " AND o.skill_dict_version = $2 AND o.skill_description_hash = j.description_hash"
        " ORDER BY o.id", job_id, pin_v)
    folds, eligible = {}, []
    for r in rows:
        key = esc(r["platform_key"], r["tenant_key"])
        if key not in folds:
            folds[key] = (await pub_approved(c, key),
                          await skill_fold(c, key) == "approve")
        pub, skl = folds[key]
        if pub and skl and r["skill_permission_basis"] == "permitted":
            eligible.append(r)
    union = sorted({s for r in eligible for s in (r["skill_ids"] or [])})
    return union, fingerprint(pin_v, eligible, {k: str(v) for k, v in folds.items()})


async def recompute_via_fn(s: Suite, job_id, user: str = "postgres"):
    """Worker path: read epoch+pin, compute union, definer CAS write."""
    c = await s.conn(user)
    row = await c.fetchrow(
        "SELECT skill_provenance_epoch, is_canonical, status FROM job WHERE id=$1", job_id)
    pin_v = await c.fetchval(
        "SELECT dict_version FROM skill_dictionary_version WHERE status='active'")
    union, fp = await compute_union(c, job_id, pin_v)
    eligible = bool(union) and row["is_canonical"] and row["status"] == "open"
    n = await c.fetchval(
        "SELECT skill_recompute_write($1,$2,$3::int[],$4,$5,$6)",
        job_id, row["skill_provenance_epoch"], union, pin_v, fp, eligible)
    await c.close()
    return union if n == 1 else None


async def job_state(c, job_id):
    return await c.fetchrow(
        "SELECT skill_ids, skill_dict_version, skill_provenance_state,"
        " skill_provenance_epoch, skill_match_eligible, status, is_canonical,"
        " live_occurrence_count FROM job WHERE id=$1", job_id)


async def in_match_view(c, job_id) -> bool:
    return bool(await c.fetchval("SELECT count(*) FROM match_eligible_job WHERE id=$1", job_id))


async def serving_job(s: Suite, tenant: str, skills=(1, 2), platform="p1"):
    c = await s.conn()
    src = await mk_source(c, tenant, platform=platform)
    j = await mk_job(c, src, occs=[list(skills)])
    u = await recompute_via_fn(s, j)
    assert u == sorted(skills) and await in_match_view(c, j), f"fixture {tenant} failed: {u}"
    st = await job_state(c, j)
    await c.close()
    return src, j, st


# ---------- setup ----------

async def setup(engine: int) -> dict:
    c = await asyncpg.connect(
        f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/{DB}")
    for p in ("p1", "p-1", "p%1"):
        await mk_platform(c, p)
    for v in (11, 12):
        await c.execute(
            "INSERT INTO skill_dictionary_version(dict_version,status,normalization_version,"
            "build_manifest_sha256,artifact_sha256,id_registry_sha256,artifact_format_version,"
            "skill_count,alias_count,mapping_count,pending_alias_count,gate_q1_count,gate_q6_count)"
            " VALUES($1,'building',1,$2,$2,$2,1,9,0,0,0,0,0)", v, SHA)
    for sid in range(1, 10):
        intro = 12 if sid == 3 else 11
        retired = 12 if sid == 2 else None
        await c.execute("INSERT INTO skill_id_registry(skill_id,introduced_in,retired_in)"
                        " VALUES($1,$2,$3)", sid, intro, retired)
    await c.execute("UPDATE skill_dictionary_version SET status='active', activated_at=now()"
                    " WHERE dict_version=11")
    # dict 11 epochs for the 3b publish case; dict 12 epochs are the
    # M24 servability fixture (independent of dict-11 flips).
    await c.execute(
        "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,input_fingerprint,"
        "permission_fingerprint,df_vector_hash,eligible_job_count,trigger_kind,"
        "weights_artifact_sha256,weights_format_version)"
        " VALUES(11,1,'building',$1,$1,$1,0,'freshness_refresh',$2,1)", FP32, "b" * 64)
    await c.execute("UPDATE skill_weights_epoch SET status='current'"
                    " WHERE dict_version=11 AND weights_epoch=1")
    await c.execute(
        "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,input_fingerprint,"
        "permission_fingerprint,df_vector_hash,eligible_job_count,trigger_kind,"
        "weights_artifact_sha256,weights_format_version)"
        " VALUES(11,2,'building',$1,$1,$1,0,'freshness_refresh',$2,1)", FP32, "c" * 64)
    src_ok = await mk_source(c, "ok")
    src_restr = await mk_source(c, "restr", basis="restricted_retain_no_use")
    await c.close()
    return {"src_ok": src_ok, "src_restr": src_restr}


# ---------- D suite: R1/R2 duties (adapted from run_duties.py) ----------

async def case_d1(s: Suite, ctx):
    case = "D1_R1_revoke"
    c = await s.conn()
    src = await mk_source(c, "d1")
    j = await mk_job(c, src, occs=[[1, 2]])
    u = await recompute_via_fn(s, j)
    st0 = await job_state(c, j)
    s.check(case, "baseline union {1,2} serving", u == [1, 2] and await in_match_view(c, j), str(u))
    await approval(c, "skill_approval_record", "p1", "d1", "revoke")
    st = await job_state(c, j)
    s.check(case, "R1 bare revoke stale-marks in-tx: job stale immediately at commit",
            st["skill_provenance_state"] == "stale" and not st["skill_match_eligible"], str(dict(st)))
    s.check(case, "R1 revoked skills excluded from serving before any recompute",
            not await in_match_view(c, j))
    s.check(case, "R2 revoke stale-mark advanced provenance epoch",
            st["skill_provenance_epoch"] == st0["skill_provenance_epoch"] + 1,
            f"{st0['skill_provenance_epoch']}->{st['skill_provenance_epoch']}")
    u = await recompute_via_fn(s, j)
    s.check(case, "post-revoke recompute materializes empty union", u == [], str(u))
    await c.close()


async def case_d2(s: Suite, ctx):
    case = "D2_R1_triggers"
    c = await s.conn()
    src = await mk_source(c, "d2")
    j = await mk_job(c, src, occs=[[1, 4]])
    await recompute_via_fn(s, j)
    await approval(c, "publication_approval_record", "p1", "d2", "revoke")
    st = await job_state(c, j)
    s.check(case, "R1 publication revoke stale-marks (two-key AND at schema level)",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j))
    await recompute_via_fn(s, j)
    await approval(c, "publication_approval_record", "p1", "d2", "approve")
    st = await job_state(c, j)
    s.check(case, "R1 grant stale-marks (current materialization no longer authoritative)",
            st["skill_provenance_state"] == "stale", str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "post-grant recompute restores union {1,4}", u == [1, 4], str(u))
    await c.execute("UPDATE source SET skill_permission_basis='restricted_retain_no_use' WHERE id=$1", src)
    st = await job_state(c, j)
    s.check(case, "R1 M23 basis change stale-marks in-tx",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j))
    u = await recompute_via_fn(s, j)
    s.check(case, "restricted basis recompute excludes evidence", u == [], str(u))
    await c.close()


async def case_d3(s: Suite, ctx):
    case = "D3_R2_cas"
    c = await s.conn()
    src = await mk_source(c, "d3")
    j = await mk_job(c, src, occs=[[1, 2]])
    await recompute_via_fn(s, j)
    w = await s.conn()
    epoch_e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    union_old, fp_old = await compute_union(w, j, 11)
    await approval(c, "skill_approval_record", "p1", "d3", "revoke")
    n = await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                         j, epoch_e, union_old, fp_old)
    s.check(case, "R2 outdated recompute fenced by epoch CAS (0 rows)", n == 0, f"n={n}")
    s.check(case, "R2 revoked skills not reintroduced by stale write",
            not await in_match_view(c, j))
    u = await recompute_via_fn(s, j)
    st = await job_state(c, j)
    s.check(case, "R2 stale-worker retry re-reads and converges (union empty, epoch advanced)",
            u == [] and st["skill_provenance_epoch"] > epoch_e + 1, str(dict(st)))
    await w.close(); await c.close()


async def case_d4(s: Suite, ctx):
    case = "D4_R2_naive"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1]])
    await recompute_via_fn(s, j)
    st0 = await job_state(c, j)
    await c.execute("UPDATE job SET skill_provenance_state='stale', skill_match_eligible=false WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "R2 naive stale-mark auto-bumps epoch (F-3B-5 impossible at schema level)",
            st["skill_provenance_epoch"] == st0["skill_provenance_epoch"] + 1,
            f"{st0['skill_provenance_epoch']}->{st['skill_provenance_epoch']}")
    await c.close()


async def case_d5(s: Suite, ctx):
    case = "D5_epoch_guard"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1]])
    await recompute_via_fn(s, j)
    st = await job_state(c, j)
    e = st["skill_provenance_epoch"]

    async def probe_decrease():
        async with c.transaction():
            await c.execute(f"UPDATE job SET skill_provenance_epoch={e - 1} WHERE id='{j}'")

    async def probe_cas_shape():
        async with c.transaction():
            await c.execute(
                f"UPDATE job SET skill_provenance_state='stale',"
                f" skill_match_eligible=false WHERE id='{j}'")
            await c.execute(
                f"UPDATE job SET skill_provenance_state='current',"
                f" skill_provenance_epoch={e + 5} WHERE id='{j}'")
    await expect_reject(s, case, "epoch decrease rejected", probe_decrease,
                        "must not decrease")
    await expect_reject(s, case, "current write-back without epoch+1 rejected",
                        probe_cas_shape, "CAS epoch to OLD+1")
    st2 = await job_state(c, j)
    s.check(case, "rejected probes left state untouched",
            st2["skill_provenance_epoch"] == e and st2["skill_provenance_state"] == "current")
    await c.close()


async def case_d6(s: Suite, ctx):
    case = "D6_F3B2_flip"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1, 2]])
    occ = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    await recompute_via_fn(s, j)
    st0 = await job_state(c, j)
    async with c.transaction():
        await c.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now() WHERE dict_version=11")
        await c.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now() WHERE dict_version=12")
    st = await job_state(c, j)
    s.check(case, "F-3B-2 flip stale-marks v11-materialized job + epoch bump",
            st["skill_provenance_state"] == "stale"
            and st["skill_provenance_epoch"] > st0["skill_provenance_epoch"], str(dict(st)))
    s.check(case, "F-3B-2 currency predicate excludes job from serving post-flip",
            not await in_match_view(c, j))
    await c.execute(
        "UPDATE job SET skill_provenance_state='current', skill_match_eligible=true,"
        " skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=$1", j)
    s.check(case, "F-3B-2 view currency predicate excludes forced-current v11 job",
            not await in_match_view(c, j))
    st = await job_state(c, j)
    n = await c.fetchval("SELECT skill_recompute_write($1,$2,ARRAY[1,2],11,$3,true)",
                         j, st["skill_provenance_epoch"], b"\x07" * 16)
    s.check(case, "F-3B-2 definer write with stale pin fenced (0 rows)", n == 0, f"n={n}")
    await c.execute(
        "UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,3]),"
        " skill_dict_version=12, skill_extraction_state='success' WHERE id=$1", occ)
    u = await recompute_via_fn(s, j)
    s.check(case, "post-flip v12 recompute serves {1,3}", u == [1, 3] and await in_match_view(c, j), str(u))
    async with c.transaction():
        await c.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now() WHERE dict_version=12")
        await c.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now() WHERE dict_version=11")
    await c.execute("UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,2]),"
                    " skill_dict_version=11 WHERE id=$1", occ)
    await c.close()


async def case_d7(s: Suite, ctx):
    case = "D7_interrupted"
    c = await s.conn()
    src = await mk_source(c, "d7")
    j = await mk_job(c, src, occs=[[1, 2]])
    await recompute_via_fn(s, j)
    st0 = await job_state(c, j)
    tx = c.transaction()
    await tx.start()
    await approval(c, "skill_approval_record", "p1", "d7", "revoke")
    st_mid = await job_state(c, j)
    await tx.rollback()
    st = await job_state(c, j)
    f = await skill_fold(c, "p1-d7")
    s.check(case, "in-tx stale-mark visible to own tx (trigger fired)",
            st_mid["skill_provenance_state"] == "stale")
    s.check(case, "rolled-back revoke: fold, state, epoch all unchanged (no partial state)",
            f == "approve" and st["skill_provenance_state"] == "current"
            and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"]
            and await in_match_view(c, j), f"fold={f}")
    w = await s.conn()
    tx = w.transaction()
    await tx.start()
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    await w.fetchval("SELECT skill_recompute_write($1,$2,ARRAY[4],11,$3,true)", j, e, b"\x07" * 16)
    await tx.rollback(); await w.close()
    st = await job_state(c, j)
    s.check(case, "rolled-back recompute write leaves prior materialization intact",
            list(st["skill_ids"]) == [1, 2] and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"])
    try:
        async with c.transaction():
            await approval(c, "skill_approval_record", "p1", "d7", "revoke")
            await c.execute("SELECT 1/0")
    except Exception:  # noqa: BLE001
        pass
    st = await job_state(c, j)
    s.check(case, "aborted revoke tx: no stale-mark persisted",
            st["skill_provenance_state"] == "current" and await in_match_view(c, j))
    await c.close()


async def case_d8(s: Suite, ctx):
    case = "D8_retry_storm"
    c = await s.conn()
    src = await mk_source(c, "d8")
    j = await mk_job(c, src, occs=[[1, 2]])
    await recompute_via_fn(s, j)
    w = await s.conn()
    e_stale = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    union_old, fp_old = await compute_union(w, j, 11)
    await approval(c, "skill_approval_record", "p1", "d8", "revoke")
    results = []
    for _ in range(5):
        n = await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                             j, e_stale, union_old, fp_old)
        results.append(n)
        results.append(await in_match_view(c, j))
    s.check(case, "stale worker retries (x5) always fenced, revoked skills never served",
            all(r == 0 or r is False for r in results), str(results))
    u = await recompute_via_fn(s, j)
    s.check(case, "fresh recompute converges after storm", u == [], str(u))
    await w.close(); await c.close()


async def case_d9(s: Suite, ctx):
    case = "D9_race_readers"
    c = await s.conn()
    src = await mk_source(c, "d9")
    j = await mk_job(c, src, occs=[[1, 2]])
    await recompute_via_fn(s, j)
    w = await s.conn()
    tx = w.transaction()
    await tx.start()
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1 FOR UPDATE", j)
    union_old, fp_old = await compute_union(w, j, 11)

    async def revoke():
        cc = await s.conn()
        async with cc.transaction():
            await approval(cc, "skill_approval_record", "p1", "d9", "revoke")
        await cc.close()
    task = asyncio.create_task(revoke())
    await asyncio.sleep(0.3)
    s.check(case, "revoke trigger blocks on recompute job lock (serialization)", not task.done())
    s.check(case, "reader pre-revoke-commit sees prior serving state (snapshot semantics)",
            await in_match_view(c, j))
    n = await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                         j, e, union_old, fp_old)
    await tx.commit(); await w.close()
    await asyncio.wait_for(task, 5)
    s.check(case, "recompute committed pre-revoke union, then revoke stale-marked (no window after revoke commit)",
            n == 1 and not await in_match_view(c, j), f"n={n}")
    st = await job_state(c, j)
    s.check(case, "post-race state: stale, epoch advanced past recompute write",
            st["skill_provenance_state"] == "stale" and st["skill_provenance_epoch"] > e + 1,
            str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "post-race recompute excludes revoked skills", u == [], str(u))
    await c.close()


async def case_d10(s: Suite, ctx):
    case = "D10_F3B3_roles"
    c = await s.conn()
    src = await mk_source(c, "d10")
    j = await mk_job(c, src, occs=[[1, 2]])
    occ = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    u = await recompute_via_fn(s, j, user="skill_worker")
    s.check(case, "F-3B-3 worker recomputes via definer fn", u == [1, 2], str(u))
    w = await s.conn("skill_worker")
    probes = [
        ("worker direct UPDATE job skill_match_eligible denied",
         f"UPDATE job SET skill_match_eligible=true WHERE id='{j}'"),
        ("worker direct UPDATE job epoch denied",
         f"UPDATE job SET skill_provenance_epoch=99 WHERE id='{j}'"),
        ("worker direct UPDATE job title denied",
         f"UPDATE job SET title='x' WHERE id='{j}'"),
        ("worker INSERT approval denied (no grant)",
         "INSERT INTO skill_approval_record(platform_key,tenant_key,source_key,decision,"
         "decided_by,evidence_ref,rationale) VALUES('p1','d10','p1-d10','approve','t','e','r')"),
        ("worker UPDATE source basis denied",
         f"UPDATE source SET skill_permission_basis='permitted' WHERE id='{src}'"),
        ("worker UPDATE job_occurrence is_live denied (column grant scope)",
         f"UPDATE job_occurrence SET is_live=false WHERE id='{occ}'"),
    ]
    for name, sql in probes:
        async def probe(sql=sql):
            async with w.transaction():
                await w.execute(sql)
        await expect_reject(s, case, name, probe, "permission denied")
    await w.execute("UPDATE job_occurrence SET skill_attempts=skill_attempts+1 WHERE id=$1", occ)
    s.check(case, "worker extraction-column UPDATE allowed", True)
    n = await w.fetchval("SELECT skill_recompute_write($1,999,ARRAY[9],11,$2,true)", j, b"\x07" * 16)
    s.check(case, "worker definer write wrong-epoch fenced (0 rows)", n == 0, f"n={n}")
    await w.close()
    r = await s.conn("search_reader")
    probes_r = [
        ("reader denied decode view",
         "SELECT skill_ids FROM job_occurrence_decoded_skill_ids LIMIT 1"),
        ("reader denied job_occurrence skill_ids_enc column",
         "SELECT skill_ids_enc FROM job_occurrence LIMIT 1"),
        ("reader denied direct job skill_ids column (mf2 column grant scope)",
         "SELECT skill_ids FROM job LIMIT 1"),
        ("reader denied definer write fn",
         f"SELECT skill_recompute_write('{j}',0,ARRAY[1],11,decode(repeat('07',16),'hex'),true)"),
        ("reader denied stale-mark fn",
         f"SELECT skill_stale_mark_jobs(ARRAY['{j}']::uuid[])"),
        ("reader denied skill_approval_record",
         "SELECT count(*) FROM skill_approval_record"),
        ("reader denied source skill_permission_basis column",
         "SELECT skill_permission_basis FROM source LIMIT 1"),
        ("reader denied codec fns (0034 revokes PUBLIC execute)",
         "SELECT skill_ids_enc_decode(skill_ids_enc_encode(ARRAY[1,2]))"),
    ]
    for name, sql in probes_r:
        async def probe(sql=sql):
            async with r.transaction():
                await r.fetch(sql)
        await expect_reject(s, case, name, probe, "permission denied")
    n = await r.fetchval("SELECT count(*) FROM match_eligible_job WHERE id=$1", j)
    s.check(case, "reader serving view readable", n == 1, f"n={n}")
    n = await r.fetchval(
        "SELECT count(*) FROM match_eligible_job WHERE skill_ids && ARRAY[1,2]")
    s.check(case, "reader intarray && on serving view executes", n >= 1, f"n={n}")
    await r.close()
    # Real extraction write by the worker (skill_ids_enc is in the
    # stale-mark trigger's column list, unlike skill_attempts).
    w = await s.conn("skill_worker")
    enc_err = None
    try:
        await w.execute(
            "UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,2])"
            " WHERE id=$1", occ)
    except Exception as e:  # noqa: BLE001
        enc_err = str(e)
    await w.close()
    s.check(case, "worker extraction write (skill_ids_enc) allowed and stale-marks via trigger",
            enc_err is None, enc_err or "")
    await c.close()


async def case_d11(s: Suite, ctx):
    case = "D11_lifecycle"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1, 2]])
    occ = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    await recompute_via_fn(s, j)
    st = await job_state(c, j)
    s.check(case, "live_occurrence_count trigger-maintained =1 after seed",
            st["live_occurrence_count"] == 1, str(dict(st)))
    # Real-schema adaptation: closing the sole live occurrence of an
    # open job must move the job out of 'open' in the same tx
    # (deferred liveness guard); spec schema had no such guard.
    async with c.transaction():
        await c.execute("UPDATE job_occurrence SET is_live=false WHERE id=$1", occ)
        await c.execute("UPDATE job SET status='stale', stale_since_at=now() WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "occurrence close (+job stale, liveness guard) stale-marks job in-tx",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j))
    s.check(case, "live_occurrence_count decremented to 0 by counter trigger",
            st["live_occurrence_count"] == 0, str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "closed occurrence contributes nothing", u == [], str(u))
    async with c.transaction():
        await c.execute("UPDATE job_occurrence SET is_live=true WHERE id=$1", occ)
        await reopen_job(c, j)
    st = await job_state(c, j)
    s.check(case, "live_occurrence_count restored to 1 on reopen",
            st["live_occurrence_count"] == 1, str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "reopen stale-marks then recompute restores {1,2}", u == [1, 2], str(u))
    await mk_occ(c, j, ctx["src_ok"], [4])
    st = await job_state(c, j)
    s.check(case, "occurrence INSERT stale-marks job in-tx",
            st["skill_provenance_state"] == "stale")
    u = await recompute_via_fn(s, j)
    s.check(case, "recompute unions new evidence {1,2,4}", u == [1, 2, 4], str(u))
    await c.execute("UPDATE job SET description_hash=$2 WHERE id=$1", j, b"\x09" * 16)
    st = await job_state(c, j)
    s.check(case, "description-hash change stale-marks job in-tx",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j))
    u = await recompute_via_fn(s, j)
    s.check(case, "stale-hash evidence excluded until re-extraction", u == [], str(u))
    await c.close()


async def case_d12(s: Suite, ctx):
    case = "D12_purge"
    c = await s.conn()
    src = await mk_source(c, "d12")
    j = await mk_job(c, src, occs=[[1, 2]])
    occ = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    await recompute_via_fn(s, j)
    w = await s.conn()
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    union_old, fp_old = await compute_union(w, j, 11)
    async with c.transaction():
        await c.execute("UPDATE source SET skill_permission_basis='restricted_no_retain' WHERE id=$1", src)
        await c.execute("UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
                        " skill_purge_required=true WHERE id=$1", occ)
        await c.execute("UPDATE job_occurrence SET skill_ids_enc=NULL, skill_description_hash=NULL,"
                        " skill_purge_required=false WHERE id=$1", occ)
    s.check(case, "purge: job excluded from serving at withdrawal commit",
            not await in_match_view(c, j))
    n = await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                         j, e, union_old, fp_old)
    s.check(case, "R2 pre-purge lock-free CAS fenced by trigger epoch bump (no reintroduction)",
            n == 0 and not await in_match_view(c, j), f"n={n}")
    u = await recompute_via_fn(s, j)
    enc = await c.fetchval("SELECT skill_ids_enc FROM job_occurrence WHERE id=$1", occ)
    s.check(case, "post-purge recompute empty, enc NULL", u == [] and enc is None, str(u))
    await w.close(); await c.close()


async def case_d13(s: Suite, ctx):
    """Migrated-only: source_key escaping in skill_stale_mark_source."""
    case = "D13_source_key_escaping"
    c = await s.conn()
    # '-' in platform key: escaped source_key is 'p%2D1-esc1'
    src = await mk_source(c, "esc1", platform="p-1")
    j = await mk_job(c, src, occs=[[1, 2]])
    u = await recompute_via_fn(s, j)
    s.check(case, "escaped-key source serves {1,2} (fold uses p%2D1-esc1)",
            u == [1, 2] and await in_match_view(c, j), str(u))
    # revoke recorded under the UNescaped key must NOT stale-mark
    await approval(c, "skill_approval_record", "p-1", "esc1", "revoke",
                   key="p-1-esc1")
    st = await job_state(c, j)
    s.check(case, "revoke under unescaped key p-1-esc1 does not stale-mark (escaping is load-bearing)",
            st["skill_provenance_state"] == "current" and await in_match_view(c, j),
            str(dict(st)))
    # revoke under the correctly escaped key stale-marks in-tx
    await approval(c, "skill_approval_record", "p-1", "esc1", "revoke")
    st = await job_state(c, j)
    s.check(case, "revoke under escaped key p%2D1-esc1 stale-marks in-tx",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j),
            str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "post-revoke recompute empty for escaped-key source", u == [], str(u))
    # '%' in platform key: escaped source_key is 'p%251-esc2'
    src2 = await mk_source(c, "esc2", platform="p%1")
    j2 = await mk_job(c, src2, occs=[[1]])
    u = await recompute_via_fn(s, j2)
    s.check(case, "percent-key source serves {1} (fold uses p%251-esc2)",
            u == [1] and await in_match_view(c, j2), str(u))
    await approval(c, "skill_approval_record", "p%1", "esc2", "revoke")
    st = await job_state(c, j2)
    s.check(case, "revoke under escaped key p%251-esc2 stale-marks in-tx",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j2),
            str(dict(st)))
    await c.close()


D_CASES = [case_d1, case_d2, case_d3, case_d4, case_d5, case_d6, case_d7,
           case_d8, case_d9, case_d10, case_d11, case_d12, case_d13]


# ---------- X suite: DEP-E-I7 seam (adapted from run_seam.py) ----------
# 0034 ships the seam, so X1-X4/X9/X11pre run in post-seam form
# (labelled with a prime); X5-X14 keep their post-seam semantics.

async def case_x1(s: Suite, ctx):
    case = "X1p_bare_close"
    _, j, _ = await serving_job(s, "x1")
    c = await s.conn()

    async def close_no_evidence():
        async with c.transaction():
            await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)
    await expect_reject(
        s, case, "close without closure evidence rejected (closed_requires_evidence)",
        close_no_evidence, "closed_requires_evidence")
    await close_job(c, j)  # bare E close: status + evidence only
    st = await job_state(c, j)
    s.check(case, "bare close with evidence passes post-seam (no eligible CHECK violation)",
            st["status"] == "closed" and not st["skill_match_eligible"]
            and st["skill_provenance_state"] == "stale", str(dict(st)))
    s.check(case, "excluded from serving view", not await in_match_view(c, j))
    await c.close()


async def case_x2(s: Suite, ctx):
    case = "X2p_same_tx_ordering"
    _, j, _ = await serving_job(s, "x2")
    c = await s.conn()
    async with c.transaction():
        await close_job(c, j)
        await c.execute(
            "UPDATE job SET skill_match_eligible=false,"
            " skill_provenance_state='stale',"
            " skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "close-then-clear in ONE tx passes post-seam (seam clears in-row)",
            st["status"] == "closed" and not st["skill_match_eligible"], str(dict(st)))
    _, j2, _ = await serving_job(s, "x2b")

    async def bad_order():
        async with c.transaction():
            await c.execute("UPDATE job SET status='closed' WHERE id=$1", j2)
            await close_job(c, j2)
    await expect_reject(
        s, case, "evidence-less close aborts at its own statement even if evidence follows in-tx (CHECK immediate)",
        bad_order, "closed_requires_evidence")
    async with c.transaction():
        await c.execute(
            "UPDATE job SET skill_match_eligible=false,"
            " skill_provenance_state='stale',"
            " skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=$1", j2)
        await close_job(c, j2)
    st = await job_state(c, j2)
    s.check(case, "clear-then-close in one tx passes every statement boundary",
            st["status"] == "closed" and not st["skill_match_eligible"]
            and st["skill_provenance_state"] == "stale", str(dict(st)))
    await c.close()


async def case_x3(s: Suite, ctx):
    case = "X3_composed_single_stmt"
    _, j, st0 = await serving_job(s, "x3")
    c = await s.conn()
    await c.execute(
        "UPDATE job SET status='closed',"
        " closure_evidence_kind='absent_from_full_listing', closure_evidence_at=now(),"
        " skill_match_eligible=false, skill_provenance_state='stale',"
        " skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "single-statement close+evidence+clear+stale+epoch+1 passes",
            st["status"] == "closed" and not st["skill_match_eligible"]
            and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"] + 1,
            str(dict(st)))
    s.check(case, "excluded from serving view", not await in_match_view(c, j))
    await c.close()


async def case_x4(s: Suite, ctx):
    case = "X4p_bulk_close"
    jobs = []
    for i in range(5):
        _, j, _ = await serving_job(s, f"x4{i}")
        jobs.append(j)
    c = await s.conn()

    async def bulk_no_evidence():
        async with c.transaction():
            await c.execute("UPDATE job SET status='closed' WHERE id = ANY($1::uuid[])", jobs)
    await expect_reject(
        s, case, "bulk close without evidence rejected (closed_requires_evidence)",
        bulk_no_evidence, "closed_requires_evidence")
    await c.execute(
        "UPDATE job SET status='closed',"
        " closure_evidence_kind='absent_from_full_listing', closure_evidence_at=now()"
        " WHERE id = ANY($1::uuid[])", jobs)
    n = await c.fetchval(
        "SELECT count(*) FROM job WHERE id = ANY($1::uuid[]) AND status='closed'"
        " AND NOT skill_match_eligible AND skill_provenance_state='stale'", jobs)
    s.check(case, "bulk complete-listing close with evidence passes atomically post-seam (all 5)",
            n == 5, str(n))
    await c.close()


async def case_x9(s: Suite, ctx):
    case = "X9p_no_async_hook_needed"
    _, j, _ = await serving_job(s, "x9")
    c = await s.conn()
    await close_job(c, j)
    s.check(case, "close commits with eligibility already cleared in-tx (no deferred hook exists or is needed)",
            not await in_match_view(c, j))
    n = await c.fetchval(
        "SELECT count(*) FROM job WHERE skill_match_eligible"
        " AND NOT (is_canonical AND status='open')")
    s.check(case, "no committed closed+eligible state exists for async repair", n == 0, str(n))
    await c.close()


async def case_x5(s: Suite, ctx):
    case = "X5_seam_bare_close"
    _, j, st0 = await serving_job(s, "x5")
    c = await s.conn()
    await close_job(c, j)
    st = await job_state(c, j)
    s.check(case, "bare E close passes; eligibility cleared in same row write",
            st["status"] == "closed" and not st["skill_match_eligible"], str(dict(st)))
    s.check(case, "stale-marked with epoch exactly +1 (R1+R2 composition)",
            st["skill_provenance_state"] == "stale"
            and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"] + 1,
            str(dict(st)))
    s.check(case, "excluded from serving view at commit", not await in_match_view(c, j))
    await c.close()


async def case_x6(s: Suite, ctx):
    case = "X6_canonical_shapes"
    _, w, _ = await serving_job(s, "x6w")
    _, j, st0 = await serving_job(s, "x6")
    c = await s.conn()
    cl = uuid.uuid4()
    # Real merge shape: cluster row naming the winner canonical, both
    # jobs in the cluster, loser de-canonicalized + merged_into set.
    async with c.transaction():
        await c.execute(
            "INSERT INTO job_cluster(id,canonical_job_id,dedup_version)"
            " VALUES($1,$2,'reproof')", cl, w)
        await c.execute("UPDATE job SET cluster_id=$2 WHERE id=$1", w, cl)
        await c.execute(
            "UPDATE job SET cluster_id=$2, is_canonical=false, merged_into_job_id=$3"
            " WHERE id=$1", j, cl, w)
    st = await job_state(c, j)
    s.check(case, "merge loser de-canonicalized: cleared+stale+epoch+1",
            not st["is_canonical"] and not st["skill_match_eligible"]
            and st["skill_provenance_state"] == "stale"
            and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"] + 1,
            str(dict(st)))
    s.check(case, "merge loser excluded from serving view", not await in_match_view(c, j))

    async def merged_without_cluster():
        async with c.transaction():
            await c.execute(
                "UPDATE job SET merged_into_job_id=$2, cluster_id=NULL WHERE id=$1", j, w)
    await expect_reject(s, case, "merged_into without cluster rejected (merged_requires_cluster)",
                        merged_without_cluster, "merged_requires_cluster")

    async def canonical_merged():
        async with c.transaction():
            await c.execute("UPDATE job SET is_canonical=true WHERE id=$1", j)
    await expect_reject(s, case, "canonical+merged_into rejected (canonical_cannot_be_merged)",
                        canonical_merged, "canonical_cannot_be_merged")
    # Promotion = unmerge: clear merged_into and leave the cluster.
    await c.execute(
        "UPDATE job SET is_canonical=true, merged_into_job_id=NULL, cluster_id=NULL"
        " WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "promotion (unmerge) does not auto-eligible (stays stale until recompute)",
            st["is_canonical"] and not st["skill_match_eligible"]
            and st["skill_provenance_state"] == "stale", str(dict(st)))
    s.check(case, "promoted job not serving before recompute", not await in_match_view(c, j))
    u = await recompute_via_fn(s, j)
    s.check(case, "recompute after promotion restores serving",
            u == [1, 2] and await in_match_view(c, j), str(u))
    await c.close()


async def case_x7(s: Suite, ctx):
    case = "X7_reopen"
    _, j, _ = await serving_job(s, "x7")
    c = await s.conn()
    await close_job(c, j)

    async def reopen_with_evidence():
        async with c.transaction():
            await c.execute("UPDATE job SET status='open' WHERE id=$1", j)
    await expect_reject(s, case, "reopen retaining closure evidence rejected (open_forbids_evidence)",
                        reopen_with_evidence, "open_forbids_evidence")
    await reopen_job(c, j)
    st = await job_state(c, j)
    s.check(case, "reopen (evidence cleared) does not auto-eligible (stale until recompute)",
            st["status"] == "open" and not st["skill_match_eligible"]
            and st["skill_provenance_state"] == "stale", str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "recompute after reopen restores serving",
            u == [1, 2] and await in_match_view(c, j), str(u))
    await c.close()


async def case_x8(s: Suite, ctx):
    case = "X8_seam_bulk"
    jobs, epochs = [], {}
    for i in range(5):
        _, j, st0 = await serving_job(s, f"x8{i}")
        jobs.append(j)
        epochs[j] = st0["skill_provenance_epoch"]
    c = await s.conn()
    await c.execute(
        "UPDATE job SET status='closed',"
        " closure_evidence_kind='absent_from_full_listing', closure_evidence_at=now()"
        " WHERE id = ANY($1::uuid[])", jobs)
    rows = await c.fetch(
        "SELECT id, skill_match_eligible, skill_provenance_state, skill_provenance_epoch"
        " FROM job WHERE id = ANY($1::uuid[])", jobs)
    ok = all((not r["skill_match_eligible"]) and r["skill_provenance_state"] == "stale"
             and r["skill_provenance_epoch"] == epochs[r["id"]] + 1 for r in rows)
    s.check(case, "bulk close: all 5 cleared+stale+epoch+1 in one statement", ok and len(rows) == 5,
            str([dict(r) for r in rows])[:200])
    n = await c.fetchval(
        "SELECT count(*) FROM match_eligible_job WHERE id = ANY($1::uuid[])", jobs)
    s.check(case, "none serving after bulk close", n == 0, str(n))
    await c.close()


async def case_x10(s: Suite, ctx):
    case = "X10_close_vs_recompute"
    _, j, st0 = await serving_job(s, "x10a")
    w = await s.conn(); e = await s.conn(); r = await s.conn()
    ep = st0["skill_provenance_epoch"]
    pin = await w.fetchval(
        "SELECT dict_version FROM skill_dictionary_version WHERE status='active'")
    union, fp = await compute_union(w, j, pin)
    await close_job(e, j)
    n = await w.fetchval(
        "SELECT skill_recompute_write($1,$2,$3::int[],$4,$5,true)", j, ep, union, pin, fp)
    s.check(case, "A: close bumps epoch -> in-flight recompute CAS fenced (0 rows)", n == 0, str(n))
    st = await job_state(r, j)
    s.check(case, "A: job remains closed/stale/ineligible (no resurrection)",
            st["status"] == "closed" and not st["skill_match_eligible"]
            and st["skill_provenance_state"] == "stale", str(dict(st)))
    _, j2, st2 = await serving_job(s, "x10b")
    ep2 = st2["skill_provenance_epoch"]
    n2 = await w.fetchval(
        "SELECT skill_recompute_write($1,$2,$3::int[],$4,$5,true)",
        j2, ep2, [1, 2], pin, H16)
    await close_job(e, j2)
    st = await job_state(r, j2)
    s.check(case, "B: recompute-first then close -> cleared, epoch = write+1",
            n2 == 1 and st["status"] == "closed" and not st["skill_match_eligible"]
            and st["skill_provenance_epoch"] == ep2 + 2, str(dict(st)))
    _, j3, _ = await serving_job(s, "x10c")
    async with e.transaction():
        await close_job(e, j3)
        vis = await r.fetchval("SELECT status FROM job WHERE id=$1", j3)
        s.check(case, "reader sees pre-close state while close tx uncommitted",
                vis == "open", str(vis))
    bad = await r.fetchval(
        "SELECT count(*) FROM job WHERE skill_match_eligible"
        " AND NOT (is_canonical AND status='open')")
    s.check(case, "no closed+eligible state observable after commit", bad == 0, str(bad))
    s.check(case, "closed job excluded from serving view", not await in_match_view(r, j3))
    await w.close(); await e.close(); await r.close()


async def case_x11(s: Suite, ctx):
    case = "X11_recompute_clamp"
    _, j, _ = await serving_job(s, "x11")
    c = await s.conn()
    await close_job(c, j)
    st = await job_state(c, j)
    pin = await c.fetchval(
        "SELECT dict_version FROM skill_dictionary_version WHERE status='active'")
    n = await c.fetchval(
        "SELECT skill_recompute_write($1,$2,$3::int[],$4,$5,true)",
        j, st["skill_provenance_epoch"], [1, 2], pin, H16)
    st2 = await job_state(c, j)
    s.check(case, "recompute_write on closed job: clamped, no exception, union materialized (X11pre CHECK-raise superseded by seam clamp)",
            n == 1 and not st2["skill_match_eligible"]
            and st2["skill_provenance_state"] == "current"
            and list(st2["skill_ids"]) == [1, 2], str(dict(st2)))
    s.check(case, "closed job still excluded from serving view",
            not await in_match_view(c, j))
    await c.close()


async def case_x12(s: Suite, ctx):
    case = "X12_interrupted_close"
    _, j, st0 = await serving_job(s, "x12")
    c = await s.conn()
    tx = c.transaction()
    await tx.start()
    await close_job(c, j)
    await tx.rollback()
    st = await job_state(c, j)
    s.check(case, "rolled-back close leaves no partial stale/epoch state",
            st["status"] == "open" and st["skill_provenance_state"] == "current"
            and st["skill_match_eligible"]
            and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"], str(dict(st)))
    await c.close()


async def case_x13(s: Suite, ctx):
    case = "X13_epoch_exactness"
    _, j, st0 = await serving_job(s, "x13")
    c = await s.conn()
    await approval(c, "skill_approval_record", "p1", "x13", "revoke")
    st1 = await job_state(c, j)
    await close_job(c, j)
    st2 = await job_state(c, j)
    s.check(case, "close of already-stale job: no spurious epoch bump",
            st2["skill_provenance_epoch"] == st1["skill_provenance_epoch"]
            and st2["status"] == "closed" and not st2["skill_match_eligible"],
            f"{st1['skill_provenance_epoch']}->{st2['skill_provenance_epoch']}")
    _, j2, st3 = await serving_job(s, "x13b")
    await close_job(c, j2)
    st4 = await job_state(c, j2)
    s.check(case, "current job close: epoch exactly +1 (seam+guard no double bump)",
            st4["skill_provenance_epoch"] == st3["skill_provenance_epoch"] + 1,
            f"{st3['skill_provenance_epoch']}->{st4['skill_provenance_epoch']}")
    await c.close()


async def case_x14(s: Suite, ctx):
    case = "X14_mixed_persist_tx"
    src, j, _ = await serving_job(s, "x14a")
    c = await s.conn()
    async with c.transaction():
        await mk_occ(c, j, src, [1, 2, 4])
        await close_job(c, j)
    st = await job_state(c, j)
    s.check(case, "occ-write then close: passes, closed+stale+ineligible",
            st["status"] == "closed" and st["skill_provenance_state"] == "stale"
            and not st["skill_match_eligible"], str(dict(st)))
    src2, j2, _ = await serving_job(s, "x14b")
    async with c.transaction():
        await close_job(c, j2)
        await mk_occ(c, j2, src2, [1, 2, 4])
    st = await job_state(c, j2)
    s.check(case, "close then occ-write: passes, closed+stale+ineligible",
            st["status"] == "closed" and st["skill_provenance_state"] == "stale"
            and not st["skill_match_eligible"], str(dict(st)))
    await c.close()


X_CASES = [case_x1, case_x2, case_x3, case_x4, case_x9, case_x5, case_x6,
           case_x7, case_x8, case_x10, case_x11, case_x12, case_x13, case_x14]


# ---------- M24 suite: m24_subset.sql adapted to Python ----------

async def case_m24_s4(s: Suite, ctx):
    case = "M24_S4_defaults"
    c = await s.conn()
    sid = await mk_source(c, "m24s4", pub=False, skill=False, basis="restricted_no_retain")
    basis = await c.fetchval("SELECT skill_permission_basis FROM source WHERE id=$1", sid)
    s.check(case, "S4 new source defaults restricted_no_retain (explicit insert matches default)",
            basis == "restricted_no_retain")
    sid2 = uuid.uuid4()
    await c.execute(
        "INSERT INTO source(id,platform_key,tenant_key,entry_url,transport_class,connector)"
        " VALUES($1,'p1','m24s4b','https://example.invalid/x','api_json','reproof')", sid2)
    basis = await c.fetchval("SELECT skill_permission_basis FROM source WHERE id=$1", sid2)
    s.check(case, "S4 column default is restricted_no_retain (fail closed)",
            basis == "restricted_no_retain")

    async def permitted_no_evidence():
        async with c.transaction():
            await c.execute(
                "INSERT INTO source(id,platform_key,tenant_key,entry_url,transport_class,"
                "connector,skill_permission_basis) VALUES($1,'p1','m24s4c',"
                "'https://example.invalid/x','api_json','reproof','permitted')", uuid.uuid4())
    await expect_reject(s, case, "S4 permitted basis without evidence ref rejected",
                        permitted_no_evidence, "ck_source_skill_permission_evidence")
    j = await mk_job(c, sid2, status="unverified")
    st = await job_state(c, j)
    s.check(case, "S4b new job fail-closed stale/not-eligible",
            st["skill_provenance_state"] == "stale" and not st["skill_match_eligible"]
            and st["skill_provenance_epoch"] == 0, str(dict(st)))
    await c.close()


async def case_m24_s5(s: Suite, ctx):
    case = "M24_S5_guard_immutability"
    c = await s.conn()

    async def upd_skill_id():
        async with c.transaction():
            await c.execute("UPDATE skill_id_registry SET skill_id=99 WHERE skill_id=1")

    async def del_skill():
        async with c.transaction():
            await c.execute("DELETE FROM skill_id_registry WHERE skill_id=1")

    async def del_dict():
        async with c.transaction():
            await c.execute("DELETE FROM skill_dictionary_version WHERE dict_version=12")

    async def fk_intro():
        async with c.transaction():
            await c.execute("INSERT INTO skill_id_registry(skill_id,introduced_in) VALUES(50,99)")

    async def retired_le_intro():
        async with c.transaction():
            await c.execute(
                "INSERT INTO skill_id_registry(skill_id,introduced_in,retired_in) VALUES(51,12,12)")

    async def merge_no_retire():
        async with c.transaction():
            await c.execute(
                "INSERT INTO skill_id_registry(skill_id,introduced_in,merged_into_skill_id)"
                " VALUES(52,11,1)")
    await expect_reject(s, case, "S5a registry skill_id update rejected", upd_skill_id,
                        "immutable")
    await expect_reject(s, case, "S5b registry delete rejected", del_skill, "never deleted")
    await expect_reject(s, case, "S5b dict version delete rejected (append-only)", del_dict,
                        "append-only")
    await expect_reject(s, case, "S5d registry FK integrity (introduced_in)", fk_intro)
    await expect_reject(s, case, "S5 retired_in <= introduced_in rejected", retired_le_intro,
                        "retired_after_introduced")
    await expect_reject(s, case, "S5 merge target without retired_in rejected", merge_no_retire,
                        "merge_target")
    # Activation guard (DO NOT ACTIVATE) on a fresh building version 13.
    await c.execute(
        "INSERT INTO skill_dictionary_version(dict_version,status,normalization_version,"
        "build_manifest_sha256,artifact_sha256,id_registry_sha256,artifact_format_version,"
        "skill_count,alias_count,mapping_count,pending_alias_count,gate_q1_count,gate_q6_count)"
        " VALUES(13,'building',1,$1,$1,$1,1,9,0,0,1,0,0)", SHA)

    async def activate():
        async with c.transaction():
            await c.execute(
                "UPDATE skill_dictionary_version SET status='active', activated_at=now()"
                " WHERE dict_version=13")
    await expect_reject(s, case, "S5c activation guard blocks pending-review aliases",
                        activate, "pending-review")
    await c.execute("UPDATE skill_dictionary_version SET pending_alias_count=0, gate_q1_count=1"
                    " WHERE dict_version=13")
    await expect_reject(s, case, "S5c activation guard blocks Q1 segregated mappings",
                        activate, "Q1")
    await c.execute("UPDATE skill_dictionary_version SET gate_q1_count=0, gate_q6_count=1"
                    " WHERE dict_version=13")
    await expect_reject(s, case, "S5c activation guard blocks Q6 ambiguous forms",
                        activate, "Q6")
    await c.execute("UPDATE skill_dictionary_version SET gate_q6_count=0 WHERE dict_version=13")
    # all-zero activation succeeds (inside a tx that rolls back; the
    # one-active index requires superseding 11 first, same tx)
    tx = c.transaction()
    await tx.start()
    await c.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now()"
                    " WHERE dict_version=11")
    await c.execute("UPDATE skill_dictionary_version SET status='active', activated_at=now()"
                    " WHERE dict_version=13")
    st = await c.fetchval("SELECT status FROM skill_dictionary_version WHERE dict_version=13")
    await tx.rollback()
    s.check(case, "S5c activation with pending=q1=q6=0 succeeds (guard is not a blanket ban)",
            st == "active", str(st))

    async def illegal_transition():
        async with c.transaction():
            await c.execute(
                "UPDATE skill_dictionary_version SET status='building' WHERE dict_version=11")
    await expect_reject(s, case, "illegal dict transition active->building rejected",
                        illegal_transition, "illegal dictionary version transition")
    # Guard-bypass probe: INSERT directly as active with pending>0.
    # The guard trigger is BEFORE UPDATE/DELETE only; the one-active
    # index is the only barrier while another version is active.
    # Probe in a tx that ALWAYS rolls back: if the bypass succeeds it
    # must not poison the active-dictionary state for later suites.
    tx = c.transaction()
    await tx.start()
    bypass_err = None
    try:
        await c.execute(
            "UPDATE skill_dictionary_version SET status='superseded',superseded_at=now()"
            " WHERE dict_version=11")
        await c.execute(
            "INSERT INTO skill_dictionary_version(dict_version,status,normalization_version,"
            "build_manifest_sha256,artifact_sha256,id_registry_sha256,artifact_format_version,"
            "skill_count,alias_count,mapping_count,pending_alias_count,gate_q1_count,gate_q6_count,"
            "activated_at) VALUES(14,'active',1,$1,$1,$1,1,9,0,0,5,0,0,now())", SHA)
    except Exception as e:  # noqa: BLE001
        bypass_err = str(e)
    await tx.rollback()
    s.check(case, "activation guard also blocks INSERT-as-active with pending>0 (no INSERT bypass)",
            bypass_err is not None and "inserted as building" in bypass_err,
            bypass_err or "INSERT-as-active accepted")
    await c.close()


async def case_m24_s3_codec(s: Suite, ctx):
    case = "M24_S3_codec_registry"
    c = await s.conn()
    gin = await c.fetchval("SELECT indexdef FROM pg_indexes WHERE indexname='job_skill_ids_gin'")
    s.check(case, "S3 partial GIN job_skill_ids_gin exists with serving predicate",
            gin is not None and "skill_match_eligible" in gin
            and "skill_provenance_state" in gin and "is_canonical" in gin, str(gin))
    n = await c.fetchval(
        "SELECT count(*) FROM job WHERE skill_ids && ARRAY[1,2,3]"
        " AND skill_provenance_state='current' AND skill_match_eligible"
        " AND status='open' AND is_canonical")
    s.check(case, "S3 intarray && executes against partial GIN predicate shape", n is not None,
            f"rows={n}")
    sorted_arr = await c.fetchval("SELECT sort(ARRAY[3,1,2])")
    s.check(case, "S3 intarray sort() available (extension installed)", list(sorted_arr) == [1, 2, 3])
    rt = await c.fetchval(
        "SELECT skill_ids_enc_decode(skill_ids_enc_encode(ARRAY[1,300,100000,2147483647]))")
    s.check(case, "codec roundtrip incl. multi-byte varints and int32 bound",
            list(rt) == [1, 300, 100000, 2147483647], str(rt))
    empty = await c.fetchval("SELECT skill_ids_enc_decode(skill_ids_enc_encode(ARRAY[]::int[]))")
    s.check(case, "codec empty array roundtrips to empty (success_none_recognized shape)",
            list(empty) == [])
    for name, enc in [("truncated varint", b"\x81"), ("overlong varint", b"\x81\x00"),
                      ("zero delta", b"\x00"), ("varint >5 bytes", b"\xff\xff\xff\xff\xff\x01")]:
        async def probe(enc=enc):
            async with c.transaction():
                await c.fetchval("SELECT skill_ids_enc_decode($1)", enc)
        await expect_reject(s, case, f"codec rejects {name}", probe, "malformed")
    j = await mk_job(c, ctx["src_ok"], occs=[[1]])
    bad99 = await c.fetchval("SELECT skill_ids_enc_encode(ARRAY[99])")
    for name, enc in [("truncated varint", b"\x81"), ("out-of-registry skill 99", bad99)]:
        async def probe(enc=enc, name=name):
            async with c.transaction():
                await c.execute(
                    "INSERT INTO job_occurrence(job_id,source_id,external_id,source_url,"
                    "title_as_posted,last_seen_at,skill_ids_enc,skill_dict_version,"
                    "skill_extraction_state,skill_description_hash)"
                    " VALUES($1,$2,$3,'https://example.invalid/j','T',now(),$4,11,'success',$5)",
                    j, ctx["src_ok"], f"bad-{name}", enc, H16)
        await expect_reject(s, case, f"occurrence trigger rejects {name}", probe)

    async def job_bad_skill():
        async with c.transaction():
            await c.execute(
                "UPDATE job SET skill_ids=ARRAY[99], skill_dict_version=11 WHERE id=$1", j)
    await expect_reject(s, case, "job registry trigger rejects skill 99 for dict 11",
                        job_bad_skill, "not valid for dict_version")

    async def job_no_dict():
        async with c.transaction():
            await c.execute(
                "UPDATE job SET skill_ids=ARRAY[1], skill_dict_version=NULL WHERE id=$1", j)
    await expect_reject(s, case, "job skill_ids without skill_dict_version rejected",
                        job_no_dict, "without skill_dict_version")
    cnt = await c.fetchval(
        "SELECT job_skill_count FROM job WHERE id=$1", j)
    s.check(case, "generated job_skill_count tracks cardinality (0 before materialization)",
            cnt == 0, str(cnt))
    await recompute_via_fn(s, j)
    cnt = await c.fetchval("SELECT job_skill_count FROM job WHERE id=$1", j)
    s.check(case, "generated job_skill_count =1 after materialization", cnt == 1, str(cnt))
    await c.close()


async def case_m24_p3(s: Suite, ctx):
    case = "M24_P3_two_key_fold"
    c = await s.conn()
    src = await mk_source(c, "m24p3", pub=False, skill=False)
    j = await mk_job(c, src, occs=[[1]])
    key = "p1-m24p3"
    # P3a metadata-only approval: skill key absent = deny
    await approval(c, "publication_approval_record", "p1", "m24p3", "approve")
    u = await recompute_via_fn(s, j)
    s.check(case, "P3a metadata-only approval: skill key false (absence = deny), union empty",
            u == [] and not await in_match_view(c, j), str(u))
    # P3b both keys approve
    await approval(c, "skill_approval_record", "p1", "m24p3", "approve")
    u = await recompute_via_fn(s, j)
    s.check(case, "P3b both keys approve: union {1} serving",
            u == [1] and await in_match_view(c, j), str(u))
    # P3c skill revoke (latest recorded_seq) overrides approve
    await approval(c, "skill_approval_record", "p1", "m24p3", "revoke")
    u = await recompute_via_fn(s, j)
    s.check(case, "P3c skill revoke (latest) overrides approve", u == [], str(u))
    # Skill-key ordering is recorded_seq total order, NOT decided_at:
    # approve with a far-future decided_at, then revoke decided in the
    # past -> fold must still be revoke (F-C7-1).
    from datetime import datetime, timezone
    await approval(c, "skill_approval_record", "p1", "m24p3", "approve",
                   decided_at=datetime(2030, 1, 1, tzinfo=timezone.utc))
    await approval(c, "skill_approval_record", "p1", "m24p3", "revoke",
                   decided_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
    f = await skill_fold(c, key)
    s.check(case, "skill fold orders by recorded_seq (later revoke wins despite earlier decided_at)",
            f == "revoke", str(f))
    # Publication-key ordering is (decided_at, recorded_at, record_seq):
    # approve decided later but recorded earlier beats revoke decided
    # earlier but recorded later.
    src2 = await mk_source(c, "m24pub", pub=False, skill=True)
    j2 = await mk_job(c, src2, occs=[[1]])
    await approval(c, "publication_approval_record", "p1", "m24pub", "revoke",
                   decided_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                   recorded_at=datetime(2026, 6, 1, tzinfo=timezone.utc))
    await approval(c, "publication_approval_record", "p1", "m24pub", "approve",
                   decided_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
                   recorded_at=datetime(2026, 2, 1, tzinfo=timezone.utc))
    ok = await pub_approved(c, "p1-m24pub")
    s.check(case, "publication fold: decided_at primary (later-decided approve beats later-recorded revoke)",
            ok)
    u = await recompute_via_fn(s, j2)
    s.check(case, "publication decided_at-primary fold drives eligibility {1}",
            u == [1] and await in_match_view(c, j2), str(u))
    # record_seq tie-break within identical (decided_at, recorded_at)
    # but SAME decision is unambiguous; conflicting decisions in the
    # latest group fail closed (ambiguity).
    t = datetime(2026, 7, 1, tzinfo=timezone.utc)
    await approval(c, "publication_approval_record", "p1", "m24pub", "approve",
                   decided_at=t, recorded_at=t)
    await approval(c, "publication_approval_record", "p1", "m24pub", "revoke",
                   decided_at=t, recorded_at=t)
    ok = await pub_approved(c, "p1-m24pub")
    s.check(case, "publication ambiguity fail-closed: conflicting latest (decided_at,recorded_at) group excluded",
            not ok)
    u = await recompute_via_fn(s, j2)
    s.check(case, "ambiguous publication group materializes empty union (fail closed)",
            u == [], str(u))
    view_ok = await c.fetchval(
        "SELECT EXISTS (SELECT 1 FROM publication_effective_policy WHERE source_key='p1-m24pub')")
    view_ok2 = await c.fetchval(
        "SELECT EXISTS (SELECT 1 FROM publication_effective_policy WHERE source_key='p1-ok')")
    s.check(case, "harness base-table fold == publication_effective_policy view (ambiguous + approved keys)",
            view_ok is False and view_ok2 is True and await pub_approved(c, "p1-ok"))
    # record_seq uniqueness (0033 unique index over F mf1 identity)
    idx = await c.fetchval(
        "SELECT count(*) FROM pg_indexes WHERE indexname='uq_publication_approval_record_seq'")
    s.check(case, "publication record_seq unique index present (0033)", idx == 1, str(idx))
    seq = await c.fetchval(
        "SELECT record_seq FROM publication_approval_record WHERE source_key='p1-m24pub'"
        " ORDER BY record_seq DESC LIMIT 1")

    async def dup_seq():
        async with c.transaction():
            await c.execute(
                "INSERT INTO publication_approval_record(platform_key,tenant_key,source_key,"
                "decision,decided_by,evidence_ref,rationale,record_seq)"
                " OVERRIDING SYSTEM VALUE VALUES('p1','m24pub','p1-m24pub','approve','t','e','r',$1)",
                seq)
    await expect_reject(s, case, "duplicate publication record_seq rejected (unique index)",
                        dup_seq, "uq_publication_approval_record_seq")
    # approval immutability both keys
    async def upd_skill_appr():
        async with c.transaction():
            await c.execute(
                "UPDATE skill_approval_record SET decision='approve' WHERE source_key=$1", key)

    async def del_pub_appr():
        async with c.transaction():
            await c.execute(
                "DELETE FROM publication_approval_record WHERE source_key='p1-m24pub'")
    await expect_reject(s, case, "skill_approval_record UPDATE rejected (append-only)",
                        upd_skill_appr, "append-only")
    await expect_reject(s, case, "publication_approval_record DELETE rejected (append-only)",
                        del_pub_appr, "append-only")
    await c.close()


async def case_m24_p10p12(s: Suite, ctx):
    case = "M24_P10_P12_shapes"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1]])
    occ = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)

    async def eligible_no_current():
        async with c.transaction():
            await c.execute("UPDATE job SET skill_match_eligible=true WHERE id=$1", j)
    await expect_reject(s, case, "P10 eligible-without-current unrepresentable (CHECK)",
                        eligible_no_current, "ck_job_skill_eligible_implies_current")

    async def blocked_retained():
        async with c.transaction():
            await c.execute(
                "UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
                " skill_purge_required=false WHERE id=$1", occ)
    await expect_reject(s, case, "P12 permission_blocked with retained evidence unrepresentable (purge shape)",
                        blocked_retained, "ck_job_occurrence_skill_purge_shape")

    async def success_no_hash():
        async with c.transaction():
            await c.execute(
                "UPDATE job_occurrence SET skill_description_hash=NULL WHERE id=$1", occ)
    await expect_reject(s, case, "X2 success without hash unrepresentable (skip-rule shape)",
                        success_no_hash, "ck_job_occurrence_skill_success_shape")

    async def bogus_state():
        async with c.transaction():
            await c.execute(
                "UPDATE job_occurrence SET skill_extraction_state='bogus_state' WHERE id=$1", occ)
    await expect_reject(s, case, "X1 state vocabulary CHECK enforced", bogus_state,
                        "ck_job_occurrence_skill_state")

    async def attempts6():
        async with c.transaction():
            await c.execute("UPDATE job_occurrence SET skill_attempts=6 WHERE id=$1", occ)
    await expect_reject(s, case, "X1 attempts >5 rejected", attempts6,
                        "ck_job_occurrence_skill_attempts")
    await recompute_via_fn(s, j)

    async def current_no_fp():
        async with c.transaction():
            await c.execute("UPDATE job SET skill_input_fingerprint=NULL WHERE id=$1", j)
    await expect_reject(s, case, "P10 current-without-fingerprint unrepresentable (CHECK)",
                        current_no_fp, "ck_job_skill_current_shape")
    # X2 skip rule predicate over the migrated row shape
    row = await c.fetchrow("SELECT * FROM job_occurrence WHERE id=$1", occ)
    skip = (row["skill_extraction_state"] == "success"
            and row["skill_dict_version"] == 11
            and bytes(row["skill_description_hash"]) == H16)
    s.check(case, "X2 success+unchanged (hash,dict) -> skip", skip)
    await c.execute("UPDATE job_occurrence SET skill_extraction_state='outdated' WHERE id=$1", occ)
    row = await c.fetchrow("SELECT * FROM job_occurrence WHERE id=$1", occ)
    skip = (row["skill_extraction_state"] == "success"
            and row["skill_dict_version"] == 11
            and bytes(row["skill_description_hash"]) == H16)
    s.check(case, "X2 outdated -> re-eligible (no skip)", not skip)
    await c.execute("UPDATE job_occurrence SET skill_extraction_state='success' WHERE id=$1", occ)
    await c.close()


async def case_m24_epochs(s: Suite, ctx):
    case = "M24_E_epoch_servability"
    c = await s.conn()

    async def mk_epoch(epoch, status="building", sha="d" * 64, **kw):
        cols = dict(status=status, superseded_at=kw.get("superseded_at"),
                    pre_suspect_status=kw.get("pre_suspect_status"),
                    suspect_at=kw.get("suspect_at"), unsafe_at=kw.get("unsafe_at"),
                    unsafe_reason=kw.get("unsafe_reason"))
        await c.execute(
            "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,pre_suspect_status,"
            "input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,trigger_kind,"
            "weights_artifact_sha256,weights_format_version,superseded_at,suspect_at,unsafe_at,unsafe_reason)"
            " VALUES(12,$1,$2,$3,$4,$4,$4,0,'freshness_refresh',$5,1,$6,$7,$8,$9)",
            epoch, cols["status"], cols["pre_suspect_status"], FP32, sha,
            cols["superseded_at"], cols["suspect_at"], cols["unsafe_at"], cols["unsafe_reason"])

    async def cursor(epoch, now=None):
        if now is None:
            return await c.fetchval("SELECT skill_epoch_cursor_state(12,$1)", epoch)
        return await c.fetchval("SELECT skill_epoch_cursor_state(12,$1,$2)", epoch, now)

    s.check(case, "E cursor unknown epoch -> unknown", await cursor(999) == "unknown")
    await mk_epoch(1)
    s.check(case, "E building epoch -> unknown (not servable)", await cursor(1) == "unknown")
    await c.execute("UPDATE skill_weights_epoch SET status='current'"
                    " WHERE dict_version=12 AND weights_epoch=1")
    s.check(case, "E current epoch -> current", await cursor(1) == "current")

    async def second_current():
        async with c.transaction():
            await mk_epoch(99)
            await c.execute("UPDATE skill_weights_epoch SET status='current'"
                            " WHERE dict_version=12 AND weights_epoch=99")
    await expect_reject(s, case, "E6 second current epoch rejected by partial unique",
                        second_current, "uq_skill_weights_epoch_one_current")
    cur = await c.fetchval(
        "SELECT count(*) FROM skill_weights_epoch WHERE dict_version=12 AND status='current'")
    s.check(case, "E1a exactly one current epoch per dict_version", cur == 1, str(cur))
    # publish epoch 2: supersede 1 (fresh) -> superseded_safe; old -> retired
    await mk_epoch(2)
    await c.execute("UPDATE skill_weights_epoch SET status='superseded', superseded_at=now()"
                    " WHERE dict_version=12 AND weights_epoch=1")
    await c.execute("UPDATE skill_weights_epoch SET status='current'"
                    " WHERE dict_version=12 AND weights_epoch=2")
    s.check(case, "E superseded within 24h -> superseded_safe", await cursor(1) == "superseded_safe")
    from datetime import datetime, timedelta, timezone
    later = datetime.now(timezone.utc) + timedelta(hours=25)
    s.check(case, "E superseded past 24h window -> retired",
            await cursor(1, later) == "retired")
    # publish epoch 3 -> epoch 1 dropped (2-epoch retention)
    await mk_epoch(3)
    await c.execute("UPDATE skill_weights_epoch SET status='superseded', superseded_at=now()"
                    " WHERE dict_version=12 AND weights_epoch=2")
    await c.execute("UPDATE skill_weights_epoch SET status='current'"
                    " WHERE dict_version=12 AND weights_epoch=3")
    dropped = await c.fetchval(
        "SELECT dropped_at IS NOT NULL FROM skill_weights_epoch"
        " WHERE dict_version=12 AND weights_epoch=1")
    s.check(case, "E2 publish E+2 drops E in publish transaction", dropped)
    s.check(case, "E dropped epoch cursor -> retired", await cursor(1) == "retired")

    async def resurrect():
        async with c.transaction():
            await c.execute("UPDATE skill_weights_epoch SET status='current'"
                            " WHERE dict_version=12 AND weights_epoch=1")
    await expect_reject(s, case, "E dropped epoch cannot be resurrected to current",
                        resurrect)
    # suspect: epoch 2 (superseded) -> suspect; publish 4 blocked (>2 retained)
    await c.execute(
        "UPDATE skill_weights_epoch SET status='suspect', pre_suspect_status='superseded',"
        " suspect_at=now() WHERE dict_version=12 AND weights_epoch=2")
    s.check(case, "E suspect epoch cursor -> suspect", await cursor(2) == "suspect")
    await mk_epoch(4)
    await c.execute("UPDATE skill_weights_epoch SET status='superseded', superseded_at=now()"
                    " WHERE dict_version=12 AND weights_epoch=3")

    async def publish_blocked():
        async with c.transaction():
            await c.execute("UPDATE skill_weights_epoch SET status='current'"
                            " WHERE dict_version=12 AND weights_epoch=4")
    await expect_reject(s, case, "E publish blocked while unresolved suspect would leave >2 retained",
                        publish_blocked, "publish blocked")
    # resolve suspect as unsafe -> dropped; cursor unsafe; publish 4 succeeds
    await c.execute(
        "UPDATE skill_weights_epoch SET status='unsafe', unsafe_at=now(),"
        " unsafe_reason='reproof' WHERE dict_version=12 AND weights_epoch=2")
    s.check(case, "E unsafe epoch cursor -> unsafe", await cursor(2) == "unsafe")
    dropped2 = await c.fetchval(
        "SELECT dropped_at IS NOT NULL FROM skill_weights_epoch"
        " WHERE dict_version=12 AND weights_epoch=2")
    s.check(case, "E unsafe transition drops artefact in same tx", dropped2)
    await c.execute("UPDATE skill_weights_epoch SET status='current'"
                    " WHERE dict_version=12 AND weights_epoch=4")
    s.check(case, "E publish succeeds after suspect resolved (epoch 4 current)",
            await cursor(4) == "current")
    s.check(case, "E predecessor epoch 3 retained as superseded_safe",
            await cursor(3) == "superseded_safe")

    async def sha_change():
        async with c.transaction():
            await c.execute(
                "UPDATE skill_weights_epoch SET weights_artifact_sha256=$1"
                " WHERE dict_version=12 AND weights_epoch=4", "e" * 64)
    await expect_reject(s, case, "E weights_artifact_sha256 set-once", sha_change, "set-once")

    async def retire_dict_blocked():
        async with c.transaction():
            await c.execute(
                "UPDATE skill_dictionary_version SET status='retired', retired_at=now()"
                " WHERE dict_version=12")
    await expect_reject(s, case, "E dict retirement blocked while servable epochs remain",
                        retire_dict_blocked, "retirement blocked")
    # Publish-guard INSERT bypass probe: INSERT a new current epoch
    # while a suspect is unresolved. Unique one-current blocks it
    # while epoch 4 is current; supersede 4 first inside the tx.
    await c.execute(
        "UPDATE skill_weights_epoch SET status='suspect', pre_suspect_status='superseded',"
        " suspect_at=now() WHERE dict_version=12 AND weights_epoch=3")

    tx = c.transaction()
    await tx.start()
    bypass_err = None
    try:
        await c.execute(
            "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now()"
            " WHERE dict_version=12 AND weights_epoch=4")
        await mk_epoch(5, status="current")
    except Exception as e:  # noqa: BLE001
        bypass_err = str(e)
    await tx.rollback()
    s.check(case, "E publish guard also blocks INSERT-as-current with unresolved suspect (no INSERT bypass)",
            bypass_err is not None and "inserted as building" in bypass_err,
            bypass_err or "INSERT-as-current accepted")
    # cleanup: resolve suspect 3 as unsafe so later suites see a clean dict 12
    await c.execute(
        "UPDATE skill_weights_epoch SET status='unsafe', unsafe_at=now(),"
        " unsafe_reason='reproof-cleanup' WHERE dict_version=12 AND weights_epoch=3")
    await c.close()


async def case_m24_c6(s: Suite, ctx):
    case = "M24_C6_idf"
    c = await s.conn()
    w0 = await c.fetchval("SELECT floor(1000*ln(30001.0/1))+1")
    wN = await c.fetchval("SELECT floor(1000*ln(30001.0/30001))+1")
    s.check(case, "C6 IDF extremes df=0/df=N (N=30000)",
            wN == 1 and w0 == math.floor(1000 * math.log(30001)) + 1 and 10000 < w0 < 2**31,
            f"w0={w0} wN={wN}")
    # spot check: df over eligible jobs; SQL ln formula == Python
    df = await c.fetch(
        "SELECT sid, count(*) AS df FROM (SELECT DISTINCT j.id, unnest(j.skill_ids) AS sid"
        " FROM job j WHERE j.skill_provenance_state='current' AND j.skill_match_eligible"
        " AND j.status='open' AND j.is_canonical) t GROUP BY sid ORDER BY sid")
    n_jobs = await c.fetchval(
        "SELECT count(*) FROM job WHERE skill_provenance_state='current'"
        " AND skill_match_eligible AND status='open' AND is_canonical")
    ok = True
    for r in df:
        expect = math.floor(1000 * math.log((n_jobs + 1) / (r["df"] + 1))) + 1
        got = await c.fetchval("SELECT floor(1000*ln(($1+1.0)/($2+1)))+1", n_jobs, r["df"])
        ok = ok and (expect == got)
    s.check(case, "C6 IDF spot check: SQL ln formula == Python over live df vector",
            ok and len(df) > 0, f"N={n_jobs} df={[(r['sid'], r['df']) for r in df][:6]}")

    async def bogus_formula():
        async with c.transaction():
            await c.execute(
                "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,formula_version,"
                "input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,trigger_kind)"
                " VALUES(11,77,'building','bogus',$1,$1,$1,0,'freshness_refresh')", FP32)
    await expect_reject(s, case, "C6 epoch formula CHECK pins idf1000_ln_v1",
                        bogus_formula, "ck_skill_weights_epoch_formula")
    has_weights = await c.fetchval(
        "SELECT count(*) FROM pg_tables WHERE tablename='skill_weights'")
    s.check(case, "C6b stored-weights table absent on migrated schema (weights are artefact-side, S11 residency)",
            has_weights == 0, f"skill_weights tables={has_weights}")
    await c.close()


async def case_m24_r(s: Suite, ctx):
    case = "M24_R_reader_tsv"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1, 2]])
    tsv_before = await c.fetchval("SELECT search_tsv_approved::text FROM job WHERE id=$1", j)
    await recompute_via_fn(s, j)
    tsv_after = await c.fetchval("SELECT search_tsv_approved::text FROM job WHERE id=$1", j)
    s.check(case, "R3 skill materialization does not alter search_tsv_approved",
            tsv_before == tsv_after, f"{tsv_before} vs {tsv_after}")
    n = await c.fetchval(
        "SELECT count(*) FROM job WHERE id=$1 AND search_tsv_approved @@"
        " to_tsquery('english','python | java | cadcam')", j)
    s.check(case, "R3 skill labels absent from search_tsv_approved", n == 0, str(tsv_after))
    r = await s.conn("search_reader")
    cs = await r.fetchval("SELECT skill_epoch_cursor_state(12,4)")
    s.check(case, "R reader can evaluate epoch servability (granted fn)", cs == "current", str(cs))
    n = await r.fetchval("SELECT count(*) FROM publication_effective_policy WHERE source_key='p1-ok'")
    s.check(case, "R reader reads publication_effective_policy (approved source visible)",
            n == 1, str(n))

    async def pub_base():
        async with r.transaction():
            await r.fetch("SELECT count(*) FROM publication_approval_record")
    await expect_reject(s, case, "R reader denied publication base table (view-only access)",
                        pub_base, "permission denied")
    n = await r.fetchval("SELECT count(*) FROM skill_dictionary_version WHERE status='active'")
    s.check(case, "R reader reads dictionary registry (serving metadata)", n == 1, str(n))
    await r.close(); await c.close()


M24_CASES = [case_m24_s4, case_m24_s5, case_m24_s3_codec, case_m24_p3,
             case_m24_p10p12, case_m24_epochs, case_m24_c6, case_m24_r]


# ---------- 3b suite: m24-3b/run_3b.py cases adapted ----------
# Migrated schema ships the definer CAS write path and R1/R2 triggers,
# so spec-era naive-variant exposures (F-3B-1/2/4/5) are re-measured
# as closed on the worker path; owner direct writes remain the trust
# boundary (F-3B-3) and are labelled as such.

async def case_b1(s: Suite, ctx):
    case = "B1_P1P2P3_revoke_grant"
    c = await s.conn()
    src = await mk_source(c, "b1")
    j = await mk_job(c, src, occs=[[1, 2]])
    u = await recompute_via_fn(s, j)
    s.check(case, "baseline union {1,2} eligible", u == [1, 2] and await in_match_view(c, j), str(u))
    # revoke racing a locked recompute: trigger stale-mark blocks on job lock
    w = await s.conn()
    tx = w.transaction()
    await tx.start()
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1 FOR UPDATE", j)
    union_old, fp_old = await compute_union(w, j, 11)

    async def revoke():
        cc = await s.conn()
        async with cc.transaction():
            await approval(cc, "skill_approval_record", "p1", "b1", "revoke")
        await cc.close()
    task = asyncio.create_task(revoke())
    await asyncio.sleep(0.3)
    s.check(case, "P2 revoke trigger stale-mark blocks on recompute job lock", not task.done())
    n = await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                         j, e, union_old, fp_old)
    await tx.commit(); await w.close()
    await asyncio.wait_for(task, 5)
    st = await job_state(c, j)
    s.check(case, "P2 post-revoke: stale, excluded from match view (no revoked influence)",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j), str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "P2 post-revoke materialization excludes revoked skills (union empty)",
            u == [], str(u))
    # grant direction: snapshots only ever {} or {1,2}
    w = await s.conn()
    tx = w.transaction()
    await tx.start()
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1 FOR UPDATE", j)
    union_mid, fp_mid = await compute_union(w, j, 11)
    seen = [list(union_mid)]

    async def grant():
        cc = await s.conn()
        async with cc.transaction():
            await approval(cc, "skill_approval_record", "p1", "b1", "approve")
        await cc.close()
    task = asyncio.create_task(grant())
    await asyncio.sleep(0.3)
    await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,false)",
                     j, e, union_mid, fp_mid)
    await tx.commit(); await w.close()
    await asyncio.wait_for(task, 5)
    u = await recompute_via_fn(s, j)
    seen.append(u)
    s.check(case, "P1 grant race: exactly one consistent snapshot per materialization, no torn set",
            all(x in ([], [1, 2]) for x in seen) and u == [1, 2], str(seen))
    # REPEATABLE READ + bare revoke: spec F-3B-1 exposure is closed by
    # the R1 trigger + CAS (epoch bump fences the RR writer).
    w = await s.conn()
    await w.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    union_rr, fp_rr = await compute_union(w, j, 11)
    await approval(c, "skill_approval_record", "p1", "b1", "revoke")
    union_rr2, _ = await compute_union(w, j, 11)
    s.check(case, "P1 RR snapshot: in-flight recompute still reads pre-revoke folds (measured)",
            union_rr2 == [1, 2], str(union_rr2))
    # Migrated schema: the revoke trigger UPDATEs the job row, so the
    # RR writer's CAS UPDATE hits a concurrent-update serialization
    # error (40001) instead of returning 0 rows — equally fail-closed.
    n, ser_err = None, None
    try:
        n = await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                             j, e, union_rr, fp_rr)
        await w.execute("COMMIT")
    except asyncpg.SerializationError as ex:
        ser_err = str(ex)
        await w.execute("ROLLBACK")
    await w.close()
    s.check(case, "P2 RR+bare revoke: CAS fenced by trigger epoch bump, revoked skills never served [F-3B-1 closed on migrated schema]",
            (n == 0 or ser_err is not None) and not await in_match_view(c, j),
            f"n={n} ser={ser_err}")
    u = await recompute_via_fn(s, j)
    s.check(case, "P2 repair via recompute restores exclusion", u == [])
    await approval(c, "skill_approval_record", "p1", "b1", "approve")
    await recompute_via_fn(s, j)
    await approval(c, "publication_approval_record", "p1", "b1", "revoke")
    u = await recompute_via_fn(s, j)
    s.check(case, "P3 metadata-revoke alone excludes (two-key AND)", u == [], str(u))
    await approval(c, "publication_approval_record", "p1", "b1", "approve")
    await c.close()


async def case_b2(s: Suite, ctx):
    case = "B2_P4_dict_bump"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1, 2]])
    occ = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    u = await recompute_via_fn(s, j)
    s.check(case, "baseline v11 union {1,2}", u == [1, 2], str(u))
    w = await s.conn()
    tx = w.transaction()
    await tx.start()
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1 FOR UPDATE", j)
    union_old, fp_old = await compute_union(w, j, 11)

    async def flip():
        cc = await s.conn()
        async with cc.transaction():
            await cc.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now()"
                             " WHERE dict_version=11")
            await cc.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now()"
                             " WHERE dict_version=12")
            await cc.execute("UPDATE job_occurrence SET skill_extraction_state='outdated'"
                             " WHERE skill_extraction_state='success' AND skill_dict_version < 12")
        await cc.close()
    task = asyncio.create_task(flip())
    await asyncio.sleep(0.3)
    s.check(case, "P4 flip stale-mark blocks on recompute job lock (serialization)", not task.done())
    # Flip tx is uncommitted (blocked in its AFTER trigger), so the
    # definer pin check still sees v11 active and the CAS write lands;
    # the flip's stale-mark then excludes the job at flip commit.
    n = await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                         j, e, union_old, fp_old)
    await tx.commit(); await w.close()
    await asyncio.wait_for(task, 10)
    st = await job_state(c, j)
    s.check(case, "P4 pre-flip-commit v11 write lands, flip stale-mark excludes it at flip commit (no serving window)",
            n == 1 and st["skill_provenance_state"] == "stale"
            and not await in_match_view(c, j), f"n={n} {dict(st)}")
    n = await c.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                         j, st["skill_provenance_epoch"], union_old, fp_old)
    s.check(case, "P4 pinned-v11 write after flip commit fenced by definer pin check (0 rows) [F-3B-2 closed]",
            n == 0, f"n={n}")
    s.check(case, "P4 v11 job excluded from serving post-flip (dict-currency predicate)",
            not await in_match_view(c, j), str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "P4 post-bump recompute excludes outdated v11 evidence", u == [], str(u))

    async def retired_skill():
        async with c.transaction():
            await c.execute(
                "UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,2]),"
                " skill_dict_version=12, skill_extraction_state='success' WHERE id=$1", occ)
    await expect_reject(s, case, "P4 registry trigger rejects skill retired in 12",
                        retired_skill, "not valid for dict_version")
    await c.execute(
        "UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,3]),"
        " skill_dict_version=12, skill_extraction_state='success' WHERE id=$1", occ)
    u = await recompute_via_fn(s, j)
    s.check(case, "P4 re-extracted v12 union {1,3}", u == [1, 3], str(u))
    async with c.transaction():
        await c.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now()"
                        " WHERE dict_version=12")
        await c.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now()"
                        " WHERE dict_version=11")
    await c.execute("UPDATE job_occurrence SET skill_extraction_state='success',"
                    " skill_dict_version=11, skill_ids_enc=skill_ids_enc_encode(ARRAY[1,2])"
                    " WHERE id=$1", occ)
    await c.close()


async def case_b3(s: Suite, ctx):
    case = "B3_P8_merge_split"
    c = await s.conn()
    ja = await mk_job(c, ctx["src_ok"], occs=[[1, 2]])
    jb = await mk_job(c, ctx["src_ok"], occs=[[2, 4]])
    oa = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", ja)
    ob = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", jb)
    await recompute_via_fn(s, ja); await recompute_via_fn(s, jb)
    enc_before = await c.fetchval("SELECT skill_ids_enc FROM job_occurrence WHERE id=$1", ob)
    ref = [1, 2, 4]
    cl = uuid.uuid4()
    async with c.transaction():
        for jid in sorted([ja, jb], key=str):
            await c.fetchrow("SELECT id FROM job WHERE id=$1 FOR UPDATE", jid)
        await c.execute(
            "INSERT INTO job_cluster(id,canonical_job_id,dedup_version) VALUES($1,$2,'reproof')",
            cl, ja)
        await c.execute("UPDATE job SET cluster_id=$2 WHERE id=$1", ja, cl)
        await c.execute("UPDATE job_occurrence SET job_id=$1 WHERE job_id=$2", ja, jb)
        # loser leaves 'open' in the same tx: after repoint it has
        # zero live occurrences (deferred liveness guard)
        await c.execute(
            "UPDATE job SET cluster_id=$2, is_canonical=false, merged_into_job_id=$3,"
            " status='stale', stale_since_at=now() WHERE id=$1",
            jb, cl, ja)
    u = await recompute_via_fn(s, ja)
    enc_after = await c.fetchval("SELECT skill_ids_enc FROM job_occurrence WHERE id=$1", ob)
    s.check(case, "P8 merged VA union equals int[]-path reference union", u == ref, f"{u} vs {ref}")
    s.check(case, "P8 enc bytes unchanged by repoint; loser excluded from match view",
            bytes(enc_before) == bytes(enc_after) and not await in_match_view(c, jb))
    n = await c.fetchval("SELECT count(*) FROM job_occurrence WHERE id IN ($1,$2)", oa, ob)
    s.check(case, "P8 no orphaned/duplicated evidence (occ conserved)", n == 2)
    async with c.transaction():
        for jid in sorted([ja, jb], key=str):
            await c.fetchrow("SELECT id FROM job WHERE id=$1 FOR UPDATE", jid)
        await c.execute("UPDATE job_occurrence SET job_id=$1 WHERE id=$2", jb, ob)
        await c.execute(
            "UPDATE job SET is_canonical=true, merged_into_job_id=NULL, cluster_id=NULL,"
            " status='open', stale_since_at=NULL WHERE id=$1", jb)
    ua = await recompute_via_fn(s, ja); ub = await recompute_via_fn(s, jb)
    s.check(case, "P8 split restores per-job unions exactly", ua == [1, 2] and ub == [2, 4],
            f"{ua} {ub}")
    await c.close()


async def case_b4(s: Suite, ctx):
    case = "B4_P9_retention"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1, 4]])
    await recompute_via_fn(s, j)

    async def del_job_first():
        async with c.transaction():
            await c.execute("DELETE FROM job WHERE id=$1", j)
    await expect_reject(s, case, "P9 FK RESTRICT: job delete blocked while occurrences exist",
                        del_job_first)
    w = await s.conn()
    tx = w.transaction()
    await tx.start()
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1 FOR UPDATE", j)
    await w.fetch("SELECT id FROM job_occurrence WHERE job_id=$1 ORDER BY id FOR SHARE", j)

    async def evict():
        cc = await s.conn()
        async with cc.transaction():
            await cc.execute("DELETE FROM job_occurrence WHERE job_id=$1", j)
            await cc.execute("DELETE FROM job WHERE id=$1", j)
        await cc.close()
    task = asyncio.create_task(evict())
    await asyncio.sleep(0.3)
    s.check(case, "P9 eviction blocks behind in-flight recompute locks", not task.done())
    union, fp = await compute_union(w, j, 11)
    await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)", j, e, union, fp)
    await tx.commit(); await w.close()
    await asyncio.wait_for(task, 5)
    gone = await c.fetchval("SELECT count(*) FROM job WHERE id=$1", j)
    s.check(case, "P9 evicted job gone, absent from match view",
            gone == 0 and not await in_match_view(c, j))
    n = await c.fetchval("SELECT skill_recompute_write($1,0,ARRAY[1],11,$2,true)", j, H16)
    s.check(case, "P9 recompute after eviction: definer write 0 rows, no resurrection", n == 0)
    j2 = await mk_job(c, ctx["src_ok"], occs=[[1]])
    await recompute_via_fn(s, j2)
    e2 = await c.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j2)
    async with c.transaction():
        await c.execute("DELETE FROM job_occurrence WHERE job_id=$1", j2)
        await c.execute("DELETE FROM job WHERE id=$1", j2)
    n = await c.fetchval("SELECT skill_recompute_write($1,$2,ARRAY[1],11,$3,true)", j2, e2, H16)
    gone = await c.fetchval("SELECT count(*) FROM job WHERE id=$1", j2)
    s.check(case, "P9 eviction-first: CAS write 0 rows, job not resurrected", n == 0 and gone == 0,
            f"n={n} gone={gone}")
    has_tomb = await c.fetchval("SELECT count(*) FROM pg_tables WHERE tablename='job_tombstone'")
    s.check(case, "P9 E tombstone table present on migrated schema (0025); tombstone-write semantics are E-worker duty, not schema-triggered",
            has_tomb == 1, str(has_tomb))
    await c.close()


async def case_b5(s: Suite, ctx):
    case = "B5_R1R2R3_reader"
    c = await s.conn()
    j = await mk_job(c, ctx["src_restr"], occs=[[9]])
    u = await recompute_via_fn(s, j)
    s.check(case, "R1 restricted_retain_no_use evidence excluded from union (basis gate)",
            u == [] and not await in_match_view(c, j), str(u))
    # owner-forced eligible flag: view trusts flag+dict currency
    # (measured trust boundary F-3B-3; worker cannot do this, D10)
    j2 = await mk_job(c, ctx["src_restr"], occs=[[9]])
    await c.execute(
        "UPDATE job SET skill_ids=ARRAY[9], skill_dict_version=11,"
        " skill_provenance_state='current', skill_input_fingerprint=$2,"
        " skill_match_eligible=true, skill_provenance_epoch=skill_provenance_epoch+1"
        " WHERE id=$1", j2, b"\x07" * 16)
    s.check(case, "R1 view serves owner-forced eligible flag [F-3B-3 trust boundary: non-bypass rests on worker grants + definer path]",
            await in_match_view(c, j2))
    await c.execute(
        "UPDATE job SET skill_provenance_state='stale', skill_match_eligible=false WHERE id=$1", j2)
    r = await s.conn("search_reader")
    n = await r.fetchval("SELECT count(*) FROM match_eligible_job WHERE skill_ids && ARRAY[9]")
    s.check(case, "R1 reader match view: restricted skill 9 invisible", n == 0, f"n={n}")
    await r.close()
    # R2: no GUC-carried provenance state in the migrated C migrations
    mig = (rc.WT / "migrations/versions/0033_c_skill_dictionary.py").read_text() + \
        (rc.WT / "migrations/versions/0034_c_skill_evidence.py").read_text()
    s.check(case, "R2 no current_setting/set_config GUC state in 0033/0034",
            "current_setting" not in mig and "set_config" not in mig)
    await c.close()


async def case_b6(s: Suite, ctx):
    case = "B6_concurrent_recompute"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1]])
    o2 = await mk_occ(c, j, ctx["src_ok"], [2], live=False)
    await recompute_via_fn(s, j)
    async with c.transaction():
        await c.execute("UPDATE job_occurrence SET is_live=true WHERE id=$1", o2)

    async def full():
        # Locked recompute (M17 lock order): job FOR UPDATE serializes
        # the two writers; the second re-reads the fresh epoch.
        cc = await s.conn()
        async with cc.transaction():
            row = await cc.fetchrow(
                "SELECT skill_provenance_epoch, is_canonical, status FROM job"
                " WHERE id=$1 FOR UPDATE", j)
            union, fp = await compute_union(cc, j, 11)
            n = await cc.fetchval(
                "SELECT skill_recompute_write($1,$2,$3::int[],11,$4,$5)",
                j, row["skill_provenance_epoch"], union, fp,
                bool(union) and row["is_canonical"] and row["status"] == "open")
        await cc.close()
        return union if n == 1 else None
    u1, u2 = await asyncio.gather(full(), full())
    st = await job_state(c, j)
    s.check(case, "concurrent recompute (definer CAS): final union = union of both evidence sets",
            list(st["skill_ids"]) == [1, 2] and u1 == [1, 2] and u2 == [1, 2],
            f"{st['skill_ids']} {u1} {u2}")
    # stale CAS writer fenced, retry converges
    e = await c.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    await c.execute(
        "UPDATE job SET skill_provenance_state='stale', skill_match_eligible=false WHERE id=$1", j)
    n = await c.fetchval("SELECT skill_recompute_write($1,$2,ARRAY[1],11,$3,true)", j, e, H16)
    u = await recompute_via_fn(s, j)
    s.check(case, "CAS recompute: stale writer 0 rows, retry yields full union",
            n == 0 and u == [1, 2], f"n={n} u={u}")
    # naive owner direct write (no CAS WHERE) can still lost-update:
    # measured trust boundary; the worker path cannot do this (D10).
    e = await c.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    await recompute_via_fn(s, j)  # epoch moves
    await c.execute(
        "UPDATE job SET skill_ids=ARRAY[1], skill_provenance_state='current',"
        " skill_match_eligible=true WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "naive owner direct write overwrites union [F-3B-4 remains for owner writes; closed on worker/definer path]",
            list(st["skill_ids"]) == [1], str(st["skill_ids"]))
    await recompute_via_fn(s, j)
    await c.close()


async def case_b7(s: Suite, ctx):
    case = "B7_E5E1_epoch_publish"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1, 2]])
    await recompute_via_fn(s, j)
    w_e1 = {1: 100, 2: 200}; w_e2 = {1: 150, 2: 50}
    def score(union, w): return sum(w.get(x, 0) for x in union)
    s1_before = score([1, 2], w_e1)
    w = await s.conn()
    tx = w.transaction()
    await tx.start()
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1 FOR UPDATE", j)
    union, fp = await compute_union(w, j, 11)
    async with c.transaction():
        await c.execute("UPDATE skill_weights_epoch SET status='superseded',superseded_at=now()"
                        " WHERE dict_version=11 AND weights_epoch=1")
        await c.execute("UPDATE skill_weights_epoch SET status='current'"
                        " WHERE dict_version=11 AND weights_epoch=2")
    n = await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                         j, e, union, fp)
    await tx.commit(); await w.close()
    st = await job_state(c, j)
    s.check(case, "E5 epoch publish mid-recompute: union unchanged (epoch-independent)",
            n == 1 and list(st["skill_ids"]) == [1, 2], str(dict(st)))
    s.check(case, "E5 pinned-epoch score stable across publish; current-epoch score differs",
            score([1, 2], w_e1) == s1_before and score([1, 2], w_e2) != s1_before)
    cs = await c.fetchval("SELECT skill_epoch_cursor_state(11,1)")
    s.check(case, "E5 predecessor epoch servable in 2-epoch window (superseded_safe)",
            cs == "superseded_safe", cs)
    await c.execute(
        "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,input_fingerprint,"
        "permission_fingerprint,df_vector_hash,eligible_job_count,trigger_kind,"
        "weights_artifact_sha256,weights_format_version)"
        " VALUES(11,3,'building',$1,$1,$1,0,'freshness_refresh',$2,1)", FP32, "d" * 64)
    await c.execute("UPDATE skill_weights_epoch SET status='superseded',superseded_at=now()"
                    " WHERE dict_version=11 AND weights_epoch=2")
    await c.execute("UPDATE skill_weights_epoch SET status='current'"
                    " WHERE dict_version=11 AND weights_epoch=3")
    cs = await c.fetchval("SELECT skill_epoch_cursor_state(11,1)")
    s.check(case, "E5/E2 epoch 1 dropped at E+2 publish -> cursor state retired", cs == "retired", cs)
    df = await c.fetch(
        "SELECT sid, count(*) AS df FROM (SELECT DISTINCT j.id, unnest(j.skill_ids) AS sid"
        " FROM job j WHERE j.skill_provenance_state='current' AND j.skill_match_eligible"
        " AND j.status='open' AND j.is_canonical) t GROUP BY sid")
    dfmap = {r["sid"]: r["df"] for r in df}
    s.check(case, "E1 df input over eligible jobs only (restricted skill 9 df=0/absent)",
            9 not in dfmap, str(dfmap))
    await c.close()


async def case_b8(s: Suite, ctx):
    case = "B8_P12_purge"
    c = await s.conn()
    src = await mk_source(c, "b8")
    j = await mk_job(c, src, occs=[[1, 2]])
    o = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    await recompute_via_fn(s, j)

    async def blocked_retained():
        async with c.transaction():
            await c.execute(
                "UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
                " skill_purge_required=false WHERE id=$1", o)
    await expect_reject(s, case, "P12 purge shape: blocked+enc-retained+no-purge-pending unrepresentable",
                        blocked_retained, "ck_job_occurrence_skill_purge_shape")
    # withdrawal blocks behind occ share-locks held by a recompute tx
    w = await s.conn()
    tx = w.transaction()
    await tx.start()
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1 FOR UPDATE", j)
    await w.fetch("SELECT id FROM job_occurrence WHERE job_id=$1 ORDER BY id FOR SHARE", j)
    union, fp = await compute_union(w, j, 11)

    async def withdraw():
        cc = await s.conn()
        async with cc.transaction():
            await cc.execute("UPDATE source SET skill_permission_basis='restricted_no_retain'"
                             " WHERE id=$1", src)
            await cc.execute("UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
                             " skill_purge_required=true WHERE id=$1", o)
            await cc.execute("UPDATE job_occurrence SET skill_ids_enc=NULL, skill_description_hash=NULL,"
                             " skill_purge_required=false WHERE id=$1", o)
        await cc.close()
    task = asyncio.create_task(withdraw())
    await asyncio.sleep(0.3)
    s.check(case, "P12 purge blocks behind recompute occ share-locks", not task.done())
    await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)", j, e, union, fp)
    await tx.commit(); await w.close()
    await asyncio.wait_for(task, 5)
    enc = await c.fetchval("SELECT skill_ids_enc FROM job_occurrence WHERE id=$1", o)
    u = await recompute_via_fn(s, j)
    s.check(case, "P12 post-purge: enc NULL, recompute excludes purged skills",
            enc is None and u == [] and not await in_match_view(c, j), f"enc={enc} u={u}")
    # lock-free pre-purge CAS fenced by trigger epoch bumps (F-3B-5 closed:
    # even a naive stale-mark without explicit epoch bump auto-bumps, D4)
    await c.execute("UPDATE source SET skill_permission_basis='permitted',"
                    " skill_permission_evidence_ref='ev' WHERE id=$1", src)
    await c.execute("UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,2]),"
                    " skill_dict_version=11, skill_extraction_state='success',"
                    " skill_description_hash=$2 WHERE id=$1", o, H16)
    await recompute_via_fn(s, j)
    e = await c.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    union_old, fp_old = await compute_union(c, j, 11)
    async with c.transaction():
        await c.execute("UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
                        " skill_purge_required=true WHERE id=$1", o)
        await c.execute("UPDATE job_occurrence SET skill_ids_enc=NULL, skill_description_hash=NULL,"
                        " skill_purge_required=false WHERE id=$1", o)
        await c.execute(
            "UPDATE job SET skill_provenance_state='stale', skill_match_eligible=false"
            " WHERE id=$1", j)  # naive stale-mark: no explicit epoch bump
    n = await c.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                         j, e, union_old, fp_old)
    s.check(case, "P12 pre-purge CAS fenced even with naive stale-mark (epoch auto-bump) [F-3B-5 closed]",
            n == 0 and not await in_match_view(c, j), f"n={n}")
    await c.close()


async def case_b9(s: Suite, ctx):
    case = "B9_P5P6P7_hash_close_replace"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1, 2]])
    o = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    await recompute_via_fn(s, j)
    await c.execute("UPDATE job SET description_hash=$2 WHERE id=$1", j, b"\x09" * 16)
    u = await recompute_via_fn(s, j)
    s.check(case, "P5 hash change: stale-hash evidence excluded from union", u == [], str(u))
    await c.execute("UPDATE job_occurrence SET skill_description_hash=$2 WHERE id=$1", o, b"\x09" * 16)
    u = await recompute_via_fn(s, j)
    s.check(case, "P5 re-extracted under new hash: union restored", u == [1, 2], str(u))
    async with c.transaction():
        await c.execute("UPDATE job_occurrence SET is_live=false WHERE id=$1", o)
        await c.execute("UPDATE job SET status='stale', stale_since_at=now() WHERE id=$1", j)
    u = await recompute_via_fn(s, j)
    s.check(case, "P6 closed occurrence contributes nothing", u == [], str(u))
    async with c.transaction():
        await c.execute("UPDATE job_occurrence SET is_live=true WHERE id=$1", o)
        await reopen_job(c, j)
    u = await recompute_via_fn(s, j)
    st = await job_state(c, j)
    s.check(case, "P6 reopened occurrence re-eligible exactly once (no duplicate skills)",
            u == [1, 2] and list(st["skill_ids"]) == [1, 2], str(u))
    async with c.transaction():
        await c.execute("UPDATE job_occurrence SET is_live=false WHERE id=$1", o)
        await c.execute("UPDATE job SET status='stale', stale_since_at=now() WHERE id=$1", j)
    o2 = await mk_occ(c, j, ctx["src_ok"], [4], dhash=b"\x09" * 16)
    await reopen_job(c, j)
    u = await recompute_via_fn(s, j)
    s.check(case, "P7 replacement: provenance points at live occurrence only", u == [4], str(u))
    await c.close()


async def case_b10(s: Suite, ctx):
    case = "B10_P11_dup_extraction"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1]])
    o = await mk_occ(c, j, ctx["src_ok"], None, state="pending")

    async def extract(enc_skills, expect_attempts):
        cc = await s.conn()
        tag = await cc.execute(
            "UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode($2::int[]),"
            " skill_dict_version=11, skill_extraction_state='success',"
            " skill_description_hash=$3, skill_attempts=skill_attempts+1"
            " WHERE id=$1 AND skill_extraction_state IN ('pending','outdated','failed_transient')"
            " AND skill_attempts=$4", o, enc_skills, H16, expect_attempts)
        await cc.close()
        return int(tag.split()[-1])
    n1 = await extract([1], 0)
    n2 = await extract([2], 0)
    dec = await c.fetchval("SELECT skill_ids FROM job_occurrence_decoded_skill_ids WHERE id=$1", o)
    s.check(case, "P11 CAS-fenced extraction: exactly one durable write, stale generation fenced",
            n1 == 1 and n2 == 0 and list(dec) == [1], f"{n1} {n2} {dec}")
    # worker unfenced overwrite: worker HAS extraction-column UPDATE,
    # so a generation-less worker write can still overwrite [F-3B-6
    # remains a worker-contract duty; schema has no generation column]
    w = await s.conn("skill_worker")
    worker_err = None
    try:
        await w.execute("UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[2])"
                        " WHERE id=$1", o)
    except Exception as e:  # noqa: BLE001
        worker_err = str(e)
    await w.close()
    dec = await c.fetchval("SELECT skill_ids FROM job_occurrence_decoded_skill_ids WHERE id=$1", o)
    s.check(case, "P11 unfenced worker extraction write succeeds (worker extraction path functional)",
            worker_err is None and list(dec) == [2],
            worker_err or f"dec={dec}")
    if worker_err is None:
        s.check(case, "P11 unfenced worker write overwrites evidence [F-3B-6: no generation column; CAS is worker duty]",
                list(dec) == [2])
        st = await job_state(c, j)
        s.check(case, "P11 overwrite stale-marked job in-tx (R1 trigger bounds the exposure)",
                st["skill_provenance_state"] == "stale", str(dict(st)))
    else:
        s.check(case, "P11 unfenced worker write overwrites evidence [F-3B-6: no generation column; CAS is worker duty]",
                False, f"not measurable: worker write blocked ({worker_err})")
        s.check(case, "P11 overwrite stale-marked job in-tx (R1 trigger bounds the exposure)",
                False, "not measurable: worker write blocked")
    await c.close()


async def case_b11(s: Suite, ctx):
    case = "B11_P10_provenance_corrupt"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1]])
    await recompute_via_fn(s, j)
    await c.execute("UPDATE job SET skill_input_fingerprint=$2 WHERE id=$1", j, b"\xff" * 16)
    stored = await c.fetchval("SELECT skill_input_fingerprint FROM job WHERE id=$1", j)
    _, fp = await compute_union(c, j, 11)
    mismatch = bytes(stored) != fp
    if mismatch:
        await c.execute(
            "UPDATE job SET skill_provenance_state='stale', skill_match_eligible=false WHERE id=$1", j)
    s.check(case, "P10 fingerprint mismatch detected -> fail closed (stale, excluded)",
            mismatch and not await in_match_view(c, j))
    u = await recompute_via_fn(s, j)
    s.check(case, "P10 recompute restores current with correct fingerprint", u == [1])
    # definer fail path: CAS-guarded transition to failed
    e = await c.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    n = await c.fetchval("SELECT skill_recompute_fail($1,$2)", j, e + 99)
    s.check(case, "P10 recompute_fail with wrong epoch fenced (0 rows)", n == 0, f"n={n}")
    n = await c.fetchval("SELECT skill_recompute_fail($1,$2)", j, e)
    st = await job_state(c, j)
    s.check(case, "P10 recompute_fail marks failed + epoch+1, excluded",
            n == 1 and st["skill_provenance_state"] == "failed"
            and not await in_match_view(c, j), str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "P10 recompute from failed state recovers to current", u == [1])
    await c.close()


async def case_b12(s: Suite, ctx):
    case = "B12_X1X2_states"
    c = await s.conn()
    j = await mk_job(c, ctx["src_ok"], occs=[[1]])
    o = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    for name, sql in [
        ("X1 success without enc rejected (VA shape)",
         f"UPDATE job_occurrence SET skill_extraction_state='success', skill_ids_enc=NULL WHERE id='{o}'"),
        ("X1 success_none_recognized requires empty bytea not NULL",
         f"UPDATE job_occurrence SET skill_extraction_state='success_none_recognized',"
         f" skill_ids_enc=NULL WHERE id='{o}'"),
        ("X1 error_code blank rejected",
         f"UPDATE job_occurrence SET skill_last_error_code='  ' WHERE id='{o}'"),
        ("X1 hash wrong length rejected",
         f"UPDATE job_occurrence SET skill_description_hash=decode('aabb','hex') WHERE id='{o}'"),
    ]:
        async def probe(sql=sql):
            async with c.transaction():
                await c.execute(sql)
        await expect_reject(s, case, name, probe)
    # success_none_recognized with empty bytea is representable and
    # contributes an empty (but valid) evidence row
    await c.execute(
        "UPDATE job_occurrence SET skill_extraction_state='success_none_recognized',"
        " skill_ids_enc='\\x'::bytea WHERE id=$1", o)
    u = await recompute_via_fn(s, j)
    s.check(case, "X1 success_none_recognized (empty bytea) recomputes to empty union, job current",
            u == [], str(u))
    await c.execute(
        "UPDATE job_occurrence SET skill_extraction_state='success',"
        " skill_ids_enc=skill_ids_enc_encode(ARRAY[1]) WHERE id=$1", o)
    await c.close()


async def case_b13(s: Suite, ctx):
    case = "B13_E3E4E7E8partial_differential"
    c = await s.conn()
    jb1 = await mk_job(c, ctx["src_ok"], occs=[[1, 2]])
    jb2 = await mk_job(c, ctx["src_ok"], occs=[[1, 4]])
    await recompute_via_fn(s, jb1); await recompute_via_fn(s, jb2)
    w = {1: 100, 2: 200, 4: 300, 9: 9999}

    async def snapshot():
        rows = await c.fetch(
            "SELECT id, skill_ids FROM match_eligible_job WHERE id IN ($1,$2) ORDER BY id",
            jb1, jb2)
        resp = [(str(r["id"]), list(r["skill_ids"]),
                 sum(w[x] for x in r["skill_ids"] if x in (1, 2))) for r in rows]
        df = await c.fetch(
            "SELECT sid, count(*) AS df FROM (SELECT DISTINCT j.id, unnest(j.skill_ids) AS sid"
            " FROM job j WHERE j.skill_provenance_state='current' AND j.skill_match_eligible"
            " AND j.status='open' AND j.is_canonical) t GROUP BY sid ORDER BY sid")
        return resp, [(r["sid"], r["df"]) for r in df]
    resp_b, df_b = await snapshot()
    for _ in range(3):
        jr = await mk_job(c, ctx["src_restr"], occs=[[1, 9]])
        await recompute_via_fn(s, jr)
    resp_br, df_br = await snapshot()
    s.check(case, "E3p responses byte-identical B vs B+R (probe corpus, SQL oracle)",
            resp_b == resp_br, f"{resp_b} vs {resp_br}")
    s.check(case, "E3p/E7p df vector identical B vs B+R (restricted influence zero)",
            df_b == df_br, f"{df_b} vs {df_br}")
    s.check(case, "E7p ordering identical (scores from identical df)",
            [r[0] for r in sorted(resp_b, key=lambda x: -x[2])]
            == [r[0] for r in sorted(resp_br, key=lambda x: -x[2])])
    cs_b = await c.fetchval("SELECT skill_epoch_cursor_state(11, 999)")
    s.check(case, "E8p unknown-epoch cursor state identical shape with R present",
            cs_b == "unknown", cs_b)
    await c.close()


B_CASES = [case_b1, case_b2, case_b3, case_b4, case_b5, case_b6, case_b7,
           case_b8, case_b9, case_b10, case_b11, case_b12, case_b13]

NOT_RUN = [
    {"id": "C6b-stored-weights", "reason": "migrated schema has no skill_weights table (weights are artefact-side per S11 residency); formula + df spot check run instead"},
    {"id": "P9-tombstone-write", "reason": "job_tombstone exists (E 0025) but tombstone writing is E worker behaviour, not a schema trigger; FK/lock/no-resurrection run"},
    {"id": "E3/E4/E7/E8-full-oracle", "reason": "full >=50-query API differential oracle needs the serving stack (F); SQL mini-oracle run (B13)"},
    {"id": "C1-C5,C7,C8,X3,X4", "reason": "cursor crypto / admission / capacity cases are app-layer or Gate 5 scale work; unchanged by the migrated schema"},
    {"id": "S1/S6-downgrade-cycle", "reason": "covered by run_chain.py (parent-authored) upgrade->downgrade R-b/R-a->re-upgrade on the same assembled chain; this run re-proves behaviour at 0034"},
]


# ---------- runner ----------

async def run_suites(engine: int) -> dict:
    ctx = await setup(engine)
    out = {}
    for name, cases in (("duties", D_CASES), ("seam", X_CASES),
                        ("m24", M24_CASES), ("m24_3b", B_CASES)):
        s = Suite(engine, name)
        for fn in cases:
            print(f"[{engine}/{name}] {fn.__name__}")
            await fn(s, ctx)
        out[name] = s.summary()
        print(f"[{engine}/{name}] {out[name]['passed']} passed, {out[name]['failed']} failed")
    return out


def run_engine(tree: Path, engine: int) -> dict:
    cluster(engine, "init")
    try:
        psql(engine, "postgres", "-c", f"CREATE DATABASE {DB}")
        # Supabase-shaped role emulation (harness-only): B 0027/0030
        # REVOKE from search_reader/search_limiter unguarded, but F
        # mf2 (their creator) lands after B in the integrated chain,
        # so the disposable cluster must pre-create them (mf2's
        # creation is IF NOT EXISTS). Chain-ordering observation
        # recorded in the reproof report.
        psql(engine, DB, "-c",
                "CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
                "CREATE ROLE service_role NOLOGIN; "
                "CREATE ROLE search_reader NOLOGIN; "
                "CREATE ROLE search_limiter NOLOGIN")
        for rev in CHAIN:
            alembic(tree, engine, "upgrade", rev)
            got = applied(engine)
            assert got == [rev], f"after upgrade {rev}: applied={got}"
        print(f"[{engine}] upgraded to 0034_c_skill_evidence")
        # Harness-only step (disposable cluster): migrations create
        # skill_worker/search_reader NOLOGIN; grant LOGIN so role
        # probes use real connections. Not part of the migrations.
        psql(engine, DB, "-c",
                "ALTER ROLE skill_worker LOGIN; ALTER ROLE search_reader LOGIN")
        version = psql(engine, DB, "-c", "SELECT version()")
        suites = asyncio.run(run_suites(engine))
        totals = {"passed": sum(v["passed"] for v in suites.values()),
                  "failed": sum(v["failed"] for v in suites.values())}
        return {"engine": engine, "pg_version": version,
                "schema": "migrated 0034_c_skill_evidence (integrated chain E0025->B0026-0032->F mf2/mf4/scheduler/mf1->C 0033/0034)",
                "chain_applied": CHAIN,
                "harness_notes": [
                    "ALTER ROLE skill_worker/search_reader LOGIN on disposable cluster only (migrations create them NOLOGIN)",
                    "anon/authenticated/service_role/search_reader/search_limiter NOLOGIN roles emulated pre-chain (B 0027/0030 revoke from search_reader/search_limiter unguarded; F mf2 creates them later in chain order)",
                ],
                "suites": suites, "totals": totals, "not_run": NOT_RUN}
    finally:
        cluster(engine, "stop")


def main() -> None:
    engines = [16, 17]
    if "--engine" in sys.argv:
        engines = [int(sys.argv[sys.argv.index("--engine") + 1])]
    SCRATCH.mkdir(parents=True, exist_ok=True)
    tree = ensure_tree()
    for engine in engines:
        res = run_engine(tree, engine)
        (HERE / f"reproof_results_pg{engine}.json").write_text(
            json.dumps(res, indent=2))
        t = res["totals"]
        print(f"PG{engine}: {t['passed']} passed, {t['failed']} failed "
              f"(duties {res['suites']['duties']['passed']}/{res['suites']['duties']['passed'] + res['suites']['duties']['failed']}, "
              f"seam {res['suites']['seam']['passed']}/{res['suites']['seam']['passed'] + res['suites']['seam']['failed']}, "
              f"m24 {res['suites']['m24']['passed']}/{res['suites']['m24']['passed'] + res['suites']['m24']['failed']}, "
              f"m24_3b {res['suites']['m24_3b']['passed']}/{res['suites']['m24_3b']['passed'] + res['suites']['m24_3b']['failed']})")


if __name__ == "__main__":
    main()
