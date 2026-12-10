# B36 — Oversized-pool partitioned dedup: design + disposable prototype

JI-PROMPT-2026-12-08-01, Uzair Decision 2 (2026-12-09). Bounded
research, design and disposable prototype only. **No permanent
architecture adoption** (requires separate evidence-supported
approval), **no durable serialized index snapshots**. Disposable
PG16.16 @127.0.0.1:55477, chain 0026→0031 (0031 provisional).
Hosted NOT measured. All timings local under shared-VM contention
(load ~4–6 from sibling tracks); treat ratios as contention-bound,
not hosted estimates.

## 1. Liveness-bound reconciliation (corrected arithmetic)

B30 reported a liveness bound of N≈19,318. That figure implies a
12.6 s ceiling (1.25×(1+0.00047×19318)=12.60) and is an arithmetic
error. Correct bounds against the actual `choose_segment_size` /
`reserve_s` implementation (full grid:
`liveness_bound_b36.json`, 144 cells):

| Bound | N |
|---|---|
| Uzair simplified 1.25×(1+0.00047N)=12 | 18,298 |
| Implementation-exact, S=1, T=1, density 0 | **18,252** |
| Implementation-exact, S=1, T=0 (identical refresh) | 18,288 |
| Remaining deadline 14 s (budget 11 s), T=1 | 16,552 |
| Memory structural (index estimate >64 MB) | 31,208 |

Real maximum feasible nonempty segment (remaining 15 s):

| N | density (pairs) | max S (T=S) | max S (T=0) | max S (T=10) |
|---|---|---|---|---|
| 10,000 | 0 (1) | 236 | 500 | 500 |
| 10,000 | 0.995 (200) | 18 | 500 | 397 |
| 15,000 | 0 | 79 | 344 | 311 |
| 15,000 | 0.995 | 7 | 344 | 7 |
| 17,000 | 0 | 29 | 135 | 99 |
| 17,000 | 0.995 | 2 | 135 | 2 |
| 18,000 | 0 | 6 | 31 | 6 |
| 18,000 | 0.995 | none | 31 | none |
| 18,252 | 0 | 1 | 4* | none |
| ≥18,253 | any (T≥1) | none | — | none |

(*T=0 bound is 18,288.) Implementation nuances reconciled:
budget = min(12, remaining−3), so a realistic 14 s remaining
deadline lowers the touched bound to 16,552; the touched term
uses t=min(touched_estimate, S), so zero-touched windows progress
slightly beyond the touched bound; the memory term
(N×2.1 KB > 64 MB) binds only at N≥31,208, after the reserve
bound. Structural classification (`_structural_block_reason`)
uses the window's actual touched estimate.

## 2. Oversized-pool blocking behaviour (implemented)

Migration 0031 (provisional) adds `ingest_generation.blocked_reason
/ blocked_pool_size / blocked_attempts / next_retry_at`.

- When admission finds no feasible segment **structurally**
  (reserve index term alone >12 s at S=1, or index memory >64 MB),
  the generation records `oversized_pool_reserve` or
  `oversized_pool_memory`, increments attempts, and sets
  `next_retry_at = now + min(3600, 300×2^(attempts−1))` s.
- Retries before `next_retry_at` return `blocked` immediately
  without re-running admission (no high-frequency retry storm);
  after expiry admission re-runs and re-blocks with longer
  backoff, or clears the block on the first feasible segment.
- Closure protection: blocked generations hold staged rows, so
  complete-generation proof cannot pass; `_finalize_locked` also
  carries an explicit `blocked_reason is None` proof term.
  Verified: pool jobs remain open, none closed.
- Retained staged payloads are accounted on every blocked/deferred
  result and via `generation_status()` (count + payload bytes,
  `coverage_limited: true`, reason, pool size, retry time) — the
  coverage limitation is exposed, not silent.
- Supersession releases retained payloads via the B30 cleanup
  (verified in test).
- Deadline-only infeasibility stays `deferred` (transient), never
  blocked.

## 3. Signature-partitioned design

**Partition key.** Lexicographic prefix of the title token set
(`dedup.prefix_tokens`), stored per job at write time
(`job.dedup_prefix text[]` + `dedup_token_count`, GIN index;
maintained in both persist paths). Storage measured: 38.3–38.6
B/job column payload + GIN 1.52 MiB @25k / 2.41 MiB @40k
(≈61 B/job index) ≈ **100 B/job total** — for Track E accounting
at adoption (≈40,000 jobs ≈ 3.9 MiB ≈ 1,670 jobs displaced at
2,451 B/job; adoption decision, not adopted here).

**Exactness proof.** The prefix-filter theorem holds for any
fixed global token order: Jaccard ≥ t implies
|A∩B| ≥ ceil(t·max(|A|,|B|)), so prefixes of length
|X| − ceil(t·|X|) + 1 intersect. A duplicate pair therefore
shares a prefix token; the candidate's stored prefix overlaps the
frontier signature's prefix; the GIN fetch
(`dedup_prefix && needed`) returns it. The token-count bound
(|B| ∈ [t|A|, |A|/t]) is a second exact necessary condition.
Component closure is preserved by frontier iteration: neighbour
signatures and cluster co-members discovered per round contribute
their prefix tokens / cluster ids to the next round; bounds only
widen, and widened bounds refetch covered tokens (a candidate
fitting only the wider bound cannot be missed). NULL-prefix
(unbackfilled) rows are always fetched, so exactness holds in
mixed state; adoption requires a backfill-completion gate.

**Conflict-freedom (B35).** Partitions generate candidate edges
only. The component is closed across partitions before any union
or conflict evaluation, so the B35 conflict decision always sees
the complete component; partitions cannot split a conflict
decision. Canonical integrity reuses production
`_union_component` (Gate C lock order, deterministic canonical).
Durable continuation is unchanged (segments are the durable unit;
partition state is recomputed per invocation — no serialized
index snapshots).

**Partition sizing / admission.** Segment windows are
title-ordered (partition-local segments). Admission estimates the
fetched candidate set per candidate segment size via a GIN-backed
COUNT over the segment's prefix tokens + count bound, applies the
approved reserve with N := N_eff, and fixed-point refines
(re-pricing at the chosen size, retaining the last feasible size
if growth oscillates). Estimates tracked actual fetched rows
closely (e.g. N_eff 1,000 vs fetched 1,003; 15,279 vs 15,339).

## 4. Prototype verification (25,000 / 40,000 / degenerate)

Exactness vs an in-memory full-pool reference (production
signature/neighbour semantics over every pool row), 300-job
touched sample incl. duplicates, token chains, hard negatives,
unknown-attribute bridges, cross-source pools:

| Pool | Exact components | Partitioned assign | Reference | Peak RSS |
|---|---|---|---|---|
| 25,000 diverse | **pass (0 mismatches)** | 22.1 s | 6.9 s | 185 MB |
| 40,000 diverse | **pass (0 mismatches)** | 46.5 s | 21.4 s | 242 MB |
| 25,000 degenerate (20 titles) | **pass (0 mismatches)** | 28.4 s | 5.0 s | 201 MB |

Partitioned assign on a random 300-job sample is slower than the
full-pool reference (frontier covers most partitions; fetch
rounds + SQL overhead) — the prototype's value is bounded
per-segment work under the reserve, not raw assign speed on
diverse touched sets. Production-path equivalence also verified
in tests (identical components + canonicals vs V3fix).

Segment runs (500 staged postings into the pool, partitioned
admission; default path blocks on all three pools):

| Pool | Segments | Max duration | Max measured/reserve | Fetched range |
|---|---|---|---|---|
| 25,000 | 10 | 11.9 s | 1.39 | 125–15,339 |
| 40,000 | 17 | 10.6 s | 1.33 | 125–16,150 |
| 25,000 degenerate | 10 | 22.8 s | 1.47 | 1,003–25,512 |

**Reserve verdict (honest):** the approved reserve priced at
N_eff bounds most segments (median ratio ~0.8) but not all:
closure expansion beyond the admission window's partitions
(frontier neighbours pull in further partitions) plus VM
contention produced exceedances up to 1.47×, and one degenerate
final segment at 22.8 s exceeded the 15 s budget locally.
Adoption therefore requires a partitioned reserve re-derivation
(a fetched-closure/scoring term priced on fetched signatures,
not only touched×pairs) and hosted re-measurement. No approved
coefficient was changed here.

Memory: process peak RSS 185–242 MB in-bench (includes pool
insert + reference computation in the same process; segment
incremental memory not isolated — B28 method applies at
adoption). Fetched sets are column-light and bounded by
admission; degenerate pools fetch up to the whole pool when one
component spans it (correct, and priced by admission).

## 5. Adoption recommendation

Recommend adoption **only after**: (1) partitioned reserve
re-derivation with a fetched-closure term, validated at
25k/40k + degenerate pools; (2) B35 conflict-freedom integration
(component-level evaluation hook is already partition-safe);
(3) backfill gate for `dedup_prefix` (NULL-fetch term retired);
(4) Track E accounting for ~100 B/job prefix storage + GIN
maintenance; (5) hosted re-measurement (fetch latency, GIN
behaviour, pooler). Until then: fail-closed blocking (§2) is the
production behaviour for oversized pools, with the coverage
limitation exposed per generation. Permanent starvation is not
accepted as final architecture; this prototype demonstrates a
viable exact relief path whose remaining gap is reserve
calibration, not correctness.

## 6. Test inventory

- `tests/db/test_partitioned_dedup_db.py` (5 tests): liveness
  arithmetic; oversized-pool blocking (record, cadence, retained
  accounting, closure protection, supersession release);
  partitioned == production components/canonicals; NULL-prefix
  exactness; partitioned progress on 25,000 pool where default
  blocks.
- Regression: partitioned + staged + dedup-OPA + adversarial +
  greenhouse + ingestion-generic = **75/75 pass** PG16.
- Migration 0031 up/down/re-up pass.
- Ruff clean on touched files (models E501 pre-existing);
  mypy clean except 2 pre-existing Greenhouse union-attr errors
  (present on base).
- Evidence: `liveness_bound_b36.json`,
  `partitioned_bench_{25000,40000,degenerate25000}.json`,
  `partitioned_bench_b36.py`.

Skipped/not checked: PG17 spot (mechanics engine-identical;
recorded honestly), hosted behaviour, segment-incremental memory
isolation, B35 conflict-policy interaction (parallel track;
design hook documented), pair-partition refinement for
single-token-dominant pools (degenerate case handled by
signature grouping + admission, at reserve-recalibration cost).
