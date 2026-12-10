# 02 — Security workstream (Track F, JI-PROMPT-2026-12-08-04)

Application-security audit and security preparation. Static,
read-only analysis of the preparation baseline plus disposable
verification where a check needs a running database. Findings are
recorded, not remediated here: remediation ownership is coordinated
with sibling tracks (B limiter/deadlines, C resume privacy, E
storage) — this track implements no competing changes.

- `SECURITY_FINDINGS_REGISTER.md` — permanent, evidence-backed
  register (SEC-2026-12-08-NN IDs): SQL injection, SSRF, authN/authZ,
  input validation, resource exhaustion, dependency vulnerabilities,
  supply-chain security, sensitive logging, CORS, unsafe external
  content, resume-data privacy. Each finding: evidence (file:line
  or measured test), severity, status word, owning track.
- `TLS_VERIFICATION_MATRIX.md` — three legs verified independently:
  application→pooler, pooler→database, direct. No end-to-end
  encryption claim from SSL Enforcement configuration alone;
  unverified segments recorded as limitations.
- `CREDENTIAL_AND_HARDENING.md` — credential inventory (names/scopes
  only, never values), B4 session-pooler exhaustion disposition
  options, operational-role hardening design (U-15), rotation
  procedures, bypass-token standing rule.
- `audit/` — raw audit outputs (grep inventories, dependency scan
  results) backing register entries.

## Completion note (2026-12-08)

Audit complete at preparation baseline `42d1d16`; Gate 0 pin
`e17b5633…` established (S1 run 47900828363 green, Track A final
acceptance 01:21 IST; Track F integration will be checkpoint §38).
Register: 35 findings — 1 high (SEC-11, Track B limiter
cross-reference), 16 medium, 15 low, 3 info; no critical.
Promotion/activation blockers: SEC-01 (B3 TLS), SEC-08
(cron-secret GUC readable by all roles), SEC-11 (Track B),
SEC-26/27 (publication wiring, F-KS-01/02), SEC-28 (synthetic
publishable, F-KS-03), SEC-30/31 (kill-switch semantics and
stale-policy wiring choice). pip-audit: project dependencies
clean on the resolved set; 12 advisories in pip 24.0 only.
All verdicts revalidate at the final release candidate.
