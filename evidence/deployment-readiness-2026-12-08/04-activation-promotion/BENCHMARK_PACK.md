> **ERRATA (2026-12-08, JI-PROMPT-2026-12-08-06 WS-F, F-R01/F-R02/M6):**
> (1) §1 "S1 dispatch … result not measured / blocked" is
> **superseded**: S1 run 47900828363 passed both legs at
> `e17b5633…` (pin established; RC identity still not measured —
> the RC does not exist yet). (2) §5.3 is rewritten by the
> Phase 2 amendment below §5.3 (M6 population separation); the
> original §5.3 text is preserved and marked superseded.
> (3) Stage 0 status: harness built and rehearsed under -06
> WS-F (see §2 amendment note). W4-COLD historical fail
> preserved. Original text otherwise preserved.

# Benchmark pack — B-500K + B-HOSTED (Track F WS-E, JI-PROMPT-2026-12-08-04)

**Status: pack prepared; benchmark execution not measured.** This pack
authorizes nothing. Hosted benchmark execution requires Uzair's separate
U-06 approval (§9). No run may target the hosted project
`jobindex-staging` production paths; B-HOSTED runs on a disposable
hosted-class project.

Status words used in this pack, and only these: pass / fail / partial /
estimated / not measured / blocked.

## 1. Baselines (amendment 3 — four distinct identities)

| Baseline | Identity | Role in this pack |
|---|---|---|
| Initial preparation baseline | local `15754f5…` / remote `e715be2…` + operator `e17b5633…` (S1 guard 247) | This pack was prepared against it. Preparation conclusions only. |
| PERF-preserved CI baseline | `e17b5633…` with fresh S1 PG16+PG17 green | Status today: **blocked** — S1 dispatch is Uzair's UI action; result **not measured**. Gate A in `ACTIVATION_GATES.md`. |
| Final integrated release candidate (RC) | The exact SHA after sibling-track integration (Tracks B/C/E/D change sets landed + S1 green at that SHA) | The only candidate this benchmark may measure for a promotion verdict. Identity **not measured** (does not exist yet). |
| Deployed revision | Hosted Supabase revision + Vercel deployment SHA at promotion time | Recorded at promotion; benchmark verdicts bind to the RC, never silently transfer to a different deployed SHA. |

Rule: a benchmark result measured on any candidate other than the final
RC is labelled **partial** (harness/method evidence) and must be rerun
on the RC before it can support a promotion claim. The -06 baseline is
not the permanent final deployment candidate.

## 2. Disposable-first sequence

| Stage | Environment | Purpose | Authorization |
|---|---|---|---|
| 0. Harness rehearsal | Disposable local PostgreSQL (loopback, fresh DB) | Prove the harness end-to-end: seeding, identity checks, validators, shard writing, verdict assembly — including deliberate-failure shards (wrong dataset hash, validator leak) that must abort/fail correctly. Results labelled **simulated/disposable**; they are method evidence, never acceptance. | Allowed under -04 (disposable-local only). Status: **not measured** (not yet run). |
| 1. B-500K | Disposable infrastructure (VM/cloud, PG16+) | 500K acceptance measurement; storage measurement feeds Track E capacity evidence. | Requires U-06 approval (§9). Status: **blocked**. |
| 2. B-HOSTED | Disposable hosted-class project (PG 17.x, Supavisor modes), never `jobindex-staging` | Deployment-scale (125K) measurement incl. pooler configs D/E and connection ceilings. | Requires U-06 approval (§9). Status: **blocked**. |

Stage order is mandatory: Stage 2 does not start until Stage 1 shards
complete on the same frozen candidate, so a harness defect is found on
disposable infrastructure, not on hosted-class compute.

## 3. Frozen inputs (abort on any mismatch)

| Input | B-500K | B-HOSTED |
|---|---|---|
| Candidate | Final RC frozen at execution: commit SHA, tree SHA-256, `pip freeze` hash recorded in every shard. No code changes mid-run. | Same freeze discipline; if the candidate differs from B-500K's, the two verdicts are not comparable — say so in the verdict. |
| Migration head | RC head (0024 today; post-0024 schemas from Tracks E/C/B land under the central migration reservation — the pack binds to the RC head at execution, recorded by revision id). | Same. |
| Dataset | 500,000 jobs / 800,058 occurrences / 279,931 open-canonical / 190,511 eligible / 59,721 clusters / 157 sources / 7 approved benchmark sources / **seed 20261128** (generator identity from WS5 §7; re-verify counts at the RC head — schema additions from Tracks C/E may change row shapes; any count change restates the manifest before measuring). | 125,000 jobs / 199,991 occurrences / 69,822 open-canonical / 47,584 eligible / 14,977 clusters / 157 sources, loaded into the disposable hosted-class project. Same restatement rule. |
| Database | PostgreSQL 16+ (exact version recorded); `shared_buffers`, `work_mem`, `max_parallel_workers=0` recorded per shard; statement timeout 10 s; reader role only for search workloads; RLS/grants at RC state. | PG 17.x (hosted is 17.12, measured); tier/compute size, `max_connections` (60 on current tier, measured), Supavisor pool sizes (session 15 measured; transaction max clients 200 — dated external fact, re-verify at execution). |
| Pool configs | A/B/C (§6). | A–E (§6). |
| RTT | Added-RTT proxy calibrated per condition by asyncpg `SELECT 1` median delta vs direct. Acceptance condition: **20 ms added RTT**. 0/5 ms are sensitivity only, labelled non-acceptance. | Same calibration; additionally record native client→pooler RTT and client placement (production pairing: Vercel syd1 ↔ Supabase ap-southeast-2, measured). |
| Cache state | Warm (after warm-up) for acceptance; one cold shard set (PG restart, OS cache state recorded) reported separately, never merged into warm percentiles. | Same. |
| Time budgets | `maxDuration` 30 s platform kill; app deadline 13 s (statement 10 s + connect 3 s); per-statement 10 s. Production defaults, not benchmark knobs. No timeout/planner/`work_mem`/JIT changes to manufacture a pass; diagnostic variations run as separate labelled shards excluded from acceptance. | Same. |

Dataset identity check before any measuring (abort on mismatch):
generator output hash + eligibility SQL counts (jobs, occurrences,
open-canonical, eligible, clusters, sources) + distribution file hash,
all recorded in the run manifest. Keyword terms derive from the
distribution file: "broad" = term matching ≥20% of eligible jobs;
"selective" = ≤0.1%.

## 4. Workloads W1–W17 and exact pass criteria

All search workloads hit the public search route with production
defaults unless stated: API-default page size, cursor pagination,
reader role, rate limiter bypassed by test configuration only
(limiter correctness is G7-measured; limiter overhead is §5.3).

**Pass criteria — identical for every workload W1–W17, applied per
cell:** p95 strictly < 300 ms at concurrency 1 **and** concurrency 8,
20 ms added RTT, warm cache, acceptance pool config (§6); zero
unexpected errors; zero timeouts; zero correctness-validator failures
(§5.2). A cell that misses any criterion is **fail** for that cell;
the gate verdict is **pass** only if every acceptance cell passes.
No workload is deprioritized: W4 and W9 are the expected deciding
workloads on VM evidence (measured) and carry the same criteria.

| ID | Workload | Definition | Notes carried into execution |
|---|---|---|---|
| W1 | newest | sort=newest, no filters, first page | Limiter-overhead comparison base (§5.3). |
| W2 | broad keyword (newest) | keyword=broad term, sort=newest | |
| W3 | selective keyword (newest) | keyword=selective term, sort=newest | |
| W4 | relevance broad | keyword=broad term, sort=relevance | Carries the cold-timeout history (see W4-COLD). VM 500K cache-bound statement failure 58–78 s (measured, VM only). |
| W5 | relevance selective | keyword=selective term, sort=relevance | Exact `ts_rank_cd` ordering validated (§5.2). |
| W6 | company exact | company filter = exact normalized company with ≥50 eligible jobs, sort=newest | |
| W7 | company fuzzy | trigram-fuzzy variant (1-char edit) of W6 company, sort=newest | |
| W8 | location | location filter = most populous city in dataset, sort=newest | |
| W9 | platform | platform filter = rarest platform with ≥20 eligible jobs, sort=newest | Slowest non-relevance workload on VM evidence (measured; per-row EXISTS probes). |
| W10 | remote/employment | remote_type=remote + employment_type=full_time, sort=newest | |
| W11 | salary | salary floor at dataset median salary, sort=newest | |
| W12 | combined filters | keyword=selective + location + remote_type + salary floor, sort=newest | |
| W13 | deep keyset pagination | W1 query, pages 1→10 via cursor chain; each page request measured; chain correctness validated | Zero duplicates/skips across the chain (§5.2). |
| W14 | invalid-URL handling | sort=newest over a source slice with ≥30% URL-invalid candidates (forces extra candidate batches) | |
| W15 | multi-source job detail | job detail for a job with ≥3 live occurrences across ≥2 sources (rotate over 20 such ids) | |
| W16 | source directory + coverage | sources list + coverage request alternating; one workload, per-shape breakdown reported | |
| W17 | zero-result | keyword with zero eligible matches + contradictory filter pair; must return an empty page, not an error | An error response is a validator failure = cell fail. |
| W4-COLD | cold relevance (named workload) | W4 as the **first** request after PG restart on the cold shard set; repeated across ≥5 independent cold restarts | The standing cold first-request relevance timeout is a **recorded fail** (measured, Phase G). It stays recorded until W4-COLD passes under this protocol. Warm W4 passes never close it. Cold set is reported, not gated into the warm p95 verdict — but a W4-COLD fail is carried verbatim into the promotion record and into the U-06 decision (§8). |

## 5. Protocol

### 5.1 Cells, load shape, identity

- Cell = workload × concurrency × pool config × RTT × cache state.
- Concurrency 1 and 8, closed-loop fixed in-flight count; record
  `max_in_flight`.
- 20 warm-up + ≥100 measured requests per cell (exactly 100 for Q27
  comparability; acceptance requires 100 — a 50-request relevance
  cell is labelled diagnostic, non-acceptance).
- Percentiles: inclusive percentile method; raw samples stored
  (no percentile-only retention).
- **Identity conditions (G7 lesson, measured artifact):** one
  persistent connection / fixed egress per client identity; record
  the limiter bucket key per shard. Proxy IP rotation spreads
  limiter keys (G7: 151 distinct keys, max count 2 — the burst FAIL
  measured key spread, not limiter behavior) and invalidates any
  limiter-adjacent measurement. Limiter-sensitive workloads (the
  §5.3 overhead cell and any burst-shaped shard) run on a single
  persistent connection with keep-alive, one bucket key, verified
  in the shard record before results are accepted. For
  limiter-bypassed cells identity still matters for connection
  accounting: one egress, recorded.
- One shard = one cell, own JSON + raw log. An interrupted shard
  reruns whole; completed shards are never re-measured or merged
  across candidates. Shard order alternates across repetitions.
  Any cell whose p95 is within 10% of the 300 ms gate is repeated;
  both runs are reported and the gate uses the worse run.

### 5.2 Correctness validators (HTTP 200 is not correctness)

On **every** measured response: result-set equality vs the reference
implementation (W1–W12, W17); zero duplicates/skips across W13
chains; publication enforcement (no unapproved-source job in any
response — a leak stops the run, §7); attribution and original apply
URLs intact; exact `ts_rank_cd` ordering for W4/W5 (deduped prefix
equality vs reference). Any validator failure fails the cell
regardless of latency. Validators are collect-all: every validator
runs on every response and all failures are reported together.

### 5.3 Limiter-overhead cell (separate, not gated) — SUPERSEDED, see §5.3A

~~W1 with the PostgreSQL search limiter active at conc8, ≥100
requests, distinct keys on the single-identity client: reports added
p95 vs limiter-bypassed W1.~~ **Superseded (F-R02/M6):** "distinct
keys" is the key-spread condition §5.1 invalidates. Context
(measured) stands: limiter is one atomic upsert per request on its
own NullPool engine; G7 measured exact enforcement hosted (60×200,
429 at request 61, rollover recovery).

### 5.3A Limiter populations (M6 — binding)

Five populations are measured and reported **separately**; no
population's samples ever enter another's percentiles. In
particular, fast 429 rejections must never improve a search p95.

1. **Successful-search latency (acceptance):** W1–W17 cells,
   limiter bypassed by test configuration (§4 default), only
   HTTP 200 validated responses count; p95 < 300 ms criteria
   unchanged.
2. **Fixed-key rate-limit enforcement:** single persistent
   connection, **one bucket key**, sequential burst inside one
   fixed 60 s window aligned to the limiter window: requests
   1–60 must return 200, request 61+ must return 429; verdict =
   exact counts, not latency. Window start and bucket key
   recorded in the shard.
3. **Limiter overhead (equivalent successful requests):** W1,
   limiter active, one bucket key, conc8, ≥100 requests split as
   ≤60 admitted per window across ≥2 windows (windows recorded);
   added p95 computed **only over admitted (200) requests** vs
   population-1 W1. §5.3A overrides §4's bypass for this cell
   only.
4. **Connection/throughput:** per-cell physical connections,
   pool-wait, rps and backend peaks (§5.4/§5.5) reported as
   their own population; never merged into latency percentiles.
5. **429 rejection latency:** latency of rejected requests in
   population 2/3 reported separately (p50/p95 of 429s); a fast
   rejection path is a property of the limiter, not of search.

Controlled windows/counts: every limiter shard records window
boundaries, bucket key, admitted count, rejected count; a shard
whose admitted count ≠ 60 in a full window (or whose key differs
from the recorded key) is invalid and reruns whole.

### 5.4 Per-cell recording (all fields mandatory)

p50/p95/p99, mean, throughput (rps), errors, timeouts, HTTP status
histogram, SQL statements/request, physical connections opened,
pool-wait time, rows transferred, response bytes, CPU/load sampler
(1 s interval: active backends, load1, wait events, available
memory), cache state, calibrated RTT, candidate SHA, dataset
identity hash, client egress + bucket key. B-HOSTED additionally:
peak backends vs `max_connections`, limiter session-pooler peak vs
15, Supavisor mode per connection path.

### 5.5 Connection ceilings (B-HOSTED acceptance)

Peak backends ≤80% of `max_connections` (≤48/60 on the current
tier) and limiter session pool ≤80% of 15 (≤12/15) during conc8
cells. Exhaustion behaviour, if induced, is a separate fault shard,
not acceptance. G7 reference peaks at diagnostic load: 23/60
backends, limiter 2/15 (measured); conc8 benchmark load will exceed
G7 load — that is the point of measuring.

### 5.6 Collect-all reporting

The verdict artifact `h5_session_b_verdict.json` carries, per
workload and per cell: p50/p95/p99, error/timeout counts, validator
results, pass/fail per cell, and an environment label per shard —
**measured-disposable**, **measured-hosted-class (tier named)**, or
**diagnostic**. Every acceptance question gets its own verdict; no
failed or unmeasured cell rolls into an overall pass. A fail stays
fail until a code change produces a new frozen candidate and the
affected cells rerun. Environment accounting per shard: DB host
cores (shared/burstable stated), RAM, `shared_buffers`, `work_mem`,
`max_parallel_workers`; DB size at load (≈435.56 MiB at 125K
as-generated, ≈1,601 MiB at 500K — measured synthetic; the
disposable tier must fit 500K and is recorded); calibrated + native
RTT; pool config/mode/sizes; cache label; PG/Python/asyncpg versions
with `pip freeze` hash; disposable infra cost + compute minutes
(feeds U-11 tier economics). A pass on a larger compute tier does
not transfer to the current tier without re-measurement; the delta
is carried into the U-13 decision (§6).

### 5.7 Cost/time (estimated)

17 workloads × 2 concurrencies × 120 requests ≈ 4,080 requests per
(config × RTT) set; at Q27-observed 2.4–15.6 rps conc8 throughput,
**estimated** 15–45 min per set on VM-class hardware, budget 2× for
500K relevance cells. Recompute from the first completed set and
record actuals; pause at shard boundaries on overrun (§7). Matching
cells (§6 interface) add sets once Track C's spec lands — estimated
after the spec, not before.

## 6. Pooling configs A–E (U-13 decided only on this evidence)

Separate cell sets, never mixed:

| Config | Definition | Measured where |
|---|---|---|
| A | NullPool + pre-ping ON + read retries 0 (current production default) | B-500K + B-HOSTED |
| B | QueuePool 5+5, pre-ping ON | B-500K + B-HOSTED |
| C | QueuePool 5+5, pre-ping OFF + retries 1 | B-500K + B-HOSTED |
| D | Supavisor transaction mode + NullPool | B-HOSTED only |
| E | Supavisor session mode + NullPool | B-HOSTED only |

Acceptance config = the adopted hosted config (today: NullPool
search via transaction pooler + session-mode limiter, measured).
U-13 (NullPool vs QueuePool vs Supavisor txn/session, pre-ping,
`jit=off`, platform-probe merge) is decided **only** on configs A–E
evidence from this pack; adoption still needs its own approval after
the benchmark. Production defaults stay NullPool / pre-ping ON /
retries 0 until then. Current evidence for any config at benchmark
load: **not measured** (VM cells fail the gate on ~1.5 shared cores,
measured — VM numbers characterize the VM, not the hosted tier).

## 7. Matching-workload interface (DEP-C-19 / DEP-F-02) — pending Track C spec

Track C (-05) supplies the matching workload specification at its
Gate 1. This pack defines the contract it fills; until then every
matching slot is **blocked** (spec not supplied) and its result
**not measured**. Missing interfaces are pending integration checks,
never passes (amendment 6).

### 7.1 Slots

| Slot | Workload shape | Spec owner |
|---|---|---|
| M-W1 | Mixed-skill match (typical resume skill set vs corpus) | Track C Gate 1 |
| M-W2 | Common-skill worst case (high-frequency skills, largest candidate set) | Track C Gate 1 (M21 resource bounds) |
| M-W3 | Rare-skill match (small candidate set, rarity-weight path) | Track C Gate 1 |
| M-W4 | Match detail / explanation path (per-job skill evidence) | Track C Gate 1 |
| M-W5 | Cursor continuation (page 2+ of a capped match sequence; epoch-valid cursor) | Track C Gate 1 (M16/M22) |

### 7.2 Required spec fields (Track C fills each; pack rejects incomplete specs)

- Dataset shape: corpus size, skill-dictionary size, skills/job
  distribution (mean/p95/max), share of jobs with zero extracted
  skills, seed.
- Query shape per slot: skill-set size distribution, must-have vs
  nice-to-have split, cap (D-6: cap 5,000 with bounded flag — Track
  C-owned input, recorded here as the interface value to confirm at
  Gate 1), timeout (D-6: 2 s — Track C-owned), separate match quota
  interaction with the search limiter.
- Latency bounds per slot: p95 bound proposed by Track C and
  accepted by Uzair before calibration (the 300 ms search gate does
  not automatically transfer to matching; Track C states its bound
  or explicitly adopts 300 ms).
- Accuracy thresholds (V1): per-class precision/recall thresholds
  frozen before calibration, held-out separation and duplicate-
  leakage prevention (M26), Recall@K definitions incl. K=500 and
  the <K-eligible case. V1 is an accuracy gate, reported separately
  from latency; a latency pass never substitutes for V1.
- Resource bounds (M21): rows processed (EXPLAIN (ANALYZE,
  BUFFERS) evidence), timeout cancellation + connection cleanup
  behaviour, concurrent search-interference bound (M-W2 running
  alongside W1/W4 must not push search cells over their gate —
  measured as a mixed cell, specified by Track C).
- Revocation behaviour (M22): historical-epoch cursors fail closed
  with pagination restart; differential leakage checks across
  epochs (restricted skills never influence score/rank/presence/
  metadata or rarity weights — M17).

### 7.3 Acceptance fields (this pack fills at execution)

Per slot: p50/p95/p99 at conc1/conc8, errors, timeouts, cap-hit
rate, rows processed, validator results (score determinism +
tie-breaks, provenance non-leakage, cursor epoch behaviour),
environment label. Matching cells run in the same shard discipline
as W1–W17 (§5) and appear in the same verdict artifact with their
own pass/fail per cell. V6 (this benchmark incl. matching) and V1
(accuracy) are separate launch gates; both must pass before a
matching launch claim.

## 8. U-06 gating options (priced)

| Option | What happens | Consequences |
|---|---|---|
| (a) Benchmark pre-promotion; promotion blocked on fail-with-cause review (**recommended**) | B-500K + B-HOSTED run on the final RC before the promotion decision. A fail blocks promotion until the cause is reviewed; optimization exits to its own measured-evidence prompt; affected cells rerun on a new frozen candidate. | Cost: promotion waits for benchmark execution + any fail-cause cycle (estimated days, not hours, if W4/W9 fail hosted as they fail on VM). Benefit: the first production build carries measured p95/500K verdicts; U-13 pooling is decided on evidence before real traffic; the cold-timeout disposition is known before users meet it. |
| (b) SSO-gated promotion with NOT MEASURED recorded by explicit decision | Promotion proceeds SSO-gated (private beta, Uzair-only traffic) with p95/500K recorded **not measured** in the promotion record; benchmark runs after, still gating public launch. | Cost: first production build runs on unmeasured performance; pooling stays at defaults by inertia; a later benchmark fail lands on a live (if gated) deployment and forces a fix-or-rollback decision under time pressure. Benefit: promotion mechanics (envs, guard, verification) are measured earlier, in parallel with benchmark preparation. Public exposure remains blocked until (a)'s evidence exists — option (b) never authorizes a performance claim. |

Either way: p95/500K claims require a pass under §4–§5; a fail is
carried into the promotion record verbatim.

## 9. Abort conditions

| Trigger | Action |
|---|---|
| Frozen-input mismatch (candidate SHA, dataset counts/hash, PG major, timeout defaults) | Abort before measuring; fix inputs; restart manifest. Partial results under wrong inputs are discarded, not reinterpreted. |
| Dataset would land in `jobindex-staging` production paths | Abort. Synthetic rows never enter the production-candidate DB. |
| Validator failure indicating publication leak (unapproved job in response) | Stop the run; preserve raw evidence; correctness defect, not a benchmark result. Fix exits to its own prompt; benchmark restarts on a new candidate. |
| Connection exhaustion causing cascading 503s beyond the cell under test | Stop the cell; record fail with evidence; do not tune pool sizes mid-run (a new config is a new cell set). |
| W4-COLD timeout | Record fail; continue warm cells. Never rerun cold until it passes. |
| p95 within 10% of gate | Repeat cell (§5.1); gate on the worse run. |
| Cost/time overrun vs §5.7 estimate | Pause at shard boundary; report completed shards + revised estimate; resume only under the same frozen candidate. |
| Matching spec incomplete at B-HOSTED start | Run W1–W17 cells; matching slots recorded blocked/not measured in the verdict; V6 verdict is partial until M-W cells run. |

## 10. Approval needed (exact)

> **U-06:** "Authorize benchmark execution per BENCHMARK_PACK.md:
> B-500K on disposable infrastructure and B-HOSTED (125K) on a
> disposable hosted-class project, frozen candidate `<final RC
> SHA>`, acceptance p95 <300 ms at conc 1/8, 20 ms RTT, ≥100
> requests/cell, W4-COLD reported with its recorded fail carried
> forward. Promotion gating: [blocked on fail-with-cause review /
> SSO-gated promotion with NOT MEASURED recorded]. Matching cells
> M-W1…M-W5 included once Track C's Gate 1 spec is supplied. No
> runs against `jobindex-staging` production paths."

Skipped/not checked: no new benchmark harness proposed — WS5 §7
protocol, Q27 percentile method and S4 disposable-DB discipline are
reused; S4 CI diagnostics (10K) are not a substitute and are not
relabelled as acceptance. Stage 0 harness rehearsal not yet run
(not measured). Disposable hosted-class pricing/quotas not checked
— record in §5.6 accounting at execution. Risk: VM gate fails by
1–15× on several workloads (measured); a hosted pass is possible
but must not be presumed — budget for a fail-with-cause cycle.
