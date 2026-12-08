# Admission design — at most 2 concurrent match executions, globally

**Workstream:** Track C Gate 2 T3 (JI-PROMPT-2026-12-08-05), work item 6.
**Status:** prototype design **re-based 2026-12-08** onto the approved
Track B Gate 1B selection (DEP-C-30 released 14:50 IST — see re-base
section below; supersedes the provisional coordination section, retained
for history). Hosted behaviour **not measured**.

## Why the bound exists

W1 measured (disposable PG16, contended cell) that match concurrency is
load-bearing: at 4 concurrent worst-case matches, search-proxy p95
degradation was +8.09 ms (light) / +52.0 ms (heavy) — both outside the
frozen interference budget (+5 ms / +40 ms) — and match latency itself
inflated ~3x. At 2 concurrent matches both budgets held (+2.37 ms /
+36.6 ms). The Gate 1 freeze therefore caps match execution at **2
concurrent executions across ALL application instances**. A per-process
counter cannot enforce this (PERF-06 lesson: process-local limiters let
multiple workers exceed an aggregate bound), so admission state lives in
PostgreSQL, the one component every instance already shares.

## Mechanism: two transaction-scoped advisory locks

Prototype: `src/jobindex/skills/matching/admission.py`.

- Slots are advisory-lock keys `(20261208, 0)` and `(20261208, 1)`. The
  namespace constant is distinct from Track B limiter keys and the
  extraction claim locks; Gate 3 should register it in the lock-key
  inventory alongside M17's lock-order table.
- A match request opens its transaction, then tries slot 0, then slot 1
  with `pg_try_advisory_xact_lock`. First success admits the request;
  the lock is held for the transaction's lifetime and releases
  automatically on commit, rollback, or connection loss. A crashed or
  timed-out holder therefore cannot leak a slot, and the 2 s
  statement-timeout path frees admission by construction.
- Both slots busy: the request is rejected immediately — no queue, no
  sleeping while holding a connection. The API maps rejection to
  **503 + `Retry-After: 1`** (body per the W4 error shape, code
  `MATCH_ADMISSION_FULL` proposed for Gate 4 freeze). Queueing was
  rejected: a queued request would hold a pooled connection for an
  unbounded wait (Track B M18 discipline: waits hold no connection),
  and match pages are re-issuable idempotent reads, so client retry is
  safe. Retry guidance: jittered backoff, same cursor (admission
  rejection does not invalidate cursors or epochs).
- Fairness: try-lock order (slot 0 first) plus client retry gives no
  strict FIFO. Starvation is bounded in practice because holders are
  capped by the 2 s statement timeout; a waiting client retries within
  ~1 s. If Gate 4 evidence shows retry storms, the escalation is a
  bounded in-database wait (`pg_advisory_xact_lock` with a short
  `lock_timeout`), not a queue table.

## Interaction with the match transaction

Admission is acquired **before** candidate generation and held across
epoch validation + scoring in the same transaction snapshot (W4 section
7.3 steps 6-7), so an admitted request never loses its slot mid-query
and a rejected request runs no candidate query. Page-1 and paged
requests both consume admission (W1: every page costs O(E); quota
accounting charges per page). The per-client `match:{client}` quota
remains a separate, complementary bound on request rate; admission
bounds instantaneous concurrency, quota bounds sustained rate.

## Coordination with Track B (provisional, DEP-C-30)

Track B's Gate 1B selection (per-request reservations for upstream
dispatch pacing; source+host+platform domains) governs **outbound**
fetch pacing. Match admission governs **inbound** compute concurrency.
The mechanisms share no state and no lock keys: B reservations are
persistent slot records; match admission is ephemeral lock state. The
only composition point is operational: both must respect "waits hold no
connection", and B's Gate 2B bounds (admission p95, WAL per slot) do not
apply to advisory locks (zero WAL for lock acquisition beyond the
transaction's own writes — match transactions are read-only). This
section is provisional until B's DEP-C-30 notice confirms the selection;
if B adopts leasing instead, match admission is unaffected (different
concern, different mechanism), but the joint lock-order table at Gate 3
must still list the admission keys.


## Re-base onto approved Gate 1B selection (2026-12-08, DEP-C-30 released)

Uzair approved B Gate 1B **Option 1A + safeguards**. Frozen selection:
per-request PostgreSQL reservations; atomic multi-domain admission
(source/host/platform/shared); initial 0.5 RPS defaults for unpublished
aggregate quotas (pending U-03 + publication approval — defaults, not
permanent policy; documented caps govern where published); distinct
rate/burst/concurrency/daily/polling semantics; round-robin + aging
fairness; slot leasing fallback only with evidence + separate selection.
B Gate 2 publishes the admission interface; B limiter migration lands
after E 0025, before C's Gate 3 reservation.

### What the re-base changes for C

| Point | Before (provisional) | After re-base |
|---|---|---|
| Match ≤2 bound mechanism | two advisory xact locks, provisional pending DEP-C-30 | **unchanged mechanism, now settled**: B concurred it is DB-internal concurrency control (zero storage), distinct from upstream limiter domains; selection does not replace it. Bound stays C-owned |
| Skill-derivation detail fetches | "via B limiter domains" (assumed) | **frozen path**: admit through B per-request reservations across source/host/platform/shared domains atomically, under the `enrichment_followup` contract (DEP-C-31); shared 20/run counter unchanged |
| Admission accounting | admission costs in M18 (advisory locks: 0 storage) | joint accounting: match admission 0 B/job by construction; detail-fetch reservation rows are B-owned state (≤1 MiB + jobs displaced per Gate 2B bound) — C claims **no** reservation storage in M18, but counts detail-fetch WAL/latency effects in Gate 5 measurements |
| Fairness interaction | n/a | B round-robin + aging governs fetch admission order; match admission keeps try-lock + client retry (no FIFO claim). No shared queue |
| Lock-order inventory | register namespace 20261208 at Gate 3 | register alongside B reservation lock order at Gate 3: match admission locks taken **before** any B-domain row locks in a request path that touches both (match path touches none today — recorded as invariant, tested) |
| Defaults risk | 0.5 rps provisional | 0.5 RPS unpublished-quota defaults are **not** C planning constants: C convergence (M25) models detail-fetch throughput at documented caps where published, and at the default only as a labelled sensitivity case until U-03 resolves |

### Interface-dependent points (B Gate 2 publication pending)

Marked **[B-G2]** — design assumes selection semantics; exact call
shape awaits B's published interface. C must not hard-code these:

1. **[B-G2]** Reservation request/response shape for a skill-derivation
   detail fetch (domains claimed, burst/concurrency token fields,
   rejection codes) — C codes against a local adapter stub until
   publication; adapter is the only B-facing surface.
2. **[B-G2]** Whether a joint pay+skill fetch claims one reservation or
   two domain sets (C assumes one fetch = one atomic multi-domain
   admission; if B splits, C budget accounting splits with it).
3. **[B-G2]** Reservation lifetime vs detail-fetch deadline interplay
   (C assumes reservation held only across dispatch, released on
   completion/timeout; C extraction deadline checks remain C-side).
4. **[B-G2]** Rejection semantics mapping to extraction states:
   rate-rejected ⇒ `budget_deferred` (retryable, next run); quota-
   exhausted (daily) ⇒ `budget_deferred` with next-eligible time from
   B response if provided, else next run. Terminal states never result
   from limiter rejection.

### Gate 5 conformance test plan (B contract restatement)

C-side tests to add when B publishes the versioned contract (Gate 5):

1. Adapter contract tests: every [B-G2] point pinned against the
   published interface (request shape, rejection codes, lifetime).
2. Atomicity: multi-domain admission either claims all domains or
   none — forced partial-failure injection leaves zero partial claims.
3. Budget composition: skill detail fetches + pay enrichment share the
   20/run counter under B admission; no parallel path (counter audit
   across a mixed run).
4. State mapping: limiter rejection ⇒ retryable states only
   (`budget_deferred`); convergence re-proven under B-admitted fetch
   rates (M25 production-shaped case).
5. Match-bound independence: ≤2 match admission unaffected by limiter
   saturation (saturate fetch domains, match p95 within budget), and
   vice versa.
6. Fairness smoke: round-robin + aging ordering observable across two
   sources competing for a shared domain (B-owned assertion; C asserts
   skill-fetch progress, not starvation, within bounded runs).
7. M18 re-measurement hooks: reservation-state bytes reported by B;
   C records detail-fetch latency/WAL deltas in Gate 5 evidence.

### Costs feeding M18 (updated)

| Line | Value | Label |
|---|---|---|
| Match admission storage | 0 bytes | by construction (unchanged) |
| B reservation state attributable to C fetches | inside B's ≤1 MiB + displaced bound; C claims 0 incremental B/job | B-owned; C records, does not double-count |
| Detail-fetch latency under admission | Gate 5 measured (disposable); hosted not measured | pending |
| Adapter code | one module, no new tables | by construction |

## M18 accounting (original prototype accounting; re-base table above governs)

| Line | Value | Label |
|---|---|---|
| Persistent tables | 0 | by construction |
| Persistent storage | 0 bytes (lock-manager entries only, freed at txn end) | by construction |
| Jobs displaced | 0 | derived |
| Lock acquisition overhead | median/p95 in `bench_results_t3.json` (`admission_overhead_ms`) | measured (disposable PG16, contended cell) |
| WAL per admission | 0 beyond the match transaction's own (read-only) footprint | estimated |
| Hosted/pooler behaviour | advisory xact locks are transaction-scoped, so transaction-mode pooling is safe; session locks are never used | not measured (hosted) |

## Prototype verdicts (disposable PG16.15 + PG17.12)

db-marked tests (`tests/skills/matching/test_db_pg.py`): two holders
admitted on separate connections, third rejected (cross-connection
visibility), slot freed on rollback and re-acquired by the third
connection, zero advisory locks leaked after all transactions end —
**pass on both majors**. Offline twin (`AdmissionGate`) pins the same
slot semantics without a database, including a 32-thread contention
check that never exceeds 2 holders.

## Open items for Gate 4

1. Freeze the 503 body/code and `Retry-After` value in the API contract.
2. Decide whether page-1 503-during-suspect (`MATCH_EPOCH_RECOMPUTING`)
   and admission 503 share retry guidance (both are transient; codes
   must stay distinguishable for clients and metrics).
3. Re-measure interference at the integrated corpus (Gate 5 / V6 M-W2);
   if the budget fails at 2 concurrent, the bound drops to 1 — the slot
   count is a constant change, not a redesign.
4. Register lock namespace 20261208 in the Gate 3 lock-order inventory.
