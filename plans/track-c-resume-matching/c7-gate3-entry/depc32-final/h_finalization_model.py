"""DEP-C-32 finalization model v2 (Track C C7, 2026-12-09).

Derives effective S_skill (skill detail slots per source per listing
cycle) from the approved Track B reserve basis and finalizes tiered-H.

Approved B inputs (Uzair 2026-12-09; B Phase D REPORT.md + staged.py;
enrichment contract v1 CONTRACT_V1.md):
  R(N,S,T,pairs) = 1.25 * (1.0 + 0.0045*S + 0.00047*N
                           + T*(0.005 + 0.0000006*N + 0.001*pairs))
  N = same-company cross-source candidate-pool cardinality
  S = persistence segment size (adaptive <=500); T = touched in segment
  pairs = N/distinct_titles = 1/(1-density)  [estimated; skew-verified
  at integration]  reserve ceiling 12 s; task budget 15 s;
  subsequent-ops reserve 3.0 s. B25 locally supports (worst
  measured/reserve 0.65, disposable PG16/17, synthetic boards).
  Contract v1: per-run detail budget 20 fetches/source/listing run
  (D-5 hard cap); follow-up tasks enqueued immediately; per-source
  claim exclusion (one in-flight task per source); fetches run inside
  the task deadline under the persistence reserve; limiter shared with
  listing traffic, no separate quota.

S_skill derivation (headline = contract-v1 follow-up shape):
  A cycle (one listing run for the source) may execute sequential
  follow-up invocations (claim exclusion serializes per source).
  Each invocation: batch B=20 postings attempted; detail slots from
  derive_detail_budget (ported verbatim from connectors/context.py)
  with deadline=15, allowance=1.0 s, reserve_holdback =
  R(N_pool, S=B, T=B, pairs) + 3.0 subsequent; invocation duration =
  last detail finish + R + 3.0 (persist + subsequent after detail).
  Token bucket (rate, burst=max(1,int(2*rate))) persists across
  invocations within the cycle and refills during persist phases.
  S_skill = min(20, slots accumulated within cycle window C_s).
  Cycle windows {60, 300, 900, 3600} s [assumed cadences; per-platform
  cadence is a wiring input]. Rates {0.5 provisional default (U-03),
  1, 2, 5} rps. Listing-traffic limiter sharing sensitivity: listing
  consumes A_list admissions at cycle start [assumed 0 / 5].
  Legacy single-invocation shape (detail inside the listing
  invocation, segment S chosen max under R<=12) reported as
  sensitivity: it cannot sustain lambda=5 at N_pool>=1500, which is
  why contract v1's follow-up architecture is load-bearing.

Stability: lambda_new + f_fresh*N < S_skill*(1-p_t); claims use the
0.7 operating margin (demand <= 0.7*service). f_fresh(W) ~= c + 1/W,
c=0.05 assumed (B mechanics measured; change rate assumed).
p_t=0.05; lambda_new=5/cycle base (assumed), 0 sensitivity.
Joint pay+skill fetch: S_skill = gross slots. Disjoint-pay30
sensitivity: S_skill *= 0.7 (slots floored).

Labels: reserve/ceiling/budget/cap = approved, locally supported;
integrated (Step 6) + hosted verification retained; c, lambda,
cycle windows, pairs, listing-share = assumed/estimated.
"""
import json
import math

BUDGET_S = 15.0
CEILING_S = 12.0
SUBSEQUENT_S = 3.0
ALLOWANCE_S = 1.0
CAP = 20
BATCH = 20
PT = 0.05
C_CHANGE = 0.05
LAM = 5.0
MARGIN = 0.7


def reserve_s(n_pool, segment, touched, pairs):
    return 1.25 * (
        1.0 + 0.0045 * segment + 0.00047 * n_pool
        + touched * (0.005 + 0.0000006 * n_pool + 0.001 * pairs)
    )


def derive_slots(now, horizon, rate, tokens, burst, cap):
    """Port of context.derive_detail_budget; returns (slots, last_finish, tokens)."""
    t = now
    count = 0
    while count < cap:
        wait = 0.0 if tokens >= 1 else (1.0 - tokens) / rate
        finish = t + wait + ALLOWANCE_S
        if finish > horizon:
            break
        tokens = min(burst, tokens + (wait + ALLOWANCE_S) * rate) - 1.0
        t = finish
        count += 1
    return count, t, tokens


def s_skill_followup(n_pool, pairs, rate, cycle_s, listing_admissions=0):
    burst = max(1, int(rate * 2))
    r = reserve_s(n_pool, BATCH, BATCH, pairs)
    if r > CEILING_S:
        return {"S_skill": 0, "R_batch": round(r, 3), "invocations": 0,
                "note": "batch reserve exceeds 12s ceiling; segment must shrink"}
    horizon = BUDGET_S - (r + SUBSEQUENT_S)
    tokens = float(burst)
    # listing traffic admissions at cycle start (shared limiter sensitivity)
    tokens = max(0.0, tokens - listing_admissions)
    elapsed = 0.0
    slots_total = 0
    invocations = 0
    slots_per_inv = []
    while slots_total < CAP and elapsed < cycle_s:
        slots, last_finish, tokens = derive_slots(
            0.0, horizon, rate, tokens, burst, CAP - slots_total)
        if slots == 0:
            break
        duration = last_finish + r + SUBSEQUENT_S
        if elapsed + duration > cycle_s and invocations > 0:
            break
        elapsed += duration
        slots_total += slots
        invocations += 1
        slots_per_inv.append(slots)
        # token refill during persist+subsequent phase already inside
        # duration accounting: refill over (r + SUBSEQUENT) at rate
        tokens = min(burst, tokens + (r + SUBSEQUENT_S) * rate)
    return {"S_skill": slots_total, "R_batch": round(r, 3),
            "invocations": invocations, "slots_per_inv": slots_per_inv,
            "elapsed_s": round(elapsed, 1)}


def s_skill_legacy(n_pool, pairs, touched_frac, rate, listing_s=1.0):
    budget = min(CEILING_S, BUDGET_S - SUBSEQUENT_S)
    chosen = None
    for s in range(500, 0, -1):
        t = max(1, math.ceil(touched_frac * s))
        if reserve_s(n_pool, s, t, pairs) <= budget:
            chosen = (s, t, reserve_s(n_pool, s, t, pairs))
            break
    if chosen is None:
        return {"S_skill": 0, "S_seg": None, "R": None}
    s, t, r = chosen
    burst = max(1, int(rate * 2))
    slots, _, _ = derive_slots(listing_s, BUDGET_S - (r + SUBSEQUENT_S),
                               rate, float(burst), burst, CAP)
    return {"S_skill": slots, "S_seg": s, "T": t, "R": round(r, 3)}


def n_max(s_skill, f, lam=LAM, margin=1.0):
    return (margin * s_skill * (1 - PT) - lam) / f


def w_min(n, s_skill, lam=LAM, margin=1.0, c=C_CHANGE):
    budget = margin * s_skill * (1 - PT) - lam - c * n
    if budget <= 0:
        return None
    return n / budget


F_CASES = {"planning_0.20": 0.20, "spike_0.30": 0.30, "change_only_0.05": 0.05,
           "steady_measured_0.183": 0.183}
N_POOLS = [140, 500, 1500, 5000, 10000]
PAIRS_CASES = {"pairs1": 1.0, "pairs2_d50": 2.0, "pairs10_d90": 10.0,
               "pairs100_d99": 100.0, "pairs200_d995": 200.0}
RATES = [0.5, 1.0, 2.0, 5.0]
CYCLES = [60, 300, 900, 3600]
TIER_NS = [50, 70, 110, 140, 250, 500]

out = {"followup": [], "legacy": [], "n_max": [], "tiers": []}

for n_pool in N_POOLS:
    for pname, pairs in PAIRS_CASES.items():
        for rate in RATES:
            for cycle in CYCLES:
                r = s_skill_followup(n_pool, pairs, rate, cycle)
                out["followup"].append({"N_pool": n_pool, "pairs_case": pname,
                                        "pairs": pairs, "rate_rps": rate,
                                        "cycle_s": cycle, **r})
for n_pool in N_POOLS:
    for rate in RATES:
        out["legacy"].append({"N_pool": n_pool, "rate_rps": rate,
                              **s_skill_legacy(n_pool, 1.0, 0.05, rate)})


def headline_s(n_pool, pairs, rate, cycle):
    return s_skill_followup(n_pool, pairs, rate, cycle)["S_skill"]


# Headline planning basis: cycle 300 s (labelled assumption; 60 s shown
# as tight-cadence sensitivity), N_pool 5000 planning pool.
for rate in RATES:
    for cycle in CYCLES:
        ss = headline_s(5000, 1.0, rate, cycle)
        for fname, f in F_CASES.items():
            out["n_max"].append(
                {"rate_rps": rate, "cycle_s": cycle, "N_pool": 5000,
                 "S_skill": ss, "f_case": fname, "f": f,
                 "N_max_boundary": round(n_max(ss, f), 1),
                 "N_max_margin07": round(n_max(ss, f, margin=MARGIN), 1),
                 "N_max_lam0_boundary": round(n_max(ss, f, lam=0.0), 1)})

for rate in RATES:
    for cycle in [300, 60]:
        ss = headline_s(5000, 1.0, rate, cycle)
        for n in TIER_NS:
            w_b = w_min(n, ss)
            w_m = w_min(n, ss, margin=MARGIN)
            out["tiers"].append(
                {"rate_rps": rate, "cycle_s": cycle, "S_skill": ss, "N": n,
                 "W_min_boundary": (round(w_b, 1) if w_b else None),
                 "W_claims_margin07": (math.ceil(w_m) if w_m else None),
                 "change_only_demand": round(C_CHANGE * n, 1),
                 "service": round(ss * (1 - PT), 2),
                 "service_margin07": round(MARGIN * ss * (1 - PT), 2)})

json.dump(out, open("h_finalization_results.json", "w"), indent=1)

print("== followup S_skill (pairs=1) ==")
for r in out["followup"]:
    if r["pairs"] == 1.0:
        print(f"Npool={r['N_pool']:6d} rate={r['rate_rps']} cycle={r['cycle_s']:5d} "
              f"R={r['R_batch']} inv={r['invocations']} per_inv={r['slots_per_inv']} S={r['S_skill']}")
print("== pairs skew (Npool=5000, cycle=300) ==")
for r in out["followup"]:
    if r["N_pool"] == 5000 and r["cycle_s"] == 300:
        print(f"{r['pairs_case']:12s} rate={r['rate_rps']} R={r['R_batch']} inv={r['invocations']} S={r['S_skill']}")
print("== legacy single-invocation (refresh) ==")
for r in out["legacy"]:
    print(r)
print("== tiers ==")
for r in out["tiers"]:
    print(f"rate={r['rate_rps']} cycle={r['cycle_s']} S={r['S_skill']} N={r['N']:4d} "
          f"Wb={r['W_min_boundary']} Wclaims={r['W_claims_margin07']}")
print("== N_max planning ==")
for r in out["n_max"]:
    if r["f_case"] == "planning_0.20":
        print(r)
