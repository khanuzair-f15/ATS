# Gate 2 / 2B Report — Distributed rate limiter (JI-PROMPT-2026-12-08-01)

Gate 1B Option 1A approved by Uzair 2026-12-08 with safeguards 1–4.
Implementation on branch `ji-2026-12-08-01-limiter` (worktree
`track-b-limiter-01`), base `4032085` (pin tree) + docs `fd41d11`,
implementation `f209f91`, Gate 2B reductions `e4138c3`.
Environment: disposable PostgreSQL 16.16 (port 55441) and 17.12
(port 55442), loopback, trust auth, fresh clusters created for this
gate; VM load 2.4–7.4 during runs (contended, labelled). Hosted
Supabase behaviour **not measured** (M29). No hosted access, no
extraction activation, no push (preservation approval pending).

## What was implemented

- **Schema** (`migrations/versions/0026_limiter.py`, down_revision
  `0024_s7_coverage`; final number set at integration reservation,
  landing after Track E 0025): `rate_domain` (kind
  source/host/platform/shared; distinct rate, burst, concurrency,
  daily-quota, strict-spacing, polling-floor columns; token-bucket
  state; cooldown + generation; fairness counters on the source row),
  `rate_reservation` (expiry, fencing token, task claim token, state
  machine; partial live index), `rate_waiter` (fairness queue).
  PUBLIC revoked; search roles verified denied (measured).
- **Admission** (`src/jobindex/cloud/ratelimit.py`): one short
  transaction; domain rows locked `FOR UPDATE` in fixed key order;
  M24 common dispatch time across all domains; deadline rejection
  updates nothing; fairness head-of-queue gate (round-robin by
  source admissions, aging promotion at 30 s); reservation grace
  `min(50 ms, 0.2/max_rate)`; waits hold no connection.
- **Dispatch revalidation (M16/M19/M28)**: reservation liveness +
  fencing token, task claim still running with the same token
  (stale worker cannot dispatch), cooldown re-check, strict spacing
  anchored to last *actual* dispatch, concurrency slot acquisition.
  Late dispatch past grace is allowed only while slot ordering is
  preserved (no later slot crossed); otherwise the reservation
  expires and re-reserves. This ordering rule was added after a
  measured livelock under VM load (grace-only expiry expired every
  dispatch when wake lateness exceeded 40 ms).
- **Wiring**: `ConnectorContext` uses the distributed limiter when
  configured (worker builds it per real-extraction task with claim
  fencing); every retry attempt and every redirect hop re-enters
  admission against the hop's actual host domains (manual redirect
  following, max 5 hops); 429 propagates a shared cooldown
  (Retry-After, capped 300 s) to host/platform/shared domains.
  Legacy process-local limiter remains for tests/tooling only.
  The strategy-refresh path keeps its platform-lease pacing
  (separate mechanism, unchanged).
- **Documented caps** encoded from the Gate 1B domain table (CSOD
  10 s spacing, Lever 1 s spacing, SmartRecruiters 10 rps + 8
  concurrent, JazzHR 240/min + daily feed poll, Personio 15 min
  poll, HireBridge 1/day inferred, Jobvite 500/day); undocumented
  platforms get the 0.5 rps platform+host initial default. No
  benchmark raises an upstream quota.

## Correctness evidence (measured, PG16 + PG17)

`tests/db/test_ratelimit_db.py`: **15/15 pass on PG16.16 and 15/15
on PG17.12** — overlapping domains (5/2/1 rps) zero slot violations
and zero early dispatches; deadline rejection consumes nothing
(state byte-identical); concurrency cap serializes dispatch;
cancellation wastes its slot conservatively; delayed dispatch
crossing the next slot expires and re-reserves; late dispatch
within ordering progresses; stale-worker fencing (reclaimed claim
cannot dispatch); restart grants no fresh burst; round-robin
fairness (small sources dispatch before a flooding source's third
request); strict-spacing observed gaps; daily-quota exhaustion;
429 cooldown blocks dispatch; pruning; redirect hop re-admits the
new host; retry re-admits and 429 sets the shared cooldown.
Pure-math unit tests: 3/3. Affected offline suites
(ratelimit/context/retry/deadline): 105/105. Ruff + mypy strict
clean on changed files. Migration up/down/re-up cycle passes.
DB collection re-measured: **262** (247 + 15); S1 guard unchanged
(operator patch at integration).

Full `tests/db` on a reused local DB: 252 passed / 10 failed; the
same failure classes (platform-seed, diagnostics, monitoring,
benchmark reconciliation) reproduce on the unmodified baseline
tree against the same reused DB — pre-existing local-DB-reuse
artifacts, not Gate 2 regressions. On a fresh PG17 database the
full suite passes **262/262** (measured).

## Gate 2B measurements (measured locally; hosted not measured)

Bench: `gate2b_bench.py`; raw: `gate2b_results_pg16.json`,
`gate2b_results_pg17.json`. Full accounting from `LimiterStats`
(admission attempts, rejections, readmits, revalidation txns,
transactions) is in the raw results.

| Bound (Gate 1B) | PG16 | PG17 | Verdict |
|---|---|---|---|
| Zero slot violations / early dispatches | 0 / 0 | 0 / 0 | **Pass (measured)** |
| Admission p95 ≤250 ms @ ≤4 workers/domain | 97 ms (4w), 63 ms (1w) | 104 ms (4w), 63 ms (1w) | **Pass (measured, contended VM)** |
| WAL ≤600 B/slot @ 3 domains | 2,055 B admission+cancel; 3,219 B full lifecycle (1w) | 2,375 B; 3,216 B | **Not met — bound revision decision required** |
| State ≤1 MiB pruned | beta 0.547 MiB; 8k tenants 7.44 MiB; 10k 9.28 MiB | same | **Pass at beta; infeasible at 8–10k — decision required** |
| PG16 + PG17 correctness | 15/15 | 15/15 | **Pass (measured)** |

### WAL finding

The 600 B/slot bound came from the Gate 1A prototype, which
measured domain-state updates only (~460 B). The integrated
lifecycle additionally writes the fairness waiter, the reservation
row, the source fairness counter, dispatch state and completion
state — mandated Gate 2 features (fencing, fairness, M16
revalidation). Measured: admission+cancel 2.05–2.38 KB; full
lifecycle 3.22 KB (1 worker), 6.6–6.9 KB at 4 workers (readmits
and contention retries included). At JobIndex admission rates
(≤10/s per domain) this is ≤32 KB/s WAL per hot domain —
**estimated** negligible against Supabase tiers; hosted WAL
behaviour **not measured**. Recommendation: revise the bound to a
lifecycle basis (≤4 KB/admission at ≤4 workers) at Gate 2B
acceptance; the 600 B figure is not achievable without dropping
mandated features. Not silently relaxed: the bound stands unmet
until Uzair accepts the revision.

### Storage finding (safeguard 1)

Measured with tenant-specific hosts (self-hosted worst case):
beta (556 domains) **0.547 MiB — within target** (169–210 jobs
displaced); 8,000 tenants (16,088 domains) **7.44 MiB**
(2,294 as-generated / 2,861 maintained jobs displaced); 10,000
tenants (20,088 domains) **9.28 MiB** (2,862 / 3,570 jobs
displaced). Domain rows dominate (~431 B/domain incl. indexes);
reservations at 600 s retention are ~1.0 MiB at 10k. With shared
API hosts (realistic for hosted ATS platforms, ~150 host domains
instead of 10,000), 10k-tenant state is **estimated** ~5.2 MiB.
The 1 MiB target was set for ≤234 domains and is **infeasible at
8,000–10,000 tenants**; it is retained unrelaxed pending a Gate 2B
decision (Track E budget allocation of ~5–9 MiB, or a slimmer
domain model). Jobs-displaced figures use Track E marginal costs
(3,400.0 B/job as-generated, 2,725.7 maintained) — DEP-E-S5 input.

### Strict-spacing resolution (safeguard 3)

Three separate claims, per M28:
- **Admission correctness (measured):** slot gaps ≥1.0045 s at
  1 s spacing on both majors; zero violations.
- **Observed dispatch pacing (measured):** min observed
  inter-dispatch gap 1.0037 s (PG17) and 0.9733 s (PG16, load
  ~4–5). The Gate 1A 0.973 s observation is reproduced and
  explained: observed gaps shrink by the commit-to-send jitter
  spread even with dispatch-anchored spacing.
- **Residual race:** no maximum race window is claimed; the
  shrink is bounded by revalidation-commit-to-send jitter, which
  is load-dependent and **not measured hosted**. Upstream-visible
  spacing at the server additionally includes network jitter
  (not measured).

### Safeguard 2/4 accounting

Full accounting is recorded per run (attempts 203, admissions 203,
readmits 3, revalidation txns 203, transactions 816 for 200
dispatches in the WAL run). Waits pin no connection (0 active
limiter connections sampled during a 2 s wait, both majors).
Host attribution uses the actual request URL host per hop;
redirect and retry paths re-enter admission (tested); shared
cooldowns verified. Search-role privilege denial on all rate_*
tables verified (measured).

## Not measured / open

- Hosted latency, WAL, pooler behaviour, wake lateness (M29).
- U-03 numeric quotas for 61 platforms (0.5 rps default stands).
- Slot-leasing fallback: not implemented; trigger (>50
  admissions/s sustained on a domain) not approached (measured
  ceilings far above JobIndex rates).
- Strategy-refresh path still uses platform-lease pacing, not the
  distributed limiter (separate mechanism; SEC-11 disposition:
  process-local limiter no longer governs extraction dispatch).
- Gate 2B bound revisions (WAL lifecycle basis; storage budget at
  8–10k tenants) await Uzair's decision; PERF-2026-12-07-06 stays
  OPEN until Gate 2B acceptance + integration.

## Reproduction

```bash
# disposable clusters (fresh, loopback): PG16 :55441, PG17 :55442
alembic upgrade 0026_limiter
pytest tests/db/test_ratelimit_db.py   # 15 tests, both majors
python gate2b_bench.py pg16|pg17       # writes gate2b_results_<label>.json
```
