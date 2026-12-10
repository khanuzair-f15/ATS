# Track C Workstream E — security/adversarial battery

- `test_sec_cursor.py` — offline: cursor tampering, F/C6 vectors, epoch
  classification, admission gate, fold revocation, enumeration differential,
  resource bounds, logging capture. Gate 3b cursor defects
  RM-C-SEC-11..14 were fixed and un-xfailed at the overnight merge
  (canonical b64, payload ranges, KeyRing window, error mapping;
  job_id range follows the F-3B-7 UUID.int pin).
- `test_sec_artifacts.py` — offline: S11 loader/weights corruption matrix,
  bundle confinement, picker enumeration, codec abuse. Regression tests for
  RM-C-SEC-02..09.
- `test_sec_pg.py` — disposable PG (db-marked): privilege matrix, differential
  leakage oracle, revocation races, SQL-backed F vectors, definer abuse,
  admission races/cancellation, keyset SQL≡Python. Run via
  `plans/track-c-resume-matching/c7-gate3-entry/sec-e/run_sec_pg.py`
  (PG16 :55561 / PG17 :55562, chain to 0034). Characterised findings assert
  current behaviour and are dispositioned in the security report.

Report: `plans/track-c-resume-matching/c7-gate3-entry/sec-e/SECURITY_VERIFICATION_REPORT.md`.
