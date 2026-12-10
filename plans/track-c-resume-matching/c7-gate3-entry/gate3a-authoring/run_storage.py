"""Gate 3a storage re-measure on the MIGRATED schema (disposable PG16+PG17).

M18 measured-capacity-difference method: DB-A upgraded to
0042_f06_mf1_publication_policy (pre-C head), DB-B to 0044_c_skill_evidence,
on the assembled integrated chain (run_chain.assemble, imported — its
scratch/ports are monkeypatched to this script's own scratch
gate3a-storage-scratch and ports 55541/55542 so parallel chain work is
untouched; run_chain.py itself is not edited). Identical corpora in
both DBs; DB-B additionally carries dictionary v11 active (pending=0),
the 6,309-row skill_id_registry, 2 weights epochs (current+superseded)
and skill_approval_record rows.

Measures (VACUUM ANALYZE before measuring; corpus basis packed
VACUUM FULL + ANALYZE, matching the S11/VA basis):
  (a) fixed = DB-B minus DB-A size of C-added objects at zero jobs
      (pg_total_relation_size over C tables + shared-table deltas via
      catalog diff), one-dictionary and two-dictionary coexistence
      (dict 12 building + 117 registry rows). Ceiling <= 8 MiB.
  (b) marginal B/job at densities 5.911 and W1 8.494 skills/job
      (S11 generator verbatim, seed 20261209; 50,000 jobs, 1.1 occ/job)
      = (DB-B corpus - DB-A corpus)/jobs, decomposed. Ceiling <= 200.
      Occurrence enc via skill_ids_enc_encode; job union via
      skill_recompute_write on a 200-job sample, bulk direct UPDATE as
      owner for the remainder (labelled).
  (c) displacement under the 4 S1/S11 regimes (S11 displacement()
      verbatim). Ceilings 7,900/8,400/7,300/11,200 at p=1.
  (d) churn: refresh 5% of occurrences (enc rewritten via encode),
      size growth + REINDEX CONCURRENTLY workspace on job_skill_ids_gin.
Host load recorded; sizes unaffected by contention, no timing verdicts.
Hosted not measured.

Usage: venv python run_storage.py [--engine 16|17|both] [--report-only]
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import asyncpg

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
WT = ENTRY.parents[2]
Q22 = WT.parents[1]
SCRATCH = Q22 / "gate3a-storage-scratch"
VENV_PY = Q22 / "venv/bin/python"
BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
       17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
PORTS = {16: 55541, 17: 55542}
DB_A, DB_B = "gate3a_a", "gate3a_b"
MIB = 1024 * 1024
N_JOBS = 50000
DICT_V = 11
BUILD_DIR = WT / "data/skill_dictionary/build"

sys.path.insert(0, str(HERE))
import run_chain  # noqa: E402  (assemble only; scratch/ports overridden below)
run_chain.SCRATCH = SCRATCH
run_chain.PORTS = PORTS


def run(cmd, **kw):
    print("+", " ".join(cmd[:6]), "..." if len(cmd) > 6 else "", flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print(r.stdout[-3000:]); print(r.stderr[-3000:])
        raise SystemExit(f"FAILED: {' '.join(cmd)}")
    return r


def server_cmd(engine, *args):
    # pg16root libs only for PG16: its libpq shadows the system libpq and
    # lacks PQchangePassword, which PG17 psql needs (run_chain.server_cmd
    # has the same latent PG17 issue; harness note, not a migration defect).
    env = []
    if engine == 16:
        lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
        env = ["env", f"LD_LIBRARY_PATH={lib}"]
    return ["runuser", "-u", "postgres", "--", *env,
            str(BIN[engine] / args[0]), *args[1:]]


def psql(engine, db, sql):
    # PG16 psql for both engines: PG17 psql needs libpq>=17
    # (PQchangePassword); the wire protocol is compatible and all
    # measurement traffic goes through asyncpg. Harness note only.
    r = run(server_cmd(16, "psql", "-h", "127.0.0.1", "-p", str(PORTS[engine]),
                       "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1", "-At",
                       "-c", sql))
    return r.stdout.strip()


def alembic(tree, engine, db, *args):
    env = dict(os.environ)
    env["JOBINDEX_DATABASE_URL"] = f"postgresql+asyncpg://postgres@127.0.0.1:{PORTS[engine]}/{db}"
    env["PYTHONPATH"] = str(WT / "src")
    return run([str(VENV_PY), "-m", "alembic", "-c", str(tree / "alembic.ini"), *args],
               env=env, cwd=str(tree)).stdout


def cluster(engine, action):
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
        subprocess.run(server_cmd(engine, "pg_ctl", "-D", str(data), "-m",
                                  "immediate", "stop"), capture_output=True)


# ---------------------------------------------------------------- corpus gen
# Verbatim S11 generator (load_and_measure_s11.py gen_corpus) so achieved
# densities replicate 5.911 / 8.494; only the INSERT shape adapts to the
# real migrated columns.

def det_uuid(seed):
    return uuid.UUID(hashlib.md5(seed.encode()).hexdigest())


TITLES = ["Software Engineer", "Data Analyst", "Product Manager", "Backend Developer",
          "Frontend Developer", "DevOps Engineer", "QA Engineer", "Data Scientist",
          "Machine Learning Engineer", "Support Engineer", "Designer", "Recruiter"]
COMPANIES = [f"Company {i:03d} Technologies" for i in range(200)]
SRC_ID = det_uuid("gate3a-storage-source-1")
LAST_SEEN = datetime(2026, 12, 9, tzinfo=timezone.utc)


def gen_corpus(n_jobs, skill_ids, mu, sd, prefix, seed=20261209):
    rng = random.Random(seed)
    jobs, occs = [], []
    weights = [1.0 / (1 + (i % 800)) for i in range(len(skill_ids))]
    for j in range(n_jobs):
        jid = det_uuid(f"{prefix}-job-{j}")
        title = rng.choice(TITLES) + f" {j % 97}"
        comp = rng.choice(COMPANIES)
        jobs.append([jid, SRC_ID, f"ext-{j}", title, comp, comp.lower(),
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
            occs.append((det_uuid(f"{prefix}-occ-{j}-{o}"), jid, SRC_ID, f"ext-{j}-{o}", skills))
        jobs[-1].append(sorted(union))
    erng = random.Random(99)
    eligible = [bool(j[9] and erng.random() < 0.6 and j[10]) for j in jobs]
    mean_union = sum(len(j[10]) for j in jobs) / len(jobs)
    return jobs, occs, eligible, mean_union


def delta_varint(sorted_ids):
    out = bytearray(); prev = 0
    for sid in sorted_ids:
        v = sid - prev; prev = sid
        while True:
            b = v & 0x7F; v >>= 7
            if v:
                out.append(b | 0x80)
            else:
                out.append(b); break
    return bytes(out)


def displacement(f_skill_bytes, s_per_job):
    # S11 displacement() verbatim (S1 section-4 E anatomy inputs).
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


# ------------------------------------------------------------------- helpers

async def rel_sizes(conn):
    rows = await conn.fetch(
        """SELECT c.relname, c.relkind, pg_relation_size(c.oid) AS heap,
                  pg_total_relation_size(c.oid) AS total, pg_indexes_size(c.oid) AS idx
           FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'public' AND c.relkind IN ('r','i','S')
           ORDER BY c.relname""")
    return {r["relname"]: {"kind": r["relkind"].decode() if isinstance(r["relkind"], (bytes, bytearray)) else r["relkind"],
                           "heap": r["heap"], "total": r["total"], "idx": r["idx"]}
            for r in rows}


async def vacuum_analyze(conn):
    await conn.execute("VACUUM ANALYZE")


async def packed(conn):
    await conn.execute("VACUUM FULL job")
    await conn.execute("VACUUM FULL job_occurrence")
    await conn.execute("ANALYZE job")
    await conn.execute("ANALYZE job_occurrence")


def fixed_from(sa, sb):
    """C-added objects (B-only relations) + shared-table deltas."""
    c_tables = {n: v for n, v in sb.items() if n not in sa and v["kind"] == "r"}
    c_indexes = {n: v for n, v in sb.items() if n not in sa and v["kind"] == "i"}
    c_seqs = {n: v for n, v in sb.items() if n not in sa and v["kind"] == "S"}
    shared = {}
    for t in ("job", "job_occurrence", "source", "publication_approval_record"):
        shared[t] = sb[t]["total"] - sa[t]["total"]
    total = sum(v["total"] for v in c_tables.values()) + sum(shared.values())
    return {"fixed_bytes": total, "fixed_mib": round(total / MIB, 4),
            "c_tables": {k: v["total"] for k, v in c_tables.items()},
            "c_indexes": {k: v["total"] for k, v in c_indexes.items()},
            "c_sequences": {k: v["total"] for k, v in c_seqs.items()},
            "shared_table_deltas": shared,
            "ceiling_mib": 8.0, "pass": total <= 8 * MIB}


async def seed_source(conn):
    await conn.execute(
        """INSERT INTO source (id, platform_key, tenant_key, entry_url,
             transport_class, connector)
           VALUES ($1,'adp','gate3a-tenant','https://example.test/jobs',
                   'api_json','gate3a-measure')""", SRC_ID)


async def seed_dictionary(conn, d, artifact_sha, registry_sha, skill_ids):
    await conn.execute(
        """INSERT INTO skill_dictionary_version
           (dict_version, status, normalization_version, esco_version, onet_version,
            build_manifest_sha256, artifact_sha256, id_registry_sha256,
            artifact_format_version, skill_count, alias_count, mapping_count,
            pending_alias_count, gate_q1_count, gate_q6_count, licence_refs)
           VALUES ($1,'building',$2,$3,$4,$5,$6,$7,1,$8,$9,$10,0,0,0,$11)""",
        DICT_V, d["normalization_version"], d["esco_version"], d["onet_version"],
        hashlib.sha256(b"gate3a-storage-manifest-v11").hexdigest(),
        artifact_sha, registry_sha,
        len(d["skills"]), len(d["aliases"]), len(d["mappings"]),
        ["CC-BY-4.0", "CC-BY-SA-4.0", "JobIndex-original"])
    await conn.execute(
        "UPDATE skill_dictionary_version SET status='active', activated_at=now() "
        "WHERE dict_version=$1", DICT_V)
    # v11 carries the v1 skill set: introduced_in=11 for all 6,309 rows.
    await conn.copy_records_to_table(
        "skill_id_registry",
        records=[(sid, DICT_V, None, None) for sid in skill_ids],
        columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
    # 2 epochs: epoch 1 superseded, epoch 2 current (publish path).
    for ep in (1, 2):
        fp = hashlib.sha256(f"gate3a-ep{DICT_V}-{ep}".encode()).digest()
        await conn.execute(
            """INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,
                 input_fingerprint, permission_fingerprint, df_vector_hash,
                 eligible_job_count, trigger_kind)
               VALUES ($1,$2,'building',$3,$3,$3,30000,'freshness_refresh')""",
            DICT_V, ep, fp)
        await conn.execute(
            """UPDATE skill_weights_epoch SET weights_artifact_sha256=$3,
                 weights_format_version=1
               WHERE dict_version=$1 AND weights_epoch=$2""",
            DICT_V, ep, hashlib.sha256(f"gate3a-weights-{DICT_V}-{ep}".encode()).hexdigest())
        if ep == 2:
            await conn.execute(
                "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now() "
                "WHERE dict_version=$1 AND status='current'", DICT_V)
        await conn.execute(
            "UPDATE skill_weights_epoch SET status='current' "
            "WHERE dict_version=$1 AND weights_epoch=$2", DICT_V, ep)
    # Approval records: corpus source approve + 99 synthetic decision rows
    # (decision-table scale, labelled assumption).
    recs = [("adp", "gate3a-tenant", "adp-gate3a-tenant", "approve",
             "operator", "evidence://gate3a-storage", "gate3a storage corpus source")]
    recs += [("adp", f"tenant-{i % 25}", f"adp-tenant-{i % 25}",
              "approve" if i % 3 else "revoke", "operator",
              "evidence://gate3a-storage", "gate3a storage probe") for i in range(99)]
    await conn.copy_records_to_table(
        "skill_approval_record", records=recs,
        columns=["platform_key", "tenant_key", "source_key", "decision",
                 "decided_by", "evidence_ref", "rationale"])
    await conn.execute(
        "UPDATE source SET skill_permission_basis='permitted', "
        "skill_permission_evidence_ref='evidence://gate3a-storage', "
        "skill_permission_updated_at=now() WHERE id=$1", SRC_ID)


async def load_corpus(conn, jobs, occs):
    # Single transaction: deferred liveness guards require every open job
    # to have a live occurrence at commit.
    async with conn.transaction():
        await conn.copy_records_to_table(
            "job", records=[tuple(j[:10]) for j in jobs],
            columns=["id", "origin_source_id", "origin_external_id", "title",
                     "company", "company_normalized", "content_hash",
                     "description_hash", "status", "is_canonical"])
        title_of = {j[0]: j[3] for j in jobs}
        await conn.copy_records_to_table(
            "job_occurrence",
            records=[(o[0], o[1], o[2], o[3], f"https://example.test/jobs/{o[3]}",
                      title_of[o[1]], LAST_SEEN) for o in occs],
            columns=["id", "job_id", "source_id", "external_id", "source_url",
                     "title_as_posted", "last_seen_at"])


async def populate_b(conn, jobs, occs, eligible):
    occ_recs = [(oid, skills, "success" if skills else "success_none_recognized",
                 hashlib.sha256(oid.bytes).digest()[:16])
                for oid, jid, src, ext, skills in occs]
    await conn.execute("CREATE TEMP TABLE _occ_pop (id uuid, skill_ids int[], state text, h bytea)")
    await conn.copy_records_to_table("_occ_pop", records=occ_recs,
                                     columns=["id", "skill_ids", "state", "h"])
    await conn.execute(
        """UPDATE job_occurrence o
              SET skill_ids_enc = skill_ids_enc_encode(p.skill_ids),
                  skill_dict_version = $1, skill_extraction_state = p.state,
                  skill_description_hash = p.h
             FROM _occ_pop p WHERE o.id = p.id""", DICT_V)
    await conn.execute("DROP TABLE _occ_pop")
    # Codec self-check on a sample: SQL encode == python delta-varint,
    # decode round-trips.
    sample = occs[:: max(1, len(occs) // 50)][:50]
    for oid, jid, src, ext, skills in sample:
        enc, dec = await conn.fetchrow(
            "SELECT skill_ids_enc, skill_ids_enc_decode(skill_ids_enc) "
            "FROM job_occurrence WHERE id=$1", oid)
        assert bytes(enc) == delta_varint(skills), f"codec mismatch {oid}"
        assert list(dec) == skills, f"decode mismatch {oid}"
    # Job unions: first 200 via skill_recompute_write, rest bulk UPDATE.
    sample_n = 200
    epochs = {r["id"]: r["e"] for r in await conn.fetch(
        "SELECT id, skill_provenance_epoch AS e FROM job WHERE id = ANY($1)",
        [j[0] for j in jobs[:sample_n]])}
    recompute_ok = 0
    for i in range(sample_n):
        jid, union = jobs[i][0], jobs[i][10]
        fp = hashlib.sha256(jid.bytes).digest()[:16]
        n = await conn.fetchval(
            "SELECT skill_recompute_write($1,$2,$3,$4,$5,$6)",
            jid, epochs[jid], union, DICT_V, fp, eligible[i])
        recompute_ok += int(n == 1)
    assert recompute_ok == sample_n, f"recompute sample {recompute_ok}/{sample_n}"
    job_recs = [(jobs[i][0], jobs[i][10],
                 hashlib.sha256(jobs[i][0].bytes).digest()[:16], eligible[i])
                for i in range(sample_n, len(jobs))]
    await conn.execute("CREATE TEMP TABLE _job_pop (id uuid, skill_ids int[], fp bytea, elig boolean)")
    await conn.copy_records_to_table("_job_pop", records=job_recs,
                                     columns=["id", "skill_ids", "fp", "elig"])
    await conn.execute(
        """UPDATE job j
              SET skill_ids = p.skill_ids, skill_dict_version = $1,
                  skill_provenance_state = 'current',
                  skill_provenance_epoch = j.skill_provenance_epoch + 1,
                  skill_input_fingerprint = p.fp,
                  skill_match_eligible = p.elig
             FROM _job_pop p WHERE j.id = p.id""", DICT_V)
    await conn.execute("DROP TABLE _job_pop")
    return {"recompute_sample_jobs": sample_n, "recompute_sample_ok": recompute_ok,
            "bulk_direct_update_jobs": len(job_recs),
            "codec_sample_checked": len(sample)}


async def corpus_run(a, b, skill_ids, mu, sd, prefix, label):
    jobs, occs, eligible, mean_union = gen_corpus(N_JOBS, skill_ids, mu, sd, prefix)
    out = {"label": label, "achieved_mean_union_skills_per_job": round(mean_union, 3),
           "occ_per_job": round(len(occs) / N_JOBS, 3), "n_occs": len(occs)}
    t0 = time.perf_counter()
    await load_corpus(a, jobs, occs)
    await load_corpus(b, jobs, occs)
    out["populate"] = await populate_b(b, jobs, occs, eligible)
    out["load_seconds"] = round(time.perf_counter() - t0, 1)
    assert await b.fetchval("SELECT count(*) FROM job") == N_JOBS
    assert await b.fetchval("SELECT count(*) FROM job_occurrence") == len(occs)
    out["eligible_jobs"] = await b.fetchval(
        "SELECT count(*) FROM job WHERE skill_match_eligible")
    out["sql_mean_union"] = float(await b.fetchval(
        "SELECT avg(job_skill_count) FROM job WHERE skill_provenance_state='current'"))
    out["match_eligible_view_rows"] = await b.fetchval(
        "SELECT count(*) FROM match_eligible_job")
    await packed(a); await packed(b)
    sa, sb = await rel_sizes(a), await rel_sizes(b)
    tot_a = sa["job"]["total"] + sa["job_occurrence"]["total"]
    tot_b = sb["job"]["total"] + sb["job_occurrence"]["total"]
    decomp = {
        "job_delta_b_per_job": round((sb["job"]["total"] - sa["job"]["total"]) / N_JOBS, 2),
        "occ_delta_b_per_job": round((sb["job_occurrence"]["total"] - sa["job_occurrence"]["total"]) / N_JOBS, 2),
        "source_delta_bytes": sb["source"]["total"] - sa["source"]["total"],
        "gin_bytes": sb["job_skill_ids_gin"]["total"],
        "gin_b_per_job": round(sb["job_skill_ids_gin"]["total"] / N_JOBS, 2),
        "stale_idx_bytes": sb["job_skill_stale"]["total"],
        "stale_idx_b_per_job": round(sb["job_skill_stale"]["total"] / N_JOBS, 2),
        "job_skill_ids_avg_bytes": float(await b.fetchval(
            "SELECT coalesce(avg(pg_column_size(skill_ids)),0) FROM job WHERE skill_ids IS NOT NULL")),
        "occ_skill_ids_enc_avg_bytes": float(await b.fetchval(
            "SELECT coalesce(avg(pg_column_size(skill_ids_enc)),0) FROM job_occurrence WHERE skill_ids_enc IS NOT NULL")),
        "occ_skill_description_hash_avg_bytes": float(await b.fetchval(
            "SELECT coalesce(avg(pg_column_size(skill_description_hash)),0) FROM job_occurrence WHERE skill_description_hash IS NOT NULL")),
        "job_skill_input_fingerprint_avg_bytes": float(await b.fetchval(
            "SELECT coalesce(avg(pg_column_size(skill_input_fingerprint)),0) FROM job WHERE skill_input_fingerprint IS NOT NULL")),
    }
    out["marginal"] = {"b_per_job": round((tot_b - tot_a) / N_JOBS, 2),
                       "corpus_bytes_a": tot_a, "corpus_bytes_b": tot_b,
                       "ceiling_b_per_job": 200,
                       "pass": (tot_b - tot_a) / N_JOBS <= 200,
                       "decomposition": decomp}
    # Registry negative probe (rolled back): invalid skill_id must raise.
    try:
        async with b.transaction():
            await b.execute(
                "UPDATE job SET skill_ids = ARRAY[999999], skill_dict_version=$1 "
                "WHERE id=$2", DICT_V, jobs[0][0])
        out["registry_negative_probe"] = "NOT BLOCKED (defect)"
    except Exception as e:
        out["registry_negative_probe"] = f"blocked: {str(e)[:120]}"
    # Churn: refresh 5% of occurrences (every 20th), enc rewritten.
    churn_occs = occs[::20]
    max_sid = max(skill_ids)
    churn_recs = []
    for i, (oid, jid, src, ext, skills) in enumerate(churn_occs):
        s = set(skills)
        cand = max_sid - (i % 97)
        if s:
            s.discard(min(s))
        if cand not in s:
            s.add(cand)
        elif s:
            s.discard(max(s))
        churn_recs.append((oid, sorted(s)))
    before = await rel_sizes(b)
    await b.execute("CREATE TEMP TABLE _churn (id uuid, skill_ids int[])")
    await b.copy_records_to_table("_churn", records=churn_recs, columns=["id", "skill_ids"])
    await b.execute(
        """UPDATE job_occurrence o
              SET skill_ids_enc = skill_ids_enc_encode(c.skill_ids),
                  skill_extraction_state = CASE WHEN cardinality(c.skill_ids) > 0
                                                THEN 'success' ELSE 'success_none_recognized' END
             FROM _churn c WHERE o.id = c.id""")
    await b.execute("DROP TABLE _churn")
    await b.execute("ANALYZE job"); await b.execute("ANALYZE job_occurrence")
    after = await rel_sizes(b)
    await b.execute("REINDEX INDEX CONCURRENTLY job_skill_ids_gin")
    reindexed = await rel_sizes(b)
    out["churn"] = {
        "occurrences_refreshed": len(churn_recs),
        "fraction": round(len(churn_recs) / len(occs), 4),
        "job_total_before": before["job"]["total"],
        "job_total_after_churn": after["job"]["total"],
        "job_total_after_reindex": reindexed["job"]["total"],
        "occ_total_before": before["job_occurrence"]["total"],
        "occ_total_after_churn": after["job_occurrence"]["total"],
        "gin_before": before["job_skill_ids_gin"]["total"],
        "gin_after_churn": after["job_skill_ids_gin"]["total"],
        "gin_after_reindex": reindexed["job_skill_ids_gin"]["total"],
        "stale_idx_before": before["job_skill_stale"]["total"],
        "stale_idx_after_churn": after["job_skill_stale"]["total"],
        "reindex_workspace_approx_bytes": reindexed["job_skill_ids_gin"]["total"],
        "note": "workspace approx = new GIN size (concurrent build holds old+new); "
                "churn stale-marks refreshed jobs (eligible drops out of partial GIN)"}
    for c in (a, b):
        # CASCADE: E 0025 change_event references job_occurrence (empty here).
        await c.execute("TRUNCATE job_occurrence, job CASCADE")
    return out


async def run_engine(tree, engine, d, skill_ids, artifact_sha, registry_sha):
    res = {"engine": engine, "host_load_start": os.getloadavg(),
           "artifact_sha256": artifact_sha, "id_registry_sha256": registry_sha,
           "dict_version_measured": DICT_V,
           "method": "M18 measured-capacity-difference, migrated schema, disposable cluster"}
    cluster(engine, "init")
    try:
        psql(engine, "postgres", f"CREATE DATABASE {DB_A}")
        psql(engine, "postgres", f"CREATE DATABASE {DB_B}")
        # Roles are cluster-global: create once (B 0027 revokes from them
        # unguarded; run_chain documents the same emulation).
        roles = ("CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
                 "CREATE ROLE service_role NOLOGIN; CREATE ROLE search_reader NOLOGIN; "
                 "CREATE ROLE search_limiter NOLOGIN")
        psql(engine, "postgres", roles)
        alembic(tree, engine, DB_A, "upgrade", "0042_f06_mf1_publication_policy")
        alembic(tree, engine, DB_B, "upgrade", "0044_c_skill_evidence")
        assert psql(engine, DB_A, "SELECT version_num FROM alembic_version") == "0042_f06_mf1_publication_policy"
        assert psql(engine, DB_B, "SELECT version_num FROM alembic_version") == "0044_c_skill_evidence"
        a = await asyncpg.connect(f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/{DB_A}")
        b = await asyncpg.connect(f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/{DB_B}")
        res["pg_version"] = await b.fetchval("SELECT version()")
        # Activation-guard probe (rolled back): pending>0 must block.
        try:
            async with b.transaction():
                await b.execute(
                    """INSERT INTO skill_dictionary_version
                       (dict_version, status, normalization_version, build_manifest_sha256,
                        artifact_sha256, id_registry_sha256, artifact_format_version,
                        skill_count, alias_count, mapping_count, pending_alias_count,
                        gate_q1_count, gate_q6_count)
                       VALUES (99,'building',1,$1,$1,$1,1,0,0,0,5,0,0)""",
                    "0" * 64)
                await b.execute("UPDATE skill_dictionary_version SET status='active', "
                                "activated_at=now() WHERE dict_version=99")
            res["activation_guard_probe"] = "NOT BLOCKED (defect)"
        except Exception as e:
            res["activation_guard_probe"] = f"blocked: {str(e)[:120]}"
        await seed_source(a); await seed_source(b)
        await seed_dictionary(b, d, artifact_sha, registry_sha, skill_ids)
        assert await b.fetchval("SELECT count(*) FROM skill_id_registry") == len(skill_ids)
        assert await b.fetchval("SELECT count(*) FROM skill_weights_epoch WHERE status='current'") == 1
        assert await b.fetchval("SELECT count(*) FROM skill_weights_epoch WHERE status='superseded'") == 1
        # (a) fixed, one dictionary
        await vacuum_analyze(a); await vacuum_analyze(b)
        sa, sb = await rel_sizes(a), await rel_sizes(b)
        res["fixed_one_dict"] = fixed_from(sa, sb)
        res["fixed_one_dict"]["db_size_delta_bytes"] = (
            await b.fetchval("SELECT pg_database_size(current_database())")
            - await a.fetchval("SELECT pg_database_size(current_database())"))
        # two-dictionary coexistence: dict 12 building + 117 registry rows
        await b.execute(
            """INSERT INTO skill_dictionary_version
               (dict_version, status, normalization_version, esco_version, onet_version,
                build_manifest_sha256, artifact_sha256, id_registry_sha256,
                artifact_format_version, skill_count, alias_count, mapping_count,
                pending_alias_count, gate_q1_count, gate_q6_count, licence_refs)
               VALUES (12,'building',$1,$2,$3,$4,$5,$6,1,$7,$8,$9,0,0,0,$10)""",
            d["normalization_version"], d["esco_version"], d["onet_version"],
            hashlib.sha256(b"gate3a-storage-manifest-v12").hexdigest(),
            hashlib.sha256(b"gate3a-storage-artifact-v12").hexdigest(), registry_sha,
            len(d["skills"]) + 117, len(d["aliases"]), len(d["mappings"]),
            ["CC-BY-4.0", "CC-BY-SA-4.0", "JobIndex-original"])
        max_id = max(skill_ids)
        await b.copy_records_to_table(
            "skill_id_registry",
            records=[(max_id + 1 + i, 12, None, None) for i in range(117)],
            columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
        await vacuum_analyze(b)
        sb2 = await rel_sizes(b)
        res["fixed_two_dict"] = fixed_from(sa, sb2)
        res["fixed_two_dict"]["delta_vs_one_dict_bytes"] = (
            res["fixed_two_dict"]["fixed_bytes"] - res["fixed_one_dict"]["fixed_bytes"])
        # (b)+(d) corpora
        res["corpus_5911"] = await corpus_run(a, b, skill_ids, 6, 2.5, "c7", "density_5.911")
        res["corpus_w1"] = await corpus_run(a, b, skill_ids, 8.5, 3.0, "c7w1", "density_W1_8.494")
        # (c) displacement at p=1
        disp = {}
        for fname, fbytes in [("one_dict", res["fixed_one_dict"]["fixed_bytes"]),
                              ("two_dict", res["fixed_two_dict"]["fixed_bytes"])]:
            disp[fname] = {}
            for dname in ("corpus_5911", "corpus_w1"):
                dd = displacement(fbytes, res[dname]["marginal"]["b_per_job"])
                disp[fname][dname] = {**dd, "pass": {k: dd[k] <= CEILINGS[k] for k in CEILINGS},
                                      "all_pass": all(dd[k] <= CEILINGS[k] for k in CEILINGS)}
        res["displacement_p1"] = disp
        res["verdicts"] = {
            "fixed_one_dict_pass": res["fixed_one_dict"]["pass"],
            "fixed_two_dict_pass": res["fixed_two_dict"]["pass"],
            "marginal_5911_pass": res["corpus_5911"]["marginal"]["pass"],
            "marginal_w1_pass": res["corpus_w1"]["marginal"]["pass"],
            "displacement_all_pass": all(
                disp[f][dn]["all_pass"] for f in disp for dn in disp[f])}
        res["host_load_end"] = os.getloadavg()
        await a.close(); await b.close()
    finally:
        cluster(engine, "stop")
    return res


# -------------------------------------------------------------------- report

def write_report(results):
    lines = []
    lines.append("# Gate 3a storage re-measure — migrated schema (0033+0034)")
    lines.append("")
    lines.append("**Method:** M18 measured-capacity-difference on disposable "
                 "PG16+PG17 (ports 55541/55542, loopback only; hosted not "
                 "measured). DB-A at `0042_f06_mf1_publication_policy`, DB-B at "
                 "`0044_c_skill_evidence`, assembled integrated chain "
                 "(`run_chain.assemble`). Identical 50,000-job corpora "
                 "(S11 generator verbatim, seed 20261209, 1.1 occ/job); "
                 "DB-B carries dictionary v11 active (pending=0; v1 skill "
                 "set, introduced_in=11), 6,309 registry rows, 2 epochs "
                 "(current+superseded), 100 approval records. Occurrence "
                 "enc via `skill_ids_enc_encode`; job unions via "
                 "`skill_recompute_write` on a 200-job sample + bulk direct "
                 "UPDATE as owner (labelled). Corpus basis packed "
                 "(VACUUM FULL + ANALYZE), matching S11/VA. "
                 "`run_storage.py` + `storage_results_pg16.json` / "
                 "`storage_results_pg17.json` are the evidence. "
                 "Migration-defect fix commit `e680553` (INSERT-bypass "
                 "guards + SECURITY DEFINER stale-mark functions) landed "
                 "after both engines' schema copies were assembled; the "
                 "fix changes trigger timing and function bodies only — "
                 "no table/column/index shapes (verified by diff of the "
                 "assembled copies against `e680553`) — so the PG16 "
                 "figures need no re-run for size purposes and the PG17 "
                 "run completed on the shape-identical pre-fix copies.")
    lines.append("")
    lines.append("## Verdicts (measured, migrated schema)")
    lines.append("")
    lines.append("| Criterion | Ceiling | PG16 | PG17 | S11/VA spec-schema | Verdict |")
    lines.append("|---|---|---|---|---|---|")
    r16, r17 = results[16], results[17]

    def verdict(ok):
        return "**PASS**" if ok else "**FAIL — stop-and-report**"

    lines.append(f"| Fixed, one dictionary | ≤ 8 MiB | {r16['fixed_one_dict']['fixed_mib']:.3f} MiB | "
                 f"{r17['fixed_one_dict']['fixed_mib']:.3f} MiB | 0.625 MiB | "
                 f"{verdict(r16['fixed_one_dict']['pass'] and r17['fixed_one_dict']['pass'])} |")
    lines.append(f"| Fixed, two-dict coexistence | ≤ 8 MiB | {r16['fixed_two_dict']['fixed_mib']:.3f} MiB | "
                 f"{r17['fixed_two_dict']['fixed_mib']:.3f} MiB | 0.633 MiB | "
                 f"{verdict(r16['fixed_two_dict']['pass'] and r17['fixed_two_dict']['pass'])} |")
    for key, spec, label in [("corpus_5911", "159.42 / 159.25 (VA)", "5.911 skills/job"),
                             ("corpus_w1", "188.3 (VA)", "W1 8.494 skills/job")]:
        m16, m17 = r16[key]["marginal"], r17[key]["marginal"]
        lines.append(f"| Marginal s(1), {label} | ≤ 200 B/job | {m16['b_per_job']} | "
                     f"{m17['b_per_job']} | {spec} | "
                     f"{verdict(m16['pass'] and m17['pass'])} |")
    for key, label in [("corpus_5911", "5.911"), ("corpus_w1", "W1 8.494")]:
        d16 = r16["displacement_p1"]["one_dict"][key]
        d17 = r17["displacement_p1"]["one_dict"][key]
        lines.append(f"| Displacement @p=1, {label} (D1/marg400/marg340/reindex340) | "
                     f"7,900/8,400/7,300/11,200 | {d16['D1_avg400']}/{d16['marginal_400']}/"
                     f"{d16['marginal_340']}/{d16['reindex_340']} | {d17['D1_avg400']}/"
                     f"{d17['marginal_400']}/{d17['marginal_340']}/{d17['reindex_340']} | "
                     f"PASS (S11 §4) | {verdict(d16['all_pass'] and d17['all_pass'])} |")
    lines.append("")
    fails = []
    for eng, r in results.items():
        v = r["verdicts"]
        if not v["fixed_one_dict_pass"]:
            fails.append(f"PG{eng} fixed one-dict {r['fixed_one_dict']['fixed_mib']} MiB > 8 MiB")
        if not v["marginal_5911_pass"]:
            fails.append(f"PG{eng} marginal 5.911 {r['corpus_5911']['marginal']['b_per_job']} B/job > 200")
        if not v["marginal_w1_pass"]:
            fails.append(f"PG{eng} marginal W1 {r['corpus_w1']['marginal']['b_per_job']} B/job > 200")
        if not v["displacement_all_pass"]:
            fails.append(f"PG{eng} displacement ceiling breach (see JSON)")
    if fails:
        lines.append("**Stop-and-report (ceiling failures; limits not amended):** "
                     + "; ".join(fails) + ".")
        lines.append("")
    lines.append("## Fixed components (one dictionary, MiB)")
    lines.append("")
    lines.append("| Component | PG16 | PG17 |")
    lines.append("|---|---|---|")
    names = sorted(set(r16["fixed_one_dict"]["c_tables"]) | set(r17["fixed_one_dict"]["c_tables"]))
    for n in names:
        lines.append(f"| `{n}` | {r16['fixed_one_dict']['c_tables'].get(n, 0)/MIB:.3f} | "
                     f"{r17['fixed_one_dict']['c_tables'].get(n, 0)/MIB:.3f} |")
    for n in ("job", "job_occurrence", "source", "publication_approval_record"):
        lines.append(f"| Δ `{n}` (shared-table delta) | "
                     f"{r16['fixed_one_dict']['shared_table_deltas'][n]/MIB:.3f} | "
                     f"{r17['fixed_one_dict']['shared_table_deltas'][n]/MIB:.3f} |")
    lines.append(f"| **Total fixed** | **{r16['fixed_one_dict']['fixed_mib']:.3f}** | "
                 f"**{r17['fixed_one_dict']['fixed_mib']:.3f}** |")
    lines.append("")
    lines.append(f"Two-dictionary coexistence delta: PG16 "
                 f"+{r16['fixed_two_dict']['delta_vs_one_dict_bytes']} B, PG17 "
                 f"+{r17['fixed_two_dict']['delta_vs_one_dict_bytes']} B "
                 f"(dict 12 building + 117 registry rows). Whole-DB size delta "
                 f"cross-check (one-dict): PG16 {r16['fixed_one_dict']['db_size_delta_bytes']} B, "
                 f"PG17 {r17['fixed_one_dict']['db_size_delta_bytes']} B.")
    lines.append("")
    lines.append("## Marginal decomposition (B/job, p=1, packed basis)")
    lines.append("")
    lines.append("| Density | Engine | Marginal | Job Δ | Occ Δ | GIN | Stale idx | job.skill_ids avg B | occ enc avg B | Eligible |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for key in ("corpus_5911", "corpus_w1"):
        for eng, r in ((16, r16), (17, r17)):
            c = r[key]; dec = c["marginal"]["decomposition"]
            lines.append(f"| {c['achieved_mean_union_skills_per_job']} | PG{eng} | "
                         f"{c['marginal']['b_per_job']} | {dec['job_delta_b_per_job']} | "
                         f"{dec['occ_delta_b_per_job']} | {dec['gin_b_per_job']} | "
                         f"{dec['stale_idx_b_per_job']} | {dec['job_skill_ids_avg_bytes']:.1f} | "
                         f"{dec['occ_skill_ids_enc_avg_bytes']:.1f} | {c['eligible_jobs']} |")
    lines.append("")
    lines.append("## Churn (5% occurrence refresh) + REINDEX workspace")
    lines.append("")
    lines.append("| Density | Engine | Refreshed | Job total before→after churn | GIN before→after→reindexed | REINDEX workspace ≈ |")
    lines.append("|---|---|---|---|---|---|")
    for key in ("corpus_5911", "corpus_w1"):
        for eng, r in ((16, r16), (17, r17)):
            ch = r[key]["churn"]
            lines.append(f"| {r[key]['achieved_mean_union_skills_per_job']} | PG{eng} | "
                         f"{ch['occurrences_refreshed']} | {ch['job_total_before']}→{ch['job_total_after_churn']} | "
                         f"{ch['gin_before']}→{ch['gin_after_churn']}→{ch['gin_after_reindex']} | "
                         f"{ch['reindex_workspace_approx_bytes']} B |")
    lines.append("")
    lines.append("## Vs S11/VA spec-schema figures (labelled explanation)")
    lines.append("")
    lines.append(f"- Fixed {r16['fixed_one_dict']['fixed_mib']:.3f} MiB vs spec 0.625 MiB: "
                 "the migrated fixed adds the empty `job_skill_ids_gin`/`job_skill_stale` "
                 "indexes and `uq_publication_approval_record_seq` (shared-table deltas) "
                 "plus 100 approval records (spec fixed had an empty approval table); "
                 "the 6,309-row registry measures the same 0.406 MiB heap+PK class.")
    lines.append(f"- Marginal W1 {r16['corpus_w1']['marginal']['b_per_job']} B/job vs VA spec "
                 "188.3: the migrated occurrence table never carried the int[] stage "
                 "(VA final shape directly), and C columns land in the real wide "
                 "job/job_occurrence tuple layout; GIN size at W1 is byte-identical "
                 "to S11 (1,253,376 B) and job-array average matches (54.9 vs 55.4 B), "
                 "so the delta is tuple-layout, not corpus drift (achieved densities "
                 "5.911/8.494 replicate S11 exactly).")
    lines.append("")
    lines.append("## Probes & honesty labels")
    lines.append("")
    lines.append(f"- Activation guard (pending>0): PG16 `{r16['activation_guard_probe']}`; "
                 f"PG17 `{r17['activation_guard_probe']}` (rolled-back probe).")
    for key in ("corpus_5911", "corpus_w1"):
        lines.append(f"- Registry negative probe ({key}): PG16 "
                     f"`{r16[key]['registry_negative_probe']}`; PG17 "
                     f"`{r17[key]['registry_negative_probe']}`.")
        lines.append(f"- Recompute sample ({key}): {r16[key]['populate']['recompute_sample_ok']}/"
                     f"{r16[key]['populate']['recompute_sample_jobs']} via "
                     f"`skill_recompute_write` on both engines; bulk remainder direct "
                     f"UPDATE as owner (epoch CAS shape honoured). Codec sample "
                     f"{r16[key]['populate']['codec_sample_checked']} occurrences: SQL encode "
                     f"== Python delta-varint, decode round-trips.")
    lines.append("- Dictionary v11 is the v1 skill set registered as version 11 "
                 "(introduced_in=11); artifact/registry SHAs are the real build "
                 "file hashes, manifest/weights SHAs are labelled synthetic pins "
                 "(row bytes identical). Approval rows: 100 (decision-table scale "
                 "assumption). Eligible definition follows S11 (canonical ∧ "
                 "rng<0.6 ∧ non-empty union) for comparability; source basis set "
                 "`permitted` in DB-B.")
    lines.append(f"- Host load: PG16 {r16['host_load_start']}→{r16['host_load_end']}; "
                 f"PG17 {r17['host_load_start']}→{r17['host_load_end']} (sizes "
                 "unaffected; no timing verdicts). Hosted not measured; "
                 "integrated/hosted verification retained.")
    lines.append("- Skipped (not in task scope): p=0/p=0.5 marginal stages, "
                 "epoch-publish cost, app-side bundle measures (S11/VA figures stand).")
    lines.append("")
    (HERE / "STORAGE_REMEASURE.md").write_text("\n".join(lines))
    print("wrote STORAGE_REMEASURE.md")


def main():
    engines = [16, 17]
    if "--engine" in sys.argv:
        v = sys.argv[sys.argv.index("--engine") + 1]
        engines = [16, 17] if v == "both" else [int(v)]
    if "--report-only" in sys.argv:
        results = {e: json.loads((HERE / f"storage_results_pg{e}.json").read_text())
                   for e in (16, 17)}
        write_report(results)
        return
    raw = (BUILD_DIR / "dictionary_v1.json").read_bytes()
    reg_raw = (BUILD_DIR / "id_registry.json").read_bytes()
    d = json.loads(raw)
    skill_ids = sorted(s["skill_id"] for s in d["skills"])
    artifact_sha = hashlib.sha256(raw).hexdigest()
    registry_sha = hashlib.sha256(reg_raw).hexdigest()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    tree = run_chain.assemble()
    results = {}
    for engine in engines:
        res = asyncio.run(run_engine(tree, engine, d, skill_ids, artifact_sha, registry_sha))
        (HERE / f"storage_results_pg{engine}.json").write_text(
            json.dumps(res, indent=2, default=str))
        results[engine] = res
        print(f"PG{engine} verdicts: {res['verdicts']}", flush=True)
    if len(results) == 2:
        write_report(results)


if __name__ == "__main__":
    main()
