# Track C C6 — Security, pagination & privacy

Assignment C6 under JI-PROMPT-2026-12-08-07/-05 (base `2b99601`,
branch `track-c/c6-security`). Local commits only; no push.

## Files

- `CURSOR_HARDENING_VERIFICATION.md` — requirement-by-requirement
  verification of the cursor codec (salt, domain separation, full
  parameter binding, per-field tamper, historical-epoch fail-closed),
  five audit gaps found and fixed, residual limits.
- `CURSOR_SECRET_OPS_INTERFACE.md` — C-side cursor-secret interface
  spec for Track F (DEP-C-21/QF-12): provisioning requirements,
  frozen derivation, rotation contract, published test vectors.
- `API_BOUNDARY_VALIDATION.md` — skill-ID validation and
  dictionary-compatibility pipeline, generic non-probing error
  taxonomy (core: `src/jobindex/skills/matching/boundary.py`).
- `ADMISSION_INTERFACE.md` — ≤2 match bound as settled by the Gate 1B
  re-base, joint C↔B admission accounting, [B-G2] interface points.
- `PUBLICATION_PRIVACY_LOGGING_SPEC.md` — publication eligibility,
  request-scoped resume privacy, logging allowlist/denylist,
  deny-by-default matrix, Gate 5 re-proof hooks.
- `BROWSER_RESUME_PARSING_RESEARCH.md` — research only: client-only
  resume parsing options (PDF.js/mammoth/Tesseract), privacy
  properties, no-storage design, phased recommendation. No frontend
  implementation authorized; Phase 0 remains manual-first and
  dictionary v1 remains not activated pending alias review.

## Code & tests

- `src/jobindex/skills/matching/cursor.py` — C6 hardening (payload
  ranges, rotation-deadline discipline, strict-JSON filter hashing).
- `src/jobindex/skills/matching/boundary.py` — boundary validation,
  log-safe summaries, limiter-rejection state mapping.
- `tests/skills/matching/test_cursor_hardening.py`,
  `test_boundary_validation.py` — C6 suites incl. frozen vectors.

## Status

Cursor hardening, boundary validation, admission interface and
privacy/logging specs complete and test-verified offline (hosted not
measured; V6 remains the hosted gate). Outstanding: B Gate 2
interface publication ([B-G2] adapter pinning), Gate 4 route wiring
(snapshot-read epoch state, body-redaction), Gate 5 re-proofs.
