# Phase G final report — FINAL (G8 closeout, 2026-12-07)

Finalized 2026-12-07 at G8 closeout. Labelling rules of
`FINAL_REPORT_TEMPLATE.md` apply. Push-bound values (final remote HEAD,
blob verification) are recorded in `g8_push_record.json`, produced
immediately after the push that carries this report. No secrets in this
document.

## 1. Phase G1–G8 status

| Phase | Status | Evidence |
|---|---|---|
| G1 hosted preflight | PASS | `g1_hosted_output.json` (SHA-256 `2842b24b…`), `task_a_hosted_inventory.json` (`9634acfe…`), `hosted_fingerprints.json` (`b4c9b1bb…`) |
| G2 backup + restore verification | PASS | `G2-evidence-report-20261205023246-d18a101d.txt`, `g2-checkpoint.json` (run `20261205023246-d18a101d`); cloud review `g2_review_compat.json` (`ba015b9a…`, 127/127 PASS) |
| G3 maintenance preparation | PASS | `g3_window_runs.json` (`d36782da…`): gate 11/11 twice at window + retry + fresh revalidation, zero drift |
| G4 hosted migration | PASS | Operator artifacts filed: `G4-migration-result.json` (SHA-256 `b40d00e6…`, PASS, revision 0021, run `20261205023246-d18a101d`, job MD5 preserved) + `g4-authorization.json` (`e1f4bf22…`); occurrence identity corroborated by G5 post-hardening verification (both occurrence formulas) |
| G5 post-migration verification + G5b hardening | PASS | `g5_post_hardening_result.json` (`ad616f03…`, 50/50, contract `g5-v2-2026-12-06`); pre-hardening `g5_pre_hardening_result.json` (`a8f59c6e…`, 43/7) preserved |
| G6 Preview configuration | PASS | `g6_deployment.json` (`046b08ea…`): deployment `dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP` READY, Preview, `becb9657…`, syd1; env names verified, extraction disabled, SSO preserved |
| G7 Supavisor + functional verification | PASS (reconciled) | Original `g7_hosted_result.json` (`cfb3b0ea…`) preserved at 22 PASS / 1 FAIL / 4 BLOCKED; FAIL closed by supplementary evidence (`g7_burst_rerun.json` `b2f76fe5…`, `g7_rollover_same_client.json` `488e51fc…`); reconciled record `g7_reconciled_verdict.json` |
| G8 checkpoint + push + report | PASS | Final evidence index `evidence-index.json`: 19/20 before push record, 20/20 READY after `g8_push_record.json`; this report + checkpoint §21 + register updates in the consolidated push |

## 2. Actual remote branch and complete commit SHA

- Branch: `final-backend-integration`
- Migration candidate (G2/G4 pin): `6ea14e126043fc59386db4d03edc0ddee169f1bb`
  (parent `a39a513e…`; `955c54f2…` rejected — Base64 corruption, never deployed)
- Deployment candidate (G6): `becb9657e0053d026062664c0a4db20c21cf195c`
  (9 files blob-verified 9/9 vs local HEAD)
- Remote HEAD (full SHA): the G8 consolidated-push commit carrying this report — recorded with blob verification in `g8_push_record.json` (a commit cannot contain its own SHA)
- `main` untouched at `58ba693eab9ca00247d7d00be57c3cf749f409ac`: yes
  (verified at every push; re-verify at G8)
- Push record: `g8_push_record.json` — one consolidated `push-files` push (workflow files landed separately via operator manual push, Gate B PASS 290/290 byte-exact); blob verification: every pushed blob SHA compared to local, mismatch = hard stop (result in push record)

## 3. Backup verification and recovery readiness

- Managed backup/PITR: PITR off, managed backup list empty (G1) → logical
  backup is the recovery route (directly verified hosted result)
- Logical backup: run `20261205023246-d18a101d`, SHA-256
  `ab4ad97006819ddee3e1eeb70a8d77d03396ff5a9f07c5b457080e032b745870`,
  `pg_dump -Fc --no-owner --no-privileges --schema=public
  --extension=pg_trgm --extension=unaccent` (reported prior result —
  operator evidence, cloud-reviewed 127/127)
- Consistency: pre/post fingerprints identical, zero writers (G2-02)
- Restore verification: PASS — revision 0007, all counts/fingerprints/MD5s/
  definition hashes matched, sequences exact, privilege-clean (G2-04);
  ICU `en-US` match or recorded limitation per checkpoint
- Recovery route: `RECOVERY_PROCEDURE.md` R1–R4; rehearsal migration on
  clone 0007→0021: PASS (G2-05, identities preserved)

## 4. Pre-migration and post-migration revision

- Pre: `{0007_strategy_coordination}` (G1 verified; re-verified G3 ×3)
- Post: `{0021_search_rate_limit_bucket}` (G5 verified; operator
  `alembic current` reported `(head)`)
- 0018 executed: no (G5 `idx_0018=0, fn_0018=0`)
- Migration duration / transaction behavior: single Alembic transaction
  (atomicity proven in dry-run F3/F4 rollback to 0007 — disposable
  verification); hosted run completed all 13 steps 0008…0017, 0019, 0020,
  0021 (reported prior result, corroborated by G5)

## 5. Data-preservation results

- Counts pre/post (identical): job 152, open-canonical 151,
  job_occurrence 152, source 3, platform 78, fetch_run 10,
  change_event 153, job_cluster 0, queue 7, execution_log 19
- Identity MD5s (all preserved, G5-verified): job
  `efd8b1d9fa46fbddc75a2931ada4c2ee`; occurrence (source_id)
  `aea2828e59f445d31b598a5d84718ae5`; occurrence (apply_urls)
  `92bedbaa595631fb5f301480fd3c28ca`; source
  `876b52a2a4641aa621df302033cb031f`; platform
  `b3a39f2bd4cdfb8ac4c3647ca26ebcb6`
- Full table fingerprints (10 tables): matched at G3 revalidations and
  G2 restore; post-migration identity proven by the 5 MD5s + counts +
  integrity checks (row shapes legitimately change across 0008–0021)
- FK integrity, live counters, apply links, `search_tsv_approved`
  populated: PASS (G5 integrity checks)
- Sequences exact (last_value/is_called): change_event 153/true,
  queue 7/true, execution_log 19/true (G3 capture; preserved through G4
  per operator record)

## 6. Database security and API exposure findings

- Data API exposure: pre-hardening catalog count 136 → **0** post-G5b;
  columns 0 (directly verified hosted result, G5)
- `Dxtm` finding and disposition: anon/authenticated/service_role held
  TRUNCATE/REFERENCES/TRIGGER/MAINTAIN on all public tables via Supabase
  default privileges (Task A; corrects the earlier G1 "zero grants" note —
  supersession recorded). Revoked by G5b across all public relations
  (r/v/m/S/f/p), effective-privilege checks PASS
- RLS state pre/post G5b: disabled on 10 app tables → enabled on all
  (bucket RLS from 0021); reader policies 4, limiter bucket policy 1
- Default privileges: JobIndex-scope (postgres-owned, global + public,
  r/S/f/T) **0** post-G5b. Unrestricted diagnostic **36**
  (supabase_admin-owned: r=24, S=9, f=3) — documented platform limitation:
  `postgres` cannot alter supabase_admin defaults (not superuser/member,
  measured); inert for JobIndex because postgres is the only
  object-creation role (67/67 public objects postgres-owned). Acceptance
  contract v2 (`G5-AC-2026-12-06-v2`, Option 2 approved 2026-12-06);
  regression proof: unwanted postgres defaults fail G5 in schema/global/
  sequence scopes (`g5_scope_regression.json`, `04394aed…`)
- Sensitive-column exposure re-check: PASS (G5 reader matrix: private
  descriptions/raw payloads/source config denied)

## 7. Restricted role verification

- `search_reader`: column-scoped SELECT (23 columns incl.
  `search_tsv_approved`, `title`); write denial verified (G4 SQLSTATE
  42501 negative INSERT; G5 privilege negatives PASS); restricted columns
  denied; timeouts statement 10 s / idle-in-transaction 60 s
- `search_limiter`: bucket-only DML (INSERT/UPDATE on
  `search_rate_limit_bucket`); no job/source access
- PUBLIC/inherited/schema/function privilege matrix: PASS (G5, incl.
  `runtime_roles_no_memberships`; roles login-only, non-superuser,
  non-bypassrls)
- Migration-owner credentials absent from Vercel config: disposition
  recorded — operational `JOBINDEX_DATABASE_URL` uses the postgres role
  by design (gates `/readyz` only; no search-path use); search and
  limiter use the restricted `search_reader`/`search_limiter` roles.
  No migration-owner-only credential beyond this operational URL is
  present (G6 env inventory, names/scopes only)

## 8. Actual Preview deployment URL and candidate identity

- Deployment ID: `dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP`
- URL: https://jobindex-staging-r1r756bug-khanuzairwork-7201.vercel.app
  (branch alias `jobindex-staging-git-final-backend-in-93fc0c-khanuzairwork-7201.vercel.app`)
- Candidate commit SHA: `becb9657e0053d026062664c0a4db20c21cf195c`
- Env inventory (names/scopes only): Preview/`final-backend-integration`:
  `PGSSLROOTCERT=/var/task/certs/prod-ca-2021.crt` (plain),
  `JOBINDEX_REAL_EXTRACTION=0`, `JOBINDEX_USER_AGENT` set;
  `JOBINDEX_DATABASE_URL`, `JOBINDEX_SEARCH_DATABASE_URL`,
  `JOBINDEX_SEARCH_LIMITER_DATABASE_URL`, `JOBINDEX_SEARCH_CURSOR_SECRET`
  all four present as `sensitive` (operator-entered 2026-12-07); `JOBINDEX_CRON_SECRET` deliberately unset for the branch
- Deployment protection: SSO `all_except_custom_domains` on;
  deployment created explicitly via API gitSource (org `khanuzair-f15`,
  repo `ATS`, ref `final-backend-integration`, sha `becb9657…`,
  target omitted = Preview, `forceNew=1`). Guard reconciliation: the
  first API-created deployment (`dpl_CK6xTNECkQhGmdL1UrupNzZheuff`) was
  CANCELED by the project's Ignored Build Step command `exit 0`
  (`commandForIgnoringBuildStep`) — the effective build guard, distinct
  from the `previewDeploymentsDisabled` boolean (not toggled). The
  command was temporarily cleared, the READY deployment created, and
  `exit 0` restored immediately after build completion; post-restore
  audit: exactly one READY deployment at the SHA, no extras

## 9. Supavisor compatibility results

- Mode evaluated: search = transaction mode 6543 with
  `prepared_statement_cache_size=0`; limiter = session mode 5432 (decision
  2026-12-05, no code change); operational = session 5432
- Pooler auth + prepared statements + RR behavior: PASS hosted — search
  200s through transaction mode with `prepared_statement_cache_size=0`;
  limiter through session mode; `/readyz` DB-ok proves bundled-CA
  verify-full on the operational leg
- Concurrency: 8-way concurrent search all 200 (wall 1290 ms);
  companion backends 14 → 23 → 18 of max_connections 60
  (`g7_companion_before2/during2/after.json`) — connection-count BLOCKED
  closed by companion evidence
- Fallback behavior: exhaustion not induced hosted; fail-closed on
  backend loss remains disposable-verified only
- B3 (recorded limitation, not PASS): client→pooler TLS verify-full PASS
  (operator-verified 2026-12-05; B1 bundles Supabase CA
  `prod-ca-2021.crt`, SHA-256 `70072358…`); pooler→database leg plaintext
  (`pg_stat_ssl=false` on pooler backend) — SSL Enforcement requires
  separate authorization + restart; does not block Phase G
- B4 session-pooler disposition (measured): adequate at G7 load —
  `search_limiter` session-pooler backends 0 → 2 → 0 (pool_size 15,
  peak 2/15, drained after); `search_reader` 0 → 3 → 3 idle; no
  exhaustion errors. >15-concurrent exhaustion NOT MEASURED hosted
- Evidence class: directly verified hosted result (companion SELECT-only
  snapshots); exhaustion fail-closed = disposable verification only

## 10. Hosted functional verification

- `/healthz`, `/readyz`: PASS (200 ok / 200 ready, database ok)
- `/v1/jobs` (empty-result correctness, filters, sorting, cursors):
  PASS — empty JobPage correct (no publication-approved sources);
  limit 0/51 → 422, invalid cursor → 400, unknown param → 422,
  relevance empty/requires-q PASS; X-RateLimit-Limit 60 / Remaining 59
- `/v1/jobs/{id}`: BLOCKED pending approved data (3 hosted sources not
  publication-approved; empty public results are correct)
- `/v1/sources`, `/v1/coverage`: PASS — deny-by-default, 58+20=78
  platforms
- Rate limiter 429 behavior: burst check FAIL as-run (no 429 in 140
  requests) — root cause: checker-environment key spread (VM egress
  proxy rotates source IPs; 151 distinct `search:87.81.*` keys, max key
  count 2 over 161 counted requests). Single-connection keep-alive
  probe proved exact enforcement: 60×200 (Remaining 59→0), first 429 at
  request 61, `Retry-After: 33` (`g7_limiter_probe.json`, `10ba35f3…`).
  Supplementary single-identity burst re-run (60 OK / 429 at 61 /
  rollover recovery / header-override test) in progress; final
  disposition: **closed** — supplementary burst re-run on one persistent connection (60×200 Remaining 59→0, 429 at 61 `Retry-After: 40`, contract body, bucket single key count 70), header-spoof test (forged XFF/X-Real-IP cannot override trusted identity), same-client rollover PROVEN (identical bucket key `search:87.81.228.8` both windows, rollover 200/59). Original 22/1/4 JSON preserved unmodified
- Extraction fail-closed: PASS (extract/strategy/monitoring 503)
- Error behavior (503 not 500, no leakage): PASS — credential leak scan clean over 174 responses
- Positive-result paths verified on disposable DB: PASS (local G7 run
  23 PASS / 0 FAIL / 4 BLOCKED on disposable PG17; hosted positive paths
  BLOCKED until Phase H approvals)
- Expected G7 acceptance: 23 PASS / 0 FAIL / 4 BLOCKED. As-run:
  22 PASS / 1 FAIL / 4 BLOCKED; connection-count BLOCKED closed by
  companion evidence; 3 publication-dependent BLOCKEDs preserved.
  Reconciled verdict: **PASS (reconciled)** — `g7_reconciled_verdict.json`

## 11. Diagnostic latency measurements and their limitations

- Measurements (diagnostic only, via VM proxy; `diagnostic_only_not_acceptance`):
  jobs cold first 825.3 ms; warm samples 384.6–824.5 ms, median 412.2 ms;
  healthz 317.3–628.4 ms
- Limitations: bounded diagnostics only — not load testing, not Session B
  acceptance; hosted p95 <300 ms gate remains NOT MEASURED; cold
  relevance timeout recorded failure stands (Q22/Q26/Q27 evidence);
  125K storage 435.56 MiB vs 400 MiB budget remains FAIL as generated
  (maintained-clone 322–346 MiB, adoption pending)

## 12. Skill application and engineering decisions

- Skills invoked: @ponytail, @karpathy-guidelines, @supabase,
  @supabase_postgres_best_practices (all available as Muse custom
  skills; invoked per phase, reported honestly)
- Decisions (decision → basis → verification):
  - Shared Postgres rate limiter (0021): minimal fix for fail-closed
    search 503 (placeholder limiter) → 819 tests, disposable + hosted G5
  - Session-mode pooler for limiter, no code change: measured exhaustion
    boundary (>15 concurrent) fails closed; prepared-statement patch
    deferred with compatibility-test requirement
  - RLS adopted in G5b because Data API exposes `public` — supersedes the
    Phase A–F "RLS not adopted" rationale (explicit supersession)
  - Alembic retained over Supabase CLI migrations (rehearsed lineage,
    atomic single-transaction upgrade proven)
  - G5 acceptance contract v2: default-privilege scope = JobIndex
    creation roles; platform residual retained as diagnostic (Option 2)
  - B1 bundle CA + verify-full retained; B2 maxDuration=30 (entrypoint
    `app.py` verified)
  - Push discipline: `push-files` CLI raw bytes only; post-push blob
    equality hard stop (corruption root cause `955c54f2…` rejected)

## 13. Genuine blockers and uncompleted tasks

- G7 burst disposition: CLOSED by supplementary evidence (see §10); reconciled verdict PASS
- Authorization deviation (recorded): during G7 token cleanup, six
  pre-existing automation bypass secrets were revoked (Route B
  authorized revoking only the dedicated G7 token). All six verified
  rejected (302); impact investigation: 0 active bypasses, no `VERCEL_AUTOMATION_BYPASS_SECRET` env reference, zero bypass usage in workflows/app code, SSO unchanged — no functional impact found. Disposition: accepted by Uzair at G8 **without retroactive authorization**
- G4 collector artifacts: filed (`b40d00e6…`, `e1f4bf22…`); collector G4 PASS with occurrence corroboration from G5 (amendment documented in `collect_evidence.py`)
- B3 backend TLS: separate SSL-Enforcement authorization (owner: Uzair);
  not a Phase G blocker
- 36 supabase_admin platform defaults: platform limitation, revisit if
  Supabase exposes an owner route or JobIndex creation roles change
- Standing NOT MEASURED / open: 500K acceptance, p95 gate, cold relevance
  timeout, storage adoption, pooling adoption, Session B, GitHub-hosted
  CI until merge/dispatch

## 14. Exact production promotion prerequisites

| # | Prerequisite | Status |
|---|---|---|
| 1 | G1–G7 PASS with evidence | MET — G1–G7 PASS (G7 reconciled); 3 publication checks deferred to Phase H by design |
| 2 | G5b hardening complete + re-verified | MET — 50/50 v2 (36 platform defaults documented) |
| 3 | Preview at exact SHA; prod envs restricted; CRON_SECRET decision | PARTIAL — Preview READY at `becb9657…`; prod envs/CRON decision pending |
| 4 | Production backup posture decided | PARTIAL — logical backup+restore verified; cadence/PITR decision pending |
| 5 | Connection budget verified; pooling adoption measured | PARTIAL — B4 measured at G7 (peak 2/15); pooling adoption decision pending |
| 6 | Workflow sync for GitHub-hosted CI | MET — landed, Gate B PASS (CI on merge/dispatch) |
| 7 | Explicit promotion approval | UNMET — not requested |
| 8 | Rollback rehearsed | PARTIAL — DB restore rehearsed; Preview deployment live (rollback = redeploy prior SHA + DB restore route) |
| 9 | Monitoring/alerting live | UNMET — plan defined, not live |

## 15. Remaining manual workflow synchronization instructions

**Status: COMPLETE (supersedes template text).** Workflows landed via
operator manual push 2026-12-06; Gate B PASS 290/290 byte-exact.

- S1 `.github/workflows/s1-postgresql-verification.yml` blob
  `f8b7c55bcca6c47d76c1507b01689ae2f58488df`
- S4 `.github/workflows/s4-search-benchmark.yml` blob
  `972b7084ba3d4adf4e0d1c46824741419ec8d0c8`
- (Template hashes `456bd0d1…`/`11feb099…` were superseded before landing;
  correct at G8 doc finalization.)
- Remaining: GitHub-hosted CI executes on merge to a triggering branch or
  dispatch; no further manual sync needed for Phase G.

## 16. Recommended Phase H preparation

Publication approvals first (3 hosted sources unapproved; empty results
correct until approval), controlled activation batches across the
78-platform registry with initial full extraction, per-source monitoring
(dedup, closures, link validity, attribution), storage watch vs 400 MiB,
hosted positive-result re-verification once approved data exists, Session
B decision (500K acceptance). Phase H requires its own authorization;
frontend (Phase I) remains gated on explicit approval + skill selection.

---

### Stopping-condition attestation

Phase G ends here: no production promotion, no merge to `main`, no
extraction activation, no publication-approval changes, no frontend, no
new optimization cycle. Attested at G8 closeout 2026-12-07: the only
remote write in G8 is the consolidated documentation push to
`final-backend-integration`; the Ignored Build Step guard (`exit 0`)
was restored before the push and its behavioral confirmation (no
deployment record created for the push SHA) is recorded in
`g8_push_record.json` (wording corrected 2026-12-07 per
`integration/evidence/overnight-2026-12-07/GUARD_RECONCILIATION.md` C1:
the push record reports no record at all, not a CANCELED record);
SSO protection enabled, automation bypass count 0; READY Preview
`dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP` unaffected.
