# PostgreSQL verification

The S1 workflow starts disposable PostgreSQL 16, applies migrations, provisions the column-restricted search reader and runs the offline suite. The database gate compares collection with the expected count, runs every database test twice, rejects skips and compares durable table snapshots. The persistence benchmark and migration reversal checks run separately. Use the existing pull-request or manual workflow after review. All credentials in this procedure belong to the disposable service.

## Change history

- 2026-11-28 (S4-C2.1) — The expected collection is 168 cases. Search can read platform keys/names, approved source identity fields and job cluster membership. CI checks denial of private source configuration.

## S4-D Search Performance Benchmark

`.github/workflows/s4-search-benchmark.yml` runs the S4-D search performance benchmark against a disposable PostgreSQL 16 service container.

### Trigger

Path-matched pushes to `s4-search-website` run smoke only. Creating the exact lightweight tag `s4-d11-diagnostics-v1` runs two independent jobs on its commit, with seed `20261128` and separate PostgreSQL services and artifacts. Other tags do not match. Deleting the tag skips the job. To repeat a failed diagnostic on the same SHA, rerun the existing Actions run.

After commit review and separate push approval, publish the reviewed branch commit first. With PowerShell in the worktree:

```powershell
if ((git branch --show-current) -ne 's4-search-website') { throw 'Wrong branch' }
$sha = (git rev-parse --verify HEAD).Trim()
$remote = git ls-remote --exit-code origin refs/heads/s4-search-website
if ($LASTEXITCODE -ne 0 -or ($remote -split '\s+')[0] -ne $sha) { throw 'Publish the reviewed branch SHA first' }
$tagRef = 'refs/tags/s4-d11-diagnostics-v1'
git ls-remote --exit-code origin $tagRef
if ($LASTEXITCODE -ne 2) { throw 'Tag exists or remote check failed' }
git push origin "${sha}:$tagRef"
```

Check the run SHA, both diagnostic job names and both size-labelled non-acceptance artifacts. The tag uses the pushed workflow revision even when main lacks its file. Manual dispatch offers one size or `full`, plus a seed. For eventual full acceptance, use an explicit dispatch at a reviewed ref once dispatch is available. No push selects full. The default dispatch choice is the 10k diagnostic.

Before committing, validate every embedded run block with the installed Git for Windows Bash. From the repository root run this in PowerShell with Python and PyYAML available:

```powershell
@'
from pathlib import Path
import os, subprocess, yaml
bash = Path(os.environ["ProgramFiles"]) / "Git/bin/bash.exe"
flow = yaml.safe_load(Path(".github/workflows/s4-search-benchmark.yml").read_bytes())
blocks = [(s["name"], s["run"]) for j in flow["jobs"].values() for s in j["steps"] if "run" in s]
blocks.append(("sample_load.sh", Path("scripts/benchmark/sample_load.sh").read_text()))
for name, body in blocks:
    body = body.replace("${{ env.JOBINDEX_SEARCH_CURSOR_SECRET }}", "ci_test_value")
    body = body.replace("${{ job.status }}", "success")
    assert "${{" not in body, name
    subprocess.run([str(bash), "--noprofile", "--norc", "-n"], input=body.encode(), check=True)
print(f"Git Bash syntax OK for {len(blocks)} inputs")
'@ | python -
if ($LASTEXITCODE -ne 0) { throw 'Git Bash validation failed' }
```

### Safety

- Explicit disposable database name (`BENCHMARK_DB`, e.g.
  `jobindex_benchmark_disposable`), created fresh on loopback before seeding.
- PostgreSQL 16 client and server verified.
- `JOBINDEX_BENCHMARK_DATABASE=disposable` fail-closed marker; external and
  Supabase hosts rejected; no existing job inventory allowed before seeding.
- Separate write (jobindex admin) and restricted read (search_reader)
  credentials; search role is column-restricted (no `source.config` or private
  columns). No production secrets are used.
- Fresh migration-applied schema (`alembic upgrade 0024_s7_coverage`); migration head,
  required tables, the 78-platform registry and zero pre-seed job inventory are
  verified before seeding. An isolated smoke dataset is loaded into a separate
  disposable database; the full 500,000-record dataset is loaded only into the
  fresh main disposable database.

- 2026-11-29 (S4-D.4) — Corrected benchmark CI ordering so migrations and all
  setup checks run before the pre-seed inventory assertion. Resolved every
  step-level database URL with `env.BENCHMARK_DB` instead of relying on shell
  expansion inside YAML `env` declarations. Added explicit restricted-role
  permission verification and setup diagnostics that are uploaded even when
  setup fails before dataset generation.
- 2026-11-29 (S4-D.5) — Switched benchmark dataset generation and runner commands
  to module execution (`python -m scripts.benchmark.*`) and corrected diagnostic
  SQL column names (`version_num`, `table_name`).
- 2026-11-29 (S4-D.6) — Added an isolated 2,000-record smoke gate before full
  seeding: migrations, restricted role, dataset counts/eligibility, `/readyz`,
  all four public `/v1` endpoints, 17 workload validators, query plans, and all
  result artifacts. Diagnostics now record the failing stage and redacted config,
  exception signatures, and partial result files; API shutdown and artifact
  upload run on failure. Logged generation/benchmark commands now propagate
  pipeline failures. Removed the unused manual concurrency-level input.
- 2026-11-29 (S4-D.7) — Repaired the smoke dataset generator runtime failure
  (`ValueError: too many values to unpack`) by fixing the shared weighted
  selection contract and its call sites. A local offline regression now executes
  the full 2,000-record smoke path with PostgreSQL I/O mocked and verifies record
  construction, distribution reconciliation, and positive controls before any
  CI rerun. Live PostgreSQL constraint/COPY execution remains a pending CI gate.
- 2026-11-29 (S4-D.8) — Removed the redundant inline `JOBINDEX_USER_AGENT=...`
  assignment from both API startup commands. Its value contains parentheses
  (`(+https://...)`); unquoted expansion made Bash fail with
  `syntax error near unexpected token '('`, while the step-level `env:` already
  supplies the variable. All 19 embedded `run:` blocks were extracted with
  GitHub expressions replaced by representative values and checked with real
  Git for Windows Bash 5.3.15 via `bash -n`; every block passed. Startup,
  timeout, PID capture, endpoint probes, cleanup, and redacted diagnostics were
  also exercised locally with stubbed `uvicorn`/`curl`/`pkill`, no database.
- 2026-11-29 (S4-D.10) — Routine database gate expected count raised from 171
  to 172 for the real PostgreSQL benchmark-generator flush-boundary regression.

### Outputs and failure handling

Artifacts are uploaded even when the benchmark acceptance fails (`if: always()`):
redacted setup diagnostics, generation/benchmark/API logs, smoke and full
dataset-distribution JSON, benchmark-results JSON/CSV, query plans, and the
human-readable benchmark report. Fatally aborted measurements leave a
`status: "partial"` JSON/CSV/report with redacted exception diagnostics for CI
upload. The workflow has a bounded 60-minute timeout and fails on broken smoke
functionality, missing artifacts, full-scale p95 regressions, or unexpected
errors. Results are not fabricated; actual PostgreSQL execution remains pending
CI (no local PostgreSQL 16 / Docker on this Windows development machine).

- 2026-11-29 (S4-D.11) — Push runs smoke only. Manual modes diagnostic-10000 and diagnostic-50000 collect non-acceptance evidence under a 25-minute generator cutoff, followed by restricted smoke search profiling. Download the early smoke artifact and the size-labelled diagnostic artifact even if generation times out. Manual full mode alone runs acceptance with 500,000 jobs, 17 workloads, concurrency 1 and 8, and the original sample and latency gates.

- 2026-11-29 (S4-D.11 trigger review) — Added a one-time diagnostic tag, same-SHA matrix jobs and distinct artifact names. Branch push filters and full dispatch authorization are preserved.

- 2026-11-29 (S4-D.12) — Phase 1 diagnostic infrastructure repair: added `scripts/benchmark/diagnostic_init.sh` for common sampler/generator/profiler initialization; fixed `sample_load.sh` to require `DIAGNOSTIC_ROOT`; added signal handlers to `generate_dataset.py` for partial evidence preservation; updated CI workflow to source `diagnostic_init.sh` in diagnostic steps; full benchmark only on explicit `workflow_dispatch`; branch pushes run smoke-only; added `shellcheck` and `actionlint` validation steps; added regression test for p95 acceptance threshold and workload validator coverage.
- 2026-11-29 (S4-D.12.1) — Fixed actionlint installation: corrected download script filename from `download_actionlint.bash` to `download-actionlint.bash`; added `curl -fsSL` for fail-fast on HTTP errors; added version verification step; validated locally with Git Bash syntax check.
- 2026-11-29 (S4-D.12.1) — Pinned actionlint installer and executable to v1.7.12 release: installer URL uses `v1.7.12` tag (not `main`); explicit version argument to installer; `set -euo pipefail` for fail-fast; actionlint runs in CI via `download-actionlint.bash` and validates `.github/workflows/s4-search-benchmark.yml`; not installed or rerun locally on this Windows development machine.
