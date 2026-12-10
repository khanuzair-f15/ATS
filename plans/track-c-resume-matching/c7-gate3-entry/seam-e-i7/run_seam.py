"""DEP-E-I7 seam verification (E-R01 re-proof seam, E file 34 §6).

Disposable only. Per engine (PG16 port 55531, PG17 port 55532):
fresh initdb loopback cluster, apply s11_schema + VA delta +
duties_schema, run pre-seam cases (X1-X4, X9 control, X11-pre),
apply seam_schema_delta.sql, run post-seam cases (X5-X8, X10-X14).

  X1  bare close violates CHECK (seam exists pre-delta)
  X2  same-tx ordering: close-then-clear aborts; clear-then-close passes
  X3  single-statement composed close+clear passes
  X4  bulk complete-listing close bare -> violates (E persist blocked)
  X9  negative control: async/post-commit hook design (no in-tx hook)
      -> close tx aborts, persist blocked, stale eligible state served
  X11pre recompute_write eligible=true on closed job raises CHECK
  X5  post-seam bare close passes; cleared+stale+epoch+1, excluded
  X6  merge loser / promotion shapes
  X7  reopen stays ineligible until recompute
  X8  bulk close passes atomically
  X10 close-vs-recompute races (both orders) + reader visibility
  X11 recompute_write clamps eligibility on closed job (no exception)
  X12 interrupted close tx: no partial state
  X13 close of already-stale job: no spurious epoch bump; exactly +1
      for current job (no double bump with epoch guard)
  X14 mixed persist tx (occurrence write + close, both orders)

Usage: venv python run_seam.py [--engine 16|17|both]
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
SCRATCH = Path.home() / "workspace/jobindex-q22/seam-e-i7-scratch"
PORTS = {16: 55531, 17: 55532}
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
        self.dsn = f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/seamei7"

    def check(self, case: str, name: str, cond: bool, detail: str = "") -> None:
        self.results.append({"case": case, "check": name,
                             "verdict": "PASS" if cond else "FAIL", "detail": detail})
        if not cond:
            print(f"  FAIL [{case}] {name}: {detail}")

    async def conn(self, user: str = "postgres") -> asyncpg.Connection:
        return await asyncpg.connect(
            f"postgresql://{user}@127.0.0.1:{PORTS[self.engine]}/seamei7")


# ---------- fixture helpers (mirrors gate3a-duties/run_duties.py) ----------

async def mk_source(c, tenant: str) -> uuid.UUID:
    sid = uuid.uuid4()
    await c.execute(
        "INSERT INTO source(id,platform_key,tenant_key,skill_permission_basis,"
        "skill_permission_evidence_ref) VALUES($1,'p1',$2,'permitted','ev-ref')",
        sid, tenant)
    key = f"p1-{tenant}"
    for table in ("publication_approval_record", "skill_approval_record"):
        await c.execute(
            f"INSERT INTO {table}(platform_key,tenant_key,source_key,"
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


async def recompute_via_fn(s: Suite, job_id):
    c = await s.conn()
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
        " skill_provenance_epoch, skill_match_eligible, status, is_canonical"
        " FROM job WHERE id=$1", job_id)


async def in_match_view(c, job_id) -> bool:
    return bool(await c.fetchval("SELECT count(*) FROM match_eligible_job WHERE id=$1", job_id))


async def serving_job(s: Suite, tenant: str, skills=(1, 2)):
    """Job materialized current+eligible and present in serving view."""
    c = await s.conn()
    src = await mk_source(c, tenant)
    j = await mk_job(c, src)
    await mk_occ(c, j, src, list(skills))
    u = await recompute_via_fn(s, j)
    assert u == sorted(skills) and await in_match_view(c, j), f"fixture {tenant} failed"
    st = await job_state(c, j)
    await c.close()
    return src, j, st


async def expect_check_violation(s: Suite, case: str, name: str, coro_fn):
    try:
        await coro_fn()
        s.check(case, name, False, "no violation raised")
    except asyncpg.CheckViolationError as e:
        ok = "ck_job_skill_eligible_implies_canonical_open" in str(e)
        s.check(case, name, ok, str(e)[:160])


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
    await c.close()


# ---------- pre-seam cases ----------

async def case_x1_bare_close(s: Suite):
    case = "X1_bare_close"
    _, j, _ = await serving_job(s, "x1")
    c = await s.conn()

    async def bare():
        await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)
    await expect_check_violation(s, case, "bare close of eligible job violates CHECK", bare)
    st = await job_state(c, j)
    s.check(case, "job unchanged after aborted close (open/current/eligible)",
            st["status"] == "open" and st["skill_provenance_state"] == "current"
            and st["skill_match_eligible"], str(dict(st)))
    await c.close()


async def case_x2_same_tx_ordering(s: Suite):
    case = "X2_same_tx_ordering"
    _, j, _ = await serving_job(s, "x2")
    c = await s.conn()

    async def close_then_clear():
        async with c.transaction():
            await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)
            await c.execute(
                "UPDATE job SET skill_match_eligible=false,"
                " skill_provenance_state='stale',"
                " skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=$1", j)
    await expect_check_violation(
        s, case, "close-then-clear in ONE tx aborts at close statement (CHECK immediate)",
        close_then_clear)
    st = await job_state(c, j)
    s.check(case, "tx rolled back fully (still open/current/eligible)",
            st["status"] == "open" and st["skill_match_eligible"], str(dict(st)))

    async def clear_then_close():
        async with c.transaction():
            await c.execute(
                "UPDATE job SET skill_match_eligible=false,"
                " skill_provenance_state='stale',"
                " skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=$1", j)
            await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)
    try:
        await clear_then_close()
        st = await job_state(c, j)
        s.check(case, "clear-then-close in one tx passes every statement boundary",
                st["status"] == "closed" and not st["skill_match_eligible"]
                and st["skill_provenance_state"] == "stale", str(dict(st)))
    except Exception as e:  # noqa: BLE001
        s.check(case, "clear-then-close in one tx passes every statement boundary", False, str(e)[:160])
    await c.close()


async def case_x3_composed(s: Suite):
    case = "X3_composed_single_stmt"
    _, j, st0 = await serving_job(s, "x3")
    c = await s.conn()
    await c.execute(
        "UPDATE job SET status='closed', skill_match_eligible=false,"
        " skill_provenance_state='stale',"
        " skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "single-statement close+clear+stale+epoch+1 passes",
            st["status"] == "closed" and not st["skill_match_eligible"]
            and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"] + 1,
            str(dict(st)))
    s.check(case, "excluded from serving view", not await in_match_view(c, j))
    await c.close()


async def case_x4_bulk_bare(s: Suite):
    case = "X4_bulk_bare"
    jobs = []
    for i in range(5):
        _, j, _ = await serving_job(s, f"x4{i}")
        jobs.append(j)
    c = await s.conn()

    async def bulk():
        await c.execute("UPDATE job SET status='closed' WHERE id = ANY($1::uuid[])", jobs)
    await expect_check_violation(
        s, case, "bulk complete-listing close (E persist shape) blocked by CHECK", bulk)
    n = await c.fetchval(
        "SELECT count(*) FROM job WHERE id = ANY($1::uuid[]) AND status='open'", jobs)
    s.check(case, "no partial bulk close (all 5 still open)", n == 5, str(n))
    await c.close()


async def case_x9_async_control(s: Suite):
    case = "X9_async_negative_control"
    _, j, _ = await serving_job(s, "x9")
    c = await s.conn()
    # Async design: E persists close now, hook clears eligibility later.
    # The close cannot commit, so the hook can never run: persist is
    # blocked and the pre-close eligible state keeps serving.
    async def close_now_hook_later():
        async with c.transaction():
            await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)
    await expect_check_violation(
        s, case, "deferred-hook design: close tx aborts, hook unreachable", close_now_hook_later)
    s.check(case, "job still serving with pre-close state (stale-data consequence)",
            await in_match_view(c, j))
    # Even splitting across transactions cannot help: there is no
    # committed closed+eligible state for a later hook to repair.
    n = await c.fetchval(
        "SELECT count(*) FROM job WHERE skill_match_eligible"
        " AND NOT (is_canonical AND status='open')")
    s.check(case, "no committed closed+eligible state exists for async repair", n == 0, str(n))
    await c.close()


async def case_x11_pre(s: Suite):
    case = "X11pre_recompute_on_closed"
    _, j, _ = await serving_job(s, "x11p")
    c = await s.conn()
    await c.execute(
        "UPDATE job SET status='closed', skill_match_eligible=false,"
        " skill_provenance_state='stale',"
        " skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=$1", j)
    st = await job_state(c, j)
    pin = await c.fetchval(
        "SELECT dict_version FROM skill_dictionary_version WHERE status='active'")

    async def bad_write():
        await c.fetchval(
            "SELECT skill_recompute_write($1,$2,$3::int[],$4,$5,true)",
            j, st["skill_provenance_epoch"], [1, 2], pin, H16)
    await expect_check_violation(
        s, case, "pre-seam recompute_write(eligible=true) on closed job raises CHECK", bad_write)
    await c.close()


# ---------- post-seam cases ----------

async def case_x5_bare_close_passes(s: Suite):
    case = "X5_seam_bare_close"
    _, j, st0 = await serving_job(s, "x5")
    c = await s.conn()
    await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)  # E writes only this
    st = await job_state(c, j)
    s.check(case, "bare E close passes; eligibility cleared in same row write",
            st["status"] == "closed" and not st["skill_match_eligible"], str(dict(st)))
    s.check(case, "stale-marked with epoch exactly +1 (R1+R2 composition)",
            st["skill_provenance_state"] == "stale"
            and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"] + 1,
            str(dict(st)))
    s.check(case, "excluded from serving view at commit", not await in_match_view(c, j))
    await c.close()


async def case_x6_canonical_shapes(s: Suite):
    case = "X6_canonical_shapes"
    _, j, st0 = await serving_job(s, "x6")
    c = await s.conn()
    # merge loser: is_canonical true -> false
    await c.execute("UPDATE job SET is_canonical=false WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "merge loser de-canonicalized: cleared+stale+epoch+1",
            not st["is_canonical"] and not st["skill_match_eligible"]
            and st["skill_provenance_state"] == "stale"
            and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"] + 1,
            str(dict(st)))
    # promotion: false -> true must NOT auto-eligible
    await c.execute("UPDATE job SET is_canonical=true WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "promotion does not auto-eligible (stays stale until recompute)",
            st["is_canonical"] and not st["skill_match_eligible"]
            and st["skill_provenance_state"] == "stale", str(dict(st)))
    s.check(case, "promoted job not serving before recompute", not await in_match_view(c, j))
    u = await recompute_via_fn(s, j)
    s.check(case, "recompute after promotion restores serving",
            u == [1, 2] and await in_match_view(c, j), str(u))
    await c.close()


async def case_x7_reopen(s: Suite):
    case = "X7_reopen"
    _, j, _ = await serving_job(s, "x7")
    c = await s.conn()
    await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)
    await c.execute("UPDATE job SET status='open' WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "reopen does not auto-eligible (stale until recompute)",
            st["status"] == "open" and not st["skill_match_eligible"]
            and st["skill_provenance_state"] == "stale", str(dict(st)))
    u = await recompute_via_fn(s, j)
    s.check(case, "recompute after reopen restores serving",
            u == [1, 2] and await in_match_view(c, j), str(u))
    await c.close()


async def case_x8_bulk(s: Suite):
    case = "X8_seam_bulk"
    jobs, epochs = [], {}
    for i in range(5):
        _, j, st0 = await serving_job(s, f"x8{i}")
        jobs.append(j)
        epochs[j] = st0["skill_provenance_epoch"]
    c = await s.conn()
    await c.execute("UPDATE job SET status='closed' WHERE id = ANY($1::uuid[])", jobs)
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


async def case_x10_races(s: Suite):
    case = "X10_close_vs_recompute"
    # Order A: worker reads epoch, E closes+commits, worker CAS fenced.
    _, j, st0 = await serving_job(s, "x10a")
    w = await s.conn()
    e = await s.conn()
    r = await s.conn()
    ep = st0["skill_provenance_epoch"]
    pin = await w.fetchval(
        "SELECT dict_version FROM skill_dictionary_version WHERE status='active'")
    union, fp = await compute_union(w, j, pin)
    await e.execute("UPDATE job SET status='closed' WHERE id=$1", j)
    n = await w.fetchval(
        "SELECT skill_recompute_write($1,$2,$3::int[],$4,$5,true)", j, ep, union, pin, fp)
    s.check(case, "A: close bumps epoch -> in-flight recompute CAS fenced (0 rows)", n == 0, str(n))
    st = await job_state(r, j)
    s.check(case, "A: job remains closed/stale/ineligible (no resurrection)",
            st["status"] == "closed" and not st["skill_match_eligible"]
            and st["skill_provenance_state"] == "stale", str(dict(st)))

    # Order B: worker write commits first, then close clears it.
    _, j2, st2 = await serving_job(s, "x10b")
    ep2 = st2["skill_provenance_epoch"]
    n2 = await w.fetchval(
        "SELECT skill_recompute_write($1,$2,$3::int[],$4,$5,true)",
        j2, ep2, [1, 2], pin, H16)
    await e.execute("UPDATE job SET status='closed' WHERE id=$1", j2)
    st = await job_state(r, j2)
    s.check(case, "B: recompute-first then close -> cleared, epoch = write+1",
            n2 == 1 and st["status"] == "closed" and not st["skill_match_eligible"]
            and st["skill_provenance_epoch"] == ep2 + 2, str(dict(st)))

    # Reader visibility: uncommitted close invisible; after commit no
    # closed+eligible state is ever observable.
    _, j3, _ = await serving_job(s, "x10c")
    async with e.transaction():
        await e.execute("UPDATE job SET status='closed' WHERE id=$1", j3)
        vis = await r.fetchval("SELECT status FROM job WHERE id=$1", j3)
        s.check(case, "reader sees pre-close state while close tx uncommitted",
                vis == "open", str(vis))
    bad = await r.fetchval(
        "SELECT count(*) FROM job WHERE skill_match_eligible"
        " AND NOT (is_canonical AND status='open')")
    s.check(case, "no closed+eligible state observable after commit", bad == 0, str(bad))
    s.check(case, "closed job excluded from serving view", not await in_match_view(r, j3))
    await w.close(); await e.close(); await r.close()


async def case_x11_post(s: Suite):
    case = "X11_recompute_clamp"
    _, j, _ = await serving_job(s, "x11")
    c = await s.conn()
    await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)
    st = await job_state(c, j)
    pin = await c.fetchval(
        "SELECT dict_version FROM skill_dictionary_version WHERE status='active'")
    n = await c.fetchval(
        "SELECT skill_recompute_write($1,$2,$3::int[],$4,$5,true)",
        j, st["skill_provenance_epoch"], [1, 2], pin, H16)
    st2 = await job_state(c, j)
    s.check(case, "recompute_write on closed job: clamped, no exception, union materialized",
            n == 1 and not st2["skill_match_eligible"]
            and st2["skill_provenance_state"] == "current"
            and list(st2["skill_ids"]) == [1, 2], str(dict(st2)))
    s.check(case, "closed job still excluded from serving view",
            not await in_match_view(c, j))
    await c.close()


async def case_x12_interrupted(s: Suite):
    case = "X12_interrupted_close"
    _, j, st0 = await serving_job(s, "x12")
    c = await s.conn()
    tx = c.transaction()
    await tx.start()
    await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)
    await tx.rollback()
    st = await job_state(c, j)
    s.check(case, "rolled-back close leaves no partial stale/epoch state",
            st["status"] == "open" and st["skill_provenance_state"] == "current"
            and st["skill_match_eligible"]
            and st["skill_provenance_epoch"] == st0["skill_provenance_epoch"], str(dict(st)))
    await c.close()


async def case_x13_epoch_exactness(s: Suite):
    case = "X13_epoch_exactness"
    _, j, st0 = await serving_job(s, "x13")
    c = await s.conn()
    # stale-mark first (approval revoke path), then close the stale job
    await c.execute(
        "INSERT INTO skill_approval_record(platform_key,tenant_key,source_key,"
        "decision,decided_by,evidence_ref,rationale)"
        " VALUES('p1','x13','p1-x13','revoke','t','e','r')")
    st1 = await job_state(c, j)
    await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)
    st2 = await job_state(c, j)
    s.check(case, "close of already-stale job: no spurious epoch bump",
            st2["skill_provenance_epoch"] == st1["skill_provenance_epoch"]
            and st2["status"] == "closed" and not st2["skill_match_eligible"],
            f"{st1['skill_provenance_epoch']}->{st2['skill_provenance_epoch']}")
    # double-bump guard: current job close bumps exactly once despite
    # epoch-guard trigger also firing on the same UPDATE
    _, j2, st3 = await serving_job(s, "x13b")
    await c.execute("UPDATE job SET status='closed' WHERE id=$1", j2)
    st4 = await job_state(c, j2)
    s.check(case, "current job close: epoch exactly +1 (seam+guard no double bump)",
            st4["skill_provenance_epoch"] == st3["skill_provenance_epoch"] + 1,
            f"{st3['skill_provenance_epoch']}->{st4['skill_provenance_epoch']}")
    await c.close()


async def case_x14_mixed_tx(s: Suite):
    case = "X14_mixed_persist_tx"
    # Order 1: occurrence write, then close (same tx)
    src, j, _ = await serving_job(s, "x14a")
    c = await s.conn()
    async with c.transaction():
        await mk_occ(c, j, src, [1, 2, 4])
        await c.execute("UPDATE job SET status='closed' WHERE id=$1", j)
    st = await job_state(c, j)
    s.check(case, "occ-write then close: passes, closed+stale+ineligible",
            st["status"] == "closed" and st["skill_provenance_state"] == "stale"
            and not st["skill_match_eligible"], str(dict(st)))
    # Order 2: close, then occurrence write (same tx)
    src2, j2, _ = await serving_job(s, "x14b")
    async with c.transaction():
        await c.execute("UPDATE job SET status='closed' WHERE id=$1", j2)
        await mk_occ(c, j2, src2, [1, 2, 4])
    st = await job_state(c, j2)
    s.check(case, "close then occ-write: passes, closed+stale+ineligible",
            st["status"] == "closed" and st["skill_provenance_state"] == "stale"
            and not st["skill_match_eligible"], str(dict(st)))
    await c.close()


PRE_CASES = [case_x1_bare_close, case_x2_same_tx_ordering, case_x3_composed,
             case_x4_bulk_bare, case_x9_async_control, case_x11_pre]
POST_CASES = [case_x5_bare_close_passes, case_x6_canonical_shapes, case_x7_reopen,
              case_x8_bulk, case_x10_races, case_x11_post, case_x12_interrupted,
              case_x13_epoch_exactness, case_x14_mixed_tx]


async def run_engine(engine: int) -> Suite:
    s = Suite(engine)
    await setup(s)
    for fn in PRE_CASES:
        print(f"[{engine}] {fn.__name__}")
        await fn(s)
    psql(engine, "seamei7", "-f", str(HERE / "seam_schema_delta.sql"))
    print(f"[{engine}] seam delta applied")
    for fn in POST_CASES:
        print(f"[{engine}] {fn.__name__}")
        await fn(s)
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
            psql(engine, "postgres", "-c", "CREATE DATABASE seamei7")
            psql(engine, "seamei7", "-f", str(ENTRY / "s11/design/s11_schema.sql"))
            psql(engine, "seamei7", "-f", str(ENTRY / "va/schema/va_schema_delta.sql"))
            psql(engine, "seamei7", "-f", str(ENTRY / "gate3a-duties/duties_schema.sql"))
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
