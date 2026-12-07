# Admission design — at most 2 concurrent match executions, globally

**Workstream:** Track C Gate 2 T3 (JI-PROMPT-2026-12-08-05), work item 6.
**Status:** prototype design; Track B coordination **provisional** until
Track B's DEP-C-30 approval notice (Gate 1B selection presented to Uzair,
awaiting approval at this writing). Hosted behaviour **not measured**.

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

## M18 accounting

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
