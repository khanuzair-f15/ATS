#!/usr/bin/env python3
"""Gate 1B throughput / latency model for JI-PROMPT-2026-12-08-01 (Track E).

Deterministic (seed 20261208), analysis only. All outputs are ESTIMATED
(modelled from stated bases), never measured hosted behaviour (M29).
Coordination overhead enters only as a latency sensitivity parameter;
it never justifies raising upstream quotas.
"""
import csv, json, math, random, statistics
from pathlib import Path

SEED = 20261208
TIER_SECONDS = {"hot": 6*3600, "warm": 12*3600, "cool": 24*3600, "dormant": 72*3600}
PAGE_SIZE = 100            # Lever PAGE=100, SmartRecruiters PAGE_SIZE=100 (repo code)
SINGLE_REQ_FRACTION = 0.30 # assumption: Greenhouse/Ashby-style 1-request boards
TASK_BUDGET_S = 15.0
# -06 measured: at 0.5 rps a 15s task yields ~4 detail calls. Generalize:
# budget(c) = max(1, floor(8 * c)) capped by eligible count (8s usable detail window).
def detail_budget(cap_rps): return max(1, int(8 * cap_rps))

# Documented caps parsed from quota table (rps equivalents; scope as documented)
DOCUMENTED_RPS = {  # platform: (rps, scope-note)
 "smartrecruiters": (10.0, "published 10 rps/8 concurrent, scope unstated -> aggregate"),
 "teamtailor": (5.0, "50 req/10s official API"),
 "kulaai": (200/60, "200/min per API key"),
 "jazzhr": (240/60, "240/min per account (keyed API)"),
 "freshteam": (100/60, "Enterprise 100/min per plan"),
 "manatal": (100/60, "100/min guidance"),
 "jboardio": (100/60, "100/min keyed API"),
 "jobvite": (500/86400, "500/day per customer"),
 "csod": (0.1, "crawl-delay 10s"),
 "leverco": (1.0, "crawl-delay 1s"),
 "personio": (None, "poll <=1/board/15min (polling cap, not rps)"),
 "hirebridge": (None, "poll <=1/day"),
}

def board_sizes(rng, n):
    """Lognormal board sizes anchored to Phase H points: Figma 140 (measured board),
    1,500 synthetic (measured ingest), hosted 152 jobs/3 sources. median~40, p99~2000."""
    out=[]
    for _ in range(n):
        v=int(rng.lognormvariate(math.log(40), 1.1))
        out.append(max(1,min(v,10000)))
    return out

def requests_per_cycle(board, single_req, eligible_frac, cap_rps, retry_rate):
    pages = 1 if single_req else math.ceil(board/PAGE_SIZE)
    eligible = int(round(board*eligible_frac))
    budget = detail_budget(cap_rps)
    drain_runs = math.ceil(eligible/budget) if eligible else 0
    # listing repeated each drain run? No: follow-ups fetch details only (M10 design);
    # listing pages once per cycle + detail calls = eligible (spread over drain runs).
    base = pages + eligible
    return base/(1-retry_rate), pages, eligible, drain_runs

def platform_demand(tenants, cap_rps, eligible_frac, retry_rate, tier_mix, rng):
    boards = board_sizes(rng, tenants)
    demand=0.0; drain_runs_list=[]
    for b in boards:
        tier = rng.choices(list(tier_mix), weights=list(tier_mix.values()))[0]
        single = rng.random() < SINGLE_REQ_FRACTION
        req,_,_,dr = requests_per_cycle(b, single, eligible_frac, cap_rps, retry_rate)
        demand += req / TIER_SECONDS[tier]
        drain_runs_list.append(dr)
    return demand, boards, drain_runs_list

def detection_latency(interval_s, stretch):
    eff = interval_s*stretch
    return {"median_s": eff/2, "p95_s": 0.95*eff, "effective_interval_s": eff}

def fairness_sim(cap_rps, policy, hours=24, seed=SEED):
    """One platform, cap shared. Sources: 1 large (5000 postings), 20 small (20 postings).
    Each refresh needs listing+detail requests served at cap. FIFO: claim order by due time,
    a source's requests served contiguously. RR/aging: round-robin 1 request per source turn."""
    rng=random.Random(seed)
    sources=[{"name":"large","req": 50+int(5000*0.3)}]+[{"name":f"small{i}","req":1+int(20*0.3)} for i in range(20)]
    # fluid service: completion time for a refresh starting at t=0 with all due at 0
    total=sum(s["req"] for s in sources)
    if policy=="fifo_large_first":
        order=sources
        t=0; comp={}
        for s in order: t+=s["req"]/cap_rps; comp[s["name"]]=t
    elif policy=="fifo_small_first":
        order=list(reversed(sources)); t=0; comp={}
        for s in order: t+=s["req"]/cap_rps; comp[s["name"]]=t
    else: # round-robin request-level
        remaining={s["name"]:s["req"] for s in sources}; comp={}; t=0
        names=[s["name"] for s in sources]
        while remaining:
            for n in list(names):
                if n in remaining:
                    t+=1/cap_rps; remaining[n]-=1
                    if remaining[n]==0: comp[n]=t; del remaining[n]
    return {"total_req":total,"makespan_s":total/cap_rps,
            "large_completion_s":comp["large"],
            "small_median_completion_s":statistics.median(v for k,v in comp.items() if k!="large"),
            "small_max_completion_s":max(v for k,v in comp.items() if k!="large")}

def main():
    rng=random.Random(SEED)
    tier_mix={"hot":0.10,"warm":0.40,"cool":0.35,"dormant":0.15}
    tier_mix_hot={"hot":0.25,"warm":0.40,"cool":0.25,"dormant":0.10}
    results={"seed":SEED,"assumptions":{},"scenarios":{},"fairness":{},"documented_caps":DOCUMENTED_RPS}
    # tenant distribution: weighted top-10 platforms take 50%
    top=["greenhouse","ashby","leverco","workable","smartrecruiters","personio","recruitee","bamboohr","icims","workday"]
    rows=list(csv.DictReader(open(Path(__file__).parent.parent/"quota_domain_evidence.csv")))
    platforms=[r["platform_key"] for r in rows]
    def distribute(total, weighted):
        if not weighted:
            base=total//len(platforms); rem=total-base*len(platforms)
            return {p: base+(1 if i<rem else 0) for i,p in enumerate(platforms)}
        d={p:0 for p in platforms}
        half=total//2
        for i,p in enumerate(top): d[p]=half//len(top)+(1 if i<half%len(top) else 0)
        rest=[p for p in platforms if p not in top]; other=total-half
        for i,p in enumerate(rest): d[p]=other//len(rest)+(1 if i<other%len(rest) else 0)
        return d
    for total in [100,1000,9000]:
        for weighted in [False,True]:
            dist=distribute(total,weighted)
            for cap in [0.25,0.5,1,2,5]:
                for elig,retry,mix_name,mix in [(0.3,0.05,"base",tier_mix),(0.97,0.05,"figma-like-eligibility",tier_mix),(0.3,0.20,"retry20",tier_mix),(0.3,0.05,"hot25",tier_mix_hot),(0.0,0.0,"no-enrichment",tier_mix)]:
                    r2=random.Random(SEED+total+int(cap*10))
                    worst=[]
                    for p in platforms:
                        t=dist[p]
                        if t==0: continue
                        eff_cap=cap
                        # Only platform/host-scope documented caps bind the platform cap.
                        # Per-customer/key/account quotas (Jobvite 500/day/customer,
                        # Kula per key, JazzHR per account, Freshteam per plan) bind the
                        # SOURCE domain and are modelled separately (see report).
                        PLATFORM_SCOPE={"smartrecruiters":10.0,"csod":0.1,"leverco":1.0}
                        if p in PLATFORM_SCOPE:
                            eff_cap=min(cap, PLATFORM_SCOPE[p]) if cap!=5 else PLATFORM_SCOPE[p]
                        dem,_,dr=platform_demand(t, eff_cap, elig, retry, mix, r2)
                        rho=dem/eff_cap
                        worst.append((p,t,rho,statistics.median(dr) if dr else 0))
                    worst.sort(key=lambda x:-x[2])
                    key=f"N{total}_{'weighted' if weighted else 'uniform'}_cap{cap}_{mix_name}"
                    results["scenarios"][key]={
                      "worst_platform": worst[0][0], "worst_tenants": worst[0][1],
                      "worst_rho": round(worst[0][2],3),
                      "platforms_overloaded_rho_gt_1": sum(1 for w in worst if w[2]>1),
                      "median_drain_runs_worst": worst[0][3],
                      "top5": [(w[0],w[1],round(w[2],3)) for w in worst[:5]]}
    # detection latency by tier at stretch factors
    results["detection_latency"]={tier:{f"stretch{s}":detection_latency(sec,s) for s in [1,1.5,3]} for tier,sec in TIER_SECONDS.items()}
    # required aggregate rps for seconds-scale detection (interval = 2*median target)
    results["seconds_scale_requirement"]={}
    for target_median_s in [30,60,300]:
        interval=2*target_median_s
        for total in [1000,9000]:
            # avg req/cycle from base scenario sampling
            r3=random.Random(SEED); boards=board_sizes(r3,2000)
            avg_req=statistics.mean(requests_per_cycle(b, r3.random()<SINGLE_REQ_FRACTION,0.3,0.5,0.05)[0] for b in boards)
            results["seconds_scale_requirement"][f"median{target_median_s}s_N{total}"]={
              "required_interval_s":interval,"avg_req_per_cycle":round(avg_req,2),
              "required_aggregate_rps":round(total*avg_req/interval,1)}
    for cap in [0.5,2.0]:
        for pol in ["fifo_large_first","fifo_small_first","round_robin"]:
            results["fairness"][f"cap{cap}_{pol}"]=fairness_sim(cap,pol)
    # max sustainable tenants per platform at 0.5 rps by tier (req/cycle at median board 40 & p90 ~300)
    results["sustainable_tenants_per_platform_cap0.5"]={}
    for tier,sec in TIER_SECONDS.items():
        for board in [40,140,300,1500]:
            req,_,_,_=requests_per_cycle(board,False,0.3,0.5,0.05)
            results["sustainable_tenants_per_platform_cap0.5"][f"{tier}_board{board}"]=int(0.5*sec/req)
    out=Path(__file__).parent/"model_results.json"
    out.write_text(json.dumps(results,indent=1))
    print(json.dumps({k:results[k] for k in ["seconds_scale_requirement","sustainable_tenants_per_platform_cap0.5"]},indent=1))
    print("\nKey scenarios (worst rho):")
    for k,v in results["scenarios"].items():
        if "cap0.5" in k or "cap0.25" in k: print(k, v["worst_platform"], v["worst_rho"], "overloaded:",v["platforms_overloaded_rho_gt_1"])
    print("\nFairness:"); print(json.dumps(results["fairness"],indent=1))

if __name__=="__main__": main()
