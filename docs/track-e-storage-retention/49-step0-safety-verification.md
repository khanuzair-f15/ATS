# 49 — STEP 0 Safety Verification: Track E Integration Candidate

- Date: 2026-12-10 (IST), Uzair go-ahead 16:49 IST
- Worktree: `~/workspace/jobindex-q22/repo-integration-candidate`
- Branch: `integration-candidate-2026-12-10` @ `4032085d77e4a8b869b514025eaa901650c515d0`
- Mode: READ-ONLY inspection only. No candidate tests/builds/scripts were run; nothing was modified.
- Skills read first: ponytail, karpathy_guidelines, supabase, supabase_postgres_best_practices, evidence_labelled_engineering_reports, integrated_state_verification.
- Every claim below carries one status word: pass / fail / partial / estimated / not measured / blocked.

## VERDICT: NO-GO

Execution of candidate code must not start until the three exact findings F1–F3 are dispositioned by the coordinator/Uzair. No active hook, filter, binary, symlink or unexpected executable was found on the inspected surfaces (pass, §3), and HEAD/branch/clean-state, pin-absence, harness existence and permission state all read back as expected (pass, §1/§2/§4/§5) — but a GO would overclaim, because:

- **F1 (fail, §1):** `git remote -v` is empty. The task expectation "remote = khanuzair-f15/ATS" does not read back. The common `.git/config` contains only `[core]` + `[user] q27` — no remote, no fetch/push URL. Repo identity is supported only indirectly (local lineage + snapshot-sync record, §1), not by a configured remote.
- **F2 (blocked / not measured, §2–§3):** A platform execution-risk notice fired on the candidate's git output mid-inspection, prohibiting further git/package-manager commands inside the candidate (hooks/filters can run code). Ancestry/tree-diff verification against the pin and against base therefore stopped; content-equivalence of `4032085` to pin `e17b5633` is **not measured** locally (the pin object is absent, as expected), and the full added-executables diff vs base is **not measured**.
- **F3 (partial, §4):** The candidate's DB-test DSN guard exists but is incomplete against the Step 0 protected list: `q26_deployment_125k` and `trackd2_*` are absent from its protected-name set, and its default search DSN points at sibling-cluster port **55432**. Step 1+ must not rely on the candidate guard alone; DSNs must be explicitly pinned to 55436/55437 disposable databases.

Unblock conditions: (a) coordinator confirms the local-only (no-remote) identity basis is accepted for Step 1, or the remote expectation is corrected in writing; (b) Uzair/coordinator explicitly authorizes resuming git-based ancestry/tree-diff checks inside the candidate despite the execution-risk flag, or accepts them as not measured with the plain-file evidence in §2–§3 as the Step 0 basis; (c) Step 1 runbook pins `JOBINDEX_DATABASE_URL`/`JOBINDEX_SEARCH_DATABASE_URL` to 55436/55437 disposable DBs and adds `q26_deployment_125k` + `trackd2_*` to the never-target list enforced outside the candidate guard.

---

## 1. Repo identity — partial

| Check | Status | Read-back evidence |
|---|---|---|
| Worktree path | pass | `~/workspace/jobindex-q22/repo-integration-candidate`; `.git` file → `gitdir: /home/hatch/workspace/jobindex-q22/repo-integration/.git/worktrees/repo-integration-candidate` |
| Main git dir | pass | `~/workspace/jobindex-q22` itself is not a git repo (`fatal: not a git repository`); the common dir is `~/workspace/jobindex-q22/repo-integration/.git` (`git rev-parse --git-common-dir`) |
| Worktree registration | pass | `git worktree list` (from candidate, pre-notice) lists `repo-integration-candidate 4032085 [integration-candidate-2026-12-10]` alongside `repo-integration f1e3c91 [final-backend-integration]` and the B/C/D/E/F track worktrees |
| Branch name | pass | `integration-candidate-2026-12-10` (`git branch --show-current`; worktree `HEAD` file: `ref: refs/heads/integration-candidate-2026-12-10`) |
| HEAD | pass | `4032085d77e4a8b869b514025eaa901650c515d0` — exact match to the task pin; subject "docs: close Track A PERF preservation and S1 CI verification", author q27 <q27@local>, 2026-12-07 20:16:55 +0000 |
| Clean status | pass | `git status --porcelain=v1` empty (exit 0), measured pre-notice |
| Remote = khanuzair-f15/ATS | **fail (F1)** | `git remote -v` empty; plain read of `repo-integration/.git/config` shows only `[core] repositoryformatversion/filemode/bare/logallrefupdates` + `[user] q27` — no `[remote]` section at all |
| Identity corroboration (indirect) | partial | Candidate `README.md` is the JobIndex/ATS README; `~/workspace/jobindex-q22/repo-integration.muse-github-snapshot-sync.json` records `owner: khanuzair-f15, repo: ATS, source_dir: .../repo-integration` (the candidate's common-dir repo). This supports identity but is not a remote read-back |

Note: absence of a remote also means no accidental push/fetch path exists from this worktree; the fail is against the stated expectation, not evidence of a wrong repo. Disposition required (unblock a).

## 2. Pinned ancestry — partial

| Check | Status | Read-back evidence |
|---|---|---|
| Pin object absent locally | pass | `git cat-file -t e17b5633cc5d720f7e91a4737274c40c62271520` → `fatal: git cat-file: could not get object info` (exit 128), as expected. `4032085…` resolves as `commit` |
| S1 guard blob at HEAD | pass | Pre-notice `git ls-tree -r HEAD`: `.github/workflows/s1-postgresql-verification.yml` = blob `bfff8468cf40e57e7783cffe7745ec8e1eb88c1a` — matches the expected candidate guard blob `bfff8468`. Plain read confirms the guard text: `EXPECTED_DB_TEST_COUNT: "239"` with the CI-2026-12-07-01 comment |
| Pin guard blob `3351624a` | not measured | The pin object is absent locally, so the pin-side blob cannot be read back here; `3351624a` is taken from the task statement only |
| `4032085` content-equivalent to pin + A §37 docs | not measured (F2) | Cannot be verified locally: pin absent, and git diff/log inside the candidate was halted by the execution-risk notice. Supporting text evidence only: HEAD subject closes "Track A PERF preservation and S1 CI verification"; candidate `IMPLEMENTATION_CHECKPOINT.md` §37 (line 1192) records "S1 run 47900828363 green at e17b5633…; Track A COMPLETE — PASS". Pre-notice `git log --oneline -5` shows the -06 lineage (42d1d16 §36, 15754f5, 8df19a5 §35, 48326b1) under 4032085 |
| Tracked tree size | pass | `git ls-tree -r HEAD` = 386 entries (pre-notice); on-disk file count 387 = 386 tracked + the `.git` pointer file — consistent, no untracked extras observed |

## 3. Execution-risk flag reason — partial

What was inspected by plain file viewing (no candidate code executed):

| Surface | Status | Read-back evidence |
|---|---|---|
| `core.hooksPath` | pass | Not set in repo config. `git config --get core.hooksPath` returned `/dev/null` sourced from "command line" (runtime injection for the agent's git calls), not from any repo/worktree config file — the on-disk config has no hooksPath |
| Hooks dir (common) | pass | `repo-integration/.git/hooks/` contains only the 14 stock `*.sample` files (applypatch-msg, commit-msg, fsmonitor-watchman, post-update, pre-applypatch, pre-commit, pre-merge-commit, pre-push, pre-rebase, pre-receive, prepare-commit-msg, push-to-checkout, sendemail-validate, update). No active (non-sample) hook |
| Worktree gitdir hooks | pass | No `hooks/` directory under `.git/worktrees/repo-integration-candidate/` (only HEAD, ORIG_HEAD, commondir, gitdir, index, logs) |
| `.git/config` risks | pass | No remotes, no `fsmonitor`, no credential helpers, no `includeIf`/includes, no `extensions.*`, no filter drivers, no `core.sshCommand`/`pager` overrides. Only core + user sections |
| `.gitattributes` filters | pass | Only `text=auto eol=lf`, per-extension `text eol=lf`, and `*.png/jpg/pdf binary`. No `filter=`, `diff=`, `merge=` or `working-tree-encoding` drivers — no smudge/clean execution path |
| Symlinks | pass | `find -type l` in candidate: none. No symlink pointing outside the tree |
| Executable files | pass (on-disk) / not measured (vs base, F2) | `find -type f -perm /111` (excluding `.git`): 0 files. Pre-notice `ls-tree` modes for the first 200 entries were all `100644`. The full "added vs base" executable diff is not measured (git halted) |
| Binaries in tree | pass | No `*.so/*.dll/*.exe/*.bin/*.dylib/*.o/*.a` files found. `certs/prod-ca-2021.crt` is a CA certificate (data, expected repo input) |
| `scripts/` | pass | `scripts/{verify_phase0,verify_cloud,smoke_greenhouse,ingest_greenhouse_once}.py`, `scripts/benchmark/{benchmark_app,config,generate_dataset,profile_search,run_benchmark}.py` + `diagnostic_init.sh`, `sample_load.sh` — all attributable JobIndex repo inputs; none executed |
| Package configs / install scripts | pass | `pyproject.toml`: standard `setuptools.build_meta` backend, `requires = ["setuptools>=69"]`, no custom build hooks/cmdclass visible; deps are the known FastAPI/SQLAlchemy/asyncpg set. No `setup.py`, `setup.cfg`, or `package.json`. `Makefile`: plain up/migrate/test/lint/fmt/clean targets. `tasks.ps1`: Windows task helper (repo input, not run here) |
| `.github/workflows` in tree | pass | Three files: `README.md`, `s1-postgresql-verification.yml` (S1, §2), `s4-search-benchmark.yml` (S4 benchmark; triggers on `s4-search-website` branch/tags + workflow_dispatch diagnostic-10000 default). Present as expected repo inputs; workflows only run on GitHub, and this worktree has no remote to push from |
| Tree vs expected track inputs | partial | Top-level layout (api/, src/jobindex/, migrations/ 0001–0024, tests/{db,connectors,cloud,cli,benchmarks}, docs/, plans/, bench_* evidence dirs, S4 packs, q*.md evidence) matches the sibling track trees `repo-integration`, `repo-ji02-storage`, `repo-ji03-connectors` at high level; nothing unattributable observed. A file-by-file attribution diff vs E/B/C/D/F/A inputs is not measured (git halted, F2) |
| Flag reason itself | partial | No malicious or unexpected execution surface was found on the inspected surfaces. The flag is consistent with a generic execution-risk heuristic over git content (workflows + scripts + sample hooks present). The specific trigger is not measured — the platform notice does not name it |

## 4. Test DB isolation — partial

| Check | Status | Read-back evidence |
|---|---|---|
| pg16-fresh harness exists | pass | `~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/harness/pg16-fresh` exists; `PG_VERSION` = 16; `postmaster.opts`: port **55436**, socket dir `/tmp/tracke-pg16-run`, `listen_addresses=127.0.0.1` |
| pg17-fresh harness exists | pass | Same harness dir `pg17-fresh`; `PG_VERSION` = 17; `postmaster.opts`: port **55437**, socket dir `/tmp/tracke-pg17-run`, `listen_addresses=127.0.0.1` |
| Clusters running? | pass (stopped, as expected) | No `postmaster.pid` in either dir; socket dirs absent; `ss -ltn` shows nothing on 55436/55437. Clusters are stopped and must be started deliberately by Step 1 |
| Sibling clusters 55432/55433/55434/55440/55441 | pass (never-write; not listening) | None of 55432/33/34/40/41 appear in `ss -ltn`. Listening PG ports are other tracks' live work (55492, 55506, 55507, 55551) — Step 1+ must not disturb them; timing results under this contention would be partial |
| Protected DBs never targets | partial (F3) | Candidate guard (below) protects `jobindex`, `jobindex_benchmark_disposable`, `postgres`, `template0/1`. It does **not** list `q26_deployment_125k` or `trackd2_*` (grep of candidate `tests/` for both names: no hits). Those remain never-targets by Step 0 rule and must be enforced by Step 1 DSN pinning, not by the candidate guard |
| Candidate conftest DSN guards exist | pass (exist) / partial (coverage, F3) | `tests/db/conftest.py` `_assert_safe_test_dsn`: rejects non-loopback hosts (only 127.0.0.1/::1/localhost) and protected names above; applied to both `JOBINDEX_DATABASE_URL` and the search DSN before engine creation. `tests/conftest.py` autouse `no_network` blocks non-localhost sockets for non-`db` tests. Gap: default search DSN is `postgresql+asyncpg://search_reader:…@127.0.0.1:55432/jobindex_test_disposable` — sibling port 55432; if Step 1 does not override it, search-path tests would read from a never-write sibling cluster |

## 5. Platform permission — pass

| Check | Status | Read-back evidence |
|---|---|---|
| Pending permission cards | pass | `permissions.list_pending` → `pending_approvals: []`, `remaining_count: 0`. No card relevant to this worktree (or any work) is pending. Nothing was approved by this inspection |

---

## What was not done (silence is not coverage)

- No candidate code was executed: no tests, builds, scripts, imports, or package installs. Status: pass (constraint held).
- Git-based ancestry diff vs pin `e17b5633`, full tree diff vs base, and file-by-file attribution vs E/B/C/D/F/A inputs: **not measured** (F2 — execution-risk halt + pin absent).
- Remote-side identity (GitHub read-back of khanuzair-f15/ATS): **not measured** in this step; no remote is configured locally (F1).
- Hosted Supabase / production state: **not measured** (out of Step 0 scope; no hosted access attempted).
- DB contents of harness clusters: **not measured** (clusters stopped; no connection attempted).

## Next action

Coordinator/Uzair disposition of F1–F3 (unblock conditions a–c in the verdict). On disposition, Step 1 proceeds only with DSNs pinned to 55436/55437 disposable databases, `q26_deployment_125k` + `trackd2_*` + ports 55432/33/34/40/41 as never-targets, and contention from live sibling clusters (55492/55506/55507/55551) recorded beside any timing result.

Skipped/not checked: pin-side blob and content-equivalence (not measured, F2); full added-executables diff vs base (not measured, F2). Risk the reader must know: the candidate guard alone does not protect `q26_deployment_125k`/`trackd2_*` and defaults the search DSN to sibling port 55432 (F3).
