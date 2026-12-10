# JI-PROMPT-2026-12-08-02 — Gate 0 Verification (Workstream A, read-only)

**Prompt:** Storage Retention & Admission Control — Disposable Implementation (R3+R4, P2 First), as amended, Option A, -02 schema first; approved 2026-12-08 01:09 IST (review §8). Checkpoint: `../EXECUTION_CHECKPOINT.md`.
**Verified:** 2026-12-08, this session (~01:15–01:30 IST). Read-only only: no implementation code, no GitHub writes, no workflow dispatch, no hosted access.
**Skills:** @ponytail, @karpathy-guidelines, @evidence_labelled_engineering_reports, @integrated_state_verification — all four available, read before execution. (@supabase / @supabase_postgres_best_practices are implementation-phase mandates for this prompt; this workstream ran no database operation, so they were not invoked here.)
**Status words:** pass / fail / partial / estimated / not measured / blocked. Each result keeps its word everywhere it appears.

**Identity held constant for every read-back below:** repository `khanuzair-f15/ATS`; branch `final-backend-integration`; pin candidate `e17b5633cc5d720f7e91a4737274c40c62271520`; local repo `~/workspace/jobindex-q22/repo-integration` at HEAD `42d1d163c591eaa254e6a152b3c6017b0e3bcbdf`; venv `~/workspace/jobindex-q22/venv` (Python 3.12.3); GitHub MCP server `github-mcp-server/remote-07d745674c077451fb118826bb1970959b75ce3e`, auth connected.

---

## Verdicts per question

### Q1 — Pin candidate identity and ancestry: **pass**

Read back this session via `list_commits` (branch `final-backend-integration`, perPage 6) and `list_commits` at `sha=e17b5633…` (perPage 3):

- Branch head is `e17b5633cc5d720f7e91a4737274c40c62271520` — "S1 guard: EXPECTED_DB_TEST_COUNT 239 -> 247 (JI-PROMPT-2026-12-07-06)", author/committer 2026-12-07T19:29:21Z.
- Ancestry chain, 0 intermediate commits between consecutive entries: `e17b5633… → e715be2cf74bd828061a1073a35eb505b3441fe6 → c9fe125aec96f4378d0b1a54555d7cb46de0e384 → fb0bc62ffba175e0b937628856c396c28546e447 → 9889359eebabfa774df3c7a8ab963aadd59e8034 → 0621b9a5b2bad002f2e58046d0752e114f226db6`.
- The at-SHA listing returns exactly `[e17b5633…, e715be2…, c9fe125…]`, confirming `e715be2…` is the direct parent.

Limit, stated plainly: `get_commit` is not in Muse's reviewed read-only tool set (the CLI refused it and directed to the write-capable path, which this workstream must not use), so per-file commit stats were **not measured** by me. The "exactly 1 file, +1/−1" claim rests on the operator verification's full-tree compare (`e715be2 → e17b5633`: 386 → 386 files, exactly 1 changed path — `../perf-repair-2026-12-07/preservation-verification-2026-12-08/operator-verification/OPERATOR_VERIFICATION_2026-12-08.md`), corroborated by my own content read-backs at `e17b5633…` in Q2 and Q4 below.

### Q2 — S1 workflow blob and guard at the pin candidate: **pass**

`get_file_contents` on `.github/workflows/s1-postgresql-verification.yml` at `e17b5633…` read back:

- Blob SHA: `3351624a7dd94eb98603381e59da7aa613d6896f` — exact match with the expected post-operator blob (base `bfff8468cf40e57e7783cffe7745ec8e1eb88c1a`).
- Guard line, exact: `EXPECTED_DB_TEST_COUNT: "247"`.
- Matrix: `postgres: ["16", "17"]`, `fail-fast: false` — both legs must verify.
- Triggers: `push`/`pull_request` on `main` plus `workflow_dispatch` — an integration-branch push does not auto-run S1 (material to Q7).
- Migration steps: `alembic upgrade 0024_s7_coverage`, downgrade-to-base, re-upgrade, then an assertion that the applied revision set equals `0024_s7_coverage`, with an in-file comment that 0018 remains a separate retired head (material to Q5).

### Q3 — `main` integrity: **pass**

`list_commits` on `main` (perPage 2) read back head `58ba693eab9ca00247d7d00be57c3cf749f409ac` ("Enhance README with comprehensive project details") — exactly the expected value; `main` unchanged.

### Q4 — Migration files at the pin candidate: **pass**

`get_file_contents` directory listing of `migrations/versions` at `e17b5633…`: **24 files**, `0001_baseline.py` … `0024_s7_coverage.py`, no gaps in numbering. Head file `0024_s7_coverage.py`, blob `c0f01959bb83db4cb00cbc2bb791e67b7a4b2783`.

Local cross-check: all 24 local `HEAD:migrations/versions/*` blobs in repo-integration match the remote listing at `e17b5633…` exactly (24/24, 0 mismatches) — the local lineage analysed in Q5 is byte-identical to the pin candidate's lineage.

### Q5 — Migration lineage and the retired 0018: **pass** (accepted lineage), with the raw-graph fact stated

Parsed every `revision`/`down_revision` pair in repo-integration `migrations/versions` (24 files, byte-identical to the pin per Q4):

- Main chain: `0001 → 0002 → … → 0017_search_performance_indexes → 0019_combined_filter_index → 0020_retire_0018 → 0021_search_rate_limit_bucket → 0022_publication_approval_record → 0023_greenhouse_coverage → 0024_s7_coverage`. Every `down_revision` value resolves to a known revision (0 dangling references).
- **Raw-graph fact:** two terminal revisions exist — `0024_s7_coverage` and `0018_task_e_eligibility_flag`. Both 0018 and 0019 branch from 0017. A bare `alembic heads` therefore lists two heads; "exactly one head" is true only for the accepted/applied lineage under explicit revision selection, which is how all tooling here operates (Q2: S1 runs `alembic upgrade 0024_s7_coverage` and asserts the applied set is exactly `{0024_s7_coverage}`).
- **How 0018 is retired (read from the migration files themselves):**
  - `0018_task_e_eligibility_flag` (down `0017…`, `branch_labels = None`) is the Task E eligibility-flag experiment: adds `job.is_eligible`, partial index `job_eligible_open_canonical`, and three functions/triggers. Its `maintain_job_eligibility()` cluster UPDATE is uncorrelated (Q22 Phase E: 2,000/2,000 flipped, 1,109 unrelated) and measured benefit ~0 — defective, retired not repaired.
  - `0019_combined_filter_index` (down `0017…`, `branch_labels = "combined_filter_index"`) deliberately branches from 0017 so the accepted path never passes through 0018.
  - `0020_retire_0018` (down `0019…`) never applies 0018. It inspects the complete 0018 machinery set (column, both triggers with exact tgtype bits, all three functions with md5-pinned bodies, partial index, marker table `_migration_0020_state`): no machinery → no-op; complete machinery → drop + record retirement; partial/inconsistent → raise, database unchanged (fail-closed, transactional DDL). Downgrade is explicitly irreversible once a retirement has happened (restore the backup instead); no-op where no retirement happened.
  - Documented deployment procedure in 0020: database at 0019 → `alembic upgrade 0020_retire_0018`; database at the experimental 0018 head → back up, `alembic downgrade 0017_search_performance_indexes`, then upgrade 0020 and verify the applied set is exactly `{0020_retire_0018}`.

Consequence for this prompt: migration 0025 (tombstone, -02 schema first per correction 13) must be created with `down_revision = "0024_s7_coverage"` and verified with explicit-revision upgrade/downgrade/re-upgrade, never a bare `alembic upgrade head` assumption. After 0025 lands, the accepted lineage's applied head becomes 0025; the retired 0018 terminal revision remains in the graph permanently unless a future merge revision is deliberately created (none is proposed).

### Q6 — DB test collection re-measurement: **pass** (247), first run's failure recorded

Two runs this session in repo-integration, same command as the S1 guard comment (`python -m pytest tests/db --collect-only -q`, count of `tests/db/test.*::` lines):

1. **Run 1 — fail (test-identity failure, not a code failure):** 208 collected, 5 collection errors. Cause read from the tracebacks: the venv's editable install resolves `jobindex.*` to the *old* checkout `~/workspace/jobindex-q22/repo/src` (e.g. `ModuleNotFoundError: No module named 'jobindex.db.ingestion'`, `PublicationApprovalRecord` missing from the old `models.py`). The count from this run is invalid and is not used.
2. **Run 2 — pass:** with identity corrected (`PYTHONPATH=$PWD/src:$PWD`, proxy env vars unset per the preservation run's recorded httpx fix): **247 tests collected, 0 errors** (2.75 s). Count by the S1 method: 247 — exact match with `EXPECTED_DB_TEST_COUNT: "247"` read back in Q2.

Identity continuity to the pin: local HEAD `42d1d16…` differs from preserved candidate `15754f5…` only by checkpoint commits; `git diff 15754f5…HEAD -- tests/db migrations src` is empty (0 paths), so the collected tree is byte-identical to the preserved candidate whose file bytes `e715be2…` carries (32/32 blobs, Q8), and `e17b5633…` changes only the workflow file (Q1 limit + operator tree compare). Prior measurements agree: preservation fresh-checkout collection 247 at `e715be2…` (`preservation_result.json`), -06 local full-suite collection 247. The 247 figure is therefore measured at the pin's content, not merely inherited.

### Q7 — Fresh S1 PG16/17 at `e17b5633…`: **not measured** (awaiting dispatch)

- Watch state read back: `~/workspace/goals/jobindex-q22-q23-cloud-experiments/hidden_files/operator-s1-guard-watch-2026-12-08/state.json` — `phase: "verified_awaiting_s1_run"`, `s1_run_id: null`, `s1_run_url: null`, `last_head: e17b5633…`, last check 2026-12-07T19:37:54Z. The watch's next step is recorded as: Uzair dispatches fresh S1; watch checks for the run on `e17b5633…`.
- Evidence search: no S1 run record at `e17b5633…` exists anywhere under the storage-retention, perf-repair, or watch evidence directories (searched for run ids, `actions/runs/` URLs, and green-leg claims; the only hits are this gate's own expectation text and the watch's run-tracking instructions).
- Tool limit, stated plainly: the GitHub MCP read tools expose **no Actions/workflow-run listing** — the connected server's tool list (read back via `status` this session) contains commits, files, issues, PRs, releases and search, but no workflow-run tool. I therefore cannot read back run state directly; the watch state plus absence of any run record is the strongest available evidence, and it says no run has been recorded.
- Why no run exists yet, by design: S1 triggers on `main` pushes/PRs and `workflow_dispatch` only (Q2), so the operator push to `final-backend-integration` did not auto-run it. Dispatch is Uzair's UI action (or a separately authorized browser dispatch).
- Prior S1 evidence does **not** transfer: run 47836387341 was green on both legs at `c9fe125…` with guard 239. The pin candidate adds the -06 code changes plus 8 net new DB tests (239 → 247) that have never run in CI. S1 at `e17b5633…` stays **not measured** until a run's id, URL, tested SHA, both leg verdicts, DB counts (247/247) and migration revision (0024) are read back.

### Q8 — Hosted untouched: **pass** for the deployment outcome; guard field value **not measured**; hosted DB state **not measured** in this workstream

From `preservation_result.json` (SHA-256 `fcc6e52b372cbe6bc758adf0ab3961146d4b7fdc382cf9b8fda71fea0e20f4e2`, re-read this session) and the operator verification files:

- Preservation at `e715be2…`: tree compare vs base exactly the 32 manifest paths (384 → 386 files), blob verification 32/32 exact, workflow blobs unchanged, `vercel_deployments_for_new_sha: 0`, fresh-checkout targeted suites 730 passed, DB collection 247. One pre-existing item stays **not measured**: direct new-vs-local full traversal (GitHub MCP HTTP 429 at preservation time; equality derived from complete changed-set + blob + base evidence). The snapshot preserves file bytes, not the 11 local commits as Git ancestry.
- Operator commit `e17b5633…`: zero Vercel deployments measured from Vercel's own records three times (2026-12-07T19:31:42Z, 19:32:38Z, 19:36:36Z) — exact-SHA filter count 0, since-commit window count 0, recent-20 scan 0 created after commit time; newest deployment remains `dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP` READY at `becb9657…`; project `live: false`, SSO enabled (`track-g-vercel-deployments.json`). The watch state corroborates (exact-SHA filter 0 for `e17b5633…`).
- The literal `commandForIgnoringBuildStep` value is **not measured** — no Vercel connector read tool exposes it. The measured outcome (zero deployment records for both SHAs) held; the field value itself was not read back.
- Hosted database state was not read in this workstream (hosted access is outside its authorization). The last recorded hosted state — revision 0021, 152 jobs, extraction off, zero publication approvals (checkpoint §35 recheck, 2026-12-07 evening) — is cited as a prior record, **not measured** here. Nothing in Q1–Q7 required or performed any hosted mutation.

---

## Draft pin record — **NOT ESTABLISHED** (until S1 is green)

| Field | Value | Status |
|---|---|---|
| Pin SHA (candidate) | `e17b5633cc5d720f7e91a4737274c40c62271520` | candidate verified (Q1–Q4 pass); pin **not established** |
| Branch | `final-backend-integration` | pass |
| Parent | `e715be2cf74bd828061a1073a35eb505b3441fe6` | pass |
| S1 run id | — | **not measured** (no run recorded) |
| S1 run URL | — | **not measured** |
| S1 PG16 leg | — | **not measured** |
| S1 PG17 leg | — | **not measured** |
| DB collection (guard) | 247 collected / `EXPECTED_DB_TEST_COUNT: "247"` | pass (Q6, Q2) |
| Migration head (accepted lineage) | `0024_s7_coverage` (blob `c0f01959bb83db4cb00cbc2bb791e67b7a4b2783`); retired terminal revision `0018_task_e_eligibility_flag` remains in graph | pass (Q4, Q5) |
| `main` head | `58ba693eab9ca00247d7d00be57c3cf749f409ac` | pass (Q3) |
| Hosted state | revision 0021, 152 jobs, extraction off, zero approvals (prior record, §35); 0 deployments for `e715be2…`/`e17b5633…` | deployments pass; DB state **not measured** here (Q8) |

The pin is established only when the S1 fields above are filled from an actual run read-back (run id, URL, tested SHA = `e17b5633…`, both legs green, DB counts 247/247, migration 0024). If S1 fails, the pin does not move to a fix silently: the correction lands as a new SHA, this record is superseded, and Q1–Q6 re-verify against the new candidate.

---

## Gate 0 verdict: **partial** — not passed

Every pin-side question passes (Q1–Q6, Q8 deployment outcome). Gate 0 cannot pass while Q7 is **not measured**. Implementation code remains blocked; schema-free workstreams A–D proceed. (Track B's Gate 0 file labels this same state "blocked" from its prompt's sequencing rule; the underlying evidence is identical — S1 execution not measured, everything else pass.)

**Single remaining blocker:** Uzair dispatches S1 (`s1-postgresql-verification.yml`, `workflow_dispatch`, branch `final-backend-integration` at `e17b5633…`) and both PG16/PG17 legs read back green. That one read-back converts the draft pin record above into the established pin and unblocks Phase 0.

## Skipped / not checked

- `get_commit` per-file stats for `e17b5633…` — **blocked** by tool scope (not in the reviewed read-only set; the write-capable path was not used). File-level change evidence rests on the operator verification's full-tree compare plus my Q2/Q4 content read-backs.
- S1 run listing via GitHub MCP — no such read tool exists; S1 status rests on watch state + evidence absence (Q7).
- Vercel `commandForIgnoringBuildStep` field value — **not measured** (no connector read route); deployment outcome measured instead.
- Direct new-vs-local full tree traversal for `e715be2…` — **not measured** (pre-existing, MCP 429 at preservation time; derived equality recorded in `preservation_result.json`).
- Hosted Supabase read-back (revision, job count, extraction/publication state) — outside this workstream's authorization; prior §35 record cited, labelled not measured here.
- Full test suite re-run — out of scope for Gate 0 verification; collection only (Q6). S4 — out of scope for this prompt's Gate 0.

## Risks

- **S1 has never run the -06 code in CI.** The last green S1 (47836387341) tested `c9fe125…` at guard 239. The 8 net new DB tests and all -06 behaviour changes are not measured in CI at the pin candidate; a red leg is a live possibility and would move the pin to a correction SHA, re-opening Q1–Q6 verification against it.
- **Two-head Alembic graph is a permanent footgun.** Any future tooling that assumes `alembic upgrade head` resolves uniquely will break or, worse, pick the retired 0018 head. Migration 0025 and every later migration in this prompt must carry explicit `down_revision` chaining from 0024 and explicit-revision upgrade/downgrade verification, mirroring S1's assertion pattern.
- **Local HEAD ≠ pin.** repo-integration sits at `42d1d16…` (checkpoint commits atop `15754f5…`). Its `tests/db`, `migrations` and `src` trees are byte-identical to the preserved candidate (verified empty diff), but implementation worktrees must branch from the established pin SHA once S1 passes, not from local HEAD, or checkpoint-only commits will contaminate the preservation diff.
- **Collection identity is fragile in this VM.** The venv editable install points at the old `repo/src` checkout; any future collection or test run that forgets `PYTHONPATH` (or an editable reinstall) will silently measure the wrong tree, as Run 1 in Q6 demonstrated. Phase verification commands must pin the import identity explicitly.

## Evidence index

- This file: `gate0/GATE0_VERIFICATION.md` (+ `gate0/README.md`).
- GitHub read-backs this session: `list_commits` (branch + at-SHA), `list_commits` (main), `get_file_contents` (S1 workflow at `e17b5633…`, blob `3351624a…`; `migrations/versions` listing at `e17b5633…`, 24 files). Raw JSON retained in session scratch (`/tmp/gate0_s1.json`, `/tmp/gate0_mig_remote.json`, `/tmp/gate0_collect.txt`, `/tmp/gate0_collect2.txt`).
- Local: migration chain parse over repo-integration `migrations/versions` (24/24 blobs match remote); collection runs (208+5 errors identity-failed; 247 clean).
- Prior evidence read: `../perf-repair-2026-12-07/track-g/preservation_result.json` (SHA-256 `fcc6e52b…`); `../perf-repair-2026-12-07/preservation-verification-2026-12-08/operator-verification/OPERATOR_VERIFICATION_2026-12-08.md` + `track-g-vercel-deployments.json`; watch state `~/workspace/goals/jobindex-q22-q23-cloud-experiments/hidden_files/operator-s1-guard-watch-2026-12-08/state.json`; Track B corroboration `../distributed-limiter-2026-12-08/gate0/GATE0_VERIFICATION_2026-12-08.md`.
- Nothing else was modified: no code, branch, workflow, database, or hosted state changed by this workstream.
