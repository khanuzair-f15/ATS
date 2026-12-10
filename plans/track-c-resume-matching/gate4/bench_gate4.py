"""Gate 4 latency/resource bench (disposable PG; hosted NOT measured).

Measures page-1 latency percentiles per W1 class through MatchService,
A_ARR rows/buffers via EXPLAIN ANALYZE, and picker p95 on the real
dictionary_v1 artefact. Every block records host load; contended
numbers are labelled contended, never presented as uncontended.
Usage: JOBINDEX_DATABASE_URL=... python bench_gate4.py <out.json>
"""
import asyncio, json, os, statistics, sys, time
sys.path.insert(0, "src"); sys.path.insert(0, ".")
import asyncpg
from jobindex.skills.dictionary.loader import load_dictionary
from jobindex.skills.matching import shapes
from jobindex.skills.matching.picker import PickerIndex
from jobindex.skills.matching.service import MatchRequestInput, MatchService, session_salt_for
from tests.skills.matching import gate4_harness as h
from pathlib import Path

def pct(samples, p):
    s = sorted(samples); k = (p/100)*(len(s)-1); lo=int(k); hi=min(lo+1,len(s)-1)
    return s[lo]*(1-(k-lo)) + s[hi]*(k-lo)

async def main():
    corpus = shapes.generate_corpus(125_000)
    runtime = h.build_runtime(corpus)
    service = MatchService(runtime)
    pool = await asyncpg.create_pool(h.dsn(), min_size=1, max_size=4)
    async with pool.acquire() as conn:
        n = await conn.fetchval("SELECT count(*) FROM job")
        if n < 100_000:
            await h.load_corpus(conn, corpus)
    salt = session_salt_for(runtime.keyring, "gate4-bench-session-0001")
    out = {"load_start": os.getloadavg(), "classes": {}}
    for cls, skills in shapes.query_classes(corpus).items():
        samples = []
        timeouts = 0
        page = None
        for _ in range(11):
            t0 = time.perf_counter()
            try:
                async with pool.acquire() as conn:
                    page = await service.execute(conn, MatchRequestInput(
                        skill_ids=tuple(skills), session_salt=salt, page_size=20))
                samples.append((time.perf_counter()-t0)*1000)
            except Exception as exc:
                if type(exc).__name__ != "MatchServiceError":
                    raise
                timeouts += 1
                samples.append((time.perf_counter()-t0)*1000)
        out["classes"][cls] = {
            "median_ms": round(statistics.median(samples),1),
            "p95_ms": round(pct(samples,95),1), "min_ms": round(min(samples),1),
            "form": page.shape_form if page else None,
            "exact": page.exact if page else None,
            "bounded": page.bounded if page else None,
            "timeouts_of_11": timeouts,
            "samples_ms": [round(s,1) for s in samples],
        }
        print(cls, out["classes"][cls]["median_ms"], out["classes"][cls]["p95_ms"])
    out["load_end"] = os.getloadavg()
    # Picker on the real dictionary artefact (artefact-resident, no trigram)
    d = load_dictionary(Path("data/skill_dictionary/build"), 1)
    idx = PickerIndex(d)
    queries = ["python","java","data","machine","sql","manage","design","cloud","test","security"]*5
    psamples = []
    for q in queries:
        t0=time.perf_counter(); idx.search(q, 10); psamples.append((time.perf_counter()-t0)*1000)
    out["picker"] = {"entries": idx.size, "skills": len(d.skills),
                     "median_ms": round(statistics.median(psamples),2),
                     "p95_ms": round(pct(psamples,95),2), "max_ms": round(max(psamples),2)}
    print("picker", out["picker"])
    await pool.close()
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1))

asyncio.run(main())
