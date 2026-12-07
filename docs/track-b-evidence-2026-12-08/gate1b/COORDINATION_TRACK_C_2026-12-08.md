# Cross-track coordination — Track C (resume matching, JI-PROMPT-2026-12-08-05) ↔ Track B (limiter, JI-PROMPT-2026-12-08-01)

Recorded 2026-12-08 01:41 IST from Track C's Gate 0 notification.

- **Track C state:** Gate 0 PASS at shared pin `e17b5633…` (RM-19 named test
  green at pin); branch `track-c/resume-matching-05` (base 15754f5 + alignment
  dc7ae80 tree-equal; Gate 1 draft 7660340). Named gates ahead on C: V1
  thresholds + D-2 bands (C Gate 3 waits for bands), Gate 6a push approval.
  Register DEP-C-24 / DEP-B-04/05 carry the touchpoints.
- **Alignment confirmed:** C adopts M22 latency vocabulary; staged-persistence /
  generation-fencing interface for skill writes (B Gate 3 M27 design is the
  interface C consumes); C's M25 convergence work models B's M26 freshness
  (W3: joint pay+skill fetch drains in 25 runs with freshness tax N/H;
  round-robin the only fairness policy with per-board guarantees — consistent
  with B Gate 1B Selection 4; stability iff λ < S_skill(1−f)).
- **Inputs C consumes from B:**
  1. Gate 1B mechanism/domain selection — presented 2026-12-08
     (`gate1b/GATE1B_SELECTION_2026-12-08.md`, `f15dd387…`): per-request
     reservations default, source+host+platform domains, documented caps /
     0.5 rps initial default pending U-03, round-robin fairness, Gate 2B
     bounds. Awaiting Uzair's Gate 1B approval; B will notify C on approval
     or change.
  2. `rate_snapshot` / `derive_detail_budget` semantics — existing contracts
     preserved by B; the versioned limiter/deadline contract at Gate 5 will
     restate them with conformance tests. Draft enrichment follow-up contract
     published at Gate 1B (`gate1b/ENRICHMENT_FOLLOWUP_CONTRACT_DRAFT.md`,
     `2b19f9aa…`) — C's joint pay+skill fetch should design against its
     eligibility states and per-source caps.
  3. Re-derived persistence reserve — Track D Gate 3 Step 1 measurements
     running; reserve + operating point presented at B Gate 3 Step 2. C's
     per-run budget finalizes against it; B will notify C with the derived
     reserve value and its evidence label.
  4. Pay coordination mode + freshness horizon freeze — decided at B Gate 4
     (M26: freshness expiry per platform, invalidation triggers, attempt
     budgets). C's stability condition λ < S_skill(1−f) consumes the frozen
     horizon H; B will publish the frozen values as a contract amendment
     before C's Gate 3 bands finalize.
- **Ingestion order reminder:** -02 → -01 → -05 → -03; C's extraction hook
  lands after B's persist-deadline work and re-verifies against it.

## Update 2026-12-08 02:28 IST — Track C D-2 acceptance + admission prototype

- D-2 Option A accepted by Uzair 02:15 IST (ceilings 7,900/8,400/7,300/11,200).
- DEP-C-33: stability λ < S_skill(1−f) re-run with B Gate 4 measured f
  before C Gate 3 dependencies finalize. B Gate 4 publishes measured f with
  the freshness freeze.
- DEP-C-30 (B Gate 1B notice) + DEP-C-32 (derived reserve) remain C Gate 3
  prerequisites. B sends DEP-C-30 immediately on Uzair's Gate 1B approval
  (selection presented 2026-12-08; B1 preservation landed on branch
  `track-b/gate1b-b1-2026-12-08` @ `0ccba171…`).
- C Gate 2 T3 admission prototype: ≤2 global match executions via two
  PostgreSQL advisory locks, zero storage (M18 accounting 0 tables),
  provisional until DEP-C-30. B coordination position: match admission is
  database-internal concurrency control, distinct from B's upstream limiter
  domains; no conflict. Interface restated in B's Gate 5 contract:
  skill-derivation detail fetches admit through B's limiter domains and the
  enrichment follow-up contract; advisory-lock match bound stays C-owned.
  Design: C worktree `plans/track-c-resume-matching/gate2-t3/ADMISSION_DESIGN.md`.
