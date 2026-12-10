# Safeguards Design (Workstream B) — JI-PROMPT-2026-12-08-02

Design-only deliverable for safeguards S-1…S-5 of the approved storage-retention prompt
(Track E). No code, migration, or database change is contained in this directory; SQL in the
design document is sketch-level.

## Contents

- `SAFEGUARDS_DESIGN.md` — the design: S-1 concurrency-safe admission accounting
  (reservation ledger, atomic admission flow, expiry, fail-closed bounds, reconciliation
  drift), S-2 tombstone sub-budget (24 MiB soft / 40 MiB hard caps, pressure bands,
  field-shedding, retention-review artifact), S-3 adaptive eviction batch sizing
  (duration/lock-driven controller, resumable cursor, bounded invocations, telemetry),
  S-4 deferred-posting reconsideration (state machine, re-presentation rule, fairness,
  expiry), S-5 tombstone kinds schema (`closed_evicted` vs `quota_deferred`, two-row model,
  kind-conditional constraints, partial indexes). Each safeguard carries rejected
  alternatives, named test obligations with pass criteria, risks, and not-measured items.
  §8 maps tests to implementation phases; §9 is the migration 0025 checklist.

## Status

- Gate 0 was **partial, not passed** at approval (S1 PG16/17 outstanding); implementation
  starts only after Gate 0 passes. This design is schema-free preparation and does not
  authorize implementation by itself.
- All numbers are labelled measured (Track D2 disposable PG16) or estimated with basis;
  estimated constants are Phase 2/3 calibration obligations, not acceptance values.
- Skills followed: @ponytail, @karpathy-guidelines, @supabase,
  @supabase_postgres_best_practices (all available and read).
