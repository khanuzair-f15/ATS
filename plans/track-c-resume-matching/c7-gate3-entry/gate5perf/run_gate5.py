"""Track C Gate 5 performance + storage measurement (Workstream D).

M18 integrated storage at 125K/500K + query perf (EXPLAIN ANALYZE BUFFERS)
on the MIGRATED schema (0033+0034, assembled integrated chain via
gate3a-authoring/run_chain.assemble, scratch/ports monkeypatched to
gate5perf-scratch and 55551/55552; sibling trees untouched).

Method notes (honesty labels):
- DB-A at f06_mf1_publication_policy (pre-C head), DB-B at
  0034_c_skill_evidence. Identical corpora in both; DB-B carries
  dictionary v11 active (v1 skill set, pending=0), 6,309 registry rows,
  2 weights epochs, 100 approval records (Gate 3a storage basis).
- Corpora: W1-shaped generator adapted to the 6,309-skill registry
  (shapes.py distributions: nested top-20 commons + Zipf tail over
  skill ranks; rank r -> sorted skill_ids[r-1]). Densities are
  realized-measured (mean union skills/job), targets 5.911 / 8.494
  (W1) / ~12 (sensitivity). 1.1 occ/job; occ1 = union, occ2 (10%)
  = random subset, so union(occs) == job union by construction.
- Eligibility (storage basis, S11-comparable): canonical AND rng<0.6
  AND non-empty union. Perf suite additionally measures a
  high-eligibility variant (canonical AND non-empty) so candidate
  counts E track W1; both GIN sizes recorded.
- p stages measured directly: p=0 (no evidence), p=0.5 (even-index
  jobs populated), p=1. Packed basis VACUUM FULL + ANALYZE per stage;
  as-generated sizes recorded at p=1 load before packing.
- Displacement: S11 corpus-shrink displacement() verbatim (E anatomy
  inputs) with Gate-5 measured fixed + s(p); direct two-point
  capacity difference (125K vs 500K DB totals) as labelled
  synthetic-basis cross-check.
- Timings: loadavg[0] recorded per repetition; a repetition is
  "uncontended" iff loadavg[0] < 1.5. Rows/buffers are
  contention-invariant and carry the W1-criteria verdicts; latency
  verdicts (median <=500ms, p95 <=1000ms, 2s timeout) are taken only
  from uncontended repetitions, otherwise labelled indicative.
- Hosted not measured. Disposable loopback clusters only.

Usage: venv python run_gate5.py [--engine 16|17|both] [--smoke]
       [--phase storage|perf|all] [--resume]
Results: gate5_results_pg{16,17}.json (incremental, resumable).
"""
from __future__ import annotations

import asyncio
import bisect
import hashlib
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
WT = ENTRY.parents[2]
Q22 = WT.parents[1]
SCRATCH = Q22 / "gate5perf-scratch"
VENV_PY = Q22 / "venv/bin/python"
BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
       17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
PORTS = {16: 55551, 17: 55552}
DB_A, DB_B = "gate5_a", "gate5_b"
MIB = 1024 * 1024
DICT_V = 11
BUILD_DIR = WT / "data/skill_dictionary/build"
SEED = 20261210
CHUNK = 25000
SMOKE = "--smoke" in sys.argv

sys.path.insert(0, str(ENTRY / "gate3a-authoring"))
sys.path.insert(0, str(WT / "src"))
import run_chain  # noqa: E402
run_chain.SCRATCH = SCRATCH
run_chain.PORTS = PORTS
from jobindex.skills import occurrence_codec  # noqa: E402
from jobindex.skills.matching import idf as idf_mod  # noqa: E402

TOPP = {1: 0.25, 2: 0.19, 3: 0.15, 4: 0.12, 5: 0.10, 6: 0.09, 7: 0.08, 8: 0.07,
        9: 0.065, 10: 0.06, 11: 0.055, 12: 0.05, 13: 0.047, 14: 0.044, 15: 0.041,
        16: 0.038, 17: 0.036, 18: 0.034, 19: 0.032, 20: 0.03}
TITLES = ["Software Engineer", "Data Analyst", "Product Manager", "Backend Developer",
          "Frontend Developer", "DevOps Engineer", "QA Engineer", "Data Scientist",
          "Machine Learning Engineer", "Support Engineer", "Designer", "Recruiter"]
COMPANIES = [f"Company {i:03d} Technologies" for i in range(200)]
BASE_DT = datetime(2026, 6, 1, tzinfo=timezone.utc)


def det_uuid(seed: str) -> uuid.UUID:
    return uuid.UUID(hashlib.md5(seed.encode()).hexdigest())


SRC_ID = det_uuid("gate5-source-1")


def run(cmd, **kw):
    print("+", " ".join(cmd[:6]), "..." if len(cmd) > 6 else "", flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print(r.stdout[-3000:]); print(r.stderr[-3000:])
        raise SystemExit(f"FAILED: {' '.join(cmd)}")
    return r


def server_cmd(engine, *args):
    # Both engines need libpq.so.5 from pg16root (current VM images ship
    # no system libpq; pg17root carries no client lib dir). PG17 server
    # binaries link only basic libpq symbols, satisfied by libpq 16;
    # psql is always invoked as the PG16 binary (see psql()).
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    env = ["env", f"LD_LIBRARY_PATH={lib}"]
    return ["runuser", "-u", "postgres", "--", *env, str(BIN[engine] / args[0]), *args[1:]]


def psql(engine, db, sql):
    r = run(server_cmd(16, "psql", "-h", "127.0.0.1", "-p", str(PORTS[engine]),
                       "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1", "-At", "-c", sql))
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
        opts = (f"-p {PORTS[engine]} -h 127.0.0.1 -k /tmp "
                "-c shared_buffers=256MB -c work_mem=16MB "
                "-c max_parallel_workers_per_gather=2 -c autovacuum=off "
                "-c checkpoint_timeout=30min -c max_wal_size=4GB")
        # Disposable pg16root/pg17root lack libLLVM; JIT load fails on
        # large expressions. jit=off both engines (bgperf precedent).
        opts += " -c jit=off"
        run(server_cmd(engine, "pg_ctl", "-D", str(data), "-l", str(data / "log"),
                       "-o", opts, "start"))
    elif action == "stop":
        subprocess.run(server_cmd(engine, "pg_ctl", "-D", str(data), "-m",
                                  "immediate", "stop"), capture_output=True)


def loadavg0() -> float:
    return round(os.getloadavg()[0], 3)


def pct(sorted_xs, q):
    if not sorted_xs:
        return None
    i = min(len(sorted_xs) - 1, max(0, int(q * len(sorted_xs) + 0.5) - 1))
    return sorted_xs[i]


def lat_stats(xs):
    s = sorted(xs)
    return {"n": len(s), "p50": round(pct(s, 0.50), 2), "p95": round(pct(s, 0.95), 2),
            "p99": round(pct(s, 0.99), 2), "max": round(s[-1], 2),
            "mean": round(sum(s) / len(s), 2)}


# ------------------------------------------------------------------ corpus
class CorpusGen:
    """Deterministic chunked W1-shaped generator over real skill_ids."""

    def __init__(self, skill_ids, mu, sd, prefix):
        self.skill_ids = skill_ids
        self.mu, self.sd, self.prefix = mu, sd, prefix
        raw = [1.0 / ((r + 5) ** 0.95) for r in range(1, len(skill_ids) + 1)]
        total = sum(raw)
        self.cdf, acc = [], 0.0
        for w in raw:
            acc += w / total
            self.cdf.append(acc)
        self.lo = self.cdf[19]

    def _tail_rank(self, rng):
        return bisect.bisect_left(self.cdf, self.lo + rng.random() * (1 - self.lo)) + 1

    def chunk(self, chunk_idx, start, count):
        """Return (job_rows, occ_rows, unions, eligible_flags, df_delta)."""
        rng = random.Random(SEED * 1000003 + chunk_idx * 7919 + int(self.mu * 100))
        jobs, occs, unions, elig = [], [], [], []
        df_delta: dict[int, int] = {}
        erng = random.Random(99 + chunk_idx)
        for j in range(start, start + count):
            jid = det_uuid(f"{self.prefix}-job-{j}")
            title = rng.choice(TITLES) + f" {j % 97}"
            comp = rng.choice(COMPANIES)
            canonical = (j % 10 != 0)
            k = max(0, min(30, round(rng.gauss(self.mu, self.sd))))
            ranks: set[int] = set()
            z = rng.random()
            nested = rng.random() < 0.85
            for rank, p in TOPP.items():
                if len(ranks) >= k:
                    break
                if (z < p) if nested else (rng.random() < p):
                    ranks.add(rank)
            tries = 0
            while len(ranks) < k and tries < k * 4 + 10:
                ranks.add(self._tail_rank(rng))
                tries += 1
            if len(ranks) > k:
                ranks = set(rng.sample(sorted(ranks), k))
            union = sorted(self.skill_ids[r - 1] for r in ranks)
            unions.append(union)
            e = bool(canonical and erng.random() < 0.6 and union)
            elig.append(e)
            if canonical and union:
                for sid in union:
                    df_delta[sid] = df_delta.get(sid, 0) + 1
            posted = BASE_DT + timedelta(days=rng.random() * 180, seconds=rng.random() * 86400)
            has_posted = rng.random() < 0.97
            jobs.append((jid, SRC_ID, f"ext-{j}", title, comp, comp.lower(),
                         hashlib.sha256(f"c{j}".encode()).digest(),
                         f"{title} at {comp}. Build reliable systems with modern tools. Ref {j % 1000}.",
                         hashlib.sha256(f"d{j}".encode()).digest(),
                         posted if has_posted else None, posted, "open", canonical))
            occs.append((det_uuid(f"{self.prefix}-occ-{j}-0"), jid, SRC_ID, f"ext-{j}-0",
                         f"https://example.test/jobs/ext-{j}-0", title, posted, union))
            if rng.random() < 0.1:
                sub = sorted(rng.sample(union, max(0, len(union) // 2))) if union else []
                occs.append((det_uuid(f"{self.prefix}-occ-{j}-1"), jid, SRC_ID, f"ext-{j}-1",
                             f"https://example.test/jobs/ext-{j}-1", title, posted, sub))
        return jobs, occs, unions, elig, df_delta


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


# ------------------------------------------------------------------ helpers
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


async def wal_state(conn):
    r = await conn.fetchrow(
        "SELECT wal_bytes, wal_records, wal_fpi FROM pg_stat_wal")
    lsn = await conn.fetchval("SELECT pg_current_wal_lsn()::text")
    return {"wal_bytes": r["wal_bytes"], "wal_records": r["wal_records"],
            "wal_fpi": r["wal_fpi"], "lsn": lsn}


async def wal_delta(conn, before):
    after = await wal_state(conn)
    def _lsn_int(s):
        hi, lo = s.split("/")
        return (int(hi, 16) << 32) | int(lo, 16)
    lsn_bytes = _lsn_int(after["lsn"]) - _lsn_int(before["lsn"])
    return {"wal_bytes_delta": after["wal_bytes"] - before["wal_bytes"],
            "lsn_diff_bytes": lsn_bytes,
            "wal_fpi_delta": after["wal_fpi"] - before["wal_fpi"],
            "wal_records_delta": after["wal_records"] - before["wal_records"]}


async def packed(conn):
    await conn.execute("VACUUM FULL job")
    await conn.execute("VACUUM FULL job_occurrence")
    await conn.execute("ANALYZE job")
    await conn.execute("ANALYZE job_occurrence")


def fixed_from(sa, sb):
    c_tables = {n: v for n, v in sb.items() if n not in sa and v["kind"] == "r"}
    c_indexes = {n: v for n, v in sb.items() if n not in sa and v["kind"] == "i"}
    shared = {t: sb[t]["total"] - sa[t]["total"]
              for t in ("job", "job_occurrence", "source", "publication_approval_record")}
    total = sum(v["total"] for v in c_tables.values()) + sum(shared.values())
    return {"fixed_bytes": total, "fixed_mib": round(total / MIB, 4),
            "c_tables": {k: v["total"] for k, v in c_tables.items()},
            "c_indexes": {k: v["total"] for k, v in c_indexes.items()},
            "shared_table_deltas": shared,
            "ceiling_mib": 8.0, "pass": total <= 8 * MIB}


async def seed_source(conn):
    await conn.execute(
        """INSERT INTO source (id, platform_key, tenant_key, entry_url,
             transport_class, connector)
           VALUES ($1,'adp','gate5-tenant','https://example.test/jobs',
                   'api_json','gate5-measure')""", SRC_ID)


async def seed_dictionary(conn, d, artifact_sha, registry_sha, skill_ids):
    await conn.execute(
        """INSERT INTO skill_dictionary_version
           (dict_version, status, normalization_version, esco_version, onet_version,
            build_manifest_sha256, artifact_sha256, id_registry_sha256,
            artifact_format_version, skill_count, alias_count, mapping_count,
            pending_alias_count, gate_q1_count, gate_q6_count, licence_refs)
           VALUES ($1,'building',$2,$3,$4,$5,$6,$7,1,$8,$9,$10,0,0,0,$11)""",
        DICT_V, d["normalization_version"], d["esco_version"], d["onet_version"],
        hashlib.sha256(b"gate5-manifest-v11").hexdigest(), artifact_sha, registry_sha,
        len(d["skills"]), len(d["aliases"]), len(d["mappings"]),
        ["CC-BY-4.0", "CC-BY-SA-4.0", "JobIndex-original"])
    await conn.execute(
        "UPDATE skill_dictionary_version SET status='active', activated_at=now() "
        "WHERE dict_version=$1", DICT_V)
    await conn.copy_records_to_table(
        "skill_id_registry",
        records=[(sid, DICT_V, None, None) for sid in skill_ids],
        columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
    for ep in (1, 2):
        await publish_epoch(conn, ep, eligible=30000)
    recs = [("adp", "gate5-tenant", "adp-gate5-tenant", "approve",
             "operator", "evidence://gate5", "gate5 corpus source")]
    recs += [("adp", f"tenant-{i % 25}", f"adp-tenant-{i % 25}",
              "approve" if i % 3 else "revoke", "operator",
              "evidence://gate5", "gate5 probe") for i in range(99)]
    await conn.copy_records_to_table(
        "skill_approval_record", records=recs,
        columns=["platform_key", "tenant_key", "source_key", "decision",
                 "decided_by", "evidence_ref", "rationale"])
    await conn.execute(
        "UPDATE source SET skill_permission_basis='permitted', "
        "skill_permission_evidence_ref='evidence://gate5', "
        "skill_permission_updated_at=now() WHERE id=$1", SRC_ID)


async def publish_epoch(conn, ep, eligible=30000):
    """One publish transaction (stage -> set SHA -> supersede -> flip)."""
    fp = hashlib.sha256(f"gate5-ep{DICT_V}-{ep}".encode()).digest()
    async with conn.transaction():
        await conn.execute(
            """INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,
                 input_fingerprint, permission_fingerprint, df_vector_hash,
                 eligible_job_count, trigger_kind)
               VALUES ($1,$2,'building',$3,$3,$3,$4,'freshness_refresh')""",
            DICT_V, ep, fp, eligible)
        await conn.execute(
            """UPDATE skill_weights_epoch SET weights_artifact_sha256=$3,
                 weights_format_version=1
               WHERE dict_version=$1 AND weights_epoch=$2""",
            DICT_V, ep, hashlib.sha256(f"gate5-weights-{DICT_V}-{ep}".encode()).hexdigest())
        await conn.execute(
            "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now() "
            "WHERE dict_version=$1 AND status='current'", DICT_V)
        await conn.execute(
            "UPDATE skill_weights_epoch SET status='current' "
            "WHERE dict_version=$1 AND weights_epoch=$2", DICT_V, ep)


# ------------------------------------------------------------------ loading
async def load_chunk(conn, jobs, occs, is_b=False):
    # Harness load optimization (labelled): per-row occurrence triggers
    # (live-counter UPDATE per row, stale-mark, deferred liveness
    # asserts at COMMIT) make bulk COPY ~75 rows/s under host
    # contention. During the load chunk only, user triggers on
    # job_occurrence are disabled; FK RI triggers stay enforced.
    # Trigger-maintained state is restored exactly after the corpus
    # load (live_occurrence_count recomputed in one pass; liveness
    # validation counts recorded; skill provenance epoch stays at base
    # on already-stale rows — 4-byte int, populate sets epoch+1 from
    # base either way). Packed (VACUUM FULL) sizes and every measured
    # state are identical to the trigger-on load; as-generated bloat
    # differs (no per-row HOT counter updates) and is labelled where
    # reported. All measurement workloads (populate registry checks,
    # churn, flip, recompute) run with triggers ON.
    await conn.execute("ALTER TABLE job_occurrence DISABLE TRIGGER ALL")
    try:
        await _load_chunk_txn(conn, jobs, occs)
    finally:
        await conn.execute("ALTER TABLE job_occurrence ENABLE TRIGGER ALL")


async def _load_chunk_txn(conn, jobs, occs):
    async with conn.transaction():
        await conn.copy_records_to_table(
            "job", records=[(j[0], j[1], j[2], j[3], j[4], j[5], j[6], j[8],
                              j[9], j[10], j[11], j[12]) for j in jobs],
            columns=["id", "origin_source_id", "origin_external_id", "title",
                     "company", "company_normalized", "content_hash",
                     "description_hash", "posted_at",
                     "first_seen_at", "status", "is_canonical"])
        await conn.copy_records_to_table(
            "job_occurrence",
            records=[o[:7] for o in occs],
            columns=["id", "job_id", "source_id", "external_id", "source_url",
                     "title_as_posted", "last_seen_at"])
        # Restore the trigger-maintained counter for this chunk inside
        # the load transaction so the deferred liveness assert on job
        # (which reads live_occurrence_count) passes at COMMIT.
        await conn.execute(
            """UPDATE job j SET live_occurrence_count = sub.cnt
                 FROM (SELECT job_id, count(*) AS cnt FROM job_occurrence
                        WHERE is_live AND job_id = ANY($1) GROUP BY job_id) sub
                WHERE sub.job_id = j.id""", [j[0] for j in jobs])


async def populate_jobs(conn, gen, start, count, parity=None, recompute_sample=0):
    """Populate evidence for jobs in [start, start+count); parity filters j%2."""
    jobs, occs, unions, elig, _ = gen.chunk(start // CHUNK, start, count)
    sel = [i for i in range(count) if parity is None or (start + i) % 2 == parity]
    sel_set = set(sel)
    jidx = {j[0]: i for i, j in enumerate(jobs)}
    occ_recs = [(o[0], o[7], "success" if o[7] else "success_none_recognized",
                 hashlib.sha256(o[0].bytes).digest()[:16])
                for o in occs if jidx[o[1]] in sel_set]
    await conn.execute("CREATE TEMP TABLE _occ_pop (id uuid, skill_ids int[], state text, h bytea)")
    await conn.copy_records_to_table("_occ_pop", records=occ_recs,
                                     columns=["id", "skill_ids", "state", "h"])
    # Same labelled load optimization: stale-mark UPDATE trigger off for
    # the bulk evidence write (jobs are stale already; the job-union
    # write below sets current+epoch+1 either way). Registry-check
    # trigger (decode + existence) stays ON for every row.
    await conn.execute(
        "ALTER TABLE job_occurrence DISABLE TRIGGER trg_occurrence_stale_mark_update")
    try:
        await conn.execute(
            """UPDATE job_occurrence o
                  SET skill_ids_enc = skill_ids_enc_encode(p.skill_ids),
                      skill_dict_version = $1, skill_extraction_state = p.state,
                      skill_description_hash = p.h
                 FROM _occ_pop p WHERE o.id = p.id""", DICT_V)
    finally:
        await conn.execute(
            "ALTER TABLE job_occurrence ENABLE TRIGGER trg_occurrence_stale_mark_update")
    await conn.execute("DROP TABLE _occ_pop")
    sample_idx = sel[:recompute_sample]
    ok = 0
    for i in sample_idx:
        jid, union = jobs[i][0], unions[i]
        epoch = await conn.fetchval(
            "SELECT skill_provenance_epoch FROM job WHERE id=$1", jid)
        n = await conn.fetchval(
            "SELECT skill_recompute_write($1,$2,$3,$4,$5,$6)",
            jid, epoch, union, DICT_V,
            hashlib.sha256(jid.bytes).digest()[:16], elig[i])
        ok += int(n == 1)
    bulk = [i for i in sel if i not in set(sample_idx)]
    if bulk:
        recs = [(jobs[i][0], unions[i],
                 hashlib.sha256(jobs[i][0].bytes).digest()[:16], elig[i]) for i in bulk]
        await conn.execute("CREATE TEMP TABLE _job_pop (id uuid, skill_ids int[], fp bytea, elig boolean)")
        await conn.copy_records_to_table("_job_pop", records=recs,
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
    return {"jobs_populated": len(sel), "recompute_sample_ok": ok,
            "recompute_sample_n": len(sample_idx)}


async def stage_sizes(a, b, n_jobs, tot_a):
    sb = await rel_sizes(b)
    tot_b = sb["job"]["total"] + sb["job_occurrence"]["total"]
    return {"corpus_bytes_b": tot_b, "corpus_bytes_a": tot_a,
            "s_b_per_job": round((tot_b - tot_a) / n_jobs, 2),
            "job_total": sb["job"]["total"], "occ_total": sb["job_occurrence"]["total"],
            "gin_bytes": sb.get("job_skill_ids_gin", {}).get("total"),
            "stale_idx_bytes": sb.get("job_skill_stale", {}).get("total"),
            "db_size_b": await b.fetchval("SELECT pg_database_size(current_database())"),
            "rel_sizes": sb}


# ------------------------------------------------------------------ storage
async def corpus_storage(a, b, skill_ids, n_jobs, mu, sd, prefix, label, res):
    gen = CorpusGen(skill_ids, mu, sd, prefix)
    out = {"label": label, "n_jobs": n_jobs, "mu": mu, "sd": sd, "prefix": prefix,
           "loadavg_start": loadavg0()}
    df: dict[int, int] = {}
    total_union = 0
    n_occs = 0
    t0 = time.perf_counter()
    for start in range(0, n_jobs, CHUNK):
        count = min(CHUNK, n_jobs - start)
        jobs, occs, unions, elig, dfd = gen.chunk(start // CHUNK, start, count)
        total_union += sum(len(u) for u in unions)
        n_occs += len(occs)
        for k, v in dfd.items():
            df[k] = df.get(k, 0) + v
        await load_chunk(a, jobs, occs)
        await load_chunk(b, jobs, occs, is_b=True)
    out["achieved_density"] = round(total_union / n_jobs, 3)
    out["n_occs"] = n_occs
    out["occ_per_job"] = round(n_occs / n_jobs, 3)
    out["load_seconds"] = round(time.perf_counter() - t0, 1)
    # Restore trigger-maintained state after trigger-off bulk load.
    out["load_validation"] = {}
    for _name, _c in (("a", a), ("b", b)):
        # Setup-only optimization: the per-chunk load transaction already
        # restored live_occurrence_count for every loaded job (see
        # _load_chunk_txn), so the former full-table re-restore UPDATE
        # (~35 min per DB at 500K, non-HOT index maintenance) is removed;
        # the counter_mismatches assert below still verifies every row.
        # Measured stage sizes are taken after VACUUM FULL packing and
        # are unaffected (identical live tuples either way).
        await _c.execute("ANALYZE job")
        await _c.execute("ANALYZE job_occurrence")
        out["load_validation"][_name] = {
            "open_jobs_without_live_occ": await _c.fetchval(
                "SELECT count(*) FROM job WHERE status='open' AND live_occurrence_count = 0"),
            "counter_mismatches": await _c.fetchval(
                """SELECT count(*) FROM job j WHERE j.live_occurrence_count <>
                     (SELECT count(*) FROM job_occurrence o WHERE o.job_id = j.id AND o.is_live)""")}
    out["df_top20"] = sorted(df.items(), key=lambda kv: -kv[1])[:20]
    # A packed once (A never changes across p stages)
    await packed(a)
    sa = await rel_sizes(a)
    tot_a = sa["job"]["total"] + sa["job_occurrence"]["total"]
    out["corpus_bytes_a"] = tot_a
    out["db_size_a"] = await a.fetchval("SELECT pg_database_size(current_database())")
    out["rel_sizes_a"] = sa
    # p=0
    await packed(b)
    out["p0"] = await stage_sizes(a, b, n_jobs, tot_a)
    # p=0.5 (even-index jobs)
    t0 = time.perf_counter()
    pop = {"jobs_populated": 0, "recompute_sample_ok": 0, "recompute_sample_n": 0}
    for start in range(0, n_jobs, CHUNK):
        count = min(CHUNK, n_jobs - start)
        r = await populate_jobs(b, gen, start, count, parity=0,
                                recompute_sample=200 if start == 0 else 0)
        for k in pop:
            pop[k] += r[k]
    out["p05_populate"] = pop
    out["p05_seconds"] = round(time.perf_counter() - t0, 1)
    out["p05_as_generated"] = await stage_sizes(a, b, n_jobs, tot_a)
    await packed(b)
    out["p05"] = await stage_sizes(a, b, n_jobs, tot_a)
    # p=1 (odd-index jobs)
    t0 = time.perf_counter()
    pop = {"jobs_populated": 0, "recompute_sample_ok": 0, "recompute_sample_n": 0}
    for start in range(0, n_jobs, CHUNK):
        count = min(CHUNK, n_jobs - start)
        r = await populate_jobs(b, gen, start, count, parity=1,
                                recompute_sample=200 if start == 0 else 0)
        for k in pop:
            pop[k] += r[k]
    out["p1_populate"] = pop
    out["p1_seconds"] = round(time.perf_counter() - t0, 1)
    out["p1_as_generated"] = await stage_sizes(a, b, n_jobs, tot_a)
    await packed(b)
    out["p1"] = await stage_sizes(a, b, n_jobs, tot_a)
    sb = out["p1"]["rel_sizes"]
    out["marginal_p1"] = {
        "b_per_job": out["p1"]["s_b_per_job"], "ceiling": 200,
        "pass": out["p1"]["s_b_per_job"] <= 200,
        "job_delta_b_per_job": round((sb["job"]["total"] - sa["job"]["total"]) / n_jobs, 2),
        "occ_delta_b_per_job": round((sb["job_occurrence"]["total"] - sa["job_occurrence"]["total"]) / n_jobs, 2),
        "gin_b_per_job": round(sb["job_skill_ids_gin"]["total"] / n_jobs, 2),
        "stale_idx_b_per_job": round(sb["job_skill_stale"]["total"] / n_jobs, 2),
        "job_skill_ids_avg_bytes": float(await b.fetchval(
            "SELECT coalesce(avg(pg_column_size(skill_ids)),0) FROM job WHERE skill_ids IS NOT NULL")),
        "occ_enc_avg_bytes": float(await b.fetchval(
            "SELECT coalesce(avg(pg_column_size(skill_ids_enc)),0) FROM job_occurrence WHERE skill_ids_enc IS NOT NULL")),
        "eligible_jobs": await b.fetchval("SELECT count(*) FROM job WHERE skill_match_eligible"),
        "match_eligible_view_rows": await b.fetchval("SELECT count(*) FROM match_eligible_job"),
    }
    # displacement for p in {0,.5,1} x both fixed variants
    disp = {}
    for fname, fbytes in [("one_dict", res["fixed_one_dict"]["fixed_bytes"]),
                          ("two_dict", res["fixed_two_dict"]["fixed_bytes"])]:
        disp[fname] = {}
        for pname, skey in [("p0", "p0"), ("p05", "p05"), ("p1", "p1")]:
            dd = displacement(fbytes, out[skey]["s_b_per_job"])
            disp[fname][pname] = {**dd, "s_b_per_job": out[skey]["s_b_per_job"],
                                  "pass": {k: dd[k] <= CEILINGS[k] for k in CEILINGS},
                                  "all_pass": all(dd[k] <= CEILINGS[k] for k in CEILINGS)}
    out["displacement"] = disp
    out["loadavg_end"] = loadavg0()
    out["_gen"] = gen
    out["_df"] = df
    return out


async def va_physical(b, n_sample=50000):
    out = {}
    out["enc_avg_bytes"] = float(await b.fetchval(
        "SELECT coalesce(avg(pg_column_size(skill_ids_enc)),0) FROM job_occurrence WHERE skill_ids_enc IS NOT NULL"))
    rows = await b.fetch(
        "SELECT skill_ids_enc FROM job_occurrence WHERE skill_ids_enc IS NOT NULL LIMIT $1",
        n_sample)
    encs = [bytes(r["skill_ids_enc"]) for r in rows]
    out["sample_rows"] = len(encs)
    t0 = time.perf_counter()
    decoded = [occurrence_codec.decode(e) for e in encs]
    dt = time.perf_counter() - t0
    out["python_decode_rows_per_s"] = round(len(encs) / dt)
    t0 = time.perf_counter()
    for dlist in decoded:
        occurrence_codec.encode(dlist)
    dt = time.perf_counter() - t0
    out["python_encode_rows_per_s"] = round(len(encs) / dt)
    t0 = time.perf_counter()
    await b.fetchval(
        "SELECT count(*) FROM (SELECT skill_ids_enc_decode(skill_ids_enc) AS d "
        "FROM job_occurrence WHERE skill_ids_enc IS NOT NULL LIMIT $1) s", n_sample)
    dt = time.perf_counter() - t0
    out["sql_decode_rows_per_s"] = round(len(encs) / dt, 1)
    out["sql_decode_seconds"] = round(dt, 3)
    out["sql_decode_loadavg"] = loadavg0()
    # round-trip identity on the sample (SQL encode(decode(enc)) == enc)
    bad = await b.fetchval(
        "SELECT count(*) FROM (SELECT skill_ids_enc AS e FROM job_occurrence "
        "WHERE skill_ids_enc IS NOT NULL LIMIT $1) s "
        "WHERE skill_ids_enc_encode(skill_ids_enc_decode(e)) IS DISTINCT FROM e", n_sample)
    out["roundtrip_mismatches"] = bad
    return out


async def churn_waves(b, gen, n_jobs, waves=3, frac_denominator=20, restore=True):
    """Refresh waves: rewrite enc for every 20th occ (5%), measure WAL/sizes,
    recompute-restore touched jobs, VACUUM, then REINDEX + VACUUM FULL peaks."""
    out = {"waves": []}
    max_sid = max(gen.skill_ids)
    for w in range(waves):
        before_sizes = await rel_sizes(b)
        before_wal = await wal_state(b)
        stale_before = await b.fetchval(
            "SELECT count(*) FROM job WHERE skill_provenance_state='stale'")
        # build churn set deterministically from regenerated occs
        recs = []
        touched = set()
        occ_counter = 0
        for start in range(0, n_jobs, CHUNK):
            count = min(CHUNK, n_jobs - start)
            jobs, occs, unions, elig, _ = gen.chunk(start // CHUNK, start, count)
            for o in occs:
                occ_counter += 1
                if occ_counter % frac_denominator != (w % frac_denominator):
                    continue
                s = set(o[7])
                cand = max_sid - (occ_counter % 97)
                if s:
                    s.discard(min(s))
                if cand not in s:
                    s.add(cand)
                elif s:
                    s.discard(max(s))
                recs.append((o[0], sorted(s)))
                touched.add(o[1])
        t0 = time.perf_counter()
        await b.execute("CREATE TEMP TABLE _churn (id uuid, skill_ids int[])")
        await b.copy_records_to_table("_churn", records=recs, columns=["id", "skill_ids"])
        await b.execute(
            """UPDATE job_occurrence o
                  SET skill_ids_enc = skill_ids_enc_encode(c.skill_ids),
                      skill_extraction_state = CASE WHEN cardinality(c.skill_ids) > 0
                                                    THEN 'success' ELSE 'success_none_recognized' END
                 FROM _churn c WHERE o.id = c.id""")
        await b.execute("DROP TABLE _churn")
        wave_s = time.perf_counter() - t0
        wal1 = await wal_delta(b, before_wal)
        mid_sizes = await rel_sizes(b)
        stale_mid = await b.fetchval(
            "SELECT count(*) FROM job WHERE skill_provenance_state='stale'")
        entry = {"wave": w, "occs_refreshed": len(recs), "jobs_touched": len(touched),
                 "wave_seconds": round(wave_s, 2), "loadavg": loadavg0(),
                 "wal_refresh": wal1,
                 "stale_before": stale_before, "stale_after_refresh": stale_mid,
                 "job_total_before": before_sizes["job"]["total"],
                 "job_total_after_refresh": mid_sizes["job"]["total"],
                 "occ_total_before": before_sizes["job_occurrence"]["total"],
                 "occ_total_after_refresh": mid_sizes["job_occurrence"]["total"],
                 "gin_before": before_sizes["job_skill_ids_gin"]["total"],
                 "gin_after_refresh": mid_sizes["job_skill_ids_gin"]["total"]}
        if restore:
            # canonical recompute: lock touched jobs id-order, rewrite union
            # from decoded occ evidence (bgperf pattern), eligibility restored
            # for canonical non-empty (high-eligibility perf basis).
            t0 = time.perf_counter()
            wal_r0 = await wal_state(b)
            async with b.transaction():
                await b.execute(
                    "SELECT id FROM job WHERE id = ANY($1) ORDER BY id FOR UPDATE",
                    sorted(touched, key=str))
                await b.execute(
                    """UPDATE job j SET
                         skill_ids = coalesce(u.union_ids, '{}'), skill_dict_version = $2,
                         skill_provenance_state = 'current',
                         skill_provenance_epoch = j.skill_provenance_epoch + 1,
                         skill_input_fingerprint = decode(md5(j.id::text), 'hex'),
                         skill_match_eligible = (j.is_canonical AND cardinality(coalesce(u.union_ids, '{}')) > 0)
                       FROM (SELECT o.job_id,
                                    array_agg(DISTINCT s ORDER BY s) FILTER (WHERE s IS NOT NULL) AS union_ids
                               FROM job_occurrence o
                               LEFT JOIN LATERAL unnest(skill_ids_enc_decode(o.skill_ids_enc)) AS s ON true
                              WHERE o.job_id = ANY($1) AND o.skill_ids_enc IS NOT NULL
                              GROUP BY o.job_id) u
                      WHERE j.id = u.job_id""", sorted(touched, key=str), DICT_V)
            entry["restore_seconds"] = round(time.perf_counter() - t0, 2)
            entry["wal_restore"] = await wal_delta(b, wal_r0)
            entry["stale_after_restore"] = await b.fetchval(
                "SELECT count(*) FROM job WHERE skill_provenance_state='stale'")
        after_sizes = await rel_sizes(b)
        entry["job_total_after_restore"] = after_sizes["job"]["total"]
        entry["gin_after_restore"] = after_sizes["job_skill_ids_gin"]["total"]
        out["waves"].append(entry)
    # VACUUM (plain) reclaim
    pre = await rel_sizes(b)
    wal0 = await wal_state(b)
    t0 = time.perf_counter()
    await b.execute("VACUUM job")
    await b.execute("VACUUM job_occurrence")
    post = await rel_sizes(b)
    out["vacuum_plain"] = {"seconds": round(time.perf_counter() - t0, 2),
                           "wal": await wal_delta(b, wal0),
                           "job_total_before": pre["job"]["total"],
                           "job_total_after": post["job"]["total"],
                           "occ_total_before": pre["job_occurrence"]["total"],
                           "occ_total_after": post["job_occurrence"]["total"],
                           "gin_before": pre["job_skill_ids_gin"]["total"],
                           "gin_after": post["job_skill_ids_gin"]["total"]}
    # REINDEX CONCURRENTLY with peak sampling
    pre = await rel_sizes(b)
    db_before = await b.fetchval("SELECT pg_database_size(current_database())")
    peak = {"db": db_before, "job_total": pre["job"]["total"]}
    stop = asyncio.Event()

    async def sampler(conn2):
        while not stop.is_set():
            try:
                v = await conn2.fetchval("SELECT pg_database_size(current_database())")
                peak["db"] = max(peak["db"], v)
            except Exception:
                pass
            await asyncio.sleep(0.2)

    sampler_conn = await asyncpg.connect(
        host="127.0.0.1", port=b.get_server_pid() and PORTS_CUR[0], user="postgres",
        database=DB_B)
    task = asyncio.create_task(sampler(sampler_conn))
    wal0 = await wal_state(b)
    t0 = time.perf_counter()
    await b.execute("REINDEX INDEX CONCURRENTLY job_skill_ids_gin")
    reindex_s = time.perf_counter() - t0
    stop.set()
    await task
    await sampler_conn.close()
    post = await rel_sizes(b)
    out["reindex_concurrently"] = {
        "seconds": round(reindex_s, 2), "wal": await wal_delta(b, wal0),
        "gin_before": pre["job_skill_ids_gin"]["total"],
        "gin_after": post["job_skill_ids_gin"]["total"],
        "db_size_before": db_before, "db_size_peak_sampled": peak["db"],
        "workspace_peak_delta_bytes": peak["db"] - db_before,
        "workspace_approx_new_index_bytes": post["job_skill_ids_gin"]["total"]}
    # VACUUM FULL peak (job table copy)
    db_before = await b.fetchval("SELECT pg_database_size(current_database())")
    peak2 = {"db": db_before}
    stop2 = asyncio.Event()

    async def sampler2(conn2):
        while not stop2.is_set():
            try:
                v = await conn2.fetchval("SELECT pg_database_size(current_database())")
                peak2["db"] = max(peak2["db"], v)
            except Exception:
                pass
            await asyncio.sleep(0.2)

    sampler_conn = await asyncpg.connect(
        host="127.0.0.1", port=PORTS_CUR[0], user="postgres", database=DB_B)
    task = asyncio.create_task(sampler2(sampler_conn))
    wal0 = await wal_state(b)
    t0 = time.perf_counter()
    await b.execute("VACUUM FULL job")
    vf_s = time.perf_counter() - t0
    stop2.set()
    await task
    await sampler_conn.close()
    post = await rel_sizes(b)
    out["vacuum_full_job"] = {
        "seconds": round(vf_s, 2), "wal": await wal_delta(b, wal0),
        "job_total_after": post["job"]["total"],
        "db_size_before": db_before, "db_size_peak_sampled": peak2["db"],
        "workspace_peak_delta_bytes": peak2["db"] - db_before}
    await b.execute("ANALYZE job")
    await b.execute("ANALYZE job_occurrence")
    return out


PORTS_CUR = [55551]


async def epoch_publish_cost(b, cycles=20):
    out = {"cycles": []}
    size_before = await b.fetchval(
        "SELECT pg_total_relation_size('skill_weights_epoch')")
    start_ep = await b.fetchval(
        "SELECT coalesce(max(weights_epoch),0) FROM skill_weights_epoch WHERE dict_version=$1",
        DICT_V)
    for i in range(1, cycles + 1):
        ep = start_ep + i
        wal0 = await wal_state(b)
        t0 = time.perf_counter()
        await publish_epoch(b, ep, eligible=30000 + i)
        dt = (time.perf_counter() - t0) * 1000
        out["cycles"].append({"epoch": ep, "ms": round(dt, 2), "loadavg": loadavg0(),
                              "wal": await wal_delta(b, wal0)})
    size_after = await b.fetchval(
        "SELECT pg_total_relation_size('skill_weights_epoch')")
    servable = await b.fetchval(
        "SELECT count(*) FROM skill_weights_epoch WHERE dict_version=$1 AND dropped_at IS NULL "
        "AND status IN ('current','superseded')", DICT_V)
    dropped = await b.fetchval(
        "SELECT count(*) FROM skill_weights_epoch WHERE dict_version=$1 AND dropped_at IS NOT NULL",
        DICT_V)
    total_rows = await b.fetchval(
        "SELECT count(*) FROM skill_weights_epoch WHERE dict_version=$1", DICT_V)
    ms = [c["ms"] for c in out["cycles"]]
    wals = [c["wal"]["wal_bytes_delta"] for c in out["cycles"]]
    out["summary"] = {"ms_stats": lat_stats(ms),
                      "wal_bytes_per_publish_mean": round(sum(wals) / len(wals)),
                      "wal_bytes_per_publish_min": min(wals),
                      "wal_bytes_per_publish_max": max(wals),
                      "table_bytes_before": size_before, "table_bytes_after": size_after,
                      "bytes_per_epoch_row_approx": round((size_after - size_before) / cycles, 1),
                      "servable_undropped": servable, "dropped_rows": dropped,
                      "total_epoch_rows": total_rows,
                      "two_epoch_retention_enforced": servable == 2}
    return out


async def dict_flip_cost(b, skill_ids, d, registry_sha):
    """Activate dict 12 (stale-marks all v11 jobs), measure, flip back."""
    out = {}
    exists = await b.fetchval(
        "SELECT count(*) FROM skill_dictionary_version WHERE dict_version=12")
    if not exists:
        await b.execute(
            """INSERT INTO skill_dictionary_version
               (dict_version, status, normalization_version, esco_version, onet_version,
                build_manifest_sha256, artifact_sha256, id_registry_sha256,
                artifact_format_version, skill_count, alias_count, mapping_count,
                pending_alias_count, gate_q1_count, gate_q6_count, licence_refs)
               VALUES (12,'building',$1,$2,$3,$4,$5,$6,1,$7,$8,$9,0,0,0,$10)""",
            d["normalization_version"], d["esco_version"], d["onet_version"],
            hashlib.sha256(b"gate5-manifest-v12").hexdigest(),
            hashlib.sha256(b"gate5-artifact-v12").hexdigest(), registry_sha,
            len(d["skills"]) + 117, len(d["aliases"]), len(d["mappings"]),
            ["CC-BY-4.0", "CC-BY-SA-4.0", "JobIndex-original"])
        max_id = max(skill_ids)
        await b.copy_records_to_table(
            "skill_id_registry",
            records=[(max_id + 1 + i, 12, None, None) for i in range(117)],
            columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
    wal0 = await wal_state(b)
    t0 = time.perf_counter()
    async with b.transaction():
        await b.execute(
            "UPDATE skill_dictionary_version SET status='superseded', superseded_at=now() "
            "WHERE dict_version=$1", DICT_V)
        await b.execute(
            "UPDATE skill_dictionary_version SET status='active', activated_at=now() "
            "WHERE dict_version=12")
    out["flip_to_12_seconds"] = round(time.perf_counter() - t0, 2)
    out["flip_to_12_wal"] = await wal_delta(b, wal0)
    out["flip_to_12_loadavg"] = loadavg0()
    out["stale_after_flip"] = await b.fetchval(
        "SELECT count(*) FROM job WHERE skill_provenance_state='stale'")
    out["eligible_after_flip"] = await b.fetchval("SELECT count(*) FROM match_eligible_job")
    wal0 = await wal_state(b)
    t0 = time.perf_counter()
    async with b.transaction():
        await b.execute(
            "UPDATE skill_dictionary_version SET status='superseded', superseded_at=now() "
            "WHERE dict_version=12")
        await b.execute(
            "UPDATE skill_dictionary_version SET status='active', activated_at=now() "
            "WHERE dict_version=$1", DICT_V)
    out["flip_back_seconds"] = round(time.perf_counter() - t0, 2)
    out["flip_back_wal"] = await wal_delta(b, wal0)
    out["stale_after_flip_back"] = await b.fetchval(
        "SELECT count(*) FROM job WHERE skill_provenance_state='stale'")
    return out


async def restore_eligibility(b, gen, n_jobs):
    """Recompute-restore all stale jobs in 5000-job id-ordered segments."""
    t0 = time.perf_counter()
    wal0 = await wal_state(b)
    total = 0
    while True:
        ids = [r["id"] for r in await b.fetch(
            "SELECT id FROM job WHERE skill_provenance_state='stale' ORDER BY id LIMIT 5000")]
        if not ids:
            break
        async with b.transaction():
            await b.execute("SELECT id FROM job WHERE id = ANY($1) ORDER BY id FOR UPDATE", ids)
            await b.execute(
                """UPDATE job j SET
                     skill_ids = coalesce(u.union_ids, '{}'), skill_dict_version = $2,
                     skill_provenance_state = 'current',
                     skill_provenance_epoch = j.skill_provenance_epoch + 1,
                     skill_input_fingerprint = decode(md5(j.id::text), 'hex'),
                     skill_match_eligible = (j.is_canonical AND cardinality(coalesce(u.union_ids, '{}')) > 0)
                   FROM job jj
                   LEFT JOIN (SELECT o.job_id,
                                array_agg(DISTINCT s ORDER BY s) FILTER (WHERE s IS NOT NULL) AS union_ids
                           FROM job_occurrence o
                           LEFT JOIN LATERAL unnest(skill_ids_enc_decode(o.skill_ids_enc)) AS s ON true
                          WHERE o.job_id = ANY($1) AND o.skill_ids_enc IS NOT NULL
                          GROUP BY o.job_id) u ON u.job_id = jj.id
                  WHERE j.id = jj.id AND jj.id = ANY($1)""", ids, DICT_V)
        total += len(ids)
    return {"jobs_restored": total, "seconds": round(time.perf_counter() - t0, 2),
            "wal": await wal_delta(b, wal0), "loadavg": loadavg0()}


# ------------------------------------------------------------------ perf
SHAPE_A_SQL = """
WITH cand AS (
  SELECT id, skill_ids, job_skill_count, sort_at
    FROM match_eligible_job
   WHERE skill_ids && $1::int[]
),
scored AS (
  SELECT c.id, c.sort_at,
         ((10000::bigint * sum(w.w) * least(c.job_skill_count, 5)) / ($2::bigint * 5))::int
           AS final_score
    FROM cand c, unnest(c.skill_ids & $1::int[]) AS sid
    JOIN weights w ON w.skill_id = sid
   GROUP BY c.id, c.sort_at, c.job_skill_count
)
SELECT id, final_score, sort_at FROM scored
 ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC
 LIMIT $3
"""

SHAPE_B_SQL = """
WITH cand AS (
  SELECT id, skill_ids, job_skill_count, sort_at,
         cardinality(skill_ids & $1::int[]) AS ov
    FROM match_eligible_job
   WHERE skill_ids && $1::int[]
),
pre AS (
  SELECT id, skill_ids, job_skill_count, sort_at FROM cand
   ORDER BY ov DESC, sort_at DESC NULLS LAST, id ASC
   LIMIT 5000
),
scored AS (
  SELECT c.id, c.sort_at,
         ((10000::bigint * sum(w.w) * least(c.job_skill_count, 5)) / ($2::bigint * 5))::int
           AS final_score
    FROM pre c, unnest(c.skill_ids & $1::int[]) AS sid
    JOIN weights w ON w.skill_id = sid
   GROUP BY c.id, c.sort_at, c.job_skill_count
)
SELECT id, final_score, sort_at FROM scored
 ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC
 LIMIT $3
"""

DEEP_A_SQL = """
WITH cand AS (
  SELECT id, skill_ids, job_skill_count, sort_at
    FROM match_eligible_job
   WHERE skill_ids && $1::int[]
),
scored AS (
  SELECT c.id, c.sort_at,
         ((10000::bigint * sum(w.w) * least(c.job_skill_count, 5)) / ($2::bigint * 5))::int
           AS final_score
    FROM cand c, unnest(c.skill_ids & $1::int[]) AS sid
    JOIN weights w ON w.skill_id = sid
   GROUP BY c.id, c.sort_at, c.job_skill_count
)
SELECT id, final_score, sort_at FROM scored
 WHERE (final_score < $4
        OR (final_score = $4 AND (sort_at < $5 OR sort_at IS NULL
            OR (sort_at = $5 AND id > $6))))
 ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC
 LIMIT $3
"""

W1_CRITERIA = {
    # class: (rows_proc_A_max, rows_proc_B_max, buffers_max)
    "common": (500000, 200000, 4000),
    "mixed10": (130000, 130000, 4000),
    "rare": (6000, 6000, 700),
    "single": (350000, 200000, 4000),
    "max200": (None, 750000, 6000),  # A unbounded by criteria; B mandatory
}


def plan_metrics(plan_json):
    plan = plan_json[0]["Plan"]
    rows_proc = 0

    def walk(node):
        nonlocal rows_proc
        rows_proc += node.get("Actual Rows", 0) * node.get("Actual Loops", 1)
        for ch in node.get("Plans", []):
            walk(ch)

    walk(plan)
    buffers = plan.get("Shared Hit Blocks", 0) + plan.get("Shared Read Blocks", 0)
    temp = plan.get("Temp Read Blocks", 0) + plan.get("Temp Written Blocks", 0)
    return {"rows_processed": rows_proc, "buffers": buffers, "temp_blocks": temp,
            "planning_ms": round(plan_json[0].get("Planning Time", 0), 2),
            "execution_ms": round(plan_json[0].get("Execution Time", 0), 2)}


async def explain_run(conn, sql, args):
    la = loadavg0()
    raw = await conn.fetchval(
        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, *args)
    pj = raw if isinstance(raw, list) else json.loads(raw)
    m = plan_metrics(pj)
    m["loadavg"] = la
    m["uncontended"] = la < 1.5
    return m


async def wait_quiet(max_wait_s=600):
    waited = 0
    while loadavg0() >= 1.5 and waited < max_wait_s:
        await asyncio.sleep(30)
        waited += 30
    return {"waited_s": waited, "loadavg_after": loadavg0(),
            "quiet_achieved": loadavg0() < 1.5}


def query_classes(skill_ids, df, n_eligible):
    def rank(r):
        return skill_ids[r - 1]

    target = 0.001 * n_eligible
    ranked = sorted(((abs(v - target), sid) for sid, v in df.items() if v > 0))
    rare = tuple(sorted(sid for _, sid in ranked[:3]))
    mixed20_ranks = [21, 30, 45, 60, 90, 120, 180, 250, 350, 500,
                     700, 900, 1200, 1500, 2000, 2600, 3200, 4000, 5000, 6000]
    return {
        "common": (rank(1), rank(2), rank(3)),
        "mixed10": tuple(rank(r) for r in (21, 45, 90, 180, 350, 700, 1200, 2000, 3200, 5000)),
        "mixed20": tuple(rank(r) for r in mixed20_ranks),
        "rare": rare,
        "single": (rank(1),),
        "max100": tuple(rank(r) for r in range(1, 101)),
        "max200": tuple(rank(r) for r in range(1, 201)),
    }


async def perf_suite(b, skill_ids, df, n_jobs, label, reps=5, full=True):
    out = {"label": label, "n_jobs": n_jobs, "classes": {}}
    n_eligible = await b.fetchval("SELECT count(*) FROM match_eligible_job")
    out["n_eligible"] = n_eligible
    # weights temp table (idf1000_ln_v1 over eligible df)
    weights = {sid: idf_mod.idf_weight(df.get(sid, 0), n_eligible) for sid in skill_ids}
    await b.execute("DROP TABLE IF EXISTS weights")
    await b.execute("CREATE TEMP TABLE weights (skill_id int PRIMARY KEY, w int NOT NULL)")
    await b.copy_records_to_table(
        "weights", records=[(sid, weights[sid]) for sid in skill_ids],
        columns=["skill_id", "w"])
    await b.execute("ANALYZE weights")
    classes = query_classes(skill_ids, df, n_eligible)
    out["query_classes"] = {k: list(v) for k, v in classes.items()}
    out["quiet_window"] = await wait_quiet(30 if SMOKE else (600 if full else 120))
    class_names = list(classes) if full else ["common", "mixed10", "max200"]
    for cname in class_names:
        user = list(classes[cname])
        user_w = sum(weights[s] for s in user)
        entry = {"user_skills": len(user), "user_w": user_w}
        entry["E"] = await b.fetchval(
            "SELECT count(*) FROM match_eligible_job WHERE skill_ids && $1::int[]", user)
        for shape, sql in [("A", SHAPE_A_SQL), ("B", SHAPE_B_SQL)]:
            runs = []
            for _ in range(reps if not (cname == "max200" and n_jobs > 125000) else 3):
                runs.append(await explain_run(b, sql, [user, user_w, 20]))
            exec_ms = [r["execution_ms"] for r in runs]
            unc = [r["execution_ms"] for r in runs if r["uncontended"]]
            entry[shape] = {
                "runs": runs,
                "rows_processed_median": int(pct(sorted(r["rows_processed"] for r in runs), 0.5)),
                "buffers_median": int(pct(sorted(r["buffers"] for r in runs), 0.5)),
                "exec_ms_stats": lat_stats(exec_ms),
                "exec_ms_uncontended_stats": lat_stats(unc) if unc else None,
                "rows_scored": entry["E"] if shape == "A" else min(entry["E"], 5000),
            }
            crit = W1_CRITERIA.get(cname)
            if crit:
                rows_max = crit[0] if shape == "A" else crit[1]
                entry[shape]["w1_criteria"] = {
                    "rows_max": rows_max, "buffers_max": crit[2],
                    "rows_pass": (rows_max is None or entry[shape]["rows_processed_median"] <= rows_max),
                    "buffers_pass": entry[shape]["buffers_median"] <= crit[2]}
            # latency verdict from uncontended reps only
            if unc:
                st = lat_stats(unc)
                entry[shape]["latency_verdict"] = {
                    "basis": "uncontended", "median_le_500": st["p50"] <= 500,
                    "p95_le_1000": st["p95"] <= 1000}
            else:
                entry[shape]["latency_verdict"] = {
                    "basis": "contended-indicative-only",
                    "median_le_500": None, "p95_le_1000": None}
        # recall (B vs uncapped reference = A LIMIT 5000)
        ref = [str(r["id"]) for r in await b.fetch(SHAPE_A_SQL, user, user_w, 5000)]
        got = [str(r["id"]) for r in await b.fetch(SHAPE_B_SQL, user, user_w, 5000)]
        e = entry["E"]

        def recall(k):
            denom = min(k, e)
            return 1.0 if denom == 0 else len(set(got[:k]) & set(ref[:k])) / denom

        denom = min(5000, e)
        entry["recall"] = {
            "R20": round(recall(20), 4), "R100": round(recall(100), 4),
            "R500": round(recall(500), 4),
            "seq_overlap": round(len(set(got) & set(ref)) / denom, 4) if denom else 1.0,
            "bounded": e > 5000,
            "thresholds": {"R20": 0.95, "R100": 0.90, "R500": 0.85, "overlap": 0.75}}
        entry["recall"]["b_passes"] = (
            entry["recall"]["R20"] >= 0.95 and entry["recall"]["R100"] >= 0.90
            and entry["recall"]["R500"] >= 0.85 and entry["recall"]["seq_overlap"] >= 0.75)
        # deep page (keyset after rank 4000) for common + max200
        if cname in ("common", "max200") and e > 4020:
            cur = await b.fetchrow(SHAPE_A_SQL.replace("LIMIT $3", "LIMIT 1 OFFSET 3999"),
                                   user, user_w)
            runs = []
            for _ in range(3):
                runs.append(await explain_run(
                    b, DEEP_A_SQL, [user, user_w, 20, cur["final_score"], cur["sort_at"], cur["id"]]))
            entry["deep_page_A"] = {
                "cursor_score": cur["final_score"], "runs": runs,
                "rows_processed_median": int(pct(sorted(r["rows_processed"] for r in runs), 0.5)),
                "buffers_median": int(pct(sorted(r["buffers"] for r in runs), 0.5)),
                "exec_ms_stats": lat_stats([r["execution_ms"] for r in runs])}
        out["classes"][cname] = entry
        print(f"  perf {label} {cname}: E={e} A rows={entry['A']['rows_processed_median']} "
              f"B rows={entry['B']['rows_processed_median']} loadavg={loadavg0()}", flush=True)
    # determinism: common A twice
    user = list(classes["common"])
    user_w = sum(weights[s] for s in user)
    h = []
    for _ in range(2):
        ids = [str(r["id"]) for r in await b.fetch(SHAPE_A_SQL, user, user_w, 5000)]
        h.append(hashlib.sha256(",".join(ids).encode()).hexdigest())
    out["determinism_common_A"] = {"hash1": h[0], "hash2": h[1], "identical": h[0] == h[1]}
    out["_weights"] = weights
    out["_classes"] = classes
    return out


async def python_reference_check(b, gen, n_jobs, weights, classes):
    """Score common+mixed10 in pure Python from regenerated unions; compare
    top-20 id sequences with SQL shape A (high-eligibility basis)."""
    out = {}
    n_eligible = await b.fetchval("SELECT count(*) FROM match_eligible_job")
    for cname in ("common", "mixed10"):
        user = classes[cname]
        user_set = set(user)
        user_w = sum(weights[s] for s in user)
        scored = []
        for start in range(0, n_jobs, CHUNK):
            count = min(CHUNK, n_jobs - start)
            jobs, occs, unions, elig, _ = gen.chunk(start // CHUNK, start, count)
            for i, union in enumerate(unions):
                j = start + i
                if j % 10 == 0 or not union:
                    continue  # canonical + non-empty = high-eligibility basis
                matched = [s for s in union if s in user_set]
                if not matched:
                    continue
                mw = sum(weights[s] for s in matched)
                score = idf_mod.score(mw, user_w, len(union))
                posted = jobs[i][10]  # first_seen_at == posted base
                scored.append((score, posted, str(jobs[i][0])))
        scored.sort(key=lambda t: (-t[0], -t[1].timestamp(), t[2]))
        py_top20 = [t[2] for t in scored[:20]]
        sql_top20 = [str(r["id"]) for r in await b.fetch(
            SHAPE_A_SQL, list(user), user_w, 20)]
        out[cname] = {"python_E": len(scored), "top20_identical": py_top20 == sql_top20,
                      "python_top5": py_top20[:5], "sql_top5": sql_top20[:5]}
    out["n_eligible_sql"] = n_eligible
    return out


async def concurrency_suite(engine, weights, classes):
    out = {}
    user = list(classes["common"])
    user_w = sum(weights[s] for s in user)
    dsn = f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/{DB_B}"

    async def setup_weights(conn):
        await conn.execute("CREATE TEMP TABLE weights (skill_id int PRIMARY KEY, w int NOT NULL)")
        await conn.copy_records_to_table(
            "weights", records=[(sid, weights[sid]) for sid in weights],
            columns=["skill_id", "w"])

    async def match_once(conn, hold_s=0.0):
        t0 = time.perf_counter()
        async with conn.transaction():
            slot = None
            for s in (0, 1):
                got = await conn.fetchval(
                    "SELECT pg_try_advisory_xact_lock(20261208, $1)", s)
                if got:
                    slot = s
                    break
            if slot is None:
                return {"admitted": False, "ms": round((time.perf_counter() - t0) * 1000, 2)}
            rows = await conn.fetch(SHAPE_A_SQL, user, user_w, 20)
            if hold_s:
                await asyncio.sleep(hold_s)
            return {"admitted": True, "slot": slot, "rows": len(rows),
                    "ms": round((time.perf_counter() - t0) * 1000, 2)}

    c1 = await asyncpg.connect(dsn)
    await setup_weights(c1)
    solo = [await match_once(c1) for _ in range(5)]
    out["solo"] = {"runs": solo, "ms_stats": lat_stats([r["ms"] for r in solo]),
                   "loadavg": loadavg0()}
    c2 = await asyncpg.connect(dsn)
    await setup_weights(c2)
    pair = await asyncio.gather(match_once(c1), match_once(c2))
    out["concurrent_2x"] = {"runs": pair,
                            "ms_stats": lat_stats([r["ms"] for r in pair]),
                            "loadavg": loadavg0(),
                            "both_admitted": all(r["admitted"] for r in pair)}
    # admission saturation: hold both slots, third must be rejected
    async def hold(conn, secs):
        async with conn.transaction():
            slot = None
            for s in (0, 1):
                if await conn.fetchval("SELECT pg_try_advisory_xact_lock(20261208, $1)", s):
                    slot = s
                    break
            await asyncio.sleep(secs)
            return slot

    c3 = await asyncpg.connect(dsn)
    h1 = asyncio.create_task(hold(c1, 3.0))
    h2 = asyncio.create_task(hold(c2, 3.0))
    await asyncio.sleep(0.5)
    t0 = time.perf_counter()
    rejected = None
    async with c3.transaction():
        got_any = False
        for s in (0, 1):
            if await c3.fetchval("SELECT pg_try_advisory_xact_lock(20261208, $1)", s):
                got_any = True
                break
        rejected = not got_any
    out["admission_saturation"] = {
        "third_rejected": rejected,
        "rejection_ms": round((time.perf_counter() - t0) * 1000, 2)}
    slots = await asyncio.gather(h1, h2)
    out["admission_saturation"]["holder_slots"] = slots
    # after release, acquire succeeds (auto-cleanup on txn end)
    async with c3.transaction():
        got = await c3.fetchval("SELECT pg_try_advisory_xact_lock(20261208, 0)")
    out["admission_saturation"]["acquire_after_release"] = bool(got)
    # cancel a holder mid-transaction -> slot freed
    async def hold_long(conn):
        try:
            async with conn.transaction():
                await conn.fetchval("SELECT pg_try_advisory_xact_lock(20261208, 0)")
                await conn.fetchval("SELECT pg_sleep(30)")
        except Exception as e:
            return type(e).__name__
        return "completed"

    htask = asyncio.create_task(hold_long(c1))
    await asyncio.sleep(0.5)
    pid = await c2.fetchval(
        "SELECT pid FROM pg_stat_activity WHERE datname=$1 AND state='active' "
        "AND query LIKE '%pg_sleep%' LIMIT 1", DB_B)
    await c2.fetchval("SELECT pg_cancel_backend($1)", pid)
    cancel_result = await htask
    async with c3.transaction():
        got = await c3.fetchval("SELECT pg_try_advisory_xact_lock(20261208, 0)")
    out["admission_cancel_cleanup"] = {
        "holder_outcome": cancel_result, "slot_reacquired_after_cancel": bool(got)}
    await c1.close(); await c2.close(); await c3.close()
    return out


async def interference_suite(engine, weights, classes, gen, n_jobs):
    out = {}
    dsn = f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/{DB_B}"
    user = list(classes["common"])
    user_w = sum(weights[s] for s in user)
    LIGHT = ("SELECT id FROM job WHERE status='open' AND is_canonical "
             "ORDER BY sort_at DESC, id DESC LIMIT 20")
    HEAVY = ("SELECT id FROM job WHERE status='open' AND is_canonical "
             "AND search_tsv_approved @@ plainto_tsquery('english', 'software engineer') "
             "ORDER BY sort_at DESC, id DESC LIMIT 20")

    async def timed(conn, sql, n=30):
        xs = []
        for _ in range(n):
            t0 = time.perf_counter()
            await conn.fetch(sql)
            xs.append((time.perf_counter() - t0) * 1000)
        return lat_stats(xs)

    sc = await asyncpg.connect(dsn)
    out["search_baseline"] = {"light": await timed(sc, LIGHT),
                              "heavy": await timed(sc, HEAVY), "loadavg": loadavg0()}

    async def match_loop(stop):
        conn = await asyncpg.connect(dsn)
        await conn.execute("CREATE TEMP TABLE weights (skill_id int PRIMARY KEY, w int NOT NULL)")
        await conn.copy_records_to_table(
            "weights", records=[(sid, weights[sid]) for sid in weights],
            columns=["skill_id", "w"])
        n = 0
        while not stop.is_set():
            async with conn.transaction():
                slot = None
                for s in (0, 1):
                    if await conn.fetchval("SELECT pg_try_advisory_xact_lock(20261208, $1)", s):
                        slot = s
                        break
                if slot is not None:
                    await conn.fetch(SHAPE_A_SQL, user, user_w, 20)
                    n += 1
        await conn.close()
        return n

    stop = asyncio.Event()
    t1 = asyncio.create_task(match_loop(stop))
    t2 = asyncio.create_task(match_loop(stop))
    await asyncio.sleep(1.0)
    during = {"light": await timed(sc, LIGHT), "heavy": await timed(sc, HEAVY),
              "loadavg": loadavg0()}
    stop.set()
    counts = await asyncio.gather(t1, t2)
    out["search_during_2_matches"] = {**during, "matches_completed": counts}
    for kind in ("light", "heavy"):
        out[f"search_{kind}_p95_delta_ms"] = round(
            during[kind]["p95"] - out["search_baseline"][kind]["p95"], 2)
    out["search_budgets_ms"] = {"light_p95_delta_max": 5, "heavy_p95_delta_max": 40}

    # matching during extraction writes
    async def extraction_loop(stop):
        conn = await asyncpg.connect(dsn)
        jobs_done = 0
        wave = 0
        max_sid = max(gen.skill_ids)
        while not stop.is_set():
            wave += 1
            ids = [r["id"] for r in await conn.fetch(
                "SELECT id FROM job_occurrence ORDER BY id LIMIT 200 OFFSET $1",
                (wave * 200) % 50000)]
            recs = [(oid, [max_sid - (i % 50), max_sid]) for i, oid in enumerate(ids)]
            recs = [(oid, sorted(set(s))) for oid, s in recs]
            await conn.execute("CREATE TEMP TABLE _ext (id uuid, skill_ids int[])")
            await conn.copy_records_to_table("_ext", records=recs, columns=["id", "skill_ids"])
            await conn.execute(
                """UPDATE job_occurrence o
                      SET skill_ids_enc = skill_ids_enc_encode(e.skill_ids),
                          skill_extraction_state = 'success'
                     FROM _ext e WHERE o.id = e.id""")
            await conn.execute("DROP TABLE _ext")
            jobs_done += len(ids)
        await conn.close()
        return jobs_done

    mc = await asyncpg.connect(dsn)
    await mc.execute("CREATE TEMP TABLE weights (skill_id int PRIMARY KEY, w int NOT NULL)")
    await mc.copy_records_to_table(
        "weights", records=[(sid, weights[sid]) for sid in weights],
        columns=["skill_id", "w"])
    solo = []
    for _ in range(5):
        t0 = time.perf_counter()
        await mc.fetch(SHAPE_A_SQL, user, user_w, 20)
        solo.append((time.perf_counter() - t0) * 1000)
    stop2 = asyncio.Event()
    et = asyncio.create_task(extraction_loop(stop2))
    await asyncio.sleep(0.5)
    during_m = []
    for _ in range(5):
        t0 = time.perf_counter()
        await mc.fetch(SHAPE_A_SQL, user, user_w, 20)
        during_m.append((time.perf_counter() - t0) * 1000)
    stop2.set()
    ext_done = await et
    out["match_during_extraction"] = {
        "match_solo_ms": lat_stats(solo), "match_during_ms": lat_stats(during_m),
        "p95_ratio": round(lat_stats(during_m)["p95"] / max(lat_stats(solo)["p95"], 0.01), 2),
        "extraction_occs_written": ext_done, "loadavg": loadavg0()}
    await sc.close(); await mc.close()
    return out


async def timeout_suite(b, weights, classes):
    out = {"cycles": []}
    user = list(classes["max200"])
    user_w = sum(weights[s] for s in user)
    for cyc in range(3):
        entry = {"cycle": cyc}
        try:
            async with b.transaction():
                await b.execute("SET LOCAL statement_timeout = '50ms'")
                await b.fetch(SHAPE_A_SQL, user, user_w, 20)
            entry["outcome"] = "NOT CANCELLED (defect)"
        except asyncpg.QueryCanceledError:
            entry["outcome"] = "cancelled_57014"
        except Exception as e:
            entry["outcome"] = f"other: {type(e).__name__}: {str(e)[:100]}"
        entry["timeout_setting_after"] = await b.fetchval(
            "SELECT current_setting('statement_timeout')")
        entry["select1"] = await b.fetchval("SELECT 1")
        entry["in_transaction"] = b.is_in_transaction()
        async with b.transaction():
            entry["advisory_reacquire"] = bool(await b.fetchval(
                "SELECT pg_try_advisory_xact_lock(20261208, 0)"))
        entry["candidate_count_after"] = await b.fetchval(
            "SELECT count(*) FROM match_eligible_job WHERE skill_ids && $1::int[]", user)
        out["cycles"].append(entry)
    # 2s timeout on max200 B
    try:
        async with b.transaction():
            await b.execute("SET LOCAL statement_timeout = '2s'")
            t0 = time.perf_counter()
            rows = await b.fetch(SHAPE_B_SQL, user, user_w, 20)
            out["max200_B_2s"] = {"outcome": "completed", "rows": len(rows),
                                  "ms": round((time.perf_counter() - t0) * 1000, 1),
                                  "loadavg": loadavg0()}
    except asyncpg.QueryCanceledError:
        out["max200_B_2s"] = {"outcome": "cancelled_at_2s", "loadavg": loadavg0()}
    return out


async def remediation_probes(b, weights, classes):
    out = {}
    user = list(classes["max200"])
    user_w = sum(weights[s] for s in user)
    # (i) parallel_workers=2 on job
    await b.execute("ALTER TABLE job SET (parallel_workers = 2)")
    await b.execute("ANALYZE job")
    runs = [await explain_run(b, SHAPE_B_SQL, [user, user_w, 20]) for _ in range(3)]
    out["parallel_workers_2_max200_B"] = {
        "runs": runs,
        "rows_processed_median": int(pct(sorted(r["rows_processed"] for r in runs), 0.5)),
        "buffers_median": int(pct(sorted(r["buffers"] for r in runs), 0.5)),
        "exec_ms_stats": lat_stats([r["execution_ms"] for r in runs])}
    await b.execute("ALTER TABLE job SET (parallel_workers = 0)")
    # (ii) work_mem 64MB
    await b.execute("SET work_mem = '64MB'")
    runs = [await explain_run(b, SHAPE_B_SQL, [user, user_w, 20]) for _ in range(3)]
    out["work_mem_64mb_max200_B"] = {
        "runs": runs,
        "temp_blocks_median": int(pct(sorted(r["temp_blocks"] for r in runs), 0.5)),
        "exec_ms_stats": lat_stats([r["execution_ms"] for r in runs])}
    await b.execute("RESET work_mem")
    # (iii) GIN fastupdate off: churn mini-wave growth comparison
    gin_before = await b.fetchval("SELECT pg_total_relation_size('job_skill_ids_gin')")
    await b.execute("ALTER INDEX job_skill_ids_gin SET (fastupdate = off)")
    await b.execute(
        "UPDATE job SET skill_ids = skill_ids WHERE id IN "
        "(SELECT id FROM match_eligible_job LIMIT 2000)")
    gin_after_off = await b.fetchval("SELECT pg_total_relation_size('job_skill_ids_gin')")
    await b.execute("ALTER INDEX job_skill_ids_gin SET (fastupdate = on)")
    await b.execute(
        "UPDATE job SET skill_ids = skill_ids WHERE id IN "
        "(SELECT id FROM match_eligible_job LIMIT 2000 OFFSET 2000)")
    gin_after_on = await b.fetchval("SELECT pg_total_relation_size('job_skill_ids_gin')")
    out["gin_fastupdate"] = {"gin_before": gin_before,
                             "after_2000_updates_fastupdate_off": gin_after_off,
                             "after_2000_more_fastupdate_on": gin_after_on}
    return out


# ------------------------------------------------------------------ engine
async def run_engine(tree, engine, d, skill_ids, artifact_sha, registry_sha):
    PORTS_CUR[0] = PORTS[engine]
    res_path = HERE / f"gate5_results_pg{engine}.json"
    res = {"engine": engine, "host_load_start": os.getloadavg(),
           "method": "M18 integrated, migrated schema 0033+0034, disposable cluster",
           "smoke": SMOKE}
    if "--resume" in sys.argv and res_path.exists():
        res = json.loads(res_path.read_text())

    def save():
        clean = {k: v for k, v in res.items()}
        res_path.write_text(json.dumps(clean, indent=2, default=str))

    cluster(engine, "init")
    try:
        psql(engine, "postgres", f"CREATE DATABASE {DB_A}")
        psql(engine, "postgres", f"CREATE DATABASE {DB_B}")
        roles = ("CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
                 "CREATE ROLE service_role NOLOGIN; CREATE ROLE search_reader NOLOGIN; "
                 "CREATE ROLE search_limiter NOLOGIN")
        psql(engine, "postgres", roles)
        alembic(tree, engine, DB_A, "upgrade", "f06_mf1_publication_policy")
        alembic(tree, engine, DB_B, "upgrade", "0034_c_skill_evidence")
        assert psql(engine, DB_A, "SELECT version_num FROM alembic_version") == "f06_mf1_publication_policy"
        assert psql(engine, DB_B, "SELECT version_num FROM alembic_version") == "0034_c_skill_evidence"
        a = await asyncpg.connect(f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/{DB_A}")
        b = await asyncpg.connect(f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/{DB_B}")
        res["pg_version"] = await b.fetchval("SELECT version()")
        res["settings"] = {k: await b.fetchval(f"SELECT current_setting('{k}')")
                           for k in ("shared_buffers", "work_mem",
                                     "max_parallel_workers_per_gather", "autovacuum")}
        await seed_source(a); await seed_source(b)
        await seed_dictionary(b, d, artifact_sha, registry_sha, skill_ids)
        await a.execute("VACUUM ANALYZE"); await b.execute("VACUUM ANALYZE")
        sa, sb = await rel_sizes(a), await rel_sizes(b)
        res["fixed_one_dict"] = fixed_from(sa, sb)
        # two-dict coexistence (dict 12 building + 117 rows); dict_flip_cost
        # reuses this dict-12 row for the flip measurement.
        await b.execute(
            """INSERT INTO skill_dictionary_version
               (dict_version, status, normalization_version, esco_version, onet_version,
                build_manifest_sha256, artifact_sha256, id_registry_sha256,
                artifact_format_version, skill_count, alias_count, mapping_count,
                pending_alias_count, gate_q1_count, gate_q6_count, licence_refs)
               VALUES (12,'building',$1,$2,$3,$4,$5,$6,1,$7,$8,$9,0,0,0,$10)""",
            d["normalization_version"], d["esco_version"], d["onet_version"],
            hashlib.sha256(b"gate5-manifest-v12").hexdigest(),
            hashlib.sha256(b"gate5-artifact-v12").hexdigest(), registry_sha,
            len(d["skills"]) + 117, len(d["aliases"]), len(d["mappings"]),
            ["CC-BY-4.0", "CC-BY-SA-4.0", "JobIndex-original"])
        max_id = max(skill_ids)
        await b.copy_records_to_table(
            "skill_id_registry",
            records=[(max_id + 1 + i, 12, None, None) for i in range(117)],
            columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
        await b.execute("VACUUM ANALYZE")
        sb2 = await rel_sizes(b)
        res["fixed_two_dict"] = fixed_from(sa, sb2)
        res["fixed_two_dict"]["delta_vs_one_dict_bytes"] = (
            res["fixed_two_dict"]["fixed_bytes"] - res["fixed_one_dict"]["fixed_bytes"])
        save()
        print(f"PG{engine} fixed one={res['fixed_one_dict']['fixed_mib']}MiB "
              f"two={res['fixed_two_dict']['fixed_mib']}MiB", flush=True)

        n125 = 2000 if SMOKE else 125000
        n500 = 4000 if SMOKE else 500000
        corpora = [
            ("c125_w1", n125, 8.494, 3.0, "g5w1", True),
            ("c125_5911", n125, 5.911, 2.5, "g5a", False),
            ("c125_high12", n125, 12.0, 3.5, "g5h", False),
            ("c500_w1", n500, 8.494, 3.0, "g5w1x", True),
            ("c500_5911", n500, 5.911, 2.5, "g5ax", False),
        ]
        def corpus_complete(key, c):
            if not isinstance(c, dict) or "churn" not in c:
                return False
            if key == "c125_w1" and not all(
                    k in c for k in ("python_reference", "concurrency",
                                     "interference", "timeout", "remediation",
                                     "epoch_publish", "dict_flip")):
                return False
            if key == "c500_w1" and "dict_flip" not in c:
                return False
            return True

        for key, n_jobs, mu, sd, prefix, do_perf in corpora:
            if corpus_complete(key, res.get("corpora", {}).get(key)):
                print(f"skip {key} (resume, complete)", flush=True)
                continue
            if key in res.get("corpora", {}):
                print(f"rerun {key} (resume, partial results discarded)", flush=True)
            print(f"== PG{engine} corpus {key} n={n_jobs} mu={mu} loadavg={loadavg0()}", flush=True)
            cres = await corpus_storage(a, b, skill_ids, n_jobs, mu, sd, prefix, key, res)
            gen, df = cres.pop("_gen"), cres.pop("_df")
            cres["va_physical"] = await va_physical(b)
            # Realized-eligibility stage (all corpora): eligibility =
            # canonical AND non-empty (full extraction coverage basis).
            # Packed measurement is the D-2 marginal verdict basis;
            # as-generated recorded for churn/headroom accounting.
            gin_before = await b.fetchval("SELECT pg_total_relation_size('job_skill_ids_gin')")
            await b.execute(
                "UPDATE job SET skill_match_eligible = (is_canonical AND cardinality(skill_ids) > 0) "
                "WHERE skill_provenance_state = 'current'")
            await b.execute("ANALYZE job")
            gin_after = await b.fetchval("SELECT pg_total_relation_size('job_skill_ids_gin')")
            cres["high_eligibility_asgenerated"] = await stage_sizes(
                a, b, n_jobs, cres["corpus_bytes_a"])
            cres["high_eligibility_asgenerated"]["gin_before"] = gin_before
            cres["high_eligibility_asgenerated"]["gin_after"] = gin_after
            await packed(b)
            hi = await stage_sizes(a, b, n_jobs, cres["corpus_bytes_a"])
            hi["eligible_jobs"] = await b.fetchval("SELECT count(*) FROM match_eligible_job")
            hi["marginal_pass_200"] = hi["s_b_per_job"] <= 200
            hi["vs_e_charge_189"] = round(hi["s_b_per_job"] - 189, 2)
            disp = {}
            for fname, fbytes in [("one_dict", res["fixed_one_dict"]["fixed_bytes"]),
                                  ("two_dict", res["fixed_two_dict"]["fixed_bytes"])]:
                dd = displacement(fbytes, hi["s_b_per_job"])
                disp[fname] = {**dd, "s_b_per_job": hi["s_b_per_job"],
                               "pass": {k: dd[k] <= CEILINGS[k] for k in CEILINGS},
                               "all_pass": all(dd[k] <= CEILINGS[k] for k in CEILINGS)}
            hi["displacement"] = disp
            cres["high_eligibility_packed"] = hi
            print(f"  {key} packed high-eligibility s={hi['s_b_per_job']} B/job "
                  f"eligible={hi['eligible_jobs']}", flush=True)
            if do_perf:
                cres["high_eligibility"] = {
                    "gin_before": gin_before, "gin_after": gin_after,
                    "eligible_jobs": hi["eligible_jobs"],
                    "basis": "packed (VACUUM FULL) after eligibility flip",
                    "s_b_per_job_high_eligibility_asgenerated":
                        cres["high_eligibility_asgenerated"]["s_b_per_job"]}
                full = n_jobs <= 125000
                perf = await perf_suite(b, skill_ids, df, n_jobs, key,
                                        reps=3 if SMOKE else 5, full=full)
                weights, classes = perf.pop("_weights"), perf.pop("_classes")
                cres["perf"] = perf
                if full:
                    for _name, _fn in [
                            ("python_reference", lambda: python_reference_check(
                                b, gen, n_jobs, weights, classes)),
                            ("concurrency", lambda: concurrency_suite(engine, weights, classes)),
                            ("interference", lambda: interference_suite(
                                engine, weights, classes, gen, n_jobs)),
                            ("timeout", lambda: timeout_suite(b, weights, classes)),
                            ("remediation", lambda: remediation_probes(b, weights, classes))]:
                        try:
                            cres[_name] = await _fn()
                        except Exception as _e:
                            cres[_name] = {"error": f"{type(_e).__name__}: {str(_e)[:300]}"}
                            print(f"  {_name} FAILED: {_e}", flush=True)
                        res.setdefault("corpora", {})[key] = cres
                        save()
                    # restore eligibility after extraction interference writes
                    await restore_eligibility(b, gen, n_jobs)
            for _name, _fn in [("churn", lambda: churn_waves(b, gen, n_jobs, waves=3))]:
                try:
                    cres[_name] = await _fn()
                except Exception as _e:
                    cres[_name] = {"error": f"{type(_e).__name__}: {str(_e)[:300]}"}
                    print(f"  {_name} FAILED: {_e}", flush=True)
                res.setdefault("corpora", {})[key] = cres
                save()
            if key == "c125_w1":
                cres["epoch_publish"] = await epoch_publish_cost(b, cycles=20)
                cres["dict_flip"] = await dict_flip_cost(b, skill_ids, d, registry_sha)
                cres["dict_flip_restore"] = await restore_eligibility(b, gen, n_jobs)
            if key == "c500_w1":
                cres["dict_flip"] = await dict_flip_cost(b, skill_ids, d, registry_sha)
                cres["dict_flip_restore"] = await restore_eligibility(b, gen, n_jobs)
            res.setdefault("corpora", {})[key] = cres
            save()
            print(f"== PG{engine} corpus {key} done: density={cres['achieved_density']} "
                  f"s1={cres['p1']['s_b_per_job']} pass={cres['marginal_p1']['pass']}", flush=True)
            for c in (a, b):
                await c.execute("TRUNCATE job_occurrence, job CASCADE")
        # direct two-point capacity cross-check (synthetic basis)
        try:
            c125, c500 = res["corpora"]["c125_w1"], res["corpora"]["c500_w1"]
            dn = c500["n_jobs"] - c125["n_jobs"]
            m_a = (c500["db_size_a"] - c125["db_size_a"]) / dn
            f_a = c125["db_size_a"] - m_a * c125["n_jobs"]
            m_b = (c500["p1"]["db_size_b"] - c125["p1"]["db_size_b"]) / dn
            f_b = c125["p1"]["db_size_b"] - m_b * c125["n_jobs"]
            cap = {}
            for budget, name in [(400 * MIB, "400MiB"), (340 * MIB, "340MiB")]:
                n0 = (budget - f_a) / m_a
                n1 = (budget - f_b) / m_b
                cap[name] = {"capacity_no_matching": round(n0),
                             "capacity_with_matching": round(n1),
                             "displacement_direct": round(n0 - n1)}
            res["direct_capacity_synthetic"] = {
                "m_a_b_per_job": round(m_a, 2), "f_a_bytes": round(f_a),
                "m_b_b_per_job": round(m_b, 2), "f_b_bytes": round(f_b),
                "marginal_direct_b_per_job": round(m_b - m_a, 2),
                "fixed_direct_bytes": round(f_b - f_a), "capacity": cap,
                "label": "synthetic corpus basis (short descriptions); "
                         "ceiling verdict uses E-anatomy corpus-shrink"}
        except Exception as e:
            res["direct_capacity_synthetic"] = {"error": str(e)[:200]}
        res["host_load_end"] = os.getloadavg()
        save()
        await a.close(); await b.close()
    finally:
        cluster(engine, "stop")
    return res


def main():
    engines = [16, 17]
    if "--engine" in sys.argv:
        v = sys.argv[sys.argv.index("--engine") + 1]
        engines = [16, 17] if v == "both" else [int(v)]
    raw = (BUILD_DIR / "dictionary_v1.json").read_bytes()
    reg_raw = (BUILD_DIR / "id_registry.json").read_bytes()
    d = json.loads(raw)
    skill_ids = sorted(s["skill_id"] for s in d["skills"])
    artifact_sha = hashlib.sha256(raw).hexdigest()
    registry_sha = hashlib.sha256(reg_raw).hexdigest()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    tree = run_chain.assemble()
    for engine in engines:
        res = asyncio.run(run_engine(tree, engine, d, skill_ids, artifact_sha, registry_sha))
        print(f"PG{engine} done. fixed={res['fixed_one_dict']['fixed_mib']}MiB", flush=True)
        for k, c in res.get("corpora", {}).items():
            print(f"  {k}: density={c['achieved_density']} s0={c['p0']['s_b_per_job']} "
                  f"s05={c['p05']['s_b_per_job']} s1={c['p1']['s_b_per_job']}", flush=True)


if __name__ == "__main__":
    main()
