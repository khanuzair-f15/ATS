# S9 — Disposable PostgreSQL 17 harness preparation (Track E)

**Prompt:** JI-PROMPT-2026-12-08-02 (approved as amended, Option A) — authorized preparation only. This workstream wrote no implementation code, authored no migration, and wrote to no pre-existing database. Gate 0 status is Track A / coordinator-owned; this workstream neither re-measures nor advances it, and Phases 2/4 still wait for the Gate 0 pin verification before any parity run.
**Date:** 2026-12-08 01:25–01:35 IST (2026-12-07 19:55–20:05 UTC, VM clock).
**Purpose:** PG17 parity is required at E Phases 2/4 (upgrade/downgrade/parity on PG16+PG17). S8 (`07-harness-restoration.md`, **pass**) restored the fresh PG16 cluster on port 55436, left stopped. S9 mirrors S8's safety discipline for PG17.
**Status words:** pass / fail / partial / estimated / not measured / blocked.

## Verdict summary

| Question | Verdict |
|---|---|
| PG17 binaries available in current VM | **pass** — absent at inventory; installed via PGDG package route (§1) |
| Fresh disposable PG17 cluster initialized, started, verified, stopped | **pass** |
| Fresh cluster free of pre-existing/protected databases | **pass** — only `postgres`, `template0`, `template1`; protected-name count 0 |
| Probe database create/connect/drop on fresh cluster | **pass** — `jobindex_retention_disposable_probe17` created, connected, dropped |
| Repo DB-test collection against harness environment | **pass** — 247 collected / 0 errors (collect-only; suite not run) |
| Existing clusters/databases touched by this workstream | **pass** (none touched — no server started on `pg17-data`, no connection made to any pre-existing database) |
| DB test suite / migration parity execution on PG17 | **not measured** — waits for Gate 0 pin + Phases 2/4, per task |

**Harness verdict: pass.** A fresh, isolated PG17.12 cluster is ready for Phase 2/4 parity work to start on demand alongside PG16; it is left **stopped**.

## 1. Inventory and package installation (read-only first, then install)

Measured 2026-12-08 01:25–01:33 IST:

- `/usr/lib/postgresql/` contained **only `16`** at inventory (16.15-0ubuntu0.24.04.1, from S8's restoration). `/usr/lib/postgresql/17/bin` did not exist — PG17 binaries **absent** at inventory.
- Existing data dirs persist and are untouched: `~/workspace/jobindex-q22/pg17-data` (`PG_VERSION` 17, owned by `postgres`) and `pg16-data` (16). This workstream did not start a server on `pg17-data` and did not connect to any database in it; only its directory listing and `PG_VERSION` file were read.
- Running servers at inventory (sibling tracks, left alone): PG16 on 127.0.0.1:55432 (`pg16-data`), 55433 (`/tmp/trackf-killswitch-pg16`), 55434 (`/tmp/trackf-schema-pg16`), 55440 (`/tmp/ji08pg16gate1a`), 55441 (`/tmp/trackc-w1-pg`). S8's fresh PG16 cluster (55436) was stopped, as S8 left it. **Port 55437 verified free** (`ss -ltn` no listener) before use — the suggested port, no deviation.
- Package route: the PGDG apt source was already configured (`/etc/apt/sources.list.d/pgdg.list`, `noble-pgdg main`) but its package lists were not yet populated, so `postgresql-17` had no candidate at first check. The VM boot os-intent replay held the apt lists lock (`apt-get update`, pid 863, ~14 min elapsed); this workstream waited for it rather than forcing the lock. After the replay and a sibling track's PGDG list refresh, candidate **17.12-1.pgdg24.04+1** resolved.
- Install executed (the only system change by this workstream):

```bash
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  -o DPkg::Lock::Timeout=180 postgresql-17
```

Result: `postgresql-17` + `postgresql-client-17` 17.12-1.pgdg24.04+1 and `libllvm19` installed; `libpq5` upgraded 16.15-0ubuntu0.24.04.1 → 19.0-2.pgdg24.04+1 (recorded side effect of the PGDG route; PG16 server binaries unaffected and still 16.15). `invoke-rc.d: policy-rc.d denied execution of start` — no service was started. `pg_lsclusters` after install shows only the pre-existing `16 main` system cluster (down, untouched); **no auto-created 17 system cluster exists**, so the only PG17 cluster this workstream uses is the fresh workspace cluster in §2. Binaries verified: `/usr/lib/postgresql/17/bin/postgres --version` → `postgres (PostgreSQL) 17.12 (Ubuntu 17.12-1.pgdg24.04+1)`.

Persistence caveat (mirrors S8): `/usr/lib/postgresql/17` lives outside `~`; if the VM is replaced, re-check the binaries per this section and reinstall `postgresql-17` via PGDG if absent. The data dir in §2 is under `~/workspace` and persists.

## 2. Fresh cluster — exact commands executed

```bash
H=~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/harness
mkdir -p "$H/pg17-fresh"
chown postgres:postgres "$H/pg17-fresh"; chmod 700 "$H/pg17-fresh"
# Parent evidence dirs already carry S8's traverse-only o+x (verified, not re-applied)
runuser -u postgres -- /usr/lib/postgresql/17/bin/initdb -D "$H/pg17-fresh" \
  -U postgres --auth-local=trust --auth-host=trust -E UTF8 --no-instructions
mkdir -p /tmp/tracke-pg17-run; chown postgres:postgres /tmp/tracke-pg17-run; chmod 700 /tmp/tracke-pg17-run
runuser -u postgres -- /usr/lib/postgresql/17/bin/pg_ctl -D "$H/pg17-fresh" \
  -l "$H/pg17-fresh.log" -o "-p 55437 -h 127.0.0.1 -k /tmp/tracke-pg17-run" -w start
```

Notes:

1. No failures on first attempt: S8's two fixes were applied from the start — traverse-only `o+x` on the three parent evidence dirs was already in place (verified `drwxrwx--x`), and the Unix socket was placed in the short `/tmp/tracke-pg17-run` dir (107-byte socket-path limit lesson from S8). The harness dir itself is `postgres`-owned from S8.
2. Auth: trust for local + host, but the server listens **only** on 127.0.0.1 (`-h 127.0.0.1`, verified `listen_addresses = 127.0.0.1`), so trust is loopback-only in effect. Superuser role: `postgres` only (plus built-in `pg_*` roles; verified via `pg_roles`).

## 3. Verification evidence (fresh cluster only)

All commands: `/usr/lib/postgresql/17/bin/psql -h 127.0.0.1 -p 55437 -U postgres -d postgres -Atc …`

| Check | Result | Verdict |
|---|---|---|
| `pg_isready -h 127.0.0.1 -p 55437` | accepting connections | pass |
| `select version()` | PostgreSQL 17.12 (Ubuntu 17.12-1.pgdg24.04+1) | pass |
| `select 1` | 1 | pass |
| `select datname from pg_database` | `postgres`, `template0`, `template1` only | pass |
| Protected-name count (`q26_deployment_125k`, `jobindex_benchmark_disposable`, `trackd2%`) | 0 | pass |
| `create database jobindex_retention_disposable_probe17` | CREATE DATABASE; `current_database()` = probe name, `select 1` ok | pass |
| DB list with probe | probe + 3 built-ins | pass |
| `drop database jobindex_retention_disposable_probe17` | DROP DATABASE; list back to 3 built-ins | pass |
| `show listen_addresses / port / data_directory / server_version` | 127.0.0.1 / 55437 / `…/harness/pg17-fresh` / 17.12 | pass |
| Stop (`pg_ctl -m fast -w stop`) | server stopped; `pg_isready` exit 2 (no response); sibling clusters 55432/55433/55434/55440/55441 still listening, untouched | pass |

Data dir after stop: 39 MB, `PG_VERSION` 17. Artifacts: `harness/pg17-fresh/` (cluster), `harness/pg17-fresh.log` (server log).

## 4. Repo collection check (no DB writes, suite not run)

```bash
cd ~/workspace/jobindex-q22/repo-integration
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u all_proxy -u ALL_PROXY \
  NO_PROXY=localhost,127.0.0.1 PYTHONPATH=$PWD/src:$PWD \
  ~/workspace/jobindex-q22/venv/bin/python -m pytest tests/db --collect-only -q
```

Result: **247 tests collected in 10.78s, 0 errors** — **pass**, matching the expected 247 (S1 guard value). Collection is **version-independent** (it imports test modules; it does not connect to PG16 or PG17), so this result evidences the harness/repo environment only, not PG17 test compatibility — that remains **not measured** until a Phase 2/4 suite run against a migration-built PG17 database. Repo HEAD `42d1d16`; `tests/` and `src/` clean before and after collection (the working tree's two modified files, `IMPLEMENTATION_CHECKPOINT.md` and `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`, are sibling-track edits, not this workstream's, and do not affect collection). The DB suite itself was **not** run, per task.

## 5. Phase 2/4 operating instructions (PG16 + PG17 side by side)

Start PG17 (recreate the socket dir first — `/tmp` does not persist across VM replacement; if the VM was replaced, also re-check binaries per §1):

```bash
H=~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/harness
mkdir -p /tmp/tracke-pg17-run; chown postgres:postgres /tmp/tracke-pg17-run; chmod 700 /tmp/tracke-pg17-run
runuser -u postgres -- /usr/lib/postgresql/17/bin/pg_ctl -D "$H/pg17-fresh" \
  -l "$H/pg17-fresh.log" -o "-p 55437 -h 127.0.0.1 -k /tmp/tracke-pg17-run" -w start
/usr/lib/postgresql/17/bin/pg_isready -h 127.0.0.1 -p 55437
```

Stop: `runuser -u postgres -- /usr/lib/postgresql/17/bin/pg_ctl -D "$H/pg17-fresh" -m fast -w stop`

Side-by-side parity layout for Phases 2/4:

| | PG16 (S8) | PG17 (S9) |
|---|---|---|
| Binaries | `/usr/lib/postgresql/16/bin` (16.15) | `/usr/lib/postgresql/17/bin` (17.12) |
| Data dir | `…/harness/pg16-fresh` | `…/harness/pg17-fresh` |
| Port (127.0.0.1) | 55436 | 55437 |
| Socket dir | `/tmp/tracke-pg16-run` | `/tmp/tracke-pg17-run` |
| DSN shape | `postgresql+asyncpg://postgres@127.0.0.1:55436/<fresh_phase_db_name>` | `postgresql+asyncpg://postgres@127.0.0.1:55437/<fresh_phase_db_name>` |

Parity-run discipline: start both clusters; create a fresh phase database on **each** (suffix the name per version, e.g. `jobindex_retention_disposable_p2_pg16` / `…_pg17`, so a DSN mix-up is visible in `current_database()`); migration-build each to the same explicitly selected revision on the pinned head; run upgrade/downgrade/re-upgrade plus definition-level parity on each version; compare results across versions before claiming parity. The two clusters share no data directory, port, or socket dir, so a run against one cannot write to the other. Stop both after the phase run.

## 6. Safety rules (binding for all -02 disposable work, extends S8 §6)

1. **Fresh names per phase:** every phase/experiment gets a new database name on the target cluster (e.g. `jobindex_retention_disposable_<phase>_pg17`); never reuse a name that held different data.
2. **Protected set — never write targets:** `q26_deployment_125k`, `jobindex_benchmark_disposable`, any `trackd2_*`, plus conftest's set (`jobindex`, `postgres`, templates). None exist on this fresh cluster (count 0, §3); they live (if anywhere) on the 55432 cluster, which -02 work must not connect to for writes. The pre-existing `pg17-data` cluster is likewise never a target: do not start a server on it under -02 authority.
3. **Explicit target-identity check before any DELETE/DROP:** print `current_database()`, `show data_directory`, `show port`, and `show server_version` in the same session and compare against the intended fresh name + `…/harness/pg17-fresh` + 55437 + 17.x before the destructive statement; abort on any mismatch (prompt fail-closed rule). The `server_version` term is what distinguishes a PG17 target from the PG16 cluster on 55436.
4. **Loopback only:** never start this cluster on a non-loopback address; trust auth is acceptable only because binding is 127.0.0.1.
5. **No cross-version shortcuts:** a PG16 result never substitutes for the PG17 leg (or vice versa); each parity claim needs its own measured run on the named version. Collection counts (247) are version-independent and prove nothing about either version's suite outcome.
6. **Leave stopped:** the cluster is left stopped; start it only for a named phase run and stop it after.

## 7. What this workstream did not do

- Did not start, stop, or connect to the 55432/55433/55434/55440/55441 sibling clusters or S8's stopped 55436 cluster; did not list their databases (their contents remain **not measured** by this workstream).
- Did not start a server on `pg17-data` or connect to any pre-existing database; the fresh cluster's database list was the only one enumerated.
- Did not run the DB test suite, migrations, Ruff, or Mypy; PG17 suite/parity outcomes are **not measured**.
- Did not modify repo code or tests, and wrote no file outside `harness/` and this report. System changes were limited to the §1 package install (`postgresql-17`, `postgresql-client-17`, `libllvm19`, `libpq5` upgrade) and the `/tmp/tracke-pg17-run` socket dir.
- Did not re-measure or advance Gate 0; Phase 2/4 parity runs still require the Gate 0 pin verification and their phase gates.
