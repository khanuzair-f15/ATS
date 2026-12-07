# Hosted-schema gate pack — fresh 0021 backup, restore drill, hosted 0022–0024

**Status: PACK ONLY — NOT EXECUTED.** Nothing in this pack has been run
against hosted Supabase. Prepared under JI-PROMPT-2026-12-08-04 (Track F,
Workstream B), approved by Uzair 2026-12-08 01:13 IST with mandatory
amendments. Execution of every state-changing stage needs its own named
approval (section 8). Password-bearing steps are operator-run by Uzair on
his machine; the raw database password never enters chat, logs, Git,
evidence files, scripts, or command arguments.

Status words used throughout: pass / fail / partial / estimated /
not measured / blocked. Evidence classes: simulated / parse checked /
operator executed / hosted. A passing verification never authorizes the
next stage.

## 1. Baselines (kept separate; amendment 3)

| Baseline | Value | Status |
|---|---|---|
| Initial preparation baseline | local `final-backend-integration` at `15754f5…` (PERF candidate) | superseded for execution by the pin below |
| PERF-preserved CI baseline (Gate 0 pin) | `e17b5633cc5d720f7e91a4737274c40c62271520` | pass — preservation push `e715be2…` (32/32 blobs) and operator S1 guard patch `e17b5633…` (blob `3351624a…`, guard 247) verified; fresh S1 run 47900828363 (workflow #65) completed successfully at `e17b5633…` (PG16.16 + PG17.12, 247/247 DB tests per leg); Track A final acceptance approved by Uzair 2026-12-08 01:21 IST, establishing `e17b5633…` as the Gate 0 pin. (Supersession note: at WS-A's 2026-12-07T19:51Z measurement the pin was pending Track A's verification record; that verification has since landed.) |
| Final integrated release candidate | not yet established | not measured — readiness must be revalidated against the exact approved final release candidate after sibling-track integration (Tracks B/C/E schemas, Track D connectors). This pack is written against the Gate 0 pin and the 0022–0024 lineage it contains; if the release candidate changes the migration lineage, re-run S0 and the simulation before execution. |
| Deployed revision | Preview `becb9657…` READY, SSO-protected, Ignored Build Step `exit 0` | pass (measured, Phase G) — this pack does not deploy anything |
| Hosted database state | Supabase `jobindex-staging` (ref `yjfpzhoxseptfvashcci`), PostgreSQL 17.12, revision `0021_search_rate_limit_bucket`, 152 jobs, extraction off, zero publication approvals | pass at H0/G5 measurement; re-verify read-only at S0 — hard stop on any mismatch |

## 2. What this pack does

One run-bound sequence, S0–S5, taking the hosted database from revision
0021 to 0024 with a proven rollback:

- **S0 Preflight (read-only):** target identity and 0021 baseline
  re-verified against `verification_contract.json`.
- **S1 Fresh 0021 logical backup:** G2-scope `pg_dump`, SHA-256 recorded,
  stored off-Supabase.
- **S2 Restore drill (disposable PG17):** the S1 backup is restored and
  verified end-to-end, timed. A backup without a passing drill is
  unverified and blocks S3.
- **S3 Hosted migration 0022–0024:** explicit revision selection, never
  `alembic upgrade head`.
- **S4 Post-verification:** contract re-proven at 0024 hosted, including
  the privilege matrix and Data API exposure for the new table.
- **S5 Rollback:** restore route (primary); downgrade limits stated.

Migrations in scope (read from the pinned lineage):

- `0022_publication_approval_record` — creates the append-only
  `publication_approval_record` table (RLS enabled, no policies,
  privileges revoked from PUBLIC/anon/authenticated/search_reader where
  those roles exist; BEFORE UPDATE OR DELETE trigger raises).
- `0023_greenhouse_coverage` — data-only: Greenhouse platform row to
  `verified`.
- `0024_s7_coverage` — data-only: 10 S7 platform rows to `implemented`.

0023/0024 touch `platform.coverage_state/coverage_reason` only; the five
identity MD5s hash identity columns, so **all five MD5s must be unchanged
after S3**. Any MD5 change is data drift, not a migration effect — stop.

## 3. Run binding and evidence discipline

- One run ID `YYYYMMDDHHMMSS-<8 lowercase hex>` binds S0 fingerprints,
  the backup archive hash, the restored target, every verification
  output, and the checkpoint. The verification runner refuses a baseline
  whose run ID does not match the current run (stale-checkpoint stop;
  simulated, case F3).
- Verification is collect-all: every independent check runs and all
  failures are reported together (`verification_contract.json` is the
  single source of expected values and SQL; `simulation/verify_contract.py`
  is the runner — it uses only `psql` + Python stdlib, so the operator
  can run the identical runner hosted with `--baseline hosted`).
- Native commands are judged by exit code **and** captured log together.
  In PowerShell, read `$LASTEXITCODE` immediately after each native
  command; do not let `$ErrorActionPreference` stop the script on
  native stderr alone.
- All PowerShell below is Windows PowerShell 5.1-safe and plain ASCII
  (checked). PowerShell parse status: not measured (no PowerShell in the
  preparation VM); the bash equivalents of every stage were executed in
  simulation. The operator's first action is the read-only toolchain
  smoke check in S0.0; fix the pack from that output before the full run
  if anything differs.
- Evidence returned per stage is listed in section 7. The dump itself
  never leaves operator storage.

## 4. Connection and credential rules (all stages)

- Direct connection only for dump/restore/migration:
  `host=db.yjfpzhoxseptfvashcci.supabase.co port=5432 dbname=postgres
  user=postgres`, `PGSSLMODE=verify-full`,
  `PGSSLROOTCERT=<path>\prod-ca-2021.crt` (bundled CA from repo `certs/`,
  SHA-256 prefix `70072358…`). Verify the project ref in the dashboard
  before connecting; a wrong ref is a hard stop.
- Never the transaction pooler for `pg_dump` or migrations. Pooling
  posture is unchanged by this pack (NullPool application default;
  search_reader via transaction pooler, search_limiter via session
  pooler — see contract privilege assertions).
- Password via `PGPASSFILE` (mode 0600, operator machine) or interactive
  `-W` prompt only. Never inline in a saved script or connection string.
- PostgreSQL **17** client tools required (`pg_dump --version` shows
  17.x) to match hosted PG 17.12. A 16 client against a 17 server is
  unsupported — stop and install 17 client tools.
- TLS scope of this pack: the operator's direct connection is
  verify-full (application/operator-to-database leg). The
  pooler-to-database leg (B3, plaintext until SSL Enforcement) is
  Workstream C's packet; this pack makes no end-to-end encryption claim.

## 5. Stages

### S0 — Preflight (read-only; no approval needed beyond pack execution)

**S0.0 Toolchain smoke check (read-only).** Confirm and record:
`pg_dump --version` (17.x), `psql --version`, `python --version`,
`$PSVersionTable.PSVersion`, CA file present, dashboard facts (plan
tier, latest managed backup timestamp, PITR status — expected: PITR
off, managed list empty; re-confirm, do not assume).

**S0.0a PowerShell 5.1 parse gate (F-R06, -06 WS-F).** Before S0.1,
parse every ```powershell block in this pack in Windows PowerShell
5.1 on the operator machine:
`[void][System.Management.Automation.Language.Parser]::ParseFile(<block.ps1>,[ref]$null,[ref]$errs)` —
all 8 blocks must report zero parse errors; record the transcript
in the run folder. Any parse error is a hard stop (fix the pack,
never improvise mid-run). VM evidence: all 8 blocks parse under
PowerShell 7.4.6 (syntax only, ≠ 5.1 semantics — this S0.0a step
is the authoritative 5.1 check). Parse-pass is not execution
evidence.

**S0.1 Run setup.**

```powershell
$RUN = (Get-Date -Format 'yyyyMMddHHmmss') + '-' + ([guid]::NewGuid().ToString('N').Substring(0,8))
$DIR = "D:\jobindex-backups\$RUN"
New-Item -ItemType Directory -Force $DIR | Out-Null
$env:PGSSLMODE = 'verify-full'
$env:PGSSLROOTCERT = '<path-to>\prod-ca-2021.crt'
$env:PGPASSFILE = '<path-to>\pgpass.conf'   # operator machine only, mode 0600 equivalent
$env:PGHOST = 'db.yjfpzhoxseptfvashcci.supabase.co'
$env:PGPORT = '5432'; $env:PGDATABASE = 'postgres'; $env:PGUSER = 'postgres'
pg_dump --version
if ($LASTEXITCODE -ne 0) { throw 'pg_dump not runnable' }
```

**S0.2 Contract preflight (SELECT-only).** From the pack folder:

```powershell
python simulation\verify_contract.py verify --host $env:PGHOST --port 5432 --user postgres --db postgres --run-id $RUN --stage preflight --baseline hosted --out "$DIR\s0_preflight.json"
$code = $LASTEXITCODE
python simulation\verify_contract.py negatives --host $env:PGHOST --port 5432 --user postgres --db postgres --run-id $RUN --stage preflight --baseline hosted --out "$DIR\s0_negatives.json"
```

Expected (contract `expected_hosted_baseline_0021`): revision exactly
`0021_search_rate_limit_bucket`; counts jobs 152 / open-canonical 151 /
occurrences 152 / sources 3 / platforms 78 / fetch_run 10 /
change_event 153 / job_cluster 0 / queue 7 / execution_log 19; the five
identity MD5s (`job efd8b1d9…`, `occurrence aea2828e…`,
`occurrence_apply_urls 92bedbaa…`, `source 876b52a2…`,
`platform b3a39f2b…` — full values in the contract); sequences
change_event 153/true, queue 7/true, execution_log 19/true; extensions
pg_trgm/unaccent/pgcrypto present; no 0018 machinery; no invalid
indexes; privilege matrix and Data API exposure 0 exactly as the G5
acceptance contract (creation-role scope `{postgres}`; the 36
supabase_admin platform defaults remain a recorded diagnostic, never
hidden); deny-by-default: enabled sources 0.

**Hard stop:** any mismatch = drift. Do not back up a drifted state and
call it the 0021 baseline. Report the collect-all failure list and
re-plan (H0/A0 discipline).

Resume: re-run S0.2 only; S0 is read-only and idempotent.
Evidence to return: `s0_preflight.json`, `s0_negatives.json`, toolchain
smoke output, dashboard facts.

### S1 — Fresh 0021 logical backup (state-changing: reads hosted, writes operator disk)

Approval needed: U-05 wording in section 8.

```powershell
pg_dump -Fc --no-owner --no-privileges --schema=public --extension=pg_trgm --extension=unaccent -f "$DIR\jobindex-0021-$RUN.dump" 2> "$DIR\s1_dump.log"
if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed - see s1_dump.log' }
pg_dump --schema-only --no-owner --no-privileges --schema=public -f "$DIR\jobindex-0021-$RUN-schema.sql" 2> "$DIR\s1_schema_dump.log"
if ($LASTEXITCODE -ne 0) { throw 'schema dump failed' }
Get-FileHash "$DIR\jobindex-0021-$RUN.dump" -Algorithm SHA256 | Tee-Object "$DIR\s1_dump_sha256.txt"
pg_restore -l "$DIR\jobindex-0021-$RUN.dump" > "$DIR\s1_dump_listing.txt"
if ($LASTEXITCODE -ne 0) { throw 'archive listing failed - archive is not a backup' }
psql -c '\du' > "$DIR\s1_roles.txt"
```

Expected: dump completes with exit 0; listing shows the public-schema
objects including `pg_trgm`/`unaccent` extension entries (named
explicitly because a schema-only scope can omit extensions); size small
(hosted DB approx 20 MB measured at G1 — a wildly larger dump means
scope error: stop and inspect the listing). Record dump SHA-256, byte
size, start/end timestamps, `pg_dump` version in the run record
(section 7). Copy the dump to one off-site encrypted location; record
path labels only.

Post-backup fingerprints: re-run S0.2 into `s1_post_fingerprints.json`.
Expected: identical to S0 (zero-writers discipline). Any difference
means a writer touched the database during backup: discard the run as a
baseline, investigate, re-run in a quiet window. (`pg_dump` is
transactionally consistent; a difference indicates concurrent writes
between captures, still a stop for baseline purposes.)

Resume: if S1 completed and S0/S1 fingerprints match, never repeat the
backup to re-run verification; resume at S2 with the same `$RUN`.
Evidence to return: dump SHA-256 + size, listing, roles capture,
pre/post fingerprint JSONs, storage labels. Never the dump itself.

### S2 — Restore drill into disposable PG17 (the acceptance gate for S1)

No hosted contact. Target: operator-local PostgreSQL 17 (local install
or Docker `postgres:17`), disk at least 2x dump size.

```powershell
# Disposable target ONLY. Never restore over the hosted project here.
createdb -h localhost -U postgres "jobindex_restore_$RUN"
psql -h localhost -U postgres -d "jobindex_restore_$RUN" -c 'DROP SCHEMA public CASCADE;'
$hash = (Get-FileHash "$DIR\jobindex-0021-$RUN.dump" -Algorithm SHA256).Hash
# Compare $hash with s1_dump_sha256.txt BEFORE restoring; mismatch = hard stop.
pg_restore -h localhost -U postgres -d "jobindex_restore_$RUN" --no-owner --no-privileges "$DIR\jobindex-0021-$RUN.dump" 2> "$DIR\s2_restore.log"
if ($LASTEXITCODE -ne 0) { throw 'pg_restore failed - see s2_restore.log' }
```

The `DROP SCHEMA public CASCADE` step exists because the dump carries
`CREATE SCHEMA public`; without it `pg_restore` exits 1 on that single
error and exit-code judging must fail the stage (simulated finding).
Dropping the default schema is safe **only** in the fresh disposable
target.

Platform-shape restoration (disposable target only, each recorded in
the run record — these recreate Supabase platform shape, they are not
JobIndex grants):

```powershell
psql -h localhost -U postgres -d "jobindex_restore_$RUN" -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
psql -h localhost -U postgres -d "jobindex_restore_$RUN" -c "GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;"
```

Why: the G2 dump scope carries `pg_trgm`/`unaccent` only, so baseline
extension `pgcrypto` is created explicitly; and a restored schema
lacks the platform schema-USAGE grants, which makes privilege
negatives fail with 42P01 (relation does not exist) instead of the
asserted 42501 (permission denied) — a wrong-SQLSTATE failure is a
failed test, not a pass (both simulated findings).

Then apply the grant set and verify (roles `anon`, `authenticated`,
`service_role`, `search_reader`, `search_limiter` must exist in the
disposable cluster; create them NOLOGIN/LOGIN as in
`simulation/run_simulation.sh` if absent — disposable-only passwords):

```powershell
psql -h localhost -U postgres -d "jobindex_restore_$RUN" -f simulation\grants_and_hardening.sql
python simulation\verify_contract.py verify --host localhost --port 5432 --user postgres --db "jobindex_restore_$RUN" --run-id $RUN --stage restored --baseline hosted --out "$DIR\s2_restored_verify.json"
python simulation\verify_contract.py negatives --host localhost --port 5432 --user postgres --db "jobindex_restore_$RUN" --run-id $RUN --stage restored --baseline hosted --out "$DIR\s2_negatives.json"
```

Acceptance — all must pass (G2-04 shape updated to 0021, contract
`restored` stage): revision exactly 0021; all 10 counts equal; all 5
MD5s equal; sequences exact (`last_value`/`is_called`); FK integrity
clean, counter consistency, `search_tsv_approved` populated, no invalid
indexes; extensions pg_trgm/unaccent/pgcrypto present; privilege matrix
(reader column matrix, 42501 negatives, RLS on all app tables, 4 reader
+ 1 limiter policies, Data API exposure 0); deny-by-default intact.
Record restore + grant + verify wall-clock (replaces RTO estimates at
current scale). ICU collation: if the disposable cluster's ICU version
differs from hosted, record it as a limitation field, never fold it
into a pass.

Any failure = backup **unverified**: keep artifacts, diagnose from the
collect-all list, re-run from S1 (or S0 if drift). S3 must not proceed
on an unverified backup.

Resume: re-run verification only; never repeat a successful restore.
Evidence to return: `s2_restore.log`, both verify JSONs, wall-clock,
ICU note if applicable.

### S3 — Hosted migration 0022–0024 (hosted mutation)

Approval needed: hosted-migration wording in section 8, bound to the
reviewed S2 evidence hash and the Gate 0 pin `e17b5633…` (or the
revalidated final release candidate if it has superseded the pin).

Preconditions, all re-verified immediately before: S0 fingerprints
still match (re-run S0.2); S1 backup of **this** run verified by S2;
extraction disabled; no activation window running; repo checkout at
the pinned SHA, clean tree; `alembic heads` recorded (expected two
heads: retired `0018_task_e_eligibility_flag` and
`0024_s7_coverage` — measured in simulation; this is why the explicit
target below is mandatory).

```powershell
# In the pinned repo checkout. JOBINDEX_DATABASE_URL is set in-session
# from the password manager; it is never written to a file or log.
$env:PYTHONPATH = 'src'
python -m alembic current
python -m alembic upgrade 0024_s7_coverage
if ($LASTEXITCODE -ne 0) { throw 'migration failed - STOP, go to S5 decision' }
python -m alembic current
```

Rules: explicit `0024_s7_coverage` only — never `alembic upgrade head`
(the retired 0018 head makes `head` ambiguous by design). One upgrade
run applies 0022 → 0023 → 0024 in lineage order. The pre-migration
backup from S1 is retained permanently until the successor migration
is verified. Capture the full migration output to
`$DIR\s3_migration.log`; record start/end timestamps. Alembic runs
each migration in a transaction (env `begin_transaction`); a failed
migration rolls its own transaction back — verify with
`alembic current` and the S4 contract before deciding anything.

Expected: `alembic current` reports `0024_s7_coverage` after; no
error output. Then S4 immediately, same run.

Evidence to return: `s3_migration.log`, before/after `alembic current`
output, timestamps.

### S4 — Post-verification at 0024 (read-only hosted + Preview smoke)

```powershell
python simulation\verify_contract.py verify --host $env:PGHOST --port 5432 --user postgres --db postgres --run-id $RUN --stage post0024 --baseline hosted --out "$DIR\s4_post0024_verify.json"
python simulation\verify_contract.py negatives --host $env:PGHOST --port 5432 --user postgres --db postgres --run-id $RUN --stage post0024 --baseline hosted --out "$DIR\s4_negatives.json"
```

Expected (contract `post_0024`): revision `0024_s7_coverage`; counts
and all five MD5s **identical to the 0021 baseline**; sequences
unchanged; `publication_approval_record` exists with RLS enabled, zero
policies, append-only trigger and source-latest index present, **zero
rows**; no privilege on the new table for search_reader,
search_limiter, anon, authenticated, service_role or PUBLIC
(effective-privilege checks + 42501 negatives specifically); coverage
states exactly verified 1 (greenhouse) / implemented 10 (S7 keys) /
outstanding 67; full privilege matrix re-proven (the G5 result is
never inherited across a schema change — migration 0022 adds a table,
so Data API exposure 0 is re-proven, including catalog-level ACLs for
tables, columns, sequences and functions, and the creation-role
default-privileges scope); deny-by-default: enabled sources 0, zero
publication approvals.

App-level smoke (operator, SSO-gated Preview; Workstream D owns the
full activation checks — here only schema-pairing correctness):
`GET /readyz` 200 DB-ok; `GET /v1/jobs` empty-page contract;
`GET /v1/sources` + `/v1/coverage` deny-by-default; `POST /api/extract`
still fail-closed. Record status codes and timestamps; no response
bodies with data (results are empty by design).

Any S4 failure: stop, preserve evidence, go to the S5 decision. Do
not re-run S3 to "fix" a verification failure.
Evidence to return: both verify JSONs, smoke record.

### S5 — Rollback (decision + restore route)

Rollback is its own named approval (section 8), decided on S3/S4
evidence. Routes, in order:

1. **App-only (no schema doubt):** redeploy the prior Vercel SHA.
   Database untouched. Not applicable to a schema failure.
2. **Restore route (primary schema rollback):** restore the verified
   S1 dump of this run. Hosted restore into the existing project is a
   guided operator operation: drop application objects per the
   recovery procedure, `pg_restore` on the direct connection,
   recreate roles/grants from the S1 capture + G5b hardening
   (`simulation/grants_and_hardening.sql` is the disposable-proven
   shape), re-verify with the contract at stage `restored` against
   the hosted baseline, then Preview smoke. Pair the app SHA and the
   backup run ID explicitly; the 0024-lineage backend must never run
   against a 0021 schema state it does not expect, and vice versa.
   Project-loss variant (R4): provision a new Supabase project,
   restore, harden, repoint — logical backups are
   project-independent, which is why the off-platform copy is
   mandatory.
3. **Alembic downgrade (narrow, mostly forbidden):** downgrade
   0024 → 0021 is proven only as a disposable/CI schema operation
   (S1 migration cycle: upgrade → clean downgrade-base → re-upgrade,
   green in run 47900828363; simulated cycle pass in this pack's
   simulation). Limits: downgrading 0022 **drops
   `publication_approval_record` and destroys any approval rows** —
   forbidden once any approval record exists; 0023/0024 downgrades
   restore Phase-0 coverage strings, not pre-migration text. Hosted
   rollback after hosted data exists is the restore route, never
   downgrade. Downgrade to 0007 is not supported (0020 downgrade is
   an intentional no-op where no retirement happened).

## 6. RPO / RTO (estimated, with measured basis)

- **RPO: estimated.** While extraction is disabled, write quiescence
  is measured, so a weekly cadence loses effectively nothing. In
  Phase H batch windows, daily cadence bounds loss to at most 24 h
  of re-derivable extraction writes; irreplaceable state (source
  configuration, publication approvals, closure evidence) is small.
  PITR (approx 2 min RPO) remains deferred unless U-05 adopts it.
- **RTO: estimated.** G2 restore+verify at 152 jobs completed within
  the operator session (measured at toy scale). This pack's
  simulation measured restore+grants at 2,417 ms on disposable PG16
  with a 152-job fixture (simulated — a mechanics proof, not a
  hosted RTO). At 125K scale (350–435 MiB), logical restore is
  estimated at tens of minutes including verification; full R3/R4
  recovery estimated 1–3 h operator time. No hosted restore has
  been timed (not measured); S2's recorded wall-clock becomes the
  first measured 0021-scale number.

## 7. Run record and evidence return

One run record per run, filed from operator-returned sanitized
outputs (the dump never leaves operator storage):

```json
{
  "run_id": "<RUN>", "kind": "hosted_schema_0021_to_0024",
  "pin_sha": "e17b5633cc5d720f7e91a4737274c40c62271520",
  "started_at": "...", "finished_at": "...",
  "s0": {"status": "pass", "evidence": "s0_preflight.json"},
  "s1": {"dump_sha256": "...", "dump_bytes": 0, "pg_dump_version": "17.x",
         "pre_post_fingerprints_identical": true, "storage": "labels only"},
  "s2": {"restore_target": "disposable PG17", "status": "pass",
         "restore_wall_clock_s": 0, "icu_limitation": null},
  "s3": {"from_revision": "0021_search_rate_limit_bucket",
         "to_revision": "0024_s7_coverage", "status": "pass"},
  "s4": {"status": "pass", "smoke": "readyz 200, empty search, extract fail-closed"},
  "s5": {"rollback_executed": false},
  "approvals": {"u05_run": "...", "hosted_migration": "..."},
  "verdict": "pass"
}
```

Resume rule: every stage is resumable from its verified checkpoint;
skip stages already proven for the same run; never repeat a
successful backup or restore to re-run verification. The single
resume entry point is: re-run the current stage's verification
command with the same `$RUN`; if it passes, continue to the next
stage; if it fails, follow that stage's failure row.

## 8. Approvals needed (exact; each is a separate named decision)

1. **Backup run (U-05):** "Adopt backup posture L1 (fresh 0021 backup
   + restore drill now; weekly idle, daily in batch windows;
   retention 7 daily + 4 weekly + pre-migration permanent).
   Authorize run `<RUN>` per HOSTED_SCHEMA_PACK.md S0–S2. Supabase
   Pro timing for pausing risk: [now / at public launch]. PITR:
   [deferred / adopted]."
2. **Hosted migration:** "Authorize hosted migration run `<RUN>`:
   apply 0022–0024 (explicit target `0024_s7_coverage`) to
   jobindex-staging from the verified S1 backup (SHA-256 `<hash>`)
   and passing S2 drill, at pin `<SHA>`, followed by S4
   post-verification. No publication approval, extraction
   activation, or deployment is authorized by this instruction."
3. **Rollback (only if needed):** "Authorize rollback for run
   `<RUN>` via [restore route / R4 new project], restoring backup
   `<RUN>` SHA-256 `<hash>`, with contract re-verification at stage
   restored."

## 9. Failure handling

| Failure | Action |
|---|---|
| S0 drift (any mismatch) | Hard stop. Collect-all list to Uzair; re-plan under H0/A0. Do not proceed. |
| `pg_dump` error / wrong client major | Stop; fix tooling; no partial dump is kept as a backup. |
| Dump hash mismatch before restore | Hard stop; restore not attempted (simulated F2). Re-dump under a new run ID if the archive is suspect. |
| Pre/post fingerprint mismatch | Discard run as baseline; find the writer; re-run quiet. |
| S2 any acceptance failure | Backup unverified; S3 blocked. Diagnose from collect-all output (listing, collation, grant set, extension step). |
| Negative test fails with wrong SQLSTATE (e.g. 42P01) | Failed test, not a pass. Check platform-shape restoration (schema USAGE grants) before re-running. |
| S3 migration error | Stop. Record `alembic current` + log; run S4 contract read-only to establish actual state; S5 decision on evidence. Never re-run upgrade blindly. |
| S4 any failure | Stop; preserve evidence; S5 decision. Do not re-run S3. |
| Secret appears in any log/artifact | Rotate the exposed credential immediately (G7 precedent); scrub the artifact; record the incident. Never paste the value into chat. |
| Stale checkpoint (run ID mismatch) | Stop (simulated F3). Re-bind evidence to the current run or start a new run. |

## 10. Simulation evidence for this pack

Disposable end-to-end simulation (`simulation/`, run
`20261207200402-ce5dffa7`, PG16.15, port 55434): **pass** — 15/15
stages, 422 contract checks pass / 0 fail, plus deliberate-failure
cases F1 (wrong revision stops preflight; 17 expected check
failures), F2 (corrupted archive stopped by hash), F3 (stale
checkpoint stopped by run binding). Restore+grants wall-clock
2,417 ms at fixture scale (simulated). Platform MD5 in simulation
equals the hosted baseline `b3a39f2b…` (identical 78-key set from
migration 0002). Simulation findings folded into this pack: drop
default public schema in the disposable restore target; explicit
`pgcrypto` creation; platform schema-USAGE restoration for correct
42501 negatives; JSON-safe collect-all runner. Evidence class:
simulated throughout — never hosted acceptance. PG17 restore and
all hosted stages remain not measured until the operator run.

Skipped (ponytail): no new backup tooling — the G2 `-Fc` scope,
fingerprint discipline and G2-04 restore shape are reused with 0021
expectations; no GitHub-Actions backup automation (widens the
credential surface); no Supabase CLI migration path (Alembic lineage
is the schema source of truth). Not checked: live managed-backup
list and plan tier (S0.0 operator dashboard facts); PowerShell parse
(no PowerShell in the preparation VM — bash equivalents simulated,
PS snippets ASCII-checked); PG17 disposable restore (simulation ran
PG16; the pack's S2 requires PG17 and remains not measured until
the operator drill). Risk: the pack's hosted correctness rests on
S0 matching the G5 baseline exactly — if hosted state has drifted
since G5, S0 stops the run, which is the intended behavior, but the
drift would then need its own investigation before any schema step.
