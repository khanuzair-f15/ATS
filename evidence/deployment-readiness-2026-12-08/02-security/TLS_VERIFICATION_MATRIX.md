# TLS verification matrix — three legs, independently evidenced

**Prompt:** JI-PROMPT-2026-12-08-04 (Track F, Workstream C — Security)
**Date:** 2026-12-08 (IST) · **Preparation baseline:** local `42d1d16`
over `15754f5` (repo-integration, read-only audit)
**Gate 0 state:** pin established — `e17b5633…` (preservation +
operator pass measured; S1 run 47900828363 both legs green; Track A
final acceptance 2026-12-08 01:21 IST). Checkpoint §37 is Track A's
closure; Track F integration will be §38. This audit ran against
the preparation baseline `42d1d16`; verdicts must be revalidated at
the final integrated release candidate.

**End-to-end encryption is NOT claimed.** Each leg below carries its
own mechanism, evidence and status word (pass / fail / partial /
estimated / not measured / blocked). A configuration setting is
never treated as proof of encryption on any leg.

## Leg 1 — Application → pooler (Vercel function → Supavisor)

| Item | Detail |
|---|---|
| Mechanism | `ssl=verify-full` in each DSN + bundled Supabase Root 2021 CA via `PGSSLROOTCERT=/var/task/certs/prod-ca-2021.crt`; asyncpg enforces chain + hostname verification natively. Engines set only timeout `connect_args` and never override TLS (`search_session.py:94-105`, `session.py:30-34`, `rate_limit.py:147-150`). |
| Evidence | Operator verify-full PASS 2026-12-05 (certs/README.md); hosted G7 `/readyz` DB-ok proves live verify-full connections from the Preview function (checkpoint §20); CA file SHA-256 `70072358…` and X.509 fingerprint `80:70:25:AD:…:CA:FA` re-measured in this audit and matching `certs/README.md` exactly (audit/08-supply-chain.txt). CA valid 2021-04-28 → 2031-04-26. |
| Status | **pass** for the measured Preview configuration. |
| Gap | TLS strength is entirely DSN/env-dependent: no code rejects a DSN lacking `ssl=verify-full`, and no startup assertion checks `PGSSLROOTCERT` presence (grep evidence audit/13-tls-worker-regex.txt: zero ssl handling in `src/`). A mis-entered production DSN could silently weaken this leg. Registered as SEC-2026-12-08-03. |
| What closes the gap | A startup DSN assertion (hosted DSNs must carry `ssl=verify-full`; `PGSSLROOTCERT` must resolve) plus a production `/readyz` + negative test (wrong-CA DSN fails closed) at promotion. |

## Leg 2 — Pooler → database (Supavisor → PostgreSQL)

| Item | Detail |
|---|---|
| Mechanism today | Supabase default with SSL Enforcement off: the pooler terminates client TLS and connects to Postgres unencrypted. |
| Evidence | `pg_stat_ssl=false` on pooler backends, measured in Phase G (checkpoint §20/§21, blocker B3). Client-side evidence cannot measure this leg; no new hosted measurement was taken in this audit (hosted access not authorized). |
| Status | **fail** (plaintext leg, measured). Recorded as a limitation, never a pass. |
| What SSL Enforcement changes | Postgres rejects non-SSL connections; Supavisor then establishes backend connections over TLS. Applying it restarts the database. **The setting itself is configuration, not proof.** |
| Verification that would close it (operator-run, post-enablement) | (1) `pg_stat_ssl=true` sampled on pooler backends for each pool mode in use (transaction 6543 search_reader; session 5432 search_limiter + operational); (2) a deliberate non-SSL connection attempt is rejected; (3) direct verify-full connection succeeds; (4) `/readyz` 200, search smoke 200, limiter 60→429 spot check on one connection; (5) connection counts return to baseline; (6) restart duration and timestamps recorded. B3 moves from fail to pass only on this evidence bundle. |
| Interim risk statement | Job data and role credentials traverse this leg in plaintext inside the Supabase network. The leg does not cross the public internet; exposure requires an attacker already inside the platform network or a platform compromise. Any "encrypted in transit" claim before closure would be false. |

## Leg 3 — Direct database connections (operator tooling, migrations)

| Item | Detail |
|---|---|
| Mechanism | Operator packs (G2/G4) connect directly with verify-full against the same bundled CA; migrations run over the direct connection by the operator, never by Muse. |
| Evidence | G2/G4 operator executions measured verify-full direct connections (checkpoint §18; certs/README.md operator PASS 2026-12-05). Migration route requires the direct connection (session features, DDL); pooler transaction mode is not used for migrations. |
| Status | **pass** for the measured operator route; **not measured** for any future operator machine until its first verify-full connection is recorded. |
| Requirements carried into every future pack | DSNs carry `ssl=verify-full`; CA path pinned to the recorded fingerprint `80:70:25:AD:…:CA:FA`; a non-SSL or wrong-CA attempt must fail loudly, never fall back; evidence records the observed `pg_stat_ssl` for the direct session. |

## Cross-leg notes

- **Certificate lifecycle:** the bundled root expires 2031-04-26
  (measured). If Supabase rotates its root earlier, verify-full
  fails closed (connections refused) — safe but an outage; the
  quarterly review (CREDENTIAL_AND_HARDENING.md) re-checks the
  published CA fingerprint against the bundle.
- **No downgrade path exists in code:** nothing sets
  `ssl=require` or disables verification; the only downgrade route
  is a mis-entered DSN, which SEC-2026-12-08-03 addresses.
- **Outbound HTTPS to ATS platforms** (extraction) is a separate
  surface: httpx verifies certificates by default (no `verify=False`
  anywhere in `src/` — grep evidence audit/02-ssrf.txt); platform
  hosts are fixed by connector templates. Status: **pass** by
  construction; per-platform live TLS behaviour was measured during
  S7 live verification (Phase H), not re-measured here.

Skipped / not checked: no hosted TLS measurement was taken in this
audit (hosted access requires its own approval); Supabase-internal
legs beyond pooler→database (e.g. platform replication) are outside
JobIndex's measurable surface and remain **not measured**.
