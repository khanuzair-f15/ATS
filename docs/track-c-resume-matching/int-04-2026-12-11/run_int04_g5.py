"""INT-04 RM-C-G5-01 evidence harness (EVIDENCE ONLY, no adoption).

Measures candidate generation on the integrated tree (migrations to
0049_c_epoch_manager) over the Gate 5 W1 corpus basis (125K jobs,
mu 8.494/sd 3.0, same CorpusGen/seed as run_gate5 c125_w1):

  VIEW47   as-migrated serving path: match_candidate_job
           security_barrier view (migration 0049) + service _ELIGIBLE
           predicates (self-canonical widened, dict pin).
  DIRECT   Gate 5 V2: same predicates inlined on the job table.
  NARROW   V2+V4 move prototype (disposable only): eligible-only
           narrow candidate table + GIN, per Gate 5 supplement
           cand_narrow DDL adapted to the 0048/0049 eligibility set.

Shapes A (exact) and B (pre-rank bound 5000) per Gate 5 supplement
SQL structure; EXPLAIN (ANALYZE, BUFFERS) x5 per cell; rows/buffers
medians vs frozen W1 criteria; latency median/p95 vs binding targets
(median <=500ms, p95 <=1000ms, 2s timeout); top-5000 result identity
asserted pairwise vs DIRECT. Benchmarks serialized; loadavg recorded
per run; latency labelled uncontended only when loadavg < 1.5.

Corpus canonicalization: the W1 generator marks 10% of jobs
non-canonical without cluster assignment. Under 0048 a clusterless
non-canonical job is a self-canonical singleton, which would change
the W1 eligible basis. Non-canonical corpus jobs are therefore
completed as merge losers (merged_into_job_id -> a canonical job)
so the 0048 predicate reproduces the Gate 5 W1 eligible set
(112,027). Dictionary rows are seeded in the disposable DB only
(Gate 5 method); production dictionary v1 remains DO NOT ACTIVATE
and matching stays disabled — no production query path changes.

Usage: venv python run_int04_g5.py [--engine 16|17|both]
Writes g5_results_pg{16,17}.json next to this file.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import asyncpg

HERE = Path(__file__).resolve().parent
WT = HERE.parents[2]
Q22 = WT.parents[1]
ENTRY = WT / "plans/track-c-resume-matching/c7-gate3-entry"
sys.path.insert(0, str(ENTRY / "gate5perf"))
sys.path.insert(0, str(ENTRY / "gate3a-authoring"))
sys.path.insert(0, str(WT / "src"))

import run_chain as rc  # noqa: E402
import run_gate5 as g  # noqa: E402

rc.WT = WT
rc.BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
          17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
rc.SCRATCH = Q22 / "int04merge-scratch/g5"
rc.PORTS = {16: 55731, 17: 55732}
rc.DB = "int04_g5"
g.PORTS = dict(rc.PORTS)
g.SCRATCH = rc.SCRATCH
BUILD_DIR = Q22 / "worktrees/track-c-final/data/skill_dictionary/build"

ELIGIBLE = (
    "skill_provenance_state = 'current' AND skill_match_eligible "
    "AND status = 'open' "
    "AND (is_canonical OR (cluster_id IS NULL AND merged_into_job_id IS NULL)) "
    "AND skill_dict_version = (SELECT dict_version "
    "FROM skill_dictionary_version WHERE status = 'active')"
)

SCORED_TAIL = """),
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


def shape_sql(from_clause: str, shape: str) -> str:
    # from_clause carries any variant WHERE predicates and ends with
    # the conjunction the && qual attaches to.
    if shape == "A":
        cand = (f"WITH cand AS (\n  SELECT id, skill_ids, job_skill_count, sort_at\n"
                f"    FROM {from_clause} skill_ids && $1::int[]\n")
        return cand + SCORED_TAIL
    cand = (f"WITH cand AS (\n  SELECT id, skill_ids, job_skill_count, sort_at,\n"
            f"         cardinality(skill_ids & $1::int[]) AS ov\n"
            f"    FROM {from_clause} skill_ids && $1::int[]\n")
    pre = """),
pre AS (
  SELECT id, skill_ids, job_skill_count, sort_at FROM cand
   ORDER BY ov DESC, sort_at DESC NULLS LAST, id ASC
   LIMIT 5000
"""
    tail = SCORED_TAIL.replace("FROM cand c,", "FROM pre c,")
    return cand + pre + tail


VARIANTS = {
    "VIEW47": "match_candidate_job WHERE",
    "DIRECT": f"job WHERE {ELIGIBLE} AND",
    "NARROW": "cand_narrow WHERE",
}


async def build_corpus(b, skill_ids, d, artifact_sha, registry_sha):
    await g.seed_source(b)
    await g.seed_dictionary(b, d, artifact_sha, registry_sha, skill_ids)
    gen = g.CorpusGen(skill_ids, 8.494, 3.0, "g5w1")
    df: dict[int, int] = {}
    total_union = 0
    n_jobs = 125000
    for start in range(0, n_jobs, g.CHUNK):
        count = min(g.CHUNK, n_jobs - start)
        jobs, occs, unions, elig, dfd = gen.chunk(start // g.CHUNK, start, count)
        total_union += sum(len(u) for u in unions)
        for k, v in dfd.items():
            df[k] = df.get(k, 0) + v
        await g.load_chunk(b, jobs, occs, is_b=True)
    await b.execute("ANALYZE job")
    await b.execute("ANALYZE job_occurrence")
    mismatches = await b.fetchval(
        "SELECT count(*) FROM job j WHERE j.live_occurrence_count <> "
        "(SELECT count(*) FROM job_occurrence o WHERE o.job_id = j.id AND o.is_live)")
    for start in range(0, n_jobs, g.CHUNK):
        count = min(g.CHUNK, n_jobs - start)
        await g.populate_jobs(b, gen, start, count)
    # Complete canonicalization: non-canonical corpus jobs are merge
    # losers of a canonical job (see module docstring). Generator
    # marks j%10==0 non-canonical; pair loser ext-N with canonical
    # ext-(N-1) in its own cluster (merged_requires_cluster CHECK).
    # One transaction: the cluster-canonical constraint triggers are
    # deferred, so cluster insert + membership updates must commit
    # together.
    async with b.transaction():
        await b.execute(
            "INSERT INTO job_cluster (id, canonical_job_id, dedup_version,"
            " created_at, updated_at) "
            "SELECT gen_random_uuid(), c.id, 'int04-g5-corpus', now(), now() "
            "FROM job c WHERE c.is_canonical AND EXISTS ("
            "  SELECT 1 FROM job l WHERE NOT l.is_canonical AND "
            "  substring(l.origin_external_id from 5)::int = "
            "  substring(c.origin_external_id from 5)::int + 1)")
        await b.execute(
            "UPDATE job c SET cluster_id = cl.id FROM job_cluster cl "
            "WHERE cl.canonical_job_id = c.id")
        await b.execute(
            "UPDATE job l SET cluster_id = cl.id, merged_into_job_id = c.id "
            "FROM job c JOIN job_cluster cl ON cl.canonical_job_id = c.id "
            "WHERE NOT l.is_canonical AND "
            "substring(l.origin_external_id from 5)::int = "
            "substring(c.origin_external_id from 5)::int + 1")
    await b.execute(
        "UPDATE job SET skill_match_eligible = ("
        "  (is_canonical OR (cluster_id IS NULL AND merged_into_job_id IS NULL))"
        "  AND cardinality(skill_ids) > 0) "
        "WHERE skill_provenance_state = 'current'")
    await g.packed(b)
    return {"achieved_density": round(total_union / n_jobs, 3),
            "counter_mismatches": mismatches,
            "n_eligible_view": await b.fetchval(
                "SELECT count(*) FROM match_candidate_job"),
            "n_eligible_direct": await b.fetchval(
                f"SELECT count(*) FROM job WHERE {ELIGIBLE}"),
            "_df": df, "_gen": gen}


async def measure(b, skill_ids, df):
    n_eligible = await b.fetchval("SELECT count(*) FROM match_candidate_job")
    weights = {sid: g.idf_mod.idf_weight(df.get(sid, 0), n_eligible)
               for sid in skill_ids}
    await b.execute("DROP TABLE IF EXISTS weights")
    await b.execute("CREATE TEMP TABLE weights (skill_id int PRIMARY KEY, w int NOT NULL)")
    await b.copy_records_to_table(
        "weights", records=[(sid, weights[sid]) for sid in skill_ids],
        columns=["skill_id", "w"])
    await b.execute("ANALYZE weights")
    classes = g.query_classes(skill_ids, df, n_eligible)
    await b.execute(
        f"""CREATE TABLE cand_narrow AS
            SELECT id, skill_ids, job_skill_count, sort_at FROM job
             WHERE {ELIGIBLE}""")
    await b.execute("CREATE INDEX cand_narrow_gin ON cand_narrow USING gin (skill_ids)")
    await b.execute("VACUUM ANALYZE cand_narrow")
    narrow_storage = {
        "table_bytes": await b.fetchval("SELECT pg_total_relation_size('cand_narrow')"),
        "heap_bytes": await b.fetchval("SELECT pg_relation_size('cand_narrow')"),
        "gin_bytes": await b.fetchval("SELECT pg_total_relation_size('cand_narrow_gin')"),
        "rows": await b.fetchval("SELECT count(*) FROM cand_narrow"),
        "job_gin_bytes": await b.fetchval("SELECT pg_total_relation_size('job_skill_ids_gin')"),
    }
    narrow_storage["bytes_per_corpus_job"] = round(
        narrow_storage["table_bytes"] / 125000, 2)
    variants: dict = {}
    for vname, from_clause in VARIANTS.items():
        variants[vname] = {}
        for cname, user_t in classes.items():
            user = list(user_t)
            user_w = sum(weights[s] for s in user)
            entry = {"E": await b.fetchval(
                f"SELECT count(*) FROM {from_clause} skill_ids && $1::int[]",
                user)}
            for shape in ("A", "B"):
                sql = shape_sql(from_clause, shape)
                runs = [await g.explain_run(b, sql, [user, user_w, 20])
                        for _ in range(5)]
                rows_med = int(g.pct(sorted(r["rows_processed"] for r in runs), 0.5))
                buf_med = int(g.pct(sorted(r["buffers"] for r in runs), 0.5))
                lat = g.lat_stats([r["execution_ms"] for r in runs])
                cell = {"runs": runs, "rows_processed_median": rows_med,
                        "buffers_median": buf_med, "exec_ms_stats": lat,
                        "latency_targets": {
                            "median_le_500ms": lat["p50"] <= 500,
                            "p95_le_1000ms": lat["p95"] <= 1000,
                            "all_le_2000ms": max(
                                r["execution_ms"] for r in runs) <= 2000},
                        "uncontended": all(r["uncontended"] for r in runs)}
                crit = g.W1_CRITERIA.get(cname)
                if crit:
                    rows_max = crit[0] if shape == "A" else crit[1]
                    cell["w1_criteria"] = {
                        "rows_max": rows_max, "buffers_max": crit[2],
                        "rows_pass": rows_max is None or rows_med <= rows_max,
                        "buffers_pass": buf_med <= crit[2]}
                entry[shape] = cell
            entry["top5000_hash_A"] = hashlib.sha256(
                ",".join(str(r["id"]) for r in await b.fetch(
                    shape_sql(from_clause, "A"), user, user_w, 5000)).encode()
            ).hexdigest()
            variants[vname][cname] = entry
            print(f"  {vname} {cname}: E={entry['E']} "
                  f"A rows={entry['A']['rows_processed_median']} "
                  f"buf={entry['A']['buffers_median']} "
                  f"med={entry['A']['exec_ms_stats']['p50']}ms "
                  f"loadavg={g.loadavg0()}", flush=True)
    identity = {}
    for cname in classes:
        identity[cname] = {
            v: variants[v][cname]["top5000_hash_A"]
            == variants["DIRECT"][cname]["top5000_hash_A"]
            for v in ("VIEW47", "NARROW")}
    # Rare-class plan nodes per variant.
    rare = list(classes["rare"])
    rare_w = sum(weights[s] for s in rare)

    async def plan_nodes(sql):
        raw = await b.fetchval("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql,
                               rare, rare_w, 20)
        pj = raw if isinstance(raw, list) else json.loads(raw)
        nodes = []

        def walk(n):
            nodes.append(n.get("Node Type") + (
                f" on {n['Relation Name']}" if "Relation Name" in n else "") + (
                f" idx={n['Index Name']}" if "Index Name" in n else ""))
            for ch in n.get("Plans", []):
                walk(ch)

        walk(pj[0]["Plan"])
        return nodes

    plans = {v: await plan_nodes(shape_sql(fc, "A"))
             for v, fc in VARIANTS.items()}
    await b.execute("DROP TABLE cand_narrow")
    return {"n_eligible": n_eligible, "variants": variants,
            "identity_vs_direct": identity, "rare_plan_nodes": plans,
            "narrow_storage": narrow_storage}


async def run_engine(engine: int) -> dict:
    res: dict = {"engine": engine, "port": rc.PORTS[engine],
                 "head_revision": "0049_c_epoch_manager",
                 "host_load_start": os.getloadavg(),
                 "cpu_count": os.cpu_count()}
    raw = (BUILD_DIR / "dictionary_v1.json").read_bytes()
    reg_raw = (BUILD_DIR / "id_registry.json").read_bytes()
    d = json.loads(raw)
    skill_ids = sorted(s["skill_id"] for s in d["skills"])
    artifact_sha = hashlib.sha256(raw).hexdigest()
    registry_sha = hashlib.sha256(reg_raw).hexdigest()
    rc.cluster(engine, "init")
    try:
        rc.psql(engine, "postgres", "-c", f"CREATE DATABASE {rc.DB}")
        # VM image lacks libLLVM for llvmjit; Gate 5 basis runs jit=off.
        rc.psql(engine, "postgres", "-c",
                f"ALTER DATABASE {rc.DB} SET jit = off")
        rc.psql(engine, rc.DB, "-c",
                "DO $$ BEGIN "
                "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF; "
                "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF; "
                "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role NOLOGIN; END IF; "
                "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='search_reader') THEN CREATE ROLE search_reader NOLOGIN; END IF; "
                "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='search_limiter') THEN CREATE ROLE search_limiter NOLOGIN; END IF; "
                "END $$")
        rc.alembic(WT, engine, "upgrade", "0049_c_epoch_manager")
        assert rc.applied(engine) == ["0049_c_epoch_manager"]
        b = await asyncpg.connect(
            f"postgresql://postgres@127.0.0.1:{rc.PORTS[engine]}/{rc.DB}")
        res["server_version"] = await b.fetchval("SHOW server_version")
        t0 = time.perf_counter()
        corpus = await build_corpus(b, skill_ids, d, artifact_sha, registry_sha)
        df = corpus.pop("_df")
        corpus.pop("_gen")
        corpus["build_seconds"] = round(time.perf_counter() - t0, 1)
        res["corpus"] = corpus
        print(f"[{engine}] corpus eligible={corpus['n_eligible_view']} "
              f"density={corpus['achieved_density']}", flush=True)
        res["quiet_window"] = await g.wait_quiet(600)
        res["measurement"] = await measure(b, skill_ids, df)
        await b.close()
    finally:
        rc.cluster(engine, "stop")
    res["host_load_end"] = os.getloadavg()
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="both")
    args = ap.parse_args()
    engines = [16, 17] if args.engine == "both" else [int(args.engine)]
    for engine in engines:
        res = asyncio.run(run_engine(engine))
        out = HERE / f"g5_results_pg{engine}.json"
        out.write_text(json.dumps(res, indent=2, default=str))
        print(f"[{engine}] -> {out}", flush=True)


if __name__ == "__main__":
    main()
