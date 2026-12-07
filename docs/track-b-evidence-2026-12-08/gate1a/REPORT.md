# Gate 1A Report — Coordination prototypes & cost benchmarks

**Prompt:** JI-PROMPT-2026-12-08-01 (approved with M22–M29), Track B.
**Question:** per-request reservations (a) vs bounded slot leasing (b) for shared
PostgreSQL rate coordination under M24 multi-domain mathematics — which
granularity, with what measured bounds, should Gate 1B select?
**Environment:** dedicated disposable PostgreSQL 16.15 / 17.12 clusters in
`/tmp` (trust auth, removed after the run; DB `ji08_gate1a_disposable` created
and dropped on each, counts verified 1→0). Shared-VM CPU (1.5 cores) with
parallel tracks active: absolute latencies are **partial** (inflated by
contention), relative granularity comparison and all correctness verdicts are
**measured**. Hosted Supabase behaviour: **not measured** (M29).

## Verdicts per question

### Q1 — Does M24 multi-domain admission hold per-domain rate/burst? **Pass (measured, PG16+PG17)**
C1 (domains src 5 rps/burst2, host 2/1, plat 1/1; 12 concurrent dispatches):
zero slot violations on every domain, zero early dispatches, both majors.
C3: when one domain blocks, the other domain's state is byte-identical after
rejection (all-or-nothing, M15). C2: deadline rejection consumes nothing.

### Q2 — Does pacing persist across worker/task boundaries? **Pass (measured)**
C6: after consuming the burst token, a fresh connection pool's next slot lands
0.83–0.94 s in the future at 1 rps/burst1 — no fresh burst after restart (M14).
C5: cancelling a worker mid-wait wastes its slot; later admissions and pacing
are unaffected.

### Q3 — Dispatch-time pacing under delay (M16/M28)? **Pass with bounds (measured locally)**
C4 (300 ms injected delay, 5 rps): the delayed reservation expired and
re-reserved (1 readmit), zero slot violations, zero early dispatches.
Observed pacing (separate M28 claim): dispatch lateness p50 1.3–8.7 ms, max
40 ms across runs; minimum observed gap 0.973 s against a 1.0 s slot gap —
phase shift bounded by max lateness, as predicted. Admission correctness
(slots) and observed pacing (dispatches) are distinct: slots never violated;
observed gaps can shrink by up to the lateness spread. **No guaranteed maximum
race window is claimed** — 40 ms is a local observation under VM load, not a
bound. Hosted wake lateness: **not measured**.

### Q4 — Coordination cost (M18)? **Pass (measured locally; hosted not measured)**
PG16 full matrix (domains {1,3} × workers {1,4,16} × rates {0.5,5} × bursts
{1,5}, 240 slots/config, medians):

| Granularity | Domains | Workers | p50 ms | p95 ms | slots/s | WAL B/slot |
|---|---|---|---|---|---|---|
| per-request | 1 | 1 | 2.7 | 33.7 | 142 | 179 |
| per-request | 1 | 16 | 105.5 | 501.4 | 96 | 180 |
| per-request | 3 | 1 | 4.6 | 54.5 | 91 | 458 |
| per-request | 3 | 16 | 113.7 | 710.6 | 77 | 466 |
| leasing k=5 | 1 | 1 | 5.5 | 59.1 | 443 | 94 |
| leasing k=5 | 1 | 16 | 103.0 | 570.4 | 414 | 93 |
| leasing k=5 | 3 | 1 | 7.3 | 64.0 | 339 | 161 |
| leasing k=5 | 3 | 16 | 183.4 | 602.3 | 276 | 162 |

- **WAL:** per-request ≈180 B/slot (1 domain), ≈460 B/slot (3 domains);
  leasing ≈94 / ≈162 B/slot (48–65 % less). At a sustained 5 rps/domain this
  is ≤2.3 KB/s WAL — negligible against any Supabase tier (**estimated** from
  local measurement; hosted WAL/checkpoint behaviour **not measured**).
- **State storage:** `domain_state`+`slot_lease` totalled 49–614 KB across the
  matrix (lease rows unpruned in bench). Production bound with pruning:
  ≤1 MiB for ≤234 domains — <0.3 % of the 400 MiB budget (**estimated**).
- **Throughput ceiling:** hot-domain admission serializes on the domain rows;
  throughput is flat-to-declining from 1→16 workers (77–142 slots/s
  per-request, 276–541 leasing). Required admission rate equals dispatch rate,
  bounded by domain rates (≤5/s per domain in this matrix): per-request
  headroom ≥15× at 5 rps even in the adversarial 16-worker same-domain case.
- **Latency:** p95 0.5–0.7 s only in the adversarial 16-worker hammering case
  under shared-VM load (**partial** — absolute values inflated). Admission
  latency consumes task budget but cannot break pacing (slot computed inside
  the transaction).
- **Connections:** C10 **pass** — during the wait phase the only active
  connection was the sampler itself; waits pin no connection (pool checkout
  only for the admission transaction). Session-pooler behaviour locally is a
  simulation only (**not measured** hosted).

### Q5 — Leasing properties (M28)? **Pass (measured), with stated limits**
C7: cooldown set → lease invalid at next revalidation and admissions blocked
during cooldown. C8: generation bump invalidates without cooldown. C9: next
admission lands exactly 0.200 s after the last leased slot (1/rate) — unused
slots waste ≤k−1 slots (≤0.8 s of domain capacity at k=5, 5 rps) and pacing
is preserved. C11: worker killed mid-lease (subprocess) — leased slots remain
consumed, subsequent admission correct. Limits, explicit: invalidation takes
effect at the worker's next revalidation, so with per-dispatch revalidation at
most the already-dispatched request escapes a cooldown; a dispatched request
cannot be recalled. The matrix did **not** price per-dispatch revalidation
reads (**not measured**); revalidation is one indexed SELECT per dispatch or
per interval — Gate 2B must price the chosen interval.

### Q6 — PG16 vs PG17? **Pass correctness; latency partial**
Correctness suite 11/11 on both majors. PG17 ran a reduced matrix (6
configs); its latency medians ran higher during a busier VM window —
**partial**, not a version effect claim. WAL/slot magnitudes agree
(per-request ≈465 B, leasing ≈162 B medians, 3-domain configs).

## (a) vs (b) comparison

| Dimension | (a) Per-request | (b) Leasing k=5 |
|---|---|---|
| WAL/slot (3 dom) | ~460 B | ~162 B |
| Throughput ceiling | 77–142 slots/s | 276–541 slots/s |
| Admission calls/slot | 1 write txn | 0.2 write txn (+ revalidation reads) |
| Invalidation latency | n/a (every dispatch freshly admitted) | until next revalidation |
| Waste on worker death | ≤1 slot | ≤k−1 slots (≤4) |
| Complexity | lowest; no lease lifecycle | lease table, generations, expiry, pruning |
| Cooldown response | immediate at next admission | immediate for new leases; existing leases at revalidation |

At JobIndex rates (≤5 rps/domain, admission demand = dispatch demand), (a)'s
costs are already negligible and its correctness surface is smaller. (b) wins
only where a single domain's admission demand approaches ~70 slots/s — not
reachable while the domain rate itself caps dispatches at ≤5/s, unless many
sources share one platform domain at higher aggregate rates than modelled
here (Gate 1B domain table decides).

## Recommended Gate 1B bounds

1. **Select (a) per-request reservations as the default granularity**, with
   (b) held as a measured fallback if the Gate 1B domain table shows a shared
   domain whose aggregate dispatch demand could exceed ~50 admissions/s.
2. Admission: one short transaction, `SELECT … FOR UPDATE` in fixed
   `domain_key` order, DB clock, M24 common-time update, deadline rejection
   updates nothing, fail-closed on any DB error.
3. Dispatch grace: `min(50 ms, 0.2 / max_domain_rate)`; expiry → re-reserve,
   readmits bounded by the task deadline. Gate 2B re-measures wake lateness on
   the integrated runtime and tightens grace from evidence.
4. Bounds for Gate 2B to validate integrated: admission p95 ≤250 ms at
   realistic concurrency (≤4 workers/domain), WAL ≤600 B/slot at 3 domains,
   coordination state ≤1 MiB with pruning, zero slot violations and zero
   early dispatches in the C1/C4 shapes.
5. If (b) is ever selected: k≤5, generation invalidation mandatory,
   revalidation at least per dispatch batch or ≤1 s interval (priced at
   Gate 2B), lease expiry ≤ last slot +30 s, waste budget stated per source.

## Skipped / not measured

- Hosted Supabase latency, pooler (session/transaction mode), WAL and
  checkpoint behaviour — **not measured** (M29); local numbers are local.
- Hosted/serverless wake lateness and therefore a hosted grace bound — **not
  measured**; local max lateness 40 ms is an observation, not a guarantee.
- PG17 full 48-config matrix — reduced matrix only (**partial**).
- >16 workers, >3 domains, rates >5 rps, mixed bursts per domain beyond C1.
- Lease revalidation read cost inside the matrix; long-run lease-table growth
  with pruning enabled.
- Claim-exclusion interaction (M5) — Track A/C scope; this prototype assumes
  admission callers already hold per-source exclusion.
