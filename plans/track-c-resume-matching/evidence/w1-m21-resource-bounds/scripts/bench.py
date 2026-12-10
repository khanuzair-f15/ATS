#!/usr/bin/env python3
import subprocess, json, statistics, os, sys
PSQL=["/usr/lib/postgresql/16/bin/psql","-h","127.0.0.1","-p","55441","-U","postgres","-v","ON_ERROR_STOP=1","-At","-q"]
EV=os.path.expanduser("~/workspace/goals/jobindex-q22-q23-cloud-experiments/hidden_files/track-c-gate0-gate1inputs-2026-12-08/w1-m21-resource-bounds")
os.makedirs(f"{EV}/explain",exist_ok=True)
CLASSES={
 "common":[1,2,3],
 "mixed10":[21,45,90,180,350,700,1200,2000,3200,5000],
 "rare":[1018,1060,1091],
 "single":[1],
 "max200":list(range(1,201)),
}
def arr(ids): return "ARRAY["+",".join(map(str,ids))+"]::int[]"
def shape_a(ids,limit="LIMIT 5000"):
    return f"""WITH u AS (SELECT {arr(ids)} AS ids),
uw AS (SELECT COALESCE(sum(weight),0)::bigint AS user_w FROM weights, u WHERE skill_id = ANY(u.ids)),
cand AS (SELECT j.id, j.sort_at, j.skill_count, j.skill_ids FROM jobs j, u
  WHERE j.status='open' AND j.is_canonical AND j.provenance_current AND j.skill_ids && u.ids),
scored AS (SELECT c.id, c.sort_at, c.skill_count,
  (SELECT COALESCE(sum(w.weight),0)::bigint FROM unnest(c.skill_ids) s JOIN weights w ON w.skill_id=s, u WHERE s = ANY(u.ids)) AS matched_w,
  (SELECT count(*)::int FROM unnest(c.skill_ids) s, u WHERE s = ANY(u.ids)) AS matched_n FROM cand c, u),
final AS (SELECT s.id, s.sort_at, s.matched_n,
  CASE WHEN s.skill_count < 5 THEN ((10000 * s.matched_w / uw.user_w) * s.skill_count / 5)
       ELSE (10000 * s.matched_w / uw.user_w) END AS final_score FROM scored s, uw)
SELECT id, final_score, matched_n, sort_at FROM final ORDER BY final_score DESC, sort_at DESC, id ASC {limit}"""
def shape_b(ids):
    return f"""WITH u AS (SELECT {arr(ids)} AS ids),
uw AS (SELECT COALESCE(sum(weight),0)::bigint AS user_w FROM weights, u WHERE skill_id = ANY(u.ids)),
pre AS (SELECT j.id, j.sort_at, j.skill_count, j.skill_ids, cardinality(j.skill_ids & u.ids) AS pre_score
  FROM jobs j, u WHERE j.status='open' AND j.is_canonical AND j.provenance_current AND j.skill_ids && u.ids
  ORDER BY pre_score DESC, j.sort_at DESC, j.id ASC LIMIT 5000),
scored AS (SELECT p.id, p.sort_at, p.skill_count,
  (SELECT COALESCE(sum(w.weight),0)::bigint FROM unnest(p.skill_ids) s JOIN weights w ON w.skill_id=s, u WHERE s = ANY(u.ids)) AS matched_w,
  (SELECT count(*)::int FROM unnest(p.skill_ids) s, u WHERE s = ANY(u.ids)) AS matched_n FROM pre p, u),
final AS (SELECT s.id, s.sort_at, s.matched_n,
  CASE WHEN s.skill_count < 5 THEN ((10000 * s.matched_w / uw.user_w) * s.skill_count / 5)
       ELSE (10000 * s.matched_w / uw.user_w) END AS final_score FROM scored s, uw)
SELECT id, final_score, matched_n, sort_at FROM final ORDER BY final_score DESC, sort_at DESC, id ASC LIMIT 5000"""
def run(sql):
    r=subprocess.run(PSQL+["-c",sql],capture_output=True,text=True,timeout=300)
    if r.returncode!=0: raise RuntimeError(r.stderr[:2000])
    return r.stdout
def explain_json(sql):
    out=run(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}")
    return json.loads(out)[0]
def explain_text(sql):
    return run(f"EXPLAIN (ANALYZE, BUFFERS) {sql}")
def walk(node,acc):
    acc["rows_processed"]+= node.get("Actual Rows",0)*node.get("Loops",1)
    acc["rows_removed"]+= node.get("Rows Removed by Filter",0)*node.get("Loops",1)
    acc["nodes"].append((node["Node Type"], node.get("Actual Rows",0), node.get("Loops",1), node.get("Rows Removed by Filter",0)))
    for p in node.get("Plans",[]): walk(p,acc)
    return acc
def metrics(ej):
    plan=ej["Plan"]; acc={"rows_processed":0,"rows_removed":0,"nodes":[]}; walk(plan,acc)
    return {"exec_ms":ej["Execution Time"],"planning_ms":ej.get("Planning Time",0),
      "shared_hit":plan.get("Shared Hit Blocks",0),"shared_read":plan.get("Shared Read Blocks",0),
      "temp_read":plan.get("Temp Read Blocks",0),"temp_written":plan.get("Temp Written Blocks",0),
      "rows_processed":acc["rows_processed"],"rows_removed":acc["rows_removed"],"nodes":acc["nodes"]}
def idlist(sql):
    out=run(f"SELECT id FROM ({sql}) t")
    return [int(x) for x in out.split() if x.strip()]
results={}
# warmup
run(shape_a(CLASSES["common"]))
for cname,ids in CLASSES.items():
    cand=int(run(f"SELECT count(*) FROM jobs WHERE status='open' AND is_canonical AND provenance_current AND skill_ids && {arr(ids)}").strip())
    uncapped=idlist(shape_a(ids,limit=""))
    capped_a=idlist(shape_a(ids))
    capped_b=idlist(shape_b(ids))
    E=cand
    def recall(capped,K):
        if E==0: return None
        return len(set(capped[:K]) & set(uncapped[:K]))/min(K,E)
    rec={f"R{K}":recall(capped_b,K) for K in (20,100,500)}
    seq_overlap=len(set(capped_b)&set(uncapped[:5000]))/min(5000,E) if E else None
    a_prefix_ok = (capped_a==uncapped[:5000])
    top20_exact = (capped_b[:20]==uncapped[:20])
    entry={"candidates":E,"bounded":E>5000,"recall_b":rec,"seq_overlap_b":seq_overlap,
           "a_prefix_exact":a_prefix_ok,"b_top20_exact":top20_exact,"shapes":{}}
    for sname,sql in [("a",shape_a(ids)),("b",shape_b(ids))]:
        ms=[]; last=None
        for i in range(3):
            ej=explain_json(sql); m=metrics(ej); ms.append(m["exec_ms"]); last=m
        last["exec_ms_median"]=statistics.median(ms); last["exec_ms_runs"]=ms
        last["rows_scored"]= E if sname=="a" else min(E,5000)
        entry["shapes"][sname]=last
        with open(f"{EV}/explain/{cname}-shape{sname}.txt","w") as f:
            f.write(f"-- class={cname} shape={sname} ids={ids[:10]}{'...' if len(ids)>10 else ''} (n={len(ids)})\n")
            f.write(explain_text(sql))
    results[cname]=entry
    print(cname, "E=",E, "a_ms=",round(entry["shapes"]["a"]["exec_ms_median"],1),
          "b_ms=",round(entry["shapes"]["b"]["exec_ms_median"],1),
          "a_rows=",entry["shapes"]["a"]["rows_processed"],"b_rows=",entry["shapes"]["b"]["rows_processed"],
          "a_buf=",entry["shapes"]["a"]["shared_hit"]+entry["shapes"]["a"]["shared_read"],
          "b_buf=",entry["shapes"]["b"]["shared_hit"]+entry["shapes"]["b"]["shared_read"],
          "rec=",{k:(round(v,3) if v is not None else None) for k,v in rec.items()},
          "seq=",round(seq_overlap,3) if seq_overlap is not None else None, "a_prefix=",a_prefix_ok)
# deep-page keyset cost: page starting after row 4000 of common shape A
ids=CLASSES["common"]
unc=idlist(shape_a(ids,limit=""))
cursor_row=run(f"SELECT final_score, sort_at, id FROM ({shape_a(ids,limit='LIMIT 4001')}) t ORDER BY 1 DESC,2 DESC,3 ASC").strip().splitlines()[-1]
fs,sa,cid=cursor_row.split("|")
deep=f"""WITH u AS (SELECT {arr(ids)} AS ids),
uw AS (SELECT COALESCE(sum(weight),0)::bigint AS user_w FROM weights, u WHERE skill_id = ANY(u.ids)),
cand AS (SELECT j.id, j.sort_at, j.skill_count, j.skill_ids FROM jobs j, u
  WHERE j.status='open' AND j.is_canonical AND j.provenance_current AND j.skill_ids && u.ids),
scored AS (SELECT c.id, c.sort_at, c.skill_count,
  (SELECT COALESCE(sum(w.weight),0)::bigint FROM unnest(c.skill_ids) s JOIN weights w ON w.skill_id=s, u WHERE s = ANY(u.ids)) AS matched_w FROM cand c, u),
final AS (SELECT s.id, s.sort_at,
  CASE WHEN s.skill_count < 5 THEN ((10000 * s.matched_w / uw.user_w) * s.skill_count / 5)
       ELSE (10000 * s.matched_w / uw.user_w) END AS final_score FROM scored s, uw)
SELECT id, final_score, sort_at FROM final
WHERE (final_score < {fs}) OR (final_score = {fs} AND sort_at < '{sa}') OR (final_score = {fs} AND sort_at = '{sa}' AND id > {cid})
ORDER BY final_score DESC, sort_at DESC, id ASC LIMIT 20"""
ej=explain_json(deep); dm=metrics(ej)
results["_deep_page_common_a"]={"cursor":[fs,sa,cid],**dm}
with open(f"{EV}/explain/common-shapea-deeppage.txt","w") as f: f.write(explain_text(deep))
print("deep page:", dm["exec_ms"], "rows_processed", dm["rows_processed"], "buffers", dm["shared_hit"]+dm["shared_read"])
# determinism x20 for common shape A (hash of id sequence)
import hashlib
hashes=set()
for i in range(20):
    lst=idlist(shape_a(CLASSES["common"]))
    hashes.add(hashlib.sha256(",".join(map(str,lst)).encode()).hexdigest())
results["_determinism"]={"runs":20,"distinct_hashes":len(hashes)}
print("determinism distinct:",len(hashes))
json.dump(results,open("/tmp/trackc-w1/bench_results.json","w"),indent=1,default=str)
print("DONE")
