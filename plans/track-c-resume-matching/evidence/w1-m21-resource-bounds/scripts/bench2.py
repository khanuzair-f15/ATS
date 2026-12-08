#!/usr/bin/env python3
"""Optimized scoring: intarray intersection (&) + single weights join.
Semantics identical to bench.py (verified by id-sequence equality check)."""
import subprocess, json, statistics, os, hashlib
PSQL=["/usr/lib/postgresql/16/bin/psql","-h","127.0.0.1","-p","55441","-U","postgres","-v","ON_ERROR_STOP=1","-At","-q"]
EV=os.path.expanduser("~/workspace/goals/jobindex-q22-q23-cloud-experiments/hidden_files/track-c-gate0-gate1inputs-2026-12-08/w1-m21-resource-bounds")
CLASSES={"common":[1,2,3],"mixed10":[21,45,90,180,350,700,1200,2000,3200,5000],
 "rare":[1018,1060,1091],"single":[1],"max200":list(range(1,201))}
def arr(ids): return "ARRAY["+",".join(map(str,ids))+"]::int[]"
SCORE="""scored AS (SELECT c.id, c.sort_at, c.skill_count, sum(w.weight)::bigint AS matched_w, count(*)::int AS matched_n
  FROM cand c, u JOIN LATERAL unnest(c.skill_ids & u.ids) s ON true JOIN weights w ON w.skill_id=s
  GROUP BY c.id, c.sort_at, c.skill_count)"""
def shape_a(ids,limit="LIMIT 5000"):
    return f"""WITH u AS (SELECT {arr(ids)} AS ids),
uw AS (SELECT COALESCE(sum(weight),0)::bigint AS user_w FROM weights, u WHERE skill_id = ANY(u.ids)),
cand AS (SELECT j.id, j.sort_at, j.skill_count, j.skill_ids FROM jobs j, u
  WHERE j.status='open' AND j.is_canonical AND j.provenance_current AND j.skill_ids && u.ids),
{SCORE},
final AS (SELECT s.id, s.sort_at, s.matched_n,
  CASE WHEN s.skill_count < 5 THEN ((10000 * s.matched_w / uw.user_w) * s.skill_count / 5)
       ELSE (10000 * s.matched_w / uw.user_w) END AS final_score FROM scored s, uw)
SELECT id, final_score, matched_n, sort_at FROM final ORDER BY final_score DESC, sort_at DESC, id ASC {limit}"""
def shape_b(ids):
    return f"""WITH u AS (SELECT {arr(ids)} AS ids),
uw AS (SELECT COALESCE(sum(weight),0)::bigint AS user_w FROM weights, u WHERE skill_id = ANY(u.ids)),
cand AS (SELECT j.id, j.sort_at, j.skill_count, j.skill_ids, cardinality(j.skill_ids & u.ids) AS pre_score
  FROM jobs j, u WHERE j.status='open' AND j.is_canonical AND j.provenance_current AND j.skill_ids && u.ids
  ORDER BY pre_score DESC, j.sort_at DESC, j.id ASC LIMIT 5000),
{SCORE},
final AS (SELECT s.id, s.sort_at, s.matched_n,
  CASE WHEN s.skill_count < 5 THEN ((10000 * s.matched_w / uw.user_w) * s.skill_count / 5)
       ELSE (10000 * s.matched_w / uw.user_w) END AS final_score FROM scored s, uw)
SELECT id, final_score, matched_n, sort_at FROM final ORDER BY final_score DESC, sort_at DESC, id ASC LIMIT 5000"""
def run(sql):
    r=subprocess.run(PSQL+["-c",sql],capture_output=True,text=True,timeout=300)
    if r.returncode!=0: raise RuntimeError(r.stderr[:2000])
    return r.stdout
def explain_json(sql): return json.loads(run(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"))[0]
def explain_text(sql): return run(f"EXPLAIN (ANALYZE, BUFFERS) {sql}")
def walk(node,acc):
    acc["rows_processed"]+=node.get("Actual Rows",0)*node.get("Loops",1)
    acc["rows_removed"]+=node.get("Rows Removed by Filter",0)*node.get("Loops",1)
    acc["nodes"].append((node["Node Type"],node.get("Actual Rows",0),node.get("Loops",1),node.get("Rows Removed by Filter",0)))
    for p in node.get("Plans",[]): walk(p,acc)
    return acc
def metrics(ej):
    plan=ej["Plan"]; acc={"rows_processed":0,"rows_removed":0,"nodes":[]}; walk(plan,acc)
    return {"exec_ms":ej["Execution Time"],"planning_ms":ej.get("Planning Time",0),
      "shared_hit":plan.get("Shared Hit Blocks",0),"shared_read":plan.get("Shared Read Blocks",0),
      "temp_read":plan.get("Temp Read Blocks",0),"temp_written":plan.get("Temp Written Blocks",0),
      "rows_processed":acc["rows_processed"],"rows_removed":acc["rows_removed"],"nodes":acc["nodes"]}
def idlist(sql): return [int(x) for x in run(f"SELECT id FROM ({sql}) t").split() if x.strip()]
results={}
run(shape_a(CLASSES["common"]))
for cname,ids in CLASSES.items():
    E=int(run(f"SELECT count(*) FROM jobs WHERE status='open' AND is_canonical AND provenance_current AND skill_ids && {arr(ids)}").strip())
    uncapped=idlist(shape_a(ids,limit="")); capped_a=idlist(shape_a(ids)); capped_b=idlist(shape_b(ids))
    def recall(c,K): return len(set(c[:K])&set(uncapped[:K]))/min(K,E) if E else None
    rec={f"R{K}":recall(capped_b,K) for K in (20,100,500)}
    seq=len(set(capped_b)&set(uncapped[:5000]))/min(5000,E) if E else None
    entry={"candidates":E,"bounded":E>5000,"recall_b":rec,"seq_overlap_b":seq,
           "a_prefix_exact":capped_a==uncapped[:5000],"b_top20_exact":capped_b[:20]==uncapped[:20],"shapes":{}}
    for sname,sql in [("a",shape_a(ids)),("b",shape_b(ids))]:
        ms=[]; last=None
        for i in range(5):
            m=metrics(explain_json(sql)); ms.append(m["exec_ms"]); last=m
        last["exec_ms_median"]=statistics.median(ms); last["exec_ms_runs"]=ms
        last["exec_ms_max"]=max(ms); last["rows_scored"]=E if sname=="a" else min(E,5000)
        entry["shapes"][sname]=last
        with open(f"{EV}/explain/{cname}-shape{sname}.txt","w") as f:
            f.write(f"-- class={cname} shape={sname} n_ids={len(ids)} ids={ids[:12]}\n-- optimized scoring (intarray intersection + weights join)\n")
            f.write(explain_text(sql))
    results[cname]=entry
    a,b=entry["shapes"]["a"],entry["shapes"]["b"]
    print(cname,"E=",E,f"a_ms={a['exec_ms_median']:.1f} b_ms={b['exec_ms_median']:.1f}",
      f"a_rows={a['rows_processed']} b_rows={b['rows_processed']}",
      f"a_buf={a['shared_hit']+a['shared_read']} b_buf={b['shared_hit']+b['shared_read']}",
      "rec=",{k:round(v,3) for k,v in rec.items()},"seq=",round(seq,3),"a_prefix=",entry["a_prefix_exact"],flush=True)
# deep page (optimized)
ids=CLASSES["common"]
row=run(f"SELECT final_score, sort_at, id FROM ({shape_a(ids,limit='LIMIT 4001')}) t").strip().splitlines()[-1]
fs,sa,cid=row.split("|")
deep=f"""WITH u AS (SELECT {arr(ids)} AS ids),
uw AS (SELECT COALESCE(sum(weight),0)::bigint AS user_w FROM weights, u WHERE skill_id = ANY(u.ids)),
cand AS (SELECT j.id, j.sort_at, j.skill_count, j.skill_ids FROM jobs j, u
  WHERE j.status='open' AND j.is_canonical AND j.provenance_current AND j.skill_ids && u.ids),
{SCORE},
final AS (SELECT s.id, s.sort_at,
  CASE WHEN s.skill_count < 5 THEN ((10000 * s.matched_w / uw.user_w) * s.skill_count / 5)
       ELSE (10000 * s.matched_w / uw.user_w) END AS final_score FROM scored s, uw)
SELECT id, final_score, sort_at FROM final
WHERE (final_score < {fs}) OR (final_score = {fs} AND sort_at < '{sa}') OR (final_score = {fs} AND sort_at = '{sa}' AND id > {cid})
ORDER BY final_score DESC, sort_at DESC, id ASC LIMIT 20"""
ms=[]; last=None
for i in range(3):
    m=metrics(explain_json(deep)); ms.append(m["exec_ms"]); last=m
last["exec_ms_median"]=statistics.median(ms)
results["_deep_page_common_a"]={"cursor":[fs,sa,cid],**last}
with open(f"{EV}/explain/common-shapea-deeppage.txt","w") as f: f.write(explain_text(deep))
print("deep page ms",round(last["exec_ms_median"],1),"rows",last["rows_processed"],"buf",last["shared_hit"]+last["shared_read"],flush=True)
# first page (LIMIT 20) for contrast
p1=shape_a(ids,limit="LIMIT 20")
ms=[]; last=None
for i in range(3):
    m=metrics(explain_json(p1)); ms.append(m["exec_ms"]); last=m
last["exec_ms_median"]=statistics.median(ms)
results["_first_page_common_a"]=last
print("first page ms",round(last["exec_ms_median"],1),"rows",last["rows_processed"],"buf",last["shared_hit"]+last["shared_read"],flush=True)
# hand-check score examples: guard boundary
chk=run("""SELECT id, skill_count, skill_ids FROM jobs WHERE status='open' AND is_canonical AND provenance_current AND skill_ids @> ARRAY[1,2,3]::int[] AND skill_count IN (4,5) ORDER BY skill_count, id LIMIT 4""")
results["_guard_examples_raw"]=chk
print("guard examples:\n",chk)
# determinism x20 optimized
hashes=set()
for i in range(20):
    hashes.add(hashlib.sha256(",".join(map(str,idlist(shape_a(ids)))).encode()).hexdigest())
results["_determinism"]={"runs":20,"distinct_hashes":len(hashes)}
print("determinism distinct:",len(hashes))
json.dump(results,open("/tmp/trackc-w1/bench_results.json","w"),indent=1,default=str)
print("DONE2")
