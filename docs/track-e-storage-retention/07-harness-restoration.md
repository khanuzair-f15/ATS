# S8 — Disposable PostgreSQL harness restoration (Track E)

**Prompt:** JI-PROMPT-2026-12-08-02 (approved as amended, Option A) — authorized preparation only. Gate 0 remains **partial**; this workstream wrote no implementation code, authored no migration, and wrote to no pre-existing database.
**Date:** 2026-12-08 01:23 IST (2026-12-07 19:53 UTC, VM clock).
**Finding resolved:** workstream D `CODEBASE_MAP.md` §4 — "Disposable PG16 harness runnable: **blocked** (PG binaries absent, server not listening; data dirs persist)".
**Status words:** pass / fail / partial / estimated / not measured / blocked.

## Verdict summary

| Question | Verdict |
|---|---|
| PG16 binaries available in current VM | **pass** — already restored (see §1; D's finding superseded by concurrent sibling-track restoration) |
| Fresh disposable PG16 cluster initialized, started, verified, stopped | **pass** |
| Fresh cluster free of pre-existing/protected databases | **pass** — only `postgres`, `template0`, `template1`; protected-name count 0 |
| Probe database create/drop on fresh cluster | **pass** — `jobindex_retention_disposable_probe` created, connected, dropped |
| Repo DB-test collection against harness environment | **pass** — 247 collected / 0 errors (collect-only; suite not run) |
| Existing clusters/databases touched by this workstream | **pass** (none touched — no connection made to any pre-existing database) |
| DB test suite execution | **not measured** — waits for Gate 0 pin + Phase 0, per task |

**Harness verdict: pass.** A fresh, isolated PG16.15 cluster is ready for Phase 0 to start on demand; it is left **stopped**.

## 1. Inventory (read-only, before any change)

Measured 2026-12-08 01:21–01:23 IST:

- OS: Ubuntu 24.04.5 LTS (noble); executing user root; `postgres` user exists (uid 103).
- `/usr/lib/postgresql/` **exists** — superseding D's §4 finding. `postgresql-16` installed: **16.15-0ubuntu0.24.04.1** (apt candidate = installed; no install was needed by this workstream). Binaries: `/usr/lib/postgresql/16/bin/{postgres,psql,initdb,pg_ctl}` all report 16.15. Sibling tracks restored the binaries between D's mapping and this workstream; this workstream performed **no package installation**.
- Existing data dirs persist and are untouched: `~/workspace/jobindex-q22/pg16-data` (`PG_VERSION` 16) and `pg17-data` (17), owned by `postgres`. This workstream did not start a server on them and did not connect to any database in them.
- Running servers at inventory (sibling tracks, left alone): PG16 on 127.0.0.1:55432 (`pg16-data`, Track B gate3 activity), 55433 (`/tmp/trackf-killswitch-pg16`), 55434 (`/tmp/trackf-schema-pg16`), 55440/55441 (`/tmp/ji08pg16gate1a`, `/tmp/trackc-w1-pg`). Listening ports measured: 55432, 55433, 55434, 55440, 55441.
- **Port deviation:** the task specified 55433; that port was already occupied by Track F's kill-switch cluster. This harness uses **55436**, verified free before start and released after stop. Recorded here so Phase 0 uses 55436, not 55433.
- Repo: `~/workspace/jobindex-q22/repo-integration` at `42d1d16`, working tree clean; venv Python 3.12.3, pytest 9.2.0.
- Harness target dir did not exist before this workstream.

## 2. Fresh cluster — exact commands executed

```bash
H=~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/harness
mkdir -p "$H/pg16-fresh"
chown -R postgres:postgres "$H"; chmod 700 "$H/pg16-fresh"
# Traverse-only access for the postgres user on the three parent evidence dirs
# (they were 0770 root; setfacl unavailable, acl package not in apt lists):
chmod o+x ~/workspace/jobindex-q22/integration \
          ~/workspace/jobindex-q22/integration/evidence \
          ~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08
runuser -u postgres -- /usr/lib/postgresql/16/bin/initdb -D "$H/pg16-fresh" \
  -U postgres --auth-local=trust --auth-host=trust -E UTF8 --no-instructions
mkdir -p /tmp/tracke-pg16-run; chown postgres:postgres /tmp/tracke-pg16-run; chmod 700 /tmp/tracke-pg16-run
runuser -u postgres -- /usr/lib/postgresql/16/bin/pg_ctl -D "$H/pg16-fresh" \
  -l "$H/pg16-fresh.log" -o "-p 55436 -h 127.0.0.1 -k /tmp/tracke-pg16-run" -w start
```

Notes on the two failures encountered and fixed (recorded, not hidden):

1. First `initdb` failed `Permission denied`: parent evidence dirs are `0770 root:root`, so the `postgres` user could not traverse. Fixed with traverse-only `o+x` on the three parent dirs (no read/list grant; the data dir itself is `0700 postgres`). If stricter ACL tooling becomes available, replace `o+x` with a named-user ACL.
2. First `pg_ctl start` failed: Unix socket path under the harness dir exceeded the 107-byte limit. Fixed by placing the socket in `/tmp/tracke-pg16-run` (TCP on 127.0.0.1:55436 is the connection path Phase 0 should use; the socket dir is incidental).

Auth: trust for local + host, but the server listens **only** on 127.0.0.1 (`-h 127.0.0.1`, verified `listen_addresses = 127.0.0.1`), so trust is loopback-only in effect. Superuser role: `postgres` only (plus built-in `pg_*` roles; verified via `pg_roles`).

## 3. Verification evidence (fresh cluster only)

All commands: `/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 55436 -U postgres -d postgres -Atc …`

| Check | Result | Verdict |
|---|---|---|
| `pg_isready -h 127.0.0.1 -p 55436` | accepting connections | pass |
| `select version()` | PostgreSQL 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1) | pass |
| `select 1` | 1 | pass |
| `select datname from pg_database` | `postgres`, `template0`, `template1` only | pass |
| Protected-name count (`q26_deployment_125k`, `jobindex_benchmark_disposable`, `trackd2%`) | 0 | pass |
| `create database jobindex_retention_disposable_probe` | CREATE DATABASE; `current_database()` = probe name | pass |
| DB list with probe | probe + 3 built-ins | pass |
| `drop database jobindex_retention_disposable_probe` | DROP DATABASE; list back to 3 built-ins | pass |
| `show listen_addresses / port / data_directory` | 127.0.0.1 / 55436 / `…/harness/pg16-fresh` | pass |
| Stop (`pg_ctl -m fast -w stop`) | server stopped; `pg_isready` exit 2 (no response); 55432 sibling cluster still listening, untouched | pass |

Data dir after stop: 39 MB, `PG_VERSION` 16. Artifacts: `harness/pg16-fresh/` (cluster), `harness/pg16-fresh.log` (server log, includes the two recorded failures above).

## 4. Repo collection check (no DB writes, suite not run)

```bash
cd ~/workspace/jobindex-q22/repo-integration
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u all_proxy -u ALL_PROXY \
  NO_PROXY=localhost,127.0.0.1 PYTHONPATH=$PWD/src:$PWD \
  ~/workspace/jobindex-q22/venv/bin/python -m pytest tests/db --collect-only -q
```

Result: **247 tests collected in 11.77s, 0 errors** — **pass**, matching the expected 247 (S1 guard value after operator patch `e17b5633`). Working tree still clean (`42d1d16`) after collection. The DB suite itself was **not** run: it requires a migration-built target DB and waits for the Gate 0 pin + Phase 0 anatomy, per task and prompt Phase 0.

## 5. Phase 0 operating instructions

Start (recreate the socket dir first — `/tmp` does not persist across VM replacement; if the VM was replaced, also re-check binaries per §1):

```bash
H=~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/harness
mkdir -p /tmp/tracke-pg16-run; chown postgres:postgres /tmp/tracke-pg16-run; chmod 700 /tmp/tracke-pg16-run
runuser -u postgres -- /usr/lib/postgresql/16/bin/pg_ctl -D "$H/pg16-fresh" \
  -l "$H/pg16-fresh.log" -o "-p 55436 -h 127.0.0.1 -k /tmp/tracke-pg16-run" -w start
/usr/lib/postgresql/16/bin/pg_isready -h 127.0.0.1 -p 55436
```

Stop: `runuser -u postgres -- /usr/lib/postgresql/16/bin/pg_ctl -D "$H/pg16-fresh" -m fast -w stop`

DSN shape for Phase 0 disposable work (create the phase database first; never reuse a name across phases):

```
postgresql+asyncpg://postgres@127.0.0.1:55436/<fresh_phase_db_name>
```

Phase 0 must still: pin the Gate 0 baseline (post-operator SHA with fresh S1 PG16/17 green — **blocked/not measured** at this writing), create a fresh phase database on this cluster, migration-build it to the pinned head with explicit revision selection, and re-run the storage anatomy before sizing anything. This harness removes the environment blocker only; it does not advance Gate 0.

## 6. Safety rules (binding for all -02 disposable work)

1. **Fresh names per phase:** every phase/experiment gets a new database name on this cluster (e.g. `jobindex_retention_disposable_<phase>`); never reuse a name that held different data.
2. **Protected set — never write targets:** `q26_deployment_125k`, `jobindex_benchmark_disposable`, any `trackd2_*`, plus conftest's set (`jobindex`, `postgres`, templates). These live (if anywhere) on the 55432 cluster, which -02 work must not connect to for writes. D §5 risk 2 stands: `q26_deployment_125k` is not yet in conftest's protected set — Phase 0/1 change set adds it.
3. **Explicit target-identity check before any DELETE/DROP:** print `current_database()`, `show data_directory`, and `show port` in the same session and compare against the intended fresh name + `…/harness/pg16-fresh` + 55436 before the destructive statement; abort on any mismatch (prompt fail-closed rule).
4. **Loopback only:** never start this cluster on a non-loopback address; trust auth is acceptable only because binding is 127.0.0.1.
5. **Clone discipline:** clone-from-template measurement runs (D2 pattern) require a template source; this fresh cluster has none — Phase 1/2 measurement clones need either a regenerated dataset on this cluster or a separately approved read of the 55432 cluster. Do not improvise a connection to 55432 under this workstream's authority.
6. **Leave stopped:** the cluster is left stopped; start it only for a named phase run and stop it after.

## 7. What this workstream did not do

- Did not install packages (binaries were already present; `acl` install attempt failed — package not locatable — and was abandoned in favour of traverse-only `chmod o+x`, recorded in §2).
- Did not start, stop, or connect to the 55432/55433/55434/55440/55441 sibling clusters; did not list their databases (their contents remain **not measured** by this workstream; D2's 2026-12-07 record stands).
- Did not run the DB test suite, migrations, Ruff, or Mypy.
- Did not modify repo code, tests, or any file outside `harness/` and this report.
- PG17 harness: **not measured** / out of scope (S8 specified PG16; `pg17-data` untouched).
