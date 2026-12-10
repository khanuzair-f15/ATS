#!/usr/bin/env python3
"""Gate 4 enrichment-contract prototype (JI-PROMPT-2026-12-08-01, B5).

Disposable PG16 harness. Verifies convergence/fairness/freshness properties of
the enrichment_followup contract. Synthetic fixtures only; no live requests.
Pacing is scaled (default 5 rps) so runs finish in minutes; 0.5 rps figures
are modelled from measured service rates and labelled as such.
"""
import asyncio, json, random, statistics, sys, time
import asyncpg

DSN = "postgresql://jobindex@127.0.0.1:55449/postgres"
SEED = 20261208

SCHEMA = """
DROP TABLE IF EXISTS ev, task, job, src CASCADE;
CREATE TABLE src(
  source_id text PRIMARY KEY, platform text NOT NULL,
  rate_rps double precision NOT NULL, next_slot timestamptz NOT NULL DEFAULT now(),
  admissions bigint NOT NULL DEFAULT 0, budget_left int NOT NULL DEFAULT 0);
CREATE TABLE job(
  job_id text PRIMARY KEY, source_id text NOT NULL REFERENCES src,
  state text NOT NULL, detail_revision int NOT NULL DEFAULT 1,
  attempts int NOT NULL DEFAULT 0, next_eligible_at timestamptz NOT NULL DEFAULT now(),
  enriched_at timestamptz, enriched_cycle int, enqueued_at timestamptz NOT NULL DEFAULT now(),
  closed_at timestamptz, terminal_at timestamptz);
CREATE TABLE task(
  task_id bigserial PRIMARY KEY, job_id text NOT NULL REFERENCES job,
  idem_key text NOT NULL UNIQUE, state text NOT NULL DEFAULT 'pending',
  claimed_by text, attempts int NOT NULL DEFAULT 0,
  enqueued_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE ev(ts timestamptz NOT NULL DEFAULT clock_timestamp(), kind text NOT NULL,
  job_id text, source_id text, detail text);
CREATE INDEX task_pending_idx ON task(state, enqueued_at);
CREATE INDEX job_state_idx ON job(state, next_eligible_at);
"""

# Fair claim: aging first (waited > aging_s), then fewest source admissions
# (round-robin), then oldest task. Budget enforced in claim (budget_left>0).
CLAIM_SQL = """
WITH cand AS (
  SELECT t.task_id, j.source_id FROM task t JOIN job j ON j.job_id=t.job_id JOIN src s ON s.source_id=j.source_id
  WHERE t.state='pending' AND j.state IN ('needs_detail','stale_detail','detail_unavailable_transient')
    AND j.next_eligible_at <= now() AND s.budget_left > 0
  ORDER BY (t.enqueued_at <= now() - make_interval(secs=>$2)) DESC,
           s.admissions ASC, t.enqueued_at ASC, t.task_id ASC
  FOR UPDATE OF t, s SKIP LOCKED LIMIT 1),
dec AS (UPDATE src s SET budget_left = s.budget_left - 1 FROM cand WHERE s.source_id=cand.source_id RETURNING 1)
UPDATE task t SET state='running', claimed_by=$1, attempts=t.attempts+1
FROM cand WHERE t.task_id=cand.task_id
RETURNING t.task_id, t.job_id;
"""
CLAIM_FIFO_SQL = """
WITH cand AS (
  SELECT t.task_id, j.source_id FROM task t JOIN job j ON j.job_id=t.job_id JOIN src s ON s.source_id=j.source_id
  WHERE t.state='pending' AND j.state IN ('needs_detail','stale_detail','detail_unavailable_transient')
    AND j.next_eligible_at <= now() AND s.budget_left > 0
  ORDER BY s.source_id ASC, t.enqueued_at ASC, t.task_id ASC
  FOR UPDATE OF t, s SKIP LOCKED LIMIT 1),
dec AS (UPDATE src s SET budget_left = s.budget_left - 1 FROM cand WHERE s.source_id=cand.source_id RETURNING 1)
UPDATE task t SET state='running', claimed_by=$1, attempts=t.attempts+1
FROM cand WHERE t.task_id=cand.task_id
RETURNING t.task_id, t.job_id;
"""
# Atomic pacing slot on source domain (simplified limiter; budget taken at claim):
SLOT_SQL = """
WITH upd AS (
  UPDATE src SET next_slot = GREATEST(next_slot, now()) + make_interval(secs=>1.0/rate_rps),
                 admissions = admissions + 1
  WHERE source_id=$1 RETURNING next_slot - make_interval(secs=>1.0/rate_rps) AS slot)
SELECT slot FROM upd;
"""

class Sim:
    def __init__(self, pool, *, p_transient=0.05, p_permanent=0.01, fetch_s=0.03,
                 max_attempts=4, backoff_base=0.5, aging_s=5.0, claim_sql=CLAIM_SQL):
        self.pool = pool; self.rng = random.Random(SEED)
        self.p_t = p_transient; self.p_p = p_permanent; self.fetch_s = fetch_s
        self.max_attempts = max_attempts; self.backoff = backoff_base
        self.aging = aging_s; self.claim_sql = claim_sql
        self.stop = False; self.fetches = 0; self.budget_violations = 0

    async def worker(self, wid):
        async with self.pool.acquire() as c:
            while not self.stop:
                row = await c.fetchrow(self.claim_sql, wid, self.aging) if self.claim_sql is CLAIM_SQL else await c.fetchrow(self.claim_sql, wid)
                if row is None:
                    await asyncio.sleep(0.05); continue
                job_id = row["job_id"]
                src = await c.fetchval("SELECT source_id FROM job WHERE job_id=$1", job_id)
                slot = await c.fetchval(SLOT_SQL, src)
                wait = (slot - await c.fetchval("SELECT now()")).total_seconds()
                if wait > 0: await asyncio.sleep(wait)  # sleep outside txn; no conn pinned logically
                await asyncio.sleep(self.fetch_s)
                self.fetches += 1
                r = self.rng.random()
                if r < self.p_p:
                    await c.execute("UPDATE job SET state='detail_unavailable_permanent', terminal_at=now(), attempts=attempts+1 WHERE job_id=$1", job_id)
                    await c.execute("UPDATE task SET state='done' WHERE task_id=$1", row["task_id"])
                    await c.execute("INSERT INTO ev(kind,job_id,source_id) VALUES('permanent',$1,$2)", job_id, src)
                elif r < self.p_p + self.p_t:
                    att = await c.fetchval("UPDATE job SET attempts=attempts+1 WHERE job_id=$1 RETURNING attempts", job_id)
                    if att >= self.max_attempts:
                        await c.execute("UPDATE job SET state='detail_unavailable_permanent', terminal_at=now() WHERE job_id=$1", job_id)
                        await c.execute("UPDATE task SET state='done' WHERE task_id=$1", row["task_id"])
                        await c.execute("INSERT INTO ev(kind,job_id,source_id,detail) VALUES('attempts_exhausted',$1,$2,$3)", job_id, src, str(att))
                    else:
                        bo = self.backoff * (2 ** (att - 1))
                        await c.execute("UPDATE job SET state='detail_unavailable_transient', next_eligible_at=now()+make_interval(secs=>$2) WHERE job_id=$1", job_id, bo)
                        await c.execute("UPDATE task SET state='pending' WHERE task_id=$1", row["task_id"])
                        await c.execute("INSERT INTO ev(kind,job_id,source_id,detail) VALUES('transient',$1,$2,$3)", job_id, src, str(att))
                else:
                    cyc = await c.fetchval("SELECT max(enriched_cycle) FROM job") or 0
                    await c.execute("UPDATE job SET state='enriched', enriched_at=now(), enriched_cycle=$2, attempts=attempts+1 WHERE job_id=$1", job_id, self.cycle)
                    await c.execute("UPDATE task SET state='done' WHERE task_id=$1", row["task_id"])
                    await c.execute("INSERT INTO ev(kind,job_id,source_id) VALUES('enriched',$1,$2)", job_id, src)

    async def run_cycles(self, *, max_cycles=30, budget=20, workers=4, cycle_hook=None):
        self.cycle = 0; t0 = time.monotonic(); per_cycle = []
        tasks = [asyncio.create_task(self.worker(f"w{i}")) for i in range(workers)]
        async with self.pool.acquire() as c:
            for cyc in range(1, max_cycles + 1):
                self.cycle = cyc
                await c.execute("UPDATE src SET budget_left=$1", budget)
                # wait until budgets exhausted or no eligible pending work remains
                while True:
                    left = await c.fetchval("SELECT coalesce(sum(budget_left),0) FROM src")
                    elig = await c.fetchval("""SELECT count(*) FROM task t JOIN job j ON j.job_id=t.job_id JOIN src s ON s.source_id=j.source_id
                        WHERE t.state='pending' AND j.state IN ('needs_detail','stale_detail','detail_unavailable_transient')
                        AND j.next_eligible_at <= now() AND s.budget_left > 0""")
                    running = await c.fetchval("SELECT count(*) FROM task WHERE state='running'")
                    if running == 0 and (left == 0 or elig == 0): break
                    await asyncio.sleep(0.1)
                neg = await c.fetchval("SELECT count(*) FROM src WHERE budget_left < 0")
                self.budget_violations += neg
                counts = await c.fetch("SELECT state, count(*) n FROM job GROUP BY state")
                per_cycle.append({"cycle": cyc, "t_s": round(time.monotonic() - t0, 2),
                                  "states": {r["state"]: r["n"] for r in counts}})
                if cycle_hook: await cycle_hook(c, cyc)
                remaining = await c.fetchval("SELECT count(*) FROM job WHERE state IN ('needs_detail','stale_detail','detail_unavailable_transient')")
                if remaining == 0 and (cycle_hook is None or cyc >= max_cycles): break
        self.stop = True
        await asyncio.gather(*tasks, return_exceptions=True)
        return per_cycle

async def setup(pool, sources):
    async with pool.acquire() as c:
        await c.execute(SCHEMA)
        for sid, plat, rate, n_jobs, n_needs in sources:
            await c.execute("INSERT INTO src(source_id,platform,rate_rps) VALUES($1,$2,$3)", sid, plat, rate)
            for i in range(n_jobs):
                jid = f"{sid}-j{i}"
                st = "needs_detail" if i < n_needs else "enriched"
                await c.execute("INSERT INTO job(job_id,source_id,state,enriched_at,enriched_cycle) VALUES($1,$2,$3, CASE WHEN $3='enriched' THEN now() END, CASE WHEN $3='enriched' THEN 0 END)", jid, sid, st)
                if st == "needs_detail":
                    await c.execute("INSERT INTO task(job_id,idem_key) VALUES($1,$2)", jid, f"{jid}:r1")

async def report(pool):
    async with pool.acquire() as c:
        waits = await c.fetch("""SELECT j.source_id, max(extract(epoch FROM (e.ts - j.enqueued_at))) max_wait_s,
            avg(extract(epoch FROM (e.ts - j.enqueued_at))) avg_wait_s
            FROM ev e JOIN job j ON j.job_id=e.job_id WHERE e.kind='enriched' GROUP BY j.source_id ORDER BY 1""")
        retries = await c.fetchval("SELECT count(*) FROM ev WHERE kind='transient'")
        exhausted = await c.fetchval("SELECT count(*) FROM ev WHERE kind='attempts_exhausted'")
        perm = await c.fetchval("SELECT count(*) FROM job WHERE state='detail_unavailable_permanent'")
        att = await c.fetch("SELECT attempts, count(*) n FROM job GROUP BY attempts ORDER BY 1")
        return {"waits_by_source": [{"source": r["source_id"], "max_wait_s": round(r["max_wait_s"], 2), "avg_wait_s": round(r["avg_wait_s"], 2)} for r in waits],
                "transient_events": retries, "attempts_exhausted": exhausted, "permanent_terminal": perm,
                "attempts_hist": {r["attempts"]: r["n"] for r in att}}

async def main():
    pool = await asyncpg.create_pool(DSN, min_size=2, max_size=8)
    out = {}
    load = open("/proc/loadavg").read().split()[:3]
    out["vm_load_start"] = load

    # Scenario A: Figma-like single source, 140 jobs / 136 needs_detail, 5 rps scaled
    await setup(pool, [("figma-like", "greenhouse", 5.0, 140, 136)])
    sim = Sim(pool); t0 = time.monotonic()
    out["A_figma"] = {"per_cycle": await sim.run_cycles(budget=20), "wall_s": round(time.monotonic() - t0, 2),
                      "fetches": sim.fetches, "budget_violations": sim.budget_violations, **await report(pool)}

    # Scenario B: contention — 1 large + 5 small on one platform, RR+aging vs FIFO
    for label, sql in [("B_rr_aging", CLAIM_SQL), ("B_fifo_large_first", CLAIM_FIFO_SQL)]:
        await setup(pool, [("a-large", "greenhouse", 5.0, 140, 136)] +
                          [(f"s{i}", "greenhouse", 5.0, 12, 12) for i in range(1, 6)])
        sim = Sim(pool, claim_sql=sql); t0 = time.monotonic()
        out[label] = {"per_cycle": await sim.run_cycles(budget=20), "wall_s": round(time.monotonic() - t0, 2),
                      "fetches": sim.fetches, "budget_violations": sim.budget_violations, **await report(pool)}

    # Scenario C: freshness — after convergence, per-cycle detail changes + expiry + closures
    await setup(pool, [("figma-like", "greenhouse", 5.0, 140, 136)])
    sim = Sim(pool); f_series = []
    async def hook(c, cyc):
        if cyc < 8: return
        enriched = await c.fetch("SELECT job_id, enriched_cycle FROM job WHERE state='enriched'")
        rng = random.Random(SEED + cyc); stale = 0
        for r in enriched:
            u = rng.random()
            if u < 0.02:
                await c.execute("UPDATE job SET state='closed', closed_at=now() WHERE job_id=$1", r["job_id"])
                await c.execute("UPDATE task SET state='done' WHERE job_id=$1 AND state='pending'", r["job_id"])
            elif u < 0.07:  # 5% detail-only change
                await c.execute("UPDATE job SET state='stale_detail', detail_revision=detail_revision+1, attempts=0 WHERE job_id=$1", r["job_id"]); stale += 1
            elif cyc - (r["enriched_cycle"] or 0) >= 6:  # freshness expiry: 6 cycles
                await c.execute("UPDATE job SET state='stale_detail', attempts=0 WHERE job_id=$1", r["job_id"]); stale += 1
        await c.execute("""INSERT INTO task(job_id,idem_key) SELECT job_id, job_id||':r'||detail_revision||':c'||$1
            FROM job WHERE state='stale_detail' ON CONFLICT (idem_key) DO NOTHING""", str(cyc))
        f_series.append({"cycle": cyc, "enriched_before": len(enriched), "went_stale": stale,
                         "f": round(stale / len(enriched), 4) if enriched else None})
    out["C_freshness"] = {"per_cycle": await sim.run_cycles(max_cycles=14, budget=20, cycle_hook=hook),
                          "f_series": f_series, "fetches": sim.fetches, **await report(pool)}

    # Scenario D: high transient failure (20%) — retry convergence
    await setup(pool, [("figma-like", "greenhouse", 5.0, 140, 136)])
    sim = Sim(pool, p_transient=0.20, p_permanent=0.01)
    out["D_retry20"] = {"per_cycle": await sim.run_cycles(budget=20), "fetches": sim.fetches, **await report(pool)}

    out["vm_load_end"] = open("/proc/loadavg").read().split()[:3]
    with open("gate4_results.json", "w") as f:
        json.dump(out, f, indent=1, default=str)
    print(json.dumps(out, indent=1, default=str))
    await pool.close()

if __name__ == "__main__":
    asyncio.run(main())
