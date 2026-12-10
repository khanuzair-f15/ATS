"""Track C background-perf verification Part 1 (disposable PG16/PG17).

Usage: load_and_measure_bgperf.py <dsn_va> <dsn_old> <label> <out.json>

DB-va:  s11/design/s11_schema.sql + va/schema/va_schema_delta.sql
DB-old: s11_schema.sql only (pre-VA int[] occurrence evidence).
Both applied by run_bgperf.sh on fresh disposable clusters (55501/55502).

Corpora reuse the S11/VA generator (seed 20261209): W1 mu 8.5/3.0
(~8.494 skills/job, worst case) primary; 5.911 mu 6/2.5 for the WAL
isolation replication. 50,000 jobs each.

Canonical recompute (persistence path): in one transaction, lock the
segment's job rows in id order (SELECT ... ORDER BY id FOR UPDATE),
then UPDATE job.skill_ids to the union of decoded occurrence skills
for exactly those jobs (job_id = ANY(segment)). Full-view variant
(GROUP BY over all occurrences, update a subset) and Python-codec
variant (fetch enc, decode app-side, union, write) measured as the
remediation prototype comparison.

Sections: (a) B-reserve consumption, (b) large-board throughput,
(c) concurrent recomputation, (d) tx duration + locking + deadlock
probe, (e) CPU+WAL per 1000 refreshed + WAL-delta isolation,
(f) dictionary-version reprocessing, (g) deferred work + convergence,
(h) cancellation + recovery. Hosted not measured. Timings labelled
with host loadavg (contention).
"""
import asyncio
import hashlib
import json
import os
import statistics
import sys
import time

import asyncpg

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "va", "measure"))
import load_and_measure_va as H  # noqa: E402  (S11/VA harness helpers)

NJOBS = 50000
BUDGET_S = 15.0
RESERVE_CEILING_S = 12.0


def stats(ts):
    ts = sorted(ts)
    return {"n": len(ts), "median": round(statistics.median(ts), 3),
            "p95": round(ts[max(0, int(0.95 * len(ts)) - 1)], 3),
            "min": round(ts[0], 3), "max": round(ts[-1], 3)}


def reserve_R(S, N, pairs):
    T = N / pairs
    return 1.25 * (1.0 + 0.0045 * S + 0.00047 * N
                   + T * (0.005 + 0.0000006 * N + 0.001 * pairs)), T


# ---------- recompute primitives ------------------------------------------
def recompute_sql(enc):
    if enc == "va":
        src = "job_occurrence o, unnest(skill_ids_enc_decode(o.skill_ids_enc)) s"
        filt = "o.job_id = ANY($1::uuid[]) AND "
    else:
        src = "job_occurrence o, unnest(o.skill_ids) s"
        filt = "o.job_id = ANY($1::uuid[]) AND "
    return f"""
      WITH r AS (
        SELECT o.job_id, array_agg(DISTINCT s ORDER BY s) AS u
        FROM {src}
        WHERE {filt}o.skill_extraction_state IN ('success','success_none_recognized')
        GROUP BY o.job_id)
      UPDATE job j SET skill_ids = coalesce(r.u, '{{}}'::int[]),
             skill_provenance_epoch = j.skill_provenance_epoch + 1,
             skill_provenance_state = 'current'
      FROM (SELECT unnest($1::uuid[]) AS id) t
      LEFT JOIN r ON r.job_id = t.id
      WHERE j.id = t.id"""


def recompute_sql_fullview(enc):
    src = ("job_occurrence o, unnest(skill_ids_enc_decode(o.skill_ids_enc)) s"
           if enc == "va" else "job_occurrence o, unnest(o.skill_ids) s")
    return f"""
      WITH r AS (
        SELECT o.job_id, array_agg(DISTINCT s ORDER BY s) AS u
        FROM {src}
        WHERE o.skill_extraction_state IN ('success','success_none_recognized')
        GROUP BY o.job_id)
      UPDATE job j SET skill_ids = coalesce(r.u, '{{}}'::int[]),
             skill_provenance_epoch = j.skill_provenance_epoch + 1,
             skill_provenance_state = 'current'
      FROM (SELECT unnest($1::uuid[]) AS id) t
      LEFT JOIN r ON r.job_id = t.id
      WHERE j.id = t.id"""


async def recompute_txn(conn, job_ids, enc, sql=None):
    sql = sql or recompute_sql(enc)
    async with conn.transaction():
        await conn.execute(
            "SELECT id FROM job WHERE id = ANY($1::uuid[]) ORDER BY id FOR UPDATE",
            job_ids)
        await conn.execute(sql, job_ids)


async def recompute_python_txn(conn, job_ids, enc):
    """Remediation path: decode occurrence evidence app-side (Python
    codec for VA; int[] read for OLD), union in Python, write unions."""
    async with conn.transaction():
        await conn.execute(
            "SELECT id FROM job WHERE id = ANY($1::uuid[]) ORDER BY id FOR UPDATE",
            job_ids)
        if enc == "va":
            rows = await conn.fetch(
                """SELECT job_id, skill_ids_enc FROM job_occurrence
                   WHERE job_id = ANY($1::uuid[])
                     AND skill_extraction_state IN ('success','success_none_recognized')""",
                job_ids)
            unions = {}
            for r in rows:
                unions.setdefault(r["job_id"], set()).update(
                    H.va_decode(bytes(r["skill_ids_enc"])) or [])
        else:
            rows = await conn.fetch(
                """SELECT job_id, skill_ids FROM job_occurrence
                   WHERE job_id = ANY($1::uuid[])
                     AND skill_extraction_state IN ('success','success_none_recognized')""",
                job_ids)
            unions = {}
            for r in rows:
                unions.setdefault(r["job_id"], set()).update(r["skill_ids"] or [])
        recs = [(j, sorted(unions.get(j, set()))) for j in job_ids]
        await conn.execute(
            "CREATE TEMP TABLE _ru (id uuid, skill_ids int[]) ON COMMIT DROP")
        await conn.copy_records_to_table("_ru", records=recs,
                                         columns=["id", "skill_ids"])
        await conn.execute(
            """UPDATE job j SET skill_ids = r.skill_ids,
                 skill_provenance_epoch = j.skill_provenance_epoch + 1,
                 skill_provenance_state = 'current'
               FROM _ru r WHERE j.id = r.id""")


async def refresh_occs(conn, occ_new, enc):
    """occ_new: {occ_id: sorted skill list}. One UPDATE via temp table
    (mirrors VA churn_wave write shape; registry trigger fires)."""
    await conn.execute(
        "SELECT id FROM job_occurrence WHERE id = ANY($1::uuid[]) ORDER BY id FOR UPDATE",
        list(occ_new.keys()))
    # evidence + extraction state are written together (real extraction
    # write shape): success iff the new list is non-empty
    if enc == "va":
        recs = [(oid, H.va_encode(sk), "success" if sk else "success_none_recognized")
                for oid, sk in occ_new.items()]
        await conn.execute("CREATE TEMP TABLE _rf (id uuid, enc bytea, st text) ON COMMIT DROP")
        await conn.copy_records_to_table("_rf", records=recs, columns=["id", "enc", "st"])
        await conn.execute(
            "UPDATE job_occurrence o SET skill_ids_enc = c.enc, skill_extraction_state = c.st FROM _rf c WHERE o.id = c.id")
    else:
        recs = [(oid, sk, "success" if sk else "success_none_recognized")
                for oid, sk in occ_new.items()]
        await conn.execute("CREATE TEMP TABLE _rf (id uuid, skill_ids int[], st text) ON COMMIT DROP")
        await conn.copy_records_to_table("_rf", records=recs, columns=["id", "skill_ids", "st"])
        await conn.execute(
            "UPDATE job_occurrence o SET skill_ids = c.skill_ids, skill_extraction_state = c.st FROM _rf c WHERE o.id = c.id")


def rotated_add(skills, skill_ids, i, rep):
    add = skill_ids[(i * 37 + rep * 101) % len(skill_ids)]
    if add in skills:
        add = skill_ids[(i * 37 + rep * 101 + 1) % len(skill_ids)]
    return sorted(set(skills) | {add})


async def wal_snapshot(conn):
    lsn = await conn.fetchval("SELECT pg_current_wal_lsn()")
    w = await conn.fetchrow(
        "SELECT wal_records, wal_fpi, wal_bytes FROM pg_stat_wal")
    d = await conn.fetchrow(
        """SELECT xact_commit, xact_rollback FROM pg_stat_database
           WHERE datname = current_database()""")
    pid = await conn.fetchval("SELECT pg_backend_pid()")
    cpu = None
    try:
        with open(f"/proc/{pid}/stat") as f:
            parts = f.read().split()
        cpu = (int(parts[13]) + int(parts[14])) / os.sysconf("SC_CLK_TCK")
    except Exception:
        pass
    return {"lsn": lsn, "wal_records": w["wal_records"], "wal_fpi": w["wal_fpi"],
            "wal_bytes_stat": w["wal_bytes"], "xact_commit": d["xact_commit"],
            "xact_rollback": d["xact_rollback"], "backend_pid": pid, "cpu_s": cpu}


async def wal_delta(conn, s0):
    s1 = await wal_snapshot(conn)
    wal = float(await conn.fetchval("SELECT pg_wal_lsn_diff($1,$2)", s1["lsn"], s0["lsn"]))
    return {"wal_bytes_lsn": int(wal),
            "wal_fpi_delta": s1["wal_fpi"] - s0["wal_fpi"],
            "wal_records_delta": s1["wal_records"] - s0["wal_records"],
            "xact_commit_delta": s1["xact_commit"] - s0["xact_commit"],
            "backend_cpu_s_delta": (None if s0["cpu_s"] is None or s1["cpu_s"] is None
                                    else round(s1["cpu_s"] - s0["cpu_s"], 4))}


async def mismatch_count(conn, enc):
    src = ("job_occurrence o, unnest(skill_ids_enc_decode(o.skill_ids_enc)) s"
           if enc == "va" else "job_occurrence o, unnest(o.skill_ids) s")
    return await conn.fetchval(f"""
      WITH rebuilt AS (
        SELECT o.job_id, array_agg(DISTINCT s ORDER BY s) AS u
        FROM {src}
        WHERE o.skill_extraction_state IN ('success','success_none_recognized')
        GROUP BY o.job_id)
      SELECT count(*) FILTER (WHERE j.skill_ids IS DISTINCT FROM coalesce(r.u, '{{}}'::int[]))
      FROM job j LEFT JOIN rebuilt r ON r.job_id = j.id
      WHERE j.skill_provenance_state = 'current'""")


# ---------- corpus state ---------------------------------------------------
class Corpus:
    def __init__(self, skill_ids, mu, sd, prefix):
        self.skill_ids = skill_ids
        src, jobs, occs, eligible, mean_union = H.gen_corpus(
            NJOBS, skill_ids, mu, sd, prefix)
        self.src, self.jobs, self.occs, self.eligible = src, jobs, occs, eligible
        self.mean_union = mean_union
        self.job_ids = [j[0] for j in jobs]
        self.occ_by_job = {}
        self.occ_skills = {}
        for oid, jid, s, e, sk in occs:
            self.occ_by_job.setdefault(jid, []).append(oid)
            self.occ_skills[oid] = list(sk)
        self.job_union = {j[0]: list(j[10]) for j in jobs}

    async def load(self, va, old):
        for c in (va, old):
            await c.execute("TRUNCATE job_occurrence, job")
        for c in (va, old):
            await H.insert_base_slice(c, self.src, self.jobs, self.occs, 0, NJOBS)
        idset = set(self.job_ids)
        await H.populate_occs_va(va, self.occs, idset, "skill_ids_enc", False)
        await H.populate_occs_old(old, self.occs, idset)
        await H.populate_jobs(va, self.jobs, self.eligible, range(NJOBS))
        await H.populate_jobs(old, self.jobs, self.eligible, range(NJOBS))
        for c in (va, old):
            await c.execute("VACUUM FULL job")
            await c.execute("VACUUM FULL job_occurrence")
            await c.execute("ANALYZE job")
            await c.execute("ANALYZE job_occurrence")
            await c.execute("CHECKPOINT")

    async def reset(self, conn, enc):
        """Restore original occ evidence + job unions (dv=1, success),
        then packed state. Used between WAL-isolation variants."""
        async with conn.transaction():
            if enc == "va":
                recs = [(oid, H.va_encode(sk),
                         "success" if sk else "success_none_recognized")
                        for oid, sk in self.occ_skills.items()]
                await conn.execute(
                    "CREATE TEMP TABLE _rs (id uuid, enc bytea, st text) ON COMMIT DROP")
                await conn.copy_records_to_table("_rs", records=recs,
                                                 columns=["id", "enc", "st"])
                await conn.execute(
                    """UPDATE job_occurrence o SET skill_ids_enc = r.enc,
                         skill_dict_version = 1, skill_extraction_state = r.st,
                         skill_description_hash = decode(md5(o.id::text),'hex')
                       FROM _rs r WHERE o.id = r.id""")
            else:
                recs = [(oid, sk, "success" if sk else "success_none_recognized")
                        for oid, sk in self.occ_skills.items()]
                await conn.execute(
                    "CREATE TEMP TABLE _rs (id uuid, skill_ids int[], st text) ON COMMIT DROP")
                await conn.copy_records_to_table("_rs", records=recs,
                                                 columns=["id", "skill_ids", "st"])
                await conn.execute(
                    """UPDATE job_occurrence o SET skill_ids = r.skill_ids,
                         skill_dict_version = 1, skill_extraction_state = r.st,
                         skill_description_hash = decode(md5(o.id::text),'hex')
                       FROM _rs r WHERE o.id = r.id""")
            await conn.execute(
                "CREATE TEMP TABLE _rsj (id uuid, skill_ids int[]) ON COMMIT DROP")
            await conn.copy_records_to_table(
                "_rsj", records=[(j, u) for j, u in self.job_union.items()],
                columns=["id", "skill_ids"])
            await conn.execute(
                """UPDATE job j SET skill_ids = r.skill_ids, skill_dict_version = 1,
                     skill_provenance_state = 'current'
                   FROM _rsj r WHERE j.id = r.id""")
        await conn.execute("VACUUM FULL job")
        await conn.execute("VACUUM FULL job_occurrence")
        await conn.execute("ANALYZE job")
        await conn.execute("ANALYZE job_occurrence")


# ---------- (a) reserve ----------------------------------------------------
async def section_a(va, old, corpus):
    seg = corpus.job_ids[:500]
    out = {"segment_jobs": 500, "S": 500}
    times = {}
    for name, conn in (("va", va), ("old", old)):
        ts_sql, ts_py, ts_fv, ts_comb = [], [], [], []
        for rep in range(5):
            t0 = time.perf_counter()
            await recompute_txn(conn, seg, name, sql=recompute_sql_fullview(name))
            ts_fv.append((time.perf_counter() - t0) * 1000)
        for rep in range(15):
            t0 = time.perf_counter()
            await recompute_txn(conn, seg, name)
            ts_sql.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            await recompute_python_txn(conn, seg, name)
            ts_py.append((time.perf_counter() - t0) * 1000)
            # combined persistence shape: occ refresh (500 jobs' occs) + recompute
            occ_new = {}
            for jid in seg:
                for oid in corpus.occ_by_job[jid]:
                    occ_new[oid] = rotated_add(corpus.occ_skills[oid],
                                               corpus.skill_ids, rep, rep)
            t0 = time.perf_counter()
            async with conn.transaction():
                await refresh_occs(conn, occ_new, name)
                await recompute_txn(conn, seg, name)
            ts_comb.append((time.perf_counter() - t0) * 1000)
        times[name] = {"recompute_sql_ms": stats(ts_sql),
                       "recompute_python_ms": stats(ts_py),
                       "recompute_fullview_ms": stats(ts_fv),
                       "refresh_plus_recompute_ms": stats(ts_comb)}
    out["times"] = times
    scenarios = []
    for N in (1500, 5000, 10000):
        for pairs in (10, 50, 200):
            R, T = reserve_R(500, N, pairs)
            row = {"N": N, "pairs": pairs, "T_distinct_titles": round(T, 2),
                   "R_s": round(R, 3), "R_le_ceiling_12s": R <= RESERVE_CEILING_S}
            for name in ("va", "old"):
                rec_s = times[name]["recompute_sql_ms"]["p95"] / 1000
                comb_s = times[name]["refresh_plus_recompute_ms"]["p95"] / 1000
                row[name] = {
                    "recompute_p95_s": round(rec_s, 4),
                    "recompute_fits_R": rec_s <= R,
                    "recompute_fits_15s": rec_s <= BUDGET_S,
                    "headroom_R_minus_recompute_s": round(R - rec_s, 3),
                    "refresh_plus_recompute_p95_s": round(comb_s, 4),
                    "R_plus_combined_le_15s": (R + comb_s) <= BUDGET_S,
                    "R_plus_combined_s": round(R + comb_s, 3)}
            scenarios.append(row)
    out["scenarios"] = scenarios
    out["formula"] = "R=1.25*(1.0+0.0045S+0.00047N+T(0.005+0.0000006N+0.001*pairs)), T=N/pairs"
    out["interpretation"] = ("recompute_fits_R: segment recompute p95 <= R; "
                             "R_plus_combined: R + (occ refresh+recompute p95) vs 15s budget "
                             "if R reserves non-skill persistence time")
    return out


# ---------- (b) large boards ------------------------------------------------
async def section_b(va, old, corpus):
    out = {"detail_budget_per_run": 20, "S_skill": 20, "runs_per_board": 30,
           "freshness_f_assumed": 0.19, "boards": {}}
    for B in (500, 2000, 10000):
        board = corpus.job_ids[:B]
        row = {"cycles_full_coverage": -(-B // 20),
               "runs_per_cycle_to_hold_freshness_f019": -(-int(0.19 * B) // 20)}
        for name, conn in (("va", va), ("old", old)):
            run_ms, occ_ms, rec_ms = [], [], []
            for run in range(30):
                batch = [board[(run * 20 + k) % B] for k in range(20)]
                occ_new = {}
                for jid in batch:
                    for oid in corpus.occ_by_job[jid]:
                        occ_new[oid] = rotated_add(corpus.occ_skills[oid],
                                                   corpus.skill_ids, run, run)
                t0 = time.perf_counter()
                async with conn.transaction():
                    t1 = time.perf_counter()
                    await refresh_occs(conn, occ_new, name)
                    occ_ms.append((time.perf_counter() - t1) * 1000)
                    t1 = time.perf_counter()
                    await recompute_txn(conn, batch, name)
                    rec_ms.append((time.perf_counter() - t1) * 1000)
                run_ms.append((time.perf_counter() - t0) * 1000)
            row[name] = {"run_ms": stats(run_ms), "occ_write_ms": stats(occ_ms),
                         "recompute_ms": stats(rec_ms),
                         "db_s_to_full_coverage": round(
                             row["cycles_full_coverage"] * statistics.median(run_ms) / 1000, 3),
                         "recompute_share_of_15s_budget_pct": round(
                             statistics.median(rec_ms) / 15000 * 100, 4)}
        out["boards"][str(B)] = row
    out["note"] = ("per run: 20 detail fetches simulated as occ-evidence rewrites "
                   "(network fetch not measured; 20/run detail budget is the external "
                   "constraint), recompute of the 20 touched jobs in the same txn")
    return out


# ---------- (c) concurrency ---------------------------------------------------
async def section_c(dsn_va, dsn_old, corpus):
    out = {"iterations_per_worker": 10, "segment_jobs": 500, "configs": {}}
    for enc, dsn in (("va", dsn_va), ("old", dsn_old)):
        for nworkers in (1, 2, 4):
            for mode in ("disjoint", "overlapping"):
                if nworkers == 1 and mode == "overlapping":
                    continue
                conns = [await asyncpg.connect(dsn) for _ in range(nworkers)]
                mon = await asyncpg.connect(dsn)
                samples = {"wait_samples": 0, "lock_wait_samples": 0,
                           "ungranted_max": 0, "deadlocks": 0, "errors": []}
                stop = asyncio.Event()

                async def monitor():
                    while not stop.is_set():
                        try:
                            r = await mon.fetchrow(
                                """SELECT count(*) FILTER (WHERE wait_event_type='Lock') AS lw,
                                          count(*) AS tot FROM pg_stat_activity
                                   WHERE datname = current_database() AND state='active'
                                     AND pid <> pg_backend_pid()""")
                            ug = await mon.fetchval(
                                "SELECT count(*) FROM pg_locks WHERE NOT granted")
                            samples["wait_samples"] += 1
                            if r["lw"]:
                                samples["lock_wait_samples"] += 1
                            samples["ungranted_max"] = max(samples["ungranted_max"], ug)
                        except Exception:
                            pass
                        await asyncio.sleep(0.02)

                async def worker(w):
                    conn = conns[w]
                    seg = (corpus.job_ids[:500] if mode == "overlapping"
                           else corpus.job_ids[w * 500:(w + 1) * 500])
                    for it in range(10):
                        occ_new = {}
                        for jid in seg:
                            for oid in corpus.occ_by_job[jid]:
                                occ_new[oid] = rotated_add(
                                    corpus.occ_skills[oid], corpus.skill_ids, it, w * 10 + it)
                        try:
                            async with conn.transaction():
                                await refresh_occs(conn, occ_new, enc)
                                await recompute_txn(conn, seg, enc)
                        except Exception as e:
                            if getattr(e, "sqlstate", "") == "40P01":
                                samples["deadlocks"] += 1
                            else:
                                samples["errors"].append(f"{getattr(e,'sqlstate','')} {e}"[:200])

                mt = asyncio.create_task(monitor())
                t0 = time.perf_counter()
                await asyncio.gather(*[worker(w) for w in range(nworkers)])
                wall = time.perf_counter() - t0
                stop.set()
                await mt
                jobs_done = nworkers * 10 * 500
                out["configs"][f"{enc}_w{nworkers}_{mode}"] = {
                    "wall_s": round(wall, 3),
                    "jobs_per_s": round(jobs_done / wall, 1),
                    "deadlocks": samples["deadlocks"],
                    "errors": samples["errors"][:3],
                    "lock_wait_sample_fraction": round(
                        samples["lock_wait_samples"] / max(1, samples["wait_samples"]), 3),
                    "ungranted_locks_max": samples["ungranted_max"],
                    "monitor_samples": samples["wait_samples"]}
                for c in conns:
                    await c.close()
                await mon.close()
    # scaling summary
    sc = {}
    for enc in ("va", "old"):
        base = out["configs"][f"{enc}_w1_disjoint"]["jobs_per_s"]
        for w in (2, 4):
            for mode in ("disjoint", "overlapping"):
                sc[f"{enc}_w{w}_{mode}_speedup_vs_1w"] = round(
                    out["configs"][f"{enc}_w{w}_{mode}"]["jobs_per_s"] / base, 3)
    out["scaling"] = sc
    return out


# ---------- (d) tx duration + deadlock probe ---------------------------------
async def section_d(dsn_va, dsn_old, va, old, corpus):
    out = {"tx_durations": {}, "deadlock_probe": {}}
    for name, conn in (("va", va), ("old", old)):
        out["tx_durations"][name] = {}
        for size in (1, 20, 500):
            seg = corpus.job_ids[:size]
            ts = []
            for rep in range(30):
                t0 = time.perf_counter()
                await recompute_txn(conn, seg, name)
                ts.append((time.perf_counter() - t0) * 1000)
            out["tx_durations"][name][f"jobs_{size}"] = stats(ts)
    # adversarial probe: two txns, opposite lock order on 2 jobs
    j1, j2 = corpus.job_ids[0], corpus.job_ids[1]
    for enc, dsn in (("va", dsn_va), ("old", dsn_old)):
        for order in ("adversarial", "ordered"):
            c1 = await asyncpg.connect(dsn)
            c2 = await asyncpg.connect(dsn)
            res = {"outcome": None, "deadlock_sqlstate": None, "wait_s": None}
            ev1, ev2 = asyncio.Event(), asyncio.Event()

            async def t1():
                try:
                    async with c1.transaction():
                        await c1.execute(
                            "SELECT id FROM job WHERE id=$1 FOR UPDATE", j1)
                        ev1.set()
                        await ev2.wait()
                        await c1.execute(
                            "SELECT id FROM job WHERE id=$1 FOR UPDATE", j2)
                        await recompute_txn(c1, [j1, j2], enc)
                    return "committed"
                except Exception as e:
                    return f"{getattr(e, 'sqlstate', '')} {type(e).__name__}"

            async def t2():
                try:
                    async with c2.transaction():
                        await ev1.wait()
                        first = j2 if order == "adversarial" else j1
                        second = j1 if order == "adversarial" else j2
                        if order == "ordered":
                            ev2.set()
                        t0 = time.perf_counter()
                        await c2.execute(
                            "SELECT id FROM job WHERE id=$1 FOR UPDATE", first)
                        res["wait_s"] = round(time.perf_counter() - t0, 3)
                        if order == "adversarial":
                            ev2.set()
                        await c2.execute(
                            "SELECT id FROM job WHERE id=$1 FOR UPDATE", second)
                        await recompute_txn(c2, [j1, j2], enc)
                    return "committed"
                except Exception as e:
                    ev2.set()
                    return f"{getattr(e, 'sqlstate', '')} {type(e).__name__}"

            r = await asyncio.wait_for(asyncio.gather(t1(), t2()), timeout=60)
            res["txn_results"] = list(r)
            res["deadlock_detected"] = any("40P01" in x for x in r)
            out["deadlock_probe"][f"{enc}_{order}"] = res
            await c1.close(); await c2.close()
    return out


# ---------- (e) CPU/WAL per 1000 + isolation ---------------------------------
async def wave6000(conn, corpus, enc, occ_only=False, rep=0):
    targets = [o for o in corpus.occs if o[4]][:6000]
    occ_new = {oid: rotated_add(sk, corpus.skill_ids, i, rep)
               for i, (oid, jid, s, e, sk) in enumerate(targets)}
    affected = sorted({jid for oid, jid, s, e, sk in targets}, key=str)
    async with conn.transaction():
        await refresh_occs(conn, occ_new, enc)
        if not occ_only:
            unions = {}
            for jid in affected:
                u = set()
                for oid in corpus.occ_by_job[jid]:
                    u.update(occ_new.get(oid, corpus.occ_skills[oid]))
                unions[jid] = sorted(u)
            await conn.execute(
                "CREATE TEMP TABLE _wj (id uuid, skill_ids int[]) ON COMMIT DROP")
            await conn.copy_records_to_table(
                "_wj", records=[(j, unions[j]) for j in affected],
                columns=["id", "skill_ids"])
            await conn.execute(
                """UPDATE job j SET skill_ids = c.skill_ids,
                     skill_provenance_epoch = j.skill_provenance_epoch + 1
                   FROM _wj c WHERE j.id = c.id""")
    return {"occ_rewrites": len(targets), "job_rewrites": 0 if occ_only else len(affected)}


async def section_e(va, old, corpus, density_label):
    out = {"density": density_label, "per_1000": {}, "wal_isolation": {}}
    seg1000 = corpus.job_ids[:1000]
    for name, conn in (("va", va), ("old", old)):
        rows = []
        for rep in range(5):
            occ_new = {}
            for jid in seg1000:
                for oid in corpus.occ_by_job[jid]:
                    occ_new[oid] = rotated_add(corpus.occ_skills[oid],
                                               corpus.skill_ids, rep, rep)
            s0 = await wal_snapshot(conn)
            t0 = time.perf_counter()
            async with conn.transaction():
                await refresh_occs(conn, occ_new, name)
                await recompute_txn(conn, seg1000, name)
            ms = (time.perf_counter() - t0) * 1000
            d = await wal_delta(conn, s0)
            d["wall_ms"] = round(ms, 1)
            rows.append(d)
        out["per_1000"][name] = {
            "wal_bytes_median": int(statistics.median([r["wal_bytes_lsn"] for r in rows])),
            "wal_fpi_median": int(statistics.median([r["wal_fpi_delta"] for r in rows])),
            "wall_ms": stats([r["wall_ms"] for r in rows]),
            "backend_cpu_s_median": statistics.median(
                [r["backend_cpu_s_delta"] for r in rows if r["backend_cpu_s_delta"] is not None]),
            "xact_commit_median": int(statistics.median([r["xact_commit_delta"] for r in rows])),
            "reps": rows}
    # isolation variants (VA churn-wave shape: 6000 occ + union rewrites)
    trig = {"va": "trg_job_occurrence_skill_ids_enc_check",
            "old": "trg_job_occurrence_skill_ids_check"}
    for name, conn in (("va", va), ("old", old)):
        iso = {}
        # V1 checkpoint before wave
        await corpus.reset(conn, name)
        await conn.execute("CHECKPOINT")
        s0 = await wal_snapshot(conn); t0 = time.perf_counter()
        w = await wave6000(conn, corpus, name)
        iso["V1_checkpoint_before"] = {**await wal_delta(conn, s0),
                                       "wall_ms": round((time.perf_counter() - t0) * 1000, 1), **w}
        # V2 no checkpoint (VA-report conditions: VACUUM FULL then wave)
        await corpus.reset(conn, name)
        s0 = await wal_snapshot(conn); t0 = time.perf_counter()
        w = await wave6000(conn, corpus, name)
        iso["V2_no_checkpoint"] = {**await wal_delta(conn, s0),
                                   "wall_ms": round((time.perf_counter() - t0) * 1000, 1), **w}
        # V3 full_page_writes off + checkpoint
        await corpus.reset(conn, name)
        await conn.execute("ALTER SYSTEM SET full_page_writes = 'off'")
        await conn.execute("SELECT pg_reload_conf()")
        await asyncio.sleep(0.3)
        fpw = await conn.fetchval("SHOW full_page_writes")
        await conn.execute("CHECKPOINT")
        s0 = await wal_snapshot(conn); t0 = time.perf_counter()
        w = await wave6000(conn, corpus, name)
        iso["V3_fpw_off_checkpoint"] = {**await wal_delta(conn, s0),
                                        "wall_ms": round((time.perf_counter() - t0) * 1000, 1),
                                        "full_page_writes": fpw, **w}
        await conn.execute("ALTER SYSTEM SET full_page_writes = 'on'")
        await conn.execute("SELECT pg_reload_conf()")
        await asyncio.sleep(0.3)
        # V4 double wave after one checkpoint
        await corpus.reset(conn, name)
        await conn.execute("CHECKPOINT")
        s0 = await wal_snapshot(conn)
        await wave6000(conn, corpus, name, rep=1)
        d_a = await wal_delta(conn, s0)
        s0 = await wal_snapshot(conn)
        await wave6000(conn, corpus, name, rep=2)
        d_b = await wal_delta(conn, s0)
        iso["V4_double_wave"] = {"wave_A": d_a, "wave_B": d_b}
        # V5 occ-only after checkpoint
        await corpus.reset(conn, name)
        await conn.execute("CHECKPOINT")
        s0 = await wal_snapshot(conn); t0 = time.perf_counter()
        w = await wave6000(conn, corpus, name, occ_only=True)
        iso["V5_occ_only_checkpoint"] = {**await wal_delta(conn, s0),
                                         "wall_ms": round((time.perf_counter() - t0) * 1000, 1), **w}
        # V6 occ-only, registry trigger disabled (disposable DB only)
        await corpus.reset(conn, name)
        await conn.execute(f"ALTER TABLE job_occurrence DISABLE TRIGGER {trig[name]}")
        await conn.execute("CHECKPOINT")
        s0 = await wal_snapshot(conn); t0 = time.perf_counter()
        w = await wave6000(conn, corpus, name, occ_only=True)
        iso["V6_occ_only_trigger_off"] = {**await wal_delta(conn, s0),
                                          "wall_ms": round((time.perf_counter() - t0) * 1000, 1), **w}
        await conn.execute(f"ALTER TABLE job_occurrence ENABLE TRIGGER {trig[name]}")
        out["wal_isolation"][name] = iso
    va_iso, old_iso = out["wal_isolation"]["va"], out["wal_isolation"]["old"]
    out["wal_isolation"]["delta_va_minus_old"] = {
        k: va_iso[k]["wal_bytes_lsn"] - old_iso[k]["wal_bytes_lsn"]
        for k in ("V1_checkpoint_before", "V2_no_checkpoint", "V3_fpw_off_checkpoint",
                  "V5_occ_only_checkpoint", "V6_occ_only_trigger_off")}
    out["wal_isolation"]["delta_va_minus_old"]["V4_wave_A"] = (
        va_iso["V4_double_wave"]["wave_A"]["wal_bytes_lsn"]
        - old_iso["V4_double_wave"]["wave_A"]["wal_bytes_lsn"])
    out["wal_isolation"]["delta_va_minus_old"]["V4_wave_B"] = (
        va_iso["V4_double_wave"]["wave_B"]["wal_bytes_lsn"]
        - old_iso["V4_double_wave"]["wave_B"]["wal_bytes_lsn"])
    out["wal_isolation"]["fpi_delta_va_minus_old"] = {
        k: va_iso[k]["wal_fpi_delta"] - old_iso[k]["wal_fpi_delta"]
        for k in ("V1_checkpoint_before", "V2_no_checkpoint", "V3_fpw_off_checkpoint",
                  "V5_occ_only_checkpoint", "V6_occ_only_trigger_off")}
    return out


# ---------- (f) dictionary bump ----------------------------------------------
async def section_f(va, old, corpus, d, artifact_sha, registry_sha, raw):
    out = {"n_jobs": NJOBS, "segment": 500}
    for name, conn in (("va", va), ("old", old)):
        v2_sha = hashlib.sha256(raw + b"v2-simulated-reissue").hexdigest()
        await H.register_dict(conn, d, 2, v2_sha, registry_sha, 0, 0, 0)
        max_id = max(corpus.skill_ids)
        await conn.copy_records_to_table(
            "skill_id_registry",
            records=[(max_id + 1 + i, 2, None, None) for i in range(117)],
            columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
    for name, conn in (("va", va), ("old", old)):
        s0 = await wal_snapshot(conn)
        t0 = time.perf_counter()
        # re-extract: rewrite all occ evidence under dv=2 (same skills)
        if name == "va":
            await conn.execute(
                """UPDATE job_occurrence SET skill_ids_enc = skill_ids_enc_encode(
                     skill_ids_enc_decode(skill_ids_enc)),
                     skill_dict_version = 2,
                     skill_description_hash = decode(md5(id::text || 'v2'),'hex')
                   WHERE skill_ids_enc IS NOT NULL""")
        else:
            await conn.execute(
                """UPDATE job_occurrence SET skill_ids = skill_ids,
                     skill_dict_version = 2,
                     skill_description_hash = decode(md5(id::text || 'v2'),'hex')
                   WHERE skill_ids IS NOT NULL""")
        occ_s = time.perf_counter() - t0
        seg_times = []
        t1 = time.perf_counter()
        for i in range(0, NJOBS, 500):
            ts = time.perf_counter()
            await recompute_txn(conn, corpus.job_ids[i:i + 500], name)
            seg_times.append((time.perf_counter() - ts) * 1000)
        rec_s = time.perf_counter() - t1
        t2 = time.perf_counter()
        await conn.execute(
            "UPDATE job SET skill_dict_version = 2 WHERE skill_provenance_state = 'current'")
        dv_s = time.perf_counter() - t2
        total_s = occ_s + rec_s + dv_s
        mism = await mismatch_count(conn, name)
        out[name] = {"occ_rewrite_s": round(occ_s, 3),
                     "recompute_segments_s": round(rec_s, 3),
                     "job_dv_flip_s": round(dv_s, 3),
                     "total_s": round(total_s, 3),
                     "segment_ms": stats(seg_times),
                     "invocations_at_15s": -(-int(total_s * 1000) // 15000),
                     "segments_500": NJOBS // 500,
                     "mismatches_after": mism,
                     **await wal_delta(conn, s0)}
    # python-codec full recompute (VA only, remediation comparison)
    seg_times = []
    t0 = time.perf_counter()
    for i in range(0, NJOBS, 500):
        ts = time.perf_counter()
        await recompute_python_txn(va, corpus.job_ids[i:i + 500], "va")
        seg_times.append((time.perf_counter() - ts) * 1000)
    out["va_python_recompute"] = {"total_recompute_s": round(time.perf_counter() - t0, 3),
                                  "segment_ms": stats(seg_times),
                                  "mismatches_after": await mismatch_count(va, "va")}
    out["note"] = ("re-extract simulated as same-skill evidence rewrite under dv=2 "
                   "(extraction CPU app-side not measured); detail-fetch budget not "
                   "consumed (re-extract from stored descriptions assumed), so "
                   "cycles = 15s-budget invocations")
    return out


# ---------- (g) deferred work --------------------------------------------------
async def section_g(va, old, corpus):
    out = {"queue_jobs": 2500, "change_rate_pct_of_corpus": 5.0}
    queue = corpus.job_ids[10000:12500]
    for name, conn in (("va", va), ("old", old)):
        await corpus.reset(conn, name)
        # mark queue outdated (changed upstream, awaiting refresh)
        await conn.execute(
            """UPDATE job_occurrence SET skill_extraction_state = 'outdated'
               WHERE job_id = ANY($1::uuid[])""", queue)
        # g1: detail budget 20/cycle; unprocessed -> budget_deferred
        cycles, cycle_ms = 0, []
        pending = list(queue)
        while pending:
            cycles += 1
            batch, pending = pending[:20], pending[20:]
            t0 = time.perf_counter()
            async with conn.transaction():
                occ_new = {}
                for jid in batch:
                    for oid in corpus.occ_by_job[jid]:
                        occ_new[oid] = rotated_add(corpus.occ_skills[oid],
                                                   corpus.skill_ids, cycles, cycles)
                await refresh_occs(conn, occ_new, name)
                await recompute_txn(conn, batch, name)
                if pending:
                    await conn.execute(
                        """UPDATE job_occurrence SET skill_extraction_state = 'budget_deferred'
                           WHERE job_id = ANY($1::uuid[])
                             AND skill_extraction_state = 'outdated'""", pending)
            cycle_ms.append((time.perf_counter() - t0) * 1000)
            if cycles == 1:
                deferred_after_c1 = await conn.fetchval(
                    """SELECT count(DISTINCT job_id) FROM job_occurrence
                       WHERE skill_extraction_state = 'budget_deferred'""")
        g1 = {"cycles": cycles, "cycle_ms": stats(cycle_ms),
              "deferred_jobs_after_cycle1": deferred_after_c1,
              "deferred_remaining": await conn.fetchval(
                  """SELECT count(*) FROM job_occurrence
                     WHERE skill_extraction_state = 'budget_deferred'"""),
              "mismatches_after": await mismatch_count(conn, name)}
        # g2: tight time slice 25ms/cycle, batches of 20
        await corpus.reset(conn, name)
        await conn.execute(
            """UPDATE job_occurrence SET skill_extraction_state = 'outdated'
               WHERE job_id = ANY($1::uuid[])""", queue)
        cycles2, pending, processed = 0, list(queue), 0
        while pending and cycles2 < 500:
            cycles2 += 1
            t0 = time.perf_counter()
            while pending and (time.perf_counter() - t0) * 1000 < 25:
                batch, pending = pending[:20], pending[20:]
                async with conn.transaction():
                    occ_new = {}
                    for jid in batch:
                        for oid in corpus.occ_by_job[jid]:
                            occ_new[oid] = rotated_add(corpus.occ_skills[oid],
                                                       corpus.skill_ids, cycles2, cycles2)
                    await refresh_occs(conn, occ_new, name)
                    await recompute_txn(conn, batch, name)
                processed += len(batch)
            if pending:
                await conn.execute(
                    """UPDATE job_occurrence SET skill_extraction_state = 'budget_deferred'
                       WHERE job_id = ANY($1::uuid[])
                         AND skill_extraction_state = 'outdated'""", pending)
        g2 = {"slice_ms": 25, "cycles": cycles2, "processed": processed,
              "deferred_remaining": await conn.fetchval(
                  """SELECT count(*) FROM job_occurrence
                     WHERE skill_extraction_state = 'budget_deferred'"""),
              "mismatches_after": await mismatch_count(conn, name)}
        out[name] = {"g1_detail_budget_20": g1, "g2_time_slice": g2}
    return out


# ---------- (h) cancellation -----------------------------------------------------
async def section_h(va, old, corpus):
    out = {"segment_jobs": 5000}
    seg = corpus.job_ids[:5000]
    snap_sql = """SELECT md5(coalesce(string_agg(id::text || ':' ||
                    coalesce(skill_ids::text, 'NULL'), ',' ORDER BY id), ''))
                  FROM job WHERE id = ANY($1::uuid[])"""
    for name, conn in (("va", va), ("old", old)):
        await corpus.reset(conn, name)
        # make unions stale-different: refresh occs first (committed)
        occ_new = {}
        for jid in seg:
            for oid in corpus.occ_by_job[jid]:
                occ_new[oid] = rotated_add(corpus.occ_skills[oid],
                                           corpus.skill_ids, 7, 7)
        async with conn.transaction():
            await refresh_occs(conn, occ_new, name)
        pre = await conn.fetchval(snap_sql, seg)
        timeout_ms = 5
        cancelled = False
        cancel_detail = ""
        t0 = time.perf_counter()
        try:
            async with conn.transaction():
                await conn.execute(f"SET LOCAL statement_timeout = '{timeout_ms}ms'")
                await conn.execute(
                    "SELECT id FROM job WHERE id = ANY($1::uuid[]) ORDER BY id FOR UPDATE",
                    seg)
                await conn.execute(recompute_sql(name), seg)
        except Exception as e:
            cancelled = True
            cancel_detail = f"{getattr(e, 'sqlstate', '')} {e}"[:200]
        attempt_ms = (time.perf_counter() - t0) * 1000
        post_cancel = await conn.fetchval(snap_sql, seg)
        # retry without timeout
        t0 = time.perf_counter()
        await recompute_txn(conn, seg, name)
        retry_ms = (time.perf_counter() - t0) * 1000
        post_retry = await conn.fetchval(snap_sql, seg)
        out[name] = {"statement_timeout_ms": timeout_ms,
                     "cancelled": cancelled, "cancel_detail": cancel_detail,
                     "cancelled_attempt_ms": round(attempt_ms, 1),
                     "state_unchanged_after_cancel": post_cancel == pre,
                     "retry_ms": round(retry_ms, 1),
                     "state_changed_after_retry": post_retry != pre,
                     "mismatches_after_retry": await mismatch_count(conn, name)}
    return out


async def main():
    dsn_va, dsn_old, label, out_path = sys.argv[1:5]
    raw = open(H.DICT_PATH, "rb").read()
    reg_raw = open(H.REGISTRY_PATH, "rb").read()
    d = json.loads(raw)
    skill_ids = [s["skill_id"] for s in d["skills"]]
    artifact_sha = hashlib.sha256(raw).hexdigest()
    registry_sha = hashlib.sha256(reg_raw).hexdigest()
    res = {"label": label, "host_load_start": os.getloadavg(),
           "hosted_measured": False, "n_jobs": NJOBS,
           "contention_note": "disposable loopback clusters 55501/55502; sibling workstreams may share host — timings contention-labelled"}
    va = await asyncpg.connect(dsn_va)
    old = await asyncpg.connect(dsn_old)
    res["pg_version"] = await va.fetchval("SELECT version()")
    # minimal dictionary setup (parity with VA harness fixed phases)
    for conn in (va, old):
        await H.register_dict(conn, d, 1, artifact_sha, registry_sha,
                              d["counts"]["aliases_pending_review"],
                              d["gates"]["Q1"], d["gates"]["Q6"])
        await conn.copy_records_to_table(
            "skill_id_registry",
            records=[(s["skill_id"], s["introduced_in"], s["retired_in"], None)
                     for s in d["skills"]],
            columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id"])
        await H.add_epochs_to(conn, skill_ids, 1, 2)

    corpus = Corpus(skill_ids, 8.5, 3.0, "c7w1")
    res["corpus_w1"] = {"mean_union": round(corpus.mean_union, 3),
                        "n_occs": len(corpus.occs)}
    await corpus.load(va, old)
    res["loadavg_after_load"] = os.getloadavg()
    def ckpt():
        json.dump(res, open(out_path + ".partial", "w"), indent=1, default=str)
    res["a_reserve"] = await section_a(va, old, corpus); ckpt()
    res["loadavg_after_a"] = os.getloadavg()
    res["b_boards"] = await section_b(va, old, corpus); ckpt()
    res["c_concurrency"] = await section_c(dsn_va, dsn_old, corpus); ckpt()
    res["d_locking"] = await section_d(dsn_va, dsn_old, va, old, corpus); ckpt()
    res["loadavg_after_d"] = os.getloadavg()
    res["e_wal_cpu_w1"] = await section_e(va, old, corpus, "W1_8.494"); ckpt()
    res["g_deferred"] = await section_g(va, old, corpus); ckpt()
    res["h_cancellation"] = await section_h(va, old, corpus); ckpt()
    res["f_dict_bump"] = await section_f(va, old, corpus, d, artifact_sha,
                                         registry_sha, raw)
    res["loadavg_after_f"] = os.getloadavg()

    corpus2 = Corpus(skill_ids, 6, 2.5, "c7")
    res["corpus_5911"] = {"mean_union": round(corpus2.mean_union, 3),
                          "n_occs": len(corpus2.occs)}
    await corpus2.load(va, old)
    res["a_reserve_5911_spot"] = await section_a(va, old, corpus2); ckpt()
    res["e_wal_cpu_5911"] = await section_e(va, old, corpus2, "5.911"); ckpt()
    res["host_load_end"] = os.getloadavg()
    await va.close(); await old.close()
    json.dump(res, open(out_path, "w"), indent=1, default=str)
    print(json.dumps({"label": label, "done": True,
                      "a_va_sql_ms": res["a_reserve"]["times"]["va"]["recompute_sql_ms"],
                      "a_old_sql_ms": res["a_reserve"]["times"]["old"]["recompute_sql_ms"]},
                     indent=1, default=str))


if __name__ == "__main__":
    asyncio.run(main())
