# gate2b — Gate 2B disposition evidence

Gate 2B follow-up dispositions that do not belong to a single
measurement harness (spacing/WAL evidence lives in `../gate2b-spacing/`,
`../gate2b-wal/`, `../gate2b-wal-opt/`).

- `GATE5_R1_R5.md` — coordinator dispositions R1–R5 from Track D's
  Gate 5 conformance plan §4 + pending conditional-cap encodings
  (B57, 2026-12-09).
- `POLLCAP_SEMANTICS.md` — poll-cap semantics verification: defect
  found (poll floor blocked pagination/detail) and fixed with
  poll-initiation token semantics + `last_poll_at` anchor (B60,
  2026-12-10).
- `RETRY_AFTER_POLICY.md` — Retry-After fail-closed quarantine:
  valid values beyond 86,400 s persist in full (PERF-2026-12-10-15
  truncation defect fixed), >30 days flags operator review,
  malformed values bounded and never quarantine; cross-worker
  verification PG16+PG17 (B77, 2026-12-10; integrated into
  candidate as migration 0046 under INT-02/INT-03,
  JI-PROMPT-2026-12-11-02 — see
  `../int-02-03-b77-integration-2026-12-11.md`).
