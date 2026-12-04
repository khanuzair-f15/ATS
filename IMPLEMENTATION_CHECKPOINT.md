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
- Target: `0020_retire_0018` via lineage `0007 → 0008…0017 → 0019 → 0020`.
  Experimental 0018 must never be applied. Never use bare `alembic upgrade head`
  (two heads exist by design).

## 8. Required environment configuration (names only)

- `JOBINDEX_DATABASE_URL` (operational/migration role)
- `JOBINDEX_SEARCH_DATABASE_URL` (restricted `search_reader` role)
- `JOBINDEX_SEARCH_CURSOR_SECRET`
- `JOBINDEX_USER_AGENT`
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
   S1 DB-test count guard 194 → 201 (measured collect count; exact-count
   assertion kept); S1 now verifies PostgreSQL 16 and 17 via matrix with
   parameterized version assertions; S4 grants corrected for the final
   schema (`apply_url` removed — column dropped by migration 0015;
   `search_tsv_approved` added; privilege assertion updated; grants
   verified applying cleanly on a 0020 database with reader relevance
   executing); all 14 Ruff findings in the CI scope (`src tests`) fixed in
   code and pushed (commit `15dbbc2d3892`; 815 tests re-verified; 19
   findings remain in scripts/migrations, outside CI scope). Migration
   revision verification and benchmark acceptance classification pass
   as-is; S4 `full` mode will fail closed on serial paginated conc8 rows
   until Session B defines parallel pagination (intended R11 behavior).
   Permission investigation outcome: GitHub Apps need a developer-defined
   Workflows permission; installing users cannot grant what the app does
   not request; `GITHUB_TOKEN` can never hold it; no Muse-side request
   mechanism exists. Alternatives: fine-grained PAT (Contents + Workflows
   write) or classic PAT (`repo` + `workflow`) provided via secure
   credential flow, or the manual push kit (final files, checksums
   s1 `67095813…` / s4 `4c2a2eaf…`, expected blobs `90e6d549…` /
   `ddb65e2e…`, exact PowerShell steps). Cloud-equivalent verification was
   run locally; GitHub-hosted CI has not run on this branch. Remote
   candidate equivalence is **not** claimed while these two files differ.
2. Acceptance gate (500K p95 <300 ms conc1+8) unmet in VM; hosted performance
   and Supavisor compatibility not measured. Cold first relevance request after
   a database restart still times out (recorded failure).
3. 125K storage 435.56 MiB as-generated exceeds the 400 MiB budget; maintained
   configuration measured 322–346 MiB; adoption is a pending decision.
4. Pooling/pre-ping/retry adoption (QueuePool config C) pending decision;
   production defaults unchanged.
5. Q27-R04–R10, R12–R17, R21, R22 findings content pending (IDs preserved).

## 10. Exact next action

Review this checkpoint and the Phase F hosted deployment plan
(`HOSTED_DEPLOYMENT_PLAN.md`). The hosted migration (Phase G) requires explicit
approval; nothing hosted has been executed.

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
