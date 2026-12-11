# INT-06 — Track F security verification on the integration candidate

Prompt: `JI-PROMPT-2026-12-11-02`, worker INT-06. Base candidate
`9a4f44d` (migrations `0039`–`0045`; privilege hardening `158c1d5`,
`820b513` already present). Worktree branch `ji11-02-int-f`.
Verification-focused: one defect class reproduced and fixed
(`SEC-2026-12-11-01`), two further findings recorded with permanent
IDs for post-merge handling. Nothing activated; no hosted contact.

Every verdict carries one label: pass / fail / partial / estimated /
not measured / blocked. Every result names its executing role;
owner/superuser-measured results are labelled partial for role
claims. B77 migration `0046` cells are deferred to post-merge and
listed in §7.

## 1. Method and environments

Disposable clusters (loopback only, `jit=off`), explicit-revision
migration to `0045_c_epoch_suspect_atomicity` (never bare head):

- PG16.16 port 55616, PG17.12 port 55617.
- Per engine: vanilla DB (`intf16`/`intf17`) and Supabase-simulation
  DB (`intf16s`/`intf17s`).
- Data API roles `anon`/`authenticated`/`service_role` pre-created
  (LOGIN) on both clusters before migrations, so `0039`'s
  role-exists revoke paths execute. Simulation DBs additionally
  received hosted-style default privileges before migrations:
  `GRANT USAGE ON SCHEMA public` + `ALTER DEFAULT PRIVILEGES ...
  GRANT ALL ON TABLES/SEQUENCES/FUNCTIONS` to all three Data API
  roles, and `service_role BYPASSRLS`. This mirrors the platform
  defaults the codebase already defends against in
  `0025`/`0027`/`0028`/`0031`/`0041`.
- Restricted roles were given LOGIN + a disposable password after
  migration (operator-provisioning simulation; migrations create
  them NOLOGIN) so probes run as direct LOGIN connections, not
  only `SET ROLE`.

Commands (representative; `$PY` = candidate venv python,
`PYTHONPATH=<worktree>/src`):

```
alembic upgrade 0045_c_epoch_suspect_atomicity          # x4 DBs
python docs/track-f-security/int06_probe.py 55616 intf16  pg16-vanilla out.json
python docs/track-f-security/int06_probe.py 55616 intf16s pg16-sim     out.json
python docs/track-f-security/int06_probe.py 55617 intf17  pg17-vanilla out.json
python docs/track-f-security/int06_probe.py 55617 intf17s pg17-sim     out.json
pytest tests/db/test_privilege_hardening.py tests/db/test_publication_wiring.py \
  tests/db/test_publication_recording_db.py tests/db/test_scheduler_secret.py \
  tests/db/test_scheduler_gated_db.py tests/db/test_scheduler_fencing.py \
  tests/db/test_w117_promotion_gate.py tests/db/test_suset_nonsuperuser_db.py \
  tests/db/test_search.py -q                            # PG16 + PG17
pytest tests/test_publication_policy.py tests/test_publication_recording.py \
  tests/test_scheduler_auth.py tests/connectors/test_shared_security.py \
  tests/test_dsn_guard.py tests/test_search_retry.py \
  tests/test_search_cursor.py tests/test_url_security.py -q
alembic downgrade 0038_wave1a_coverage && alembic upgrade 0045_c_epoch_suspect_atomicity
```

Test DSNs: operational `postgres` (owner, disposable), search
`search_reader`, limiter `search_limiter`, all loopback disposable.

## 2. Defects found

### SEC-2026-12-11-01 — Data API default-ACL exposure (FAIL → FIXED)

Reproduced on both simulation DBs pre-fix (130-probe run, 17
mismatches, all Data API):

- `0039` revoked Data API privileges on existing objects and PUBLIC
  default privileges, but never revoked Data API *default*
  privileges. Every object created after `0039` therefore carried
  hosted default grants: skill tables/views (`0043`/`0044`),
  `publication_effective_policy` (`0042`, `service_role`),
  scheduler/skill functions (`0041`/`0043`–`0045`, including
  `SECURITY DEFINER` `skill_recompute_write`, stale-mark and
  epoch-suspect functions), identity sequences.
- `service_role` was absent from `0039`'s revoke list entirely: it
  retained schema USAGE + default grants + BYPASSRLS and could
  SELECT/INSERT application tables, read both skill views and the
  approval record, and EXECUTE `dispatch_serverless_tasks` and the
  definer recompute path (probe-observed `ok`, INSERTs reached
  constraint checks). `0041`'s explicit `service_role` revoke on
  scheduler tables held (secret/state/nonce denied) — the explicit
  pattern works; it was simply not applied elsewhere.
- `anon`/`authenticated` were denied in practice by `0039`'s schema
  USAGE revoke (SQLSTATE 42P01), but held latent table/sequence/
  function privileges on post-`0039` objects (default-ACL probe:
  new table SELECT / new sequence USAGE = true). Any later schema
  USAGE grant would have reopened them.

Fix (narrow, pre-merge migration edits; hosted application still
needs its own approval):

- `0039`: `service_role` added to `_DATA_API_REVOKE`; new
  `_DATA_API_DEFAULT_PRIVILEGES` revokes Data API default
  privileges on tables/sequences/functions; docstring updated.
- `0042`: `service_role` revoke added on
  `publication_effective_policy`.
- `0043`/`0044`/`0045`: closing Data API sweep
  (`REVOKE ALL ON ALL TABLES/SEQUENCES/FUNCTIONS ... FROM
  anon/authenticated/service_role`, role-exists guarded), matching
  the `0041` pattern.

Regression: `test_data_api_roles_hold_nothing` +
`test_default_acl_grants_nothing_to_data_api` in
`tests/db/test_privilege_hardening.py`. Verified: both fail on a
pre-fix simulation DB, pass post-fix on vanilla + simulation,
PG16 + PG17. Post-fix probe: 130/130 on all four DBs.

### SEC-2026-12-11-02 — SEC-09 operational-role grant completeness (PARTIAL, deferred to 0046)

`jobindex_worker` (0040) predates the B/E/C runtime tables. Under a
worker DSN the following runtime paths fail closed with 42501
(probe-verified as `jobindex_worker` LOGIN): B limiter
(`rate_domain`, `rate_reservation`, `rate_waiter`), E storage
(`storage_budget_state`, `storage_admission_reservation`,
`job_tombstone`, `retention_state`, `retention_batch_log`), B
staging (`ingest_generation`, `ingest_staged_posting`), enrichment
(`job_enrichment`), `dedup_reconcile_sweep`, and the scheduler
nonce store + activation flag (`scheduler_nonce` INSERT/DELETE/
SELECT via `record_nonce`, `scheduler_state` SELECT via
`scheduler_state_enabled` — both run on the operational session).
`skill_approval_record` has no INSERT grant for any runtime role
(writer determination needed). Sequences created after `0040` also
lack worker USAGE (identity-column inserts work without it —
verified by the worker approval-record insert probe).

This is fail-closed (availability, not confidentiality), but hosted
adoption of the worker DSN (SEC-09) would break those paths and
create pressure to revert to the owner DSN. Not fixed here: grant
widening across B/E/C surfaces belongs in the post-merge `0046`
cell with coordinator ratification (§7). `scheduler_secret` denial
for the worker is permanent and test-locked
(`test_worker_scheduler_secret_denied`).

### SEC-2026-12-11-03 — Future-function PUBLIC EXECUTE residual (PARTIAL, controlled)

`0039` claimed its grant-then-revoke default-ACL materialization
stops future functions receiving PUBLIC EXECUTE. Reproduced false
on PG16.16 and PG17.12: PostgreSQL re-merges the built-in
`acldefault` PUBLIC EXECUTE into every new function's ACL at
`CREATE FUNCTION` time, regardless of `pg_default_acl` content
(entry `{postgres=X/postgres}` still yields a PUBLIC-executable
function; a fresh role executed it). No default-privilege
statement can strip it.

Control (already the project pattern, now documented in `0039`):
explicit `REVOKE ... FROM PUBLIC` in every function-creating
migration (`0041`, `0043`, `0044`, `0045` all do) plus
`test_no_public_execute_on_functions`, which asserts no app
function carries PUBLIC EXECUTE. Verified at `0045`: zero app
functions with PUBLIC EXECUTE on all four DBs. Residual risk: a
future migration that forgets the revoke silently exposes EXECUTE
to every role; the suite assertion is the tripwire. `0046` must
follow the pattern (§7).

## 3. Per-requirement verdicts

| # | Requirement | Verdict | Evidence (executing role) |
|---|---|---|---|
| R1 | Restricted roles exist, NOLOGIN from migrations, no SUPERUSER/BYPASSRLS (owner excepted), no role memberships | pass | Definition dump: `search_reader`, `search_limiter`, `jobindex_worker`, `jobindex_readiness`, `jobindex_scheduler`, `skill_worker`, `publication_policy_owner` all non-superuser, non-BYPASSRLS; `pg_auth_members` empty for restricted roles; `SET ROLE` escalation probes 42501; `publication_policy_owner` LOGIN denied 28000. LOGIN in probe env = operator-provisioning simulation. |
| R2 | Default-deny PUBLIC (schema, tables, sequences, functions, future objects) | partial | PUBLIC holds no schema/table/sequence privileges; new-table/sequence probe denied. Future-function PUBLIC EXECUTE cannot be removed via default ACL — SEC-2026-12-11-03; per-function revokes + suite assertion hold at 0045. |
| R3 | Data API roles (`anon`/`authenticated`/`service_role`) hold nothing, existing + future objects | pass (post-fix) | SEC-2026-12-11-01. Pre-fix: fail on simulation (17 probe mismatches). Post-fix: 130/130 probes all DBs; default ACL carries no Data API entries; schema ACL has no Data API USAGE. |
| R4 | `search_reader` column-scoped projection + role timeouts | pass | Column ACL dump matches `0039` projection exactly incl. `source.tenant_status` (`820b513`); `SELECT *`, `source.config`, `job.content_hash`, `job.skill_ids`, base approval/bucket/scheduler tables all 42501 as reader LOGIN; `statement_timeout=10s` + `idle_in_transaction_session_timeout=60s` effective at LOGIN (`pg_sleep(11)` cancelled 57014). |
| R5 | `search_limiter` bucket-only | pass | Bucket INSERT ok; job/scheduler/limiter-reservation reads 42501 as limiter LOGIN. |
| R6 | `jobindex_worker` operational surface: append-only approvals, no DDL, no scheduler secret, dispatch allowed | pass for stated surface; partial overall | Approval INSERT ok, UPDATE/DELETE 42501 (privilege level; append-only trigger also blocks owner UPDATE, P0001); DDL 42501; `scheduler_secret` 42501; dispatch + closure view ok. Grant completeness for B/E/C runtime tables: SEC-2026-12-11-02 (0046 cell). |
| R7 | `jobindex_readiness` revision-only | pass | `alembic_version` SELECT ok; job/scheduler reads 42501 as readiness LOGIN. |
| R8 | `jobindex_scheduler` secret/state read-only, signed headers, no secret in output | pass | Secret/state SELECT ok; secret INSERT 42501; job read 42501; headers function executes and canary secret absent from returned headers. Nonce store not writable by scheduler/worker: fail-closed, SEC-2026-12-11-02. |
| R9 | `skill_worker` seam boundaries (0043–0045) | pass | Decoded-skills view + recompute definer execute ok; `UPDATE job` 42501 (column-scoped occurrence UPDATE only); approval-record INSERT 42501; scheduler secret 42501. Full-table SELECT on `source`/`job`/`job_occurrence`/`publication_approval_record` is by design for the extraction seam (`source.config` carries the `config_no_secrets` check). |
| R10 | RLS enabled + policies, definitions compared | partial | 23/31 tables RLS-enabled with role-scoped policies (qual/with_check all `true`; scoping is by grant/column ACL, RLS is the second wall). 7 operational tables have no RLS (`alembic_version`, `change_event`, `fetch_run`, `job_cluster`, `serverless_task_queue`, `serverless_execution_log`, `dedup_reconcile_sweep`) — deny-by-grant verified, worker DML intended. 11 RLS tables have zero policies (storage/limiter/staging/enrichment/`scheduler_nonce`: owner-only until 0046 grants). No FORCE RLS: owner bypass is the documented operator-DDL exception. Worker policy on `publication_approval_record` is `FOR ALL` while grants are SELECT+INSERT only (effective = grant ∩ policy; narrowing listed in §7). |
| R11 | Publication eligibility, revocation, approval fold, W117 | pass (local) | Probe as owner/reader: approve → in `publication_effective_policy`; revoke → out; re-approve → in; ambiguous latest `(decided_at, recorded_at)` group excluded fail-closed; synthetic tenant insert blocked 23514; append-only trigger blocks UPDATE. Suites: publication wiring (F-KS-01…07), recording, W117 promotion gate pass PG16+PG17. |
| R12 | Kill-switch (revoke record) incl. search/detail/cursor surfaces | pass (local); skill-scope partial | Revocation visible on an independent reader connection immediately after commit (no cache); wiring suite covers search/detail/cursor/republication paths + `Cache-Control: no-store` (SEC-33). Skill-scope epoch invalidation (DEP-C-29): `0045` revoke triggers → definer suspect-mark wiring verified present with pinned `search_path`; end-to-end epoch behaviour relied on Track C Gate evidence, not re-measured here — F re-proof at activation prep per QF-11(b). |
| R13 | Scheduler auth + nonce replay + activation gates | pass (local) | HMAC auth suite + gated/fencing/secret DB suites pass both engines; nonce PK duplicate 23505; `record_nonce` single-winner concurrency test passes (see isolation note §5); `scheduler_state` seeded `enabled=false`; dual env+DB activation flags in code. Hosted SEC-08/36: blocked (§6). |
| R14 | Credential boundaries; no secrets in logs (canary) | pass (local) | Canary secret absent from scheduler headers output; reader/worker/Data API reads of `scheduler_secret` 42501; no logger call in `src/jobindex` interpolates secret/password/token/DSN values (grep audit); fixed public error contract (SEC-19); settings carry no credential-bearing defaults (SEC-22) and `validate_hosted_dsn` fails closed (SEC-03, code-level). Hosted log-path verification: not measured. |
| R15 | Cache / multiworker revocation behaviour | pass (local) | Per-request effective-policy load in the search operation (no process-cached policy; failure raises instead of falling back to cached/empty); retry re-resolves approvals on its fresh session; `no-store` on search/detail/coverage and error responses; independent-connection probe confirms cross-connection visibility at commit. |
| R16 | Pooling/timeout constraints (NullPool, pre-ping ON, retries 0) | pass (search defaults); partial (operational pool class) | `SearchSettings` defaults measured: `nullpool`, pre-ping `True`, retries `0`, statement timeout 10 s, deadline budget 13 s; search engine pool is `NullPool`; migrations use NullPool. Operational engine uses `AsyncAdaptedQueuePool` with pre-ping on — recorded against the NullPool wording; pooling adoption remains evidence-gated. SEC-18 final timeout value: hosted rollback not measured (§6). |
| R17 | SECURITY DEFINER surface | pass (post-fix) | All app definer functions pin `search_path=public` (new test `test_definer_functions_pin_search_path`); EXECUTE restricted to intended roles post-fix; pre-fix simulation exposure fixed under SEC-2026-12-11-01. |
| R18 | Views: invoker/barrier/owner semantics | pass | `job_closure_candidates` `security_invoker=true`, worker-only; `publication_effective_policy` `security_barrier=true`, owner `publication_policy_owner`, reader-only, derived keys only; `match_eligible_job` barrier + reader-only; decoded-skills view skill_worker-only. |
| R19 | Escalation surface (memberships, DDL, schema CREATE) | pass | No restricted-role memberships; DDL probes 42501 for reader/worker; schema ACL grants USAGE only (no CREATE) to runtime roles. Observation: database ACL retains PUBLIC CONNECT+TEMP (platform default) — TEMP is per-session; tightening listed in §7. |
| R20 | Hosted requirements (SEC-08 etc.) | blocked / not measured | §6. No hosted contact made. |

## 4. Role/grant matrix (post-fix, simulation DB; vanilla identical for restricted roles)

Explicit ACL entries only; column grants noted separately. Owner
`postgres` holds all (operator/migration role, the single named
exception). PUBLIC: no schema/table/sequence/function privileges
(function EXECUTE residual: SEC-2026-12-11-03).

| Role | Tables/views | Sequences | Functions | RLS policies |
|---|---|---|---|---|
| `anon`, `authenticated`, `service_role` | — | — | — | — |
| `search_reader` | Column SELECT: `platform(key,display_name)`, `source(id,platform_key,tenant_key,display_name,entry_url,tenant_status)`, `job`(23 cols), `job_occurrence`(10 cols); table SELECT: `skill_dictionary_version`, `skill_id_registry`, `skill_weights_epoch`, `match_eligible_job`, `publication_effective_policy` | — | pg_trgm similarity set, `skill_epoch_cursor_state` | SELECT on platform/source/job/job_occurrence + 3 skill tables |
| `search_limiter` | `search_rate_limit_bucket` SELECT/INSERT/UPDATE/DELETE | — | — | ALL on bucket |
| `jobindex_worker` | DML: platform, source, job, job_cluster, job_occurrence, fetch_run, change_event, serverless_task_queue, serverless_execution_log; SELECT+INSERT `publication_approval_record`; SELECT `job_closure_candidates` | USAGE/SELECT on pre-0040 sequences | `dispatch_serverless_tasks` | ALL on platform/source/job/job_occurrence/publication_approval_record |
| `jobindex_readiness` | SELECT `alembic_version` | — | — | — |
| `jobindex_scheduler` | SELECT `scheduler_secret`, `scheduler_state` | — | `jobindex_scheduler_headers`, pgcrypto helpers | SELECT on secret/state |
| `skill_worker` | SELECT job, job_occurrence, source, publication_approval_record, 4 skill tables, decoded-skills view; column UPDATE on 8 occurrence skill columns | — | `skill_recompute_write/fail`, `skill_ids_enc_encode/decode`, `skill_epoch_cursor_state` | SELECT (+ occurrence UPDATE) policies |
| `publication_policy_owner` (NOLOGIN) | SELECT `publication_approval_record`; owns `publication_effective_policy` | — | — | SELECT on approval record |

Role GUCs: `search_reader` `statement_timeout=10s`,
`idle_in_transaction_session_timeout=60s` (effective at LOGIN).
Default ACL post-fix (simulation): single entry
`{postgres=X/postgres}` for functions; no Data API entries on any
object type. Schema ACL: USAGE to the six runtime roles only.

## 5. Test execution record

- Probe: 130 probes × 4 DBs post-fix, 0 mismatches. Pre-fix
  simulation: 17 mismatches (SEC-2026-12-11-01 reproduction).
- DB suites (privilege, publication wiring/recording, scheduler
  secret/gated/fencing, W117, non-superuser, search): PG16 123
  passed, PG17 123 passed (privilege file now 40 tests, +7 INT-06).
  Privilege suite also passes on the PG16 simulation DB (40/40).
- Offline suites (publication policy/recording, scheduler auth,
  shared security, DSN guard, search retry/cursor, URL security):
  150 passed.
- Migration cycle: upgrade 0045 → downgrade `0038_wave1a_coverage`
  → upgrade 0045: pass (PG16).
- Regression validity: the two SEC-2026-12-11-01 tests fail on a
  pre-fix simulation DB and pass post-fix.
- Isolation note: `test_nonce_concurrent_insert_single_winner`
  uses a fixed nonce (`"b"*32`) and fails on re-run against a
  reused DB (`retry`/`retry`); passes on fresh state. Test
  isolation artifact, not a product defect; S1 fresh-DB runs are
  unaffected.
- Lint: `ruff check tests/db/test_privilege_hardening.py` clean;
  `migrations/` error count identical pre/post change (93,
  pre-existing; CI scope is `src tests`).

Superuser-measurement caveat: suite negatives run via `SET ROLE`
from the owner connection (grants/RLS apply to the assumed role);
the probe's direct LOGIN connections are the role-claim evidence.
Definition dumps were read as owner (catalog reads are not
role-claim evidence).

## 6. Hosted-blocked list (not measured; no hosted contact)

- SEC-08 hosted: scheduler secret rotation + GUC removal execution
  (procedure prepared; own approval). Mandatory hosted activation
  blocker.
- SEC-36 hosted: pg_net queued-header exposure on hosted.
- SEC-07 hosted: EXECUTE/privilege inventory on the hosted cluster
  (operator read pack ready). INT-06 simulation defines what the
  inventory must confirm after hosted `0039`–`0045` application.
- SEC-01: pooler→DB plaintext limitation pending U-08 SSL
  Enforcement decision.
- SEC-03 hosted: hosted DSN `ssl=verify-full` + CA bundle state
  (code assertion verified locally only).
- SEC-11 hosted: limiter activation evidence (Gate 2B local
  supported only).
- SEC-18: hosted rollback re-measurement before the final
  persistence timeout value.
- SEC-14: operator patch execution (workflow pins/permissions +
  S1 role step) — operator-owned.
- Hosted migrations `0022`–`0045` application, hosted
  backup/clone rehearsal — not authorized.
- Hosted LOGIN provisioning + DSN rotation for
  worker/readiness/scheduler/search roles — operator step.
- Supabase Data API project settings (exposed schemas, Data API
  enablement) and `service_role` key custody/rotation — not
  inspected.
- Vercel hosted build/environment (SEC-13 hosted part), hosted
  log-path redaction verification — not measured.

## 7. Post-merge re-verification cells (0046 and merged tree)

1. B77 `0046` (Retry-After quarantine): worker/limiter grants +
   RLS policies on new tables; Data API sweep + explicit
   per-function PUBLIC revokes (SEC-2026-12-11-03 pattern);
   re-run INT-06 probe + privilege suite on merged tree,
   PG16+PG17, vanilla + simulation.
2. SEC-2026-12-11-02 grant completion: worker DML on
   `rate_domain`/`rate_reservation`/`rate_waiter`,
   `storage_budget_state`/`storage_admission_reservation`/
   `job_tombstone`/`retention_state`/`retention_batch_log`,
   `ingest_generation`/`ingest_staged_posting`, `job_enrichment`,
   `dedup_reconcile_sweep`; worker SELECT/INSERT/DELETE on
   `scheduler_nonce` + SELECT on `scheduler_state`; matching RLS
   policies; post-0040 sequence USAGE where runtime writes need
   it; determine `skill_approval_record` writer role and grant
   INSERT + sequence accordingly. Re-probe worker runtime paths
   under a worker DSN (not only owner DSN).
3. RLS decision for the 7 non-RLS operational tables (enable +
   worker policy, or record accepted deny-by-grant).
4. Narrow `publication_approval_record` worker policy from
   `FOR ALL` to SELECT/INSERT policies matching its grants.
5. Consider `REVOKE TEMP, CONNECT ON DATABASE ... FROM PUBLIC`
   tightening (observation R19).
6. S1 guard re-measure on the merged tree (privilege file grew by
   7 tests; collection counts change).
7. DEP-C-29 skill-scope kill-switch re-proof on the merged tree
   (epoch suspect-mark end-to-end), per QF-11(b).

## 8. Changes in this commit

- `migrations/versions/0039_f06_mf2_privilege_hardening.py` —
  SEC-2026-12-11-01 (service_role + Data API default privileges),
  SEC-2026-12-11-03 comment correction.
- `migrations/versions/0042_f06_mf1_publication_policy.py` —
  service_role revoke on the policy view.
- `migrations/versions/0043_c_skill_dictionary.py`,
  `0044_c_skill_evidence.py`, `0045_c_epoch_suspect_atomicity.py`
  — closing Data API sweeps.
- `tests/db/test_privilege_hardening.py` — 7 INT-06 tests
  (Data API posture ×2, skill boundaries ×2, scheduler-secret
  denial, memberships, definer search_path).
- `docs/track-f-security/` — this record, README, probe harness.

No push. Hosted application of `0039`–`0045` remains separately
gated; nothing was activated.
