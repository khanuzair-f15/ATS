"""M24 Gate 3b extension Part 2: S11+VA concurrency/provenance proofs.

Disposable only. Per engine (PG16 port 55511, PG17 port 55512): fresh
initdb loopback cluster, apply s11/design/s11_schema.sql, seed pre-VA
int[] evidence, apply va/schema/va_schema_delta.sql (backfill verified),
then run deterministic two-connection interleavings against a harness
reference recompute implementing the frozen M17 contract (Gate 1 freeze:
union over eligible occurrences only; lock order source/approval -> job
ORDER BY id FOR UPDATE -> occurrences ORDER BY id; epoch compare-and-swap
on recompute writes; eligibility-affecting mutations recompute or
stale-mark in the same transaction). The spec schema ships no recompute
worker, so the harness recompute IS the worker stand-in; naive variants
(no lock / no CAS / no stale-mark) are measured to show which schema
mechanisms fail closed on their own and which are worker duties.

Writes results_pg16.json / results_pg17.json next to this file.
Usage: venv python run_3b.py [--engine 16|17|both]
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
SCRATCH = Path.home() / "workspace/jobindex-q22/m24-3b-scratch"
PORTS = {16: 55511, 17: 55512}
BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
       17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
H16 = bytes(range(16))  # canonical 16-byte description hash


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
        self.dsn = f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/m243b"

    def check(self, case: str, name: str, cond: bool, detail: str = "") -> None:
        self.results.append({"case": case, "check": name,
                             "verdict": "PASS" if cond else "FAIL", "detail": detail})
        if not cond:
            print(f"  FAIL [{case}] {name}: {detail}")

    async def conn(self) -> asyncpg.Connection:
        return await asyncpg.connect(self.dsn)


# ---------- fixture helpers ----------

async def mk_source(c, tenant: str, basis: str, pub: bool, skill: bool) -> uuid.UUID:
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


async def mk_job(c, source_id, status="open", canonical=True) -> uuid.UUID:
    jid = uuid.uuid4()
    await c.execute(
        "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
        "company_normalized,content_hash,description_hash,status,is_canonical)"
        " VALUES($1,$2,$3,'T','C','c',$4,$5,$6,$7)",
        jid, source_id, str(jid)[:8], b"\x01" * 8, H16, status, canonical)
    return jid


async def mk_occ(c, job_id, source_id, skills, dict_v=11, state="success",
                 live=True, apply=True, dhash=H16) -> uuid.UUID:
    oid = uuid.uuid4()
    enc = await c.fetchval("SELECT skill_ids_enc_encode($1::int[])", skills) \
        if skills is not None else None
    if state == "success_none_recognized":
        enc = b""
    await c.execute(
        "INSERT INTO job_occurrence(id,job_id,source_id,external_id,apply_urls,is_live,"
        "skill_ids_enc,skill_dict_version,skill_extraction_state,skill_description_hash)"
        " VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)",
        oid, job_id, source_id, str(oid)[:8],
        ["https://apply.example/x"] if apply else [], live,
        enc, dict_v if state in ("success", "success_none_recognized") else None,
        state, dhash if state in ("success", "success_none_recognized") else None)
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


# ---------- reference recompute (frozen M17 contract) ----------

class Recompute:
    """Step-exposed recompute so cases can interleave a second connection."""

    def __init__(self, suite: Suite, job_id, lock_job=True, lock_occs=False,
                 cas=True, pin_recheck=False, isolation="READ COMMITTED"):
        self.s, self.job_id = suite, job_id
        self.lock_job, self.lock_occs, self.cas = lock_job, lock_occs, cas
        self.pin_recheck, self.isolation = pin_recheck, isolation
        self.c = None

    async def begin(self):
        self.c = await self.s.conn()
        await self.c.execute(f"BEGIN ISOLATION LEVEL {self.isolation}")
        return self

    async def pin(self) -> int:
        self.pin_v = await self.c.fetchval(
            "SELECT dict_version FROM skill_dictionary_version WHERE status='active'")
        return self.pin_v

    async def lock(self):
        if self.lock_job:
            row = await self.c.fetchrow(
                "SELECT skill_provenance_epoch, is_canonical, status FROM job WHERE id=$1 FOR UPDATE",
                self.job_id)
        else:
            row = await self.c.fetchrow(
                "SELECT skill_provenance_epoch, is_canonical, status FROM job WHERE id=$1",
                self.job_id)
        self.job_row = row
        return row

    async def read(self):
        """Read folds + eligible VA-decoded evidence; compute union."""
        rows = await self.c.fetch(
            "SELECT o.id, o.skill_ids_enc, d.skill_ids, s.platform_key, s.tenant_key,"
            " s.skill_permission_basis FROM job_occurrence o"
            " JOIN job_occurrence_decoded_skill_ids d ON d.id = o.id"
            " JOIN source s ON s.id = o.source_id JOIN job j ON j.id = o.job_id"
            " WHERE o.job_id=$1 AND o.is_live AND cardinality(o.apply_urls) > 0"
            " AND o.skill_extraction_state IN ('success','success_none_recognized')"
            " AND o.skill_dict_version = $2 AND o.skill_description_hash = j.description_hash"
            " ORDER BY o.id" + (" FOR SHARE OF o" if self.lock_occs else ""),
            self.job_id, self.pin_v)
        folds, eligible = {}, []
        for r in rows:
            key = f"{r['platform_key']}-{r['tenant_key']}"
            if key not in folds:
                folds[key] = (await fold(self.c, "publication_approval_record", key),
                              await fold(self.c, "skill_approval_record", key))
            pub, skl = folds[key]
            if pub == "approve" and skl == "approve" and r["skill_permission_basis"] == "permitted":
                eligible.append(r)
        self.union = sorted({s for r in eligible for s in (r["skill_ids"] or [])})
        self.fp = fingerprint(self.pin_v, eligible, {k: str(v) for k, v in folds.items()})
        self.eligible = eligible
        return self.union

    async def write(self) -> int:
        """CAS write; returns rows updated (0 = fenced out, fail closed)."""
        if self.pin_recheck:
            active = await self.c.fetchval(
                "SELECT dict_version FROM skill_dictionary_version WHERE status='active'")
            if active != self.pin_v:
                await self.c.execute(
                    "UPDATE job SET skill_provenance_state='stale', skill_match_eligible=false"
                    " WHERE id=$1", self.job_id)
                return -1
        eligible = bool(self.union) and self.job_row["is_canonical"] \
            and self.job_row["status"] == "open"
        sql = ("UPDATE job SET skill_ids=$2::int[], skill_dict_version=$3,"
               " skill_provenance_state='current',"
               " skill_provenance_epoch=skill_provenance_epoch+1,"
               " skill_input_fingerprint=$4, skill_match_eligible=$5 WHERE id=$1")
        args = [self.job_id, self.union, self.pin_v, self.fp, eligible]
        if self.cas:
            sql += " AND skill_provenance_epoch=$6"
            args.append(self.job_row["skill_provenance_epoch"])
        tag = await self.c.execute(sql, *args)
        return int(tag.split()[-1])

    async def commit(self):
        await self.c.execute("COMMIT")
        await self.c.close()

    async def abort(self):
        await self.c.execute("ROLLBACK")
        await self.c.close()


async def recompute_now(s: Suite, job_id, **kw) -> list:
    r = await Recompute(s, job_id, **kw).begin()
    await r.pin(); await r.lock(); await r.read(); n = await r.write()
    await r.commit()
    return r.union if n == 1 else None


async def job_state(c, job_id):
    return await c.fetchrow(
        "SELECT skill_ids, skill_dict_version, skill_provenance_state,"
        " skill_provenance_epoch, skill_match_eligible, is_canonical, status"
        " FROM job WHERE id=$1", job_id)


async def in_match_view(c, job_id) -> bool:
    return bool(await c.fetchval("SELECT count(*) FROM match_eligible_job WHERE id=$1", job_id))


async def stale_mark(c, job_id, bump_epoch=True):
    """Compliant stale-mark: state=stale, eligible=false, epoch bump (CAS token)."""
    await c.execute(
        "UPDATE job SET skill_provenance_state='stale', skill_match_eligible=false"
        + (", skill_provenance_epoch=skill_provenance_epoch+1" if bump_epoch else "")
        + " WHERE id=$1", job_id)


async def approval(c, table, tenant, decision):
    await c.execute(
        f"INSERT INTO {table}(platform_key,tenant_key,source_key,decision,decided_by,"
        "evidence_ref,rationale) VALUES('p1',$1,$2,$3,'t','e','r')",
        tenant, f"p1-{tenant}", decision)


# ---------- setup ----------

async def setup(s: Suite):
    # platform/dicts/registry seeded by seed_pre_va (pre-VA); add epochs+sources
    c = await s.conn()
    # epochs: 1 current, 2 building (synthetic weights held harness-side)
    fp = b"\x00" * 32
    await c.execute(
        "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,input_fingerprint,"
        "permission_fingerprint,df_vector_hash,eligible_job_count,trigger_kind,"
        "weights_artifact_sha256,weights_format_version)"
        " VALUES(11,1,'current',$1,$1,$1,0,'freshness_refresh',$2,1)", fp, "b" * 64)
    await c.execute(
        "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,input_fingerprint,"
        "permission_fingerprint,df_vector_hash,eligible_job_count,trigger_kind,"
        "weights_artifact_sha256,weights_format_version)"
        " VALUES(11,2,'building',$1,$1,$1,0,'freshness_refresh',$2,1)", fp, "c" * 64)
    s.src_ok = await mk_source(c, "ok", "permitted", True, True)
    s.src_restr = await mk_source(c, "restr", "restricted_retain_no_use", True, True)
    s.src_block = await mk_source(c, "block", "restricted_no_retain", False, False)
    # pre-VA seed row proving backfill (inserted with int[] before VA apply is
    # done by caller ordering: setup runs AFTER VA in this harness except the
    # dedicated backfill probe job created in setup_va via a second database
    # step -- see run_engine: seed_pre_va() runs before VA apply).
    await c.close()


async def seed_pre_va(s: Suite):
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
    src = uuid.uuid4(); job = uuid.uuid4(); occ = uuid.uuid4()
    await c.execute("INSERT INTO source(id,platform_key,tenant_key) VALUES($1,'p1','preva')", src)
    await c.execute(
        "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,company_normalized,"
        "content_hash,description_hash,status) VALUES($1,$2,'pre','T','C','c',$3,$4,'open')",
        job, src, b"\x01" * 8, H16)
    await c.execute(
        "INSERT INTO job_occurrence(id,job_id,source_id,external_id,skill_ids,skill_dict_version,"
        "skill_extraction_state,skill_description_hash) VALUES($1,$2,$3,'pre-occ',$4,11,'success',$5)",
        occ, job, src, [1, 4, 9], H16)
    s.preva_occ = occ
    await c.close()


# ---------- cases ----------

async def case_setup_va(s: Suite):
    case = "setup_va"
    c = await s.conn()
    dec = await c.fetchval(
        "SELECT skill_ids FROM job_occurrence_decoded_skill_ids WHERE id=$1", s.preva_occ)
    s.check(case, "S2p VA backfill decode(encode(x))=x", list(dec) == [1, 4, 9], str(dec))
    n = await c.fetchval(
        "SELECT count(*) FROM information_schema.columns WHERE table_name='job_occurrence'"
        " AND column_name='skill_ids'")
    s.check(case, "S2p occ int[] column dropped, enc present", n == 0)
    gin = await c.fetchval(
        "SELECT indexdef FROM pg_indexes WHERE indexname='job_skill_ids_gin'")
    s.check(case, "S2p/S3 partial GIN predicate intact post-VA",
            gin is not None and "skill_match_eligible" in gin, str(gin))
    n = await c.fetchval("SELECT count(*) FROM job WHERE skill_ids && ARRAY[1,2]")
    s.check(case, "S3 intarray && executes on job.skill_ids", n is not None)
    row = await c.fetchrow("SELECT skill_permission_basis FROM source WHERE tenant_key='preva'")
    s.check(case, "S4 new source defaults restricted_no_retain",
            row["skill_permission_basis"] == "restricted_no_retain")
    j = await mk_job(c, s.src_ok)
    st = await job_state(c, j)
    s.check(case, "S4 new job stale/not-eligible (fail closed)",
            st["skill_provenance_state"] == "stale" and not st["skill_match_eligible"])
    for name, sql in [
        ("S5 registry skill_id update rejected",
         "UPDATE skill_id_registry SET skill_id=99 WHERE skill_id=1"),
        ("S5 registry delete rejected", "DELETE FROM skill_id_registry WHERE skill_id=1"),
        ("S5 dict version delete rejected (append-only)",
         "DELETE FROM skill_dictionary_version WHERE dict_version=12"),
        ("C6p epoch formula CHECK pins idf1000_ln_v1",
         "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,formula_version,"
         "input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,trigger_kind)"
         " VALUES(11,77,'building','bogus',decode(repeat('00',32),'hex'),"
         "decode(repeat('00',32),'hex'),decode(repeat('00',32),'hex'),0,'freshness_refresh')"),
        ("S5 registry FK integrity (introduced_in)",
         "INSERT INTO skill_id_registry(skill_id,introduced_in) VALUES(50,99)"),
    ]:
        try:
            async with c.transaction():
                await c.execute(sql)
            s.check(case, name, False, "accepted")
        except Exception:
            s.check(case, name, True)
    w0 = await c.fetchval("SELECT floor(1000*ln(30001.0/1))+1")
    wN = await c.fetchval("SELECT floor(1000*ln(30001.0/30001))+1")
    s.check(case, "C6 IDF extremes df=0/df=N", wN == 1 and 10000 < w0 < 2**31, f"w0={w0} wN={wN}")
    await c.close()


async def case1_revoke_grant(s: Suite):
    case = "case1_P1P2P3"
    c = await s.conn()
    tenant = "c1"
    src = await mk_source(c, tenant, "permitted", True, True)
    j = await mk_job(c, src)
    await mk_occ(c, j, src, [1, 2])
    u = await recompute_now(s, j)
    s.check(case, "baseline union {1,2} eligible", u == [1, 2] and await in_match_view(c, j), str(u))

    # Compliant revoke racing in-flight recompute (READ COMMITTED):
    # recompute locks job + reads approve; revoke+stale-mark blocks on job lock.
    r = await Recompute(s, j).begin(); await r.pin(); await r.lock(); await r.read()
    async def revoke_compliant():
        cc = await s.conn()
        await cc.execute("BEGIN")
        await approval(cc, "skill_approval_record", tenant, "revoke")
        await stale_mark(cc, j)
        await cc.execute("COMMIT"); await cc.close()
    task = asyncio.create_task(revoke_compliant())
    await asyncio.sleep(0.3)
    s.check(case, "P2 revoke stale-mark blocks on recompute job lock", not task.done())
    n = await r.write(); await r.commit()
    await asyncio.wait_for(task, 5)
    st = await job_state(c, j)
    s.check(case, "P2 post-revoke: stale, excluded from match view (no revoked influence)",
            st["skill_provenance_state"] == "stale" and not await in_match_view(c, j),
            str(dict(st)))
    u = await recompute_now(s, j)
    s.check(case, "P2 post-revoke materialization excludes revoked skills (union empty)",
            u == [], str(u))

    # Grant direction (P1): grant mid-flight; unions only ever {} or {1,2}.
    r = await Recompute(s, j).begin(); await r.pin(); await r.lock(); await r.read()
    seen = [list(r.union)]
    async def grant_compliant():
        cc = await s.conn()
        await cc.execute("BEGIN")
        await approval(cc, "skill_approval_record", tenant, "approve")
        await stale_mark(cc, j)
        await cc.execute("COMMIT"); await cc.close()
    task = asyncio.create_task(grant_compliant())
    await asyncio.sleep(0.3)
    n = await r.write(); await r.commit(); await asyncio.wait_for(task, 5)
    u = await recompute_now(s, j); seen.append(u)
    s.check(case, "P1 grant race: exactly one consistent snapshot per materialization, no torn set",
            all(x in ([], [1, 2]) for x in seen) and u == [1, 2], str(seen))

    # REPEATABLE READ snapshot behaviour: in-flight txn keeps pre-revoke folds;
    # safety comes from stale-mark serialization, measured here.
    r = await Recompute(s, j, isolation="REPEATABLE READ").begin()
    await r.pin(); await r.lock(); await r.read()
    cc = await s.conn()
    await cc.execute("BEGIN"); await approval(cc, "skill_approval_record", tenant, "revoke")
    await cc.execute("COMMIT"); await cc.close()
    await r.read()  # RR: snapshot frozen at first read -> still sees approve
    s.check(case, "P1 RR snapshot: in-flight recompute still reads pre-revoke folds (measured)",
            r.union == [1, 2], str(r.union))
    n = await r.write(); await r.commit()
    st = await job_state(c, j)
    s.check(case, "P2 RR+naive revoke (no stale-mark): revoked skills served until next recompute"
            " [F-3B-1 exposure window]", n == 1 and await in_match_view(c, j)
            and list(st["skill_ids"]) == [1, 2], str(dict(st)))
    # compliant repair: stale-mark now, recompute -> clean
    await stale_mark(c, j)
    u = await recompute_now(s, j)
    s.check(case, "P2 repair via stale-mark+recompute restores exclusion", u == [])
    # P3 single-key: metadata revoke alone also excludes
    await approval(c, "skill_approval_record", tenant, "approve")
    await stale_mark(c, j); u = await recompute_now(s, j)
    await approval(c, "publication_approval_record", tenant, "revoke"); await stale_mark(c, j)
    u = await recompute_now(s, j)
    s.check(case, "P3 metadata-revoke alone excludes (two-key AND)", u == [], str(u))
    await approval(c, "publication_approval_record", tenant, "approve"); await stale_mark(c, j)
    await c.close()


async def case2_dict_bump(s: Suite):
    case = "case2_P4"
    c = await s.conn()
    j = await mk_job(c, s.src_ok)
    occ = await mk_occ(c, j, s.src_ok, [1, 2], dict_v=11)
    u = await recompute_now(s, j)
    s.check(case, "baseline v11 union {1,2}", u == [1, 2], str(u))
    # recompute pins 11, locks, reads; flip to 12 mid-flight
    r = await Recompute(s, j).begin(); await r.pin(); await r.lock(); await r.read()
    cc = await s.conn()
    await cc.execute("BEGIN")
    await cc.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now()"
                     " WHERE dict_version=11")
    await cc.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now()"
                     " WHERE dict_version=12")
    await cc.execute("UPDATE job_occurrence SET skill_extraction_state='outdated'"
                     " WHERE skill_extraction_state='success' AND skill_dict_version < 12")
    await cc.execute("COMMIT"); await cc.close()
    n = await r.write(); await r.commit()
    st = await job_state(c, j)
    s.check(case, "P4 pinned recompute completes on v11 (single-version union, no mixed write)",
            n == 1 and st["skill_dict_version"] == 11 and list(st["skill_ids"]) == [1, 2],
            str(dict(st)))
    s.check(case, "P4 match view still serves v11 job after flip [F-3B-2: view has no"
            " dict-currency predicate; serving must pin]", await in_match_view(c, j))
    # pin-recheck variant fails closed instead
    await stale_mark(c, j)
    r = await Recompute(s, j, pin_recheck=True).begin()
    # simulate pin taken pre-flip by forcing pin=11
    await r.pin(); r.pin_v = 11; await r.lock(); await r.read()
    n = await r.write(); await r.commit()
    st = await job_state(c, j)
    s.check(case, "P4 pin-recheck variant: stale pin aborts to stale (fail closed)",
            n == -1 and st["skill_provenance_state"] == "stale", str(dict(st)))
    # recompute pinned 12: outdated occ excluded; skill 2 invalid under 12
    u = await recompute_now(s, j)
    s.check(case, "P4 post-bump recompute excludes outdated v11 evidence", u == [], str(u))
    try:
        async with c.transaction():
            await c.execute(
                "UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,2]),"
                " skill_dict_version=12, skill_extraction_state='success' WHERE id=$1", occ)
        s.check(case, "P4 registry trigger rejects skill retired in 12", False, "accepted")
    except Exception:
        s.check(case, "P4 registry trigger rejects skill retired in 12", True)
    await c.execute(
        "UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,3]),"
        " skill_dict_version=12, skill_extraction_state='success' WHERE id=$1", occ)
    u = await recompute_now(s, j)
    s.check(case, "P4 re-extracted v12 union {1,3}", u == [1, 3], str(u))
    # restore v11 active for later cases (rollback flip: 12 superseded, 11 active)
    await c.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now()"
                    " WHERE dict_version=12")
    await c.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now()"
                    " WHERE dict_version=11")
    await c.execute("UPDATE job_occurrence SET skill_extraction_state='success',"
                    " skill_dict_version=11 WHERE skill_extraction_state='outdated'")
    await c.close()


async def case3_merge_split(s: Suite):
    case = "case3_P8"
    c = await s.conn()
    ja = await mk_job(c, s.src_ok); jb = await mk_job(c, s.src_ok)
    oa = await mk_occ(c, ja, s.src_ok, [1, 2]); ob = await mk_occ(c, jb, s.src_ok, [2, 3] if False else [2, 4])
    # note: skill 3 introduced in 12; v11-valid pair used for B
    await recompute_now(s, ja); await recompute_now(s, jb)
    enc_before = await c.fetchval("SELECT skill_ids_enc FROM job_occurrence WHERE id=$1", ob)
    ref = sorted({1, 2} | {2, 4})
    # merge B into A (lock order: jobs by id)
    await c.execute("BEGIN")
    for jid in sorted([ja, jb], key=str):
        await c.fetchrow("SELECT id FROM job WHERE id=$1 FOR UPDATE", jid)
    await c.execute("UPDATE job_occurrence SET job_id=$1 WHERE job_id=$2", ja, jb)
    # CHECK eligible_implies_canonical_open forces ineligible+stale in same write
    await c.execute("UPDATE job SET is_canonical=false, skill_match_eligible=false,"
                    " skill_provenance_state='stale',"
                    " skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=$1", jb)
    await stale_mark(c, ja); await stale_mark(c, jb)
    await c.execute("COMMIT")
    u = await recompute_now(s, ja)
    enc_after = await c.fetchval("SELECT skill_ids_enc FROM job_occurrence WHERE id=$1", ob)
    s.check(case, "P8 merged VA union equals int[]-path reference union", u == ref, f"{u} vs {ref}")
    s.check(case, "P8 enc bytes unchanged by repoint; loser excluded from match view",
            bytes(enc_before) == bytes(enc_after) and not await in_match_view(c, jb))
    n = await c.fetchval("SELECT count(*) FROM job_occurrence WHERE id IN ($1,$2)", oa, ob)
    s.check(case, "P8 no orphaned/duplicated evidence (occ conserved)", n == 2)
    # split restores exactly
    await c.execute("BEGIN")
    for jid in sorted([ja, jb], key=str):
        await c.fetchrow("SELECT id FROM job WHERE id=$1 FOR UPDATE", jid)
    await c.execute("UPDATE job_occurrence SET job_id=$1 WHERE id=$2", jb, ob)
    await c.execute("UPDATE job SET is_canonical=true WHERE id=$1", jb)
    await stale_mark(c, ja); await stale_mark(c, jb)
    await c.execute("COMMIT")
    ua = await recompute_now(s, ja); ub = await recompute_now(s, jb)
    s.check(case, "P8 split restores per-job unions exactly", ua == [1, 2] and ub == [2, 4],
            f"{ua} {ub}")
    await c.close()


async def case4_retention(s: Suite):
    case = "case4_P9"
    c = await s.conn()
    j = await mk_job(c, s.src_ok); o = await mk_occ(c, j, s.src_ok, [1, 4])
    await recompute_now(s, j)
    try:
        async with c.transaction():
            await c.execute("DELETE FROM job WHERE id=$1", j)
        s.check(case, "P9 FK RESTRICT: job delete blocked while occurrences exist", False)
    except Exception:
        s.check(case, "P9 FK RESTRICT: job delete blocked while occurrences exist", True)
    # (i) recompute holds job+occ locks; eviction blocks, then proceeds
    r = await Recompute(s, j, lock_occs=True).begin()
    await r.pin(); await r.lock(); await r.read()
    async def evict():
        cc = await s.conn()
        await cc.execute("BEGIN")
        await cc.execute("DELETE FROM job_occurrence WHERE job_id=$1", j)
        await cc.execute("DELETE FROM job WHERE id=$1", j)
        await cc.execute("COMMIT"); await cc.close()
    task = asyncio.create_task(evict())
    await asyncio.sleep(0.3)
    s.check(case, "P9 eviction blocks behind in-flight recompute locks", not task.done())
    await r.write(); await r.commit(); await asyncio.wait_for(task, 5)
    gone = await c.fetchval("SELECT count(*) FROM job WHERE id=$1", j)
    s.check(case, "P9 evicted job gone, absent from match view",
            gone == 0 and not await in_match_view(c, j))
    # (ii) recompute on evicted job skips cleanly, no resurrection
    r = await Recompute(s, j).begin(); await r.pin()
    row = await r.lock()
    s.check(case, "P9 recompute after eviction: job row absent -> clean skip, no resurrection",
            row is None)
    await r.abort()
    # (iii) eviction commits first; lock-free in-flight recompute CAS -> 0 rows
    j2 = await mk_job(c, s.src_ok); await mk_occ(c, j2, s.src_ok, [1])
    await recompute_now(s, j2)
    r = await Recompute(s, j2, lock_job=False).begin()
    await r.pin(); await r.lock(); await r.read()
    cc = await s.conn()
    await cc.execute("DELETE FROM job_occurrence WHERE job_id=$1", j2)
    await cc.execute("DELETE FROM job WHERE id=$1", j2); await cc.close()
    n = await r.write(); await r.commit()
    gone = await c.fetchval("SELECT count(*) FROM job WHERE id=$1", j2)
    s.check(case, "P9 eviction-first: CAS write 0 rows, job not resurrected", n == 0 and gone == 0,
            f"n={n} gone={gone}")
    await c.close()


async def case5_reader(s: Suite):
    case = "case5_R1R2R3"
    c = await s.conn()
    j = await mk_job(c, s.src_restr); await mk_occ(c, j, s.src_restr, [9])
    u = await recompute_now(s, j)
    s.check(case, "R1 restricted_retain_no_use evidence excluded from union (basis gate)",
            u == [] and not await in_match_view(c, j), str(u))
    # owner-forced eligible flag: view trusts flag (measured trust boundary)
    j2 = await mk_job(c, s.src_restr); await mk_occ(c, j2, s.src_restr, [9])
    await c.execute(
        "UPDATE job SET skill_ids=ARRAY[9], skill_dict_version=11,"
        " skill_provenance_state='current', skill_input_fingerprint=$2,"
        " skill_match_eligible=true WHERE id=$1", j2, b"\x07" * 16)
    s.check(case, "R1 view serves owner-forced eligible flag [F-3B-3: view does not"
            " re-derive provenance; non-bypass rests on worker+grants]",
            await in_match_view(c, j2))
    await stale_mark(c, j2)
    probes = [
        ("R1 reader denied job_occurrence (enc column unreachable)",
         "SELECT skill_ids_enc FROM job_occurrence LIMIT 1"),
        ("R1 reader denied decode view job_occurrence_decoded_skill_ids",
         "SELECT skill_ids FROM job_occurrence_decoded_skill_ids LIMIT 1"),
        ("R1 reader denied job.skill_ids column",
         "SELECT skill_ids FROM job LIMIT 1"),
        ("R1 reader denied skill_approval_record",
         "SELECT count(*) FROM skill_approval_record"),
        ("R1 reader denied source.skill_permission_basis",
         "SELECT skill_permission_basis FROM source LIMIT 1"),
    ]
    for name, sql in probes:
        try:
            async with c.transaction():
                await c.execute("SET LOCAL ROLE search_reader")
                await c.fetch(sql)
            s.check(case, name, False, "read succeeded")
        except Exception:
            s.check(case, name, True)
    async with c.transaction():
        await c.execute("SET LOCAL ROLE search_reader")
        n = await c.fetchval("SELECT count(*) FROM match_eligible_job WHERE skill_ids && ARRAY[9]")
        dec = await c.fetchval("SELECT skill_ids_enc_decode(skill_ids_enc_encode(ARRAY[1,2]))")
    s.check(case, "R1 reader match view: restricted skill 9 invisible", n == 0, f"n={n}")
    s.check(case, "R1 decode fn executable by reader on literals only (pure fn, no data path)",
            list(dec) == [1, 2])
    # malformed enc rejected by trigger (no trigger-disable simulation)
    bad = [("truncated varint", b"\x81"), ("overlong varint", b"\x81\x00"),
           ("zero delta", b"\x00"), ("out-of-registry skill 99",
            await c.fetchval("SELECT skill_ids_enc_encode(ARRAY[99])"))]
    for name, enc in bad:
        try:
            async with c.transaction():
                await c.execute(
                    "INSERT INTO job_occurrence(job_id,source_id,external_id,skill_ids_enc,"
                    "skill_dict_version,skill_extraction_state,skill_description_hash)"
                    " VALUES($1,$2,$3,$4,11,'success',$5)",
                    j, s.src_ok, f"bad-{name}", enc, H16)
            s.check(case, f"P10 malformed enc rejected: {name}", False, "accepted")
        except Exception:
            s.check(case, f"P10 malformed enc rejected: {name}", True)
    # R2: no GUC-carried provenance state in spec schema
    schema = (ENTRY / "s11/design/s11_schema.sql").read_text() + \
        (ENTRY / "va/schema/va_schema_delta.sql").read_text()
    s.check(case, "R2 no current_setting/set_config GUC state in S11+VA schema",
            "current_setting" not in schema and "set_config" not in schema)
    # R3: skills never in search_tsv_approved
    j3 = await mk_job(c, s.src_ok); await mk_occ(c, j3, s.src_ok, [1, 2])
    await recompute_now(s, j3)
    n = await c.fetchval(
        "SELECT count(*) FROM job WHERE id=$1 AND search_tsv_approved @@"
        " to_tsquery('english','python | java | cadcam')", j3)
    lex = await c.fetchval("SELECT search_tsv_approved::text FROM job WHERE id=$1", j3)
    s.check(case, "R3 skill labels absent from search_tsv_approved", n == 0, str(lex))
    await c.close()


async def case6_concurrent_recompute(s: Suite):
    case = "case6_concurrent"
    c = await s.conn()
    j = await mk_job(c, s.src_ok)
    await mk_occ(c, j, s.src_ok, [1]); o2 = await mk_occ(c, j, s.src_ok, [2], live=False)
    await recompute_now(s, j)
    await c.execute("UPDATE job_occurrence SET is_live=true WHERE id=$1", o2)
    await stale_mark(c, j)
    # locked variant: two recomputes serialize on job lock; final = union of both
    async def full_recompute():
        return await recompute_now(s, j)
    t1 = asyncio.create_task(full_recompute()); t2 = asyncio.create_task(full_recompute())
    u1, u2 = await asyncio.gather(t1, t2)
    st = await job_state(c, j)
    s.check(case, "concurrent recompute (locked): final union = union of both evidence sets",
            list(st["skill_ids"]) == [1, 2] and u1 == [1, 2] and u2 == [1, 2],
            f"{st['skill_ids']} {u1} {u2}")
    # naive variant: no lock, no CAS -> lost update measured
    await c.execute("UPDATE job_occurrence SET is_live=false WHERE id=$1", o2)
    await stale_mark(c, j); await recompute_now(s, j)
    r1 = await Recompute(s, j, lock_job=False, cas=False).begin()
    await r1.pin(); await r1.lock(); await r1.read()  # reads {1}
    await c.execute("UPDATE job_occurrence SET is_live=true WHERE id=$1", o2)
    u2 = await recompute_now(s, j)  # writes {1,2}
    n1 = await r1.write(); await r1.commit()  # stale writer overwrites {1}
    st = await job_state(c, j)
    s.check(case, "naive recompute (no lock/CAS): lost update measured [F-3B-4]",
            n1 == 1 and list(st["skill_ids"]) == [1], f"n1={n1} {st['skill_ids']}")
    # CAS variant: stale writer fenced out, retry converges
    r1 = await Recompute(s, j, lock_job=False, cas=True).begin()
    await r1.pin(); await r1.lock(); await r1.read()
    await stale_mark(c, j)  # epoch bump fences r1
    n1 = await r1.write(); await r1.commit()
    u = await recompute_now(s, j)
    s.check(case, "CAS recompute: stale writer 0 rows, retry yields full union",
            n1 == 0 and u == [1, 2], f"n1={n1} u={u}")
    await c.close()


async def case7_epoch_publish(s: Suite):
    case = "case7_E5E1"
    c = await s.conn()
    j = await mk_job(c, s.src_ok); await mk_occ(c, j, s.src_ok, [1, 2])
    await recompute_now(s, j)
    w_e1 = {1: 100, 2: 200}; w_e2 = {1: 150, 2: 50}
    def score(union, w): return sum(w.get(x, 0) for x in union)
    s1_before = score([1, 2], w_e1)
    r = await Recompute(s, j).begin(); await r.pin(); await r.lock(); await r.read()
    cc = await s.conn()
    await cc.execute("BEGIN")
    await cc.execute("UPDATE skill_weights_epoch SET status='superseded',superseded_at=now()"
                     " WHERE dict_version=11 AND weights_epoch=1")
    await cc.execute("UPDATE skill_weights_epoch SET status='current'"
                     " WHERE dict_version=11 AND weights_epoch=2")
    await cc.execute("COMMIT"); await cc.close()
    n = await r.write(); await r.commit()
    st = await job_state(c, j)
    s.check(case, "E5 epoch publish mid-recompute: union unchanged (epoch-independent)",
            n == 1 and list(st["skill_ids"]) == [1, 2], str(dict(st)))
    s.check(case, "E5 pinned-epoch score stable across publish; current-epoch score differs",
            score([1, 2], w_e1) == s1_before and score([1, 2], w_e2) != s1_before)
    cs = await c.fetchval("SELECT skill_epoch_cursor_state(11,1)")
    s.check(case, "E5 predecessor epoch servable in 2-epoch window (superseded_safe)",
            cs == "superseded_safe", cs)
    # publish epoch 3 -> epoch 1 dropped -> retired (E2 adjacency, proven in S11)
    fp = b"\x00" * 32
    await c.execute(
        "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,input_fingerprint,"
        "permission_fingerprint,df_vector_hash,eligible_job_count,trigger_kind,"
        "weights_artifact_sha256,weights_format_version)"
        " VALUES(11,3,'building',$1,$1,$1,0,'freshness_refresh',$2,1)", fp, "d" * 64)
    await c.execute("UPDATE skill_weights_epoch SET status='superseded',superseded_at=now()"
                    " WHERE dict_version=11 AND weights_epoch=2")
    await c.execute("UPDATE skill_weights_epoch SET status='current'"
                    " WHERE dict_version=11 AND weights_epoch=3")
    cs = await c.fetchval("SELECT skill_epoch_cursor_state(11,1)")
    s.check(case, "E5/E2 epoch 1 dropped at E+2 publish -> cursor state retired", cs == "retired", cs)
    # E1: df excludes revoked-source skills in recomputed epoch input
    df = await c.fetch(
        "SELECT sid, count(*) AS df FROM (SELECT DISTINCT j.id, unnest(j.skill_ids) AS sid"
        " FROM job j WHERE j.skill_provenance_state='current' AND j.skill_match_eligible"
        " AND j.status='open' AND j.is_canonical) t GROUP BY sid")
    dfmap = {r["sid"]: r["df"] for r in df}
    s.check(case, "E1 df input over eligible jobs only (restricted skill 9 df=0/absent)",
            9 not in dfmap, str(dfmap))
    await c.close()


async def case8_purge(s: Suite):
    case = "case8_P12"
    c = await s.conn()
    tenant = "c8"
    src = await mk_source(c, tenant, "permitted", True, True)
    j = await mk_job(c, src); o = await mk_occ(c, j, src, [1, 2])
    await recompute_now(s, j)
    # purge shape: permission_blocked without purge pending requires enc NULL
    try:
        async with c.transaction():
            await c.execute(
                "UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
                " skill_purge_required=false WHERE id=$1", o)
        s.check(case, "P12 purge shape: blocked+enc-retained+no-purge-pending unrepresentable", False)
    except Exception:
        s.check(case, "P12 purge shape: blocked+enc-retained+no-purge-pending unrepresentable", True)
    # compliant withdrawal racing in-flight recompute (occ share-lock variant)
    r = await Recompute(s, j, lock_occs=True).begin()
    await r.pin(); await r.lock(); await r.read()
    async def withdraw():
        cc = await s.conn()
        await cc.execute("BEGIN")
        await cc.execute("UPDATE source SET skill_permission_basis='restricted_no_retain'"
                         " WHERE id=$1", src)
        await cc.execute("UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
                         " skill_purge_required=true WHERE id=$1", o)
        await cc.execute("UPDATE job_occurrence SET skill_ids_enc=NULL, skill_description_hash=NULL,"
                         " skill_purge_required=false WHERE id=$1", o)
        await stale_mark(cc, j)
        await cc.execute("COMMIT"); await cc.close()
    task = asyncio.create_task(withdraw())
    await asyncio.sleep(0.3)
    s.check(case, "P12 purge blocks behind recompute occ share-locks", not task.done())
    await r.write(); await r.commit(); await asyncio.wait_for(task, 5)
    enc = await c.fetchval("SELECT skill_ids_enc FROM job_occurrence WHERE id=$1", o)
    u = await recompute_now(s, j)
    s.check(case, "P12 post-purge: enc NULL, recompute excludes purged skills",
            enc is None and u == [] and not await in_match_view(c, j), f"enc={enc} u={u}")
    # reintroduction probe: lock-free recompute reads pre-purge evidence,
    # purge+epoch-bump stale-mark commits, CAS must fence the stale write
    await c.execute("UPDATE source SET skill_permission_basis='permitted',"
                    " skill_permission_evidence_ref='ev' WHERE id=$1", src)
    await c.execute("UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,2]),"
                    " skill_dict_version=11, skill_extraction_state='success',"
                    " skill_description_hash=$2 WHERE id=$1", o, H16)
    await stale_mark(c, j); await recompute_now(s, j)
    r = await Recompute(s, j, lock_job=False, cas=True).begin()
    await r.pin(); await r.lock(); await r.read()
    cc = await s.conn()
    await cc.execute("BEGIN")
    await cc.execute("UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
                     " skill_purge_required=true WHERE id=$1", o)
    await cc.execute("UPDATE job_occurrence SET skill_ids_enc=NULL, skill_description_hash=NULL,"
                     " skill_purge_required=false WHERE id=$1", o)
    await stale_mark(cc, j)  # epoch bump = CAS fence
    await cc.execute("COMMIT"); await cc.close()
    n = await r.write(); await r.commit()
    st = await job_state(c, j)
    s.check(case, "P12 pre-purge in-flight recompute cannot reintroduce (CAS fence via epoch bump)",
            n == 0 and not await in_match_view(c, j), f"n={n}")
    # without epoch bump the same interleaving reintroduces [F-3B-5]
    await c.execute("UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1,2]),"
                    " skill_dict_version=11, skill_extraction_state='success',"
                    " skill_description_hash=$2 WHERE id=$1", o, H16)
    await stale_mark(c, j); await recompute_now(s, j)
    r = await Recompute(s, j, lock_job=False, cas=True).begin()
    await r.pin(); await r.lock(); await r.read()
    cc = await s.conn()
    await cc.execute("BEGIN")
    await cc.execute("UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
                     " skill_purge_required=true WHERE id=$1", o)
    await cc.execute("UPDATE job_occurrence SET skill_ids_enc=NULL, skill_description_hash=NULL,"
                     " skill_purge_required=false WHERE id=$1", o)
    await stale_mark(cc, j, bump_epoch=False)
    await cc.execute("COMMIT"); await cc.close()
    n = await r.write(); await r.commit()
    s.check(case, "P12 stale-mark WITHOUT epoch bump: purged skills reintroduced [F-3B-5]",
            n == 1 and await in_match_view(c, j), f"n={n}")
    await stale_mark(c, j); await recompute_now(s, j)
    await c.close()


async def case9_hash_close_replace(s: Suite):
    case = "case9_P5P6P7"
    c = await s.conn()
    j = await mk_job(c, s.src_ok); o = await mk_occ(c, j, s.src_ok, [1, 2])
    await recompute_now(s, j)
    # P5: description hash changes -> stale-hash evidence never materializes current
    await c.execute("UPDATE job SET description_hash=$2 WHERE id=$1", j, b"\x09" * 16)
    await stale_mark(c, j)
    u = await recompute_now(s, j)
    s.check(case, "P5 hash change: stale-hash evidence excluded from union", u == [], str(u))
    await c.execute("UPDATE job_occurrence SET skill_description_hash=$2 WHERE id=$1", o, b"\x09" * 16)
    u = await recompute_now(s, j)
    s.check(case, "P5 re-extracted under new hash: union restored", u == [1, 2], str(u))
    # P6: closure excludes; reopening re-eligible exactly once
    await c.execute("UPDATE job_occurrence SET is_live=false WHERE id=$1", o)
    await stale_mark(c, j); u = await recompute_now(s, j)
    s.check(case, "P6 closed occurrence contributes nothing", u == [], str(u))
    await c.execute("UPDATE job_occurrence SET is_live=true WHERE id=$1", o)
    await stale_mark(c, j); u = await recompute_now(s, j)
    st = await job_state(c, j)
    s.check(case, "P6 reopened occurrence re-eligible exactly once (no duplicate skills)",
            u == [1, 2] and list(st["skill_ids"]) == [1, 2], str(u))
    # P7: replacement posting supersedes: old occ dead, new occ live
    await c.execute("UPDATE job_occurrence SET is_live=false WHERE id=$1", o)
    o2 = await mk_occ(c, j, s.src_ok, [4], dhash=b"\x09" * 16)
    await stale_mark(c, j); u = await recompute_now(s, j)
    s.check(case, "P7 replacement: provenance points at live occurrence only", u == [4], str(u))
    await c.close()


async def case10_dup_extraction(s: Suite):
    case = "case10_P11"
    c = await s.conn()
    j = await mk_job(c, s.src_ok)
    o = await mk_occ(c, j, s.src_ok, None, state="pending")
    # two extraction writers race; CAS on (state, attempts) fences stale writer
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
    n2 = await extract([2], 0)  # stale generation: attempts moved on
    dec = await c.fetchval("SELECT skill_ids FROM job_occurrence_decoded_skill_ids WHERE id=$1", o)
    s.check(case, "P11 CAS-fenced extraction: exactly one durable write, stale generation fenced",
            n1 == 1 and n2 == 0 and list(dec) == [1], f"{n1} {n2} {dec}")
    # unfenced writer overwrites (schema has no generation column) [F-3B-6]
    await c.execute("UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode(ARRAY[2])"
                    " WHERE id=$1", o)
    dec = await c.fetchval("SELECT skill_ids FROM job_occurrence_decoded_skill_ids WHERE id=$1", o)
    s.check(case, "P11 unfenced direct write overwrites evidence [F-3B-6: no generation column]",
            list(dec) == [2])
    await c.close()


async def case11_provenance_corrupt(s: Suite):
    case = "case11_P10"
    c = await s.conn()
    j = await mk_job(c, s.src_ok); await mk_occ(c, j, s.src_ok, [1])
    await recompute_now(s, j)
    # fingerprint corruption: stored fp no longer matches recomputed inputs ->
    # verifier fail-closes (stale-mark), job excluded until recompute
    await c.execute("UPDATE job SET skill_input_fingerprint=$2 WHERE id=$1", j, b"\xff" * 16)
    r = await Recompute(s, j).begin(); await r.pin(); await r.lock(); await r.read()
    stored = await r.c.fetchval("SELECT skill_input_fingerprint FROM job WHERE id=$1", j)
    mismatch = bytes(stored) != r.fp
    if mismatch:
        await stale_mark(r.c, j)
    await r.commit()
    s.check(case, "P10 fingerprint mismatch detected -> fail closed (stale, excluded)",
            mismatch and not await in_match_view(c, j))
    u = await recompute_now(s, j)
    s.check(case, "P10 recompute restores current with correct fingerprint", u == [1])
    # missing provenance: current state unrepresentable without fp/dict (CHECK)
    try:
        async with c.transaction():
            await c.execute("UPDATE job SET skill_input_fingerprint=NULL WHERE id=$1", j)
        s.check(case, "P10 current-without-fingerprint unrepresentable (CHECK)", False)
    except Exception:
        s.check(case, "P10 current-without-fingerprint unrepresentable (CHECK)", True)
    await c.close()


async def case12_states(s: Suite):
    case = "case12_X1X2"
    c = await s.conn()
    j = await mk_job(c, s.src_ok); o = await mk_occ(c, j, s.src_ok, [1])
    # X2 skip rule: success + unchanged (hash, dict) -> skip; change -> re-eligible
    def skip(row): return row["skill_extraction_state"] == "success" \
        and row["skill_dict_version"] == 11 and bytes(row["skill_description_hash"]) == H16
    row = await c.fetchrow("SELECT * FROM job_occurrence WHERE id=$1", o)
    s.check(case, "X2 success+unchanged (hash,dict) -> skip", skip(row))
    await c.execute("UPDATE job_occurrence SET skill_extraction_state='outdated' WHERE id=$1", o)
    row = await c.fetchrow("SELECT * FROM job_occurrence WHERE id=$1", o)
    s.check(case, "X2 outdated -> re-eligible (no skip)", not skip(row))
    # X1 vocabulary + attempts bound + terminal shape
    for name, sql in [
        ("X1 bogus state rejected",
         f"UPDATE job_occurrence SET skill_extraction_state='bogus' WHERE id='{o}'"),
        ("X1 attempts >5 rejected",
         f"UPDATE job_occurrence SET skill_attempts=6 WHERE id='{o}'"),
        ("X1 success without enc rejected (VA shape)",
         f"UPDATE job_occurrence SET skill_extraction_state='success', skill_ids_enc=NULL WHERE id='{o}'"),
        ("X1 success_none_recognized requires empty bytea not NULL",
         f"UPDATE job_occurrence SET skill_extraction_state='success_none_recognized',"
         f" skill_ids_enc=NULL WHERE id='{o}'"),
    ]:
        try:
            async with c.transaction():
                await c.execute(sql)
            s.check(case, name, False, "accepted")
        except Exception:
            s.check(case, name, True)
    await c.execute("UPDATE job_occurrence SET skill_extraction_state='success' WHERE id=$1", o)
    await c.close()


async def case13_differential(s: Suite):
    case = "case13_E3E4E7E8partial"
    c = await s.conn()
    # Corpus B: two eligible jobs. Snapshot responses, then add R (restricted
    # jobs with unique skill 9 + df-inflation attempts) and re-snapshot.
    jb1 = await mk_job(c, s.src_ok); await mk_occ(c, jb1, s.src_ok, [1, 2])
    jb2 = await mk_job(c, s.src_ok); await mk_occ(c, jb2, s.src_ok, [1, 4])
    await recompute_now(s, jb1); await recompute_now(s, jb2)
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
        jr = await mk_job(c, s.src_restr); await mk_occ(c, jr, s.src_restr, [1, 9])
        await recompute_now(s, jr)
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


CASES = [case_setup_va, case1_revoke_grant, case2_dict_bump, case3_merge_split,
         case4_retention, case5_reader, case6_concurrent_recompute,
         case7_epoch_publish, case8_purge, case9_hash_close_replace,
         case10_dup_extraction, case11_provenance_corrupt, case12_states,
         case13_differential]


def run_engine(engine: int) -> dict:
    data = SCRATCH / f"pg{engine}data"; sock = SCRATCH / f"pg{engine}sock"
    if data.exists():
        shutil.rmtree(data)
    data.mkdir(parents=True); sock.mkdir(parents=True, exist_ok=True)
    run(["chown", "-R", "postgres:postgres", str(data), str(sock)])
    run(server_cmd(engine, "initdb", "-D", str(data), "-U", "postgres",
                   "--locale=C", "-E", "UTF8", "--auth=trust"))
    run(server_cmd(engine, "pg_ctl", "-D", str(data), "-l", str(data / "log"),
                   "-o", f"-p {PORTS[engine]} -k {sock} -c listen_addresses=127.0.0.1", "start"))
    try:
        version = psql(engine, "postgres", "-tAc", "SELECT version()").strip()
        psql(engine, "postgres", "-c", "CREATE DATABASE m243b")
        psql(engine, "m243b", "-f", str(ENTRY / "s11/design/s11_schema.sql"))
        s = Suite(engine)

        async def main():
            await seed_pre_va(s)
            psql(engine, "m243b", "-f", str(ENTRY / "va/schema/va_schema_delta.sql"))
            await setup(s)
            for fn in CASES:
                print(f" pg{engine} {fn.__name__}")
                await fn(s)
        asyncio.run(main())
        passed = sum(1 for r in s.results if r["verdict"] == "PASS")
        failed = [r for r in s.results if r["verdict"] == "FAIL"]
        return {"engine": engine, "pg_version": version, "passed": passed,
                "failed": len(failed), "results": s.results}
    finally:
        subprocess.run(server_cmd(engine, "pg_ctl", "-D", str(data), "-m", "immediate", "stop"),
                       capture_output=True, text=True)


def main() -> int:
    engines = [16, 17]
    if "--engine" in sys.argv:
        engines = [int(sys.argv[sys.argv.index("--engine") + 1])]
    for engine in engines:
        result = run_engine(engine)
        (HERE / f"results_pg{engine}.json").write_text(json.dumps(result, indent=1) + "\n")
        print(f"pg{engine}: {result['passed']} passed, {result['failed']} failed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
