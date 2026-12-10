#!/usr/bin/env python3
"""W3 / M25 realistic convergence model for JobIndex Track C (JI-PROMPT-2026-12-08-05).

Self-authored discrete-run simulation (Python stdlib only). Analytical/simulation
work only: no repo code is executed, no live requests are made. Every output is
SIMULATION / ESTIMATED under the assumptions recorded in RESULTS.md; nothing here
is measured production behaviour (Track B M29 evidence separation).

Model summary
-------------
One "run" = one extraction task execution for a source (a scheduled refresh or a
bounded enrichment follow-up per Track B Gate 4). Wall-clock translation is kept
separate and uses Track B M22 vocabulary (upstream polling frequency, scheduler
frequency, upstream detection latency, database visibility latency).

Per-posting skill-extraction state machine (Track C M19):
    pending -> success | failed(retryable) | budget_deferred | unavailable
    success --(description_hash or dict_version change)--> outdated/pending
    failed  --(backoff elapsed)--> pending (retry-eligible, never skippable)
    failed  --(attempts == max_attempts)--> terminal_failed (resolved, labelled)
Skip rule: a posting in `success` for the current (description_hash, dict_version)
consumes zero detail slots and zero extraction attempts.

Per-run slot derivation (D-5, Track C M5/M10, Track B M6/M24):
    gross_slots = min(20, deadline_slots, quota_slots)
    deadline_slots = floor(max(0, task_budget_s - listing_elapsed_s
                                 - persistence_reserve_s) / per_call_cost_s)
    skill_slots = gross_slots - pay_slots_used   (shared 20/run counter, M5)

Attempt discipline (M19 / Track B Gate 4): at most 1 attempt per posting per run,
bounded total attempts per posting per listing version, exponential backoff in
runs, deferred/failed (oldest first) take priority over new postings.

Reproducibility: every stochastic scenario is seeded; `python3 model.py`
regenerates results.json and tables.md deterministically.
"""

from __future__ import annotations

import heapq
import json
import math
import random
import statistics
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# Constants grounded in the approved prompts (labels in RESULTS.md)
# ---------------------------------------------------------------------------
DETAIL_BUDGET_MAX = 20          # D-5: 20/run maximum, further constrained
EXTRACTION_MS_PER_JOB = 4.81    # measured (disposable, token-hash)
TASK_BUDGET_S = 15.0            # Track B: 15 s per task (20 s dispatch, 30 s maxDuration)
BOARD_N = 500                   # reference detail board (M19/M25 benchmark board)
MAX_ATTEMPTS = 5                # bounded total attempts per posting per version (model choice)
MAX_RUNS = 340                  # simulation horizon; non-convergence reported, not hidden


def backoff_delay_runs(failed_attempt_number: int) -> int:
    """Runs to wait before the next attempt after failure #k (1-based): 1,2,4,4,..."""
    return min(2 ** (failed_attempt_number - 1), 4)


def deadline_slots(task_budget_s: float, listing_elapsed_s: float,
                   persistence_reserve_s: float, per_call_cost_s: float) -> int:
    """Track B derive_detail_budget shape: remaining budget / per-call cost."""
    remaining = task_budget_s - listing_elapsed_s - persistence_reserve_s
    if remaining <= 0 or per_call_cost_s <= 0:
        return 0
    return int(remaining // per_call_cost_s)


def listing_capacity(task_budget_s: float, persistence_reserve_s: float,
                     extraction_ms: float = EXTRACTION_MS_PER_JOB) -> int:
    """Postings a listing board can skill-extract in one run (CPU-bound only)."""
    return int((task_budget_s - persistence_reserve_s) * 1000 // extraction_ms)


# ---------------------------------------------------------------------------
# Analytical bounds (fluid / deterministic envelopes)
# ---------------------------------------------------------------------------
def fluid_runs_no_arrivals(n: int, skill_slots: float, f: float) -> float:
    """Expected runs to N successes ignoring backoff idle time and tail effects."""
    mu = skill_slots * (1.0 - f)
    return math.inf if mu <= 0 else n / mu


def fluid_runs_to_empty(n: int, skill_slots: float, f: float, lam: float) -> float:
    """Runs until backlog empties when arrivals add `lam` postings/run.

    Solves N + lam*T = mu*T  =>  T = N / (mu - lam).  Stable iff lam < mu.
    """
    mu = skill_slots * (1.0 - f)
    return math.inf if lam >= mu else n / (mu - lam)


def attempts_bound_runs(n: int, skill_slots: int, f: float) -> int:
    """ceil(N / (S*(1-f))): the M25 headline form without arrivals."""
    mu = skill_slots * (1.0 - f)
    return math.inf if mu <= 0 else math.ceil(n / mu)


def negbin_attempts_quantile(n: int, f: float, q: float) -> float:
    """Normal approx. to attempts needed for N successes (NegBin mean/var).

    attempts ~ NegBin(N, 1-f): mean N/(1-f), var N*f/(1-f)^2. Used only as an
    analytical cross-check for the simulated tail; labelled estimated.
    """
    if f <= 0:
        return float(n)
    mean = n / (1.0 - f)
    sd = math.sqrt(n * f) / (1.0 - f)
    z = {0.5: 0.0, 0.9: 1.2816, 0.99: 2.3263}[q]
    return mean + z * sd


def starvation_bound_runs(position_k: int, skill_slots: int,
                          max_attempts: int = MAX_ATTEMPTS) -> int:
    """Provable (loose) resolution bound for the k-th posting under oldest-first.

    The first k postings consume at most k*max_attempts attempts in total, and a
    posting's own retries add at most (max_attempts-1) backoff gaps of <=4 runs.
    bound(k) = ceil(k*max_attempts / S) + (max_attempts-1)*4.
    """
    if skill_slots <= 0:
        return math.inf
    return math.ceil(position_k * max_attempts / skill_slots) + (max_attempts - 1) * 4


def first_attempt_bound_runs(position_k: int, skill_slots: int) -> int:
    """Under oldest-first with stored-state eligibility, posting k is first
    attempted within ceil(k/S) runs (retries of older postings can delay this
    only via the attempts bound above; with f=0 this bound is exact)."""
    if skill_slots <= 0:
        return math.inf
    return math.ceil(position_k / skill_slots)


# ---------------------------------------------------------------------------
# Posting + simulator
# ---------------------------------------------------------------------------
@dataclass
class Posting:
    pid: int
    board: str
    state: str = "pending"          # pending|success|failed|terminal_failed|unavailable
    enqueue_run: int = 0            # run index when it (re-)entered the backlog
    attempts: int = 0
    next_retry_run: int = 0
    poison: bool = False            # permanently failing detail route
    first_attempt_run: int | None = None
    success_run: int | None = None
    first_success_run: int | None = None   # first success for current cohort (wait metric)
    cohort_enqueue_run: int = 0
    initial_cohort: bool = True
    pay_needs_detail: bool = False  # explicit pay-queue model only
    pay_next_eligible_run: int = 0


@dataclass
class RunCounters:
    run: int
    gross_slots: int = 0
    pay_slots_used: int = 0
    skill_slots: int = 0
    attempted: int = 0
    succeeded: int = 0
    failed: int = 0
    deferred: int = 0               # eligible but not attempted (budget)
    backlog_end: int = 0
    arrivals: int = 0


@dataclass
class SimResult:
    scenario: str
    seed: int
    t95: int | None = None
    t99: int | None = None
    t100_success: int | None = None     # all initial-cohort postings success
    t_resolved: int | None = None       # all initial postings success|terminal
    t_empty: int | None = None          # first run ending with zero backlog
    total_attempts: int = 0
    total_failures: int = 0
    terminal_failures: int = 0
    max_wait_runs: int = 0              # max (success_run - enqueue_run) initial cohort
    final_backlog: int = 0
    backlog_slope_last50: float = 0.0   # postings/run over last 50 runs (divergence check)
    counters: list = field(default_factory=list)
    per_board_t100: dict = field(default_factory=dict)
    jain_fairness: float | None = None


def _poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    # Knuth for small lam, normal approx. for large lam (seeded, reproducible).
    if lam < 30:
        limit = math.exp(-lam)
        k, p = 0, 1.0
        while True:
            p *= rng.random()
            if p <= limit:
                return k
            k += 1
    return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))


def simulate(
    scenario: str,
    seed: int = 1,
    boards: dict[str, int] | None = None,
    gross_slots: int = DETAIL_BUDGET_MAX,
    pay_fraction: float = 0.0,
    pay_mode: str = "fraction",
    pay_freshness_horizon: int = 50,
    failure_rate: float = 0.0,
    poison_fraction: float = 0.0,
    lam: float = 0.0,
    change_share: float = 0.5,
    fairness: str = "oldest_first",
    quota_total: int | None = None,
    dict_bump_at_run: int | None = None,
    outage_period: int = 0,
    outage_length: int = 0,
    cadence_k: int = 1,
    arrival_board_weights: list[float] | None = None,
    max_runs: int = MAX_RUNS,
) -> SimResult:
    """Discrete-run simulation. Milestones use ever-succeeded semantics: T100 is
    the first run by which every cohort posting has succeeded at least once for
    its current version (the FIFO initial-cohort quantity); simultaneous
    emptiness is reported separately as T_empty. With lambda=0 they coincide
    up to the final run."""
    rng = random.Random(seed)
    boards = boards or {"board": BOARD_N}
    board_names = list(boards.keys())
    postings: dict[int, Posting] = {}
    heaps: dict[str, list] = {b: [] for b in board_names}   # (enqueue_run, pid)
    global_heap: list = []
    success_pids: list[int] = []                            # for change arrivals
    pid = 0
    backlog = 0
    for bname, n in boards.items():
        for _ in range(n):
            pid += 1
            p = Posting(pid=pid, board=bname, enqueue_run=0,
                        poison=(rng.random() < poison_fraction), pay_needs_detail=True)
            postings[pid] = p
            heapq.heappush(heaps[bname], (0, pid))
            heapq.heappush(global_heap, (0, pid))
            backlog += 1
    cohort_ids = set(postings.keys())
    cohort_ever_success: set[int] = set()
    cohort_ever_resolved: set[int] = set()
    board_cohort_total = {b: boards[b] for b in board_names}
    board_ever_success: dict[str, set[int]] = {b: set() for b in board_names}
    next_pid = pid
    res = SimResult(scenario=scenario, seed=seed)
    backlog_history: list[int] = []
    service_by_board: dict[str, int] = {b: 0 for b in board_names}
    rr_cursor = 0
    bumped = False

    def push(p: Posting) -> None:
        heapq.heappush(heaps[p.board], (p.enqueue_run, p.pid))
        heapq.heappush(global_heap, (p.enqueue_run, p.pid))

    def eligible(p: Posting, run: int) -> bool:
        return p.state == "pending" or (p.state == "failed" and run >= p.next_retry_run)

    def record_success(p: Posting, run: int) -> None:
        nonlocal backlog
        p.state = "success"
        p.success_run = run
        if p.first_success_run is None:
            p.first_success_run = run
        backlog -= 1
        success_pids.append(p.pid)
        if p.pid in cohort_ids:
            cohort_ever_success.add(p.pid)
            cohort_ever_resolved.add(p.pid)
            board_ever_success[p.board].add(p.pid)

    def record_failure(p: Posting, run: int, counters: RunCounters) -> None:
        nonlocal backlog
        counters.failed += 1
        res.total_failures += 1
        if p.attempts >= MAX_ATTEMPTS:
            p.state = "terminal_failed"
            backlog -= 1
            if p.pid in cohort_ids:
                cohort_ever_resolved.add(p.pid)
        else:
            p.state = "failed"
            p.next_retry_run = run + backoff_delay_runs(p.attempts)
            push(p)

    def attempt(p: Posting, run: int, f_run: float, counters: RunCounters) -> None:
        p.attempts += 1
        if p.first_attempt_run is None:
            p.first_attempt_run = run
        counters.attempted += 1
        res.total_attempts += 1
        service_by_board[p.board] += 1
        if p.poison or rng.random() < f_run:
            record_failure(p, run, counters)
        else:
            counters.succeeded += 1
            record_success(p, run)
            if pay_mode == "explicit_joint":
                # coordinated single fetch: the detail payload satisfies pay too
                p.pay_needs_detail = False
                p.pay_next_eligible_run = run + pay_freshness_horizon

    def pop_eligible(heap: list, run: int, want: int) -> list[Posting]:
        chosen: list[Posting] = []
        held: list[tuple[int, int]] = []
        seen: set[int] = set()
        while heap and len(chosen) < want:
            enq, ppid = heapq.heappop(heap)
            if ppid in seen:
                continue
            seen.add(ppid)
            p = postings[ppid]
            if p.state in ("success", "terminal_failed"):
                continue  # lazy deletion
            if eligible(p, run):
                chosen.append(p)
            else:
                held.append((enq, ppid))  # failed, backoff not elapsed
        for item in held:
            heapq.heappush(heap, item)
        return chosen

    def heap_backlog(heap: list, run: int) -> int:
        # count distinct eligible entries without mutating (small heaps in fairness scenarios)
        seen: set[int] = set()
        n = 0
        for _, ppid in heap:
            if ppid in seen:
                continue
            seen.add(ppid)
            if eligible(postings[ppid], run):
                n += 1
        return n

    for run in range(1, max_runs + 1):
        counters = RunCounters(run=run)

        if dict_bump_at_run is not None and run == dict_bump_at_run and not bumped:
            bumped = True
            success_pids.clear()
            cohort_ids = set()
            for p in postings.values():
                if p.state == "success":
                    p.state = "pending"
                    p.attempts = 0
                    p.enqueue_run = run
                    p.success_run = None
                    p.first_success_run = None
                    p.cohort_enqueue_run = run
                    p.first_attempt_run = None
                    backlog += 1
                    push(p)
                if p.state == "pending":
                    cohort_ids.add(p.pid)
            cohort_ever_success = set()
            cohort_ever_resolved = set()
            board_cohort_total = {b: sum(1 for ppid in cohort_ids
                                         if postings[ppid].board == b) for b in board_names}
            board_ever_success = {b: set() for b in board_names}
            res.t95 = res.t99 = res.t100_success = res.t_resolved = None
            res.per_board_t100 = {}

        # arrivals
        n_arr = _poisson(rng, lam)
        counters.arrivals = n_arr
        for _ in range(n_arr):
            if success_pids and rng.random() < change_share:
                idx = rng.randrange(len(success_pids))
                ppid = success_pids[idx]
                success_pids[idx] = success_pids[-1]
                success_pids.pop()
                p = postings[ppid]
                if p.state != "success":
                    continue
                p.state = "pending"
                p.attempts = 0
                p.enqueue_run = run
                p.success_run = None
                p.first_attempt_run = None
                backlog += 1
                push(p)
            else:
                next_pid += 1
                if arrival_board_weights:
                    bname = rng.choices(board_names, weights=arrival_board_weights)[0]
                else:
                    bname = rng.choice(board_names)
                p = Posting(pid=next_pid, board=bname, enqueue_run=run,
                            poison=(rng.random() < poison_fraction),
                            initial_cohort=False, pay_needs_detail=True)
                postings[next_pid] = p
                backlog += 1
                push(p)

        scheduled = (run % cadence_k == 0) if cadence_k > 1 else True
        gross = (quota_total if quota_total is not None else gross_slots) if scheduled else 0
        counters.gross_slots = gross
        outage = outage_period > 0 and (run % outage_period) < outage_length
        f_run = 1.0 if outage else failure_rate

        # pay competition
        pay_used = 0
        attempted_this_run: set[int] = set()
        if gross > 0:
            if pay_mode == "fraction":
                pay_used = int(round(pay_fraction * gross))
            elif pay_mode in ("explicit_joint", "explicit_disjoint"):
                pay_due = [p for p in postings.values()
                           if p.pay_needs_detail and run >= p.pay_next_eligible_run
                           and p.state != "terminal_failed"]
                if pay_mode == "explicit_joint":
                    pay_budget = gross
                    pay_served = sorted(pay_due, key=lambda p: (p.pay_next_eligible_run, p.pid))[:pay_budget]
                else:
                    pay_budget = int(round(pay_fraction * gross)) if pay_fraction > 0 else gross
                    pay_served = sorted(pay_due, key=lambda p: (p.enqueue_run, p.pid))[:pay_budget]
                for p in pay_served:
                    pay_used += 1
                    p.pay_needs_detail = False
                    p.pay_next_eligible_run = run + pay_freshness_horizon
                    if pay_mode == "explicit_joint" and eligible(p, run):
                        attempted_this_run.add(p.pid)
                        attempt(p, run, f_run, counters)
                for p in postings.values():
                    if not p.pay_needs_detail and run >= p.pay_next_eligible_run \
                            and p.state == "success":
                        p.pay_needs_detail = True
        counters.pay_slots_used = pay_used
        skill_slots = max(0, gross - pay_used)
        counters.skill_slots = skill_slots

        # skill attempts
        if fairness == "listing_order_blind":
            eligible_before = sum(1 for p in postings.values() if eligible(p, run))
        elif quota_total is not None and len(board_names) > 1 and fairness != "global_fifo":
            eligible_before = sum(heap_backlog(heaps[b], run) for b in board_names)
        else:
            eligible_before = heap_backlog(global_heap, run)
        if skill_slots > 0:
            chosen: list[Posting] = []
            if fairness == "listing_order_blind":
                listing = [postings[i] for i in sorted(postings.keys())]
                head = listing[:skill_slots]
                chosen = [p for p in head if eligible(p, run)]
                wasted = len(head) - len(chosen)
                leftover = skill_slots - len(head)
                if leftover > 0:
                    tail = [p for p in listing[skill_slots:] if eligible(p, run)]
                    chosen.extend(tail[:leftover])
                counters.deferred += wasted
            elif quota_total is not None and len(board_names) > 1:
                if fairness == "global_fifo":
                    chosen = pop_eligible(global_heap, run, skill_slots)
                    # keep per-board heaps consistent lazily (state checks handle it)
                else:
                    bl = {b: heap_backlog(heaps[b], run) for b in board_names}
                    alloc: dict[str, int] = {b: 0 for b in board_names}
                    if fairness == "round_robin":
                        remaining = skill_slots
                        order = board_names[rr_cursor:] + board_names[:rr_cursor]
                        rr_cursor = (rr_cursor + 1) % len(board_names)
                        while remaining > 0:
                            progressed = False
                            for b in order:
                                if remaining <= 0:
                                    break
                                if bl[b] > alloc[b]:
                                    alloc[b] += 1
                                    remaining -= 1
                                    progressed = True
                            if not progressed:
                                break
                    elif fairness == "proportional":
                        total_bl = sum(bl.values())
                        if total_bl > 0:
                            for b in board_names:
                                alloc[b] = min(bl[b], int(skill_slots * bl[b] / total_bl))
                            leftover = skill_slots - sum(alloc.values())
                            for b in sorted(board_names, key=lambda x: -bl[x]):
                                while leftover > 0 and alloc[b] < bl[b]:
                                    alloc[b] += 1
                                    leftover -= 1
                    elif fairness == "strict_priority":
                        remaining = skill_slots
                        for b in board_names:
                            take = min(remaining, bl[b])
                            alloc[b] = take
                            remaining -= take
                    for b in board_names:
                        if alloc[b] > 0:
                            chosen.extend(pop_eligible(heaps[b], run, alloc[b]))
            else:
                chosen = pop_eligible(global_heap, run, skill_slots)
            for p in chosen:
                if p.pid in attempted_this_run:
                    continue
                attempted_this_run.add(p.pid)
                attempt(p, run, f_run, counters)

        counters.deferred += max(0, eligible_before - counters.attempted)
        counters.backlog_end = backlog
        backlog_history.append(backlog)
        res.counters.append(counters)

        n_cohort = len(cohort_ids)
        if n_cohort:
            if res.t95 is None and len(cohort_ever_success) >= math.ceil(0.95 * n_cohort):
                res.t95 = run
            if res.t99 is None and len(cohort_ever_success) >= math.ceil(0.99 * n_cohort):
                res.t99 = run
            if res.t100_success is None and len(cohort_ever_success) == n_cohort:
                res.t100_success = run
            if res.t_resolved is None and len(cohort_ever_resolved) == n_cohort:
                res.t_resolved = run
            for b in board_names:
                if b not in res.per_board_t100 and board_cohort_total.get(b, 0) > 0 \
                        and len(board_ever_success[b]) == board_cohort_total[b]:
                    res.per_board_t100[b] = run
        if res.t_empty is None and backlog == 0 and run > (dict_bump_at_run or 0):
            res.t_empty = run

        if lam == 0 and backlog == 0 and res.t_resolved is not None \
                and (dict_bump_at_run is None or bumped):
            break
        if lam > 0 and res.t_empty is not None and res.t_resolved is not None:
            break
        if lam > 0 and res.t_resolved is not None and run >= res.t_resolved + 80:
            # stop only if backlog is not draining materially; stable-but-slow
            # regimes continue to T_empty or the horizon
            slope = ((backlog_history[-1] - backlog_history[-50]) / 49.0
                     if len(backlog_history) >= 50 else 0.0)
            if slope >= -0.5:
                break

    cohort = [postings[i] for i in cohort_ids]
    waits = [(p.first_success_run - p.cohort_enqueue_run) for p in cohort
             if p.first_success_run is not None]
    res.max_wait_runs = max(waits) if waits else 0
    res.terminal_failures = sum(1 for p in cohort if p.state == "terminal_failed")
    res.final_backlog = backlog_history[-1] if backlog_history else 0
    if len(backlog_history) >= 50:
        res.backlog_slope_last50 = (backlog_history[-1] - backlog_history[-50]) / 49.0
    shares = [service_by_board[b] for b in board_names]
    if len(shares) > 1 and sum(shares) > 0:
        s1, s2 = sum(shares), sum(s * s for s in shares)
        res.jain_fairness = (s1 * s1) / (len(shares) * s2)
    return res


# ---------------------------------------------------------------------------
# Scenario runner + aggregation
# ---------------------------------------------------------------------------
def run_scenario(name: str, seeds: list[int], **kwargs) -> dict:
    results = [simulate(name, seed=s, **kwargs) for s in seeds]

    def agg(attr: str):
        vals = [getattr(r, attr) for r in results]
        done = [v for v in vals if v is not None]
        if not done:
            return {"median": None, "p90": None, "min": None, "max": None,
                    "converged_seeds": 0, "seeds": len(vals)}
        done_sorted = sorted(done)
        p90 = done_sorted[min(len(done_sorted) - 1, math.ceil(0.9 * len(done_sorted)) - 1)]
        return {"median": statistics.median(done), "p90": p90,
                "min": min(done), "max": max(done),
                "converged_seeds": len(done), "seeds": len(vals)}

    out = {
        "scenario": name,
        "t95": agg("t95"), "t99": agg("t99"),
        "t100_success": agg("t100_success"), "t_resolved": agg("t_resolved"),
        "t_empty": agg("t_empty"),
        "max_wait_median": statistics.median([r.max_wait_runs for r in results]),
        "terminal_failures_median": statistics.median([r.terminal_failures for r in results]),
        "final_backlog_median": statistics.median([r.final_backlog for r in results]),
        "backlog_slope_median": statistics.median([r.backlog_slope_last50 for r in results]),
        "per_board_t100": {b: (statistics.median([r.per_board_t100[b] for r in results
                                                  if b in r.per_board_t100])
                               if any(b in r.per_board_t100 for r in results) else None)
                           for b in (kwargs.get("boards") or {"board": BOARD_N})},
        "jain_median": (statistics.median([r.jain_fairness for r in results
                                           if r.jain_fairness is not None])
                        if any(r.jain_fairness is not None for r in results) else None),
        "total_attempts_median": statistics.median([r.total_attempts for r in results]),
    }
    return out


SEEDS = list(range(1, 21))  # 20 seeds for stochastic scenarios


def main() -> None:
    results: dict[str, dict] = {}
    det = [1]  # deterministic scenarios need one seed

    # (a) best case — must reproduce 25 runs / 500
    results["a_best_case"] = run_scenario("a_best_case", det, gross_slots=20)
    # listing board (CPU-bound): capacity from measured 4.81 ms/job
    cap = listing_capacity(TASK_BUDGET_S, persistence_reserve_s=5.0)
    results["a2_listing_board"] = {
        "scenario": "a2_listing_board", "capacity_per_run": cap,
        "runs_for_500": math.ceil(500 / cap), "runs_for_5000": math.ceil(5000 / cap),
        "capacity_reserve10s": listing_capacity(TASK_BUDGET_S, 10.0),
    }
    # (b) shared pay enrichment, sustained fraction of gross slots
    results["b1_pay30"] = run_scenario("b1_pay30", det, gross_slots=20, pay_fraction=0.30)
    results["b2_pay60"] = run_scenario("b2_pay60", det, gross_slots=20, pay_fraction=0.60)
    results["b3_pay_explicit_joint"] = run_scenario(
        "b3_pay_explicit_joint", det, gross_slots=20, pay_mode="explicit_joint",
        pay_fraction=0.30, pay_freshness_horizon=50)
    results["b3b_pay_joint_fresh15_lambda5"] = run_scenario(
        "b3b_pay_joint_fresh15_lambda5", SEEDS, gross_slots=20,
        pay_mode="explicit_joint", pay_freshness_horizon=15, lam=5.0)
    results["b3c_pay_joint_fresh50_lambda5"] = run_scenario(
        "b3c_pay_joint_fresh50_lambda5", SEEDS, gross_slots=20,
        pay_mode="explicit_joint", pay_freshness_horizon=50, lam=5.0)
    results["b4_pay_explicit_disjoint"] = run_scenario(
        "b4_pay_explicit_disjoint", det, gross_slots=20, pay_mode="explicit_disjoint",
        pay_fraction=0.30, pay_freshness_horizon=50)
    # (c) deadline-derived effective budgets
    for s in (16, 12, 8):
        results[f"c_deadline_{s}"] = run_scenario(f"c_deadline_{s}", det, gross_slots=s)
    # (d) transient failures (+ poison variant, + correlated outage variant)
    for f in (0.05, 0.10, 0.20):
        results[f"d_fail_{int(f*100)}"] = run_scenario(
            f"d_fail_{int(f*100)}", SEEDS, gross_slots=20, failure_rate=f)
    results["d_fail10_poison1"] = run_scenario(
        "d_fail10_poison1", SEEDS, gross_slots=20, failure_rate=0.10, poison_fraction=0.01)
    results["d_outage"] = run_scenario(
        "d_outage", SEEDS, gross_slots=20, failure_rate=0.05,
        outage_period=20, outage_length=2)
    # (e) arrivals
    for lam in (5, 20, 50):
        results[f"e_lambda_{lam}"] = run_scenario(
            f"e_lambda_{lam}", SEEDS, gross_slots=20, lam=float(lam))
    results["e_lambda5_fail10"] = run_scenario(
        "e_lambda5_fail10", SEEDS, gross_slots=20, lam=5.0, failure_rate=0.10)
    # (f) two-board fairness contention, shared platform quota 20/run
    two = {"boardA": 500, "boardB": 500}
    for pol in ("round_robin", "proportional", "strict_priority", "global_fifo"):
        results[f"f_{pol}"] = run_scenario(
            f"f_{pol}", det, boards=two, quota_total=20, fairness=pol)
    asym = {"boardA": 500, "boardB": 100}
    for pol in ("round_robin", "proportional", "strict_priority"):
        results[f"f_asym_{pol}"] = run_scenario(
            f"f_asym_{pol}", det, boards=asym, quota_total=20, fairness=pol)
    results["f_strict_lambdaA"] = run_scenario(
        "f_strict_lambdaA", SEEDS, boards=two, quota_total=20,
        fairness="strict_priority", lam=20.0, change_share=0.0,
        arrival_board_weights=[1.0, 0.0])  # all arrivals to A: lambda_A == quota
    results["f_rr_lambdaA"] = run_scenario(
        "f_rr_lambdaA", SEEDS, boards=two, quota_total=20,
        fairness="round_robin", lam=20.0, change_share=0.0,
        arrival_board_weights=[1.0, 0.0])
    results["f_listing_blind"] = run_scenario(
        "f_listing_blind", det, gross_slots=20, fairness="listing_order_blind", max_runs=60)
    # (g) dictionary bump over a converged board (bump at run 26, after run-25 convergence)
    results["g_bump_best"] = run_scenario(
        "g_bump_best", det, gross_slots=20, dict_bump_at_run=26)
    results["g_bump_production"] = run_scenario(
        "g_bump_production", SEEDS, gross_slots=20, pay_fraction=0.30,
        failure_rate=0.10, lam=5.0, dict_bump_at_run=80)
    # (h) combined production-shaped headlines
    results["h_moderate"] = run_scenario(
        "h_moderate", SEEDS, gross_slots=16, pay_fraction=0.30,
        failure_rate=0.05, lam=5.0)
    results["h_stressed"] = run_scenario(
        "h_stressed", SEEDS, gross_slots=12, pay_fraction=0.30,
        failure_rate=0.10, lam=5.0)
    results["h_stressed_lambda8"] = run_scenario(
        "h_stressed_lambda8", SEEDS, gross_slots=12, pay_fraction=0.30,
        failure_rate=0.10, lam=8.0)
    # source restriction: quota cap 5/run; cadence cap every 3rd run; no detail route
    results["i_quota5"] = run_scenario("i_quota5", det, gross_slots=5)
    results["i_cadence3"] = run_scenario("i_cadence3", det, gross_slots=20, cadence_k=3)
    results["i_no_detail_route"] = run_scenario(
        "i_no_detail_route", det, gross_slots=0, max_runs=30)

    # analytical cross-checks
    analytic = {}
    for label, (s, f, lam) in {
        "best": (20, 0.0, 0.0), "pay30": (14, 0.0, 0.0), "pay60": (8, 0.0, 0.0),
        "deadline16": (16, 0.0, 0.0), "deadline12": (12, 0.0, 0.0), "deadline8": (8, 0.0, 0.0),
        "fail5": (20, 0.05, 0.0), "fail10": (20, 0.10, 0.0), "fail20": (20, 0.20, 0.0),
        "lam5": (20, 0.0, 5.0), "lam5_f10": (20, 0.10, 5.0),
        "h_moderate": (11, 0.05, 5.0), "h_stressed": (8, 0.10, 5.0),
        "quota5": (5, 0.0, 0.0),
    }.items():
        analytic[label] = {
            "skill_slots": s, "f": f, "lam": lam, "mu": s * (1 - f),
            "attempts_bound_ceil": attempts_bound_runs(500, s, f),
            "fluid_t_empty": (round(fluid_runs_to_empty(500, s, f, lam), 2)
                              if math.isfinite(fluid_runs_to_empty(500, s, f, lam)) else None),
            "negbin_p90_runs": round(negbin_attempts_quantile(500, f, 0.9) / s, 2),
            "stable": lam < s * (1 - f),
        }
    analytic["starvation"] = {
        "first_attempt_bound_k500_S20": first_attempt_bound_runs(500, 20),
        "resolution_bound_k500_S20": starvation_bound_runs(500, 20),
        "resolution_bound_k500_S8": starvation_bound_runs(500, 8),
        "deadline_slots_examples": {
            "figma_like_0.5rps": deadline_slots(15.0, 2.0, 5.0, 2.0 + 0.00481),
            "remaining8s_call0.65s": deadline_slots(15.0, 2.0, 5.0, 0.65),
            "remaining8s_call0.5s": deadline_slots(15.0, 2.0, 5.0, 0.5),
        },
    }

    # sensitivity grid (fluid, with simulated spot checks already in scenarios)
    sensitivity = []
    for s in (20, 16, 12, 8, 5):
        for f in (0.0, 0.05, 0.10, 0.20):
            for lam in (0.0, 5.0, 10.0):
                t = fluid_runs_to_empty(500, s, f, lam)
                sensitivity.append({
                    "skill_slots": s, "f": f, "lam": lam, "mu": round(s * (1 - f), 2),
                    "fluid_t_empty": round(t, 1) if math.isfinite(t) else None,
                    "stable": lam < s * (1 - f),
                })

    payload = {"results": results, "analytic": analytic, "sensitivity": sensitivity,
               "seeds_stochastic": SEEDS, "max_attempts": MAX_ATTEMPTS,
               "backoff": "min(2^(attempt-1),4) runs"}
    (HERE / "results.json").write_text(json.dumps(payload, indent=2) + "\n")
    write_tables(payload)
    print_summary(payload)


def _fmt(agg: dict) -> str:
    if agg["median"] is None:
        return "not converged"
    if agg["seeds"] == 1:
        return str(int(agg["median"]))
    suffix = "" if agg["converged_seeds"] == agg["seeds"] else f" [{agg['converged_seeds']}/{agg['seeds']} seeds]"
    return f"{agg['median']:.0f} (p90 {agg['p90']:.0f}, max {agg['max']:.0f}){suffix}"


def write_tables(payload: dict) -> None:
    r = payload["results"]
    lines = ["# Generated tables (model.py) — simulation/estimated, seeded", ""]
    lines.append("## Scenario results: runs to milestones (500-posting detail board unless stated)")
    lines.append("")
    lines.append("| Scenario | T95 | T99 | T100 success | T resolved | T empty | max wait (med) | terminal (med) | final backlog (med) | backlog slope/run (med) |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    order = ["a_best_case", "b1_pay30", "b2_pay60", "b3_pay_explicit_joint",
             "b3b_pay_joint_fresh15_lambda5", "b3c_pay_joint_fresh50_lambda5", "b4_pay_explicit_disjoint", "c_deadline_16", "c_deadline_12", "c_deadline_8",
             "d_fail_5", "d_fail_10", "d_fail_20", "d_fail10_poison1", "d_outage",
             "e_lambda_5", "e_lambda_20", "e_lambda_50", "e_lambda5_fail10",
             "g_bump_best", "g_bump_production", "h_moderate", "h_stressed",
             "h_stressed_lambda8", "i_quota5", "i_cadence3", "i_no_detail_route",
             "f_listing_blind"]
    for key in order:
        v = r[key]
        lines.append(
            f"| {key} | {_fmt(v['t95'])} | {_fmt(v['t99'])} | {_fmt(v['t100_success'])} "
            f"| {_fmt(v['t_resolved'])} | {_fmt(v['t_empty'])} | {v['max_wait_median']:.0f} "
            f"| {v['terminal_failures_median']:.0f} | {v['final_backlog_median']:.0f} "
            f"| {v['backlog_slope_median']:.2f} |")
    lines.append("")
    lines.append("## Two-board fairness (shared quota 20/run)")
    lines.append("")
    lines.append("| Scenario | boardA T100 | boardB T100 | Jain (service shares) |")
    lines.append("|---|---|---|---|")
    for key in ("f_round_robin", "f_proportional", "f_strict_priority", "f_global_fifo",
                "f_asym_round_robin", "f_asym_proportional", "f_asym_strict_priority",
                "f_strict_lambdaA", "f_rr_lambdaA"):
        v = r[key]
        pb = v["per_board_t100"]
        jain = f"{v['jain_median']:.3f}" if v["jain_median"] is not None else "n/a"
        lines.append(f"| {key} | {pb.get('boardA', 'not converged')} | {pb.get('boardB', 'not converged')} | {jain} |")
    lines.append("")
    lines.append("## Analytical cross-checks")
    lines.append("")
    lines.append("| Case | S_skill | f | λ | μ=S(1−f) | ceil(N/μ) | fluid T_empty | NegBin p90 runs | stable |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for label, a in payload["analytic"].items():
        if label == "starvation":
            continue
        lines.append(f"| {label} | {a['skill_slots']} | {a['f']} | {a['lam']} | {a['mu']:.2f} "
                     f"| {a['attempts_bound_ceil']} | {a['fluid_t_empty']} | {a['negbin_p90_runs']} | {a['stable']} |")
    lines.append("")
    lines.append("## Sensitivity: fluid runs-to-empty, N=500 (— = unstable, λ ≥ μ)")
    lines.append("")
    lines.append("| S_skill | f | μ | λ=0 | λ=5 | λ=10 |")
    lines.append("|---|---|---|---|---|---|")
    grid = {(x["skill_slots"], x["f"], x["lam"]): x["fluid_t_empty"] for x in payload["sensitivity"]}
    for s in (20, 16, 12, 8, 5):
        for f in (0.0, 0.05, 0.10, 0.20):
            cells = []
            for lam in (0.0, 5.0, 10.0):
                v = grid[(s, f, lam)]
                cells.append("—" if v is None else f"{v:.0f}")
            lines.append(f"| {s} | {f:.0%} | {s*(1-f):.1f} | {cells[0]} | {cells[1]} | {cells[2]} |")
    (HERE / "tables.md").write_text("\n".join(lines) + "\n")


def print_summary(payload: dict) -> None:
    r = payload["results"]
    best = r["a_best_case"]["t100_success"]["median"]
    print(f"BEST-CASE REPRODUCTION: T100 = {best} (expected 25) -> "
          f"{'PASS' if best == 25 else 'FAIL'}")
    for key in ("b1_pay30", "b2_pay60", "c_deadline_12", "d_fail_10", "d_fail_20",
                "e_lambda_5", "e_lambda_50", "h_moderate", "h_stressed",
                "g_bump_production"):
        v = r[key]
        print(f"{key}: T100={_fmt(v['t100_success'])} T_empty={_fmt(v['t_empty'])} "
              f"slope={v['backlog_slope_median']:.2f}")
    print("wrote results.json and tables.md")


if __name__ == "__main__":
    main()
