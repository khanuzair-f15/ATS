"""VA (occurrence delta-varint) measurement harness (disposable PG16/PG17).

Usage: load_and_measure_va.py <dsn_va> <dsn_old> <dsn_base> <label> <out.json>
Env:   VA_SCHEMA_SOURCE  label of the delta applied to dsn_va (real sibling
                         delta path, or DEBUG-LOCAL fallback) — recorded.
       VA_NJOBS          corpus size override for smoke runs (default 50000).

DB-va:   s11/design/s11_schema.sql + VA schema delta applied by run_va.sh.
DB-old:  s11_schema.sql only (pre-VA int[] occurrence evidence) — direct
         A/B for churn + runtime.
DB-base: s11/measure/base_schema.sql (pre-C5 stubs) — marginal s(p) basis,
         identical corpora.

Corpora reuse the S11 harness generator (gen_corpus, seed 20261209):
mu 6/2.5 (~5.911 skills/job) and mu 8.5/3.0 (~8.494). Occurrence writes
on DB-va go through the delta-varint codec; job writes are int[] on both.
The harness introspects the VA occurrence encoding column + decode
function so it runs against the sibling delta or the labelled
DEBUG-LOCAL delta (va_schema_delta_DEBUG_LOCAL.sql).

Measures: fixed normal (1 dict, 2-epoch headline) + two-dict
coexistence (S11 phases 0-3 mirrored minimally) on VA and OLD; marginal
s(p), p in {0,0.5,1}, both densities, packed VACUUM FULL basis, GIN +
stale index sizes; refresh-churn update amplification A/B (6,000 occ
rewrites + affected job-union rewrites: WAL bytes, heap/index growth);
runtime (Shape A overlap-scoring latency over match_eligible_job,
median/p95 of 30 interleaved runs VA vs OLD; SQL occ decode cost over
all occ rows; Python codec decode throughput; union recompute from
decoded occ arrays + equality vs stored unions); correctness (lossless
round-trip over all occ rows, registry trigger rejects invalid ID +
malformed bytea, purge shape, epoch servability spot-check); M18
displacement (S11 displacement(), all 4 regimes x p x densities x
fixed normal/coexistence, VA and OLD s(p)).
Hosted not measured. Timings labelled with host load (contention).
"""
import asyncio
import hashlib
import json
import os
import random
import statistics
import sys
import time
import uuid

import asyncpg

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "s11", "measure"))
from weights_artifact import weights_artifact  # noqa: E402  (S11 harness)

WT = "/home/hatch/workspace/jobindex-q22/worktrees/track-c-resume-matching-05"
BUILD_DIR = WT + "/data/skill_dictionary/build"
DICT_PATH = BUILD_DIR + "/dictionary_v1.json"
REGISTRY_PATH = BUILD_DIR + "/id_registry.json"
S11_SCHEMA = (WT + "/plans/track-c-resume-matching/c7-gate3-entry"
              "/s11/design/s11_schema.sql")
MANIFEST_SHA = "3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e"
MIB = 1024 * 1024
NJOBS = int(os.environ.get("VA_NJOBS", "50000"))
CHURN_N = 6000


def det_uuid(seed: str) -> uuid.UUID:
    return uuid.UUID(hashlib.md5(seed.encode()).hexdigest())


# ---------- codec: sibling Python twin when present, else local mirror --
sys.path.insert(0, WT + "/src")
try:
    from jobindex.skills.occurrence_codec import decode as _sib_decode
    from jobindex.skills.occurrence_codec import encode as _sib_encode

    def va_encode(sorted_ids):
        return _sib_encode(sorted_ids)

    def va_decode(enc):
        return None if enc is None else _sib_decode(bytes(enc))

    CODEC_SOURCE = "src/jobindex/skills/occurrence_codec.py (sibling twin)"
except Exception:
    CODEC_SOURCE = "harness-local mirror (sibling codec unavailable)"

    def va_encode(sorted_ids):
        out = bytearray()
        prev = 0
        for sid in sorted_ids:
            if sid <= prev:
                raise ValueError("ids must strictly increase")
            v = sid - prev
            prev = sid
            while True:
                b = v & 0x7F
                v >>= 7
                if v:
                    out.append(b | 0x80)
                else:
                    out.append(b)
                    break
        return bytes(out)

    def va_decode(enc):
        if enc is None:
            return None
        out, prev, i, n = [], 0, 0, len(enc)
        while i < n:
            val, shift, nbytes, b = 0, 0, 0, 0
            while True:
                if i >= n:
                    raise ValueError("truncated varint")
                b = enc[i]
                i += 1
                nbytes += 1
                val |= (b & 0x7F) << shift
                shift += 7
                if shift > 35:
                    raise ValueError("varint overflow")
                if not (b & 0x80):
                    break
            if nbytes > 1 and b == 0:
                raise ValueError("non-canonical (overlong) varint")
            if val < 1:
                raise ValueError("zero delta")
            prev += val
            if prev > 2147483647:
                raise ValueError("skill_id overflow")
            out.append(prev)
        return out


# ---------- schema introspection (sibling-delta tolerant) ----------------
async def introspect_va(conn):
    cols = await conn.fetch(
        """SELECT column_name, data_type FROM information_schema.columns
           WHERE table_schema='public' AND table_name='job_occurrence'""")
    colmap = {r["column_name"]: r["data_type"] for r in cols}
    enc_col = None
    for cand in ("skill_ids_enc", "skill_ids_encoded", "skill_ids_va"):
        if cand in colmap:
            enc_col = cand
            break
    if enc_col is None:
        bytea_cols = [c for c, t in colmap.items()
                      if t == "bytea" and c != "skill_description_hash"]
        enc_col = bytea_cols[0] if bytea_cols else None
    fns = [r["proname"] for r in await conn.fetch(
        "SELECT proname FROM pg_proc WHERE pronamespace='public'::regnamespace")]
    decode_fn = next((f for f in ("skill_ids_decode", "decode_skill_ids",
                                   "skill_ids_enc_decode", "va_skill_ids_decode")
                      if f in fns), None)
    return {"enc_col": enc_col, "occ_has_int_array": "skill_ids" in colmap,
            "decode_fn": decode_fn, "occ_columns": sorted(colmap)}


MEASURE_DECODE_SQL = """
CREATE OR REPLACE FUNCTION public.va_measure_decode(p_enc bytea)
RETURNS integer[] LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE out_ids integer[] := '{}'; n integer := octet_length(p_enc);
  i integer := 0; val bigint; shift integer; b integer; nbytes integer; prev bigint := 0;
BEGIN
  IF p_enc IS NULL THEN RETURN NULL; END IF;
  WHILE i < n LOOP
    val := 0; shift := 0; nbytes := 0;
    LOOP
      IF i >= n THEN RAISE EXCEPTION 'va_measure_decode: truncated varint'; END IF;
      b := get_byte(p_enc, i); i := i + 1; nbytes := nbytes + 1;
      val := val | ((b & 127)::bigint << shift); shift := shift + 7;
      IF shift > 35 THEN RAISE EXCEPTION 'va_measure_decode: varint overflow'; END IF;
      EXIT WHEN (b & 128) = 0;
    END LOOP;
    IF nbytes > 1 AND b = 0 THEN RAISE EXCEPTION 'va_measure_decode: overlong varint'; END IF;
    IF val < 1 THEN RAISE EXCEPTION 'va_measure_decode: zero delta'; END IF;
    prev := prev + val;
    IF prev > 2147483647 THEN RAISE EXCEPTION 'va_measure_decode: overflow'; END IF;
    out_ids := out_ids || prev::integer;
  END LOOP;
  RETURN out_ids;
END $$;
"""


# ---------- S11-mirrored helpers ------------------------------------------
async def rel_sizes(conn):
    rows = await conn.fetch(
        """SELECT c.relname, c.relkind, pg_relation_size(c.oid) AS heap,
                  pg_total_relation_size(c.oid) AS total,
                  pg_indexes_size(c.oid) AS idx
           FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'public' AND c.relkind IN ('r','i','S')
           ORDER BY c.relname""")
    return {r["relname"]: {"kind": r["relkind"].decode() if isinstance(r["relkind"], (bytes, bytearray)) else r["relkind"],
                           "heap": r["heap"], "total": r["total"], "idx": r["idx"]}
            for r in rows}


def skill_fixed(sizes):
    rels = {n: v for n, v in sizes.items() if n.startswith("skill_")}
    return rels, sum(v["total"] for v in rels.values() if v["kind"] == "r")


async def register_dict(conn, d, version, artifact_sha, registry_sha, pending, q1, q6):
    await conn.execute(
        """INSERT INTO skill_dictionary_version
           (dict_version, status, normalization_version, esco_version, onet_version,
            build_manifest_sha256, artifact_sha256, id_registry_sha256,
            artifact_format_version, skill_count, alias_count, mapping_count,
            pending_alias_count, gate_q1_count, gate_q6_count, licence_refs)
           VALUES ($1,'building',$2,$3,$4,$5,$6,$7,1,$8,$9,$10,$11,$12,$13,$14)""",
        version, d["normalization_version"], d["esco_version"], d["onet_version"],
        MANIFEST_SHA, artifact_sha, registry_sha,
        len(d["skills"]), len(d["aliases"]), len(d["mappings"]),
        pending, q1, q6, ["CC-BY-4.0", "CC-BY-SA-4.0", "JobIndex-original"])


async def add_epoch(conn, skill_ids, version, epoch, status):
    art = weights_artifact(skill_ids, version, epoch)
    fp = hashlib.sha256(f"ep{version}-{epoch}".encode()).digest()
    await conn.execute(
        """INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,
             input_fingerprint, permission_fingerprint, df_vector_hash,
             eligible_job_count, weights_artifact_sha256, weights_format_version,
             trigger_kind, superseded_at)
           VALUES ($1,$2,$3,$4,$4,$5,$6,$7,1,$8,
                   CASE WHEN $3='superseded' THEN now() END)""",
        version, epoch, status, fp, bytes.fromhex(art.df_vector_hash),
        30000 if epoch else 1, art.sha256(),
        "sentinel" if epoch == 0 else "freshness_refresh")


async def add_epochs_to(conn, skill_ids, version, upto):
    existing = await conn.fetchval(
        "SELECT coalesce(max(weights_epoch),-1) FROM skill_weights_epoch WHERE dict_version=$1", version)
    if existing < 0:
        await add_epoch(conn, skill_ids, version, 0, "superseded")
        existing = 0
    for ep in range(existing + 1, upto + 1):
        if ep > 1:
            await conn.execute(
                "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now() "
                "WHERE dict_version=$1 AND status='current'", version)
        await add_epoch(conn, skill_ids, version, ep, "current")


async def fixed_phases(conn, d, skill_ids, artifact_sha, registry_sha, raw):
    """S11 phases 0-3 minimally: schema-only, registry load, 2-epoch
    headline, two-dict coexistence (+117 simulated IDs)."""
    out = {}
    await conn.execute("ANALYZE")
    _, fixed0 = skill_fixed(await rel_sizes(conn))
    out["schema_only_bytes"] = fixed0
    counts, gates = d["counts"], d["gates"]
    await register_dict(conn, d, 1, artifact_sha, registry_sha,
                        counts["aliases_pending_review"], gates["Q1"], gates["Q6"])
    try:
        await conn.execute("UPDATE skill_dictionary_version SET status='active', activated_at=now() WHERE dict_version=1")
        out["v1_activation_guard"] = "NOT BLOCKED (defect)"
    except Exception as e:
        out["v1_activation_guard"] = f"blocked: {e}"
    await conn.copy_records_to_table(
        "skill_id_registry",
        records=[(s["skill_id"], s["introduced_in"], s["retired_in"], None) for s in d["skills"]],
        columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
    await add_epochs_to(conn, skill_ids, 1, 2)
    await conn.execute("ANALYZE")
    rels2, fixed_r2 = skill_fixed(await rel_sizes(conn))
    out["one_dict_retention2_HEADLINE_bytes"] = fixed_r2
    out["one_dict_retention2_components"] = {k: v["total"] for k, v in rels2.items() if v["kind"] == "r"}
    v2_sha = hashlib.sha256(raw + b"v2-simulated-reissue").hexdigest()
    await register_dict(conn, d, 2, v2_sha, registry_sha, 0, 0, 0)
    max_id = max(skill_ids)
    await conn.copy_records_to_table(
        "skill_id_registry",
        records=[(max_id + 1 + i, 2, None, None) for i in range(117)],
        columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
    await conn.execute("UPDATE skill_dictionary_version SET status='active', activated_at=now() WHERE dict_version=2")
    await add_epochs_to(conn, skill_ids, 2, 2)
    await conn.execute("ANALYZE")
    _, fixed_two_r2 = skill_fixed(await rel_sizes(conn))
    out["two_dict_retention2_HEADLINE_bytes"] = fixed_two_r2
    out["note"] = ("v2 simulated re-issue: review-complete counts simulated; "
                   "+117 registry IDs simulated; artefact bytes bundle-side")
    return out


# ---------- corpus (S11 gen_corpus, verbatim generator) -------------------
TITLES = ["Software Engineer", "Data Analyst", "Product Manager", "Backend Developer",
          "Frontend Developer", "DevOps Engineer", "QA Engineer", "Data Scientist",
          "Machine Learning Engineer", "Support Engineer", "Designer", "Recruiter"]
COMPANIES = [f"Company {i:03d} Technologies" for i in range(200)]


def gen_corpus(n_jobs, skill_ids, mu, sd, prefix, seed=20261209):
    rng = random.Random(seed)
    src = det_uuid(f"{prefix}-source-1")
    jobs, occs = [], []
    weights = [1.0 / (1 + (i % 800)) for i in range(len(skill_ids))]
    for j in range(n_jobs):
        jid = det_uuid(f"{prefix}-job-{j}")
        title = rng.choice(TITLES) + f" {j % 97}"
        comp = rng.choice(COMPANIES)
        jobs.append([jid, src, f"ext-{j}", title, comp, comp.lower(),
                     hashlib.sha256(f"c{j}".encode()).digest(),
                     hashlib.sha256(f"d{j}".encode()).digest(),
                     "open", j % 10 != 0])
        n_occ = 2 if rng.random() < 0.1 else 1
        union = set()
        for o in range(n_occ):
            k = max(0, min(20, int(rng.gauss(mu, sd))))
            skills = sorted(rng.choices(skill_ids, weights=weights, k=k * 2))[:k] if k else []
            skills = sorted(set(skills))
            union.update(skills)
            occs.append((det_uuid(f"{prefix}-occ-{j}-{o}"), jid, src, f"ext-{j}-{o}", skills))
        jobs[-1].append(sorted(union))
    erng = random.Random(99)
    eligible = [bool(j[9] and erng.random() < 0.6 and j[10]) for j in jobs]
    mean_union = sum(len(j[10]) for j in jobs) / len(jobs)
    return src, jobs, occs, eligible, mean_union


async def insert_base_slice(conn, src, jobs, occs, lo, hi):
    await conn.execute("INSERT INTO platform (key, display_name, family) VALUES ('testplat','Test','ats') ON CONFLICT DO NOTHING")
    await conn.execute("INSERT INTO source (id, platform_key, tenant_key) VALUES ($1,'testplat','tenant1') ON CONFLICT DO NOTHING", src)
    await conn.copy_records_to_table(
        "job", records=[tuple(j[:10]) for j in jobs[lo:hi]],
        columns=["id", "origin_source_id", "origin_external_id", "title", "company",
                 "company_normalized", "content_hash", "description_hash", "status", "is_canonical"])
    ids = {j[0] for j in jobs[lo:hi]}
    await conn.copy_records_to_table(
        "job_occurrence", records=[o[:4] for o in occs if o[1] in ids],
        columns=["id", "job_id", "source_id", "external_id"])


async def populate_jobs(conn, jobs, eligible, idxs):
    job_recs = [(jobs[i][0], jobs[i][10], 1, "current",
                 hashlib.sha256(jobs[i][0].bytes).digest()[:16], eligible[i]) for i in idxs]
    await conn.execute("CREATE TEMP TABLE _job_pop (id uuid, skill_ids int[], dv int, state text, fp bytea, elig boolean)")
    await conn.copy_records_to_table("_job_pop", records=job_recs,
                                     columns=["id", "skill_ids", "dv", "state", "fp", "elig"])
    await conn.execute(
        """UPDATE job j SET skill_ids=p.skill_ids, skill_dict_version=p.dv,
             skill_provenance_state=p.state, skill_input_fingerprint=p.fp,
             skill_match_eligible=p.elig, skill_provenance_epoch=1
           FROM _job_pop p WHERE j.id = p.id""")
    await conn.execute("DROP TABLE _job_pop")


async def populate_occs_old(conn, occs, idset):
    recs = [(oid, skills, 1, "success" if skills else "success_none_recognized",
             hashlib.sha256(oid.bytes).digest()[:16])
            for oid, jid, src, ext, skills in occs if jid in idset]
    await conn.execute("CREATE TEMP TABLE _occ_pop (id uuid, skill_ids int[], dv int, state text, h bytea)")
    await conn.copy_records_to_table("_occ_pop", records=recs,
                                     columns=["id", "skill_ids", "dv", "state", "h"])
    await conn.execute(
        """UPDATE job_occurrence o SET skill_ids=p.skill_ids, skill_dict_version=p.dv,
             skill_extraction_state=p.state, skill_description_hash=p.h
           FROM _occ_pop p WHERE o.id = p.id""")
    await conn.execute("DROP TABLE _occ_pop")


async def populate_occs_va(conn, occs, idset, enc_col, dual_int):
    if dual_int:
        recs = [(oid, va_encode(skills), skills, 1,
                 "success" if skills else "success_none_recognized",
                 hashlib.sha256(oid.bytes).digest()[:16])
                for oid, jid, src, ext, skills in occs if jid in idset]
        await conn.execute("CREATE TEMP TABLE _occ_pop (id uuid, enc bytea, skill_ids int[], dv int, state text, h bytea)")
        await conn.copy_records_to_table("_occ_pop", records=recs,
                                         columns=["id", "enc", "skill_ids", "dv", "state", "h"])
        await conn.execute(
            f"""UPDATE job_occurrence o SET {enc_col}=p.enc, skill_ids=p.skill_ids,
                 skill_dict_version=p.dv, skill_extraction_state=p.state,
                 skill_description_hash=p.h FROM _occ_pop p WHERE o.id = p.id""")
    else:
        recs = [(oid, va_encode(skills), 1,
                 "success" if skills else "success_none_recognized",
                 hashlib.sha256(oid.bytes).digest()[:16])
                for oid, jid, src, ext, skills in occs if jid in idset]
        await conn.execute("CREATE TEMP TABLE _occ_pop (id uuid, enc bytea, dv int, state text, h bytea)")
        await conn.copy_records_to_table("_occ_pop", records=recs,
                                         columns=["id", "enc", "dv", "state", "h"])
        await conn.execute(
            f"""UPDATE job_occurrence o SET {enc_col}=p.enc, skill_dict_version=p.dv,
                 skill_extraction_state=p.state, skill_description_hash=p.h
               FROM _occ_pop p WHERE o.id = p.id""")
    await conn.execute("DROP TABLE _occ_pop")


async def packed(conn):
    await conn.execute("VACUUM FULL job")
    await conn.execute("VACUUM FULL job_occurrence")
    await conn.execute("ANALYZE job")
    await conn.execute("ANALYZE job_occurrence")
    s = await rel_sizes(conn)
    return s, s["job"]["total"] + s["job_occurrence"]["total"]


def displacement(f_skill_bytes, s_per_job):
    """Verbatim from S11 harness (M18 corpus-shrink, S1 section-4 inputs)."""
    B400, B340 = 400 * MIB, 340 * MIB
    m_asgen, m_reindex, avg = 3400.0, 2725.7, 3650.3
    f_job, f_job_re = 31.30 * MIB, 9.84 * MIB

    def d_marginal(B, m, fj):
        return (B - fj) / m - (B - fj - f_skill_bytes) / (m + s_per_job)

    def d1(B):
        return B / avg - (B - f_skill_bytes) / (avg + s_per_job)

    return {"D1_avg400": round(d1(B400)), "marginal_400": round(d_marginal(B400, m_asgen, f_job)),
            "marginal_340": round(d_marginal(B340, m_asgen, f_job)),
            "reindex_340": round(d_marginal(B340, m_reindex, f_job_re))}


CEILINGS = {"D1_avg400": 7900, "marginal_400": 8400, "marginal_340": 7300, "reindex_340": 11200}


async def corpus_run(va, old, base, skill_ids, mu, sd, prefix, label, va_shape):
    src, jobs, occs, eligible, mean_union = gen_corpus(NJOBS, skill_ids, mu, sd, prefix)
    out = {"label": label, "n_jobs": NJOBS, "n_occs": len(occs),
           "mean_union_skills_per_job": round(mean_union, 3),
           "occ_per_job": round(len(occs) / NJOBS, 3), "stages": {}}
    half = NJOBS // 2
    marks = sorted({min(10000, NJOBS), NJOBS})
    lo = 0
    for hi in marks:
        for c in (va, old, base):
            await insert_base_slice(c, src, jobs, occs, lo, hi)
        lo = hi
        sv, tv = await packed(va)
        so, to = await packed(old)
        sb, tb = await packed(base)
        out["stages"][f"s0_at_{hi}"] = {
            "va_total": tv, "old_total": to, "base_total": tb,
            "va_s_per_job": round((tv - tb) / hi, 2),
            "old_s_per_job": round((to - tb) / hi, 2),
            "va_minus_old_per_job": round((tv - to) / hi, 2),
            "va_gin_bytes": sv["job_skill_ids_gin"]["total"],
            "va_stale_idx_bytes": sv["job_skill_stale"]["total"],
            "old_gin_bytes": so["job_skill_ids_gin"]["total"],
            "old_stale_idx_bytes": so["job_skill_stale"]["total"]}
    async def populate_all(idxs):
        idset = {jobs[i][0] for i in idxs}
        await populate_occs_va(va, occs, idset, va_shape["enc_col"], va_shape["occ_has_int_array"])
        await populate_occs_old(old, occs, idset)
        await populate_jobs(va, jobs, eligible, idxs)
        await populate_jobs(old, jobs, eligible, idxs)
    async def stage(name, p_label):
        sv, tv = await packed(va)
        so, to = await packed(old)
        sb, tb = await packed(base)
        out["stages"][name] = {
            "va_total": tv, "old_total": to, "base_total": tb,
            "va_s_per_job": round((tv - tb) / NJOBS, 2),
            "old_s_per_job": round((to - tb) / NJOBS, 2),
            "va_minus_old_per_job": round((tv - to) / NJOBS, 2),
            "va_job_delta_per_job": round((sv["job"]["total"] - sb["job"]["total"]) / NJOBS, 2),
            "va_occ_delta_per_job": round((sv["job_occurrence"]["total"] - sb["job_occurrence"]["total"]) / NJOBS, 2),
            "old_job_delta_per_job": round((so["job"]["total"] - sb["job"]["total"]) / NJOBS, 2),
            "old_occ_delta_per_job": round((so["job_occurrence"]["total"] - sb["job_occurrence"]["total"]) / NJOBS, 2),
            "va_gin_bytes": sv["job_skill_ids_gin"]["total"],
            "va_stale_idx_bytes": sv["job_skill_stale"]["total"],
            "old_gin_bytes": so["job_skill_ids_gin"]["total"],
            "old_stale_idx_bytes": so["job_skill_stale"]["total"],
            "va_eligible_jobs": await va.fetchval("SELECT count(*) FROM job WHERE skill_match_eligible"),
            "old_eligible_jobs": await old.fetchval("SELECT count(*) FROM job WHERE skill_match_eligible")}
    await populate_all(range(half))
    await stage("s05_at_full", "p0.5")
    await populate_all(range(half, NJOBS))
    await stage("s1_at_full", "p1")
    s0 = out["stages"][f"s0_at_{NJOBS}"]
    out["s_of_p_va"] = {"p0": s0["va_s_per_job"], "p0.5": out["stages"]["s05_at_full"]["va_s_per_job"],
                        "p1": out["stages"]["s1_at_full"]["va_s_per_job"]}
    out["s_of_p_old"] = {"p0": s0["old_s_per_job"], "p0.5": out["stages"]["s05_at_full"]["old_s_per_job"],
                         "p1": out["stages"]["s1_at_full"]["old_s_per_job"]}
    out["va_saving_b_per_job"] = {p: round(out["s_of_p_old"][p] - out["s_of_p_va"][p], 2)
                                  for p in out["s_of_p_va"]}
    out["s05_linear_check_va"] = round(out["s_of_p_va"]["p0"] + (out["s_of_p_va"]["p1"] - out["s_of_p_va"]["p0"]) * 0.5, 2)
    out["sql_mean_union_va"] = float(await va.fetchval(
        "SELECT avg(job_skill_count) FROM job WHERE skill_provenance_state='current'"))
    return out, jobs, occs, eligible


# ---------- runtime + correctness -----------------------------------------
MATCH_SQL = """
SELECT id, (SELECT count(*) FROM unnest(skill_ids) x WHERE x = ANY($1::int[])) AS overlap
FROM match_eligible_job
WHERE skill_ids && $1::int[]
ORDER BY overlap DESC, id
LIMIT 50
"""


async def matching_latency(va, old, skill_ids):
    resume = skill_ids[:: max(1, len(skill_ids) // 12)][:12]
    out = {"resume_skill_ids": resume, "runs_each": 30,
           "query": "Shape A overlap scoring over match_eligible_job (&& GIN prefilter, overlap count, top-50)"}
    times = {"va": [], "old": []}
    results = {}
    for _ in range(3):  # warm-up, discarded
        await va.fetch(MATCH_SQL, resume)
        await old.fetch(MATCH_SQL, resume)
    for _ in range(30):
        for name, conn in (("va", va), ("old", old)):
            t0 = time.perf_counter()
            rows = await conn.fetch(MATCH_SQL, resume)
            times[name].append((time.perf_counter() - t0) * 1000)
            results[name] = [(str(r["id"]), r["overlap"]) for r in rows]
    for name in ("va", "old"):
        ts = sorted(times[name])
        out[name] = {"median_ms": round(statistics.median(ts), 3),
                     "p95_ms": round(ts[int(0.95 * len(ts)) - 1], 3),
                     "min_ms": round(ts[0], 3), "max_ms": round(ts[-1], 3)}
    out["results_identical"] = results["va"] == results["old"]
    out["top50_rows"] = len(results["va"])
    out["median_delta_ms_va_minus_old"] = round(out["va"]["median_ms"] - out["old"]["median_ms"], 3)
    plan = await va.fetch("EXPLAIN " + MATCH_SQL, resume)
    out["va_plan_uses_gin"] = any("job_skill_ids_gin" in r[0] for r in plan)
    out["note"] = "interleaved VA/OLD runs; job path untouched by VA, identical results expected; times contention-labelled"
    return out


async def decode_costs(va, old, va_shape):
    enc, fn = va_shape["enc_col"], va_shape["decode_fn"]
    out = {"decode_fn": fn, "enc_col": enc}
    sql_va = f"SELECT count(*) AS n, sum(cardinality({fn}({enc}))) AS elems FROM job_occurrence WHERE {enc} IS NOT NULL"
    sql_old = "SELECT count(*) AS n, sum(cardinality(skill_ids)) AS elems FROM job_occurrence WHERE skill_ids IS NOT NULL"
    for name, conn, sql in (("va_sql_decode", va, sql_va), ("old_sql_array_scan", old, sql_old)):
        ts, row = [], None
        for _ in range(5):
            t0 = time.perf_counter()
            row = await conn.fetchrow(sql)
            ts.append((time.perf_counter() - t0) * 1000)
        out[name] = {"median_ms": round(statistics.median(ts), 2),
                     "rows": row["n"], "elements": row["elems"],
                     "rows_per_sec": round(row["n"] / (statistics.median(ts) / 1000))}
    encs = [bytes(r[0]) for r in await va.fetch(
        f"SELECT {enc} FROM job_occurrence WHERE {enc} IS NOT NULL")]
    total_bytes = sum(len(e) for e in encs)
    ts = []
    for _ in range(3):
        t0 = time.perf_counter()
        n_elems = sum(len(va_decode(e)) for e in encs)
        ts.append(time.perf_counter() - t0)
    med = statistics.median(ts)
    out["python_codec_decode"] = {"rows": len(encs), "elements": n_elems,
                                  "enc_bytes_total": total_bytes,
                                  "avg_enc_bytes_per_occ": round(total_bytes / max(1, len(encs)), 2),
                                  "median_s": round(med, 4),
                                  "rows_per_sec": round(len(encs) / med),
                                  "mib_per_sec": round(total_bytes / MIB / med, 2)}
    out["old_avg_array_bytes_per_occ"] = float(await old.fetchval(
        "SELECT coalesce(avg(pg_column_size(skill_ids)),0) FROM job_occurrence WHERE skill_ids IS NOT NULL"))
    out["va_avg_enc_column_bytes_per_occ"] = float(await va.fetchval(
        f"SELECT coalesce(avg(pg_column_size({enc})),0) FROM job_occurrence WHERE {enc} IS NOT NULL"))
    return out


async def recompute_check(va, old, va_shape):
    enc, fn = va_shape["enc_col"], va_shape["decode_fn"]
    out = {}
    has_view = await va.fetchval(
        "SELECT count(*) FROM pg_views WHERE schemaname='public' AND viewname='job_occurrence_decoded_skill_ids'")
    va_src = ("job_occurrence_decoded_skill_ids o, unnest(o.skill_ids) s" if has_view
              else f"job_occurrence o, unnest({fn}(o.{enc})) s")
    out["va_recompute_source"] = "sibling view job_occurrence_decoded_skill_ids" if has_view else f"{fn}({enc}) direct"
    sql_va = f"""
      WITH rebuilt AS (
        SELECT o.job_id, array_agg(DISTINCT s ORDER BY s) AS u
        FROM {va_src}
        WHERE o.skill_extraction_state IN ('success','success_none_recognized')
        GROUP BY o.job_id)
      SELECT count(*) AS jobs_checked,
             count(*) FILTER (WHERE j.skill_ids IS DISTINCT FROM coalesce(r.u, '{{}}'::int[])) AS mismatches
      FROM job j LEFT JOIN rebuilt r ON r.job_id = j.id
      WHERE j.skill_provenance_state = 'current'"""
    sql_old = """
      WITH rebuilt AS (
        SELECT o.job_id, array_agg(DISTINCT s ORDER BY s) AS u
        FROM job_occurrence o, unnest(o.skill_ids) s
        WHERE o.skill_extraction_state IN ('success','success_none_recognized')
        GROUP BY o.job_id)
      SELECT count(*) AS jobs_checked,
             count(*) FILTER (WHERE j.skill_ids IS DISTINCT FROM coalesce(r.u, '{}'::int[])) AS mismatches
      FROM job j LEFT JOIN rebuilt r ON r.job_id = j.id
      WHERE j.skill_provenance_state = 'current'"""
    for name, conn, sql in (("va", va, sql_va), ("old", old, sql_old)):
        t0 = time.perf_counter()
        row = await conn.fetchrow(sql)
        out[name] = {"ms": round((time.perf_counter() - t0) * 1000, 1),
                     "jobs_checked": row["jobs_checked"], "mismatches": row["mismatches"]}
    out["note"] = "rebuild job unions from decoded occ arrays (SQL path), equality vs stored unions"
    return out


async def roundtrip_check(va, occs, va_shape):
    enc, fn = va_shape["enc_col"], va_shape["decode_fn"]
    orig = {str(oid): skills for oid, jid, src, ext, skills in occs}
    rows = await va.fetch(f"SELECT id, {enc} AS enc, {fn}({enc}) AS dec FROM job_occurrence WHERE {enc} IS NOT NULL")
    py_bad = sql_bad = 0
    examples = []
    for r in rows:
        want = orig.get(str(r["id"]))
        if want is None:
            continue
        if va_decode(bytes(r["enc"])) != want:
            py_bad += 1
            if len(examples) < 3:
                examples.append({"id": str(r["id"]), "want": want[:5]})
        if list(r["dec"] or []) != want:
            sql_bad += 1
    # canonical re-encode identity: encode(decode(enc)) == enc for all rows
    reenc_bad = sum(1 for r in rows if va_encode(list(r["dec"] or [])) != bytes(r["enc"]))
    sql_reenc_bad = None
    enc_fn = None
    for _f in ("skill_ids_enc_encode", "skill_ids_encode"):
        if await va.fetchval("SELECT count(*) FROM pg_proc WHERE pronamespace='public'::regnamespace AND proname=$1", _f):
            enc_fn = _f
            break
    if enc_fn:
        sql_reenc_bad = await va.fetchval(
            f"SELECT count(*) FROM job_occurrence WHERE {enc} IS NOT NULL AND {enc_fn}({fn}({enc})) <> {enc}")
    return {"rows_checked": len(rows), "sql_encode_decode_identity_mismatches": sql_reenc_bad,
            "python_decode_mismatches": py_bad,
            "sql_decode_mismatches": sql_bad, "reencode_identity_mismatches": reenc_bad,
            "lossless": py_bad == 0 and sql_bad == 0 and reenc_bad == 0,
            "examples": examples}


async def expect_reject(conn, label, sql, *args):
    try:
        async with conn.transaction():
            await conn.execute(sql, *args)
            raise RuntimeError("__no_reject__")
    except RuntimeError as e:
        if str(e) == "__no_reject__":
            return {"probe": label, "rejected": False, "detail": "statement SUCCEEDED (defect)"}
        return {"probe": label, "rejected": True, "detail": str(e)}
    except Exception as e:
        return {"probe": label, "rejected": True,
                "detail": f"{getattr(e, 'sqlstate', '')} {e}".strip()[:300]}


async def trigger_probes(va, old, occs, va_shape):
    enc = va_shape["enc_col"]
    dual = va_shape["occ_has_int_array"]
    probes = []
    some = next(o for o in occs if o[4])
    oid = some[0]
    upd = (f"UPDATE job_occurrence SET {enc}=$2 WHERE id=$1")
    probes.append(await expect_reject(va, "va_invalid_skill_id_999999", upd, oid, va_encode([999999])))
    probes.append(await expect_reject(va, "va_malformed_truncated_varint", upd, oid, b"\x80"))
    probes.append(await expect_reject(va, "va_malformed_overlong_varint", upd, oid, b"\x81\x00"))
    probes.append(await expect_reject(va, "va_malformed_zero_delta", upd, oid, b"\x05\x00"))
    probes.append(await expect_reject(va, "va_malformed_trailing_truncation", upd, oid, va_encode([7]) + b"\x80"))
    if dual:
        probes.append(await expect_reject(va, "va_dual_int_array_invalid_id",
                                          "UPDATE job_occurrence SET skill_ids=$2 WHERE id=$1", oid, [999999]))
    # job-side registry trigger unchanged under VA
    jid = some[1]
    probes.append(await expect_reject(va, "va_job_invalid_skill_id",
                                      "UPDATE job SET skill_ids=$2 WHERE id=$1", jid, [999999]))
    probes.append(await expect_reject(old, "old_job_invalid_skill_id",
                                      "UPDATE job SET skill_ids=$2 WHERE id=$1", jid, [999999]))
    probes.append(await expect_reject(old, "old_occ_invalid_skill_id",
                                      "UPDATE job_occurrence SET skill_ids=$2 WHERE id=$1", oid, [999999]))
    # valid re-encode of same ids must be ACCEPTED (rolled back after check)
    try:
        async with va.transaction():
            await va.execute(upd, oid, va_encode(some[4]))
            raise RuntimeError("__rollback_ok__")
    except RuntimeError as e:
        probes.append({"probe": "va_valid_rewrite_accepted", "rejected": False,
                       "detail": "accepted then rolled back" if str(e) == "__rollback_ok__" else str(e)})
    except Exception as e:
        probes.append({"probe": "va_valid_rewrite_accepted", "rejected": True,
                       "detail": f"valid rewrite REJECTED (defect): {e}"[:300]})
    # purge shape (VA): blocked-without-purge rejected; purge flow accepted
    probes.append(await expect_reject(
        va, "va_purge_shape_blocked_without_purge",
        "UPDATE job_occurrence SET skill_extraction_state='permission_blocked', skill_purge_required=false WHERE id=$1", oid))
    try:
        async with va.transaction():
            await va.execute("UPDATE job_occurrence SET skill_extraction_state='permission_blocked', skill_purge_required=true WHERE id=$1", oid)
            await va.execute(f"UPDATE job_occurrence SET {enc}=NULL, skill_description_hash=NULL, skill_purge_required=false WHERE id=$1", oid)
            row = await va.fetchrow(f"SELECT {enc} AS enc, skill_description_hash AS h FROM job_occurrence WHERE id=$1", oid)
            ok = row["enc"] is None and row["h"] is None
            raise RuntimeError("__rollback_ok__" if ok else "__purge_bad__")
    except RuntimeError as e:
        probes.append({"probe": "va_purge_flow", "rejected": False,
                       "detail": "purge accepted, enc+hash NULL, rolled back" if str(e) == "__rollback_ok__" else "purge end-state wrong (defect)"})
    except Exception as e:
        probes.append({"probe": "va_purge_flow", "rejected": True, "detail": f"purge flow failed: {e}"[:300]})
    return probes


async def epoch_spot_check(va, old, skill_ids):
    out = {}
    for name, conn in (("va", va), ("old", old)):
        states = {}
        states["v1_epoch2_current"] = await conn.fetchval("SELECT skill_epoch_cursor_state(1,2)")
        states["v1_epoch1_superseded_recent"] = await conn.fetchval("SELECT skill_epoch_cursor_state(1,1)")
        states["v1_epoch999_unknown"] = await conn.fetchval("SELECT skill_epoch_cursor_state(1,999)")
        # publish epoch 3 on v1 via the real flip path (building -> SHA
        # -> supersede -> current) so the A2 retention trigger fires and
        # drops epoch 1 (predecessor = 2); a direct INSERT as 'current'
        # would not fire it.
        art = weights_artifact(skill_ids, 1, 3)
        fp = hashlib.sha256(b"ep1-3").digest()
        async with conn.transaction():
            await conn.execute(
                """INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,
                     input_fingerprint, permission_fingerprint, df_vector_hash,
                     eligible_job_count, trigger_kind)
                   VALUES (1,3,'building',$1,$1,$2,30000,'freshness_refresh')""",
                fp, bytes.fromhex(art.df_vector_hash))
            await conn.execute(
                "UPDATE skill_weights_epoch SET weights_artifact_sha256=$1, weights_format_version=1 "
                "WHERE dict_version=1 AND weights_epoch=3", art.sha256())
            await conn.execute("UPDATE skill_weights_epoch SET status='superseded', superseded_at=now() WHERE dict_version=1 AND status='current'")
            await conn.execute("UPDATE skill_weights_epoch SET status='current' WHERE dict_version=1 AND weights_epoch=3")
        states["after_publish3_epoch3"] = await conn.fetchval("SELECT skill_epoch_cursor_state(1,3)")
        states["after_publish3_epoch2"] = await conn.fetchval("SELECT skill_epoch_cursor_state(1,2)")
        states["after_publish3_epoch1_dropped"] = await conn.fetchval("SELECT skill_epoch_cursor_state(1,1)")
        out[name] = states
    out["va_equals_old"] = out["va"] == out["old"]
    out["note"] = "probe epoch 3 published after fixed measurement; servability semantics must be unchanged by VA"
    return out


async def churn_wave(va, old, jobs, occs, skill_ids, va_shape):
    """Refresh churn: rewrite CHURN_N occ encodings (add one skill each)
    + recompute affected job unions. Identical logical wave both DBs."""
    enc, dual = va_shape["enc_col"], va_shape["occ_has_int_array"]
    occ_by_job = {}
    for oid, jid, src, ext, skills in occs:
        occ_by_job.setdefault(jid, []).append((oid, list(skills)))
    targets = [o for o in occs if o[4]][:CHURN_N]
    new_occ = {}
    for i, (oid, jid, src, ext, skills) in enumerate(targets):
        add = skill_ids[(i * 37) % len(skill_ids)]
        if add in skills:
            add = skill_ids[(i * 37 + 1) % len(skill_ids)]
        new_occ[oid] = sorted(set(skills) | {add})
    affected_jobs = sorted({jid for oid, jid, s, e, sk in targets}, key=str)
    new_union = {}
    for jid in affected_jobs:
        u = set()
        for oid, skills in occ_by_job[jid]:
            u.update(new_occ.get(oid, skills))
        new_union[jid] = sorted(u)
    out = {"occ_rewrites": len(targets), "job_union_rewrites": len(affected_jobs),
           "wave": "add one deterministic skill per target occ; unions recomputed in Python (identical logical wave VA vs OLD)"}
    for name, conn in (("va", va), ("old", old)):
        before = await rel_sizes(conn)
        lsn0 = await conn.fetchval("SELECT pg_current_wal_lsn()")
        t0 = time.perf_counter()
        async with conn.transaction():
            if name == "va":
                if dual:
                    recs = [(oid, va_encode(new_occ[oid]), new_occ[oid]) for oid in new_occ]
                    await conn.execute("CREATE TEMP TABLE _ch (id uuid, enc bytea, skill_ids int[]) ON COMMIT DROP")
                    await conn.copy_records_to_table("_ch", records=recs, columns=["id", "enc", "skill_ids"])
                    await conn.execute(f"UPDATE job_occurrence o SET {enc}=c.enc, skill_ids=c.skill_ids FROM _ch c WHERE o.id=c.id")
                else:
                    recs = [(oid, va_encode(new_occ[oid])) for oid in new_occ]
                    await conn.execute("CREATE TEMP TABLE _ch (id uuid, enc bytea) ON COMMIT DROP")
                    await conn.copy_records_to_table("_ch", records=recs, columns=["id", "enc"])
                    await conn.execute(f"UPDATE job_occurrence o SET {enc}=c.enc FROM _ch c WHERE o.id=c.id")
            else:
                recs = [(oid, new_occ[oid]) for oid in new_occ]
                await conn.execute("CREATE TEMP TABLE _ch (id uuid, skill_ids int[]) ON COMMIT DROP")
                await conn.copy_records_to_table("_ch", records=recs, columns=["id", "skill_ids"])
                await conn.execute("UPDATE job_occurrence o SET skill_ids=c.skill_ids FROM _ch c WHERE o.id=c.id")
            await conn.execute("CREATE TEMP TABLE _chj (id uuid, skill_ids int[]) ON COMMIT DROP")
            await conn.copy_records_to_table("_chj", records=[(j, new_union[j]) for j in affected_jobs],
                                             columns=["id", "skill_ids"])
            await conn.execute("""UPDATE job j SET skill_ids=c.skill_ids,
                                    skill_provenance_epoch=skill_provenance_epoch+1
                                  FROM _chj c WHERE j.id=c.id""")
        ms = (time.perf_counter() - t0) * 1000
        lsn1 = await conn.fetchval("SELECT pg_current_wal_lsn()")
        wal = float(await conn.fetchval("SELECT pg_wal_lsn_diff($1,$2)", lsn1, lsn0))
        after = await rel_sizes(conn)
        await conn.execute("VACUUM job"); await conn.execute("VACUUM job_occurrence")
        await conn.execute("ANALYZE job"); await conn.execute("ANALYZE job_occurrence")
        vac = await rel_sizes(conn)
        gin0 = before["job_skill_ids_gin"]["total"]
        t0 = time.perf_counter()
        await conn.execute("REINDEX INDEX CONCURRENTLY job_skill_ids_gin")
        reindex_ms = (time.perf_counter() - t0) * 1000
        sr = await rel_sizes(conn)
        out[name] = {
            "wal_bytes": int(wal), "wave_ms": round(ms, 1),
            "job_total_before": before["job"]["total"], "job_total_after": after["job"]["total"],
            "job_growth_bytes": after["job"]["total"] - before["job"]["total"],
            "occ_total_before": before["job_occurrence"]["total"],
            "occ_total_after": after["job_occurrence"]["total"],
            "occ_growth_bytes": after["job_occurrence"]["total"] - before["job_occurrence"]["total"],
            "job_total_after_vacuum": vac["job"]["total"],
            "occ_total_after_vacuum": vac["job_occurrence"]["total"],
            "gin_before": gin0, "gin_after_wave": after["job_skill_ids_gin"]["total"],
            "gin_after_reindex": sr["job_skill_ids_gin"]["total"],
            "reindex_ms": round(reindex_ms, 1),
            "reindex_workspace_approx_bytes": sr["job_skill_ids_gin"]["total"]}
    out["wal_delta_va_minus_old"] = out["va"]["wal_bytes"] - out["old"]["wal_bytes"]
    out["occ_growth_delta_va_minus_old"] = out["va"]["occ_growth_bytes"] - out["old"]["occ_growth_bytes"]
    out["note"] = "WAL = pg_wal_lsn_diff across the wave transaction (background WAL noise possible, labelled); growth pre-VACUUM"
    return out


async def main():
    dsn_va, dsn_old, dsn_base, label, out_path = sys.argv[1:6]
    raw = open(DICT_PATH, "rb").read()
    reg_raw = open(REGISTRY_PATH, "rb").read()
    d = json.loads(raw)
    skill_ids = [s["skill_id"] for s in d["skills"]]
    artifact_sha = hashlib.sha256(raw).hexdigest()
    registry_sha = hashlib.sha256(reg_raw).hexdigest()
    res = {"label": label, "host_load_start": os.getloadavg(), "n_jobs": NJOBS,
           "va_schema_source": os.environ.get("VA_SCHEMA_SOURCE", "unspecified"),
           "python_codec_source": CODEC_SOURCE,
           "s11_schema_sha256": hashlib.sha256(open(S11_SCHEMA, "rb").read()).hexdigest(),
           "artifact_sha256": artifact_sha, "id_registry_sha256": registry_sha,
           "hosted_measured": False,
           "contention_note": "disposable loopback clusters; sibling workstreams may share host — timings contention-labelled, storage figures packed-basis"}
    va = await asyncpg.connect(dsn_va)
    old = await asyncpg.connect(dsn_old)
    base = await asyncpg.connect(dsn_base)
    res["pg_version"] = await va.fetchval("SELECT version()")

    shape = await introspect_va(va)
    res["va_schema_shape"] = shape
    if not shape["enc_col"]:
        raise SystemExit("no VA encoding column found on job_occurrence — delta not applied?")
    if not shape["decode_fn"]:
        await va.execute(MEASURE_DECODE_SQL)
        shape["decode_fn"] = "va_measure_decode"
        shape["decode_fn_source"] = "harness-supplied (delta provided none); used for SQL decode/recompute timing only"
    else:
        shape["decode_fn_source"] = "VA schema delta"

    # Fixed: phases 0-3 on VA and OLD
    res["fixed_va"] = await fixed_phases(va, d, skill_ids, artifact_sha, registry_sha, raw)
    res["fixed_old"] = await fixed_phases(old, d, skill_ids, artifact_sha, registry_sha, raw)
    res["fixed_delta_va_minus_old"] = {
        "one_dict_ret2": res["fixed_va"]["one_dict_retention2_HEADLINE_bytes"] - res["fixed_old"]["one_dict_retention2_HEADLINE_bytes"],
        "two_dict_ret2": res["fixed_va"]["two_dict_retention2_HEADLINE_bytes"] - res["fixed_old"]["two_dict_retention2_HEADLINE_bytes"]}
    res["fixed_verdict"] = {
        "va_one_dict_ret2_mib": round(res["fixed_va"]["one_dict_retention2_HEADLINE_bytes"] / MIB, 4),
        "va_two_dict_ret2_mib": round(res["fixed_va"]["two_dict_retention2_HEADLINE_bytes"] / MIB, 4),
        "ceiling_mib": 8.0,
        "pass": res["fixed_va"]["one_dict_retention2_HEADLINE_bytes"] <= 8 * MIB}

    # Corpora: both densities
    corpora = {}
    for key, mu, sd, prefix, dlabel in [
            ("density_5911", 6, 2.5, "c7", "mu6_sd2.5"),
            ("density_8494_w1", 8.5, 3.0, "c7w1", "mu8.5_sd3.0_W1")]:
        out, jobs, occs, eligible = await corpus_run(va, old, base, skill_ids, mu, sd, prefix, dlabel, shape)
        # runtime + correctness on the pristine p=1 state
        out["roundtrip"] = await roundtrip_check(va, occs, shape)
        out["matching_latency"] = await matching_latency(va, old, skill_ids)
        out["decode_costs"] = await decode_costs(va, old, shape)
        out["recompute"] = await recompute_check(va, old, shape)
        out["churn"] = await churn_wave(va, old, jobs, occs, skill_ids, shape)
        out["recompute_after_churn"] = await recompute_check(va, old, shape)
        out["trigger_probes"] = await trigger_probes(va, old, occs, shape)
        corpora[key] = out
        res[key] = out
        for c in (va, old, base):
            await c.execute("TRUNCATE job_occurrence, job")

    res["epoch_spot_check"] = await epoch_spot_check(va, old, skill_ids)

    res["marginal_verdict"] = {
        k: {"va_s_of_p": corpora[k]["s_of_p_va"], "old_s_of_p": corpora[k]["s_of_p_old"],
            "va_saving_b_per_job": corpora[k]["va_saving_b_per_job"],
            "va_s1_pass_200": corpora[k]["s_of_p_va"]["p1"] <= 200,
            "old_s1_pass_200": corpora[k]["s_of_p_old"]["p1"] <= 200}
        for k in corpora}
    res["marginal_verdict"]["ceiling_b_per_job"] = 200

    # Displacement: 4 regimes x p x densities x fixed normal/coexistence
    disp = {}
    for fname, fbytes in [("one_dict_ret2_HEADLINE", res["fixed_va"]["one_dict_retention2_HEADLINE_bytes"]),
                          ("two_dict_ret2_HEADLINE", res["fixed_va"]["two_dict_retention2_HEADLINE_bytes"])]:
        disp[fname] = {}
        for dname, corpus in corpora.items():
            disp[fname][dname] = {}
            for enc_name, s_of_p in (("va", corpus["s_of_p_va"]), ("old", corpus["s_of_p_old"])):
                disp[fname][dname][enc_name] = {}
                for pname, s in s_of_p.items():
                    dd = displacement(fbytes, s)
                    disp[fname][dname][enc_name][pname] = {
                        **dd, "s_b_per_job": s,
                        "pass": {k: dd[k] <= CEILINGS[k] for k in CEILINGS},
                        "all_pass": all(dd[k] <= CEILINGS[k] for k in CEILINGS)}
    res["displacement"] = disp
    res["host_load_end"] = os.getloadavg()
    await va.close(); await old.close(); await base.close()
    json.dump(res, open(out_path, "w"), indent=1, default=str)
    print(json.dumps({
        "schema_source": res["va_schema_source"], "shape": shape,
        "fixed_verdict": res["fixed_verdict"], "fixed_delta": res["fixed_delta_va_minus_old"],
        "marginal": res["marginal_verdict"],
        "w1_matching": corpora["density_8494_w1"]["matching_latency"],
        "w1_decode": corpora["density_8494_w1"]["decode_costs"],
        "w1_recompute": corpora["density_8494_w1"]["recompute"],
        "w1_churn": corpora["density_8494_w1"]["churn"],
        "w1_roundtrip": corpora["density_8494_w1"]["roundtrip"],
        "w1_probes": corpora["density_8494_w1"]["trigger_probes"],
        "epoch": res["epoch_spot_check"],
        "disp_headline_w1_va_p1": disp["one_dict_ret2_HEADLINE"]["density_8494_w1"]["va"]["p1"]},
        indent=1, default=str))


if __name__ == "__main__":
    asyncio.run(main())
