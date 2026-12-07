# Simulation — disposable end-to-end proof of the hosted-schema pack

**Evidence class: simulated.** Everything in this folder ran against a
local disposable PostgreSQL 16.15 cluster (`/tmp/trackf-schema-pg16`,
port 55434). A simulation pass is never hosted acceptance; it proves
the pack's mechanics (preflight stops, dump/restore/migrate/verify
sequence, rollback routes) before any operator run.

## Final run

- Run ID: `20261207200402-ce5dffa7`
- Status: **pass** — 15/15 stages, 422 contract checks pass / 0 fail
  (`logs/results.json`).
- Deliberate failures, all stopped as required: F1 wrong target
  revision (preflight vs 0021 baseline: 17 expected check failures),
  F2 corrupted archive (SHA-256 mismatch detected before restore),
  F3 stale checkpoint (run-binding stop).
- Restore + grants wall-clock: 2,417 ms (PG16, 152-job fixture;
  simulated mechanics timing, not a hosted RTO).
- Platform MD5 in simulation equals the hosted baseline
  `b3a39f2bd4cdfb8ac4c3647ca26ebcb6` (migration 0002 seeds the same
  78 platform keys). Other fixture MD5s are simulation baselines
  (`logs/baseline.json`), not hosted values.
- `alembic heads` on the preparation lineage shows two heads
  (`0018_task_e_eligibility_flag`, `0024_s7_coverage`) — the measured
  reason the pack forbids `alembic upgrade head`
  (`logs/14_alembic_heads.txt`).

## Contents

- `run_simulation.sh` — orchestrator: fresh 0021 build (explicit
  alembic target), seed, S1 grants + G5b hardening, S0 preflight,
  F1/F3, S1 dump, F2, S2 restore drill, S3 explicit upgrade to
  0024, S4 post-verification, S5 downgrade cycle + restore-route
  rollback. `bash -n` pass.
- `verify_contract.py` — collect-all runner; reads every expected
  value and SQL statement from `../verification_contract.json`.
  Modes: `capture`, `verify` (stages preflight/restored/post0024),
  `negatives` (42501 tests + positive controls). Uses only `psql`
  + Python stdlib so the operator can run the identical runner
  hosted with `--baseline hosted`.
- `seed_fixture.sql` — 152-job-shaped fixture (3 disabled sources,
  151 open-canonical + 1 closed with closure evidence, 152
  occurrences). Jobs are inserted `unverified` and opened after
  occurrences exist (the liveness guard rejects open jobs with zero
  live occurrences).
- `grants_and_hardening.sql` — S1 workflow grant block + G5b
  hardening, verbatim except a `to_regclass` guard so one file
  applies at 0021 and 0024.
- `logs/` — per-stage logs and JSON verdicts; `results.json` is the
  run summary; `baseline.json` is the captured simulation baseline.

## Reproduce

```bash
# Cluster (as the postgres user; server refuses root):
su postgres -c '/usr/lib/postgresql/16/bin/initdb -D /tmp/trackf-schema-pg16 -U jobindex --auth=trust -E UTF8'
su postgres -c '/usr/lib/postgresql/16/bin/pg_ctl -D /tmp/trackf-schema-pg16 -l /tmp/trackf-schema-run/server.log -o "-p 55434 -k /tmp/trackf-schema-run -h 127.0.0.1" start'
bash run_simulation.sh
```

Requires the project venv at `~/workspace/jobindex-q22/venv`
(alembic/asyncpg) and the repo at
`~/workspace/jobindex-q22/repo-integration` (read-only; the script
sets `PYTHONDONTWRITEBYTECODE=1`).

## Findings folded into the pack

1. Restoring into a fresh DB fails with exit 1 on `CREATE SCHEMA
   public` unless the disposable target's default public schema is
   dropped first — pack S2 carries the step.
2. The G2 dump scope (`pg_trgm`, `unaccent`) excludes `pgcrypto`;
   the drill creates baseline extensions explicitly and records
   them — pack S2 carries the step.
3. A restored schema lacks Supabase platform schema-USAGE grants;
   without restoring them, privilege negatives fail with 42P01
   instead of the asserted 42501 — pack S2 carries the step and
   the failure table names wrong-SQLSTATE as a failed test.
4. Collect-all discipline: a crashed assertion block must become a
   failed check, never a lost run (runner wraps blocks).

## Not measured here

- PG17 restore (pack S2 requires PG17; simulation binaries are
  PG16) — not measured until the operator drill.
- PowerShell parse of pack snippets (no PowerShell in this VM;
  snippets are ASCII-checked, bash equivalents simulated).
- Any hosted behavior — hosted stages remain not measured until
  Uzair's operator run under its own named approval.
