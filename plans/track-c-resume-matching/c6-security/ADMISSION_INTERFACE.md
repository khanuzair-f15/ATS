# Admission & joint accounting interface — C6 (Gate 1B re-base)

**Base design:** `gate2-t3/ADMISSION_DESIGN.md` (re-based 2026-12-08,
DEP-C-30 released). This note is the C6 interface contract: the ≤2
match bound as settled, and the joint admission accounting surface
toward Track B. Points depending on B's Gate 2 interface publication
are marked **[B-G2]**; C codes against the adapter boundary defined
here and must not hard-code unpublished B shapes.

## 1. Match-execution bound (C-owned, settled)

- At most **2 concurrent match executions across all application
  instances**, enforced by two transaction-scoped PostgreSQL advisory
  locks `(20261208, 0|1)` (`admission.py`). Zero storage, auto-release
  on transaction end, non-blocking try-lock.
- Rejection: immediate **503 + `Retry-After: 1`**, no queueing, no
  connection held while waiting. Page-1 and paged requests both
  consume admission (every page costs O(E)).
- B concurrence (recorded): this is database-internal concurrency
  control, distinct from B's upstream limiter domains; it consumes no
  limiter state budget and is not replaced by the Gate 1B selection.
- Lock-order invariant: match admission locks are taken before any
  B-domain row locks in any request path touching both (today the
  match path touches none — invariant recorded for the Gate 3
  lock-order inventory, namespace `20261208` to be registered there).
- Bound sizing is evidence-gated: if Gate 5/V6 interference budgets
  fail at 2 concurrent, the bound drops to 1 (constant change).

## 2. Joint admission accounting (C ↔ B)

Two admission systems, disjoint state, one accounting rule: **each
side counts only its own state; neither double-counts the other's.**

| Concern | Owner | Mechanism | Storage (M18) |
|---|---|---|---|
| Match execution concurrency (≤2) | C | advisory xact locks | 0 bytes by construction |
| Skill-derivation detail-fetch pacing | B domains, C adapter | per-request reservations, atomic multi-domain (source/host/platform/shared) | B-owned (≤1 MiB + displaced bound, Gate 2B); C claims 0 incremental B/job |
| Detail-fetch budget (20/run shared with pay enrichment) | C counter, B-admitted | `enrichment_followup` contract (DEP-C-31) | existing enrichment state |
| Per-client match request rate | C | `match:{client}` quota (below search quota) | quota state (Gate 4) |

C-side adapter boundary (the only B-facing surface in C code):

```
admit_detail_fetch(domains, budget_class, deadline) -> Admitted | Rejected(class)
```

- `domains`: the DEP-C-16 declaration's rate domains for the source.
- `Rejected(class)` classes: `rate_limited`, `quota_exhausted`,
  `concurrency_full`, `domain_unavailable` — mapped by
  `boundary.detail_fetch_rejection_event` to the retryable
  `budget_deferred` extraction event. **Limiter rejection never
  produces a terminal extraction state** (tested:
  `test_limiter_rejection_is_always_retryable`).
- One joint pay+skill fetch = one atomic multi-domain admission
  **[B-G2]** (if B splits domain sets, C budget accounting splits
  with it — adapter absorbs the change).
- Reservation lifetime: held across dispatch only, released on
  completion/timeout **[B-G2]**; C extraction deadlines remain C-side.
- 0.5 RPS unpublished-quota defaults are **not** C planning
  constants: convergence models use documented caps where published,
  the default only as a labelled sensitivity case until U-03 resolves.

## 3. Interaction rules

1. Match admission and fetch admission never block each other: a
   saturated fetch domain must not delay match admission, and match
   saturation must not starve extraction convergence (Gate 5
   conformance tests 5–6 in ADMISSION_DESIGN).
2. Admission rejection does not invalidate cursors, epochs, or
   sessions; clients retry the same cursor with jittered backoff.
3. Validation precedes admission: boundary-rejected requests consume
   no match slot and no reservation.
4. Costs feeding M18: match admission 0 B/job; detail-fetch
   latency/WAL deltas measured at Gate 5 (disposable; hosted not
   measured until V6).

## 4. Open items

- **[B-G2]** B Gate 2 admission interface publication (request shape,
  rejection codes, lifetime) — adapter pins to it on publication;
  Gate 5 conformance suite then runs against the versioned contract.
- Freeze `MATCH_ADMISSION_FULL` code/body + Retry-After at Gate 4.
- Register lock namespace `20261208` in the Gate 3 lock-order
  inventory alongside B reservation lock order.
