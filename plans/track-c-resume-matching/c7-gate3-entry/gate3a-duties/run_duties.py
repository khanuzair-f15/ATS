"""Gate 3a schema-duty verification (F-3B-1/2/3/5 -> R1/R2 duties).

Disposable only. Per engine (PG16 port 55521, PG17 port 55522): fresh
initdb loopback cluster, apply s11/design/s11_schema.sql, seed dicts,
apply va/schema/va_schema_delta.sql, apply duties_schema.sql (this
directory), then run deterministic two-connection interleavings:

  D1 R1 bare revoke excludes at commit (no worker stale-mark)
  D2 R1 grant / metadata-revoke / permission-basis triggers
  D3 R2 epoch CAS fences outdated recompute; retry converges clean
  D4 R2 naive stale-mark auto-bumps epoch (schema-enforced)
  D5 epoch monotonicity + write-back CAS-shape rejections
  D6 F-3B-2 dict flip: currency predicate + flip stale-mark + pin fence
  D7 interrupted transactions leave no partial stale/epoch state
  D8 stale-worker retry storm never resurrects revoked skills
  D9 revoke racing locked recompute; concurrent readers
  D10 F-3B-3 worker/reader role separation (definer write path only)
  D11 occurrence/hash lifecycle triggers stale-mark in-tx
  D12 purge path: trigger bump fences pre-purge CAS (lock-free too)

Writes results_pg16.json / results_pg17.json next to this file.
Usage: venv python run_duties.py [--engine 16|17|both]
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import asyncpg

HERE = Path(__file__).resolve().parent
WORKTREE = HERE.parents[3]
ENTRY = WORKTREE / "plans/track-c-resume-matching/c7-gate3-entry"
SCRATCH = Path.home() / "workspace/jobindex-q22/gate3a-duties-scratch"
PORTS = {16: 55521, 17: 55522}
BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
       17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
H16 = bytes(range(16))


def pg_env() -> dict:
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    return {**os.environ, "LD_LIBRARY_PATH": str(lib)}


def server_cmd(engine: int, *args: str) -> list[str]:
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    return ["runuser", "-u", "postgres", "--", "env", f"LD_LIBRARY_PATH={lib}",
            str(BIN[engine] / args[0]), *args[1:]]


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def psql(engine: int, db: str, *args: str) -> str:
    return run([str(BIN[16] / "psql"), "-h", "127.0.0.1", "-p", str(PORTS[engine]),
                "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1", *args],
               env=pg_env()).stdout


class Suite:
    def __init__(self, engine: int):
        self.engine = engine
        self.results: list[dict] = []
        self.dsn = f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/g3aduties"

    def check(self, case: str, name: str, cond: bool, detail: str = "") -> None:
        self.results.append({"case": case, "check": name,
                             "verdict": "PASS" if cond else "FAIL", "detail": detail})
        if not cond:
            print(f"  FAIL [{case}] {name}: {detail}")

    async def conn(self, user: str = "postgres") -> asyncpg.Connection:
        return await asyncpg.connect(
            f"postgresql://{user}@127.0.0.1:{PORTS[self.engine]}/g3aduties")


# ---------- fixture helpers ----------

async def mk_source(c, tenant: str, basis="permitted", pub=True, skill=True) -> uuid.UUID:
    sid = uuid.uuid4()
    await c.execute(
        "INSERT INTO source(id,platform_key,tenant_key,skill_permission_basis,"
        "skill_permission_evidence_ref) VALUES($1,'p1',$2,$3,$4)",
        sid, tenant, basis, "ev-ref" if basis == "permitted" else None)
    key = f"p1-{tenant}"
    if pub:
        await c.execute(
            "INSERT INTO publication_approval_record(platform_key,tenant_key,source_key,"
            "decision,decided_by,evidence_ref,rationale) VALUES('p1',$1,$2,'approve','t','e','r')",
            tenant, key)
    if skill:
        await c.execute(
            "INSERT INTO skill_approval_record(platform_key,tenant_key,source_key,"
            "decision,decided_by,evidence_ref,rationale) VALUES('p1',$1,$2,'approve','t','e','r')",
            tenant, key)
    return sid


async def mk_job(c, source_id) -> uuid.UUID:
    jid = uuid.uuid4()
    await c.execute(
        "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
        "company_normalized,content_hash,description_hash,status,is_canonical)"
        " VALUES($1,$2,$3,'T','C','c',$4,$5,'open',true)",
        jid, source_id, str(jid)[:8], b"\x01" * 8, H16)
    return jid


async def mk_occ(c, job_id, source_id, skills, dict_v=11) -> uuid.UUID:
    oid = uuid.uuid4()
    await c.execute(
        "INSERT INTO job_occurrence(id,job_id,source_id,external_id,apply_urls,is_live,"
        "skill_ids_enc,skill_dict_version,skill_extraction_state,skill_description_hash)"
        " VALUES($1,$2,$3,$4,$5,true,skill_ids_enc_encode($6::int[]),$7,'success',$8)",
        oid, job_id, source_id, str(oid)[:8], ["https://apply.example/x"],
        skills, dict_v, H16)
    return oid


async def fold(c, table: str, source_key: str):
    return await c.fetchval(
        f"SELECT decision FROM {table} WHERE source_key=$1 ORDER BY recorded_seq DESC LIMIT 1",
        source_key)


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
        key = f"{r['platform_key']}-{r['tenant_key']}"
        if key not in folds:
            folds[key] = (await fold(c, "publication_approval_record", key),
                          await fold(c, "skill_approval_record", key))
        pub, skl = folds[key]
        if pub == "approve" and skl == "approve" and r["skill_permission_basis"] == "permitted":
            eligible.append(r)
    union = sorted({s for r in eligible for s in (r["skill_ids"] or [])})
    return union, fingerprint(pin_v, eligible, {k: str(v) for k, v in folds.items()})


async def recompute_via_fn(s: Suite, job_id, user="postgres"):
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
        " skill_provenance_epoch, skill_match_eligible FROM job WHERE id=$1", job_id)


async def in_match_view(c, job_id) -> bool:
    return bool(await c.fetchval("SELECT count(*) FROM match_eligible_job WHERE id=$1", job_id))


async def approval(c, table, tenant, decision):
    await c.execute(
        f"INSERT INTO {table}(platform_key,tenant_key,source_key,decision,decided_by,"
        "evidence_ref,rationale) VALUES('p1',$1,$2,$3,'t','e','r')",
        tenant, f"p1-{tenant}", decision)


# ---------- setup ----------

async def setup(s: Suite):
    c = await s.conn()
    await c.execute("INSERT INTO platform(key,display_name,family) VALUES('p1','P1','ats')")
    sha = "a" * 64
    for v in (11, 12):
        await c.execute(
            "INSERT INTO skill_dictionary_version(dict_version,status,normalization_version,"
            "build_manifest_sha256,artifact_sha256,id_registry_sha256,artifact_format_version,"
            "skill_count,alias_count,mapping_count,pending_alias_count,gate_q1_count,gate_q6_count)"
            " VALUES($1,'building',1,$2,$2,$2,1,9,0,0,0,0,0)", v, sha)
    for sid in range(1, 10):
        intro = 12 if sid == 3 else 11
        retired = 12 if sid == 2 else None
        await c.execute("INSERT INTO skill_id_registry(skill_id,introduced_in,retired_in)"
                        " VALUES($1,$2,$3)", sid, intro, retired)
    await c.execute("UPDATE skill_dictionary_version SET status='active', activated_at=now()"
                    " WHERE dict_version=11")
    s.src_ok = await mk_source(c, "ok")
    await c.close()


# ---------- cases ----------

async def case_d1_r1_revoke(s: Suite):
    case = "D1_R1_revoke"
    c = await s.conn()
    src = await mk_source(c, "d1")
    j = await mk_job(c, src); await mk_occ(c, j, src, [1, 2])
    u = await recompute_via_fn(s, j)
    st0 = await job_state(c, j)
    s.check(case, "baseline union {1,2} serving", u == [1, 2] and await in_match_view(c, j), str(u))
    # bare revoke: approval INSERT only, no worker stale-mark anywhere
    await approval(c, "skill_approval_record", "d1", "revoke")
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


async def case_d2_triggers(s: Suite):
    case = "D2_R1_triggers"
    c = await s.conn()
    src = await mk_source(c, "d2")
    j = await mk_job(c, src); await mk_occ(c, j, src, [1, 4])
    await recompute_via_fn(s, j)
    # metadata (publication) revoke alone stale-marks
    await approval(c, "publication_approval_record", "d2", "revoke")
    st = await job_state(c, j)
    s.check(case, "R1 publication revoke stale-marks (two-key AND at schema level)",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j))
    # grant also stale-marks (union must be re-derived)
    await recompute_via_fn(s, j)  # materializes {} (metadata revoked)
    await approval(c, "publication_approval_record", "d2", "approve")
    st = await job_state(c, j)
    s.check(case, "R1 grant stale-marks (current materialization no longer authoritative)",
            st["skill_provenance_state"] == "stale", str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "post-grant recompute restores union {1,4}", u == [1, 4], str(u))
    # permission-basis change stale-marks
    await c.execute("UPDATE source SET skill_permission_basis='restricted_retain_no_use' WHERE id=$1", src)
    st = await job_state(c, j)
    s.check(case, "R1 M23 basis change stale-marks in-tx",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j))
    u = await recompute_via_fn(s, j)
    s.check(case, "restricted basis recompute excludes evidence", u == [], str(u))
    await c.close()


async def case_d3_r2_cas(s: Suite):
    case = "D3_R2_cas"
    c = await s.conn()
    src = await mk_source(c, "d3")
    j = await mk_job(c, src); await mk_occ(c, j, src, [1, 2])
    await recompute_via_fn(s, j)
    # worker snapshots epoch + union under pre-revoke folds
    w = await s.conn()
    epoch_e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    union_old, fp_old = await compute_union(w, j, 11)
    # revoke commits (trigger bumps epoch to e+1)
    await approval(c, "skill_approval_record", "d3", "revoke")
    # stale worker write-back with expected epoch e -> fenced (0 rows)
    n = await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                         j, epoch_e, union_old, fp_old)
    s.check(case, "R2 outdated recompute fenced by epoch CAS (0 rows)", n == 0, f"n={n}")
    s.check(case, "R2 revoked skills not reintroduced by stale write",
            not await in_match_view(c, j))
    # retry with fresh epoch + fresh folds converges clean
    u = await recompute_via_fn(s, j)
    st = await job_state(c, j)
    s.check(case, "R2 stale-worker retry re-reads and converges (union empty, epoch advanced)",
            u == [] and st["skill_provenance_epoch"] > epoch_e + 1, str(dict(st)))
    await w.close(); await c.close()


async def case_d4_naive_stale(s: Suite):
    case = "D4_R2_naive"
    c = await s.conn()
    j = await mk_job(c, s.src_ok); await mk_occ(c, j, s.src_ok, [1])
    await recompute_via_fn(s, j)
    st0 = await job_state(c, j)
    # naive stale-mark: state only, no epoch bump in the statement
    await c.execute("UPDATE job SET skill_provenance_state='stale', skill_match_eligible=false WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "R2 naive stale-mark auto-bumps epoch (F-3B-5 impossible at schema level)",
            st["skill_provenance_epoch"] == st0["skill_provenance_epoch"] + 1,
            f"{st0['skill_provenance_epoch']}->{st['skill_provenance_epoch']}")
    await c.close()


async def case_d5_epoch_guard(s: Suite):
    case = "D5_epoch_guard"
    c = await s.conn()
    j = await mk_job(c, s.src_ok); await mk_occ(c, j, s.src_ok, [1])
    await recompute_via_fn(s, j)
    st = await job_state(c, j)
    e = st["skill_provenance_epoch"]
    probes = [
        ("epoch decrease rejected",
         f"UPDATE job SET skill_provenance_epoch={e - 1} WHERE id='{j}'"),
        ("current write-back without epoch+1 rejected",
         f"UPDATE job SET skill_provenance_state='stale' WHERE id='{j}';"
         f" UPDATE job SET skill_provenance_state='current', skill_provenance_epoch={e + 5} WHERE id='{j}'"),
    ]
    for name, sql in probes:
        try:
            async with c.transaction():
                for stmt in sql.split(";"):
                    if stmt.strip():
                        await c.execute(stmt)
            s.check(case, name, False, "accepted")
        except Exception:
            s.check(case, name, True)
    st2 = await job_state(c, j)
    s.check(case, "rejected probes left state untouched",
            st2["skill_provenance_epoch"] == e and st2["skill_provenance_state"] == "current")
    await c.close()


async def case_d6_dict_flip(s: Suite):
    case = "D6_F3B2_flip"
    c = await s.conn()
    j = await mk_job(c, s.src_ok); occ = await mk_occ(c, j, s.src_ok, [1, 2])
    await recompute_via_fn(s, j)
    st0 = await job_state(c, j)
    await c.execute("BEGIN")
    await c.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now() WHERE dict_version=11")
    await c.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now() WHERE dict_version=12")
    await c.execute("COMMIT")
    st = await job_state(c, j)
    s.check(case, "F-3B-2 flip stale-marks v11-materialized job + epoch bump",
            st["skill_provenance_state"] == "stale"
            and st["skill_provenance_epoch"] > st0["skill_provenance_epoch"], str(dict(st)))
    s.check(case, "F-3B-2 currency predicate excludes job from serving post-flip",
            not await in_match_view(c, j))
    # even if a writer forced current under v11, the view excludes it
    await c.execute(
        "UPDATE job SET skill_provenance_state='current', skill_match_eligible=true,"
        " skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=$1", j)
    s.check(case, "F-3B-2 view currency predicate excludes forced-current v11 job",
            not await in_match_view(c, j))
    # pinned-v11 write via definer fn rejected (pin check)
    st = await job_state(c, j)
    n = await c.fetchval("SELECT skill_recompute_write($1,$2,ARRAY[1,2],11,$3,true)",
                         j, st["skill_provenance_epoch"], b"\x07" * 16)
    s.check(case, "F-3B-2 definer write with stale pin fenced (0 rows)", n == 0, f"n={n}")
    # re-extract under 12 and serve
    await c.execute(
        "UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,3]),"
        " skill_dict_version=12, skill_extraction_state='success' WHERE id=$1", occ)
    u = await recompute_via_fn(s, j)
    s.check(case, "post-flip v12 recompute serves {1,3}", u == [1, 3] and await in_match_view(c, j), str(u))
    # restore v11 for later cases
    await c.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now() WHERE dict_version=12")
    await c.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now() WHERE dict_version=11")
    await c.execute("UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,2]),"
                    " skill_dict_version=11 WHERE id=$1", occ)
    await c.close()


async def case_d7_interrupted(s: Suite):
    case = "D7_interrupted"
    c = await s.conn()
    src = await mk_source(c, "d7")
    j = await mk_job(c, src); await mk_occ(c, j, src, [1, 2])
    await recompute_via_fn(s, j)
    st0 = await job_state(c, j)
    # revoke tx rolled back: no fold change, no stale-mark, no epoch move
    await c.execute("BEGIN")
    await approval(c, "skill_approval_record", "d7", "revoke")
    st_mid = await job_state(c, j)
    await c.execute("ROLLBACK")
    st = await job_state(c, j)
    f = await fold(c, "skill_approval_record", "p1-d7")
    s.check(case, "in-tx stale-mark visible to own tx (trigger fired)",
            st_mid["skill_provenance_state"] == "stale")
    s.check(case, "rolled-back revoke: fold, state, epoch all unchanged (no partial state)",
            f == "approve" and st["skill_provenance_state"] == "current"
            and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"]
            and await in_match_view(c, j), f"fold={f}")
    # recompute tx rolled back after definer write: materialization unchanged
    w = await s.conn()
    await w.execute("BEGIN")
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    await w.fetchval("SELECT skill_recompute_write($1,$2,ARRAY[4],11,$3,true)", j, e, b"\x07" * 16)
    await w.execute("ROLLBACK"); await w.close()
    st = await job_state(c, j)
    s.check(case, "rolled-back recompute write leaves prior materialization intact",
            list(st["skill_ids"]) == [1, 2] and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"])
    # aborted trigger tx (error after approval insert): atomic
    try:
        async with c.transaction():
            await approval(c, "skill_approval_record", "d7", "revoke")
            await c.execute("SELECT 1/0")
    except Exception:
        pass
    st = await job_state(c, j)
    s.check(case, "aborted revoke tx: no stale-mark persisted",
            st["skill_provenance_state"] == "current" and await in_match_view(c, j))
    await c.close()


async def case_d8_retry_storm(s: Suite):
    case = "D8_retry_storm"
    c = await s.conn()
    src = await mk_source(c, "d8")
    j = await mk_job(c, src); await mk_occ(c, j, src, [1, 2])
    await recompute_via_fn(s, j)
    w = await s.conn()
    e_stale = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    union_old, fp_old = await compute_union(w, j, 11)
    await approval(c, "skill_approval_record", "d8", "revoke")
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


async def case_d9_race_readers(s: Suite):
    case = "D9_race_readers"
    c = await s.conn()
    src = await mk_source(c, "d9")
    j = await mk_job(c, src); await mk_occ(c, j, src, [1, 2])
    await recompute_via_fn(s, j)
    # locked recompute holds job row; revoke trigger blocks behind it
    w = await s.conn()
    await w.execute("BEGIN")
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1 FOR UPDATE", j)
    union_old, fp_old = await compute_union(w, j, 11)

    async def revoke():
        cc = await s.conn()
        await cc.execute("BEGIN")
        await approval(cc, "skill_approval_record", "d9", "revoke")
        await cc.execute("COMMIT"); await cc.close()
    task = asyncio.create_task(revoke())
    await asyncio.sleep(0.3)
    s.check(case, "revoke trigger blocks on recompute job lock (serialization)", not task.done())
    # concurrent reader (fresh RC read) still sees pre-revoke state pre-commit
    s.check(case, "reader pre-revoke-commit sees prior serving state (snapshot semantics)",
            await in_match_view(c, j))
    n = await w.fetchval("SELECT skill_recompute_write($1,$2,$3::int[],11,$4,true)",
                         j, e, union_old, fp_old)
    await w.execute("COMMIT"); await w.close()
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


async def case_d10_roles(s: Suite):
    case = "D10_F3B3_roles"
    c = await s.conn()
    src = await mk_source(c, "d10")
    j = await mk_job(c, src); occ = await mk_occ(c, j, src, [1, 2])
    # worker path works end-to-end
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
    ]
    for name, sql in probes:
        try:
            async with w.transaction():
                await w.execute(sql)
            s.check(case, name, False, "accepted")
        except Exception:
            s.check(case, name, True)
    # worker extraction-column write allowed (and stale-marks via trigger)
    st0 = await job_state(c, j)
    await w.execute("UPDATE job_occurrence SET skill_attempts=skill_attempts+1 WHERE id=$1", occ)
    s.check(case, "worker extraction-column UPDATE allowed", True)
    # worker definer write with wrong epoch fenced
    n = await w.fetchval("SELECT skill_recompute_write($1,999,ARRAY[9],11,$2,true)", j, b"\x07" * 16)
    s.check(case, "worker definer write wrong-epoch fenced (0 rows)", n == 0, f"n={n}")
    await w.close()
    # reader surface re-asserted post-VA
    r = await s.conn("search_reader")
    probes_r = [
        ("reader denied decode view (re-asserted post-VA)",
         "SELECT skill_ids FROM job_occurrence_decoded_skill_ids LIMIT 1"),
        ("reader denied job_occurrence",
         "SELECT skill_ids_enc FROM job_occurrence LIMIT 1"),
        ("reader denied definer write fn",
         f"SELECT skill_recompute_write('{j}',0,ARRAY[1],11,decode(repeat('07',16),'hex'),true)"),
        ("reader denied stale-mark fn",
         f"SELECT skill_stale_mark_jobs(ARRAY['{j}']::uuid[])"),
    ]
    for name, sql in probes_r:
        try:
            async with r.transaction():
                await r.fetch(sql)
            s.check(case, name, False, "accepted")
        except Exception:
            s.check(case, name, True)
    n = await r.fetchval("SELECT count(*) FROM match_eligible_job WHERE id=$1", j)
    s.check(case, "reader serving view readable", n == 1, f"n={n}")
    await r.close(); await c.close()


async def case_d11_lifecycle(s: Suite):
    case = "D11_lifecycle"
    c = await s.conn()
    j = await mk_job(c, s.src_ok); occ = await mk_occ(c, j, s.src_ok, [1, 2])
    await recompute_via_fn(s, j)
    await c.execute("UPDATE job_occurrence SET is_live=false WHERE id=$1", occ)
    st = await job_state(c, j)
    s.check(case, "occurrence close stale-marks job in-tx",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j))
    u = await recompute_via_fn(s, j)
    s.check(case, "closed occurrence contributes nothing", u == [], str(u))
    await c.execute("UPDATE job_occurrence SET is_live=true WHERE id=$1", occ)
    u = await recompute_via_fn(s, j)
    s.check(case, "reopen stale-marks then recompute restores {1,2}", u == [1, 2], str(u))
    # new occurrence insert stale-marks
    await mk_occ(c, j, s.src_ok, [4])
    st = await job_state(c, j)
    s.check(case, "occurrence INSERT stale-marks job in-tx",
            st["skill_provenance_state"] == "stale")
    u = await recompute_via_fn(s, j)
    s.check(case, "recompute unions new evidence {1,2,4}", u == [1, 2, 4], str(u))
    # description hash change stale-marks self
    await c.execute("UPDATE job SET description_hash=$2 WHERE id=$1", j, b"\x09" * 16)
    st = await job_state(c, j)
    s.check(case, "description-hash change stale-marks job in-tx",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j))
    u = await recompute_via_fn(s, j)
    s.check(case, "stale-hash evidence excluded until re-extraction", u == [], str(u))
    await c.close()


async def case_d12_purge(s: Suite):
    case = "D12_purge"
    c = await s.conn()
    src = await mk_source(c, "d12")
    j = await mk_job(c, src); occ = await mk_occ(c, j, src, [1, 2])
    await recompute_via_fn(s, j)
    # lock-free pre-purge worker snapshot
    w = await s.conn()
    e = await w.fetchval("SELECT skill_provenance_epoch FROM job WHERE id=$1", j)
    union_old, fp_old = await compute_union(w, j, 11)
    # M23 withdrawal: basis change (trigger stale-marks+bump), purge enc
    await c.execute("BEGIN")
    await c.execute("UPDATE source SET skill_permission_basis='restricted_no_retain' WHERE id=$1", src)
    await c.execute("UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
                    " skill_purge_required=true WHERE id=$1", occ)
    await c.execute("UPDATE job_occurrence SET skill_ids_enc=NULL, skill_description_hash=NULL,"
                    " skill_purge_required=false WHERE id=$1", occ)
    await c.execute("COMMIT")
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


CASES = [case_d1_r1_revoke, case_d2_triggers, case_d3_r2_cas, case_d4_naive_stale,
         case_d5_epoch_guard, case_d6_dict_flip, case_d7_interrupted,
         case_d8_retry_storm, case_d9_race_readers, case_d10_roles,
         case_d11_lifecycle, case_d12_purge]


async def run_engine(engine: int) -> Suite:
    s = Suite(engine)
    await setup(s)
    for case_fn in CASES:
        print(f"[{engine}] {case_fn.__name__}")
        await case_fn(s)
    return s


def cluster(engine: int, action: str):
    data = SCRATCH / f"pg{engine}"
    if action == "init":
        shutil.rmtree(data, ignore_errors=True)
        data.mkdir(parents=True)
        run(["chown", "-R", "postgres:postgres", str(SCRATCH)])
        run(server_cmd(engine, "initdb", "-D", str(data), "-U", "postgres",
                       "--auth=trust", "-E", "UTF8"))
        run(server_cmd(engine, "pg_ctl", "-D", str(data), "-l", str(data / "log"),
                       "-o", f"-p {PORTS[engine]} -h 127.0.0.1 -k /tmp", "start"))
    elif action == "stop":
        subprocess.run(server_cmd(engine, "pg_ctl", "-D", str(data), "-m", "immediate", "stop"),
                       capture_output=True)


def main():
    engines = [16, 17]
    if "--engine" in sys.argv:
        engines = [int(sys.argv[sys.argv.index("--engine") + 1])]
    SCRATCH.mkdir(parents=True, exist_ok=True)
    for engine in engines:
        cluster(engine, "init")
        try:
            psql(engine, "postgres", "-c", "CREATE DATABASE g3aduties")
            psql(engine, "g3aduties", "-f", str(ENTRY / "s11/design/s11_schema.sql"))
            psql(engine, "g3aduties", "-f", str(ENTRY / "va/schema/va_schema_delta.sql"))
            psql(engine, "g3aduties", "-f", str(HERE / "duties_schema.sql"))
            s = asyncio.run(run_engine(engine))
            out = {"engine": engine, "checks": s.results,
                   "passed": sum(1 for r in s.results if r["verdict"] == "PASS"),
                   "failed": sum(1 for r in s.results if r["verdict"] == "FAIL")}
            (HERE / f"results_pg{engine}.json").write_text(json.dumps(out, indent=2))
            print(f"PG{engine}: {out['passed']} passed, {out['failed']} failed")
        finally:
            cluster(engine, "stop")


if __name__ == "__main__":
    main()
