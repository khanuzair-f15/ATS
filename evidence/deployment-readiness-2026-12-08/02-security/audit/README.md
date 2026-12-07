# audit/ — raw evidence for the Track F security audit

**Prompt:** JI-PROMPT-2026-12-08-04, Workstream C (Security).
**Baseline:** local `42d1d16` over `15754f5`, repo
`~/workspace/jobindex-q22/repo-integration` (read-only).
**Method:** static grep inventories + direct code reads + one
disposable dependency scan (pip-audit in `/tmp/sec-audit-venv`).
No hosted system was contacted. Secret values were never copied:
scans record file:line + pattern class only.

| File | Contents |
|---|---|
| `01-sql-injection.txt` | `text()`/`execute()` inventory, f-string SQL candidates (none), ORDER BY surfaces |
| `02-ssrf.txt` | Outbound fetch inventory, redirect handling, private-IP protections (none at transport layer) |
| `03-authentication.txt` | Secret/auth surfaces, fail-closed 503 sites |
| `04-authorization.txt` | RLS/policy/grant greps over migrations (thin — see 04b) |
| `04b-migrations-authz.txt` | Migration RLS enables, grants/revokes, functions/views, role creation |
| `05-input-validation.txt` | Pydantic bounds, Query params, payload-limit greps |
| `06-resource-exhaustion.txt` | Timeouts, size caps, decompression, regex inventory, limiter |
| `07-dependencies.txt` | pyproject.toml verbatim + lockfile absence |
| `07b-resolved-versions.txt` | `pip freeze` of the resolved audit venv |
| `07c-pip-audit.json` / `07d-pip-audit.txt` | pip-audit 2.10.1 results |
| `08-supply-chain.txt` | Workflow `uses:` pinning, permissions (none), vercel.json, CA cert openssl output |
| `08b-supply-chain-detail.txt` | CI inline-credential shapes (values redacted), pip install lines, certs/README provenance, runtime_trace fields |
| `09-sensitive-logging.txt` | Logging statements, error handlers, `str(exc)` sites |
| `10-cors.txt` | CORS grep (empty) + middleware inventory |
| `11-external-content.txt` | Parser inventory, sanitization greps, apply-URL sites |
| `12-resume-privacy.txt` | Description/raw exposure greps, synthetic exclusion, resume references (none) |
| `13-tls-worker-regex.txt` | TLS config in code (none), engine connect_args, worker budgets, regexes, statement timeouts |
| `14-env-and-grants.txt` | Env-name inventory, reader-matrix references, G5b hardening scope + SHA-256 |
| `15-secret-shape-scan.txt` | Secret-shaped strings by file:line + pattern class only |
| `16-b4-exhaustion-probe-design.md` | Hosted B4 probe design (not run) |

Findings live in `../SECURITY_FINDINGS_REGISTER.md`; TLS verdicts in
`../TLS_VERIFICATION_MATRIX.md`; credential design in
`../CREDENTIAL_AND_HARDENING.md`.
