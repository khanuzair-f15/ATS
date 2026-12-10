# B53 — Partitioned reserve re-derivation

JI-PROMPT-2026-12-08-01, Uzair Decision 2 (2026-12-09 23:48 IST).
Bounded research + disposable verification only. **Partitioned
dedup activation remains unapproved; the feature flag stays OFF.**
Retained without change: 12 s reserve ceiling, 15 s invocation
budget, 64 MB incremental memory target, S≤500, actual-deadline
enforcement, fail-closed oversized-pool blocking, B35
component conflict-freedom, exact 0.85 threshold. No limit was
raised to accommodate a failed measurement. Disposable
PG16.16/PG17.12 only; hosted NOT measured. Evidence:
`partition_reserve_bench_b53.py`,
`partition_reserve_results_b53.json` (135 run segments, fit,
140 validation segments, PG17 spot), validation/spot JSONs.

## 1. What changed vs B36

B36 priced admission with a round-1 GIN COUNT (N_eff) fed into
the approved whole-pool reserve. Frontier expansion beyond the
window's partitions was unpriced: exceedances to 1.47× and one
22.8 s degenerate segment. B53 prices the **closure**, not the
first round:

- `estimate_frontier_closure` simulates the actual fetch
  closure at signature level: each round fetches rows matching
  reached signatures' prefix tokens + token-count bounds (plus
  cluster co-members), then expands the reached set only
  through duplicate neighbours and co-membership — the same
  expansion the real fetch performs. Seed signatures carry
  unknown hard attributes, so expansion is a superset of the
  segment's actual expansion (conservative). An early
  token-co-occurrence fixpoint was measured and rejected (it
  cascaded to most of the pool: F=17,326–24,860 on a 25k
  diverse pool whose actual fetch is ~1–3k). Two truncations
  can make the estimate a lower bound, both backstopped by
  revalidation (§3): the row cap and the round cap (8) on
  chains longer than the cap, flagged `stable=False`. A
  `reserve_stop` early-exit stops estimation once the partial
  reserve certainly exceeds budget (fetched/pairs only grow).
- `assign_dedup_partitioned` is instrumented: fetched rows,
  fetch rounds, DB round trips, fetch/partition phase times,
  pairs scored, signatures, nodes, max component nodes.
- Admission chooses the largest grid S≤500 whose partitioned
  reserve fits min(12 s, remaining − subsequent) and whose
  memory estimate fits 64 MB, then re-estimates once at the
  chosen size.

## 2. Proposed partitioned reserve (for approval)

```
R_part = 1.25 × (0.5 + 0.1651·S + 0.002378·F + 0.1834·T + 0.03387·P_est)
P_est  = min(T·F / max(1, seed_tokens), 20·F)
node_cap = int(1.5·F) + 100
```

F = frontier-closure fetched-row estimate (candidate retrieval +
expansion + fetched signatures), S = segment postings, T =
touched, P_est = scored-pairs estimate. Checkpoint/finalization
cost rides the base + per-segment terms (segment transaction is
the checkpoint unit; finalization remains bounded by the B33
column-light path and the subsequent-operations reserve).

Fit basis and honesty labels:

- **CPU basis** (bench + DB backend CPU). Wall was
  contention-inflated (load1 median 6.46, max 21.19 on the
  1.5-CPU cell; wall/CPU median 5.28); load1 recorded per
  segment, both bases in the JSON.
- NNLS reserve-form regression over 131 persisted segments;
  uniform multiplier 3.97 minimal for ≥99% CPU coverage.
  **CPU coverage 130/131 (99.2%)**; sole uncovered segment
  long-chain-40k#11 (ratio 2.10 — estimator-truncated chain
  discovery, 614 fetch rounds unpriced). In-envelope
  (max component ≤100 nodes): 123/123, worst ratio 0.465.
  Wall coverage 87/131 under contention.
- Joint regression (S,T,F,P,nodes): per_fetched 0.000595,
  per_pair 0.00698, **per_node 0.00532** (r² 0.37; residual =
  fetch-round count on chain closures + autovacuum noise). The
  reserve form has no nodes term, so component-apply cost is
  priced through F/P — hence the inflated fitted per_fetched /
  per_pair. Estimator pairs are exact on stable segments
  (actual/est = 1.0, n=129); up to 18.5× under-estimate only on
  round-cap-truncated chains.
- node_cap factor 1.5: fetched/est median 1.003, p99 1.153,
  max 1.184 (131 segments). The blocked giant's 102× ratio is
  a truncated lower bound, excluded — covering it would nullify
  revalidation.
- **Recommendation (adoption decision, not implemented):** add
  a reached-node term priced from the estimator. per_node
  0.0053 vs per_fetched 0.0006 would keep per_fetched near
  0.0006 and widen the diverse envelope ~4× while still
  blocking large components, instead of the uniform multiplier
  the coverage requirement forced onto F.

## 3. Mid-segment revalidation and the single-posting test

After fetch/node closure, before any union write,
`assign_dedup_partitioned` raises `PartitionedComponentTooLarge`
when nodes or max component exceed node_cap. The segment
transaction rolls back; a fresh transaction records
`blocked_reason='oversized_component'` with backoff, retained
staged accounting, and closure protection (blocked generations
never finalize).

**Explicit test — yes, one touched posting can require an
oversized component closure.** A 5001-node similarity-chain
component joined by a single staged posting: under provisional
coefficients it paid a 553 s-wall / 71.7 s-CPU fetch before the
node cap blocked it (estimator F=49 vs actual 5001,
round-cap truncation). Under fitted coefficients it **blocks at
admission in 1.08 s** (reserve 12.51 > 12). The estimator
blindness on long chains remains (F=49, stable=False); the
fitted per-pair price on the truncated estimate now pushes S=1
over the ceiling, and revalidation remains the backstop.
**Universal liveness is not claimed**: components beyond the
envelope (§5) block explicitly with coverage limitation
exposed.

## 4. Validation (fitted coefficients, PG16; PG17 spot)

| Scenario | Inv | Converged | Max wall | Max CPU ratio | Max wall ratio | RSS Δ peak/cur | Defer/Block |
|---|---|---|---|---|---|---|---|
| diverse-25k | 83 | yes (229 s) | 5.60 s | 0.22 | 1.12 | 0 / 4.3 MB | 0/0 |
| dominant-60k | 52 | no — blocked | 8.31 s | 0.39 | 2.05 | 0 / 9.1 MB | 0/1 |
| long-chain-40k | 4 | no — blocked | 2.76 s | 0.19 | 0.83 | 0 / 0.7 MB | 1/1 |
| giant-component-25k | 1 | no — blocked | 1.08 s | 0.004 | 0.09 | 0 / 0.1 MB | 0/1 |

Failure rows, explicit: 8 segments with wall > reserve
(diverse-25k #1, #13; dominant-60k #3, #4, #8, #39, #50, #51) —
bench verdict FAIL for those two scenarios on the wall basis.
All 8 are small segments (wall 1.97–8.31 s, CPU ratios
0.06–0.39, load1 1.7–11.4): fixed wall costs exceed the
CPU-based reserve under host contention. **No segment exceeded
15 s wall or 64 MB RSS in validation; max CPU ratio 0.39.**
The wall-clock deadline + subsequent-operations reserve remains
the contention backstop; hosted wall behaviour is not measured
and must be re-measured before any activation.

Run-phase scenarios (provisional coefficients, 135 segments)
additionally covered diverse 40k/60k/100k, dominant 25k,
long-chain 25k, unknown-bridges 25k, cross-source 40k,
cluster-reconciliation 25k, concurrent 25k — all converged
except the giant component; per-segment rows in the JSON.

PG17 spot: `test_partition_reserve_db.py` 5/5 (one bulk-load
command_timeout under contention, passed on rerun);
diverse-25k converged, 85 invocations, max wall 7.15 s, max
CPU ratio 0.213, RSS ≤4.0 MB. Consistent with PG16.

## 5. Supported operating envelope (measured, CPU basis)

- **Pool size:** diverse pools 25k–100k measured; diverse-25k
  converges under fitted admission (S=1–7). The binding
  constraint is single-seed bucket size: F-only ceiling
  F≤3,680 at S=1/T=1/P=0 (lower with P>0). At a 40k diverse
  pool at least one seed bucket (F(1)≥3,628, truncated) already
  exceeds it — generations containing such a seed block
  explicitly. Bucket size scales with pool/vocabulary, so the
  pool envelope is vocabulary-dependent, not a fixed N.
- **Multiplicity:** a same-prefix family at 50% pool
  multiplicity (12,540–30,000 component nodes) exceeds 12 s at
  S=1 and blocks (`oversized_pool_reserve`). Its true cost
  under provisional admission was 107 s CPU (25k pool).
- **Component size:** ~2,000-node / 2,040-signature chain
  components are outside: partition CPU ~50 s, RSS delta
  785–809 MB (memory scales with component signatures²;
  ~64 MB at ~550 signatures — the F·2.1 KB memory estimate
  does not price this; recorded as a memory-estimate gap).
  They block at admission under fitted coefficients.
- **Convergence cost:** fitted admission is conservative —
  diverse-25k needed 83 invocations (S=1–7) vs 6 under
  provisional. The nodes-term recommendation (§2) is the
  measured route to widen this without weakening coverage.

## 6. Continuation design for oversized components (design only)

Bounded segmentation cannot safely process a component whose
closure alone exceeds the reserve/memory envelope: conflict
evaluation must see the complete component (B35), so partial
union application would break conflict-freedom. Evidence-
supported continuation design, **not implemented**:

- **Durable component cursor:** persist the component's
  signature-ordered node list + Kruskal edge frontier as
  generation-scoped state; process edges in signature order
  across invocations, checkpointing the union-find forest +
  per-group conflict signatures after each bounded slice.
  Conflict-freedom is preserved because edge admission order
  and group-conflict checks are identical to the single-shot
  partition; only the *schedule* is sliced. Canonical
  assignment and `_apply_partition` writes happen once, at
  component completion, inside one transaction bounded by the
  component's write set (bulk Core updates, B33 pattern) —
  or, if the write set itself exceeds the envelope, in
  id-ordered write slices under the generation claim fence
  with the cluster version held unpublished until the final
  slice commits.
- **Memory:** cursor slices bound signature materialization to
  the slice + frontier groups; the signatures² term becomes
  slice² + group-conflict state.
- **Pricing:** per-slice reserve from the same fitted terms
  with F = slice fetch closure; estimator truncation is
  replaced by exact cursor progress.
- Adoption requires its own approval + verification
  (order-independence vs single-shot partition, crash
  mid-component, concurrent union fencing). Until then,
  oversized components block explicitly — coverage limitation
  exposed, closures protected, no silent starvation claim.

## 7. Approval request

Approve (or amend) for the Gate 5 contract as
**feature-flagged experimental** behaviour: the §2 formula +
node_cap, the §5 envelope as the supported operating range,
§3 revalidation/blocking semantics, and the §2 nodes-term
recommendation as a follow-up derivation. Activation,
backfill gate, Track E prefix-storage accounting (~100 B/job),
and hosted re-measurement remain separate gates.
