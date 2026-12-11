"""Gate 5 supplement: candidate-generation path diagnosis + remediation.

Finding (main run, c125_w1): rare-class rows_processed ~126K at E=335
indicates the partial GIN index is not used through the
security_barrier match_eligible_job view (the intarray && qual is not
leakproof, so it cannot be pushed inside the barrier subquery; the
view materializes eligible rows and && filters outside).

This supplement rebuilds the 125K W1 corpus (same generator/seed/
populate path as run_gate5) on a disposable cluster and measures
three candidate-generation variants per query class:
  V1 view (current): FROM match_eligible_job WHERE skill_ids && $1
  V2 direct table: FROM job WHERE provenance/eligible/open/canonical
     AND skill_dict_version = active AND skill_ids && $1
  V3 barrier-off view: CREATE OR REPLACE VIEW without security_barrier
     (disposable-DB only; measures whether barrier removal alone
     restores GIN use — adoption is an F security decision, not C's)
Rows/buffers via EXPLAIN (ANALYZE, BUFFERS); result-set identity
across variants asserted per class (top-5000 id sequences equal).

Usage: venv python supplement_direct.py --engine 16|17
Output: supplement_direct_pg{16,17}.json
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import asyncpg

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_gate5 as g  # noqa: E402

DIRECT_A_SQL = """
WITH cand AS (
  SELECT id, skill_ids, job_skill_count, sort_at
    FROM job
   WHERE skill_provenance_state = 'current' AND skill_match_eligible
     AND status = 'open' AND is_canonical
     AND skill_dict_version = (SELECT dict_version
                                 FROM skill_dictionary_version
                                WHERE status = 'active')
     AND skill_ids && $1::int[]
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

DIRECT_B_SQL = DIRECT_A_SQL.replace(
    """WITH cand AS (
  SELECT id, skill_ids, job_skill_count, sort_at
    FROM job""",
    """WITH cand AS (
  SELECT id, skill_ids, job_skill_count, sort_at,
         cardinality(skill_ids & $1::int[]) AS ov
    FROM job""").replace(
    """),
scored AS (
  SELECT c.id, c.sort_at,
         ((10000::bigint * sum(w.w) * least(c.job_skill_count, 5)) / ($2::bigint * 5))::int
           AS final_score
    FROM cand c, unnest(c.skill_ids & $1::int[]) AS sid""",
    """),
pre AS (
  SELECT id, skill_ids, job_skill_count, sort_at FROM cand
   ORDER BY ov DESC, sort_at DESC NULLS LAST, id ASC
   LIMIT 5000
),
scored AS (
  SELECT c.id, c.sort_at,
         ((10000::bigint * sum(w.w) * least(c.job_skill_count, 5)) / ($2::bigint * 5))::int
           AS final_score
    FROM pre c, unnest(c.skill_ids & $1::int[]) AS sid""")


def direct_b_sql(bound):
    return DIRECT_B_SQL.replace("LIMIT 5000", f"LIMIT {int(bound)}")


DEEP_DIRECT_SQL = DIRECT_A_SQL.replace(
    """SELECT id, final_score, sort_at FROM scored
 ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC
 LIMIT $3""",
    """SELECT id, final_score, sort_at FROM scored
 WHERE (final_score < $4
        OR (final_score = $4 AND (sort_at < $5 OR sort_at IS NULL
            OR (sort_at = $5 AND id > $6))))
 ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC
 LIMIT $3""")


def recall_metrics(ref, got, e):
    def recall(k):
        denom = min(k, e)
        return 1.0 if denom == 0 else len(set(got[:k]) & set(ref[:k])) / denom
    denom = min(5000, e)
    m = {"R20": round(recall(20), 4), "R100": round(recall(100), 4),
         "R500": round(recall(500), 4),
         "seq_overlap": round(len(set(got) & set(ref)) / denom, 4) if denom else 1.0,
         "bounded": e > 5000,
         "thresholds": {"R20": 0.95, "R100": 0.90, "R500": 0.85, "overlap": 0.75}}
    m["b_passes"] = (m["R20"] >= 0.95 and m["R100"] >= 0.90
                     and m["R500"] >= 0.85 and m["seq_overlap"] >= 0.75)
    return m


ORIGINAL_VIEW_DDL = """CREATE VIEW public.match_eligible_job WITH (security_barrier = true) AS
    SELECT id, title, company, company_normalized, city_raw, region_raw,
           country_code, location_raw, remote_status, employment_type,
           salary_min, salary_max, salary_currency, salary_period,
           salary_is_estimated, posted_at, first_seen_at, sort_at,
           origin_source_id, is_canonical, status,
           skill_ids, skill_dict_version, job_skill_count
    FROM public.job
    WHERE skill_provenance_state = 'current' AND skill_match_eligible
      AND status = 'open' AND is_canonical
      AND skill_dict_version = (SELECT dict_version
                                  FROM public.skill_dictionary_version
                                 WHERE status = 'active')"""


async def main():
    engine = int(sys.argv[sys.argv.index("--engine") + 1])
    g.PORTS_CUR[0] = g.PORTS[engine]
    raw = (g.BUILD_DIR / "dictionary_v1.json").read_bytes()
    reg_raw = (g.BUILD_DIR / "id_registry.json").read_bytes()
    d = json.loads(raw)
    skill_ids = sorted(s["skill_id"] for s in d["skills"])
    artifact_sha = hashlib.sha256(raw).hexdigest()
    registry_sha = hashlib.sha256(reg_raw).hexdigest()
    g.SCRATCH.mkdir(parents=True, exist_ok=True)
    tree = g.run_chain.assemble()
    res = {"engine": engine, "host_load_start": os.getloadavg()}
    g.cluster(engine, "init")
    try:
        g.psql(engine, "postgres", f"CREATE DATABASE {g.DB_A}")
        g.psql(engine, "postgres", f"CREATE DATABASE {g.DB_B}")
        g.psql(engine, "postgres",
               "CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
               "CREATE ROLE service_role NOLOGIN; CREATE ROLE search_reader NOLOGIN; "
               "CREATE ROLE search_limiter NOLOGIN")
        g.alembic(tree, engine, g.DB_A, "upgrade", "f06_mf1_publication_policy")
        g.alembic(tree, engine, g.DB_B, "upgrade", "0034_c_skill_evidence")
        a = await asyncpg.connect(f"postgresql://postgres@127.0.0.1:{g.PORTS[engine]}/{g.DB_A}")
        b = await asyncpg.connect(f"postgresql://postgres@127.0.0.1:{g.PORTS[engine]}/{g.DB_B}")
        await g.seed_source(a); await g.seed_source(b)
        await g.seed_dictionary(b, d, artifact_sha, registry_sha, skill_ids)
        # minimal fixed dict for corpus_storage displacement inputs
        await a.execute("VACUUM ANALYZE"); await b.execute("VACUUM ANALYZE")
        sa, sb = await g.rel_sizes(a), await g.rel_sizes(b)
        res["fixed_one_dict"] = g.fixed_from(sa, sb)
        res["fixed_two_dict"] = res["fixed_one_dict"]
        res["fixed_two_dict_note"] = ("placeholder = one-dict in supplement; "
                                      "use main-run fixed_two_dict (delta 8192 B) for verdicts")
        cres = await g.corpus_storage(a, b, skill_ids, 125000, 8.494, 3.0,
                                      "g5w1", "c125_w1_supplement", res)
        gen, df = cres.pop("_gen"), cres.pop("_df")
        res["corpus"] = {k: cres[k] for k in
                         ("achieved_density", "n_occs", "load_validation",
                          "p1", "marginal_p1")}
        out_path = HERE / f"supplement_direct_pg{engine}.json"

        def save():
            out_path.write_text(json.dumps(res, indent=2, default=str))

        await b.execute(
            "UPDATE job SET skill_match_eligible = (is_canonical AND cardinality(skill_ids) > 0) "
            "WHERE skill_provenance_state = 'current'")
        await b.execute("ANALYZE job")
        # Packed high-eligibility stage: marginal at full canonical
        # coverage (the realized-eligibility basis for the D-2 verdict).
        tot_a = cres["corpus_bytes_a"]
        res["high_eligibility_asgenerated"] = await g.stage_sizes(a, b, 125000, tot_a)
        await g.packed(b)
        hi = await g.stage_sizes(a, b, 125000, tot_a)
        hi["eligible_jobs"] = await b.fetchval("SELECT count(*) FROM match_eligible_job")
        hi["gin_bytes"] = hi["rel_sizes"]["job_skill_ids_gin"]["total"]
        hi["marginal_pass_200"] = hi["s_b_per_job"] <= 200
        hi["vs_e_charge_189"] = round(hi["s_b_per_job"] - 189, 2)
        disp = {}
        for fname, fbytes in [("one_dict", res["fixed_one_dict"]["fixed_bytes"]),
                              ("two_dict", res["fixed_two_dict"]["fixed_bytes"])]:
            dd = g.displacement(fbytes, hi["s_b_per_job"])
            disp[fname] = {**dd, "s_b_per_job": hi["s_b_per_job"],
                           "pass": {k: dd[k] <= g.CEILINGS[k] for k in g.CEILINGS},
                           "all_pass": all(dd[k] <= g.CEILINGS[k] for k in g.CEILINGS)}
        hi["displacement"] = disp
        res["high_eligibility_packed"] = hi
        print(f"  packed high-eligibility s={hi['s_b_per_job']} B/job "
              f"eligible={hi['eligible_jobs']} gin={hi['gin_bytes']}", flush=True)
        # forced-evaluation SQL decode throughput (sum of cardinalities)
        t0 = time.perf_counter()
        total_ids = await b.fetchval(
            "SELECT coalesce(sum(cardinality(skill_ids_enc_decode(skill_ids_enc))),0) "
            "FROM (SELECT skill_ids_enc FROM job_occurrence "
            "WHERE skill_ids_enc IS NOT NULL LIMIT 50000) s")
        dt = time.perf_counter() - t0
        res["sql_decode_forced"] = {"rows": 50000, "total_ids": int(total_ids),
                                    "rows_per_s": round(50000 / dt, 1),
                                    "seconds": round(dt, 3), "loadavg": g.loadavg0()}
        save()
        n_eligible = await b.fetchval("SELECT count(*) FROM match_eligible_job")
        weights = {sid: g.idf_mod.idf_weight(df.get(sid, 0), n_eligible) for sid in skill_ids}
        await b.execute("CREATE TEMP TABLE weights (skill_id int PRIMARY KEY, w int NOT NULL)")
        await b.copy_records_to_table(
            "weights", records=[(sid, weights[sid]) for sid in skill_ids],
            columns=["skill_id", "w"])
        await b.execute("ANALYZE weights")
        classes = g.query_classes(skill_ids, df, n_eligible)
        res["n_eligible"] = n_eligible
        res["quiet_window"] = await g.wait_quiet(600)
        variants = {}
        # V1 view, V2 direct measured before touching the view
        for vname, sql_a, sql_b in [("V1_view", g.SHAPE_A_SQL, g.SHAPE_B_SQL),
                                    ("V2_direct", DIRECT_A_SQL, DIRECT_B_SQL)]:
            variants[vname] = {}
            for cname, user_t in classes.items():
                user = list(user_t)
                user_w = sum(weights[s] for s in user)
                entry = {"E": await b.fetchval(
                    "SELECT count(*) FROM match_eligible_job WHERE skill_ids && $1::int[]", user)}
                for shape, sql in [("A", sql_a), ("B", sql_b)]:
                    runs = [await g.explain_run(b, sql, [user, user_w, 20]) for _ in range(5)]
                    entry[shape] = {
                        "runs": runs,
                        "rows_processed_median": int(g.pct(sorted(r["rows_processed"] for r in runs), 0.5)),
                        "buffers_median": int(g.pct(sorted(r["buffers"] for r in runs), 0.5)),
                        "exec_ms_stats": g.lat_stats([r["execution_ms"] for r in runs])}
                    crit = g.W1_CRITERIA.get(cname)
                    if crit:
                        rows_max = crit[0] if shape == "A" else crit[1]
                        entry[shape]["w1_criteria"] = {
                            "rows_max": rows_max, "buffers_max": crit[2],
                            "rows_pass": rows_max is None or entry[shape]["rows_processed_median"] <= rows_max,
                            "buffers_pass": entry[shape]["buffers_median"] <= crit[2]}
                entry["top5000_hash_A"] = hashlib.sha256(
                    ",".join(str(r["id"]) for r in await b.fetch(sql_a, user, user_w, 5000)).encode()
                ).hexdigest()
                variants[vname][cname] = entry
                print(f"  {vname} {cname}: E={entry['E']} A rows={entry['A']['rows_processed_median']} "
                      f"B rows={entry['B']['rows_processed_median']} loadavg={g.loadavg0()}", flush=True)
        save()
        # Rare-class plan nodes under the ORIGINAL barrier view (V1) and
        # V2 direct, captured before any view change.
        rare = list(classes["rare"])
        rare_w = sum(weights[s] for s in rare)

        async def plan_nodes(sql):
            raw_plan = await b.fetchval(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, rare, rare_w, 20)
            pj = raw_plan if isinstance(raw_plan, list) else json.loads(raw_plan)
            nodes = []

            def walk(n):
                nodes.append(n.get("Node Type") + (f" on {n['Relation Name']}" if "Relation Name" in n else "")
                             + (f" idx={n['Index Name']}" if "Index Name" in n else ""))
                for ch in n.get("Plans", []):
                    walk(ch)

            walk(pj[0]["Plan"])
            return nodes

        res["rare_plan_nodes"] = {"V1_view_barrier": await plan_nodes(g.SHAPE_A_SQL),
                                  "V2_direct": await plan_nodes(DIRECT_A_SQL)}
        save()
        # V4 narrow candidate table (disposable-only remediation probe):
        # eligible-only narrow heap + GIN; measures whether buffers
        # criteria become reachable and the storage price of moving
        # candidate generation off the wide job heap.
        await b.execute(
            """CREATE TABLE cand_narrow AS
               SELECT id, skill_ids, job_skill_count, sort_at FROM job
                WHERE skill_provenance_state = 'current' AND skill_match_eligible
                  AND status = 'open' AND is_canonical
                  AND skill_dict_version = (SELECT dict_version
                                              FROM skill_dictionary_version
                                             WHERE status = 'active')""")
        await b.execute("CREATE INDEX cand_narrow_gin ON cand_narrow USING gin (skill_ids)")
        await b.execute("VACUUM ANALYZE cand_narrow")
        narrow_a = DIRECT_A_SQL.replace(
            """FROM job
   WHERE skill_provenance_state = 'current' AND skill_match_eligible
     AND status = 'open' AND is_canonical
     AND skill_dict_version = (SELECT dict_version
                                 FROM skill_dictionary_version
                                WHERE status = 'active')
     AND skill_ids && $1::int[]""",
            """FROM cand_narrow
   WHERE skill_ids && $1::int[]""")
        narrow_b = DIRECT_B_SQL.replace(
            """FROM job
   WHERE skill_provenance_state = 'current' AND skill_match_eligible
     AND status = 'open' AND is_canonical
     AND skill_dict_version = (SELECT dict_version
                                 FROM skill_dictionary_version
                                WHERE status = 'active')
     AND skill_ids && $1::int[]""",
            """FROM cand_narrow
   WHERE skill_ids && $1::int[]""")
        assert "cand_narrow" in narrow_a and "cand_narrow" in narrow_b
        v4 = {}
        for cname, user_t in classes.items():
            user = list(user_t)
            user_w = sum(weights[s] for s in user)
            entry = {"E": variants["V2_direct"][cname]["E"]}
            for shape, sql in [("A", narrow_a), ("B", narrow_b)]:
                runs = [await g.explain_run(b, sql, [user, user_w, 20]) for _ in range(5)]
                entry[shape] = {
                    "runs": runs,
                    "rows_processed_median": int(g.pct(sorted(r["rows_processed"] for r in runs), 0.5)),
                    "buffers_median": int(g.pct(sorted(r["buffers"] for r in runs), 0.5)),
                    "exec_ms_stats": g.lat_stats([r["execution_ms"] for r in runs])}
                crit = g.W1_CRITERIA.get(cname)
                if crit:
                    rows_max = crit[0] if shape == "A" else crit[1]
                    entry[shape]["w1_criteria"] = {
                        "rows_max": rows_max, "buffers_max": crit[2],
                        "rows_pass": rows_max is None or entry[shape]["rows_processed_median"] <= rows_max,
                        "buffers_pass": entry[shape]["buffers_median"] <= crit[2]}
            entry["top5000_hash_A"] = hashlib.sha256(
                ",".join(str(r["id"]) for r in await b.fetch(narrow_a, user, user_w, 5000)).encode()
            ).hexdigest()
            v4[cname] = entry
            print(f"  V4_narrow {cname}: A rows={entry['A']['rows_processed_median']} "
                  f"buf={entry['A']['buffers_median']} B buf={entry['B']['buffers_median']}", flush=True)
        variants["V4_narrow"] = v4
        res["variants"] = variants
        res["v4_storage"] = {
            "table_bytes": await b.fetchval("SELECT pg_total_relation_size('cand_narrow')"),
            "heap_bytes": await b.fetchval("SELECT pg_relation_size('cand_narrow')"),
            "gin_bytes": await b.fetchval("SELECT pg_total_relation_size('cand_narrow_gin')"),
            "rows": await b.fetchval("SELECT count(*) FROM cand_narrow"),
            "bytes_per_eligible_row": round(
                await b.fetchval("SELECT pg_total_relation_size('cand_narrow')")
                / max(1, await b.fetchval("SELECT count(*) FROM cand_narrow")), 2),
            "bytes_per_corpus_job": round(
                await b.fetchval("SELECT pg_total_relation_size('cand_narrow')") / 125000, 2),
            "job_gin_bytes": await b.fetchval("SELECT pg_total_relation_size('job_skill_ids_gin')"),
            "note": "side table duplicates skill_ids; move-not-copy net = "
                    "v4 bytes/job minus (job skill_ids heap share + job GIN) "
                    "from main-run decomposition"}
        res["v4_identity_vs_v2"] = {
            cname: v4[cname]["top5000_hash_A"] == variants["V2_direct"][cname]["top5000_hash_A"]
            for cname in classes}
        await b.execute("DROP TABLE cand_narrow")
        save()
        # Direct-path deep pages (keyset after rank 4000)
        deep = {}
        for cname in ("common", "max200"):
            user = list(classes[cname])
            user_w = sum(weights[s] for s in user)
            cur = await b.fetchrow(DIRECT_A_SQL.replace("LIMIT $3", "LIMIT 1 OFFSET 3999"),
                                   user, user_w)
            runs = [await g.explain_run(b, DEEP_DIRECT_SQL,
                                        [user, user_w, 20, cur["final_score"],
                                         cur["sort_at"], cur["id"]]) for _ in range(3)]
            deep[cname] = {"cursor_score": cur["final_score"], "runs": runs,
                           "rows_processed_median": int(g.pct(sorted(r["rows_processed"] for r in runs), 0.5)),
                           "buffers_median": int(g.pct(sorted(r["buffers"] for r in runs), 0.5)),
                           "exec_ms_stats": g.lat_stats([r["execution_ms"] for r in runs])}
            print(f"  direct deep {cname}: rows={deep[cname]['rows_processed_median']} "
                  f"buffers={deep[cname]['buffers_median']}", flush=True)
        res["direct_deep_pages"] = deep
        save()
        # Shape-B pre-rank bound variants on the direct path (priced options
        # for the seq-overlap floor failures at bound 5000)
        bounds = {}
        for cname in ("mixed10", "mixed20", "max100", "max200", "common", "single"):
            user = list(classes[cname])
            user_w = sum(weights[s] for s in user)
            e = variants["V2_direct"][cname]["E"]
            ref = [str(r["id"]) for r in await b.fetch(DIRECT_A_SQL, user, user_w, 5000)]
            entry = {"E": e, "ref_top5000_hash": hashlib.sha256(
                ",".join(ref).encode()).hexdigest()}
            for bound in (5000, 10000, 20000, 40000):
                if bound > e and bound != 5000:
                    continue
                sql = direct_b_sql(bound)
                runs = [await g.explain_run(b, sql, [user, user_w, 20]) for _ in range(3)]
                got = [str(r["id"]) for r in await b.fetch(sql, user, user_w, 5000)]
                entry[f"bound_{bound}"] = {
                    "runs": runs,
                    "rows_processed_median": int(g.pct(sorted(r["rows_processed"] for r in runs), 0.5)),
                    "buffers_median": int(g.pct(sorted(r["buffers"] for r in runs), 0.5)),
                    "exec_ms_stats": g.lat_stats([r["execution_ms"] for r in runs]),
                    "recall": recall_metrics(ref, got, e)}
                print(f"  bound {cname} {bound}: rows={entry[f'bound_{bound}']['rows_processed_median']} "
                      f"overlap={entry[f'bound_{bound}']['recall']['seq_overlap']} "
                      f"R500={entry[f'bound_{bound}']['recall']['R500']}", flush=True)
            bounds[cname] = entry
            res["direct_b_bounds"] = bounds
            save()
        # V3 barrier-off view BEFORE suites (suites' extraction writes
        # modify the corpus; identity must be captured on the pristine
        # corpus). Disposable-DB only; view restored verbatim after.
        await b.execute("DROP VIEW match_eligible_job")
        await b.execute(
            """CREATE VIEW match_eligible_job AS
               SELECT id, title, company, company_normalized, city_raw, region_raw,
                      country_code, location_raw, remote_status, employment_type,
                      salary_min, salary_max, salary_currency, salary_period,
                      salary_is_estimated, posted_at, first_seen_at, sort_at,
                      origin_source_id, is_canonical, status,
                      skill_ids, skill_dict_version, job_skill_count
                 FROM job
                WHERE skill_provenance_state = 'current' AND skill_match_eligible
                  AND status = 'open' AND is_canonical
                  AND skill_dict_version = (SELECT dict_version
                                              FROM skill_dictionary_version
                                             WHERE status = 'active')""")
        variants["V3_view_no_barrier"] = {}
        for cname, user_t in classes.items():
            user = list(user_t)
            user_w = sum(weights[s] for s in user)
            entry = {"E": variants["V2_direct"][cname]["E"]}
            for shape, sql in [("A", g.SHAPE_A_SQL), ("B", g.SHAPE_B_SQL)]:
                runs = [await g.explain_run(b, sql, [user, user_w, 20]) for _ in range(5)]
                entry[shape] = {
                    "runs": runs,
                    "rows_processed_median": int(g.pct(sorted(r["rows_processed"] for r in runs), 0.5)),
                    "buffers_median": int(g.pct(sorted(r["buffers"] for r in runs), 0.5)),
                    "exec_ms_stats": g.lat_stats([r["execution_ms"] for r in runs])}
                crit = g.W1_CRITERIA.get(cname)
                if crit:
                    rows_max = crit[0] if shape == "A" else crit[1]
                    entry[shape]["w1_criteria"] = {
                        "rows_max": rows_max, "buffers_max": crit[2],
                        "rows_pass": rows_max is None or entry[shape]["rows_processed_median"] <= rows_max,
                        "buffers_pass": entry[shape]["buffers_median"] <= crit[2]}
            entry["top5000_hash_A"] = hashlib.sha256(
                ",".join(str(r["id"]) for r in await b.fetch(g.SHAPE_A_SQL, user, user_w, 5000)).encode()
            ).hexdigest()
            variants["V3_view_no_barrier"][cname] = entry
            print(f"  V3 {cname}: A rows={entry['A']['rows_processed_median']} "
                  f"B rows={entry['B']['rows_processed_median']}", flush=True)
        res["rare_plan_nodes"]["V3_view_no_barrier"] = await plan_nodes(g.SHAPE_A_SQL)
        res["variants"] = variants
        res["result_identity"] = {
            cname: {
                "V1_eq_V2": variants["V1_view"][cname]["top5000_hash_A"]
                            == variants["V2_direct"][cname]["top5000_hash_A"],
                "V3_eq_V2": variants["V3_view_no_barrier"][cname]["top5000_hash_A"]
                            == variants["V2_direct"][cname]["top5000_hash_A"],
                "V4_eq_V2": variants["V4_narrow"][cname]["top5000_hash_A"]
                            == variants["V2_direct"][cname]["top5000_hash_A"]}
            for cname in classes}
        save()
        await b.execute("DROP VIEW match_eligible_job")
        await b.execute(ORIGINAL_VIEW_DDL)
        await b.execute("GRANT SELECT ON public.match_eligible_job TO search_reader")
        # Missing main-run suites (service restart interrupted c125_w1 after
        # perf; these run on the identical rebuilt corpus, original view)
        suites = {}
        for _name, _fn in [
                ("python_reference", lambda: g.python_reference_check(b, gen, 125000, weights, classes)),
                ("concurrency", lambda: g.concurrency_suite(engine, weights, classes)),
                ("interference", lambda: g.interference_suite(engine, weights, classes, gen, 125000)),
                ("timeout", lambda: g.timeout_suite(b, weights, classes)),
                ("remediation", lambda: g.remediation_probes(b, weights, classes))]:
            try:
                suites[_name] = await _fn()
            except Exception as _e:
                suites[_name] = {"error": f"{type(_e).__name__}: {str(_e)[:300]}"}
                print(f"  suite {_name} FAILED: {_e}", flush=True)
            res["suites"] = suites
            save()
            print(f"  suite {_name} done", flush=True)
        await g.restore_eligibility(b, gen, 125000)
        save()
        # churn / epoch / flip (original barrier view in place)
        for _name, _fn in [("churn", lambda: g.churn_waves(b, gen, 125000, waves=3))]:
            try:
                res[_name] = await _fn()
            except Exception as _e:
                res[_name] = {"error": f"{type(_e).__name__}: {str(_e)[:300]}"}
                print(f"  {_name} FAILED: {_e}", flush=True)
            save()
        res["epoch_publish"] = await g.epoch_publish_cost(b, cycles=20)
        save()
        res["dict_flip"] = await g.dict_flip_cost(b, skill_ids, d, registry_sha)
        res["dict_flip_restore"] = await g.restore_eligibility(b, gen, 125000)
        save()
        print("  churn/epoch/flip done", flush=True)
        res["host_load_end"] = os.getloadavg()
        await a.close(); await b.close()
    finally:
        g.cluster(engine, "stop")
    out = HERE / f"supplement_direct_pg{engine}.json"
    out.write_text(json.dumps(res, indent=2, default=str))
    print(f"wrote {out}")


if __name__ == "__main__":
    asyncio.run(main())
