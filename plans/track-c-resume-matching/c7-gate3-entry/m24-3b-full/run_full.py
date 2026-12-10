"""Track C Gate 3b full M24 matrix completion (pre-3c, disposable).

Executes every PARTIAL/NOT-RUN M24 entry executable pre-3c on the
migrated schema (0033/0034), reusing run_reproof's cluster/chain
infrastructure (ports 55551/55552, gate3a-reproof-scratch):

  FOLD  coordinator no-conflation check: F publication fold
        (decided_at, recorded_at, record_seq + ambiguity fail-closed)
        vs C skill fold (recorded_seq total order) — divergent-stamp
        cases prove separate semantics; static code-path assertion.
  P4    batch-scale row versioning: segmented batch reprocessor with
        per-segment pin recheck; dictionary flip mid-batch (between
        segments and mid-segment) — rows carry their extraction
        dict_version, success->outdated re-eligibility exact, stale
        pin writes fenced, no mixed-version materialization.
  P11   F-3B-6 generation fencing: claim = attempts CAS increment
        (generation token), write-back fenced on (generation, state,
        hash pin, dict pin); stale generation cannot overwrite;
        attempts bounded; run as skill_worker.
  P9    E tombstone semantics (S-5 kinds) on the migrated schema:
        closed_evicted + quota_deferred writes, kind-conflation
        CHECK rejections, shed stages, eviction sequence, re-
        admission without inherited skill evidence, no resurrection.
  X1    extraction transition table exact (state.py apply() over all
        140 (state,event) pairs + DB persistence of legal edges +
        terminal no-retry + attempts scope/cap).
  X3    budget-deferred convergence (bounded, migrated schema):
        oldest-first queue, 20/run budget, arrivals; deferred stay
        eligible; convergence bounded. Production-shaped = Gate 5.
  X4    limiter rejection -> budget_deferred mapping exact vs B
        Gate 5 contract deferral semantics + state.py; never
        terminal; attempts not consumed. Integrated conformance
        remains Gate 5.
  C1    cursor field tampering matrix + F test vectors re-run +
        parameter-enumeration, epoch_state backed by the migrated
        skill_epoch_cursor_state.
  C2    cross-session fingerprint inequality + domain separation.
  C3    kid rotation windows (<=24h), compromise revocation, salt
        rotation, unbounded window unconstructible (KeyRing fix).
  C4    keyset NULL sort_at walk on migrated schema (uuid ids).
  C5    cursor stability mid-walk: evictions + insertion + epoch
        publish mid-walk; pinned-epoch snapshot walk; retired epoch
        restarts cleanly.
  C7    deep-page cost parity: 5,000-candidate corpus, EXPLAIN
        (ANALYZE, BUFFERS) first page vs page after rank 4,000.
  C8    admission interplay: PG advisory admission (admission.py)
        full -> 503 body, cursor/epoch untouched, same cursor
        succeeds on retry; suspect-epoch 503 distinguishable.
  E3/E4/E7/E8  differential leakage oracle at spec-API level:
        >=50 frozen queries + full walks + error paths, B vs B+R
        byte-identical responses AND weights, per servable epoch
        (current + superseded_safe); error bodies identical.
  KS    kill-switch interaction at schema level: global publication
        revoke -> serving empty, suspect epoch page-1 503, cursor
        restart, epoch-0 sentinel 200-empty after recompute.

Spec-API adaptation (labelled): cursor payload job_id carries
uuid.int (128-bit) for uuid job ids; production serving must pin
the uuid<->cursor encoding at Gate 3c (finding F-3B-7). Weights
artefacts are harness-held df snapshots per published epoch
(mirrors S11 artefact residency; PG holds the epoch registry).

Usage: venv python run_full.py [--engine 16|17|both]
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
WT = HERE.parents[3]
sys.path.insert(0, str(HERE.parent / "gate3a-authoring"))
sys.path.insert(0, str(WT / "src"))

import run_reproof as rr  # noqa: E402
from jobindex.skills.extraction import state as xstate  # noqa: E402
from jobindex.skills.matching import admission, cursor as cur, idf, keyset  # noqa: E402

Suite = rr.Suite
expect_reject = rr.expect_reject
NS = uuid.UUID("12345678-1234-5678-1234-567812345678")
BASE_TS = datetime(2026, 12, 1, tzinfo=UTC)
SALT_A = bytes(range(16, 32))
SALT_B = bytes(range(32, 48))
TEST_SECRET = bytes(range(32))


def jid(ref: str) -> uuid.UUID:
    return uuid.uuid5(NS, ref)


async def mk_job_det(c, source_id, ref, skills, *, sort_at=None, city="delhi",
                     salary=50000, state="success", first_seen=None):
    j = jid(ref)
    dv = await c.fetchval(
        "SELECT dict_version FROM skill_dictionary_version WHERE status='active'")
    async with c.transaction():
        await c.execute(
            "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
            "company_normalized,content_hash,description_hash,status,is_canonical,"
            "posted_at,city_raw,salary_min,salary_currency,first_seen_at)"
            " VALUES($1,$2,$3,'T','C','c',$4,$5,'open',true,$6,$7,$8,'INR',$9)",
            j, source_id, ref, b"\x01" * 8, rr.H16, sort_at, city, salary,
            first_seen or BASE_TS)
        await rr.mk_occ(c, j, source_id, list(skills), state=state, dict_v=dv or 11)
    return j


async def epoch_state_db(c, dv, we):
    return await c.fetchval("SELECT skill_epoch_cursor_state($1,$2)", dv, we)


async def retained_dvs(c):
    rows = await c.fetch(
        "SELECT dict_version FROM skill_dictionary_version WHERE status <> 'retired'")
    return frozenset(r["dict_version"] for r in rows)


async def compute_weights(c):
    rows = await c.fetch("SELECT skill_ids FROM match_eligible_job")
    df: dict[int, int] = {}
    for r in rows:
        for s in r["skill_ids"] or []:
            df[s] = df.get(s, 0) + 1
    n = len(rows)
    weights = idf.weights_for(df, n) if n >= 1 else {}
    return weights, n, df


async def publish_epoch(c, dv, we, weights_store):
    weights, n, df = await compute_weights(c)
    df_hash = hashlib.sha256(json.dumps(df, sort_keys=True).encode()).digest()
    exists = await c.fetchval(
        "SELECT count(*) FROM skill_weights_epoch WHERE dict_version=$1 AND weights_epoch=$2",
        dv, we)
    if not exists:
        await c.execute(
            "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,"
            "input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,"
            "trigger_kind,weights_artifact_sha256,weights_format_version)"
            " VALUES($1,$2,'building',$3,$3,$3,$4,'freshness_refresh',$5,1)",
            dv, we, df_hash, n, "d" * 64)
    # M22 4.2 resolution before publish (0035): revocations in
    # earlier cases atomically suspect-mark epochs; the publish
    # guard blocks flips leaving >2 retained with unresolved
    # suspects. Clearing suspect -> superseded mirrors the epoch
    # manager's resolution path (never un-mark to serving).
    await c.execute(
        "UPDATE skill_weights_epoch SET status='superseded',"
        " superseded_at=COALESCE(superseded_at, now()),"
        " pre_suspect_status=NULL, suspect_at=NULL"
        " WHERE dict_version=$1 AND status='suspect'", dv)
    await c.execute(
        "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now()"
        " WHERE dict_version=$1 AND status='current'", dv)
    await c.execute(
        "UPDATE skill_weights_epoch SET status='current'"
        " WHERE dict_version=$1 AND weights_epoch=$2", dv, we)
    weights_store[(dv, we)] = (weights, n)
    return weights, n


def err_body(code: str) -> bytes:
    return json.dumps({"error": {"code": code, "restart": True}},
                      sort_keys=True, separators=(",", ":")).encode()


BODY_503_RECOMPUTING = json.dumps(
    {"error": {"code": "MATCH_EPOCH_RECOMPUTING", "restart": True}},
    sort_keys=True, separators=(",", ":")).encode()
BODY_503_ADMISSION = json.dumps(
    {"error": {"code": "MATCH_ADMISSION_FULL", "restart": True}},
    sort_keys=True, separators=(",", ":")).encode()


async def serve(s: Suite, *, skills, dv, we, weights_store, keyring, salt,
                filters=None, cursor_str=None, page_size=20, now=None,
                admission_conn=None):
    """Spec-API match serving. Returns (status, body_bytes, next_cursor)."""
    filters = filters or {}
    c = await s.conn()
    try:
        async with c.transaction():
            if admission_conn is not None:
                slot = await admission.try_acquire_pg(admission_conn)
                if slot is None:
                    return 503, BODY_503_ADMISSION, None
            if we == 0:
                # Epoch-0 sentinel: zero-approval state serves 200 empty.
                body = json.dumps({"results": [], "next_cursor": None},
                                  sort_keys=True, separators=(",", ":")).encode()
                return 200, body, None
            state = await epoch_state_db(c, dv, we)
            retained = await retained_dvs(c)
            query = cur.MatchQuery(skill_ids=tuple(skills), dict_version=dv,
                                   weight_epoch=we, formula_version=idf.FORMULA_VERSION,
                                   filters=filters)
            position = None
            if cursor_str is not None:
                try:
                    payload = cur.validate_cursor(
                        keyring=keyring, session_salt=salt, query=query,
                        cursor=cursor_str, retained_dict_versions=retained,
                        epoch_state=lambda d, w: state, now=now)
                except cur.MatchCursorError as e:
                    return 400, err_body(e.code), None
                position = payload.position()
            elif state in ("suspect", "unsafe"):
                return 503, BODY_503_RECOMPUTING, None
            if state in ("retired", "unknown"):
                return 400, err_body(cur.CODE_EPOCH_RETIRED), None
            weights, n = weights_store[(dv, we)]
            if n == 0:
                body = json.dumps({"results": [], "next_cursor": None},
                                  sort_keys=True, separators=(",", ":")).encode()
                return 200, body, None
            user_w = sum(idf.weight_of(weights, x, n) for x in set(skills))
            sql = ("SELECT m.id, j.origin_external_id AS ref, m.skill_ids,"
                   " m.sort_at, m.job_skill_count FROM match_eligible_job m"
                   " JOIN job j ON j.id = m.id"
                   " WHERE m.skill_ids && $1::int[]")
            args: list = [list(skills)]
            if "city" in filters:
                args.append(filters["city"])
                sql += f" AND m.city_raw = ${len(args)}"
            if "min_salary" in filters:
                args.append(filters["min_salary"])
                sql += f" AND m.salary_min >= ${len(args)}"
            rows = await c.fetch(sql, *args)
            keys = []
            for r in rows:
                matched = sum(idf.weight_of(weights, x, n)
                              for x in set(r["skill_ids"] or []) & set(skills))
                sc = idf.score(matched, user_w, r["job_skill_count"])
                keys.append((keyset.MatchKey(score=sc, sort_at=r["sort_at"],
                                             job_id=r["id"].int), r["ref"]))
            keys.sort(key=lambda t: keyset.sort_key(t[0]))
            if position is not None:
                pos = keyset.MatchKey(score=position.score, sort_at=position.sort_at,
                                      job_id=position.job_id)
                keys = [t for t in keys if keyset.is_after(t[0], pos)]
            page = keys[:page_size]
            nxt = None
            if len(keys) > page_size:
                last = page[-1][0]
                nxt = cur.mint_cursor(
                    keyring=keyring, session_salt=salt, query=query,
                    position=cur.CursorPosition(score=last.score,
                                                sort_at=last.sort_at,
                                                job_id=last.job_id))
            body = json.dumps(
                {"results": [{"ref": ref, "score": k.score} for k, ref in page],
                 "next_cursor": nxt},
                sort_keys=True, separators=(",", ":")).encode()
            return 200, body, nxt
    finally:
        await c.close()


def test_keyring():
    return cur.KeyRing(current=cur.KeyBundle(kid="kid-test-vector-1",
                                             secret=TEST_SECRET))


# ---------- FOLD: coordinator no-conflation check ----------

async def case_fold(s: Suite, ctx):
    case = "FOLD_no_conflation"
    c = await s.conn()
    t0 = datetime(2026, 12, 1, tzinfo=UTC)
    # Divergent stamps: approve decided LATER (t+2h) but recorded FIRST;
    # revoke decided EARLIER (t+1h) but recorded SECOND.
    src = await rr.mk_source(c, "foldx", pub=False, skill=False)
    await rr.approval(c, "publication_approval_record", "p1", "foldx", "approve",
                      decided_at=t0 + timedelta(hours=2), recorded_at=t0)
    await rr.approval(c, "publication_approval_record", "p1", "foldx", "revoke",
                      decided_at=t0 + timedelta(hours=1), recorded_at=t0 + timedelta(hours=3))
    await rr.approval(c, "skill_approval_record", "p1", "foldx", "approve",
                      decided_at=t0 + timedelta(hours=2), recorded_at=t0)
    await rr.approval(c, "skill_approval_record", "p1", "foldx", "revoke",
                      decided_at=t0 + timedelta(hours=1), recorded_at=t0 + timedelta(hours=3))
    pub = await rr.pub_approved(c, "p1-foldx")
    skl = await rr.skill_fold(c, "p1-foldx")
    s.check(case, "publication fold decided_at-primary: later-decided approve wins",
            pub is True, f"pub={pub}")
    s.check(case, "skill fold recorded_seq total order: later-recorded revoke wins",
            skl == "revoke", f"skill={skl}")
    s.check(case, "folds diverge on identical stamps (no conflation)",
            pub is True and skl == "revoke")
    j = await mk_job_det(c, src, "fold1", [1, 2])
    u = await rr.recompute_via_fn(s, j)
    s.check(case, "two-key AND: skill revoke blocks eligibility despite pub approve",
            u == [] and not await rr.in_match_view(c, j), str(u))
    # Ambiguity: publication same (decided, recorded) group conflict fails
    # closed; skill fold has no ambiguity concept (recorded_seq decides).
    src2 = await rr.mk_source(c, "foldy", pub=False, skill=False)
    await rr.approval(c, "publication_approval_record", "p1", "foldy", "approve",
                      decided_at=t0, recorded_at=t0)
    await rr.approval(c, "publication_approval_record", "p1", "foldy", "revoke",
                      decided_at=t0, recorded_at=t0)
    await rr.approval(c, "skill_approval_record", "p1", "foldy", "approve",
                      decided_at=t0, recorded_at=t0)
    await rr.approval(c, "skill_approval_record", "p1", "foldy", "revoke",
                      decided_at=t0, recorded_at=t0)
    pub2 = await rr.pub_approved(c, "p1-foldy")
    skl2 = await rr.skill_fold(c, "p1-foldy")
    s.check(case, "publication ambiguity (same-stamp conflict) fails closed",
            pub2 is False, f"pub={pub2}")
    s.check(case, "skill fold same-stamp: recorded_seq latest decides (revoke)",
            skl2 == "revoke", f"skill={skl2}")
    # Static code-path assertion: separate ordering implementations.
    fold_py = (WT / "src/jobindex/skills/approval_fold.py").read_text()
    pub_py = (WT / "src/jobindex/db/publication_recording.py").read_text()
    s.check(case, "skill fold ordering is recorded_seq total order "
            "(approval_fold.py, no decided_at ordering key)",
            "record.recorded_seq > current.recorded_seq" in fold_py)
    s.check(case, "publication fold ordering is (decided_at, recorded_at, "
            "record_seq) (publication_recording.py, distinct function)",
            "(record.decided_at, record.recorded_at, record.record_seq)" in pub_py)
    s.check(case, "two-key eligibility composes distinct folds "
            "(pub policy imported, skill fold separate; no shared ordering)",
            "build_policy_from_records" in fold_py
            and "recorded_seq > current" not in pub_py)
    await c.close()


# ---------- P4: batch-scale row versioning ----------

async def extract_write(c, occ_id, skills, dv):
    return await c.execute(
        "UPDATE job_occurrence SET skill_ids_enc=skill_ids_enc_encode($2::int[]),"
        " skill_dict_version=$3, skill_extraction_state='success',"
        " skill_description_hash=$4 WHERE id=$1",
        occ_id, list(skills), dv, rr.H16)


async def case_p4(s: Suite, ctx):
    case = "P4_batch_versioning"
    c = await s.conn()
    src = await rr.mk_source(c, "p4")
    jobs = []
    for i in range(40):
        j = await mk_job_det(c, src, f"p4-{i:02d}", [1, 2], state="pending")
        jobs.append(j)
    occs = {r["job_id"]: r["id"] for r in await c.fetch(
        "SELECT id, job_id FROM job_occurrence WHERE job_id = ANY($1::uuid[])", jobs)}

    async def segment(job_slice, pin, skills):
        done = 0
        for j in job_slice:
            await extract_write(c, occs[j], skills, pin)
            u = await rr.recompute_via_fn(s, j)
            if u is not None:
                done += 1
        return done

    # Segments 1-2 under v11.
    d = await segment(jobs[:20], 11, [1, 2])
    s.check(case, "segments 1-2 extracted+materialized under v11 (20 jobs)",
            d == 20, f"done={d}")
    n11 = await c.fetchval(
        "SELECT count(*) FROM job_occurrence WHERE job_id = ANY($1::uuid[])"
        " AND skill_extraction_state='success' AND skill_dict_version=11", jobs[:20])
    s.check(case, "rows carry dict_version=11 they were extracted under", n11 == 20, str(n11))
    # Flip to v12 between segments.
    async with c.transaction():
        await c.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now() WHERE dict_version=11")
        await c.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now() WHERE dict_version=12")
    stale = await c.fetchval(
        "SELECT count(*) FROM job WHERE id = ANY($1::uuid[])"
        " AND skill_provenance_state='stale'", jobs[:20])
    s.check(case, "flip stale-marks all 20 v11-materialized jobs", stale == 20, str(stale))
    served = await c.fetchval(
        "SELECT count(*) FROM match_eligible_job WHERE id = ANY($1::uuid[])", jobs[:20])
    s.check(case, "no v11 job served post-flip (currency predicate)", served == 0, str(served))
    # Stale-pin segment attempt: worker still pinned v11 writes evidence
    # stamped v11, definer recompute fenced; worker pin-recheck aborts.
    await extract_write(c, occs[jobs[20]], [1, 2], 11)
    st = await rr.job_state(c, jobs[20])
    n = await c.fetchval("SELECT skill_recompute_write($1,$2,ARRAY[1,2],11,$3,true)",
                         jobs[20], st["skill_provenance_epoch"], b"\x07" * 16)
    s.check(case, "stale-pin (v11) recompute write fenced post-flip (0 rows)", n == 0, f"n={n}")
    # success->outdated re-eligibility exact: worker marks v11 successes outdated.
    await c.execute(
        "UPDATE job_occurrence SET skill_extraction_state='outdated'"
        " WHERE job_id = ANY($1::uuid[]) AND skill_extraction_state='success'"
        " AND skill_dict_version=11", jobs)
    n_out = await c.fetchval(
        "SELECT count(*) FROM job_occurrence WHERE job_id = ANY($1::uuid[])"
        " AND skill_extraction_state='outdated'", jobs)
    s.check(case, "success->outdated re-eligibility exact (21 v11 rows)",
            n_out == 21, str(n_out))
    # Reprocess all under v12 (skill 2 retired in v12; evidence {1,3}).
    d = await segment(jobs, 12, [1, 3])
    s.check(case, "batch resumes under v12: all 40 materialized", d == 40, f"done={d}")
    mixed = await c.fetchval(
        "SELECT count(*) FROM job WHERE id = ANY($1::uuid[])"
        " AND (skill_dict_version <> 12 OR skill_ids <> ARRAY[1,3])", jobs)
    s.check(case, "no mixed-version materialization (all rows v12 {1,3})",
            mixed == 0, str(mixed))
    served = await c.fetchval(
        "SELECT count(*) FROM match_eligible_job WHERE id = ANY($1::uuid[])", jobs)
    s.check(case, "all 40 serving under v12", served == 40, str(served))
    # Mid-segment flip: flip back to v11 while a segment tx is open;
    # in-flight v12 writes fence at recompute; evidence stamps stay v12.
    w = await s.conn()
    tx = w.transaction()
    await tx.start()
    await extract_write(w, occs[jobs[0]], [1, 3], 12)

    async def flip_back():
        cc = await s.conn()
        async with cc.transaction():
            await cc.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now() WHERE dict_version=12")
            await cc.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now() WHERE dict_version=11")
        await cc.close()
    flip_task = asyncio.create_task(flip_back())
    await asyncio.sleep(0.3)
    s.check(case, "mid-segment flip blocks on in-flight segment job lock "
            "(serialization, no torn flip)", not flip_task.done())
    await tx.commit()
    await asyncio.wait_for(flip_task, 10)
    st = await rr.job_state(c, jobs[0])
    n = await c.fetchval("SELECT skill_recompute_write($1,$2,ARRAY[1,3],12,$3,true)",
                         jobs[0], st["skill_provenance_epoch"], b"\x07" * 16)
    s.check(case, "mid-segment flip: in-flight v12 recompute fenced (0 rows)", n == 0, f"n={n}")
    dv_row = await c.fetchval(
        "SELECT skill_dict_version FROM job_occurrence WHERE id=$1", occs[jobs[0]])
    s.check(case, "in-flight row retains its extraction stamp v12 (not rewritten)",
            dv_row == 12, str(dv_row))
    s.check(case, "flipped-back job not served until reprocessed under v11",
            not await rr.in_match_view(c, jobs[0]))
    await extract_write(c, occs[jobs[0]], [1, 2], 11)
    u = await rr.recompute_via_fn(s, jobs[0])
    s.check(case, "reprocess under v11 restores serving {1,2}", u == [1, 2], str(u))
    # Restore v12 for later cases.
    async with c.transaction():
        await c.execute("UPDATE skill_dictionary_version SET status='superseded',superseded_at=now() WHERE dict_version=11")
        await c.execute("UPDATE skill_dictionary_version SET status='active',activated_at=now() WHERE dict_version=12")
    await w.close(); await c.close()


# ---------- P11: F-3B-6 generation fencing ----------

ATTEMPTABLE = ("pending", "outdated", "budget_deferred",
               "unavailable_retryable", "failed_transient")


async def claim(c, occ_id, expected_attempts):
    """Generation claim: CAS-increment attempts; token = new attempts."""
    return await c.fetchval(
        "UPDATE job_occurrence SET skill_attempts = skill_attempts + 1"
        " WHERE id=$1 AND skill_attempts=$2"
        " AND skill_extraction_state = ANY($3::text[])"
        " AND skill_attempts < 5"
        " RETURNING skill_attempts", occ_id, expected_attempts, list(ATTEMPTABLE))


async def fenced_write(c, occ_id, generation, skills, dv):
    """Write-back fenced on generation + attemptable state + hash pin + dict pin."""
    return await c.fetchval(
        "UPDATE job_occurrence o SET skill_ids_enc=skill_ids_enc_encode($3::int[]),"
        " skill_dict_version=$4, skill_extraction_state='success',"
        " skill_description_hash=j.description_hash"
        " FROM job j WHERE o.id=$1 AND j.id=o.job_id"
        " AND o.skill_attempts=$2 AND o.skill_extraction_state = ANY($5::text[])"
        " AND $4 = (SELECT dict_version FROM skill_dictionary_version WHERE status='active')"
        " RETURNING o.id", occ_id, generation, list(skills), dv, list(ATTEMPTABLE))


async def case_p11(s: Suite, ctx):
    case = "P11_generation_fencing"
    c = await s.conn("skill_worker")
    cc = await s.conn()
    j = await mk_job_det(cc, ctx["src_ok"], "p11-1", [1, 2], state="pending")
    occ = await cc.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    dv = await cc.fetchval(
        "SELECT dict_version FROM skill_dictionary_version WHERE status='active'")
    # Two workers race the claim with expected attempts=0: exactly one wins gen1.
    w2 = await s.conn("skill_worker")
    g1 = await claim(c, occ, 0)
    g_b = await claim(w2, occ, 0)
    s.check(case, "claim CAS: exactly one worker wins generation 1",
            g1 == 1 and g_b is None, f"g1={g1} gb={g_b}")
    # Worker B re-reads and claims generation 2 (supersedes A).
    g2 = await claim(w2, occ, 1)
    s.check(case, "second claim supersedes: generation 2", g2 == 2, str(g2))
    # Stale generation A write fenced; generation B write lands.
    wa = await fenced_write(c, occ, 1, [1, 2], dv)
    wb = await fenced_write(w2, occ, 2, [1, 4], dv)
    s.check(case, "stale generation write fenced (no overwrite)", wa is None, str(wa))
    s.check(case, "current generation write lands (exactly one durable write)",
            wb is not None, str(wb))
    enc = await cc.fetchval(
        "SELECT skill_ids_enc_decode(skill_ids_enc) FROM job_occurrence WHERE id=$1", occ)
    s.check(case, "durable evidence is generation-2 write {1,4}", list(enc) == [1, 4], str(enc))
    # Post-success stale retry fenced by state.
    wa2 = await fenced_write(c, occ, 2, [1, 2], dv)
    s.check(case, "post-success retry fenced (state no longer attemptable)",
            wa2 is None, str(wa2))
    # Hash pin: content changes mid-flight fence the write.
    j2 = await mk_job_det(cc, ctx["src_ok"], "p11-2", [1], state="pending")
    occ2 = await cc.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j2)
    g = await claim(c, occ2, 0)
    await cc.execute("UPDATE job SET description_hash=$2 WHERE id=$1", j2, b"\x09" * 16)
    # Worker captured hash pin H16 at claim; write pins to claim-time hash:
    w_hash = await c.fetchval(
        "UPDATE job_occurrence o SET skill_ids_enc=skill_ids_enc_encode(ARRAY[1]),"
        " skill_dict_version=$3, skill_extraction_state='success',"
        " skill_description_hash=$4 FROM job j WHERE o.id=$1 AND j.id=o.job_id"
        " AND o.skill_attempts=$2 AND j.description_hash=$4 RETURNING o.id",
        occ2, g, dv, rr.H16)
    s.check(case, "hash-pin fence: content change mid-flight fences write",
            w_hash is None, str(w_hash))
    # Dict pin: write under non-active dict fenced.
    w_dict = await fenced_write(c, occ2, g, [1], 11 if dv == 12 else 12)
    s.check(case, "dict-pin fence: non-active dict_version write fenced",
            w_dict is None, str(w_dict))
    # Attempts bounded: claim at attempts=5 refused; CHECK backstop.
    await cc.execute("UPDATE job_occurrence SET skill_attempts=5 WHERE id=$1", occ2)
    g5 = await claim(c, occ2, 5)
    s.check(case, "attempts cap: claim at 5 refused (bounded per scope)",
            g5 is None, str(g5))

    async def probe6():
        async with cc.transaction():
            await cc.execute("UPDATE job_occurrence SET skill_attempts=6 WHERE id=$1", occ2)
    await expect_reject(s, case, "schema CHECK backstop: attempts=6 rejected",
                        probe6, "ck_job_occurrence_skill_attempts")
    await w2.close(); await c.close(); await cc.close()


# ---------- P9: E tombstone semantics ----------

async def case_p9(s: Suite, ctx):
    case = "P9_tombstones"
    c = await s.conn()
    src = await rr.mk_source(c, "p9a")
    j = await mk_job_det(c, src, "p9a-1", [1, 3])
    u = await rr.recompute_via_fn(s, j)
    assert u == [1, 3] and await rr.in_match_view(c, j), f"p9 fixture failed: {u}"
    occ = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    ext = await c.fetchval("SELECT origin_external_id FROM job WHERE id=$1", j)
    # E eviction sequence: close (seam) -> tombstone -> delete occ -> delete job.
    await rr.close_job(c, j)
    s.check(case, "evicted job excluded from serving at close commit",
            not await rr.in_match_view(c, j))
    await c.execute(
        "INSERT INTO job_tombstone(origin_source_id,origin_external_id,kind,content_hash,"
        "description_hash,was_canonical,closure_evidence_kind,closure_evidence_at,"
        "first_seen_at,expires_at) VALUES($1,$2,'closed_evicted',$3,$4,true,"
        "'absent_from_full_listing',now(),now(),now()+interval '90 days')",
        src, ext, b"\x01" * 8, rr.H16)
    s.check(case, "closed_evicted tombstone write accepted (S-5 shape)", True)

    async def conflated():
        async with c.transaction():
            await c.execute(
                "INSERT INTO job_tombstone(origin_source_id,origin_external_id,kind,"
                "content_hash,was_canonical,closure_evidence_kind,closure_evidence_at,"
                "first_seen_at,deferred_reason,expires_at) VALUES($1,'x1','closed_evicted',"
                "$2,true,'absent_from_full_listing',now(),now(),'source_quota',"
                "now()+interval '1 day')", src, b"\x01" * 8)
    await expect_reject(s, case, "kind conflation rejected: closed_evicted + deferred_reason",
                        conflated, "ck_job_tombstone_closed_evicted_fields")

    async def conflated2():
        async with c.transaction():
            await c.execute(
                "INSERT INTO job_tombstone(origin_source_id,origin_external_id,kind,"
                "content_hash,closure_evidence_kind,closure_evidence_at,deferred_reason,"
                "first_deferred_at,last_seen_at,quota_snapshot,expires_at)"
                " VALUES($1,'x2','quota_deferred',$2,'absent_from_full_listing',now(),"
                "'source_quota',now(),now(),'{}'::jsonb,now()+interval '1 day')",
                src, b"\x01" * 8)
    await expect_reject(s, case, "kind conflation rejected: quota_deferred + closure evidence",
                        conflated2, "ck_job_tombstone_quota_deferred_fields")
    # Delete occurrences then job (FK order), tombstone survives.
    await c.execute("DELETE FROM job_occurrence WHERE id=$1", occ)
    await c.execute("DELETE FROM job WHERE id=$1", j)
    n = await c.fetchval("SELECT skill_recompute_write($1,0,ARRAY[1],12,$2,true)",
                         j, b"\x07" * 16)
    s.check(case, "recompute after eviction: 0 rows, no resurrection", n == 0, f"n={n}")
    alive = await c.fetchval("SELECT count(*) FROM job WHERE id=$1", j)
    s.check(case, "evicted job stays deleted", alive == 0)
    # Re-admission: same origin identity returns; no inherited skill evidence.
    j2 = await mk_job_det(c, src, "p9a-readmit", [1, 2], state="pending")
    await c.execute(
        "UPDATE job_tombstone SET state='admitted', admitted_job_id=$3, admitted_at=now()"
        " WHERE origin_source_id=$1 AND origin_external_id=$2", src, ext, j2)
    st = await rr.job_state(c, j2)
    enc = await c.fetchval(
        "SELECT skill_ids_enc FROM job_occurrence WHERE job_id=$1", j2)
    s.check(case, "re-admitted job starts uneligible with no inherited evidence",
            not st["skill_match_eligible"] and enc is None
            and not await rr.in_match_view(c, j2), str(dict(st)))
    # quota_deferred lifecycle: never-admitted posting, then admission.
    await c.execute(
        "INSERT INTO job_tombstone(origin_source_id,origin_external_id,kind,content_hash,"
        "deferred_reason,first_deferred_at,last_seen_at,quota_snapshot,expires_at)"
        " VALUES($1,'p9-qd','quota_deferred',$2,'global_budget',now(),now(),"
        "'{\"budget\":400}'::jsonb,now()+interval '30 days')", src, b"\x02" * 8)
    s.check(case, "quota_deferred tombstone write accepted (S-5 shape)", True)
    # Shed stages: stage1 requires description_hash NULL.
    async def shed_bad():
        async with c.transaction():
            await c.execute(
                "UPDATE job_tombstone SET shed_stage=1 WHERE origin_source_id=$1"
                " AND origin_external_id=$2", src, ext)
    await expect_reject(s, case, "shed stage1 with description_hash retained rejected",
                        shed_bad, "ck_job_tombstone_shed_stage1_drops_description")
    await c.execute(
        "UPDATE job_tombstone SET description_hash=NULL, shed_stage=1, shed_at=now()"
        " WHERE origin_source_id=$1 AND origin_external_id=$2", src, ext)
    s.check(case, "shed stage1 after dropping description_hash accepted", True)
    # Tombstone carries no skill data; reader denied.
    cols = await c.fetch(
        "SELECT column_name FROM information_schema.columns"
        " WHERE table_name='job_tombstone' AND column_name LIKE '%skill%'")
    s.check(case, "tombstone schema carries no skill columns", len(cols) == 0)
    r = await s.conn("search_reader")

    async def reader_probe():
        async with r.transaction():
            await r.fetch("SELECT * FROM job_tombstone LIMIT 1")
    await expect_reject(s, case, "reader denied job_tombstone (deny-by-default)",
                        reader_probe, "permission denied")
    await r.close(); await c.close()


# ---------- X1/X3/X4: extraction states + convergence ----------

async def case_x1(s: Suite, ctx):
    case = "X1_transitions"
    c = await s.conn()
    legal = 0
    illegal = 0
    for st in xstate.State:
        for ev in xstate.Event:
            rec = xstate.ExtractionRecord(state=st, content_hash="h1",
                                          dict_version=11, attempts=1)
            try:
                out = xstate.apply(rec, ev, now=1000.0, new_dict_version=12,
                                   new_content_hash="h2")
                legal += 1
                assert (st, ev) in xstate.TRANSITIONS
                assert out.state == xstate.TRANSITIONS[(st, ev)] or ev in (
                    xstate.Event.PERMISSION_WITHDRAWN, xstate.Event.PURGE_COMPLETED,
                    xstate.Event.CONTENT_CHANGED, xstate.Event.DICTIONARY_BUMPED,
                    xstate.Event.PERMISSION_GRANTED)
            except xstate.InvalidTransition:
                illegal += 1
                assert (st, ev) not in xstate.TRANSITIONS
    s.check(case, f"transition table exact over 140 (state,event) pairs "
            f"({legal} legal / {illegal} rejected)", legal + illegal == 140)
    attempt_events = [xstate.Event.EXTRACTION_SUCCEEDED,
                      xstate.Event.EXTRACTION_FAILED_TRANSIENT,
                      xstate.Event.BUDGET_DEFERRED]
    term_ok = True
    for st in xstate.State:
        if not st.is_terminal:
            continue
        rec = xstate.ExtractionRecord(state=st, content_hash="h1", dict_version=11)
        if xstate.is_eligible(rec, now=10**9):
            term_ok = False
        for ev in attempt_events:
            try:
                xstate.apply(rec, ev, now=0.0)
                term_ok = False
            except xstate.InvalidTransition:
                pass
    s.check(case, "terminal states: no retry edge, never eligible", term_ok)
    # Attempts bounded per (hash, dict_version) scope.
    rec = xstate.ExtractionRecord(state=xstate.State.PENDING, content_hash="h1",
                                  dict_version=11)
    for i in range(5):
        rec = xstate.apply(rec, xstate.Event.EXTRACTION_FAILED_TRANSIENT, now=float(i * 4000))
    s.check(case, "5 transient failures: attempts=5, eligibility exhausted",
            rec.attempts == 5 and not xstate.is_eligible(rec, now=10**9))
    rec2 = xstate.apply(rec, xstate.Event.DICTIONARY_BUMPED, new_dict_version=12)
    s.check(case, "dict bump starts fresh attempt scope (pending, attempts=0)",
            rec2.state == xstate.State.PENDING and rec2.attempts == 0
            and xstate.is_eligible(rec2))
    rec3 = xstate.apply(rec, xstate.Event.CONTENT_CHANGED, new_content_hash="h2")
    s.check(case, "content change starts fresh attempt scope",
            rec3.state == xstate.State.PENDING and rec3.attempts == 0)
    # Re-eligibility rules exact.
    succ = xstate.ExtractionRecord(state=xstate.State.SUCCESS, content_hash="h1",
                                   dict_version=11)
    s.check(case, "dict bump: success -> outdated (re-eligible)",
            xstate.apply(succ, xstate.Event.DICTIONARY_BUMPED,
                         new_dict_version=12).state == xstate.State.OUTDATED)
    blocked = xstate.ExtractionRecord(state=xstate.State.PERMISSION_BLOCKED,
                                      content_hash="h1", dict_version=11,
                                      purge_required=True)
    s.check(case, "permission grant: blocked -> pending; withdrawal purges",
            xstate.apply(blocked, xstate.Event.PERMISSION_GRANTED).state
            == xstate.State.PENDING
            and xstate.apply(succ, xstate.Event.PERMISSION_WITHDRAWN).purge_required)
    # DB persistence of legal edges + shape CHECKs.
    j = await mk_job_det(c, ctx["src_ok"], "x1-1", [1], state="pending")
    occ = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    await c.execute(
        "UPDATE job_occurrence SET skill_extraction_state='budget_deferred' WHERE id=$1", occ)
    await c.execute(
        "UPDATE job_occurrence SET skill_extraction_state='failed_transient',"
        " skill_attempts=1, skill_last_error_code='t' WHERE id=$1", occ)
    s.check(case, "legal edges persist (pending->budget_deferred->failed_transient)", True)

    async def bad_state():
        async with c.transaction():
            await c.execute(
                "UPDATE job_occurrence SET skill_extraction_state='bogus' WHERE id=$1", occ)
    await expect_reject(s, case, "unknown state rejected by CHECK",
                        bad_state, "ck_job_occurrence_skill_state")

    async def bad_success():
        async with c.transaction():
            await c.execute(
                "UPDATE job_occurrence SET skill_extraction_state='success',"
                " skill_ids_enc=NULL WHERE id=$1", occ)
    await expect_reject(s, case, "success without evidence rejected (shape CHECK)",
                        bad_success, "ck_job_occurrence_skill_success_shape")
    await c.close()


async def case_x3(s: Suite, ctx):
    case = "X3_convergence"
    c = await s.conn()
    src = await rr.mk_source(c, "x3")
    total = 200
    for i in range(total):
        await mk_job_det(c, src, f"x3-{i:03d}", [1], state="pending",
                         first_seen=BASE_TS + timedelta(minutes=i))
    budget = 20
    extracted_order: list[int] = []
    runs = 0
    arrivals_left = 50
    while runs < 40:
        runs += 1
        rows = await c.fetch(
            "SELECT o.id, j.origin_external_id AS ref FROM job_occurrence o"
            " JOIN job j ON j.id=o.job_id WHERE o.source_id=$1"
            " AND o.skill_extraction_state IN ('pending','budget_deferred','outdated')"
            " ORDER BY j.first_seen_at ASC, o.id LIMIT $2", src, budget)
        for r in rows:
            await extract_write(c, r["id"], [1], 12)
            extracted_order.append(int(r["ref"].split("-")[1]))
        await c.execute(
            "UPDATE job_occurrence SET skill_extraction_state='budget_deferred'"
            " WHERE source_id=$1 AND skill_extraction_state='pending'", src)
        if arrivals_left > 0:
            for k in range(5):
                idx = total + (50 - arrivals_left) + k
                await mk_job_det(c, src, f"x3-{idx:03d}", [1], state="pending",
                                 first_seen=BASE_TS + timedelta(minutes=idx))
            arrivals_left -= 5
        remaining = await c.fetchval(
            "SELECT count(*) FROM job_occurrence WHERE source_id=$1"
            " AND skill_extraction_state IN ('pending','budget_deferred','outdated')", src)
        if remaining == 0 and arrivals_left == 0:
            break
    s.check(case, "convergence: all 250 postings extracted under 20/run budget",
            len(extracted_order) == 250, f"extracted={len(extracted_order)} runs={runs}")
    s.check(case, "oldest-first priority exact (extraction order = age order)",
            extracted_order == sorted(extracted_order))
    s.check(case, "bounded convergence (<=20 runs for 250 @20/run + arrivals)",
            runs <= 20, f"runs={runs}")
    att = await c.fetchval(
        "SELECT max(skill_attempts) FROM job_occurrence WHERE source_id=$1", src)
    s.check(case, "deferral consumes no attempts", att == 0, str(att))
    await c.close()


async def case_x4(s: Suite, ctx):
    case = "X4_limiter_mapping"
    c = await s.conn()
    ok = True
    for st in (xstate.State.PENDING, xstate.State.OUTDATED,
               xstate.State.BUDGET_DEFERRED, xstate.State.UNAVAILABLE_RETRYABLE,
               xstate.State.FAILED_TRANSIENT):
        rec = xstate.ExtractionRecord(state=st, content_hash="h", dict_version=12,
                                      attempts=2)
        out = xstate.apply(rec, xstate.Event.BUDGET_DEFERRED)
        ok = ok and out.state == xstate.State.BUDGET_DEFERRED \
            and out.attempts == 2 and xstate.is_eligible(out)
    s.check(case, "limiter rejection -> budget_deferred from every attemptable state, "
            "attempts preserved, still eligible", ok)
    term = xstate.ExtractionRecord(state=xstate.State.FAILED_PERMANENT,
                                   content_hash="h", dict_version=12)
    try:
        xstate.apply(term, xstate.Event.BUDGET_DEFERRED)
        term_ok = False
    except xstate.InvalidTransition:
        term_ok = True
    s.check(case, "limiter rejection never resurrects terminal states", term_ok)
    # DB: deferred rows remain eligible next run (skip rule does not skip them).
    j = await mk_job_det(c, ctx["src_ok"], "x4-1", [1], state="pending")
    occ = await c.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    await c.execute(
        "UPDATE job_occurrence SET skill_extraction_state='budget_deferred' WHERE id=$1", occ)
    rec = xstate.ExtractionRecord(state=xstate.State.BUDGET_DEFERRED,
                                  content_hash="h", dict_version=12)
    s.check(case, "budget_deferred is not skip-current and stays eligible",
            xstate.is_eligible(rec)
            and not xstate.skip_current(rec, content_hash="h", dict_version=12))
    await c.close()


# ---------- C1/C2/C3: cursor matrix vs migrated epoch registry ----------

async def case_c123(s: Suite, ctx):
    case = "C1_tamper"
    c = await s.conn()
    kr = test_keyring()
    # F test vectors (CURSOR_SECRET_OPS_INTERFACE §4) re-run.
    ck, fk = cur.derive_keys(kr.current)
    s.check(case, "F vector: cursor_key",
            ck.hex() == "705618cccbbf8b873506f6e1362a0cdf12299d267c9c1cc7ab47d61864eb4fd9")
    s.check(case, "F vector: fingerprint_key",
            fk.hex() == "ffaac0a97e884f3fac794e18ba452ae7fbd7c39938e764edf174bd66b79a4a64")
    s.check(case, "F vector: fingerprint {1,2,3} dv=8",
            cur.compute_fingerprint(fingerprint_key=fk, session_salt=SALT_A,
                                    skill_ids=[1, 2, 3], dict_version=8)
            == "3d3d4d4811e75cfc44d54ad04e37f6ec")
    q_vec = cur.MatchQuery(skill_ids=(1, 2, 3), dict_version=8, weight_epoch=4,
                           formula_version=idf.FORMULA_VERSION,
                           filters={"location": "delhi", "remote": True})
    s.check(case, "F vector: filter hash",
            q_vec.canonical_filter_hash()
            == "dc212a6c65b8a6e28d2092b84e7e33b7741bb86706e0b8ddbd46b7f5997ed512")
    vec_cursor = cur.mint_cursor(
        keyring=kr, session_salt=SALT_A, query=q_vec,
        position=cur.CursorPosition(score=8123,
                                    sort_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
                                    job_id=4242))
    s.check(case, "F vector: cursor (dated)",
            vec_cursor == "m1:eyJkdiI6OCwiZmgiOiJkYzIxMmE2YzY1YjhhNmUyOGQyMDkyYjg0ZTdlMzNiNzc0MWJiODY3MDZlMGI4ZGRiZDQ2YjdmNTk5N2VkNTEyIiwiZnAiOiIzZDNkNGQ0ODExZTc1Y2ZjNDRkNTRhZDA0ZTM3ZjZlYyIsImZ2IjoiaWRmMTAwMF9sbl92MSIsImpvYl9pZCI6NDI0Miwia2lkIjoia2lkLXRlc3QtdmVjdG9yLTEiLCJzY29yZSI6ODEyMywic29ydF9hdCI6IjIwMjYtMTEtMjdUMDk6MzA6MDArMDA6MDAiLCJ2IjoxLCJ3ZSI6NH0:ROgnqwpRC4qT3jeur_bbx9AAd-rsGx4fg8-wFeewjBg")
    # Live cursor pinned to migrated epoch (dv=12 active after P4; epoch 1).
    await publish_epoch(c, 12, 1, {})
    state12_1 = await epoch_state_db(c, 12, 1)
    retained = await retained_dvs(c)
    q = cur.MatchQuery(skill_ids=(1, 2, 3), dict_version=12, weight_epoch=1,
                       formula_version=idf.FORMULA_VERSION,
                       filters={"city": "delhi"})
    pos = cur.CursorPosition(score=5000, sort_at=BASE_TS, job_id=jid("c1-pos").int)
    good = cur.mint_cursor(keyring=kr, session_salt=SALT_A, query=q, position=pos)
    payload = cur.validate_cursor(keyring=kr, session_salt=SALT_A, query=q,
                                  cursor=good, retained_dict_versions=retained,
                                  epoch_state=lambda d, w: state12_1)
    s.check(case, "untampered cursor validates vs migrated epoch registry",
            payload.weight_epoch == 1 and state12_1 in ("current", "superseded_safe"),
            f"state={state12_1}")
    # Tamper each bound field (attacker re-encodes payload, MAC stale).
    import base64 as b64
    parts = good.split(":")
    data = json.loads(b64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))

    def tampered(field, value):
        d = dict(data)
        d[field] = value
        body = b64.urlsafe_b64encode(json.dumps(d, sort_keys=True,
                                                separators=(",", ":")).encode()
                                     ).rstrip(b"=").decode()
        return f"m1:{body}:{parts[2]}"

    tampers = [("v", 2), ("kid", "kid-other"), ("fp", "0" * 32), ("dv", 11),
               ("we", 99), ("fv", "idf9999"), ("fh", "0" * 64),
               ("score", 1), ("sort_at", None), ("job_id", 7)]
    all_rejected = True
    for field, value in tampers:
        try:
            cur.validate_cursor(keyring=kr, session_salt=SALT_A, query=q,
                                cursor=tampered(field, value),
                                retained_dict_versions=retained,
                                epoch_state=lambda d, w: state12_1)
            all_rejected = False
            print(f"  tamper accepted: {field}")
        except cur.MatchCursorError as e:
            if e.code != cur.CODE_INVALID:
                all_rejected = False
                print(f"  tamper {field}: code {e.code}")
    s.check(case, "every single-field tamper rejected as MATCH_CURSOR_INVALID",
            all_rejected)
    # Query-side binding: changed filters / skills / formula.
    def expect_code(query, salt, code):
        try:
            cur.validate_cursor(keyring=kr, session_salt=salt, query=query,
                                cursor=good, retained_dict_versions=retained,
                                epoch_state=lambda d, w: state12_1)
            return False
        except cur.MatchCursorError as e:
            return e.code == code
    q_filt = cur.MatchQuery(skill_ids=(1, 2, 3), dict_version=12, weight_epoch=1,
                            formula_version=idf.FORMULA_VERSION,
                            filters={"city": "mumbai"})
    q_skill = cur.MatchQuery(skill_ids=(1, 2, 4), dict_version=12, weight_epoch=1,
                             formula_version=idf.FORMULA_VERSION,
                             filters={"city": "delhi"})
    q_form = cur.MatchQuery(skill_ids=(1, 2, 3), dict_version=12, weight_epoch=1,
                            formula_version="idf9999_v9", filters={"city": "delhi"})
    s.check(case, "filter change -> SKILL_SET_CHANGED",
            expect_code(q_filt, SALT_A, cur.CODE_SKILL_SET_CHANGED))
    s.check(case, "skill-set change -> SKILL_SET_CHANGED (fingerprint)",
            expect_code(q_skill, SALT_A, cur.CODE_SKILL_SET_CHANGED))
    s.check(case, "formula change -> SKILL_SET_CHANGED",
            expect_code(q_form, SALT_A, cur.CODE_SKILL_SET_CHANGED))
    # Parameter enumeration: every MatchQuery field bound.
    import dataclasses
    qfields = {f.name for f in dataclasses.fields(cur.MatchQuery)}
    s.check(case, "parameter enumeration: all result-affecting params bound",
            qfields == set(cur.PARAMETER_BINDINGS.keys()), str(qfields))
    # MAC-valid semantic probes: unknown dict / unknown epoch.
    q99 = cur.MatchQuery(skill_ids=(1, 2, 3), dict_version=99, weight_epoch=1,
                         formula_version=idf.FORMULA_VERSION, filters={"city": "delhi"})
    c99 = cur.mint_cursor(keyring=kr, session_salt=SALT_A, query=q99, position=pos)
    try:
        cur.validate_cursor(keyring=kr, session_salt=SALT_A, query=q99, cursor=c99,
                            retained_dict_versions=retained,
                            epoch_state=lambda d, w: "unknown")
        ok99 = False
    except cur.MatchCursorError as e:
        ok99 = e.code == cur.CODE_DICT_RETIRED
    s.check(case, "MAC-valid cursor for unretained dict -> DICT_RETIRED", ok99)
    # --- C2 ---
    case = "C2_cross_session"
    fp_a = cur.compute_fingerprint(fingerprint_key=fk, session_salt=SALT_A,
                                   skill_ids=[1, 2, 3], dict_version=12)
    fp_b = cur.compute_fingerprint(fingerprint_key=fk, session_salt=SALT_B,
                                   skill_ids=[1, 2, 3], dict_version=12)
    s.check(case, "same skill set, different sessions -> different fingerprints",
            fp_a != fp_b)
    s.check(case, "cross-session cursor rejected (SKILL_SET_CHANGED)",
            expect_code(q, SALT_B, cur.CODE_SKILL_SET_CHANGED))
    try:
        cur.compute_fingerprint(fingerprint_key=fk, session_salt=b"short",
                                skill_ids=[1], dict_version=12)
        unsalted = False
    except ValueError:
        unsalted = True
    s.check(case, "unsalted/short-salt fingerprint construction absent (raises)", unsalted)
    s.check(case, "domain separation: cursor_key != fingerprint_key", ck != fk)
    forged = f"m1:{parts[1]}:{fp_a}"
    try:
        cur.validate_cursor(keyring=kr, session_salt=SALT_A, query=q, cursor=forged,
                            retained_dict_versions=retained,
                            epoch_state=lambda d, w: state12_1)
        forged_ok = False
    except cur.MatchCursorError as e:
        forged_ok = e.code == cur.CODE_INVALID
    s.check(case, "fingerprint cannot replay as MAC", forged_ok)
    # --- C3 ---
    case = "C3_kid_rotation"
    now = 1_800_000_000.0
    kr_rot = cur.KeyRing(
        current=cur.KeyBundle(kid="kid-2026-12-2", secret=b"\xaa" * 32),
        previous=kr.current, previous_valid_until=now + 24 * 3600)
    try:
        cur.validate_cursor(keyring=kr_rot, session_salt=SALT_A, query=q, cursor=good,
                            retained_dict_versions=retained,
                            epoch_state=lambda d, w: state12_1, now=now + 3600)
        in_window = True
    except cur.MatchCursorError:
        in_window = False
    s.check(case, "previous kid validates inside 24h dual-verify window", in_window)
    try:
        cur.validate_cursor(keyring=kr_rot, session_salt=SALT_A, query=q, cursor=good,
                            retained_dict_versions=retained,
                            epoch_state=lambda d, w: state12_1, now=now + 25 * 3600)
        after = False
    except cur.MatchCursorError as e:
        after = e.code == cur.CODE_INVALID
    s.check(case, "retired kid rejected after window (INVALID restart)", after)
    kr_comp = cur.KeyRing(current=cur.KeyBundle(kid="kid-2026-12-2", secret=b"\xaa" * 32))
    try:
        cur.validate_cursor(keyring=kr_comp, session_salt=SALT_A, query=q, cursor=good,
                            retained_dict_versions=retained,
                            epoch_state=lambda d, w: state12_1, now=now)
        comp = False
    except cur.MatchCursorError as e:
        comp = e.code == cur.CODE_INVALID
    s.check(case, "compromise revocation: immediate INVALID restart", comp)
    try:
        cur.KeyRing(current=kr.current, previous=kr_rot.current)
        unbounded = False
    except ValueError:
        unbounded = True
    s.check(case, "unbounded previous-kid window unconstructible (KeyRing fix)",
            unbounded)
    s.check(case, "salt rotation invalidates prior cursors (SKILL_SET_CHANGED)",
            expect_code(q, SALT_B, cur.CODE_SKILL_SET_CHANGED))
    await c.close()


# ---------- E3/E4/E7/E8: differential leakage oracle (spec-API) ----------

async def build_oracle_corpus(s: Suite, ctx):
    c = await s.conn()
    src_ok = await rr.mk_source(c, "ora-ok")
    pool = [1, 3, 4, 5, 6, 7, 8]
    for i in range(120):
        skills = sorted({pool[i % 7], pool[(i * 3 + 1) % 7]})
        await mk_job_det(c, src_ok, f"b{i:03d}", skills,
                         sort_at=None if i % 9 == 0 else BASE_TS + timedelta(minutes=i),
                         city="delhi" if i % 3 else "mumbai",
                         salary=50000 + (i % 5) * 10000)
    for i in range(120):
        await rr.recompute_via_fn(s, jid(f"b{i:03d}"))
    await c.close()
    return src_ok


async def resolve_suspects(c, dv: int) -> None:
    """M22 4.2 epoch-manager resolution (0035): revocation events
    (approval revokes, occurrence deletes) atomically suspect-mark
    epochs; the differential oracle compares serving responses, so
    resolve suspects to superseded before re-querying — the same
    clearing stop2 performs. Suspect-state behaviour itself is
    proven by KS/C8, not by this oracle."""
    await c.execute(
        "UPDATE skill_weights_epoch SET status='superseded',"
        " superseded_at=COALESCE(superseded_at, now()),"
        " pre_suspect_status=NULL, suspect_at=NULL"
        " WHERE dict_version=$1 AND status='suspect'", dv)


async def add_restricted(s: Suite, ctx, prefix="r", start=0):
    c = await s.conn()
    tag = f"{prefix}{start}"
    src_r = await rr.mk_source(c, f"ora-{tag}restr", basis="restricted_retain_no_use")
    src_m = await rr.mk_source(c, f"ora-{tag}meta")
    await rr.approval(c, "publication_approval_record", "p1", f"ora-{tag}meta", "revoke")
    src_s = await rr.mk_source(c, f"ora-{tag}skill")
    await rr.approval(c, "skill_approval_record", "p1", f"ora-{tag}skill", "revoke")
    refs = []
    for i in range(30):
        ref = f"{prefix}{start + i:03d}"
        skills = [1, 3, 4, 5, 9] if i % 5 == 0 else [1, 9]
        src = (src_r, src_m, src_s)[i % 3]
        await mk_job_det(c, src, ref, skills,
                         sort_at=BASE_TS + timedelta(minutes=500 + i),
                         city="delhi", salary=200000)
        await rr.recompute_via_fn(s, jid(ref))
        refs.append(ref)
    await resolve_suspects(c, 12)
    await c.close()
    return refs


async def delete_refs(s: Suite, refs):
    c = await s.conn()
    ids = [jid(r) for r in refs]
    async with c.transaction():
        await c.execute(
            "UPDATE job SET status='closed',"
            " closure_evidence_kind='absent_from_full_listing',"
            " closure_evidence_at=now() WHERE id = ANY($1::uuid[])", ids)
        await c.execute("DELETE FROM job_occurrence WHERE job_id = ANY($1::uuid[])", ids)
        await c.execute("DELETE FROM job WHERE id = ANY($1::uuid[])", ids)
    await c.close()


async def walk(s: Suite, skills, dv, we, weights_store, keyring, filters=None,
               page_size=7):
    refs, bodies, cursor_str, statuses = [], [], None, []
    for _ in range(60):
        status, body, nxt = await serve(
            s, skills=skills, dv=dv, we=we, weights_store=weights_store,
            keyring=keyring, salt=SALT_A, filters=filters,
            cursor_str=cursor_str, page_size=page_size)
        statuses.append(status)
        bodies.append(body)
        if status != 200:
            break
        refs.extend(r["ref"] for r in json.loads(body)["results"])
        cursor_str = nxt
        if nxt is None:
            break
    return statuses, bodies, refs


async def run_queries(s: Suite, weights_store, keyring, epochs):
    snap: dict[str, tuple[int, bytes]] = {}
    count = 0
    singles = [[x] for x in (1, 3, 4, 5, 6, 7, 8, 9)]
    pairs = [[1, 3], [1, 9], [3, 5], [4, 6], [7, 8], [1, 4], [1, 5],
             [3, 7], [5, 8], [4, 8]]
    triples = [[1, 3, 4], [5, 6, 7], [1, 5, 9], [1, 4, 7], [3, 4, 8]]
    misc = [[1, 3, 4, 5], [1, 3, 4, 5, 6, 7, 8]]
    filt = [([1], {"city": "delhi"}), ([1, 3], {"city": "delhi"}),
            ([3, 5], {"city": "mumbai"}), ([1], {"min_salary": 70000}),
            ([1, 3, 4], {"min_salary": 90000}), ([5], {"city": "delhi"}),
            ([7, 8], {"min_salary": 60000}), ([1, 9], {"city": "mumbai"})]
    for we in epochs:
        for skills in singles + pairs + triples + misc:
            st, body, _ = await serve(s, skills=skills, dv=12, we=we,
                                      weights_store=weights_store, keyring=keyring,
                                      salt=SALT_A)
            snap[f"e{we}:q{skills}"] = (st, body)
            count += 1
        for skills, f in filt:
            st, body, _ = await serve(s, skills=skills, dv=12, we=we,
                                      weights_store=weights_store, keyring=keyring,
                                      salt=SALT_A, filters=f)
            snap[f"e{we}:q{skills}:{sorted(f.items())}"] = (st, body)
            count += 1
        for skills in ([1], [1, 3, 4], [9], [1, 5, 9]):
            statuses, bodies, refs = await walk(s, skills, 12, we, weights_store,
                                                keyring)
            snap[f"e{we}:walk{skills}"] = (statuses[-1], b"|".join(bodies))
            snap[f"e{we}:walkrefs{skills}"] = (200, json.dumps(refs).encode())
            count += len(bodies)
    return snap, count


async def case_oracle(s: Suite, ctx):
    case = "E3E4E7E8_oracle"
    c = await s.conn()
    kr = test_keyring()
    weights_store: dict = {}
    await build_oracle_corpus(s, ctx)
    w2, n2 = await publish_epoch(c, 12, 2, weights_store)
    s1, cnt1 = await run_queries(s, weights_store, kr, [2])
    s.check(case, f"phase1 B-only: {cnt1} query executions at epoch2", cnt1 >= 50,
            str(cnt1))
    refs_r = await add_restricted(s, ctx)
    w3, n3 = await publish_epoch(c, 12, 3, weights_store)
    s.check(case, "weights identical with restricted corpus present (df excludes R)",
            w3 == w2 and n3 == n2, f"n {n2}->{n3}")
    s2, cnt2 = await run_queries(s, weights_store, kr, [3, 2])
    same_e2 = all(s2[k] == s1[k] for k in s1)
    s.check(case, "E3/E7 epoch2: B+R responses byte-identical to B-only "
            "(restricted jobs added, no republish)", same_e2)
    # Error paths snapshot (E8) in B+R state.
    st_e, body_e, _ = await serve(s, skills=[1, 2, 3], dv=12, we=3,
                                  weights_store=weights_store, keyring=kr,
                                  salt=SALT_A, cursor_str="m1:bad:bad")
    err_r = (st_e, body_e)
    await delete_refs(s, refs_r)
    await resolve_suspects(c, 12)
    s3, _ = await run_queries(s, weights_store, kr, [3, 2])
    s.check(case, "E3/E4: B-only re-run byte-identical to B+R at epochs 3+2 "
            "(current + servable historical)", s3 == s2)
    st_e2, body_e2, _ = await serve(s, skills=[1, 2, 3], dv=12, we=3,
                                    weights_store=weights_store, keyring=kr,
                                    salt=SALT_A, cursor_str="m1:bad:bad")
    s.check(case, "E8: error body identical with/without restricted probes",
            (st_e2, body_e2) == err_r and b"9" not in body_e2.split(b"code")[0])
    # Phase 4: B2 corpus, epoch4 (epoch2 drops), then R again.
    src_ok = await c.fetchval("SELECT id FROM source WHERE tenant_key='ora-ok'")
    pool = [1, 3, 4, 5, 6, 7, 8]
    for i in range(120, 150):
        skills = sorted({pool[i % 7], pool[(i * 3 + 1) % 7]})
        await mk_job_det(c, src_ok, f"b{i:03d}", skills,
                         sort_at=BASE_TS + timedelta(minutes=i),
                         city="delhi" if i % 3 else "mumbai",
                         salary=50000 + (i % 5) * 10000)
        await rr.recompute_via_fn(s, jid(f"b{i:03d}"))
    await publish_epoch(c, 12, 4, weights_store)
    st_e2_state = await epoch_state_db(c, 12, 2)
    s.check(case, "epoch2 retired after epoch4 publish (2-epoch retention)",
            st_e2_state == "retired", st_e2_state)
    s4, cnt4 = await run_queries(s, weights_store, kr, [4, 3])
    refs_r2 = await add_restricted(s, ctx, prefix="r", start=100)
    s5, _ = await run_queries(s, weights_store, kr, [4, 3])
    s.check(case, "E3/E4/E7: epoch4+epoch3 B+R byte-identical to B+B2-only "
            f"({cnt4} executions)", s5 == s4)
    # Retired-epoch cursor error identical in both states.
    q_old = cur.MatchQuery(skill_ids=(1,), dict_version=12, weight_epoch=2,
                           formula_version=idf.FORMULA_VERSION, filters={})
    c_old = cur.mint_cursor(keyring=kr, session_salt=SALT_A, query=q_old,
                            position=cur.CursorPosition(score=100, sort_at=None,
                                                        job_id=jid("b000").int))
    st_o, body_o, _ = await serve(s, skills=[1], dv=12, we=2,
                                  weights_store=weights_store, keyring=kr,
                                  salt=SALT_A, cursor_str=c_old)
    s.check(case, "E2/E8: retired-epoch cursor -> EPOCH_RETIRED restart, no page",
            st_o == 400 and body_o == err_body(cur.CODE_EPOCH_RETIRED), str(st_o))
    # Skill 9 (restricted-only) never appears in any response.
    leak = any(b'"ref": "r' in body or b'"ref":"r' in body
               for _, body in s5.values())
    st9, body9, _ = await serve(s, skills=[9], dv=12, we=4,
                                weights_store=weights_store, keyring=kr, salt=SALT_A)
    s.check(case, "restricted-only skill 9: zero results, no restricted ref leaks",
            st9 == 200 and json.loads(body9)["results"] == [] and not leak)
    ctx["weights_store"] = weights_store
    ctx["keyring"] = kr
    await c.close()


# ---------- C4/C7: keyset walk + deep-page parity ----------

async def build_c7_corpus(s: Suite, ctx):
    c = await s.conn()
    src = ctx["src_ok"]
    async with c.transaction():
        await c.execute(
            "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
            "company_normalized,content_hash,description_hash,status,is_canonical,"
            "posted_at,first_seen_at,skill_ids,skill_dict_version,skill_provenance_state,"
            "skill_provenance_epoch,skill_input_fingerprint,skill_match_eligible)"
            " SELECT ('00000000-0000-5000-8000-'||lpad(to_hex(g),12,'0'))::uuid,"
            " $1,'c7-'||g,'T','C','c',$2,$3,'open',true,"
            " $4::timestamptz + (g % 977) * interval '1 minute', $4::timestamptz,"
            " ARRAY[1, 3 + (g % 6)],12,'current',1,$5,true"
            " FROM generate_series(0,4999) g",
            src, b"\x01" * 8, rr.H16, BASE_TS, b"\x07" * 16)
        await c.execute(
            "INSERT INTO job_occurrence(id,job_id,source_id,external_id,source_url,"
            "apply_urls,title_as_posted,last_seen_at,is_live,skill_ids_enc,"
            "skill_dict_version,skill_extraction_state,skill_description_hash)"
            " SELECT ('00000000-0000-5000-9000-'||lpad(to_hex(g),12,'0'))::uuid,"
            " ('00000000-0000-5000-8000-'||lpad(to_hex(g),12,'0'))::uuid,"
            " $1,'c7-'||g,'https://example.invalid/j',ARRAY['https://apply.example/x'],"
            " 'T',now(),true,skill_ids_enc_encode(ARRAY[1, 3 + (g % 6)]),12,'success',$2"
            " FROM generate_series(0,4999) g", src, rr.H16)
        # Occurrence INSERTs stale-marked the fixture jobs (R1 trigger);
        # restore the materialized state the fixture represents.
        await c.execute(
            "UPDATE job SET skill_provenance_state='current',"
            " skill_match_eligible=true,"
            " skill_provenance_epoch=skill_provenance_epoch+1"
            " WHERE origin_external_id LIKE 'c7-%'")
    n = await c.fetchval(
        "SELECT count(*) FROM match_eligible_job m JOIN job j ON j.id=m.id"
        " WHERE j.origin_external_id LIKE 'c7-%'")
    await c.close()
    return n


# Real job.sort_at is GENERATED (coalesce(posted_at, first_seen_at))
# NOT NULL, so the NULL region is unreachable through the column
# today; C4 exercises the frozen NULLS LAST predicate over a
# synthetic NULL projection (deterministic ~10% NULLs) and asserts
# the generated-column fact separately.
SCORED_CTE = """
WITH w(skill_id, w) AS (VALUES {values}),
cand AS (
  SELECT j.id,
    CASE WHEN (substring(jj.origin_external_id from 4)::int % 10) = 0
         THEN NULL ELSE j.sort_at END AS sort_at,
    (SELECT coalesce(sum(w.w),0) FROM unnest(j.skill_ids) u
      JOIN w ON w.skill_id = u) AS matched_w,
    j.job_skill_count
  FROM match_eligible_job j JOIN job jj ON jj.id = j.id
  WHERE j.skill_ids && $1::int[] AND jj.origin_external_id LIKE 'c7-%'
),
scored AS (
  SELECT id, sort_at,
    (10000 * matched_w * least(job_skill_count,5)) / ($2 * 5) AS final_score
  FROM cand WHERE matched_w > 0
)
"""


async def case_c4c7(s: Suite, ctx):
    case = "C4_keyset_null_walk"
    n = await build_c7_corpus(s, ctx)
    s.check(case, "5,000-job scale corpus serving", n == 5000, str(n))
    c = await s.conn()
    df_rows = await c.fetch(
        "SELECT u AS skill_id, count(*) AS df FROM match_eligible_job m"
        " JOIN job j ON j.id=m.id, unnest(m.skill_ids) u"
        " WHERE j.origin_external_id LIKE 'c7-%' GROUP BY u")
    n_corpus = 5000
    weights = {r["skill_id"]: idf.idf_weight(r["df"], n_corpus) for r in df_rows}
    user = [1, 3, 4, 5, 6, 7, 8]
    user_w = sum(idf.weight_of(weights, x, n_corpus) for x in user)
    values = ",".join(f"({sid},{idf.weight_of(weights, sid, n_corpus)})" for sid in user)
    cte = SCORED_CTE.format(values=values)
    ref = await c.fetch(
        cte + " SELECT id, final_score, sort_at FROM scored"
              " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
              " LIMIT 5000", user, user_w)
    ref_ids = [r["id"] for r in ref]
    s.check(case, "reference order has 5,000 candidates", len(ref_ids) == 5000,
            str(len(ref_ids)))
    # Walk with keyset predicate (uuid id), page 250.
    walked, cursor_row, pages = [], None, 0
    while True:
        pages += 1
        if cursor_row is None:
            rows = await c.fetch(
                cte + " SELECT id, final_score, sort_at FROM scored"
                      " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
                      " LIMIT 250", user, user_w)
        elif cursor_row["sort_at"] is not None:
            rows = await c.fetch(
                cte + " SELECT id, final_score, sort_at FROM scored"
                      " WHERE (final_score < $3 OR (final_score = $3 AND"
                      " (sort_at < $4 OR sort_at IS NULL"
                      " OR (sort_at = $4 AND id > $5))))"
                      " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
                      " LIMIT 250", user, user_w, cursor_row["final_score"],
                cursor_row["sort_at"], cursor_row["id"])
        else:
            rows = await c.fetch(
                cte + " SELECT id, final_score, sort_at FROM scored"
                      " WHERE (final_score < $3 OR (final_score = $3"
                      " AND sort_at IS NULL AND id > $4))"
                      " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
                      " LIMIT 250", user, user_w, cursor_row["final_score"],
                cursor_row["id"])
        if not rows:
            break
        walked.extend(r["id"] for r in rows)
        cursor_row = rows[-1]
        if len(rows) < 250:
            break
    s.check(case, "full keyset walk = reference order (no dups/skips)",
            walked == ref_ids, f"walked={len(walked)} pages={pages}")
    null_pos = [i for i, r in enumerate(ref) if r["sort_at"] is None]
    boundary_ok = True
    for i in null_pos:
        sc = ref[i]["final_score"]
        dated_same = [k for k, r in enumerate(ref)
                      if r["final_score"] == sc and r["sort_at"] is not None]
        if dated_same and max(dated_same) > i:
            boundary_ok = False
    s.check(case, "NULL block follows dated rows within every score group",
            boundary_ok and len(null_pos) >= 400, f"nulls={len(null_pos)}")
    gen = await c.fetchval(
        "SELECT is_generated || '/' || is_nullable FROM information_schema.columns"
        " WHERE table_name='job' AND column_name='sort_at'")
    s.check(case, "real job.sort_at is GENERATED NOT NULL (NULL region "
            "unreachable via column; predicate proven over synthetic NULLs)",
            gen == "ALWAYS/NO", str(gen))
    # Python reference equivalence on the same rows.
    py_keys = sorted(
        (keyset.MatchKey(score=r["final_score"], sort_at=r["sort_at"],
                         job_id=r["id"].int) for r in ref),
        key=keyset.sort_key)
    s.check(case, "Python keyset reference order = SQL order (uuid.int ordering)",
            [uuid.UUID(int=k.job_id) for k in py_keys] == ref_ids)
    # --- C7 deep-page parity ---
    case = "C7_deep_page_parity"

    async def explain(sql, *args):
        out = await c.fetchval(
            "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, *args)
        plan = json.loads(out)[0]["Plan"]
        return plan.get("Shared Hit Blocks", 0) + plan.get("Shared Read Blocks", 0)

    page1_sql = (cte + " SELECT id FROM scored"
                       " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
                       " LIMIT 20")
    deep_cursor = ref[3999]
    if deep_cursor["sort_at"] is not None:
        deep_sql = (cte + " SELECT id FROM scored"
                          " WHERE (final_score < $3 OR (final_score = $3 AND"
                          " (sort_at < $4 OR sort_at IS NULL"
                          " OR (sort_at = $4 AND id > $5))))"
                          " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
                          " LIMIT 20")
        deep_args = (user, user_w, deep_cursor["final_score"],
                     deep_cursor["sort_at"], deep_cursor["id"])
    else:
        deep_sql = (cte + " SELECT id FROM scored"
                          " WHERE (final_score < $3 OR (final_score = $3"
                          " AND sort_at IS NULL AND id > $4))"
                          " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
                          " LIMIT 20")
        deep_args = (user, user_w, deep_cursor["final_score"], deep_cursor["id"])
    b1 = await explain(page1_sql, user, user_w)
    b2 = await explain(deep_sql, *deep_args)
    s.check(case, f"deep-page buffers {b2} <= 1.5x first-page buffers {b1} (M21)",
            b2 <= 1.5 * b1, f"first={b1} deep={b2}")
    deep_rows = await c.fetch(deep_sql, *deep_args)
    s.check(case, "deep page = reference ranks 4000..4019",
            [r["id"] for r in deep_rows] == ref_ids[4000:4020])
    ctx["c7_weights"] = (weights, n_corpus, user_w, user)
    await c.close()


# ---------- C5: mid-walk stability ----------

async def case_c5(s: Suite, ctx):
    case = "C5_midwalk_stability"
    c = await s.conn()
    kr = ctx["keyring"]
    weights_store = ctx["weights_store"]
    src = await rr.mk_source(c, "c5")
    for i in range(60):
        skills = [1, 3] if i % 2 else [1, 3, 4]
        await mk_job_det(c, src, f"c5-{i:02d}", skills,
                         sort_at=BASE_TS + timedelta(minutes=i))
        await rr.recompute_via_fn(s, jid(f"c5-{i:02d}"))
    await publish_epoch(c, 12, 5, weights_store)
    filt = {"city": "delhi"}
    _, _, refs_before = await walk(s, [1, 3, 4], 12, 5, weights_store, kr,
                                   filters=filt, page_size=10)
    c5_refs = [r for r in refs_before if r.startswith("c5-")]
    # Page 1, then mutate: evict upcoming (rank 15), evict returned
    # (rank 3), insert top-rank job, publish epoch6 (weights shift).
    st, body, cursor1 = await serve(s, skills=[1, 3, 4], dv=12, we=5,
                                    weights_store=weights_store, keyring=kr,
                                    salt=SALT_A, filters=filt, page_size=10)
    page1_refs = [r["ref"] for r in json.loads(body)["results"]]
    upcoming = c5_refs[15]
    returned = c5_refs[3]
    await rr.close_job(c, jid(upcoming))
    await rr.close_job(c, jid(returned))
    await mk_job_det(c, src, "c5-new", [1, 3, 4, 5, 6, 7, 8],
                     sort_at=BASE_TS + timedelta(days=30))
    await rr.recompute_via_fn(s, jid("c5-new"))
    for i in range(20):
        await mk_job_det(c, src, f"c5-w{i:02d}", [3],
                         sort_at=BASE_TS + timedelta(minutes=200 + i))
        await rr.recompute_via_fn(s, jid(f"c5-w{i:02d}"))
    await publish_epoch(c, 12, 6, weights_store)
    state5 = await epoch_state_db(c, 12, 5)
    s.check(case, "epoch5 superseded_safe after epoch6 publish (walk may continue)",
            state5 == "superseded_safe", state5)
    rest_refs, cursor_str = [], cursor1
    while cursor_str is not None:
        st, body, cursor_str = await serve(
            s, skills=[1, 3, 4], dv=12, we=5, weights_store=weights_store,
            keyring=kr, salt=SALT_A, filters=filt, cursor_str=cursor_str,
            page_size=10)
        assert st == 200, (st, body)
        rest_refs.extend(r["ref"] for r in json.loads(body)["results"])
    walked = page1_refs + rest_refs
    expected = [r for r in refs_before if r != upcoming]
    # c5-w jobs rank by epoch5 weights; they were inserted after page1
    # but sort after cursor positions only if epoch5 order places them
    # there — expected = epoch5 order over post-mutation corpus minus
    # evicted, restricted to rows after page1 cursor. Recompute:
    _, _, refs_after = await walk(s, [1, 3, 4], 12, 5, weights_store, kr,
                                  filters=filt, page_size=10)
    expected = [r for r in refs_after if r not in page1_refs]
    expected = page1_refs + [r for r in expected if r != "c5-new"]
    s.check(case, "mid-walk: evicted upcoming absent, returned eviction harmless, "
            "no duplicates", upcoming not in walked
            and len(walked) == len(set(walked)), f"walked={len(walked)}")
    s.check(case, "walk completes on pinned epoch5 snapshot (order = epoch5 order)",
            walked == expected, f"walked[:12]={walked[:12]} expected[:12]={expected[:12]}")
    s.check(case, "new top-rank job inserted before cursor not revisited",
            "c5-new" not in walked)
    # Retire epoch5: publish epoch7 -> epoch5 dropped -> clean restart.
    await publish_epoch(c, 12, 7, weights_store)
    state5 = await epoch_state_db(c, 12, 5)
    st, body, _ = await serve(s, skills=[1, 3, 4], dv=12, we=5,
                              weights_store=weights_store, keyring=kr,
                              salt=SALT_A, filters=filt, cursor_str=cursor1,
                              page_size=10)
    s.check(case, "epoch retired mid-walk: clean restart, never mixes epochs",
            state5 == "retired" and st == 400
            and body == err_body(cur.CODE_EPOCH_RETIRED), f"state={state5} st={st}")
    await c.close()


# ---------- C8: admission interplay ----------

async def case_c8(s: Suite, ctx):
    case = "C8_admission_interplay"
    c = await s.conn()
    kr = ctx["keyring"]
    weights_store = ctx["weights_store"]
    st, body, cursor1 = await serve(s, skills=[1, 3, 4], dv=12, we=7,
                                    weights_store=weights_store, keyring=kr,
                                    salt=SALT_A, page_size=10)
    s.check(case, "baseline page1 served with cursor", st == 200 and cursor1 is not None)
    h1, h2, h3 = await s.conn(), await s.conn(), await s.conn()
    tx1, tx2, tx3 = h1.transaction(), h2.transaction(), h3.transaction()
    await tx1.start(); await tx2.start(); await tx3.start()
    s1_ = await admission.try_acquire_pg(h1)
    s2_ = await admission.try_acquire_pg(h2)
    s.check(case, "admission slots 0+1 acquired (global PG bound)",
            (s1_, s2_) == (0, 1), f"{s1_},{s2_}")
    epoch_before = await epoch_state_db(c, 12, 7)
    st, body, _ = await serve(s, skills=[1, 3, 4], dv=12, we=7,
                              weights_store=weights_store, keyring=kr,
                              salt=SALT_A, cursor_str=cursor1, page_size=10,
                              admission_conn=h3)
    s.check(case, "admission full -> 503 MATCH_ADMISSION_FULL (distinguishable)",
            st == 503 and body == BODY_503_ADMISSION, f"st={st}")
    epoch_after = await epoch_state_db(c, 12, 7)
    s.check(case, "rejected request does not invalidate epoch",
            epoch_before == epoch_after == "current")
    await tx1.commit()
    st, body, _ = await serve(s, skills=[1, 3, 4], dv=12, we=7,
                              weights_store=weights_store, keyring=kr,
                              salt=SALT_A, cursor_str=cursor1, page_size=10,
                              admission_conn=h3)
    s.check(case, "same cursor succeeds on retry after slot release",
            st == 200, f"st={st}")
    await tx2.commit(); await tx3.commit()
    await h1.close(); await h2.close(); await h3.close()
    # Suspect epoch: page-1 503 recomputing, cursor -> EPOCH_UNSAFE.
    await c.execute(
        "UPDATE skill_weights_epoch SET status='suspect',"
        " pre_suspect_status='current', suspect_at=now()"
        " WHERE dict_version=12 AND weights_epoch=7")
    st, body, _ = await serve(s, skills=[1, 3, 4], dv=12, we=7,
                              weights_store=weights_store, keyring=kr, salt=SALT_A)
    s.check(case, "suspect epoch page-1 -> 503 MATCH_EPOCH_RECOMPUTING (QF-13a)",
            st == 503 and body == BODY_503_RECOMPUTING)
    st, body, _ = await serve(s, skills=[1, 3, 4], dv=12, we=7,
                              weights_store=weights_store, keyring=kr,
                              salt=SALT_A, cursor_str=cursor1)
    s.check(case, "cursor pinned to suspect epoch -> EPOCH_UNSAFE restart",
            st == 400 and body == err_body(cur.CODE_EPOCH_UNSAFE), f"st={st}")
    await c.execute(
        "UPDATE skill_weights_epoch SET status='current', pre_suspect_status=NULL,"
        " suspect_at=NULL WHERE dict_version=12 AND weights_epoch=7")
    st, body, _ = await serve(s, skills=[1, 3, 4], dv=12, we=7,
                              weights_store=weights_store, keyring=kr,
                              salt=SALT_A, cursor_str=cursor1)
    s.check(case, "suspect resolved: same cursor serves again", st == 200, f"st={st}")
    await c.close()


# ---------- KS: kill-switch interaction at schema level ----------

async def case_ks(s: Suite, ctx):
    case = "KS_kill_switch"
    c = await s.conn()
    kr = ctx["keyring"]
    weights_store = ctx["weights_store"]
    st, body, cursor1 = await serve(s, skills=[1, 3, 4], dv=12, we=7,
                                    weights_store=weights_store, keyring=kr,
                                    salt=SALT_A, page_size=10)
    s.check(case, "pre-kill-switch page served", st == 200)
    # Kill switch: global publication revoke for the oracle source +
    # suspect-mark current epoch in the revocation transaction (M22).
    async with c.transaction():
        await rr.approval(c, "publication_approval_record", "p1", "ora-ok", "revoke")
        await c.execute(
            "UPDATE skill_weights_epoch SET status='suspect',"
            " pre_suspect_status='current', suspect_at=now()"
            " WHERE dict_version=12 AND weights_epoch=7")
    n = await c.fetchval(
        "SELECT count(*) FROM match_eligible_job m JOIN job j ON j.id=m.id"
        " WHERE j.origin_external_id LIKE 'b%'")
    s.check(case, "kill-switch: revoked source jobs excluded at commit (stale-mark)",
            n == 0, str(n))
    st, body, _ = await serve(s, skills=[1, 3, 4], dv=12, we=7,
                              weights_store=weights_store, keyring=kr, salt=SALT_A)
    s.check(case, "kill-switch: page-1 during suspect recomputation -> 503",
            st == 503 and body == BODY_503_RECOMPUTING)
    st, body, _ = await serve(s, skills=[1, 3, 4], dv=12, we=7,
                              weights_store=weights_store, keyring=kr,
                              salt=SALT_A, cursor_str=cursor1)
    s.check(case, "kill-switch: in-flight cursor -> EPOCH_UNSAFE restart",
            st == 400 and body == err_body(cur.CODE_EPOCH_UNSAFE), f"st={st}")
    # Recompute resolves: epoch7 unsafe (revocation-direction), epoch8 fresh.
    await c.execute(
        "UPDATE skill_weights_epoch SET status='unsafe', unsafe_at=now(),"
        " unsafe_reason='kill-switch revocation' WHERE dict_version=12 AND weights_epoch=7")
    await publish_epoch(c, 12, 8, weights_store)
    st, body, _ = await serve(s, skills=[1, 3, 4], dv=12, we=7,
                              weights_store=weights_store, keyring=kr,
                              salt=SALT_A, cursor_str=cursor1)
    s.check(case, "post-recompute: old-epoch cursor restarts, never served stale",
            st == 400 and body in (err_body(cur.CODE_EPOCH_UNSAFE),
                                   err_body(cur.CODE_EPOCH_RETIRED)), f"st={st}")
    st, body, _ = await serve(s, skills=[1, 3, 4], dv=12, we=8,
                              weights_store=weights_store, keyring=kr,
                              salt=SALT_A, page_size=50)
    refs = [r["ref"] for r in json.loads(body)["results"]] if st == 200 else []
    s.check(case, "post-kill-switch epoch serves without revoked-source jobs",
            st == 200 and not any(r.startswith("b0") or r.startswith("b1") for r in refs),
            f"st={st} refs={refs[:5]}")
    # Epoch-0 sentinel: zero-approval state -> 200 empty (unit-level).
    weights_store[(12, 0)] = ({}, 0)
    st, body, _ = await serve(s, skills=[1], dv=12, we=0,
                              weights_store=weights_store, keyring=kr, salt=SALT_A)
    s.check(case, "epoch-0 sentinel (N=0): 200 empty, no invented weights",
            st == 200 and json.loads(body)["results"] == [])
    await c.close()


# ---------- runner ----------

CASES = [("fold", case_fold), ("p4", case_p4), ("p11", case_p11),
         ("p9", case_p9), ("x1", case_x1), ("x3", case_x3), ("x4", case_x4),
         ("c123", case_c123), ("oracle", case_oracle), ("c4c7", case_c4c7),
         ("c5", case_c5), ("c8", case_c8), ("ks", case_ks)]


async def run_suites(engine: int) -> dict:
    ctx = await rr.setup(engine)
    suites = {}
    for name, fn in CASES:
        s = Suite(engine, name)
        await fn(s, ctx)
        suites[name] = s.summary()
        print(f"  [{engine}/{name}] {suites[name]['passed']} passed, "
              f"{suites[name]['failed']} failed")
    return suites


def run_engine(tree, engine: int) -> dict:
    rr.cluster(engine, "init")
    try:
        rr.psql(engine, "postgres", "-c", f"CREATE DATABASE {rr.DB}")
        rr.psql(engine, rr.DB, "-c",
                "CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
                "CREATE ROLE service_role NOLOGIN; "
                "CREATE ROLE search_reader NOLOGIN; "
                "CREATE ROLE search_limiter NOLOGIN")
        for rev in rr.CHAIN:
            rr.alembic(tree, engine, "upgrade", rev)
            got = rr.applied(engine)
            assert got == [rev], f"after upgrade {rev}: applied={got}"
        print(f"[{engine}] upgraded to 0044_c_skill_evidence")
        rr.psql(engine, rr.DB, "-c",
                "ALTER ROLE skill_worker LOGIN; ALTER ROLE search_reader LOGIN")
        version = rr.psql(engine, rr.DB, "-c", "SELECT version()")
        suites = asyncio.run(run_suites(engine))
        totals = {"passed": sum(v["passed"] for v in suites.values()),
                  "failed": sum(v["failed"] for v in suites.values())}
        return {"engine": engine, "pg_version": version,
                "schema": "migrated 0044_c_skill_evidence (integrated chain)",
                "harness_notes": [
                    "spec-API serving: frozen cursor/keyset/IDF code over "
                    "match_eligible_job + migrated epoch registry; weights "
                    "artefacts are harness df snapshots per published epoch",
                    "cursor job_id carries uuid.int (F-3B-7: production "
                    "uuid<->cursor encoding to pin at Gate 3c)",
                    "C7 scale corpus materialized by owner fixture write "
                    "(labelled; GIN maintained by index)",
                    "ALTER ROLE skill_worker/search_reader LOGIN on "
                    "disposable cluster only",
                ],
                "suites": suites, "totals": totals}
    finally:
        rr.cluster(engine, "stop")


def main() -> None:
    engines = [16, 17]
    if "--engine" in sys.argv:
        engines = [int(sys.argv[sys.argv.index("--engine") + 1])]
    rr.SCRATCH.mkdir(parents=True, exist_ok=True)
    tree = rr.ensure_tree()
    for engine in engines:
        res = run_engine(tree, engine)
        (HERE / f"results_pg{engine}.json").write_text(json.dumps(res, indent=2))
        t = res["totals"]
        print(f"PG{engine}: {t['passed']} passed, {t['failed']} failed")


if __name__ == "__main__":
    main()
