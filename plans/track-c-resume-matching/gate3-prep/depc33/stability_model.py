"""DEP-C-33 stability re-check model (Track C, JI-PROMPT-2026-12-08-05/-07).

Unified stability condition (reconciles W3 failure-f with B freshness-f):
  demand  = lambda_new + f_fresh * N_enriched        [postings/cycle needing a detail fetch]
  service = S_skill * (1 - p_t)                      [successful fetches/cycle]
  stable iff demand < service   <=>   lambda_new < S_skill*(1-p_t) - f_fresh*N
Task-literal form lambda < S_skill*(1-f) is the special case lambda=lambda_new,
f = combined derating; we report both.
Inputs labelled: B freshness mechanics MEASURED (disposable PG16, assumed 5% change rate);
change rate ASSUMED; S_skill from W3 scenarios (simulation/estimated); p_t W3/B scenarios.
"""
import json

S_CASES = {  # S_skill slots/run (W3): joint fetch = gross; disjoint pay30 = gross*0.7
    "joint_gross20": 20, "joint_deadline16": 16, "joint_deadline12": 12, "joint_deadline8": 8,
    "disjoint_pay30_gross20": 14, "disjoint_pay30_gross16": 11, "disjoint_pay30_gross12": 8,
}
F_CASES = {"planning_0.20": 0.20, "spike_0.30": 0.30, "change_only_0.05": 0.05,
           "expiry_only_W6_0.167": 1/6, "steady_measured_0.183": 0.183}
PT_CASES = [0.05, 0.10, 0.20]
LAM_CASES = [0, 5]
N_CASES = [110, 140, 250, 500]

def n_max(S, f, pt, lam):
    return (S*(1-pt) - lam) / f

rows = []
for sname, S in S_CASES.items():
    for fname, f in F_CASES.items():
        for pt in PT_CASES:
            for lam in LAM_CASES:
                nm = n_max(S, f, pt, lam)
                rows.append({"S_case": sname, "S_skill": S, "f_case": fname, "f": round(f,4),
                             "p_t": pt, "lambda_new": lam, "N_max_sustainable": round(nm,1),
                             "stable_at_N": {str(N): (lam + f*N) < S*(1-pt) for N in N_CASES},
                             "margin_at_N500": round(S*(1-pt) - lam - f*500, 2)})

# Required freshness window W for expiry+change: f(W) ~= c + 1/W (components approx additive, B table)
def w_required(N, S, pt, lam, c=0.05):
    budget_for_expiry = S*(1-pt) - lam - c*N
    if budget_for_expiry <= 0:
        return None  # change-only demand alone exceeds service
    return N / budget_for_expiry

w_rows = []
for N in N_CASES:
    for sname, S in [("joint_gross20",20),("joint_deadline12",12),("disjoint_pay30_gross20",14)]:
        for lam in LAM_CASES:
            w_rows.append({"N": N, "S_case": sname, "p_t": 0.05, "lambda_new": lam,
                           "W_min_cycles": (round(w_required(N,S,0.05,lam),1) if w_required(N,S,0.05,lam) else None),
                           "change_only_demand": round(0.05*N,1), "service": round(S*0.95,2)})

# Task-literal check: lambda < S(1-f) at planning f, lambda = total demand incl freshness
lit = []
for sname, S in S_CASES.items():
    for fname, f in F_CASES.items():
        lit.append({"S_case": sname, "f_case": fname, "S_times_1minus_f": round(S*(1-f),2),
                    "lambda_total_at_N500_lam5": round(5 + f*500,1)})

out = {"n_max_rows": rows, "w_required": w_rows, "literal_form": lit}
json.dump(out, open("stability_results.json","w"), indent=1)
for r in rows:
    if r["p_t"]==0.05 and r["lambda_new"]==5:
        print(r["S_case"], r["f_case"], "Nmax=", r["N_max_sustainable"], "stable:", r["stable_at_N"])
print("--- W required (p_t=0.05) ---")
for r in w_rows: print(r)
