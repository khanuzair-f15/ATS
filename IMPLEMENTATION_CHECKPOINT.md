# JobIndex Implementation Checkpoint

Last updated: 2026-12-04 (Final Implementation and Integration Master Plan, Phases A–E)

## 1. Repository identity

- Repository: `khanuzair-f15/ATS` (JobIndex backend)
- Authoritative pre-Q27 baseline: branch `s4-q22-cloud`, commit `580d0ba2f058974c35a32d7a4855d60f3c4f60cd`

## 2. Integration branch

- Branch: `final-backend-integration` (created 2026-12-04 from `580d0ba`)
- Production branch `main` (`58ba693`) is untouched. No pull request has been opened.

## 3. Exact commit SHA

- Q27 integration checkpoint (content): `4b744331c3b2` (30 of 32 Q27 files; see §9)
- Phase B safety checkpoint (content): `f06b33e744de`
- This checkpoint document is committed on top of `f06b33e744de`; the branch head after
  this commit is the current checkpoint. Verify with `git rev-parse HEAD` after checkout.

## 4. Completed phases

- **Phase A — Repository and evidence integration: PASS** (one gap, §9).
  Baseline, Q27 patch (`a623a269…`), delta (`e3d50513…`) and candidate manifest
  (`850a3a74…`, 286 files) checksums verified; full-tree equivalence re-verified.
  CI/deployment safety inspected before pushing: `s1-postgresql-verification`
  triggers only on `main` pushes/PRs, `s4-search-benchmark` only on
  `s4-search-website` pushes, tags and manual dispatch — neither fires for this
  branch. Vercel production branch is `main`; this branch can at most produce a
  Preview deployment, and the app fails closed for search without explicit search
  configuration and never runs migrations on deploy.
- **Phase B — Integration-blocking safety closure: PASS.**
  - B1/B2 (Q27-R01/R02/R03): verified no connection leak, unsafe reuse or
    unbounded fallback; deadline semantics documented precisely (bounds
    cancellation initiation; measured cancel-propagation tail ~0.7 s beyond a
    1 s budget on a JIT-heavy statement; injected-session close runs
    post-response, bounded by `command_timeout`). New DB tests prove a
    deadline-cancelled statement leaves no lingering backend and that source
    revocation applies exactly at the REPEATABLE READ snapshot boundary.
  - B3 (Q27-R11): benchmark `acceptance_eligible` now requires actual
    `max_in_flight >= concurrency`; summary verdict and exit code require
    eligibility in full-protocol runs.
  - B4 (Q27-R18/R19/R20): migration `0020` fails closed on 0018-named objects
    that fail exact identification (previously a complete-but-malformed
    machinery set read as absent), on duplicate trigger names and function
    overloads, and on invalid/not-ready/not-live indexes; marker DDL/DML and
    the column drop are schema-qualified; empty revision set with machinery
    present is refused.
  - Q27-R04–R10, R12–R17, R21, R22: the findings list was not present in the
    workspace; the IDs are preserved in the problem register with content
    pending the review document. No scope was invented for them.
- **Phase C — PostgreSQL 17 populated migration rehearsal: PASS (32/32).**
  Disposable PostgreSQL **17.12** (exact hosted version). Populated 0007
  database (150 jobs, 150 occurrences, 40 clusters, 4 sources incl. the three
  hosted greenhouse keys, fetch runs, serverless queue, change events)
  migrated `0007 → 0020` with 0018 never executed; identity checksums, counts,
  FK integrity, live-counter consistency, original apply links and reader-role
  search (newest + relevance + detail) all verified; `pg_dump` backup restored
  and re-verified; tampered revision set refused on PG17.
- **Phase D — Final backend integration verification: PASS.**
  Full suite on a clean disposable database: **815 passed**, 0 failed, 0 skipped.
  Strict Mypy clean (44 files). Ruff: 33 findings, byte-identical to the Q27
  inherited list (0 new). The suite covers health/readiness, extraction,
  normalization, dedup, lifecycle, search/sort/filter/pagination, job detail,
  original links, attribution, source/coverage endpoints, monitoring and
  retry/failure handling. This is regression verification, **not** Session B
  acceptance (500K, 17 workloads, conc 1+8, ≥100 requests, p95 <300 ms at
  20 ms RTT remains unmet in the VM and unmeasured hosted).

## 5. Files changed

- Q27 integration: 32 files vs `580d0ba` (2,868 insertions, 290 deletions);
  30 pushed to this branch (see §9 for the 2 workflow files).
- Phase B: 5 files (`migrations/versions/0020_retire_0018.py`,
  `scripts/benchmark/run_benchmark.py`, `src/jobindex/db/search_session.py`,
  `tests/benchmarks/test_benchmark_offline.py`, `tests/db/test_search.py`).
- Phase E: this checkpoint plus register/README updates listed in the commit.

## 6. Verification performed

- Q27 artifacts: SHA-256 manifest 17/17 verified; patch clean-apply + full-tree
  diff vs candidate empty; candidate manifest 286/286.
- GitHub pushes verified per file by blob SHA equality with the local candidate.
- Migration safety: populated matrix 44/44; precision suite 54/54 (incl. 12 new
  Phase B cases); restricted-role grants preserved on both paths.
- PG17 rehearsal: 32/32 checks (see Phase C).
- Regression: 815 passed on real PostgreSQL; Mypy strict clean; Ruff unchanged.
- Equivalence: Q27 candidate 14/14 identical search results vs Q25 reference.

## 7. Current database migration target

- Hosted database observed state (user inspection, 2026-12-04): PostgreSQL
  17.12, revision `0007_strategy_coordination`, 152 jobs, 3 disabled sources,
  no 0018 machinery, no 0019 index.
- Target: `0021_search_rate_limit_bucket` via lineage
  `0007 → 0008…0017 → 0019 → 0020 → 0021` (Phase G amendment 2026-12-04:
  0021 adds the shared rate-limiter bucket table; approval pending).
  Experimental 0018 must never be applied. Never use bare `alembic upgrade head`
  (two heads exist by design).

## 8. Required environment configuration (names only)

- `JOBINDEX_DATABASE_URL` (operational/migration role)
- `JOBINDEX_SEARCH_DATABASE_URL` (restricted `search_reader` role)
- `JOBINDEX_SEARCH_LIMITER_DATABASE_URL` (restricted `search_limiter` role)
- `JOBINDEX_SEARCH_CURSOR_SECRET`
- `JOBINDEX_USER_AGENT`
- `JOBINDEX_CRON_SECRET` (worker/monitoring auth; deliberately unset in
  Preview so extraction fails closed)
- Optional search tuning (defaults are production defaults): `JOBINDEX_SEARCH_POOL_CLASS`
  (`nullpool`), pool pre-ping ON, `JOBINDEX_SEARCH_READ_RETRIES` (0)

## 9. Remaining issues

1. **Two Q27 workflow files not yet on this branch** —
   `.github/workflows/s1-postgresql-verification.yml` and
   `.github/workflows/s4-search-benchmark.yml`. The Muse GitHub App lacks the
   Workflows permission (403 on write). Their Q27 changes replace ambiguous
   `alembic upgrade head` with `alembic upgrade 0020_retire_0018` and verify the
   complete applied revision set. Until they land, this branch's CI files are
   the baseline versions; neither workflow triggers on this branch, so nothing
   runs incorrectly. Unblock: grant the Muse GitHub App **Workflows: Read and
   write** (GitHub → Settings → Applications → Muse → Repository permissions),
   or apply the two files locally from the Q27 patch and push. Exact manual
   step if done locally: on branch `final-backend-integration`, replace both
   files with their Q27 versions (from `Q27_FINAL_INTEGRATION.patch`), commit
   as one checkpoint, push. Future cloud pushes use single snapshot calls
   (one approval per checkpoint) instead of per-file writes.
   **Update 2026-12-04 (CI compatibility verification):** the held workflow
   files were verified against the integrated backend and corrected:
   S1 DB-test count guard 194 → 201 (measured collect count, re-verified
   after Phase B; exact-count assertion kept); both workflows now verify
   PostgreSQL 16 and 17 via matrix with parameterized version assertions;
   S4 grants corrected for the final
   schema (`apply_url` removed — column dropped by migration 0015;
   `search_tsv_approved` added; privilege assertion updated; grants
   verified applying cleanly on a 0020 database with reader relevance
   executing); all 14 Ruff findings in the CI scope (`src tests`) fixed in
   code and pushed (commit `15dbbc2d3892`; 815 tests re-verified; count
   basis reconciled: 33 = src+tests+scripts+migrations, 14 = src+tests CI
   scope now fixed, 19 remain in scripts/migrations). Migration
   revision verification and benchmark acceptance classification pass
   as-is; S4 `full` mode will fail closed on serial paginated conc8 rows
   until Session B defines parallel pagination (intended R11 behavior).
   Permission investigation outcome: GitHub Apps need a developer-defined
   Workflows permission; installing users cannot grant what the app does
   not request; `GITHUB_TOKEN` can never hold it; no Muse-side request
   mechanism exists. Alternatives: fine-grained PAT (Contents + Workflows
   write) or classic PAT (`repo` + `workflow`) provided via secure
   credential flow, or the manual push kit (final files, checksums
   s1 `67095813…` / s4 `ca77d923…`, expected blobs `90e6d549…` /
   `8bdb01c6…`, exact PowerShell steps). Cloud-equivalent verification was
   run locally; GitHub-hosted CI cannot verify this branch pre-merge
   (`workflow_dispatch` unavailable: S4 absent on `main`, `main`'s S1 has
   no dispatch trigger; an `s4-d*-diagnostics-*` tag could trigger S4 but
   needs Uzair's go-ahead). Remote candidate equivalence is **not**
   claimed while these two files differ.
2. Acceptance gate (500K p95 <300 ms conc1+8) unmet in VM; hosted performance
   and Supavisor compatibility not measured. Cold first relevance request after
   a database restart still times out (recorded failure).
3. 125K storage 435.56 MiB as-generated exceeds the 400 MiB budget; maintained
   configuration measured 322–346 MiB; adoption is a pending decision.
4. Pooling/pre-ping/retry adoption (QueuePool config C) pending decision;
   production defaults unchanged.
5. Q27-R04–R10, R12–R17, R21, R22 dispositions restored 2026-12-04
   (register updated; R09 reconciled: 44/44 per run, "88" summed two
   runs). Open items: R05 (Session B), R06/R07/R14 (deferred adoptions),
   R08/R12/R13 (hosted evidence pending Phase G7), R22 (Phase G
   migration in progress).
6. **Phase G in progress (authorized 2026-12-04).** Preparation complete
   and verified on disposable PostgreSQL 17: shared Postgres rate
   limiter implemented (migration 0021; 819 tests pass; Mypy strict
   clean); Alembic upgrade verified single-transaction; execution pack
   (G1 inspection, G2 backup, G4 runbook, G5 verification, G5b RLS
   hardening, G6/G7 Preview spec) validated end-to-end (app serves
   search 200 empty under deny-by-default; extraction fail-closed).
   Hosted execution blocked on: Supabase access (scoped PAT via secure
   flow for G1/G5; user-run G2/G4 per pack), Vercel connection, and
   approval of the 0021 target extension. S1 held workflow updated for
   DB count 205 (checksum `73f069f2…`, blob `09ea2e39…`); push kit
   refreshed.

## 10. Exact next action

Complete the three Phase G access actions (Supabase PAT secure entry,
Vercel connect, 0021 approval), then execute G1 → G2 → G4 → G5 → G6 →
G7 per the execution pack, finishing with the G8 checkpoint update,
one consolidated push (excluding workflow files), and the final
Phase G report. Production promotion remains a separate approval.

## 11. Local verification

No local verification is required for Phases A–E: all verification ran in the
cloud workspace against disposable databases. If independent Windows
verification is desired, use §12 commands. The one task that may need a human
is §9.1 (GitHub App Workflows permission), which is a settings change, not a
code verification.

## 12. Local checkout instructions (PowerShell, when needed)

```powershell
cd D:\ATS-s4-search-website
git status --short            # review local modifications first; preserve them
git remote -v                 # expect origin = khanuzair-f15/ATS
git fetch origin final-backend-integration
git checkout final-backend-integration   # do not use reset --hard
git rev-parse HEAD            # compare with the checkpoint SHA in §3
git log --oneline -5
```

Do not run `git add -A`. Excluded local files (databases, backups, credentials)
must stay untouched.

## Skill Application and Engineering Decisions

Skills invoked and followed throughout: **@ponytail** (least-code, surgical
diffs, deletion over addition), **@karpathy-guidelines** (think before coding,
simplicity, verifiable goals), **@supabase** v0.1.2 and
**@supabase_postgres_best_practices** v1.1.1 (supabase/agent-skills). The
Supabase changelog (supabase.com/changelog.md) was checked 2026-12-04 before
finalizing hosted recommendations.

| Decision | Skill / reference | Recommendation applied | Verification | Deviation |
|---|---|---|---|---|
| Production pooling stays NullPool + Supavisor transaction mode | @supabase_postgres_best_practices `conn-pooling`, `conn-prepared-statements`; @supabase "Connect, pool, and scale" | Stateless serverless traffic via transaction-mode pooler; prepared statements disabled on both asyncpg (`statement_cache_size=0`) and SQLAlchemy layers | PgBouncer transaction-mode rehearsal passed (Q27); Supavisor itself **not measured** — Preview checks specified in the deployment plan | Generic guidance favors pooling adoption; JobIndex measured evidence (config C latency win vs 60-connection tier exhaustion at ~4–6 instances) keeps adoption a separate decision |
| Search transactions: READ ONLY + REPEATABLE READ, short-lived | `lock-short-transactions`; @supabase verify-after-fix | Short transactions, no locks across network calls; one snapshot per attempt | Snapshot-boundary revocation test; deadline backend-release test; 815-test suite | None |
| Restricted `search_reader` role, column-level grants, no writes | `security-privileges`, `security-rls-basics`; @supabase security checklist | Least-privilege grants; secrets server-side only; no service-role key in clients | Grant-preservation hashes equal across 0020 (both paths); reader write/restricted-column denial probes pass | RLS not adopted: JobIndex does not expose tables via the Supabase Data API; access is direct PostgreSQL through the restricted role plus application-level publication authorization. Revisit if a Data API surface is ever introduced |
| Migration 0020 exact object identification + fail-closed guards | `schema-constraints`, `monitor-explain-analyze` (verify, don't assume); @supabase migration discipline | Identify objects by exact catalog state; ambiguous states refuse | P2 54/54 incl. malformed-machinery, invalid-index, duplicate/overload cases; PG17 rehearsal 32/32 | Alembic (not Supabase CLI migrations) remains the migration tool: the schema predates any Supabase CLI adoption and the rehearsal proved the Alembic lineage end-to-end. Supabase CLI v3 is local-first; nothing in the plan depends on it |
| Index validity required in lineage checks | `query-partial-indexes`, `query-composite-indexes` | An index that cannot serve queries is not evidence of lineage | Invalid-index cases refused on PG16 harness and PG17 rehearsal | Changelog 2026-09-25 (PG 17.11: ltree/btree_gist reindex, pgcrypto legacy ciphers) checked: JobIndex uses btree/GIN/pg_trgm only, hosted 17.12 is past 17.11; no action required |
| Backup before migration; restore is the rollback path | @supabase backup/recovery guidance | Verified restore point before any hosted schema change | Rehearsal: pg_dump → restore → identity checksums match | None |
| No Supabase Auth/Realtime/Storage/Edge Functions introduced | @supabase "invoke wisely" | Only components satisfying an actual requirement | Architecture unchanged (Vercel + Supabase Postgres only) | None — skill coverage alone is not a requirement |
| Corruption correction: byte-exact manifests, hard-fail post-push gate, least-privilege `search_limiter` grants in S1/S4 | `security-privileges` (minimum grants, revoke public defaults); @ponytail/@karpathy-guidelines (verify, don't assume; smallest complete fix) | Pin every candidate file by blob SHA + SHA-256; grant only bucket-table privileges the limiter needs; scripts refuse rejected/unpinned SHAs | Verifier PASS on fresh archive (290 files) and FAIL on re-encoded file reproducing corrupt blob `21032dffb305`; reviewer 13/13 incl. rejected-SHA scenario; collection DB 205 / total 819 | Manifests live outside the repo tree (a manifest cannot describe its own commit); S4 benchmark keeps limiter `local` mode (documented: benchmark measures the search path; shared limiter covered by S1 DB tests + G7) |

Skill-driven findings classification: the Phase B migration-identification and
benchmark-classification fixes were **critical correctness defects** (fixed
within authorization); deadline/session and authorization items were
**verified-safe with documentation**; pooling/storage adoptions remain
**optional improvements** pending measured hosted evidence and separate
approval. No generic best practice was allowed to override JobIndex's measured
evidence, exact search semantics, or production defaults.

## 13. Current authorization boundaries

Authorized and done: integration-branch commits/pushes, disposable database
work, documentation. Not authorized without separate approval: pushes to
`main`, merges, pull requests, force-pushes, GitHub secret changes, live
Supabase changes, production deployment, paid infrastructure, frontend work,
Session B acceptance runs, hosted load testing.

## 14. Corruption-correction completion (2026-12-06)

Remote pinned SHA `955c54f2c5ae96b321e7d35540940d5e8b96e5ef` is
**REJECTED**: all 10 Phase G push files were stored on GitHub as
Base64 text and `tests/db/conftest.py` was never pushed (root cause:
`call-tool push_files` with a Base64-assembled payload instead of the
`push-files` CLI; the post-push blob mismatch was rationalized
instead of treated as a hard stop). Full investigation:
`integration/phase_g/CORRUPTION_ROOT_CAUSE.md` (cloud pack).

Replacement candidate: workflow-reconciled tree `6256ea8` plus this completion-docs commit; the exact candidate HEAD is pinned by the byte-exact manifests (`manifests/full_tree_manifest.json` `generated_for_commit`), regenerated at the final local HEAD before any push. Evidence (cloud,
disposable): fresh `git archive` scan 290 files, zero Base64
suspects, AST clean; test collection DB **205** (= S1 gate), total
**819**; 819 tests passed, Mypy strict clean, Ruff clean in
`src`+`tests` (24 findings remain outside CI scope in
scripts/migrations/tools — pre-existing, not introduced here); PG17
rehearsal 0007→0021 PASS. Byte-exact manifests and a hard-fail
verifier are prepared (`integration/phase_g/manifests/`); the
consolidated corrective push procedure
(`integration/phase_g/CORRECTIVE_PUSH_PROCEDURE.md`) mandates the
`push-files` CLI only and a post-push per-file blob-equality gate —
any mismatch is a hard stop. S1/S4 workflow corrections are held in
the manual push kit (App lacks Workflows permission); remote
candidate equivalence is **not** claimed while they differ.

Remaining approvals, in order: (1) corrective push approval — the
single pending decision; (2) replacement pinned-SHA recording after
the Step 4 gate passes; (3) G2-05 resume on Windows (clone revision
verified before reuse; backup/restore never repeated); (4) G4
authorization file + typed phrase. G2-01…G2-04 PASS evidence, backup
`ab4ad970…`, restored database, rehearsal clone and run
`20261205023246-d18a101d` are preserved. B1/B2 decisions remain
unapplied. **G4 remains BLOCKED.**

## 15. Procedure corrections (2026-12-06, post-inspection)

Uzair's independent inspection passed archive integrity, SHA-256,
manifests, workflow hashes and BOM checks, and identified six
procedural defects, all corrected narrowly (no investigation or
regression rerun; full record:
`integration/phase_g/PROCEDURE_CORRECTIONS_2026-12-06.md`):

1. **Gate A / Gate B split.** The single post-push gate demanded
   final workflow blobs before the workflow push existed. Gate A now
   verifies the intermediate tree (11 corrective files byte-exact,
   held workflows at recorded remote blobs `8c9a86b8…`/`586fca0b…`);
   Gate B verifies complete equivalence after the manual workflow
   push.
2. **No intermediate pin.** Contract records
   `intermediate_remote_sha` (Gate A) and `final_remote_sha`
   (Gate B); `pinned_commit` is set only after Gate B. Procedure
   field names corrected to `pinned_commit`/`rejected_candidates`.
3. **G2-05 fail-closed clone gate.** Automatic `dropdb --force`
   removed: an unexpected clone revision or baseline-integrity
   failure stops the stage `BLOCKED`
   (`BLOCKED_CLONE_REVISION`/`BLOCKED_CLONE_INTEGRITY`), clone
   preserved; rebuild requires `-AuthorizeCloneRebuild` + typed
   confirmation, recorded in evidence. Baseline integrity (revision
   + five identity checksums) is verified before any reuse.
   Reviewer surfaces the gate; tests 14/14.
4. **Blob-based complete-tree verification.** The verifier reads
   `git ls-tree`/`git cat-file` blob bytes (immune to Windows
   line-ending conversion) and detects unexpected files, missing
   files and git mode mismatches; proven by self-tests (extra file,
   missing file, mode flip all FAIL; CRLF working tree still PASSes
   via blobs).
5. **Clean-checkout workflow push.** Kit and G8 instructions now use
   `D:\ATS-phase-g-clean` with HEAD == `intermediate_remote_sha`
   verification; superseded checksums removed everywhere.
6. **Vercel exclusion verified read-only.** Production impossible
   from this branch (production branch `main`; all branch
   deployments `target: null`); all 50 project deployments CANCELED
   at creation, nothing serving; SSO protection on, required secret
   envs absent (fail-closed), extraction hard-off. The procedure
   adds a mandatory post-push Vercel check (newest deployment must
   be CANCELED; READY/BUILDING = cancel + stop).

Remaining approvals, in order: (1) corrective push approval;
(2) Gate A → intermediate SHA record; (3) manual workflow push;
(4) Gate B → final pin; (5) G2-05 resume on Windows; (6) evidence
review → G4 authorization. **G4 remains BLOCKED.**

## 16. Corrective push executed — Gate A PASS (2026-12-06)

- Deployment guard established BEFORE the push: Vercel project
  jobindex-staging `previewDeploymentsDisabled=true` (API update,
  approved). Result: the corrective push created NO deployment record
  (newest deployment remains the CANCELED 955c54f2 preview). Guard
  stays on until G6 re-enables Preview with Uzair's authorization.
- Corrective push (single `github push-files` CLI call, raw bytes,
  11 files): remote commit
  `b03c7a5650c36d4eed8a4f3336bef69a396649a4` = intermediate_remote_sha
  (recorded in verification_contract.json, NOT pinned).
- Gate A PASS: 11/11 corrective blobs exact; held workflows at
  8c9a86b8/586fca0b; intermediate tree 290/290 byte-exact via GitHub
  API blob comparison + verify_checkout --gate A; modes 100644;
  zero Base64 suspects; AST clean; imports OK; collection 205/819.
- Next: manual workflow push (kit, existing D:\ATS-phase-g-clean),
  then Gate B, then pin. G4 remains BLOCKED.

## 17. Workflow defect corrections + execution discipline (2026-12-06)

- S1 line 261: hardcoded PG major `= 16` replaced with
  `= "${POSTGRES_VERSION}"` (PG17 matrix job would have failed).
- S4 line 171: `alembic upgrade 0020_retire_0018` corrected to
  `0021_search_rate_limit_bucket`, matching the revision assertion.
- New workflow blobs: S1 f8b7c55bcca6 (SHA-256 47be5f3a…), S4
  972b7084ba3d (SHA-256 6dc98aea…). Local commit a0579e48.
- Gate B expected tree = intermediate b03c7a56 + corrected workflows
  (checkpoint at pushed blob f2f33904; section 16 above joins the
  remote at the G8 consolidated push). Gate B rehearsal PASS;
  verifier self-tests 9/9.
- Standing discipline (Uzair, 2026-12-06): completed verified tasks
  stay closed; reopen only on new evidence of a specific defect;
  one cumulative checkpoint + register; batch related corrections;
  verify changed components + direct dependencies only; no full
  regression reruns unless technically necessary; no ZIP
  regeneration until Gate B PASS + final SHA pinned; no scope
  expansion; execute authorized tasks instead of reporting readiness.
- Gate B PASS 2026-12-06: candidate a39a513e pinned (290/290
  byte-exact). G2 PASS 2026-12-06: operator G2-01…06 PASS, cloud
  evidence review 127/127 PASS (evidence ca14ed2d…), G3 gate PASS
  11/11 twice. Alembic credential defect (env.py ConfigParser
  percent-interpolation) fixed under JI-PROMPT-2026-12-06-02
  Option A: escape `%` as `%%` at set_main_option; migration files
  and behavior unchanged; G2 evidence preserved against a39a513e.
  G4 execution requires separate explicit authorization + G3
  revalidation at the migration window. Credential verification:
  ordinary + percent-encoded passwords PASS online to 0021, offline
  credential path PASS, no password in logs. Pre-existing limitation
  (not a credential defect): offline `--sql` over 0020 fails on its
  live `.scalar()` query, password-independent; G4 path is online.

## 18. G4 complete; G5b hardening + G5 acceptance contract v2 (2026-12-06)

- **G4 MIGRATION COMPLETE 2026-12-06** (operator Windows execution,
  run `20261205023246-d18a101d`, pinned candidate
  `6ea14e126043fc59386db4d03edc0ddee169f1bb`): both runtime roles
  (`search_reader`, `search_limiter`) created, all 13 migration steps
  0007 → `0021_search_rate_limit_bucket` completed in one Alembic
  transaction, transactional grants applied, all five identity
  checksums preserved (job `efd8b1d9…`, occurrence `aea2828e…` +
  `92bedbaa…`, source `876b52a2…`, platform `b3a39f2b…`), privilege
  matrix verified, negative INSERT denied SQLSTATE 42501, sequence
  states and extension versions preserved. Supersedes §17's "G4
  execution requires separate explicit authorization" (authorization
  given and executed; G3 revalidated 11/11 twice at the window, zero
  drift). Two earlier G4 attempts stopped safely at password
  validation before any mutation (verified: roles absent, revision
  0007, zero drift).
- **G5 pre-hardening verification (read-only): FAIL 43/50 — expected.**
  The 7 FAILs are exactly the pre-hardening Data-API/RLS exposure set
  (`data_api_catalog` 136, `default_privileges` 48 unrestricted,
  `effective_anon_job_truncate`, `effective_svc_job_truncate`,
  `rls_all_tables` 10, `bucket_policy` 0, `reader_policies` 0). All
  43 non-exposure checks PASS (revision, counts, five MD5s, privilege
  matrix, negatives). Independently reconciled with zero
  discrepancies. Evidence preserved byte-identical:
  `integration/evidence/g5_pre_hardening_result.json` (SHA-256
  `a8f59c6e…`).
- **G5 runner reconciliation: STRENGTHENED.** Packaged runner
  `a1c5a116…` → hardened `c6afb7c4…`: fifth identity MD5 added
  (49 → 50 checks), per-query failures become structured FAILs
  (strictly more FAILs on error, never fewer); every pre-existing
  threshold byte-identical; no acceptance check weakened or removed.
  The v2-scope runner (`ac8b13a3…`) further scopes
  `default_privileges` per the contract below and adds the
  unrestricted diagnostic.
- **Measured blocker + Option-2 scope correction.** The v1
  `default_privileges` criterion counted all owners (48). Breakdown:
  postgres-owned 12 (removed by approved G5b) + supabase_admin-owned
  36 (tables 24, sequences 9, functions 3). `postgres` cannot alter
  supabase_admin defaults (not superuser, not a member — measured);
  modifying `supabase_admin` is not authorized. Acceptance contract
  **G5-AC-2026-12-06-v2** (approved 2026-12-06 22:27 IST): the
  criterion requires zero unwanted default grants for every JobIndex
  object-creation role (`postgres` — owner of all 15 public
  relations, migration/grant executor, Management API identity;
  runtime roles hold no CREATE/memberships; workstream-A
  re-verification confirmed no other application creation role),
  global + `public` defaults, tables/sequences/functions. The 36
  supabase_admin defaults are a **documented platform limitation**:
  they bind only objects created by supabase_admin (no JobIndex
  object is), and the unrestricted count stays in G5 output as a
  diagnostic (post-G5b 36). Existing-object exposure checks
  (`data_api_*`, `effective_*`) and all other 49 checks are NOT
  rescoped. Contract recorded in
  `integration/phase_g/verification_contract.json`
  (`acceptance_contract`); baselines and pin unchanged.
- **Regression proof:** `integration/evidence/g5_scope_regression.json`
  SHA-256 `04394aedaaef923f908c36d1d45024c5ddb23a1c9ea23106f8905eec8f70c0c9`
  — PASS: unwanted JobIndex-scope default privileges (schema tables,
  global tables, schema sequences) each still FAIL G5 under v2
  (49/1 on `default_privileges`); baseline and restored runs PASS
  50/50; platform-scope defaults reported diagnostically without
  failing acceptance.
- **G5b execution:** approved SQL `g5b_security_hardening.sql`
  SHA-256 `544cc32a…`, executed atomically in one transaction
  (BEGIN…COMMIT, single submission) as `postgres` at
  2026-12-06T17:01:15Z–17:01:18Z; transaction committed, exit 0, no
  errors, no partial hardening. Operational roles retained (owner
  privileges implicit, `rolbypassrls` retained, no FORCE RLS;
  revokes targeted PUBLIC/anon/authenticated/service_role only).
- **Final G5 acceptance: PASS 50/50 under G5-AC v2.**
  `integration/evidence/g5_post_hardening_result.json` SHA-256
  `ad616f038c9979e3f93cb46a03a2850cb0a04c8cd1798070e437fd5b19efa029`;
  in-scope `default_privileges` observed 0; unrestricted diagnostic
  36 (supabase_admin/public r=24, S=9, f=3); `data_api_catalog` 0,
  `data_api_columns` 0; RLS on all tables (`rls_all_tables` 0),
  `bucket_policy` 1, `reader_policies` 4; runtime privilege matrix +
  negatives PASS; five identity MD5s preserved; revision
  `0021_search_rate_limit_bucket`; extraction disabled
  (enabled_sources=0).
- **Next gate:** G6 Preview configuration (B1 CA bundle + B2
  `maxDuration: 30`, secret envs, explicit Preview deployment —
  previews are disabled, so deployment creation must be explicit)
  requires Uzair's separate consolidated authorization. Production
  promotion remains unauthorized. Blocker B3 (pooler-to-database
  TLS plaintext) unchanged, still not PASS, still non-blocking for
  Phase G completion.

## 19. G6 Preview configuration in progress (2026-12-06)

- **Authorization:** Uzair authorized G6 for Vercel Preview only on
  2026-12-06. Production deployment/promotion, main merge, extraction or
  publication activation, frontend implementation, paid infrastructure, and
  additional hosted database migrations remain unauthorized.
- **Local candidate reconciliation:** local commit `94118bf3` was compared
  with pinned candidate `6ea14e126043fc59386db4d03edc0ddee169f1bb`
  (remote equivalent of local `66d774e`). The cumulative diff contains only
  checkpoint §18 in this file and the G4/G5b register bullet in
  `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`; no G5 evidence file is in
  the repository diff. G5 evidence hashes were rechecked and remain
  `a8f59c6e…` (pre-hardening) and `ad616f03…` (post-hardening).
- **B2 applied locally:** `vercel.json` now sets
  `functions.app.py.maxDuration = 30` for the root FastAPI entrypoint.
  The 30-second limit covers the application's 13-second search deadline
  budget plus cold-start overhead; it does not change application timeouts
  or production defaults.
- **B1 applied locally:** `certs/prod-ca-2021.crt` inserted from Supabase's
  official distribution and verified before commit: SHA-256
  `700723581420dd1ac98fd7e9ac529f0ef210eadcaf87fc868a3ad7d114c2f3b7`,
  X.509 fingerprint
  `80:70:25:AD:50:D4:ED:21:9D:2C:9C:7D:29:9C:00:4F:82:4E:B0:0C:F7:F6:5A:FE:F6:07:D0:7B:72:E6:CA:FA`
  (`CN = Supabase Root 2021 CA`, valid to 2031-04-26). `vercel.json`
  bundles it into the `app.py` function via
  `"includeFiles": "certs/prod-ca-2021.crt"` alongside `maxDuration: 30`;
  Preview env `PGSSLROOTCERT=/var/task/certs/prod-ca-2021.crt` plus
  `ssl=verify-full` URLs retain full chain + hostname verification. No
  placeholder certificate was created.
- **Deployment identity:** deployment SHA
  `becb9657e0053d026062664c0a4db20c21cf195c` (pushed via `push-files`,
  9/9 blobs byte-verified; guard held, no auto-deployment), recorded
  separately from migration SHA `6ea14e12…`. Preview deployment
  `dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP` created explicitly via API at
  https://jobindex-staging-r1r756bug-khanuzairwork-7201.vercel.app,
  READY, Preview target, region syd1. Secret Preview envs entered by
  the operator (names verified, values never read); `PGSSLROOTCERT`
  set; `JOBINDEX_REAL_EXTRACTION=0`; no `JOBINDEX_CRON_SECRET` for the
  branch. Evidence: `integration/evidence/g6_deployment.json`.
  **G6 PASS.**
- **Preserved limitations:** B3 pooler-to-database TLS plaintext remains a
  documented limitation, not PASS. The 36 supabase_admin-owned platform
  default privileges remain documented under G5-AC v2 and are not modified.
- **Next steps within G6:** complete — certificate inserted and
  verified, targeted validation passed, candidate pushed, Preview envs
  configured, deployment explicitly created and verified READY. G7
  executed under Route B authorization (see §20).

## 20. G7 hosted verification — Route B (2026-12-06)

- **Authorization:** Uzair authorized Route B (API-generated bypass
  token, cloud-side checker, revocation after) on 2026-12-07 00:56 IST,
  executing after G6 verified PASS. One checker run only (plus one
  bounded single-connection diagnostic probe, below).
- **Checker result:** 22 PASS / 1 FAIL / 4 BLOCKED
  (`integration/evidence/g7_hosted_result.json`, SHA-256 `cfb3b0ea…`;
  checker `bf380d03…`, `--timeout 30 --burst 70`). PASS includes
  healthz/readyz 200, empty deny-by-default search/sources/coverage,
  validation contract errors, extract/monitoring 503 fail-closed,
  concurrent-8 all 200, credential leak scan clean over 174 responses.
  Diagnostic timings (labelled diagnostic only): cold 825.3 ms, warm
  median 412.2 ms, measured through the VM egress proxy.
- **The one FAIL — `rate_limit_burst`, key-spread artifact (D3):**
  no 429 in 140 burst requests. Companion bucket evidence proves the
  cause is checker-environment key identity, not the limiter: the VM
  egress proxy rotates source IPs, so requests landed under 151
  distinct `search:87.81.*` keys; 161 counted requests (140 burst +
  21 pre-burst), max key count 2 — no key approached the 60/min
  limit. Limiter counting is exact. A bounded single-connection
  keep-alive probe in a fresh window proved enforcement exactly:
  60×200 (`X-RateLimit-Remaining` 59→0), first 429 at request 61
  with `Retry-After: 33` and contract error body; bucket single key
  count 65 (`integration/evidence/g7_limiter_probe.json`,
  SHA-256 `10ba35f3…`). The checker JSON is preserved unmodified;
  acceptance disposition of this FAIL is Uzair's (enforcement proven;
  the FAIL measures proxy key spread, not deployment behavior for a
  stable client identity).
- **BLOCKED dispositions:** `supabase_connection_count` closed by
  companion SELECT-only evidence (before/during/after snapshots):
  total backends 14 → 23 → 18 of max 60; `search_limiter`
  session-pooler backends peaked at 2 idle (pool_size 15 not
  approached), drained to 0 after; `search_reader` 3 idle. The three
  publication BLOCKEDs preserved until Phase H approval (no hosted
  source is publication-approved; empty public results are correct).
- **B4 session-pooler disposition (measured):** at G7 load the
  session-mode limiter pool is comfortably within capacity (peak 2
  backends vs pool_size 15; concurrent-8 all 200; no exhaustion
  errors observed). Exhaustion behavior (>15 concurrent limiter
  calls) was not induced hosted; fail-closed on backend loss remains
  verified disposable / not re-measured hosted. Session-mode template
  retained per the 2026-12-05 decision.
- **B3 unchanged:** successful verify-full connections from the
  Preview function prove client-to-pooler TLS (bundled CA via
  `PGSSLROOTCERT`). The pooler-to-database leg remains plaintext
  (SSL Enforcement not authorized) — documented limitation, not PASS.
- **Bypass closeout:** one temporary automation bypass token
  (note `JobIndex G7 verification`), header-only use, revoked
  immediately after testing via rotation; independent verification:
  old token → HTTP 302, final bypass count 0, SSO protection
  preserved (`integration/evidence/g7_bypass_revocation.json`,
  SHA-256 `1646d359…`). Token never recorded in chat/Git/evidence.
- **Transport note:** the pinned checker was run unmodified through a
  CONNECT-tunnel wrapper (VM egress proxy intercepts direct TLS);
  checker logic and output unchanged. One initial handshake timeout
  (transient; no request reached the app, bucket untouched) preceded
  the successful run.
- **Next gate:** G8 closeout (evidence collector, final report,
  consolidated push). Production promotion, extraction/publication
  activation remain unauthorized.

## 21. G8 closeout — Phase G complete (2026-12-07)

- **G7 reconciled verdict: PASS (reconciled).** Original checker run
  preserved unmodified at 22 PASS / 1 FAIL / 4 BLOCKED
  (`g7_hosted_result.json`, SHA-256 `cfb3b0ea…`). The single FAIL
  (`rate_limit_burst`) is closed by supplementary single-client
  evidence: burst re-run on one persistent connection — 60×200
  (Remaining 59→0), 429 at request 61 (`Retry-After: 40`, contract
  body), bucket single key count 70; header-spoof test — forged
  `X-Forwarded-For`/`X-Real-IP` cannot override the trusted identity;
  same-client rollover PROVEN (identical bucket key
  `search:87.81.228.8` in both windows, rollover 200/59). The
  connection-count BLOCKED is closed by companion evidence (peak
  23/60 backends; limiter session-pooler peak 2/15, drained ≤31 s;
  instantaneous mid-burst peak not measured). Three
  publication-dependent BLOCKEDs deferred to Phase H. Reconciled
  record: `g7_reconciled_verdict.json`.
- **Recorded SHAs (separate):** migration SHA
  `6ea14e126043fc59386db4d03edc0ddee169f1bb`; deployed SHA
  `becb9657e0053d026062664c0a4db20c21cf195c` (deployment
  `dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP`, READY Preview); final
  documentation/evidence SHA = the G8 consolidated-push commit
  containing this section, recorded in `g8_push_record.json` with
  blob verification.
- **B3 TLS limitation (preserved, not PASS):** client-to-pooler
  verify-full proven hosted; pooler-to-database leg plaintext; SSL
  Enforcement requires separate authorization + restart.
- **B4 session-pooler disposition (measured):** adequate at G7 load
  (peak 2/15); >15-concurrent exhaustion not induced hosted;
  fail-closed on backend loss disposable-verified only.
- **Guard:** Ignored Build Step restored to `exit 0`
  (`g8_guard_restoration.json`); behavioral confirmation = the
  git-triggered deployment record for the G8 push SHA is CANCELED by
  the Ignored Build Step (verified post-push, recorded in the push
  record). SSO protection enabled; automation bypass count 0.
- **Bypass deviation:** six pre-existing automation bypass secrets
  revoked during G7 cleanup — recorded as an authorization deviation,
  accepted by Uzair at G8 **without retroactive authorization**;
  measured impact: none found (0 active bypasses, no env reference,
  no workflow/app usage, SSO unchanged).
- **Evidence collector:** 19/20 before the push record (G1–G7 PASS;
  G4 occurrence identity corroborated by G5 post-hardening
  verification — collector amendment documented in
  `collect_evidence.py`); 20/20 READY after `g8_push_record.json`.
  G4 operator artifacts filed: `G4-migration-result.json`
  (SHA-256 `b40d00e6…`, PASS, revision 0021, run
  `20261205023246-d18a101d`), `g4-authorization.json` (`e1f4bf22…`).
- **Still pending (not Phase G):** hosted performance benchmark
  (500K acceptance, p95 < 300 ms) NOT MEASURED; cold relevance
  timeout recorded failure stands; 125K storage 435.56 MiB FAIL as
  generated (adoption pending); pooling adoption, Session B, Phase H
  publication approvals, production promotion — all separate
  decisions. Phase G ends here: no production promotion, no merge to
  `main`, no extraction/publication activation, no frontend.
