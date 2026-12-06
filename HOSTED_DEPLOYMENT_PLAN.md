# Hosted Deployment Plan (Phase F — prepared; Phase G execution in progress)

Status: **Phase G authorized 2026-12-04; G4 migration, G5b hardening,
G6 Preview deployment, G7 verification (PASS reconciled) and G8 closeout complete 2026-12-07. Phase G complete; production promotion remains unauthorized.** The hosted
database is at `0021_search_rate_limit_bucket`, final G5 passed 50/50 under
acceptance contract G5-AC-2026-12-06-v2, and extraction remains disabled.
G6 applied the approved B1/B2 configuration, configured Preview-only
environment variables, and explicitly created one Preview deployment
(`dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP`, READY) from the verified deployment
candidate. G7 (Route B) verified the deployment: 22 PASS / 1 FAIL /
4 BLOCKED, the FAIL being a checker-environment key-spread artifact with
limiter enforcement independently proven (checkpoint §20). Production
promotion remains unauthorized. The deployment SHA
`becb9657e0053d026062664c0a4db20c21cf195c` is recorded separately from
migration SHA `6ea14e126043fc59386db4d03edc0ddee169f1bb`.

Phase G amendment (2026-12-04): the hosted migration target is
`0021_search_rate_limit_bucket` (0007 → … → 0020 → 0021). Migration
0021 adds the shared Postgres rate-limiter bucket table required for
hosted search to leave its fail-closed 503 state; it is included in
the same single Alembic transaction, and 0018 still never executes.
Post-migration security hardening (G5b) revokes Data API role grants
and enables RLS with narrow `search_reader` SELECT policies.

## Current hosted state (user inspection, 2026-12-04)

- PostgreSQL 17.12, database `postgres`, schema `public`
- Applied revision: `0007_strategy_coordination`
- 152 jobs (151 open canonical), 152 occurrences, 3 registered sources
  (`greenhouse-__phase5a_cloud_validation__`, `greenhouse-boulevard`,
  `greenhouse-figma`), all extraction-disabled; publication approval not assumed
- Database size ≈ 19.51 MiB
- No 0018 functions/index/marker, no 0019 index observed

## Target state

- Revision `0020_retire_0018` via `0007 → 0008…0017 → 0019 → 0020`
  (0018 never applied), backend from branch `final-backend-integration`
- Production defaults retained: NullPool, pre-ping ON, read retries 0
- Candidate-first exact relevance retained as implemented

## 1. Protected backup procedure

1. In the Supabase dashboard, confirm the project's backup/PITR status and
   record the latest restore point.
2. Take an explicit logical backup before migrating:
   `pg_dump` (custom format) of the hosted database to protected storage,
   plus a schema-only dump for diffing.
3. Verify the backup is restorable: restore into a disposable PostgreSQL 17
   database and run the state capture (revision set, counts, identity
   checksums). The Phase C rehearsal already proved this procedure locally.
4. Record backup location, timestamp and checksum in the deployment log.
   No migration proceeds without a verified restore point.

## 2. Migration runbook (0007 → 0020)

Preconditions: verified backup (§1); maintenance window chosen; extraction
remains disabled; application traffic quiesced or pointed at the pre-migration
deployment (the 0020-lineage backend must not run against the 0007 schema).

1. Re-run the read-only hosted state queries
   (`q27_hosted_migration_state_queries.sql` pack) and confirm the observed
   state still matches §"Current hosted state" (revision exactly
   `{0007_strategy_coordination}`, no 0018 machinery, no 0019 index).
   Any deviation stops the runbook for review.
2. Connect with the migration (owner) role over the **direct** connection
   (not the transaction pooler) and run:
   `alembic upgrade 0021_search_rate_limit_bucket`
   Never `alembic upgrade head` (0018 remains a dangling head by design).
3. Verify: applied revision set is exactly
   `{0021_search_rate_limit_bucket}`; row counts
   and identity checksums for jobs/occurrences/sources unchanged;
   `job_remote_type_sort` present and valid; no 0018 objects; no invalid
   indexes; `live_occurrence_count` consistent; `search_tsv_approved`
   populated.
4. Create/verify the restricted `search_reader` role and column-level grants
   (the rehearsal grant set), and confirm the reader cannot write and cannot
   read restricted columns.
5. Smoke-test search as `search_reader` (newest, relevance, detail, sources,
   coverage) against the migrated schema before opening traffic.

Expected duration at current data volume (152 jobs): seconds to a few minutes;
index builds are the long pole and remain small at this scale. The migration
runs in a single transaction per Alembic's PostgreSQL transactional DDL: a
failure rolls back to 0007 unchanged.

## 3. Application/database compatibility sequence

1. Keep the current production deployment (0007-compatible code) serving until
   the migration completes. Do not deploy the integration-branch backend
   against the 0007 schema.
2. After §2 verification passes, deploy the integration-branch backend to a
   Vercel **Preview** environment pointed at the migrated database with
   preview-only credentials; run the §4 checks.
3. Promote to production only after Preview verification passes and approval
   is given. Preview environment variables for branch
   `final-backend-integration` are `JOBINDEX_DATABASE_URL`,
   `JOBINDEX_SEARCH_DATABASE_URL` (search_reader via Supavisor transaction
   mode, port 6543, `prepared_statement_cache_size=0`),
   `JOBINDEX_SEARCH_LIMITER_DATABASE_URL` (search_limiter via session mode,
   port 5432), `JOBINDEX_SEARCH_CURSOR_SECRET`, `PGSSLROOTCERT`, and
   `JOBINDEX_REAL_EXTRACTION=0`. Database URLs use `ssl=verify-full`.
   `JOBINDEX_CRON_SECRET` stays unset in Preview so extraction and
   monitoring endpoints fail closed.
4. Extraction stays disabled until Phase H activation batches are approved.

## 4. Vercel Preview verification plan

G6 status: **COMPLETE.** B2 is applied in `vercel.json` as
`functions.app.py.maxDuration = 30` (covers the 13 s search deadline budget
plus cold start). B1 uses the Supabase CA certificate at
`certs/prod-ca-2021.crt` (SHA-256 `70072358…`, verified against the
official distribution), bundled via `includeFiles` and consumed via
`PGSSLROOTCERT=/var/task/certs/prod-ca-2021.crt` with `?ssl=verify-full`
URLs, preserving full certificate and hostname verification. The deployment
SHA is recorded separately from migration SHA
`6ea14e126043fc59386db4d03edc0ddee169f1bb`. Preview deployment creation was
explicit (preview deployments are disabled on the project; a push alone
creates none). Deployment SHA:
`becb9657e0053d026062664c0a4db20c21cf195c`; deployment
`dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP` READY (Preview, syd1). Evidence:
`integration/evidence/g6_deployment.json`.

G7 status: **PASS (reconciled).** Original run 22 PASS / 1 FAIL / 4 BLOCKED preserved; the FAIL
(`rate_limit_burst`) is a checker-environment key-spread artifact: the VM
egress proxy rotates source IPs, spreading 161 counted requests over 151
limiter keys (max key count 2); a single-connection probe proved exact
enforcement (60 allowed, 429 at request 61 with `Retry-After`). Connection
counts closed by companion evidence (peak 23/60 backends; limiter
session-pooler peak 2/15, drained after — B4 measured adequate at G7 load).
Three publication BLOCKEDs preserved for Phase H. B3 (pooler-to-database
TLS plaintext) unchanged. Temporary bypass token revoked and verified
rejected (HTTP 302). Full record: checkpoint §20.

- Health and readiness endpoints return OK.
- Search: newest, relevance, company, platform, combined filters, pagination
  cursor round-trip, job detail with original apply links, source directory,
  coverage — all against migrated data with publication policy denying
  unapproved sources (the three hosted sources are not assumed approved;
  expect empty public results until sources are approved in Phase H).
- Failure behavior: search returns 503 (not 500) with the search database
  unreachable; no internal detail leaks.
- Logs show no migration or pool errors; cold-start latency recorded.

## 5. Restricted roles and connection configuration

- `search_reader`: SELECT on approved columns only; statement timeout 10 s;
  idle-in-transaction timeout 60 s; no write grants; marker/operational
  tables unreadable.
- `search_limiter`: SELECT/INSERT/UPDATE/DELETE on
  `search_rate_limit_bucket` only; used solely by the shared rate
  limiter. RLS is enabled on all application tables with narrow
  `search_reader` SELECT policies; Data API roles (anon/authenticated)
  hold no grants (G5b hardening).
- Application search path: Supavisor **transaction mode** (port 6543) with
  NullPool (production default). asyncpg `statement_cache_size=0` is already
  set; SQLAlchemy `prepared_statement_cache_size` must also be 0 for
  transaction-mode pooling — verify in Preview before production (measured
  cost ~+150 ms p50 at 20 ms RTT in cloud experiments).
- Migration/admin path: direct connection (port 5432), owner role, used only
  during the runbook.
- Connection budget: per-instance pools must be sized against the tier's
  `max_connections` (60 on Nano/Micro). NullPool delegates limiting to
  Supavisor; any future QueuePool adoption resizes per instance count first.

## 6. Supavisor compatibility checks (to run in Preview, Phase G)

- Transaction-mode: sequential + concurrent search requests succeed;
  REPEATABLE READ read-only transactions behave (snapshot isolation holds,
  writes rejected); prepared-statement caches disabled on both layers.
- Session mode fallback documented if any session-level feature is required.
- Backend kill/restart recovery: in-flight request fails cleanly (503),
  next request succeeds; no pool exhaustion.

## 7. Rollback and recovery

- Migration failure before commit: transactional DDL rolls back; database
  remains at 0007; investigate before retrying.
- Post-migration defect: restore the §1 backup (PITR to pre-migration point
  or logical restore) and redeploy the 0007-compatible backend. The 0020
  downgrade is intentionally a no-op on databases where no retirement
  happened; schema rollback to 0007 is **not** supported by downgrade —
  backup restore is the recovery path.
- Application-only rollback: redeploy the previous Vercel production
  deployment; it must not run against the 0020 schema, so pair any app
  rollback with the database restore decision explicitly.

## 8. Extraction activation sequence (Phase H, separate approval)

1. Approve sources for publication explicitly (policy allowlist + URL
   policies); the three hosted sources start unapproved.
2. Activate verified sources in controlled batches across the 78-platform
   registry (58 ATS + 20 job boards); initial full extraction per source
   before relying on incremental refresh.
3. Monitor per-source: discovered jobs, dedup/cluster behavior, closures,
   original-link validity, attribution, error rates, refresh cadence within
   upstream rate limits.
4. Storage watch: 400 MiB budget; maintained configuration measured
   322–346 MiB at 125K jobs (cloud VM, synthetic rows). If growth approaches
   the budget, present measured options (maintenance adoption, tier change)
   for approval — never silently drop coverage.

## 9. Monitoring and operational readiness

- Health/readiness endpoints monitored; alert on 5xx rate and search 503s.
- Database: size vs 400 MiB budget, connection counts, slow-query log review
  (pg_stat_statements where available), autovacuum health.
- Extraction: per-source last-success, failure streaks, queue depth.
- Weekly: backup restore spot-check; grant audit for `search_reader`.

## 10. Separate adoption decisions (not in this plan's approval)

QueuePool/config C, pre-ping OFF + retry 1, pool sizing, prepared-statement
settings, storage index removal/replacement, fillfactor changes, maintenance
scheduling, larger tiers, materialized ranking or publication-eligibility
architecture. Each requires its own measured evidence and approval.

## Approval gate

Phase G begins only on explicit approval of this plan. Approval covers:
backup (§1), migration (§2), Preview deployment and verification (§3–§4),
and production promotion after Preview passes. It does not cover extraction
activation (Phase H), frontend work (Phase I), or any §10 adoption.
