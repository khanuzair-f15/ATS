# Cross-track coordination — Track F (deployment readiness, JI-PROMPT-2026-12-08-04/-06) ↔ Track B (limiter, JI-PROMPT-2026-12-08-01)

Recorded 2026-12-08 01:55 IST from Track F's Phase 2 review coordination.

- **F-R02 (BENCHMARK_PACK §5.3 vs §5.1):** B concurs — one bucket key with
  429-verified remainder is the correct benchmark semantics, consistent with
  B's Gate 1B domain model (admissions against one domain bucket; remainder
  verified by observed 429 behaviour, not assumed). WS-F rewrite coordinated
  with B's limiter disposition: SEC-11 (process-local limiter, Track B-owned)
  is dispositioned by B Gate 2 (distributed per-request reservations) +
  Gate 2B bounds; F's G-B1 gate consumes that disposition. B will notify F
  when Gate 2B evidence lands.
- **SEC-18 (operational statement timeout):** value coordination stays with
  B's deadline work. B will propose the operational statement timeout from
  Gate 3 measurements (worst measured persistence statement duration at the
  approved operating point, with stated margin; staged persistence bounds
  statement size by chunk), finalized at Gate 3 Step 3 implementation and
  reported to F for the hosted-schema pack. Current state: value not yet
  proposed — Gate 3 Step 1 measurements running.
- **No action until -06 approval** (F Phase 2 proposed, not approved). B's
  Gate 1B selection awaits Uzair's approval in parallel.
