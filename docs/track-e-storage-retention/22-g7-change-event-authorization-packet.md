# 22 — G7: `change_event` Capture-and-Delete Audit Record + Authorization Packet

**Gate:** Phase 4 G7 (file 20). **Status: authorization decision pending Uzair — this packet prepares the decision; it does not self-approve.** G7 blocks permanent adoption of P1 capture-and-delete, not Phase 4 testing.

## What P1 does (Phase 2, checkpoint §42)

When P1 eviction removes a closed job, `change_event` rows referencing its occurrences are captured (the eviction-relevant facts are recorded into the tombstone/batch-log record) and then deleted, because `change_event.occurrence_id` carries an FK that would otherwise RESTRICT occurrence deletion. P2 (closed-job non-live occurrence pruning) instead *unlinks* (`occurrence_id` set NULL) and retains the event rows; P2 unlinking was ratified in Phase 2. The P1 capture-and-delete path was implemented under the Phase 2 evidence-based resolution of the Phase 1 flag; permanent adoption requires this authorization.

## Audit-history implications

- **Destroyed:** per-occurrence `change_event` history for evicted jobs — the fine-grained sequence of observed changes (field-level change records tied to occurrences of jobs that are closed and evicted under retention pressure).
- **Retained:** the `closed_evicted` tombstone (identity, closure evidence summary, eviction metadata, shed-stage state), `retention_batch_log` entries (batch counts, byte accounting), and the job's canonical/cluster linkage needed for repost-rejoin. Search-visible state is unaffected (evicted jobs are closed and non-live).
- **Reconstruction limits:** after capture-and-delete, the exact per-occurrence change sequence of an evicted job cannot be reconstructed from the database. Repost-rejoin restores identity continuity via the tombstone, not the deleted event history. Any future audit question of the form "show every observed change to job X before eviction" is answerable only at tombstone-summary granularity.
- **Scope bound:** deletion occurs only inside P1 eviction of closed jobs past their retention horizon under the S-2/S-3 governed batch process; live and recently-closed jobs' events are untouched. P2-pruned occurrences keep their events (unlinked).

## Authorization basis check

- Phase 1 flag: `change_event.occurrence_id` unlinking before DELETE identified as FK-RESTRICT necessity, carried for Phase 2 ratification.
- Phase 2 resolution (checkpoint §42): capture-and-delete for P1 adopted on evidence (FK necessity + tombstone capture), P2 unlinking ratified. This was an implementation-phase resolution inside JI-PROMPT-2026-12-08-02's authorized scope, with the audit-history authorization explicitly deferred to Phase 4 (Decision-4 item, Uzair 2026-12-08 14:58 IST: "record the audit-history implications of P1 change_event capture-and-delete and verify its authorization before any permanent adoption").
- No hosted data is affected: hosted remains at revision 0021 with extraction off; P1 has never run hosted. The decision governs future hosted adoption.

## Decision requested from Uzair

**Option 1 — Authorize permanent adoption** of P1 capture-and-delete as designed (tombstone + batch-log retention as the audit record for evicted jobs). Consequence: Phase 4 closes G7 pass; hosted-adoption prompt may include P1 as-is.

**Option 2 — Require event retention** (e.g. unlink-and-retain like P2, or archive `change_event` rows for evicted jobs into a bounded audit table). Consequence: E implements the retention variant under a follow-up change; storage cost re-measured (event rows for evicted jobs accumulate — bounded by the same 30 d/retention arithmetic must be specified); G7 stays blocked until implemented and re-verified.

**Option 3 — Defer**: P1 remains implemented-but-not-adopted; hosted adoption excludes P1 eviction (admission control + P2 only) until decided. Consequence: capacity model loses P1 reclaim (measured −11.141 MiB maintained at 125K from P2 alone; P1 contribution per Phase 2 evidence), triggers re-derived without P1.

## Recommendation (E, for Uzair's decision)

Option 1, on the evidence: the tombstone preserves everything the product semantics require (identity continuity, closure evidence, rejoin), the deleted rows are occurrence-level change detail for jobs already closed past horizon, and Option 2's retention cost works directly against the binding 400 MiB budget that motivates eviction. If Uzair wants a middle path, Option 2 with a bounded audit table (e.g. 90 d retention, counted inside the 400 MiB) is implementable in one follow-up milestone.

**Recorded:** G9 boundary stands — W1–W17 latency acceptance remains **not measured** (S4 not dispatched); hosted quota accounting incl. WAL/backups **not measured**. No latency or hosted claim is made anywhere in Phase 4 evidence.
