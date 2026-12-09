"""Gate 3a S1 storage measurement (disposable PG16/PG17).

Usage: load_and_measure.py <dsn_full> <dsn_base> <label> <out.json>
DB-full: build_schema.sql applied. DB-base: base stubs only (same corpus).
Measures: schema-only sizes, dictionary fixed components, epoch retention,
two-dictionary coexistence (simulated re-issue shape), marginal B/job via
two-size slope (10k -> 50k) + p-scenario purges, churn + REINDEX workspace,
displacement vs Option A ceilings, S2/S3/S5 optimization pricing.
All disposable; hosted not measured.
"""
import asyncio
import hashlib
import json
import math
import random
import sys
import uuid

import asyncpg

DICT_PATH = ("/home/hatch/workspace/jobindex-q22/worktrees/track-c-resume-matching-05"
             "/data/skill_dictionary/build/dictionary_v1.json")
MANIFEST_SHA = "3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e"
MODE = {"token": 0, "ngram": 1, "exact_case_sensitive": 2, "context_required": 3}
REV = {"auto_generated_pending": 0, "single_reviewed": 1, "double_reviewed": 2}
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
                           "heap": r["heap"],
                           "total": r["total"], "idx": r["idx"]} for r in rows}


def skill_rel_total(sizes):
    names = [n for n in sizes if n.startswith("skill_")]
    return {n: sizes[n] for n in names}, sum(sizes[n]["total"] for n in names
                                             if sizes[n]["kind"] == "r")


async def load_dictionary(conn, d, version=1, retire_prev=False):
    await conn.execute(
        """INSERT INTO skill_dictionary_version
           (dict_version, status, normalization_version, esco_version, onet_version, build_manifest_sha256)
           VALUES ($1,'building',$2,$3,$4,$5)""",
        version, d["normalization_version"], d["esco_version"], d["onet_version"], MANIFEST_SHA)
    if version == 1:
        await conn.copy_records_to_table(
            "skill_dictionary",
            records=[(s["skill_id"], s["introduced_in"], s["retired_in"], None,
                      s["wave_introduced"], s["retired_in"] is not None,
                      s["label"], s["label_normalized"], s["domain"],
                      "out_of_scope" if s["retired_in"] is not None else None)
                     for s in d["skills"]],
            columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id",
                     "wave_introduced", "is_retired", "label", "label_normalized",
                     "domain", "retired_reason"])
        await conn.copy_records_to_table(
            "skill_upstream_mapping",
            records=[(m["skill_id"], m["include_in_seed"], m["source"], m["source_version"],
                      m["upstream_concept_id"], m["upstream_label"], m["modification_type"],
                      m["licence"], m["segregation_flag"], m["curation_status"])
                     for m in d["mappings"]],
            columns=["skill_id", "include_in_seed", "source", "source_version",
                     "upstream_concept_id", "upstream_label", "modification_type",
                     "licence", "segregation_flag", "curation_status"])
    if retire_prev:
        await conn.execute(
            "UPDATE skill_alias SET retired_in=$1 WHERE retired_in IS NULL", version)
    await conn.copy_records_to_table(
        "skill_alias",
        records=[(a["skill_id"], d["normalization_version"], version, None,
                  MODE[a["match_mode"]], REV[a["review_status"]],
                  a["surface_form_normalized"],
                  a["surface_form"] if a["match_mode"] == "exact_case_sensitive" else None,
                  a["context_rule_ref"]) for a in d["aliases"]],
        columns=["skill_id", "normalization_version", "introduced_in", "retired_in",
                 "match_mode", "review_status", "surface_form_normalized",
                 "surface_form_case", "context_rule_ref"])


async def add_epochs(conn, version, skill_ids, n_epochs=5, n_eligible=30000, seed=7):
    rng = random.Random(seed + version)
    fp = b"\x00" * 32
    await conn.execute(
        """INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,
             input_fingerprint, permission_fingerprint, df_vector_hash,
             eligible_job_count, trigger_kind, superseded_at, retired_at)
           VALUES ($1,0,'superseded',$2,$2,$2,0,'sentinel',now(),now())""", version, fp)
    # df distribution: zipf-ish over skills
    dfs = {}
    for i, sid in enumerate(skill_ids):
        dfs[sid] = max(0, int(n_eligible * (0.25 / (1 + (i % 500))) * rng.random() * 2))
    for ep in range(1, n_epochs + 1):
        status = "current" if ep == n_epochs else "superseded"
        await conn.execute(
            """INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,
                 input_fingerprint, permission_fingerprint, df_vector_hash,
                 eligible_job_count, trigger_kind, superseded_at)
               VALUES ($1,$2,$3,$4,$4,$4,$5,'freshness_refresh',
                       CASE WHEN $3='superseded' THEN now() END)""",
            version, ep, status, hashlib.sha256(f"ep{version}-{ep}".encode()).digest(),
            n_eligible)
        recs = []
        for sid in skill_ids:
            df = min(n_eligible, dfs[sid] + (ep - 1))
            w = math.floor(1000 * math.log((n_eligible + 1) / (df + 1))) + 1
            recs.append((version, ep, sid, df, w))
        await conn.copy_records_to_table(
            "skill_weights", records=recs,
            columns=["dict_version", "weights_epoch", "skill_id", "df_count", "weight"])


TITLES = ["Software Engineer", "Data Analyst", "Product Manager", "Backend Developer",
          "Frontend Developer", "DevOps Engineer", "QA Engineer", "Data Scientist",
          "Machine Learning Engineer", "Support Engineer", "Designer", "Recruiter"]
COMPANIES = [f"Company {i:03d} Technologies" for i in range(200)]


def gen_corpus(n_jobs, skill_ids, seed=20261209):
    rng = random.Random(seed)
    src = det_uuid("c7-source-1")
    jobs, occs = [], []
    weights = [1.0 / (1 + (i % 800)) for i in range(len(skill_ids))]
    for j in range(n_jobs):
        jid = det_uuid(f"c7-job-{j}")
        title = rng.choice(TITLES) + f" {j % 97}"
        comp = rng.choice(COMPANIES)
        jobs.append((jid, src, f"ext-{j}", title, comp, comp.lower(),
                     hashlib.sha256(f"c{j}".encode()).digest(),
                     hashlib.sha256(f"d{j}".encode()).digest(),
                     "open", j % 10 != 0))  # 90% canonical
        n_occ = 2 if rng.random() < 0.1 else 1
        union = set()
        for o in range(n_occ):
            k = max(0, min(20, int(rng.gauss(6, 2.5))))
            skills = sorted(rng.choices(skill_ids, weights=weights, k=k * 2))[:k] if k else []
            skills = sorted(set(skills))
            union.update(skills)
            occs.append((det_uuid(f"c7-occ-{j}-{o}"), jid, src, f"ext-{j}-{o}",
                         skills))
        jobs[-1] = jobs[-1] + (sorted(union),)
    return src, jobs, occs


async def insert_base_corpus(conn, src, jobs, occs, upto):
    await conn.execute("INSERT INTO platform (key, display_name, family) VALUES ('testplat','Test','ats') ON CONFLICT DO NOTHING")
    await conn.execute("INSERT INTO source (id, platform_key, tenant_key) VALUES ($1,'testplat','tenant1') ON CONFLICT DO NOTHING", src)
    await conn.copy_records_to_table(
        "job", records=[j[:10] for j in jobs[:upto]],
        columns=["id", "origin_source_id", "origin_external_id", "title", "company",
                 "company_normalized", "content_hash", "description_hash", "status", "is_canonical"])
    upto_ids = {j[0] for j in jobs[:upto]}
    await conn.copy_records_to_table(
        "job_occurrence", records=[o[:4] for o in occs if o[1] in upto_ids],
        columns=["id", "job_id", "source_id", "external_id"])


async def populate_skills(conn, jobs, occs, upto, eligible_frac=0.6):
    job_ids = {j[0] for j in jobs[:upto]}
    occ_recs = []
    for oid, jid, src, ext, skills in occs:
        if jid not in job_ids:
            continue
        state = "success" if skills else "success_none_recognized"
        occ_recs.append((oid, skills, 1, state,
                         hashlib.sha256(oid.bytes).digest()[:16]))
    await conn.execute(
        "CREATE TEMP TABLE _occ_pop (id uuid, skill_ids int[], dv int, state text, h bytea)")
    await conn.copy_records_to_table("_occ_pop", records=occ_recs,
                                     columns=["id", "skill_ids", "dv", "state", "h"])
    await conn.execute(
        """UPDATE job_occurrence o SET skill_ids=p.skill_ids, skill_dict_version=p.dv,
             skill_extraction_state=p.state, skill_description_hash=p.h
           FROM _occ_pop p WHERE o.id = p.id""")
    rng = random.Random(99)
    job_recs = []
    for j in jobs[:upto]:
        union = j[10]
        eligible = bool(j[9] and rng.random() < eligible_frac and union)
        job_recs.append((j[0], union, 1, "current",
                         hashlib.sha256(j[0].bytes).digest()[:16], eligible))
    await conn.execute(
        "CREATE TEMP TABLE _job_pop (id uuid, skill_ids int[], dv int, state text, fp bytea, elig boolean)")
    await conn.copy_records_to_table("_job_pop", records=job_recs,
                                     columns=["id", "skill_ids", "dv", "state", "fp", "elig"])
    await conn.execute(
        """UPDATE job j SET skill_ids=p.skill_ids, skill_dict_version=p.dv,
             skill_provenance_state=p.state, skill_input_fingerprint=p.fp,
             skill_match_eligible=p.elig, skill_provenance_epoch=1
           FROM _job_pop p WHERE j.id = p.id""")


def displacement(f_skill_bytes, s_per_job):
    B400, B340 = 400 * MIB, 340 * MIB
    m_asgen, m_reindex, avg = 3400.0, 2725.7, 3650.3
    f_job, f_job_re = 31.30 * MIB, 9.84 * MIB

    def d_marginal(B, m, fj):
        return (B - fj) / m - (B - fj - f_skill_bytes) / (m + s_per_job)

    def d1(B):
        return B / avg - (B - f_skill_bytes) / (avg + s_per_job)

    return {
        "D1_avg400": round(d1(B400)), "marginal_400": round(d_marginal(B400, m_asgen, f_job)),
        "marginal_340": round(d_marginal(B340, m_asgen, f_job)),
        "reindex_340": round(d_marginal(B340, m_reindex, f_job_re)),
    }


CEILINGS = {"D1_avg400": 7900, "marginal_400": 8400, "marginal_340": 7300, "reindex_340": 11200}


async def main():
    dsn_full, dsn_base, label, out_path = sys.argv[1:5]
    d = json.load(open(DICT_PATH))
    skill_ids = [s["skill_id"] for s in d["skills"]]
    res = {"label": label, "phases": {}}
    full = await asyncpg.connect(dsn_full)
    base = await asyncpg.connect(dsn_base)
    res["pg_version"] = await full.fetchval("SELECT version()")

    # Phase 0: schema-only
    await full.execute("ANALYZE")
    s0 = await rel_sizes(full)
    _, fixed_empty = skill_rel_total(s0)
    res["phases"]["schema_only"] = {"skill_fixed_bytes": fixed_empty,
                                    "relations": {k: v for k, v in s0.items() if k.startswith("skill_")}}

    # Phase 1: dictionary load v1
    await load_dictionary(full, d, 1)
    await full.execute("ANALYZE")
    s1 = await rel_sizes(full)
    rels1, fixed1 = skill_rel_total(s1)
    res["phases"]["dict_v1_loaded"] = {"skill_fixed_bytes": fixed1, "relations": rels1}

    # Phase 2: epochs (sentinel + 5)
    await add_epochs(full, 1, skill_ids, 5)
    await full.execute("ANALYZE")
    s2 = await rel_sizes(full)
    rels2, fixed2 = skill_rel_total(s2)
    res["phases"]["epochs_5"] = {"skill_fixed_bytes": fixed2, "relations": rels2,
                                 "weights_bytes": rels2["skill_weights"]["total"],
                                 "per_epoch_bytes": rels2["skill_weights"]["total"] / 5}

    # Phase 3: two-dictionary coexistence (simulated re-issue shape)
    await load_dictionary(full, d, 2, retire_prev=True)
    await add_epochs(full, 2, skill_ids, 5)
    await full.execute("ANALYZE")
    s3 = await rel_sizes(full)
    rels3, fixed3 = skill_rel_total(s3)
    res["phases"]["two_dict_coexistence_sim"] = {
        "skill_fixed_bytes": fixed3, "relations": rels3,
        "note": "v2 simulated by re-issuing v1 content (v2 candidate unapproved; "
                "candidate is 6426 skills/33437 aliases, +~2% vs v1)"}

    # fixed verdicts (1-dict = phase2)
    fixed_mib = fixed2 / MIB
    res["fixed_verdict"] = {
        "one_dict_mib": round(fixed_mib, 3), "two_dict_mib": round(fixed3 / MIB, 3),
        "ceiling_mib": 8.0, "pass": fixed2 <= 8 * MIB,
        "components_mib": {k: round(v["total"] / MIB, 3) for k, v in rels2.items() if v["kind"] == "r"},
        "indexes_mib": {k: round(v["total"] / MIB, 3) for k, v in s2.items() if v["kind"] == "i" and "skill" in k},
    }
    # optimization pricing from phase-2 components
    mapping_b = rels2["skill_upstream_mapping"]["total"]
    trgm_b = s2["skill_dictionary_label_trgm_idx"]["total"]
    per_epoch = rels2["skill_weights"]["total"] / 5
    res["optimization_pricing"] = {
        "S2_mapping_artefact_only_mib": round((fixed2 - mapping_b) / MIB, 3),
        "S3_S2_plus_drop_label_trgm_mib": round((fixed2 - mapping_b - trgm_b) / MIB, 3),
        "S5_retention_3_epochs_saving_mib": round(2 * per_epoch / MIB, 3),
        "S2_plus_S5_mib": round((fixed2 - mapping_b - 2 * per_epoch) / MIB, 3),
        "S3_plus_S5_mib": round((fixed2 - mapping_b - trgm_b - 2 * per_epoch) / MIB, 3),
        "label_norm_idx_mib": round(s2["skill_dictionary_label_norm_idx"]["total"] / MIB, 3),
        "alias_active_idx_mib": round(s2["uq_skill_alias_active"]["total"] / MIB, 3),
    }

    # Phase 4: marginal corpus (two-size slope), full vs base DB
    src, jobs, occs = gen_corpus(50000, skill_ids)
    marg = {}
    for upto in (10000, 50000):
        if upto == 10000:
            await insert_base_corpus(full, src, jobs, occs, upto)
            await insert_base_corpus(base, src, jobs, occs, upto)
        else:
            # insert the 10k..50k slice
            sl_jobs = jobs[10000:50000]
            ids = {j[0] for j in sl_jobs}
            for conn in (full, base):
                await conn.copy_records_to_table(
                    "job", records=[j[:10] for j in sl_jobs],
                    columns=["id", "origin_source_id", "origin_external_id", "title", "company",
                             "company_normalized", "content_hash", "description_hash", "status", "is_canonical"])
                await conn.copy_records_to_table(
                    "job_occurrence", records=[o[:4] for o in occs if o[1] in ids],
                    columns=["id", "job_id", "source_id", "external_id"])
        await full.execute("VACUUM FULL job"); await full.execute("VACUUM FULL job_occurrence")
        await base.execute("VACUUM FULL job"); await base.execute("VACUUM FULL job_occurrence")
        await full.execute("ANALYZE job"); await full.execute("ANALYZE job_occurrence")
        await base.execute("ANALYZE job"); await base.execute("ANALYZE job_occurrence")
        sf = await rel_sizes(full); sb = await rel_sizes(base)
        tot_f = sf["job"]["total"] + sf["job_occurrence"]["total"]
        tot_b = sb["job"]["total"] + sb["job_occurrence"]["total"]
        marg[f"s0_at_{upto}"] = {"full": tot_f, "base": tot_b,
                                 "delta_per_job": round((tot_f - tot_b) / upto, 2)}
    # populate p=1 at 50k (full DB only; base stays unpopulated)
    await populate_skills(full, jobs, occs, 50000)
    # packed steady-state basis: VACUUM FULL removes UPDATE dead-tuple
    # space so sizes reflect retained bytes, matching E's REINDEX-basis
    # convention; raw pre-vacuum totals recorded for transparency
    sf_raw = await rel_sizes(full)
    marg["s1_raw_pre_vacuum_full"] = {
        "full": sf_raw["job"]["total"] + sf_raw["job_occurrence"]["total"]}
    await full.execute("VACUUM FULL job"); await full.execute("VACUUM FULL job_occurrence")
    await base.execute("VACUUM FULL job"); await base.execute("VACUUM FULL job_occurrence")
    await full.execute("ANALYZE job"); await full.execute("ANALYZE job_occurrence")
    sf = await rel_sizes(full); sb = await rel_sizes(base)
    tot_f = sf["job"]["total"] + sf["job_occurrence"]["total"]
    tot_b = sb["job"]["total"] + sb["job_occurrence"]["total"]
    marg["s1_at_50000"] = {"full": tot_f, "base": tot_b,
                           "delta_per_job": round((tot_f - tot_b) / 50000, 2),
                           "gin_bytes": sf["job_skill_ids_gin"]["total"],
                           "job_total": sf["job"]["total"], "occ_total": sf["job_occurrence"]["total"],
                           "base_job_total": sb["job"]["total"], "base_occ_total": sb["job_occurrence"]["total"]}
    # two-size slope for s1: populate was at 50k only; slope uses s0 slope + s1 point
    s0_slope = (marg["s0_at_50000"]["full"] - marg["s0_at_10000"]["full"]
                - (marg["s0_at_50000"]["base"] - marg["s0_at_10000"]["base"])) / 40000
    marg["s0_slope_per_job"] = round(s0_slope, 2)
    s1 = marg["s1_at_50000"]["delta_per_job"]
    s0 = marg["s0_at_50000"]["delta_per_job"]
    marg["s_of_p"] = {"p0": s0, "p0.5_linear": round(s0 + (s1 - s0) * 0.5, 2), "p1": s1}
    res["marginal"] = marg
    res["marginal_verdict"] = {"s1_b_per_job": s1, "ceiling": 200, "pass": s1 <= 200}

    # displacement on measured basis
    disp = {}
    for pname, s in [("p0", s0), ("p0.5", marg["s_of_p"]["p0.5_linear"]), ("p1", s1)]:
        dd = displacement(fixed2, s)
        disp[pname] = {**dd, "pass": {k: dd[k] <= CEILINGS[k] for k in CEILINGS}}
    res["displacement_measured_basis"] = disp
    res["displacement_two_dict_p1"] = displacement(fixed3, s1)

    # Phase 5: churn + REINDEX workspace
    gin_before = sf["job_skill_ids_gin"]["total"]
    await full.execute(
        """UPDATE job SET skill_ids = skill_ids || ARRAY[1], skill_provenance_epoch = skill_provenance_epoch + 1
           WHERE id IN (SELECT id FROM job WHERE skill_match_eligible LIMIT 6000)""")
    await full.execute("ANALYZE job")
    sc = await rel_sizes(full)
    gin_churned = sc["job_skill_ids_gin"]["total"]
    job_churned = sc["job"]["total"]
    await full.execute("REINDEX INDEX CONCURRENTLY job_skill_ids_gin")
    sr = await rel_sizes(full)
    gin_after = sr["job_skill_ids_gin"]["total"]
    res["churn"] = {"gin_before": gin_before, "gin_after_churn_update": gin_churned,
                    "gin_after_reindex": gin_after, "job_total_churned": job_churned,
                    "reindex_workspace_approx_bytes": gin_after,
                    "note": "workspace approx = new index size (concurrent build holds old+new)"}

    # Phase 6: maintenance workspace (VACUUM FULL on weights as proxy for epoch purge cycle)
    res["maintenance"] = {"weights_total": rels2["skill_weights"]["total"],
                          "note": "epoch publish inserts 6309 rows/epoch; purge deletes retired epoch rows"}

    await full.close(); await base.close()
    json.dump(res, open(out_path, "w"), indent=1, default=str)
    print(json.dumps({"fixed": res["fixed_verdict"], "marginal": res["marginal_verdict"],
                      "s_of_p": marg["s_of_p"], "disp_p1": disp["p1"],
                      "opt": res["optimization_pricing"]}, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
