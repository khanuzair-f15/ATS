# Cross-track coordination — Track D (Remaining 67, JI-PROMPT-2026-12-08-03) ↔ Track B (limiter, JI-PROMPT-2026-12-08-01)

Recorded 2026-12-08 01:46 IST from Track D's coordination record (D3:
`integration/evidence/remaining67-2026-12-08/dependencies/CROSS_TRACK_DEPENDENCIES.md`,
SHA `bc24ef4a…`; proposed entries DEP-D-05…10).

- **Track D state:** prompt review reconciled/proposed (SHA `55f101d9…`);
  implementation blocked until Uzair approves -03.
- **Adopted by D (B concurs):** PERF-06/07/08 bind every connector (M2′/A13);
  deadline + persistence reserve + total-attempt counters now; versioned
  limiter contract + claim fencing + staged persistence consumed after B
  Gates 2–3; connectors add no claim-path logic; Gate C claim SQL changes
  once, B-sequenced; ingestion order -02 → -01 → -05 → -03 with template
  contract version pinned per wave.
- **U-D7 (WS-F POST-path policy review):** B concurs with D's recommendation —
  -03 coordinator owns the POST-path policy review (JOIN GraphQL POST, ADP
  POST search; non-public_read client path, SSRF/redirect review); B reviews
  the limiter surface (POST endpoints admit through the same source/host/
  platform domains; POST-specific quota semantics, if any, enter the domain
  table as constraint types). B ownership is not needed.
- **Schema-bearing Gate 1B selection:** B's selection includes limiter state
  tables (one migration, landing-order numbering; -02 schema first). Per D's
  M9 renumbering protocol this inserts one revision ahead of later -03 waves;
  no exception needed. B will notify D of the migration's landing position
  when Gate 2 implementation fixes it.
- **Reserve interface:** the persistence reserve D adopts now is the current
  4.0 s reserve; B's Gate 3 Step 2 re-derivation (measurement track running)
  will publish the derived reserve with its evidence label, and the versioned
  contract at Gate 5 pins it per wave.
- **Contract timing:** draft enrichment contract published at Gate 1B;
  versioned limiter/deadline contract at Gate 5 with conformance tests —
  D waves before Gate 5 pin the draft + current deadline/reserve semantics.
