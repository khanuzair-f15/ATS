# Enrichment follow-up contract — DRAFT (Gate 1B, for Track E S-4 design)

Status: draft published at Gate 1B per DEP-E-I6; finalized at Gate 4 with
conformance tests. Consumers: Track E S-4 (exactly-once via job_origin_identity),
-03 connectors (detail-fetch eligibility), -05 (extraction hook ordering).

## Task kind

`enrichment_followup` — a bounded, idempotent task enqueued immediately when a
listing run observes an eligible posting lacking required detail fields.
Idempotency key: (job_origin_identity, detail_revision). Duplicate enqueue is
a no-op. Follow-ups claim through the same claim/fencing path as listing
tasks (M5/M19) and admit through the distributed limiter like any request.

## Eligibility states (per posting)

- `needs_detail` — required fields missing; eligible for follow-up.
- `enriched` — detail present and fresh; not eligible.
- `stale_detail` — detail present but invalidated (detail-only change detected,
  freshness expiry reached, or authorized reprocessing); eligible again.
- `detail_unavailable_transient` — fetch failed transiently (429/5xx/timeout);
  eligible after backoff, bounded attempts.
- `detail_unavailable_permanent` — fetch failed permanently (404/gone/auth);
  not eligible until source state changes; never retried unboundedly.
- `closed` — posting closed; enrichment stops; tombstone rules (Track E)
  govern retention.

## Freshness / invalidation triggers (M26)

Detail-only change (listing hash stable, detail hash changed), configurable
freshness expiry per platform, authorized reprocessing (operator/decision),
source re-activation after closure. Every transition records its trigger;
no silent re-enrichment loops (attempt budget + backoff + terminal states).

## Bounds

Per-run detail budget (requests and wall-clock), per-source follow-up cap per
window, global fairness via round-robin/aging claim order (Gate 1B Selection
4). Convergence criterion: every `needs_detail`/`stale_detail` posting reaches
`enriched` or a terminal state within a stated number of follow-up runs under
the platform cap; starvation test: large-board follow-ups cannot indefinitely
defer small-source follow-ups (Gate 4 evidence).

## Interface to storage (Track E)

Enrichment writes detail fields through the normal persistence path; storage
accounting (S-1 serializer, sub-budgets) sees enriched rows as ordinary job
rows — no enrichment-specific storage class. S-4 exactly-once keys on
job_origin_identity, unchanged by enrichment state transitions.
