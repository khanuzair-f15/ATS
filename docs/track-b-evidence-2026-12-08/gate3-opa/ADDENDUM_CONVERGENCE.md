# B35 convergence across cluster histories + untouched-cluster reconciliation plan

JI-PROMPT-2026-12-08-01, Uzair Decision 3 (2026-12-09). Disposable
PG16 (port 55488, chain to 0034) + PG17 spot; hosted NOT measured.
Policy under test: component-level conflict-freedom (C-3 amendment,
B35), 0.85 threshold and remote-location exceptions retained.

## Recall trade-off (recorded)

On the supplied synthetic ground-truth corpus (125 postings, 44 truth
groups, 132 true pairs; `conflict_recall.py`): false merges
530 → 53, false splits 0 → 35, recall 1.000 → 0.735. This is
**synthetic-corpus evidence of the policy trade-off, not proof of
production matching quality**; residuals are the inherent ambiguity
of unknown-attribute postings. Recorded in the problem register
(TRACK_B_HANDOFF §4, C-3 amendment row) and in the C-3 contract text
(`src/jobindex/dedup/README.md`, `dedup/__init__.py` docstring).
Production matching quality remains to be measured on real boards at
integrated/hosted verification.

## Convergence verification

`tests/db/test_dedup_convergence_db.py` (7 tests). Corpus: 14
postings, one company, two title families — US/CA/DE groups, an
employment-conflict posting, three unknown-attribute bridges
(incl. one with unknown employment), a remote pair with differing
hub cities. The reference partition + canonicals are computed from
scratch with `partition_conflict_free` over duplicate edges only
(no co-membership, no ingestion path), so convergence is checked
against the policy itself. Every history ends with identical
attributes; only cluster assignments, intermediate attribute values,
and touch order differ. Each test also asserts: every persisted
cluster pairwise conflict-free, exactly one canonical per cluster
with `merged_into_job_id` consistent, zero canonical violations
(cluster.canonical_job_id pointing at its canonical member), and
idempotence (a second full touch pass changes nothing).

| History | Construction | Verdict |
|---|---|---|
| From scratch | no prior clusters, one full touch pass | PASS — equals reference |
| (a) Forged pre-amendment | one conflicting cluster per title family (canonical CA1 / DCA); touch ONE member per family | PASS — node closure reconciles all; equals reference |
| (a′) Forged, canonical-pointer collision | forged cluster canonical US1 (its group is not the first to claim the cluster); touch BR1 + DBR | PASS after B54 fix (below) |
| (b) First-match semantics | clusters forged by first-match-wins union in reverse first_seen order (bridges merge conflicting sides) | PASS — equals reference |
| (c) Partially enriched | clusters formed under sparse attributes (CA country/city unknown, DE city unknown, employment unknown), then 5 staged enrichment flips each followed by a seam touch | PASS — equals reference |
| Concurrent cross-source | forged title1 cluster, 2 sources; two sessions concurrently touch disjoint member sets | PASS — equals reference, one survivor per group |
| Touch-order permutations | history (a) with 6 different touch pairs | PASS — identical partition + canonicals in all 6 |

PG16: 7/7 PASS. PG17 spot: 7/7 PASS (chain to 0034). Offline
regressions: `test_dedup_partition.py` + `test_dedup.py` PASS
(39 passed combined with the convergence suite, PG16). B35 suite
(`test_dedup_conflict_free_db.py`) 5/5 PASS on PG16 pre-fix;
post-fix B35 + OP-A suites 19/19 PASS on PG17 and 19/19 PASS on
PG16.

### Defect found and fixed (B54)

The concurrent and canonical-collision histories exposed a real
defect in `_apply_partition`'s plan/write phases, reproduced
deterministically single-threaded: when a forged cluster's canonical
lands in a group processed *after* the group that claims that
cluster as survivor, two unique constraints could be violated
mid-transaction — (1) `job_cluster.canonical_job_id` (plan-phase
insert of the canonical's new cluster before the survivor's pointer
is updated) and (2) `job_one_canonical_per_cluster` (the
canonical-flag clearing exempted new canonicals, so an earlier
plan's canonical-True update collided with a not-yet-moved new
canonical still sitting in that cluster). Either violation aborted
the whole ingest transaction — convergence would have failed
exactly on the pre-amendment histories B35 must reconcile.

Fix (minimal, plan/write ordering only; partition policy
unchanged):
- Plan phase: before inserting a new cluster, if an involved
  cluster still points at the new canonical, repoint it to its
  already-planned canonical first.
- Write phase: clear *all* current canonical flags among locked
  jobs before setting new ones (the exemption optimization was the
  defect; the cleared set stays bounded by involved canonicals).

Regression test: `test_converge_forged_canonical_pointer_collision`.
The B35 suite's forged test (canonical A, singleton split) did not
reach this path, which is why it passed pre-fix.

## Reconciliation plan for untouched pre-amendment clusters

Clusters never touched after the amendment keep pre-amendment
membership (possibly containing hard conflicts) until a member is
touched. Three options; costs measured locally with
`reconcile_cost_b54.py` (results `reconcile_cost_b54_results.json`):
pools of 10k/50k/100k jobs in companies of 200 (40 title groups × 5
postings — US, US, CA, unknown-bridge, US part-time — one forged
conflicting cluster per group), plus a dominant-employer 10k
single-company pool. Machine load during measurement: loadavg
4.4–9.7 on 1.5 CPUs (sibling agents) — **wall times are contended
upper bounds, not acceptance numbers**; WAL bytes and rows scanned
are load-independent. Post-sweep partitions verified equal to the
from-scratch reference at every pool size (0 conflicting pairs
remaining).

| Pool | Forged clusters | Touch-one (s / WAL / rows) | Batched sweep 500/call (s / WAL / rows scanned / calls) | WAL per cluster |
|---|---|---|---|---|
| 10k (50 co × 200) | 2,000 | 0.44 / 225 KB / 200 | 125.7 / 44.9 MB / 40,000 / 4 | ≈22.5 KB |
| 10k naive sweep (1/call) | 2,000 | — | 344.5 / 52.6 MB / 400,000 / 2,000 | ≈26.3 KB |
| 10k dominant employer (1 co × 10k) | 2,000 | 1.66 / 199 KB / 10,000 | 97.4 / 45.8 MB / 40,000 / 4 | ≈22.9 KB |
| 50k (250 co × 200) | 10,000 | 0.38 / 271 KB / 200 | 524.9 / 258.2 MB / 876,000 / 20 | ≈25.8 KB |
| 100k (500 co × 200) | 20,000 | 0.70 / 316 KB / 200 | 1,341.1 / 659.9 MB / 2,544,200 / 40 | ≈33.0 KB |

Reading the table:
- **Batching is mandatory**: naive per-cluster calls scan 10× the
  pool rows and take 2.7× longer at 10k (contended); the pool fetch
  per call dominates. Batched calls amortize one pool fetch per
  company per call.
- **Touch-one WAL (199–316 KB) is full-page-write inflated** (a
  CHECKPOINT preceded each measurement; first writes log whole
  pages). The sweep's amortized 22–33 KB/cluster is the realistic
  per-cluster WAL; total one-off sweep WAL at 100k jobs is
  ≈660 MB — a real hosted disk/WAL cost to schedule, not a
  recurring cost.
- **Wall times are contended upper bounds** (loadavg 1.0–9.7 on
  1.5 CPUs during the run; per-cluster ≈63–67 ms contended).
  Uncontended per-cluster cost must be re-measured at integration
  before sizing hosted sweep batches against the 15 s budget.
- **Dominant-employer touch** (single 10k pool): 1.66 s and 10,000
  rows scanned for one cluster — pool fetch dominates; sweep
  batches for such employers must be sized by pool cardinality
  (reserve accounting), not cluster count alone.
- Post-sweep verification at every pool: partition equals the
  from-scratch reference, 0 conflicting pairs remaining
  (6,000 / 30,000 / 60,000 groups).

### Option A — touch-driven only (status quo)

- Mechanism: existing behaviour; a cluster reconciles when dedup
  touches any member (new/changed/reopened posting, enrichment
  re-evaluation, version-stale touch).
- Cost: zero upfront. Per reconciled cluster, the touch pays one
  company-pool fetch + component partition (measured above).
- Correctness: every touched component converges to the
  conflict-free reference (verified, histories (a)–(c)). Untouched
  clusters retain hard conflicts indefinitely; search/matching
  over them keeps pre-amendment false merges until churn reaches
  them. Coverage time is churn-dependent and unbounded for dormant
  boards (estimated, not measured: a board with no posting changes
  never reconciles).
- Fencing/lock order: unchanged production paths (per-company
  advisory lock → job rows → cluster rows); no new writers.
- Risk: silent long-tail of conflict-carrying clusters; canonical
  pointers in untouched clusters remain pre-amendment (valid rows,
  stale policy). Acceptable only if integration accepts
  churn-bounded convergence.

### Option B — scheduled sweep

- Mechanism: periodic background job selects clusters with
  `dedup_version <> 'phase-h-v2-conflict-free'` (plus clusters
  whose members' attributes changed since their version stamp),
  touches one representative per cluster through the ordinary
  `_assign_dedup` seam in batches, checkpointing progress by
  cluster id. Runs inside the existing worker/claim fencing; each
  batch is one transaction per company batch.
- Cost: measured batched sweep above (batch = 500
  representatives/call). The naive one-cluster-per-call variant is
  measured for contrast: pool fetch dominates, so batching is
  mandatory. WAL per reconciled cluster is small and bounded;
  total sweep WAL at 100k is a one-off, not recurring.
- Correctness: converges every selected cluster to the reference
  (verified post-sweep at 10k/50k/100k). Idempotent: re-running
  after completion selects nothing (version stamp advances);
  interrupted sweeps resume from the version predicate, no
  checkpoint state to corrupt. Concurrent ingestion during the
  sweep is safe: the per-company advisory lock serializes dedup,
  and node closure re-expands from locked rows.
- Fencing/lock order: identical to production dedup (claim/share
  → `dedup:<company>` advisory → job → cluster); the sweep must
  run as a fenced worker task, never as an unfenced script
  against hosted data.
- Risk: sweep load competes with ingestion for the per-company
  lock (bounded by batch size + pacing); must respect the
  persistence reserve (batch sizing by `choose_segment_size`
  accounting, defer on deadline). Needs its own activation
  approval + hosted re-measurement.

### Option C — integration-time one-off

- Mechanism: same batched sweep as B, executed once as part of
  the Step 6 integration sequence (after B migrations land,
  before S1 dispatch), against the integrated candidate.
- Cost: identical mechanics to B (measured above); at hosted
  scale (152 jobs today) the sweep is seconds, but the cost model
  above governs the 8–10k-tenant scale.
- Correctness: same guarantees as B; additionally, S1/Step 6
  verification then runs against a fully reconciled corpus, so
  G6/G7 conflict-freedom cases measure the amended policy, not a
  mix.
- Fencing/lock order: same as B; executed under the integration
  operator patch process with blob/run evidence.
- Risk: one-off execution must be re-run if pre-amendment data
  arrives after it (e.g. restored backups); keep the B sweep
  available as the recurring backstop.

### Recommendation

**Option C at integration, with Option B retained as the recurring
backstop; Option A alone is insufficient** because dormant boards
would carry hard-conflict clusters indefinitely, contradicting the
amendment's correctness claim. No hosted backfill is authorized by
this plan: execution requires the Step 6 integration sequence and
its own activation approval, with hosted re-measurement of sweep
wall time under the 15 s invocation budget (batch sizing via the
approved reserve). Until then, touch-driven reconciliation (A)
remains the only active mechanism, and untouched clusters must be
reported as pre-amendment policy state wherever matching quality
is claimed.

## Skipped / not checked

- Hosted behaviour and hosted sweep cost (not measured, per scope).
- Production matching quality (synthetic corpus only; see above).
- PG17: convergence suite 7/7 + B35/OP-A 19/19 PASS; full PG17
  sweep-cost matrix not run (mechanics are engine-identical SQL;
  PG16 costs bound the plan).
- Sweep interaction with staged generations in flight (sweep
  touches only persisted jobs through the dedup seam; staged
  postings reconcile at their own persist touch — integration
  verification item).
