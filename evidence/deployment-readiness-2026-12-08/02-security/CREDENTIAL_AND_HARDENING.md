# Credential inventory & hardening design

**Prompt:** JI-PROMPT-2026-12-08-04 (Track F, Workstream C — Security)
**Date:** 2026-12-08 (IST) · **Preparation baseline:** local `42d1d16`
over `15754f5`. Design/pack only — no credential was created,
rotated or read in this audit. Env entries are names/scopes only.
**Gate 0 state:** pin established — `e17b5633…` (preservation +
operator pass measured; S1 run 47900828363 both legs green; Track A
final acceptance 2026-12-08 01:21 IST). Checkpoint §37 is Track A's
closure; Track F integration will be §38. This audit ran against
the preparation baseline `42d1d16`; verdicts must be revalidated at
the final integrated release candidate.

## 1. Role inventory (migrations + checkpoint §18/§20)

| Role | Privileges (evidence) | Used by | Credential holder |
|---|---|---|---|
| `postgres` (Supabase-managed owner) | Owner of all public relations; only JobIndex object-creation role; `rolbypassrls` retained, no FORCE RLS (G5b execution record, §18) | Migrations (operator-run, direct connection); operational `JOBINDEX_DATABASE_URL` (`/readyz` + extraction worker) | Uzair (password manager); never in chat/logs/Git |
| `search_reader` | Column-scoped SELECT (23 columns incl. `search_tsv_approved`; `description_text`/`description_html`/`search_tsv` excluded — migrations/README.md:156-157); writes denied (42501 verified G5); statement timeout 10 s, idle-in-transaction 60 s; RLS SELECT policies on job/job_occurrence/source/platform (G5b, USING(true) — column grants are the binding restriction); login-only, non-superuser, non-bypassrls | Search path via transaction pooler (6543), `prepared_statement_cache_size=0` | Vercel sensitive env (Preview now; Production at promotion) + Uzair's manager |
| `search_limiter` | SELECT/INSERT/UPDATE/DELETE on `search_rate_limit_bucket` only (migration 0021 + G5b grant); RLS policy `search_limiter_all`; no job/source access | Rate limiter via session pooler (5432) | Vercel sensitive env + Uzair's manager |
| `anon` / `authenticated` / `service_role` | Zero Data API exposure post-G5b: `data_api_catalog` 0, `data_api_columns` 0 (G5 PASS 50/50, §18); table privileges revoked dynamically for every public table; default privileges on tables revoked for the migration owner | Nothing in JobIndex (Data API unused) | Supabase platform keys (Uzair's dashboard); secret/service keys never in app envs |
| `supabase_admin` (platform) | 36 default-privilege entries `postgres` cannot alter (tables 24, sequences 9, functions 3) — documented platform limitation under G5-AC v2; binds only objects created by supabase_admin; no JobIndex object is | Supabase platform only | Platform |
| `PUBLIC` | No effective privileges (G5 matrix PASS incl. inherited/schema/function checks; migrations 0021/0022 revoke explicitly) | — | — |
| `jobindex_readiness` (proposed, §3) | Does not exist. Design below. | Would replace `postgres` in the operational env | Would be Vercel sensitive env + Uzair's manager |

**Lineage caveat (measured):** the hosted privilege posture above is
the product of operator-applied packs (G4 transactional grants +
G5b hardening SQL, SHA-256 `544cc32a…`, preserved at
`integration/phase_g/g5b_security_hardening.sql`), not of the Alembic
lineage alone. Migrations 0021/0022 self-harden their own tables
(RLS enable + revokes); baseline tables rely on G5b. Any rebuild
(R3/R4 restore route) must reapply G4 grants + G5b hardening and
re-run the G5 checker before the rebuilt project serves traffic.
Registered as SEC-2026-12-08-06.

**Function EXECUTE surface (not measured):** G5b revokes table
privileges; PostgreSQL grants EXECUTE on new functions to PUBLIC by
default. `dispatch_serverless_tasks` (migration 0004/0009, returns
int, SECURITY INVOKER) is therefore potentially callable via the
Data API RPC surface by any role holding EXECUTE, if the Data API
is enabled. G5's catalog checks measured 0 exposed catalog entries,
but this audit did not measure hosted function EXECUTE grants.
Registered as SEC-2026-12-08-07 with a hosted verification query in
the register.

## 2. Environment-name inventory (names/scopes only)

| Name | Scope | Sensitive | Notes |
|---|---|---|---|
| `JOBINDEX_DATABASE_URL` | Vercel Preview (+Production at promotion) | yes | Operational; `postgres` role today (exception, §3) |
| `JOBINDEX_SEARCH_DATABASE_URL` | Vercel | yes | `search_reader`, transaction pooler, verify-full |
| `JOBINDEX_SEARCH_LIMITER_DATABASE_URL` | Vercel | yes | `search_limiter`, session pooler, verify-full |
| `JOBINDEX_SEARCH_CURSOR_SECRET` | Vercel | yes | HMAC key for cursors; production gets a fresh value, never the Preview value |
| `JOBINDEX_CRON_SECRET` | Vercel + Supabase (pg_net header) | yes | Gates extract/monitoring/diagnostics; fail-closed when unset (`monitoring.py:141-158`) |
| `JOBINDEX_REAL_EXTRACTION` | Vercel | no | `0` until activation approval; `1` is an activation act |
| `JOBINDEX_USER_AGENT` | Vercel | no | Must be a real contact UA before any real fetch; code default is a placeholder (`settings.py:16-18`) |
| `PGSSLROOTCERT` | Vercel | no | `/var/task/certs/prod-ca-2021.crt` (verify-full) |
| `JOBINDEX_SEARCH_LIMITER_MODE` | local/S4 only | no | `local` refused on any deployment-shaped env (`rate_limit.py:256-268`) |
| `JOBINDEX_SEARCH_POOL_CLASS` | Vercel/local | no | `nullpool` default; validated against allowlist (`settings.py:128-137`) |
| `JOBINDEX_SECRET_<source-id>` / `JOBINDEX_SECRET_DIR` | worker env | yes | Per-source connector secrets by ID (ADR 0005, `context.py:464-491`); tenant config must never carry secrets (`base.py:41-49`) |
| `jobindex.cron_secret` (DB GUC) | Supabase database | yes | Read by pg_cron job to build the pg_net Authorization header (`supabase/cron.sql`). **Design flaw:** a database-level custom GUC is readable via `current_setting()` by any connected role, including `search_reader`/`search_limiter`. Registered as SEC-2026-12-08-08. |

Not set anywhere: any `VERCEL_AUTOMATION_BYPASS_SECRET` (count 0 —
standing rule §5), benchmark variables in hosted envs, Supabase
service/secret keys in app envs.

## 3. Operational-role hardening design (U-15) — pack only

Goal: no owner credential in any Vercel env. `/readyz` needs only a
database round-trip (`session.py:52-56` executes `SELECT 1`); the
extraction worker needs the operational write surface and keeps the
owner-grade connection only inside the worker path — see split
below.

**Design (two-role split):**

1. `jobindex_readiness` (new login role, non-superuser,
   non-bypassrls, no memberships):
   - `GRANT USAGE ON SCHEMA public` — no table grants at all;
     `SELECT 1` needs no table privilege.
   - `ALTER ROLE … SET statement_timeout='3s'`,
     `idle_in_transaction_session_timeout='10s'`,
     `CONNECTION LIMIT 5`.
   - RLS: no policies needed (no table access); RLS remains enabled
     on all tables as Data-API defense.
2. Worker connection: the extraction worker legitimately writes
   (ingestion, queue, fetch runs). Options, in preference order:
   (a) a dedicated `jobindex_worker` role with DML only on the
   operational tables it touches (source, job, job_occurrence,
   fetch_run, serverless_task_queue, platform strategy columns,
   publication_approval_record SELECT), no DDL, no ownership, no
   bypassrls, RLS policies scoped TO the role; (b) retain
   `postgres` for the worker env only and record the exception.
   Option (a) is the recommended end state; it is a larger grant
   design and needs its own disposable-PG proof before hosted
   application.
3. Env swap sequence (operator-run, at promotion): create roles →
   apply grants → negative tests (below) on disposable PG17 →
   set Preview envs → redeploy Preview → `/readyz` 200 + search
   smoke + one extraction dry-run (disabled-source path) → set
   Production envs at promotion → remove `postgres` DSN from all
   Vercel envs → verify `pg_stat_activity` shows no `postgres`
   backends from function traffic.
4. Negative tests (42501 expected): readiness role INSERT/UPDATE/
   DELETE/SELECT on job, source, search_rate_limit_bucket;
   worker role DDL (CREATE TABLE), SELECT on
   publication_approval_record write attempts, TRUNCATE anywhere;
   both roles: `SET ROLE postgres` denied, Data API catalog still
   0.
5. Rollback: re-point envs to the previous DSNs + redeploy (roles
   remain, harmless); no schema change to undo.

Status: **not measured** (design only; execution needs its own
approval at promotion). The `postgres`-in-env exception remains
open until then — SEC-2026-12-08-09.

## 4. Rotation procedures (per credential class)

- **`search_reader` / `search_limiter` passwords:** operator
  `ALTER ROLE … PASSWORD` over the direct verify-full connection →
  update Vercel envs (Preview + Production together; one database,
  one password) from the password manager → redeploy → verify
  `/readyz`, search smoke, limiter 60→429 spot check → record
  (date, role, verifier; never the value). Rollback: re-ALTER to
  the previous password + env revert + redeploy. NullPool
  short-lived connections drain naturally.
- **`JOBINDEX_SEARCH_CURSOR_SECRET`:** set new value → redeploy.
  Outstanding cursors fail signature validation (400); clients
  restart pagination. No DB change. Schedule in low traffic.
- **`JOBINDEX_CRON_SECRET`:** set new value in Vercel **and** in
  the pg_cron secret store in the same window → redeploy → verify
  one authenticated monitoring call + one pg_net trigger. Old
  secret rejected immediately after redeploy. (If SEC-2026-12-08-08
  is remediated first, the store is a restricted table/Vault entry
  readable only by the cron-owning role.)
- **`postgres` password:** dashboard reset → update operational
  env (until §3 lands) + operator tooling → maintenance window →
  verify `/readyz` + read-only `alembic current`. Highest blast
  radius; never combined with another change.
- **Per-source connector secrets (`JOBINDEX_SECRET_*`):** replace
  env/file value → next worker invocation picks it up (resolved
  per ConnectorContext, `context.py:841`); verify one extraction
  run for that source. Comeet publisher token, when issued, enters
  only through this route.
- **Supabase PAT / Vercel tokens / GitHub App:** revoke-and-reissue
  in the respective dashboard; scoped PATs only (never the classic
  full-access browser token); Muse reconnects under fresh
  consent. Any token exposed in a tool message or log is rotated
  immediately (G7 precedent).

## 5. Standing rules & quarterly review checklist

Standing rules:

1. Runtime paths use `search_reader`/`search_limiter` only; the
   `postgres` operational env is the single recorded exception
   until §3 executes.
2. No credential values in chat, logs, Git, evidence or CI.
   Evidence records names/scopes only. Muse never holds the raw
   DB password; password-bearing steps are operator-run.
3. Preview and Production hold different secret values (cursor
   secret at minimum; DB role passwords rotate both targets
   together because the database is shared).
4. Service/secret keys never enter Vercel envs; no
   `NEXT_PUBLIC_*`-style client-visible env exists.
5. **Bypass-token standing rule:** Vercel automation bypass count
   stays 0. Any future token is single-purpose, created and
   revoked inside one authorized task, with independent
   post-revocation verification (G7 closeout shape). SEC-2026-12-08-10.
6. Per-source secrets resolve by source ID only; tenant config
   carrying a secret key fails construction (`base.py:41-49`).

Quarterly review (operator-run, Muse reviews evidence):

- [ ] G5 checker re-run: privilege matrix, 42501 negatives,
      `data_api_catalog` 0, default privileges in scope 0,
      RLS on all tables, bucket/reader policies present.
- [ ] Function EXECUTE inventory: no PUBLIC/anon/authenticated
      EXECUTE on operational functions (SEC-2026-12-08-07 query).
- [ ] Env-name inventory vs §2 (names/scopes read back from
      Vercel/Supabase dashboards; values never recorded).
- [ ] Bypass count 0 read back from Vercel records.
- [ ] CA bundle fingerprint vs Supabase's published CA
      (`80:70:25:AD:…:CA:FA`); expiry horizon check.
- [ ] `pg_stat_ssl` spot check per TLS matrix leg 2 state.
- [ ] Dependency audit re-run (pip-audit) against the deployed
      lockfile once one exists (SEC-2026-12-08-13).
- [ ] Access review: Supabase/Vercel/GitHub members and tokens;
      revoke anything unowned.

Skipped / not checked: hosted role/grant state was not re-measured
in this audit (no hosted access authorized); §1 rests on G5
evidence (2026-12-06) and migration text at the preparation
baseline. The §3 worker-role grant set is a design sketch, not a
measured grant matrix — it must be proven on disposable PG before
any hosted application.
