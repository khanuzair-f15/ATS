#!/usr/bin/env python3
"""Synthetic 125K production-shape generator for W1 M21.
Seed 20261208. Universe 14000. Skill-count bands 4.26/8.38/13.92 mixed (30/45/25).
Popularity: Zipf-like 1/(r+5)^0.95 for r>=21; top-20 cross-cutting skills get
partially-nested inclusion (shared latent factor, 60% nested / 40% independent)
so top skill ~25% of jobs while union{1,2,3} ~30K (correlated commons, as in
real corpora where common skills co-occur). ~90% open+canonical+current.
Weights: w = round(1000*ln((E+1)/(df+1))+1000) over eligible df (IDF*1000 smoothed).
"""
import random, math, csv, bisect, datetime
SEED=20261208; random.seed(SEED)
N=125000; UNIVERSE=14000
weights=[1.0/((r+5)**0.95) for r in range(1,UNIVERSE+1)]
tot=sum(weights); cdf=[]; acc=0.0
for w in weights: acc+=w/tot; cdf.append(acc)
def draw_skill():
    # fill draws only from rank>=21 (top-20 handled by TOPP inclusion)
    lo=cdf[19]
    return bisect.bisect_left(cdf, lo+random.random()*(1-lo))+1
def draw_count():
    u=random.random()
    if u<0.30: return max(0,min(12,round(random.gauss(4.26,1.8))))
    elif u<0.75: return max(1,min(20,round(random.gauss(8.38,2.6))))
    else: return max(3,min(30,round(random.gauss(13.92,3.4))))
TOPP={1:0.25,2:0.19,3:0.15,4:0.12,5:0.10,6:0.09,7:0.08,8:0.07,9:0.065,10:0.06,
      11:0.055,12:0.05,13:0.047,14:0.044,15:0.041,16:0.038,17:0.036,18:0.034,19:0.032,20:0.03}
rows=[]
base=datetime.datetime(2026,6,1,tzinfo=datetime.timezone.utc)
for jid in range(1,N+1):
    k=draw_count(); s=set()
    z=random.random(); nested = random.random()<0.85
    for r,p in TOPP.items():
        if len(s)>=k: break
        inc = (z<p) if nested else (random.random()<p)
        if inc: s.add(r)
    tries=0
    while len(s)<k and tries<k*4+10:
        s.add(draw_skill()); tries+=1
    # if top-inclusion overshot k, trim randomly keeping some commons
    if len(s)>k:
        s=set(random.sample(sorted(s),k))
    skills=sorted(s)
    u=random.random()
    if u<0.90: status,canon,cur='open','true','true'
    elif u<0.94: status,canon,cur='closed','true','true'
    elif u<0.97: status,canon,cur='open','false','true'
    else: status,canon,cur='open','true','false'
    sort_at=base+datetime.timedelta(days=random.random()*180,seconds=random.random()*86400)
    rows.append((jid,status,canon,sort_at.isoformat(),'{'+','.join(map(str,skills))+'}',len(skills),cur))
with open('/tmp/trackc-w1/jobs.csv','w',newline='') as f:
    w=csv.writer(f)
    for r in rows: w.writerow(r)
edf=[0]*(UNIVERSE+1); elig=0
for (jid,status,canon,sa,arr,sc,cur) in rows:
    if status=='open' and canon=='true' and cur=='true':
        elig+=1
        if arr!='{}':
            for x in arr.strip('{}').split(','):
                if x: edf[int(x)]+=1
with open('/tmp/trackc-w1/weights.csv','w',newline='') as f:
    w=csv.writer(f)
    for sid in range(1,UNIVERSE+1):
        wt=int(round(1000*math.log((elig+1)/(edf[sid]+1))+1000))
        w.writerow([sid,wt,edf[sid]])
top=sorted(range(1,UNIVERSE+1),key=lambda x:-edf[x])[:10]
print(f"eligible={elig} mean_skills={sum(r[5] for r in rows)/N:.2f}")
print("top10:",[(t,edf[t],round(edf[t]/elig,4)) for t in top])
def cand(q):
    qs=set(q); c=0
    for (jid,status,canon,sa,arr,sc,cur) in rows:
        if status=='open' and canon=='true' and cur=='true' and arr!='{}':
            s=set(int(x) for x in arr.strip('{}').split(',') if x)
            if s & qs: c+=1
    return c
print("cand {1,2,3}:",cand([1,2,3]))
rare=[i for i in range(1,UNIVERSE+1) if edf[i]>0 and edf[i]/elig<0.001][:5]
print("rare:",[(r,edf[r]) for r in rare],"cand3:",cand(rare[:3]))
# mixed 10-skill: pick 2 common + 4 mid + 4 tail-ish by df bands
mixed=[21,45,90,180,350,700,1200,2000,3200,5000]  # spread ranks, no top-20 commons
print("mixed10:",mixed,"cand:",cand(mixed))
print("single skill1 cand:",cand([1])," rare single:",cand([rare[0]]))
q200=list(range(1,201))
print("200-skill cand:",cand(q200))
import json
json.dump({"top3":top[:3],"rare":rare,"mixed10":mixed,"single":[1],"q200":q200,"eligible":elig},open('/tmp/trackc-w1/queries.json','w'),indent=1)
