"""S11 artefact-residency storage measurement (disposable PG16/PG17).

Usage: load_and_measure_s11.py <dsn_full> <dsn_base> <label> <out.json>
DB-full: workstream A s11/design/s11_schema.sql applied (811a4d9).
DB-base: base_schema.sql applied (pre-C5 stubs, identical corpora).

Headline design point (Uzair Decision 2): weights retention EXACTLY
2 epochs (current + 1 superseded; sentinel epoch 0 retained). 5-epoch
figures are sensitivity only.

Measures: schema-only + fixed (one-dict @2 headline / @5 sensitivity,
incl. slim skill_id_registry), two-dictionary coexistence (simulated
re-issue registry rows + 117 simulated new IDs), activation-guard
evidence, approval unit cost + recorded_seq fold fix, registry per-row
cost + full-allocation projection, marginal s(0)/s(0.5)/s(1) at corpus
density ~6.03 AND W1 density 8.52 (direct p=0.5, packed VACUUM FULL
basis), index sizes, GIN churn + REINDEX CONCURRENTLY workspace,
epoch-publish PG-side cost (pointer flip), M18 displacement (S1
section-4 inputs) at p=0/0.5/1 both densities, and priced
marginal-reduction variants (disposable-only schema deviations,
labelled) for the W1-density decision package.
Hosted not measured. Timings labelled with host load.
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from weights_artifact import weights_artifact

BUILD_DIR = ("/home/hatch/workspace/jobindex-q22/worktrees/track-c-resume-matching-05"
             "/data/skill_dictionary/build")
DICT_PATH = BUILD_DIR + "/dictionary_v1.json"
REGISTRY_PATH = BUILD_DIR + "/id_registry.json"
MANIFEST_SHA = "3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e"
MIB = 1024 * 1024


def det_uuid(seed: str) -> uuid.UUID:
    return uuid.UUID(hashlib.md5(seed.encode()).hexdigest())


async def rel_sizes(conn):
    rows = await conn.fetch(
        """SELECT c.relname, c.relkind,
                  pg_relation_size(c.oid) AS heap,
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


async def populate(conn, jobs, occs, eligible, idxs):
    idset = {jobs[i][0] for i in idxs}
    occ_recs = [(oid, skills, 1, "success" if skills else "success_none_recognized",
                 hashlib.sha256(oid.bytes).digest()[:16])
                for oid, jid, src, ext, skills in occs if jid in idset]
    await conn.execute("CREATE TEMP TABLE _occ_pop (id uuid, skill_ids int[], dv int, state text, h bytea)")
    await conn.copy_records_to_table("_occ_pop", records=occ_recs,
                                     columns=["id", "skill_ids", "dv", "state", "h"])
    await conn.execute(
        """UPDATE job_occurrence o SET skill_ids=p.skill_ids, skill_dict_version=p.dv,
             skill_extraction_state=p.state, skill_description_hash=p.h
           FROM _occ_pop p WHERE o.id = p.id""")
    await conn.execute("DROP TABLE _occ_pop")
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


async def packed_totals(full, base):
    for c in (full, base):
        await c.execute("VACUUM FULL job"); await c.execute("VACUUM FULL job_occurrence")
        await c.execute("ANALYZE job"); await c.execute("ANALYZE job_occurrence")
    sf, sb = await rel_sizes(full), await rel_sizes(base)
    return sf, sb, sf["job"]["total"] + sf["job_occurrence"]["total"], sb["job"]["total"] + sb["job_occurrence"]["total"]


def displacement(f_skill_bytes, s_per_job):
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


def delta_varint(sorted_ids):
    out = bytearray()
    prev = 0
    for sid in sorted_ids:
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


async def corpus_run(full, base, skill_ids, mu, sd, prefix, label):
    src, jobs, occs, eligible, mean_union = gen_corpus(50000, skill_ids, mu, sd, prefix)
    out = {"label": label, "mean_union_skills_per_job": round(mean_union, 3),
           "occ_per_job": round(len(occs) / 50000, 3), "stages": {}}
    for lo, hi, name in [(0, 10000, "s0_at_10000"), (10000, 50000, "s0_at_50000")]:
        await insert_base_slice(full, src, jobs, occs, lo, hi)
        await insert_base_slice(base, src, jobs, occs, lo, hi)
        sf, sb, tf, tb = await packed_totals(full, base)
        out["stages"][name] = {"full": tf, "base": tb, "delta_per_job": round((tf - tb) / hi, 2),
                               "job_delta_per_job": round((sf["job"]["total"] - sb["job"]["total"]) / hi, 2),
                               "occ_delta_per_job": round((sf["job_occurrence"]["total"] - sb["job_occurrence"]["total"]) / hi, 2),
                               "gin_bytes": sf["job_skill_ids_gin"]["total"],
                               "stale_idx_bytes": sf["job_skill_stale"]["total"]}
    s0_slope = ((out["stages"]["s0_at_50000"]["full"] - out["stages"]["s0_at_10000"]["full"])
                - (out["stages"]["s0_at_50000"]["base"] - out["stages"]["s0_at_10000"]["base"])) / 40000
    out["s0_slope_per_job"] = round(s0_slope, 2)
    await populate(full, jobs, occs, eligible, range(25000))
    sf, sb, tf, tb = await packed_totals(full, base)
    out["stages"]["s05_at_50000"] = {"full": tf, "base": tb, "delta_per_job": round((tf - tb) / 50000, 2),
                                     "gin_bytes": sf["job_skill_ids_gin"]["total"],
                                     "stale_idx_bytes": sf["job_skill_stale"]["total"],
                                     "eligible_jobs": await full.fetchval("SELECT count(*) FROM job WHERE skill_match_eligible")}
    await populate(full, jobs, occs, eligible, range(25000, 50000))
    sf_raw = await rel_sizes(full)
    out["s1_raw_pre_vacuum_full"] = sf_raw["job"]["total"] + sf_raw["job_occurrence"]["total"]
    sf, sb, tf, tb = await packed_totals(full, base)
    out["stages"]["s1_at_50000"] = {"full": tf, "base": tb, "delta_per_job": round((tf - tb) / 50000, 2),
                                    "gin_bytes": sf["job_skill_ids_gin"]["total"],
                                    "stale_idx_bytes": sf["job_skill_stale"]["total"],
                                    "job_total": sf["job"]["total"], "occ_total": sf["job_occurrence"]["total"],
                                    "base_job_total": sb["job"]["total"], "base_occ_total": sb["job_occurrence"]["total"],
                                    "job_delta_per_job": round((sf["job"]["total"] - sb["job"]["total"]) / 50000, 2),
                                    "occ_delta_per_job": round((sf["job_occurrence"]["total"] - sb["job_occurrence"]["total"]) / 50000, 2),
                                    "eligible_jobs": await full.fetchval("SELECT count(*) FROM job WHERE skill_match_eligible"),
                                    "sql_mean_union": float(await full.fetchval("SELECT avg(job_skill_count) FROM job WHERE skill_provenance_state='current'"))}
    out["s_of_p"] = {"p0": out["stages"]["s0_at_50000"]["delta_per_job"],
                     "p0.5": out["stages"]["s05_at_50000"]["delta_per_job"],
                     "p1": out["stages"]["s1_at_50000"]["delta_per_job"]}
    out["s05_linear_check"] = round(out["s_of_p"]["p0"] + (out["s_of_p"]["p1"] - out["s_of_p"]["p0"]) * 0.5, 2)
    gin_before = sf["job_skill_ids_gin"]["total"]
    t0 = time.perf_counter()
    await full.execute(
        """UPDATE job SET skill_ids = skill_ids || ARRAY[1], skill_provenance_epoch = skill_provenance_epoch + 1
           WHERE id IN (SELECT id FROM job WHERE skill_match_eligible LIMIT 6000)""")
    churn_ms = (time.perf_counter() - t0) * 1000
    await full.execute("ANALYZE job")
    sc = await rel_sizes(full)
    t0 = time.perf_counter()
    await full.execute("REINDEX INDEX CONCURRENTLY job_skill_ids_gin")
    reindex_ms = (time.perf_counter() - t0) * 1000
    sr = await rel_sizes(full)
    out["churn"] = {"gin_before": gin_before, "gin_after_churn_update": sc["job_skill_ids_gin"]["total"],
                    "gin_after_reindex": sr["job_skill_ids_gin"]["total"],
                    "job_total_churned": sc["job"]["total"],
                    "reindex_workspace_approx_bytes": sr["job_skill_ids_gin"]["total"],
                    "churn_update_ms": round(churn_ms, 1), "reindex_ms": round(reindex_ms, 1),
                    "note": "workspace approx = new index size (concurrent build holds old+new); times contention-labelled, no timing verdict"}
    return out, jobs, occs


async def marginal_variants(full, base, w1):
    """Priced marginal-reduction variants on the W1 p=1 state.
    Disposable-only: shape CHECKs dropped where a variant requires it;
    every variant labelled. Baseline = W1 s1 stage totals."""
    base_tot = w1["stages"]["s1_at_50000"]["base"]
    # re-pack post-churn state so variant deltas are not polluted by
    # churn dead tuples; re-packed baseline includes the churn wave's
    # appended skill (6000 eligible unions +1 element where absent)
    await full.execute("VACUUM FULL job"); await full.execute("VACUUM FULL job_occurrence")
    await full.execute("ANALYZE job"); await full.execute("ANALYZE job_occurrence")
    sf0 = await rel_sizes(full)
    repacked = round((sf0["job"]["total"] + sf0["job_occurrence"]["total"] - base_tot) / 50000, 2)
    out = {"baseline_s1_b_per_job": w1["s_of_p"]["p1"],
           "baseline_repacked_post_churn_b_per_job": repacked,
           "note": "variants measured sequentially on disposable DB vs re-packed post-churn baseline; CHECK drops are measurement-only deviations, not design proposals"}
    # decomposition (measured column sizes)
    decomp = {}
    for tbl, col in [("job_occurrence", "skill_ids"), ("job", "skill_ids"),
                     ("job_occurrence", "skill_description_hash"), ("job", "skill_input_fingerprint")]:
        decomp[f"{tbl}.{col}_avg_bytes"] = float(await full.fetchval(
            f"SELECT coalesce(avg(pg_column_size({col})),0) FROM {tbl} WHERE {col} IS NOT NULL"))
    decomp["gin_bytes"] = w1["stages"]["s1_at_50000"]["gin_bytes"]
    decomp["stale_idx_bytes_at_p1"] = w1["stages"]["s1_at_50000"]["stale_idx_bytes"]
    decomp["stale_idx_bytes_at_p0"] = w1["stages"]["s0_at_50000"]["stale_idx_bytes"]
    out["decomposition"] = decomp

    async def current_bpj():
        sf = await rel_sizes(full)
        tot = sf["job"]["total"] + sf["job_occurrence"]["total"]
        extra = sf.get("job_skill_side", {}).get("total", 0)
        return round((tot + extra - base_tot) / 50000, 2), sf

    # VC: side table (skill_id, job_id) for eligible jobs vs job array+GIN
    await full.execute("CREATE TABLE job_skill_side (skill_id integer NOT NULL, job_id uuid NOT NULL, PRIMARY KEY (skill_id, job_id))")
    await full.execute("INSERT INTO job_skill_side SELECT DISTINCT u.sid, j.id FROM job j, unnest(j.skill_ids) AS u(sid) WHERE j.skill_match_eligible")
    await full.execute("ANALYZE job_skill_side")
    sf = await rel_sizes(full)
    side = sf["job_skill_side"]["total"]
    job_arr_bytes = decomp["job.skill_ids_avg_bytes"] * 50000
    out["VC_side_table"] = {"side_table_bytes": side,
                            "side_b_per_job": round(side / 50000, 2),
                            "job_array_plus_gin_b_per_job": round((job_arr_bytes + decomp["gin_bytes"]) / 50000, 2),
                            "note": "side table replaces job.skill_ids+GIN only if job array dropped; net = side - (array+gin)"}
    await full.execute("DROP TABLE job_skill_side")

    # VA: occurrence delta-varint bytea replaces occurrence int[]
    await full.execute("ALTER TABLE job_occurrence ADD COLUMN skill_ids_enc bytea")
    rows = await full.fetch("SELECT id, skill_ids FROM job_occurrence WHERE skill_ids IS NOT NULL")
    await full.execute("CREATE TEMP TABLE _enc (id uuid, enc bytea)")
    await full.copy_records_to_table("_enc", records=[(r["id"], delta_varint(sorted(r["skill_ids"]))) for r in rows],
                                     columns=["id", "enc"])
    await full.execute("UPDATE job_occurrence o SET skill_ids_enc=e.enc FROM _enc e WHERE o.id=e.id")
    await full.execute("DROP TABLE _enc")
    await full.execute("ALTER TABLE job_occurrence DROP CONSTRAINT ck_job_occurrence_skill_success_shape")
    await full.execute("ALTER TABLE job_occurrence DROP CONSTRAINT ck_job_occurrence_skill_purge_shape")
    await full.execute("UPDATE job_occurrence SET skill_ids=NULL WHERE skill_ids IS NOT NULL")
    await full.execute("VACUUM FULL job_occurrence"); await full.execute("ANALYZE job_occurrence")
    bpj, _ = await current_bpj()
    out["VA_occ_delta_varint"] = {"s1_b_per_job_after": bpj,
                                  "saving_b_per_job": round(repacked - bpj, 2),
                                  "note": "occ int[] -> delta-varint bytea (job int[]+GIN retained); extraction/recompute must decode; array-validation trigger needs bytea-aware replacement"}
    # VD: hash truncation 16B -> 8B (occ hash + job fingerprint), on top of VA
    await full.execute("ALTER TABLE job_occurrence DROP CONSTRAINT ck_job_occurrence_skill_hash")
    await full.execute("ALTER TABLE job DROP CONSTRAINT ck_job_skill_fingerprint")
    await full.execute("ALTER TABLE job DROP CONSTRAINT ck_job_skill_current_shape")
    await full.execute("UPDATE job_occurrence SET skill_description_hash=substring(skill_description_hash,1,8) WHERE skill_description_hash IS NOT NULL")
    await full.execute("UPDATE job SET skill_input_fingerprint=substring(skill_input_fingerprint,1,8) WHERE skill_input_fingerprint IS NOT NULL")
    await full.execute("VACUUM FULL job_occurrence"); await full.execute("VACUUM FULL job")
    await full.execute("ANALYZE job_occurrence"); await full.execute("ANALYZE job")
    bpj2, _ = await current_bpj()
    out["VD_hash_truncate_8B"] = {"s1_b_per_job_after": bpj2,
                                  "incremental_saving_b_per_job": round(bpj - bpj2, 2),
                                  "note": "128-bit -> 64-bit hashes; collision bound changes (birthday ~2^32 rows); change-detection/fingerprint semantics need owner decision"}
    # VB: drop occurrence arrays entirely (enc too), on top of VA+VD
    await full.execute("UPDATE job_occurrence SET skill_ids_enc=NULL WHERE skill_ids_enc IS NOT NULL")
    await full.execute("VACUUM FULL job_occurrence"); await full.execute("ANALYZE job_occurrence")
    bpj3, _ = await current_bpj()
    out["VB_occ_array_dropped"] = {"s1_b_per_job_after": bpj3,
                                   "incremental_saving_vs_VD_b_per_job": round(bpj2 - bpj3, 2),
                                   "cumulative_saving_vs_repacked_b_per_job": round(repacked - bpj3, 2),
                                   "note": "occurrence evidence arrays not retained after job-union materialization; loses per-occurrence recompute/audit + M23 purge granularity"}
    return out


async def main():
    dsn_full, dsn_base, label, out_path = sys.argv[1:5]
    raw = open(DICT_PATH, "rb").read()
    reg_raw = open(REGISTRY_PATH, "rb").read()
    d = json.loads(raw)
    skill_ids = [s["skill_id"] for s in d["skills"]]
    artifact_sha = hashlib.sha256(raw).hexdigest()
    registry_sha = hashlib.sha256(reg_raw).hexdigest()
    schema_path = ("/home/hatch/workspace/jobindex-q22/worktrees/track-c-resume-matching-05"
                   "/plans/track-c-resume-matching/c7-gate3-entry/s11/design/s11_schema.sql")
    res = {"label": label, "phases": {}, "host_load_start": os.getloadavg(),
           "artifact_sha256": artifact_sha, "id_registry_sha256": registry_sha,
           "schema_source": "s11/design/s11_schema.sql (workstream A, working tree atop 811a4d9)",
           "schema_sha256": hashlib.sha256(open(schema_path, "rb").read()).hexdigest()}
    full = await asyncpg.connect(dsn_full)
    base = await asyncpg.connect(dsn_base)
    res["pg_version"] = await full.fetchval("SELECT version()")

    # Phase 0: schema-only
    await full.execute("ANALYZE")
    s0 = await rel_sizes(full)
    _, fixed0 = skill_fixed(s0)
    res["phases"]["schema_only"] = {"skill_fixed_bytes": fixed0,
                                    "relations": {k: v for k, v in s0.items() if k.startswith("skill_")}}

    # Phase 1: register v1 (true counts) + slim registry load; guard blocks activation
    counts, gates = d["counts"], d["gates"]
    await register_dict(full, d, 1, artifact_sha, registry_sha,
                        counts["aliases_pending_review"], gates["Q1"], gates["Q6"])
    guard = {}
    try:
        await full.execute("UPDATE skill_dictionary_version SET status='active', activated_at=now() WHERE dict_version=1")
        guard["v1_activation"] = "NOT BLOCKED (defect)"
    except Exception as e:
        guard["v1_activation"] = f"blocked: {e}"
    res["activation_guard"] = guard
    await full.execute("ANALYZE")
    _, fixed_pre_reg = skill_fixed(await rel_sizes(full))
    await full.copy_records_to_table(
        "skill_id_registry",
        records=[(s["skill_id"], s["introduced_in"], s["retired_in"], None) for s in d["skills"]],
        columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
    await full.execute("ANALYZE skill_id_registry")
    s1 = await rel_sizes(full)
    rels1, fixed1 = skill_fixed(s1)
    res["phases"]["dict_v1_registered_registry_loaded"] = {"skill_fixed_bytes": fixed1, "relations": rels1}
    reg_bytes = rels1["skill_id_registry"]["total"]
    res["registry"] = {"rows_v1": len(skill_ids), "bytes": reg_bytes,
                       "mib": round(reg_bytes / MIB, 4),
                       "bytes_per_row": round((fixed1 - fixed_pre_reg) / len(skill_ids), 1),
                       "full_allocation_11952_projection_mib": round(
                           reg_bytes * 11952 / len(skill_ids) / MIB, 3),
                       "projection_note": "linear projection from measured v1 registry total (labelled)"}

    # Phase 2: retention 2 (HEADLINE) then 5 (sensitivity)
    await add_epochs_to(full, skill_ids, 1, 2)
    await full.execute("ANALYZE")
    s2 = await rel_sizes(full); rels2, fixed_r2 = skill_fixed(s2)
    res["phases"]["one_dict_retention2_HEADLINE"] = {"skill_fixed_bytes": fixed_r2, "relations": rels2}
    await add_epochs_to(full, skill_ids, 1, 5)
    await full.execute("ANALYZE")
    s5 = await rel_sizes(full); rels5, fixed_r5 = skill_fixed(s5)
    res["phases"]["one_dict_retention5_sensitivity"] = {"skill_fixed_bytes": fixed_r5, "relations": rels5}
    res["per_epoch_registry_bytes"] = round((fixed_r5 - fixed_r2) / 3, 1)

    # Phase 3: two-dictionary coexistence (simulated review-complete re-issue)
    v2_sha = hashlib.sha256(raw + b"v2-simulated-reissue").hexdigest()
    await register_dict(full, d, 2, v2_sha, registry_sha, 0, 0, 0)
    max_id = max(skill_ids)
    await full.copy_records_to_table(
        "skill_id_registry",
        records=[(max_id + 1 + i, 2, None, None) for i in range(117)],
        columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
    t0 = time.perf_counter()
    await full.execute("UPDATE skill_dictionary_version SET status='active', activated_at=now() WHERE dict_version=2")
    res["dict_activation_flip_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    await add_epochs_to(full, skill_ids, 2, 2)
    await full.execute("ANALYZE")
    st2 = await rel_sizes(full); _, fixed_two_r2 = skill_fixed(st2)
    res["phases"]["two_dict_retention2_HEADLINE"] = {"skill_fixed_bytes": fixed_two_r2}
    await add_epochs_to(full, skill_ids, 2, 5)
    await full.execute("ANALYZE")
    st5 = await rel_sizes(full); rels_t5, fixed_two_r5 = skill_fixed(st5)
    res["phases"]["two_dict_retention5_sensitivity"] = {"skill_fixed_bytes": fixed_two_r5, "relations": rels_t5,
        "note": "v2 simulated re-issue: review-complete counts simulated; +117 registry IDs simulated (v2 candidate 6,426 skills); artefact bytes coexist bundle-side, PG cost = registry rows"}

    res["fixed_verdict"] = {
        "schema_only_mib": round(fixed0 / MIB, 4),
        "one_dict_retention2_mib_HEADLINE": round(fixed_r2 / MIB, 4),
        "one_dict_retention5_mib_sensitivity": round(fixed_r5 / MIB, 4),
        "two_dict_retention2_mib_HEADLINE": round(fixed_two_r2 / MIB, 4),
        "two_dict_retention5_mib_sensitivity": round(fixed_two_r5 / MIB, 4),
        "ceiling_mib": 8.0, "pass": fixed_r2 <= 8 * MIB,
        "components_mib_at_retention2": {k: round(v["total"] / MIB, 4) for k, v in rels2.items() if v["kind"] == "r"},
        "indexes_at_retention2": {k: v["total"] for k, v in s2.items() if v["kind"] == "i" and "skill" in k},
    }

    # Phase 4: approval unit cost + recorded_seq fold fix evidence
    await full.execute("INSERT INTO platform (key, display_name, family) VALUES ('testplat','Test','ats') ON CONFLICT DO NOTHING")
    before = (await rel_sizes(full))["skill_approval_record"]["total"]
    recs = [("testplat", "tenant1", f"src-{i % 50}", "approve" if i % 3 else "revoke",
             "operator", "evidence://s11-measure", "s11 unit-cost probe") for i in range(1000)]
    await full.copy_records_to_table("skill_approval_record", records=recs,
        columns=["platform_key", "tenant_key", "source_key", "decision", "decided_by", "evidence_ref", "rationale"])
    after = (await rel_sizes(full))["skill_approval_record"]["total"]
    async with full.transaction():
        await full.execute("INSERT INTO skill_approval_record (platform_key,tenant_key,source_key,decision,decided_by,evidence_ref,rationale) VALUES ('testplat','t','fold-probe','approve','op','e','r')")
        await full.execute("INSERT INTO skill_approval_record (platform_key,tenant_key,source_key,decision,decided_by,evidence_ref,rationale) VALUES ('testplat','t','fold-probe','revoke','op','e','r')")
    fold = await full.fetchval(
        "SELECT decision FROM skill_approval_record WHERE source_key='fold-probe' ORDER BY recorded_seq DESC LIMIT 1")
    res["approval"] = {"bytes_per_record_1000": round((after - before) / 1000, 1),
                       "total_before": before, "total_after_1000": after,
                       "same_txn_approve_then_revoke_fold": fold,
                       "fold_fix_pass": fold == "revoke"}
    await full.execute("TRUNCATE skill_approval_record")  # measurement cleanup; row trigger does not fire on TRUNCATE

    # Phase 5: epoch publish PG-side cost (stage -> set SHA -> flip), 20 cycles on v2
    times, wals = [], []
    ep = 5
    for _ in range(20):
        ep += 1
        art = weights_artifact(skill_ids, 2, ep)
        lsn0 = await full.fetchval("SELECT pg_current_wal_lsn()")
        t0 = time.perf_counter()
        async with full.transaction():
            fp = hashlib.sha256(f"ep2-{ep}".encode()).digest()
            await full.execute(
                """INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,
                     input_fingerprint, permission_fingerprint, df_vector_hash,
                     eligible_job_count, trigger_kind)
                   VALUES (2,$1,'building',$2,$2,$3,30000,'freshness_refresh')""",
                ep, fp, bytes.fromhex(art.df_vector_hash))
            await full.execute(
                "UPDATE skill_weights_epoch SET weights_artifact_sha256=$2, weights_format_version=1 WHERE dict_version=2 AND weights_epoch=$1",
                ep, art.sha256())
            await full.execute("UPDATE skill_weights_epoch SET status='superseded', superseded_at=now() WHERE dict_version=2 AND status='current'")
            await full.execute("UPDATE skill_weights_epoch SET status='current' WHERE dict_version=2 AND weights_epoch=$1", ep)
        times.append((time.perf_counter() - t0) * 1000)
        lsn1 = await full.fetchval("SELECT pg_current_wal_lsn()")
        wals.append(float(await full.fetchval("SELECT pg_wal_lsn_diff($1,$2)", lsn1, lsn0)))
    res["epoch_publish"] = {"cycles": 20, "median_ms": round(statistics.median(times), 2),
                            "p95_ms": round(sorted(times)[18], 2),
                            "mean_wal_bytes": round(statistics.mean(wals), 1),
                            "note": "PG-side stage+SHA+flip in 1 txn; artefact derivation/upload app-side; times contention-labelled"}
    # retention evidence: A2 trigger drops epochs outside the 2-epoch
    # window during publish UPDATEs; dropped epochs cannot be restored
    # (guard), so leave the last probe epoch current.
    res["retention_enforcement"] = {
        "v2_epochs_total": await full.fetchval("SELECT count(*) FROM skill_weights_epoch WHERE dict_version=2"),
        "v2_epochs_dropped": await full.fetchval("SELECT count(*) FROM skill_weights_epoch WHERE dict_version=2 AND dropped_at IS NOT NULL"),
        "v2_epochs_servable": await full.fetchval("SELECT count(*) FROM skill_weights_epoch WHERE dict_version=2 AND dropped_at IS NULL AND status IN ('current','superseded')"),
        "note": "rows retained as audit evidence after drop (A2); PG fixed cost is row-count driven, unaffected by drops"}

    # Phase 6: corpora (A: ~6.03 density, B: W1 8.52 density)
    res["corpus_a_603"], _, _ = await corpus_run(full, base, skill_ids, 6, 2.5, "c7", "density_6.03")
    for c in (full, base):
        await c.execute("TRUNCATE job_occurrence, job")
    res["corpus_b_w1"], _, _ = await corpus_run(full, base, skill_ids, 8.5, 3.0, "c7w1", "density_W1_8.52")

    res["marginal_verdict"] = {
        "density_603": {"s_of_p": res["corpus_a_603"]["s_of_p"], "s1_pass": res["corpus_a_603"]["s_of_p"]["p1"] <= 200},
        "density_w1": {"s_of_p": res["corpus_b_w1"]["s_of_p"], "s1_pass": res["corpus_b_w1"]["s_of_p"]["p1"] <= 200},
        "ceiling_b_per_job": 200}

    # Phase 7: priced marginal-reduction variants (W1 p=1 state)
    res["marginal_variants_w1"] = await marginal_variants(full, base, res["corpus_b_w1"])

    # Phase 8: displacement (M18 corpus-shrink, S1 inputs)
    disp = {}
    for fname, fbytes in [("one_dict_ret2_HEADLINE", fixed_r2), ("two_dict_ret2_HEADLINE", fixed_two_r2),
                          ("one_dict_ret5_sensitivity", fixed_r5)]:
        disp[fname] = {}
        for dname, corpus in [("density_603", res["corpus_a_603"]), ("density_w1", res["corpus_b_w1"])]:
            disp[fname][dname] = {}
            for pname, s in corpus["s_of_p"].items():
                dd = displacement(fbytes, s)
                disp[fname][dname][pname] = {**dd, "pass": {k: dd[k] <= CEILINGS[k] for k in CEILINGS},
                                             "all_pass": all(dd[k] <= CEILINGS[k] for k in CEILINGS)}
    # displacement under VA variant at W1 p1 (decision-package support)
    va_s1 = res["marginal_variants_w1"]["VA_occ_delta_varint"]["s1_b_per_job_after"]
    dd = displacement(fixed_r2, va_s1)
    disp["one_dict_ret2_density_w1_p1_with_VA"] = {**dd, "all_pass": all(dd[k] <= CEILINGS[k] for k in CEILINGS)}
    res["displacement"] = disp
    res["host_load_end"] = os.getloadavg()
    await full.close(); await base.close()
    json.dump(res, open(out_path, "w"), indent=1, default=str)
    print(json.dumps({"fixed": res["fixed_verdict"], "marginal": res["marginal_verdict"],
                      "guard": guard, "approval": res["approval"], "registry": res["registry"],
                      "epoch_publish": res["epoch_publish"],
                      "variants": res["marginal_variants_w1"],
                      "disp_headline_w1_p1": disp["one_dict_ret2_HEADLINE"]["density_w1"]["p1"]},
                     indent=1, default=str))


if __name__ == "__main__":
    asyncio.run(main())
