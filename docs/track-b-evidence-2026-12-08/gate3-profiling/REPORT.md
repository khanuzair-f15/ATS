# Gate 3 Step 3 — Dedup Profiling Report (JI-PROMPT-2026-12-08-01, Decision 3)

**Scope:** bounded profiling on disposable local PostgreSQL only. No
permanent dedup changes; all experiments are harness monkeypatches or
disposable-DB DDL, dropped/rolled back. OP-1/OP-2/OP-3 and the
candidate reserve remain **not approved**; this report returns
evidence-supported operating-point inputs for Gate 3 Step 2.

**Environment:** own PG16.16 cluster, 127.0.0.1:55443, loopback only,
`shared_buffers=256MB`, `work_mem=4MB`, `fsync=on`; repo
`repo-integration` (code = pin content lineage, migration
`0024_s7_coverage`); seed 20261208 boards (Step 1 generator).
VM load during runs 2–20 (recorded per rep); absolutes are
contended-local upper bounds, ratios/shares are primary evidence.
Hosted behaviour **not measured** (M29). Labels: **measured /
modelled / estimated / not measured** throughout.

**Skills:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices (incl. monitor-explain-analyze,
query-index-types) — all available, read, followed.

## 0. Headline

1. **Root cause of PERF-2026-12-08-01: VERIFIED** (profile + plan +
   counter evidence agree, §2). Per touched job, `_assign_dedup`
   fetches the entire same-company board as full ORM entities, then
   per candidate reconstructs `NormalizedPosting` and tokenizes
   titles **4×** (twice for a `blocking_key` comparison whose result
   is discarded by `pass`, twice inside `is_duplicate`), breaking on
   first match. Title tokenization is ≈45% of dedup wall time;
   the discarded blocking-key computation alone is ≈28%.
2. **Two integrity defects found in the dedup/cluster path**
   (production ingest path, disposable PG16): a deferred-trigger
   commit abort on same-transaction canonical flips (§3.1), and a
   cross-cluster steal unique-violation (§3.2). Either aborts the
   whole ingest transaction. These block the Step 1
   full-identical-1500 validation itself and must be dispositioned
   before any operating point is adopted.
3. **Cheapest correct optimization is large:** an in-call token
   inverted index (V3fix, no schema change) cuts unit cost
   13–40× at t=100 (0.011/0.034/0.056 s/job at B=1,500/5,000/10,000
   vs V0 0.129/0.569/3.34 median) with **identical accuracy**
   (recall 1.0, 0 false merges on the labelled set). Candidate caps
   destroy recall (0.03–0.07) and save little — rejected.
4. **Touched-set size is the dominant operating-point lever:**
   identical refresh currently touches **every** persisted job
   (`ingestion.py:726` unconditional append), so refresh dedup is
   O(N·B) even when nothing changed. Restricting touched to
   new/content-changed jobs is decision-equivalent for pair
   discovery (is_duplicate is symmetric) and makes identical-refresh
   dedup ≈0 (modelled from measured units, §6).

## 1. Measured unit costs — clean boards (correction to Step 1 pools)

Step 1's microbench boards shared one DB and one company, so its
candidate pools exceeded the labelled B (EXPLAIN showed 33,000
rows). Clean per-size DBs (this step) vs Step 1 mixed pools:

| B | clean unit (V0, median of 2, unprofiled) | clean min | Step 1 (mixed pool) | mixed bridge here (pool) |
|---|---|---|---|---|
| 1,500 | 0.129 s/job | 0.124 | 0.728 | 0.294 (pool 1,500, cProfile) |
| 5,000 | 0.569 | 0.517 | 1.859 | 1.352 (pool 6,500, cProfile) |
| 10,000 | 3.342 | 2.276 | 2.741 | 2.319 (pool 16,500, cProfile) |

cProfile+counters inflate absolutes ~1.5–3× (clean-B1500 profile
0.37–0.50 vs unprofiled 0.124–0.135); use unprofiled units for
modelling, profile reps for shares. Match rates on synthetic
boards are high (28%/54%/57–76% of touched jobs match) because
combinatorial titles collide; candidate-scan cost is
match-independent, cluster-write cost is not (§6 sensitivity).

**Full-run anchors (measured):** initial ingest at 1,500, real
dedup: total 170.8 s, **dedup 163.2 s** (load ~3); second run
167.5 s / dedup 162.8 s. Identical refresh on a committed
(dedup-free-seeded, disclosed) board: dedup ran **47.4 s before
aborting** on defect §3.2 (partial measurement; full refresh
dedup > 47.4 s). Step 1's modelled refresh dedup at 1,500
(1,092 s) overstates the clean-board reality by ~3–6× because of
pool mixing + contention; corrected model in §6.

## 2. Function-level profile and root-cause verdict

Counters + cProfile, B=10,000 rep1 (100 touched, 589,229 candidates
scored, 57 matches): `_title_tokens` 2,356,916 calls (exactly 4 per
scored candidate), cumtime 117.2 s of 260.1 s `_assign_dedup`
cumtime (45%); `blocking_key` 1,178,458 calls, cumtime 73.9 s
(28%, result discarded); `is_duplicate` 69.1 s (27%, of which
`_title_similarity` 67.0 s — nearly all re-tokenization);
`_job_normalized` 589,329 calls, 21.3 s (8%). Statement time
31.0 s (12%), of which candidate SELECT 29.2 s; cluster-write
statements ≈1.8 s total (≈30 ms/match). B=5,000 shows the same
shares (tokens 44.5/95.7 s; blocking_key 27.5 s).

Candidate retrieval (EXPLAIN ANALYZE, BUFFERS, B=10,000):
Seq Scan, 7.6 ms DB-side, 10,000 rows — the SQL itself is cheap;
cost is ORM materialization (full-entity fetch wall 0.68–0.90 s
per touched job vs 0.14–0.25 s column-light, measured) plus
Python reconstruction/scoring. No `blocking_key` column or index
exists (it is Python-computed); the planner cannot use it.
Existing indexes include `job_company_trgm`; a partial btree on
`(company_normalized, status)` does not change the plan on a
single-company table (planner correctly prefers seq scan at 100%
selectivity) — in production multi-company tables the fetch would
use an index, but materialization + Python shares (≈88%) remain.

**Verdict: root cause VERIFIED.** The bottleneck is the
unbounded same-company candidate scan with per-candidate
`_job_normalized` reconstruction and 4× redundant title
tokenization, aggravated by the discarded `blocking_key`
computation. Profile shares, counter call-counts (exactly 4
tokenizations/scored candidate), plan evidence (cheap SQL), and
variant pricing (§5: removing redundant tokenization + scanning
via inverted index collapses cost) all agree. PERF-2026-12-08-01
may be reclassified from suspected to verified-root-cause
(lead/register decision).

## 3. Integrity defects found (new, production path)

### 3.1 Deferred canonical trigger aborts on same-transaction canonical flip

Reproduced on: labelled board (all variants V0–V3), full 1,500
initial ingest (both runs). Mechanism (verified): all jobs in one
ingest share one `first_seen_at` (transaction timestamp; distinct
count = 1 measured), so `choose_canonical` tie-breaks on
description presence (equal) then lowest `str(id)` (random UUID).
When a later-merged member has a smaller UUID string, canonical
flips mid-transaction; the deferred `cluster_has_canonical`
trigger evaluates the queued INSERT event with its event-time
`NEW.canonical_job_id`, whose job is no longer canonical → whole
ingest transaction aborts (`cluster … has no canonical job`).
In-transaction cluster state is consistent (0 canonical
violations measured); the abort is a trigger/event-semantics
defect interacting with the UUID tie-break. Fix directions for
Step 2 (not implemented): trigger re-reads current cluster row;
or stable insertion-order tie-break (sequence/clock_timestamp
first_seen); or defer canonical finalization to one end-of-loop
update per cluster.

### 3.2 Cross-cluster steal: unique violation + orphaned cluster

Reproduced on identical refresh over a committed board:
`UniqueViolationError` on `job_cluster_canonical_job_id_key`
during `UPDATE job_cluster SET canonical_job_id=…`. Mechanism
(code-verified): when touched job B already belongs to cluster A
and matches candidate M in cluster B, `_assign_dedup` sets
`cluster_id = match.cluster_id or job.cluster_id` (= B), builds
members from B ∪ {B, M}, and reassigns B into B without merging
A. If B was A's canonical and is chosen canonical of B, the
UPDATE collides with A's still-pointing canonical_job_id; A is
also left without its canonical member. Correct behaviour is a
cluster union. Any refresh where a clustered job's best match
lies in another cluster can abort the ingest.

Both defects are **measured on the production ingest path**
(disposable PG16, synthetic boards). Hosted occurrence: not
measured. They are correctness blockers for dedup at scale
independent of performance, and they prevented a clean
full-identical-1500 commit validation (§4).

## 4. Step 1 leftovers — disposition

- **Dedup microbenchmark rerun:** done (§1, clean + mixed bridge,
  2–3 reps/size, match rates recorded: 28%/51–54%/57–76%).
- **Full-identical-1500 validation:** initial leg measured twice
  (dedup 163.2/162.8 s; commit aborted by §3.1 both times —
  validation of *commit* behaviour therefore **failed**, recorded
  as defect evidence, not a pass). Identical-refresh leg on
  committed board: dedup 47.4 s then aborted by §3.2 (partial).
  A clean end-to-end identical-refresh validation remains
  **blocked by §3.1/§3.2**, not by measurement method.
- **Paginated-10000 segments 15–20:** completed (fresh 20-segment
  run, load ~2.1, dedup excluded as in Step 1): seg15 2.07 s,
  16 2.16, 17 2.18, 18 2.78, 19 2.28, 20 2.56 (final, complete).
  Max segment 2.78 s — Step 1's 19–37 s segment figures were
  contention artefacts (load 12–18).

## 5. Optimization candidates — measured pricing + accuracy

Unit costs are medians (t=100 touched, contended-local; loads in
JSON). Accuracy on labelled synthetic set: 1,040 postings
(120 true 3-clusters = 360 truth pairs, 180 hard negatives,
120 below-threshold pairs, 400 fillers; synthetic accuracy
labelled as such). All variants: 0 canonical violations
in-transaction; commit aborted by §3.1 except V4 (few clusters).

| variant | change | unit @1500 / @5000 / @10000 (s/job) | recall | false merges |
|---|---|---|---|---|
| V0 | baseline | 0.129 / 0.569 / 3.342 | 1.0 | 0 |
| V1 | token cache + exact Jaccard precheck, drop blocking_key | 0.085 / 0.355 / 2.415 | 1.0 | 0 |
| V2 | V1 + column-light candidate fetch | 0.070 / 0.451 / 2.005 | 1.0 | 0 |
| V3 | inverted index rebuilt per job (flawed) | 0.091 / 0.510 / 1.065 | 1.0 | 0 |
| **V3fix** | inverted index once per call + column-light fetch | **0.011 / 0.034 / 0.056** | **1.0** | **0** |
| V5 | stored tokens (temp table+GIN) + SQL `&&` prefilter | 0.039 / 0.120 / 0.177* | 1.0 | 0 |
| V4 cap50 | score first 50 candidates only | 0.107 / 0.500 / 1.289 | 0.069 | 0 |
| V4 cap10 | score first 10 | — | 0.028 | 0 |

\* V5 first run had an enum-coercion harness bug (0 matches);
figures are from the fixed implementation in touched-sensitivity
runs (t=100 totals 9.9 s @5000, 14–18 s @10000). V5's SQL
prefilter returns ~1,900–4,000 candidates/job (common tokens;
EXPLAIN: seq scan + hash join 106 ms, GIN not chosen) — a SQL
cardinality-overlap threshold (`cardinality(tokens & :toks) >=
ceil(0.85*max)`) is required for V5 to beat V3fix at bulk sizes;
not measured here.

Touched-size sensitivity (totals, B=10,000): t=1 — V0 1.9–2.2 s,
V3fix 1.0–1.2 s (index build dominates), V5 0.11–0.29 s;
t=10 — V0 15.5–20.6, V3fix 1.1–1.6, V5 1.4–2.5; t=100 — V0
136–150, V3fix 4.5–5.2, V5 14–18. V3fix wins for bulk touched
sets (the refresh case), V5 for single-job touched sets.
Stored-token cost (V5): tokenization 0.013–0.055 ms/job at ingest
(measured), table+index 311,296 B @1,500 / 868,352 B @5,000 /
1,630,208 B @10,000 (measured; ≈163 B/job at 10k — price against
the 400 MiB budget at Step 2: at 500k jobs ≈81 MB, estimated).

V1/V2 alone are insufficient at 10,000 (fetch + 10k set
intersections/job floor ≈2 s/job). The inverted index (V3fix)
is the algorithmic fix; V5 is the schema-change alternative with
better small-touched behaviour.

## 6. Improved cost model and 15 s crossings

Decomposition (measured): unit(B, m) ≈ fetch(B) + scan(B, m) +
m·cluster, cluster ≈ 30 ms/match, scan scored-count ≈
B·(1−m/2) empirically 4,485–5,892 @B=10,000.

- **Baseline V0:** refresh dedup = N·unit(N). Measured units
  (min-of-runs 0.124/0.517/2.276) give refresh 186 s / 2,585 s /
  22,760 s (modelled) at 1,500/5,000/10,000. 15 s crossing:
  N ≈ 250–430 contended-local (fit-dependent; direct anchor:
  140-posting full run dedup 1.69 s measured in Step 1; 1,500
  initial dedup 163 s measured here ⇒ refresh ≳163 s).
  Step 1's ≈176–413 crossing range is confirmed in magnitude;
  its absolute modelled totals were inflated by pool mixing.
- **V3fix:** refresh ≈ build(B) + N·marginal(B, m). Measured
  marginals at synthetic m (0.28/0.54/0.66): 0.010/0.030/0.043
  s/job → refresh 15 s / 150 s / 426 s (modelled). At realistic
  m=0.02 (modelled sensitivity: marginal ≈ scan 3–5 ms +
  0.6 ms cluster): refresh ≈ 5 s / 26 s / 51 s. **Even V3fix
  cannot hold a 15 s single-task full refresh at 5,000–10,000
  with touched=N** — touched-set reduction is required (§0.4).
- **Touched-filter (V6, modelled from measured units):**
  touched = new + content-changed only. Identical refresh:
  touched=0 ⇒ dedup ≈0 (vs 47+ s partial measured today).
  Churn refresh (10% touched): dedup ≈ 0.1·N·unit ≈ 19 s @1500
  V0 / 1.5 s V3fix (modelled). Decision-equivalence argument:
  is_duplicate is symmetric, so any newly-matching pair has at
  least one new/changed endpoint and is examined from that
  endpoint; unchanged–unchanged pairs cannot change verdict.
  (Canonical maintenance on closure remains a separate existing
  path; §3.2 union fix still required.)
- **Reserve implication:** with V3fix + touched-filter, dedup
  term ≈ build(B) + touched·marginal; the quadratic candidate
  reserve `0.5 + 0.0045N + kN²` should be replaced by a
  touched-based term at Step 2. Without touched-filter, no
  measured variant fits 15 s at N≥5,000.

## 7. Operating-point options for Gate 3 Step 2 (not adopted)

- **OP-A (no schema change):** V3fix inverted index + token
  cache + touched-filter + §3.1/§3.2 integrity fixes. Modelled
  refresh dedup: identical ≈ build only (0.03–1.9 s by B);
  10%-churn ≈ 1.5 s @1500, ~5 s @10000 (m=0.02 sensitivity).
  Single-task refresh then bounded by ex-dedup persistence
  (Step 1: ≈1,100–1,600 contended-local; paginated segments
  2.1–2.8 s @10,000 measured here at low load).
- **OP-B (schema change):** stored title tokens + SQL
  cardinality prefilter (V5-refined) + touched-filter + integrity
  fixes. Better for small touched sets (0.11–0.29 s at t=1,
  B=10,000 measured); storage ≈163 B/job measured-local
  (price vs 400 MiB at Step 2); migration + token maintenance on
  title change required. Bulk refresh still needs touched-filter.
- **OP-C (bound only):** cap single-task board ≤≈250–430
  postings (baseline crossing) — rejected as sole measure: caps
  on candidates destroy recall (measured), and board-size caps
  do not fix §3.1/§3.2 aborts, which occur at 300–1,500 postings.

**Precondition for any option:** §3.1 + §3.2 fixes with
regression tests (canonical-flip commit test; cross-cluster
union test), then re-run full-identical-1500 validation to a
clean commit. Hosted re-measurement remains required before
activation (not measured).

## 8. Reproduction

```bash
Q=~/workspace/jobindex-q22
cd $Q/repo-integration
# profile + materialization + index experiments (clean DBs)
HOME=$Q/runner-home PROF_PHASES=profile $Q/venv/bin/python \
  $Q/integration/evidence/distributed-limiter-2026-12-08/gate3-profiling/prof_main.py
# mixed bridge + variants V0-V4
HOME=$Q/runner-home PROF_PHASES=mixed,variants $Q/venv/bin/python .../prof_main.py
# V3fix + V5, touched sensitivity, accuracy V3fix/V5
HOME=$Q/runner-home $Q/venv/bin/python .../prof_variants2.py
HOME=$Q/runner-home PROF_TOUCHED=1 $Q/venv/bin/python .../prof_variants2.py
HOME=$Q/runner-home PROF_ACC2=1 $Q/venv/bin/python .../prof_variants2.py
# accuracy V0-V4, paginated, full1500
HOME=$Q/runner-home PROF_PHASES=accuracy,paginated,full1500 $Q/venv/bin/python .../prof_main.py
```

Cluster: PG16.16 @127.0.0.1:55443 (own cluster; after a VM
replacement mid-run, binaries were re-extracted from cached debs
into `~/workspace/pg16root` and the cluster re-initialized —
same version/config; results before/after labelled by run logs).
Credentials only via `env.local`. All test databases dropped and
verified (final inventory in JSONs: remaining []).

## 9. Skipped / not measured

- Hosted Supabase/Vercel behaviour — not measured.
- PG17 — not measured.
- V5 with SQL cardinality-overlap threshold — not measured
  (identified as required refinement).
- Real-board match rates / title distributions — not measured
  (synthetic combinatorial titles; match rates 28–76% likely
  exceed real boards; sensitivity modelled at m=0.02).
- Multi-company candidate selectivity (index benefit in
  production-shaped tables) — not measured (single-company
  boards; planner behaviour at 100% selectivity measured).
- Churn-refresh dedup with touched-filter — modelled, not
  measured end-to-end.
- Full-identical-1500 clean-commit validation — blocked by
  §3.1/§3.2 (measured failure, not a pass).
- Low-load (<2) absolutes for B=10,000 V0 — not measured
  (min-of-runs + load labels bound the estimates).
