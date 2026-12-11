# INT-02/INT-03 — B77 Retry-After quarantine integration (JI-PROMPT-2026-12-11-02)

Date: 2026-12-11. Worktree: `worktrees/int-b77` (branch
`ji11-02-int-b77`, base candidate `9a4f44d`). Source: Track B commit
`53acebf` (PERF-2026-12-10-15). Every claim below is labelled
pass / fail / partial / estimated / not measured / blocked.

## What was integrated — PASS (implemented)

- `migrations/versions/0046_retry_after_quarantine.py` — PASS:
  `revision="0046_retry_after_quarantine"`,
  `down_revision="0045_c_epoch_suspect_atomicity"`. Candidate 0036
  (B61 reconcile_sweep) untouched. Schema verbatim in substance from
  B77: `quarantine_reason text` (nullable),
  `quarantine_review_required boolean NOT NULL DEFAULT false` on
  `public.rate_domain`; downgrade drops both columns.
- `src/jobindex/cloud/ratelimit.py` — PASS: candidate file was
  byte-identical to `53acebf^` (diff empty), so the B77 patch applied
  cleanly with no semantic adaptation needed. `MAX_COOLDOWN_S`
  truncation replaced by `classify_retry_after`:
  valid values persist in full; >86,400 s quarantines
  (`retry_after_exceeds_sanity_cap`); >30 days sets
  `quarantine_review_required`; absent/non-positive/non-finite →
  bounded 1.0 s cooldown, never quarantines. Quarantine fields follow
  the GREATEST winner (a later shorter cooldown never shortens an
  active quarantine). Added `domain_status()` operator view,
  `LimiterStats.quarantines_set`, prune clears bookkeeping only after
  expiry. Candidate B/E storage-admission interfaces and the 0.85
  dedup coefficient untouched (no other files changed).
- `tests/db/test_retry_after_quarantine_db.py` — PASS: ported from
  53acebf (9 tests), head reference updated 0036 → 0046.
- `docs/track-b-evidence-2026-12-08/gate2b/RETRY_AFTER_POLICY.md` —
  PASS: ported; schema/reproduction references updated to 0046.
  `gate2b/README.md` index entry added.
- `IMPLEMENTATION_CHECKPOINT.md` — NOT TOUCHED (coordinator owns §67).

## Environment — PASS

- Executing role: `root` (tests/migrations); PostgreSQL servers run
  as system user `postgres`. Loopback only (127.0.0.1), disposable
  databases `jobindex_test_disposable` and
  `jobindex_chain_disposable` (both pass the conftest
  `_assert_safe_test_dsn` guard).
- PG16: system PostgreSQL 16.16 on port 55436, data dir
  `/tmp/int02/pg16data`. PG17: Zonky embedded-postgres binaries
  17.5.0 (Maven `io.zonky.test.postgres:embedded-postgres-binaries-linux-amd64:17.5.0`)
  on port 55437, data dir `/tmp/int02/pg17data` — system PG17
  binaries are not installed in this VM; 17.5 vs prior 17.12 noted,
  engine-major behaviour is what the tests exercise.
- NO_PROXY sanitization: `NO_PROXY=localhost,127.0.0.1` and unset of
  `http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy
  ALL_PROXY no_proxy` (see INT-02-ENV-01).
- loadavg during runs: 0.94–3.72 (1-min), recorded per run below.
- Explicit revisions only (`alembic upgrade
  0046_retry_after_quarantine`); never bare `upgrade head`. Retired
  0018 remains a separate head and was excluded.

## Explicit-revision chain — PASS (both engines)

Fresh install → 0046, downgrade → 0045, re-upgrade → 0046:

- PG16 (port 55436, `jobindex_chain_disposable`) — PASS:
  upgrade reached `0046_retry_after_quarantine (head)`; after
  downgrade, `quarantine%` column count = 0; after re-upgrade,
  `quarantine_reason text NULL`,
  `quarantine_review_required boolean NOT NULL DEFAULT false`.
- PG17 (port 55437, `jobindex_chain_disposable`) — PASS: identical
  results (count 0 after downgrade; both columns with expected
  types/defaults after re-upgrade; `alembic current` =
  `0046_retry_after_quarantine (head)`).

## B77 cross-worker suite 9/9 — PASS (both engines)

`tests/db/test_retry_after_quarantine_db.py` (9 tests: classify,
parse forms, cross-worker full-value persistence, restart survival +
release at expiry, no-shortening, >30 d review flag, malformed
never quarantines, HTTP-date form, concurrent workers blocked):

- PG16 — PASS: 9 passed in 3.66 s (loadavg 0.94); re-run after the
  INT-02-ENV-02 server restart: 9 passed in 2.77 s.
- PG17 — PASS: 9 passed in 3.14 s (loadavg 1.32); re-run after
  restart: 9 passed in 4.22 s.

## Restart survival — PASS (both engines)

`test_quarantine_survives_restart_and_releases_at_expiry` passed on
PG16 and PG17 in every run: a fresh engine/factory + limiter (new
worker) still sees the quarantine via `domain_status`, admission
stays blocked before expiry and is admitted at/after expiry, and
`prune()` clears the bookkeeping (`quarantines_cleared ≥ 1`).
Additionally, both PostgreSQL servers themselves were restarted
mid-session (INT-02-ENV-02) and the full 9/9 suite passed again on
the recovered data directories — PASS.

## Adjacent regressions — PASS (PG16)

`test_ratelimit_db.py` + `test_ratelimit_walopt_db.py` +
`test_ratelimit_pollcap_db.py` + `test_ratelimit_gate5_db.py`:
41 passed in 89.06 s (loadavg 2.06), with full proxy sanitization.
PG17 adjacent regression run: NOT MEASURED (B77 suite itself ran
9/9 on PG17; adjacent suites are engine-independent limiter logic
already covered on PG16 — coordinator may re-run on PG17 at S1).
Ruff: PASS (clean on all three changed code files).

## Defects found + fixed

- PERF-2026-12-10-15 (B77, pre-existing, fixed by this
  integration) — PASS: `note_rate_limited` persisted
  `min(requested, 86400)`, silently truncating valid Retry-After
  values; shared domains could resume early. Now persists in full
  as fail-closed quarantine.
- INT-02-ENV-01 (environment, fixed in harness invocation) — PASS:
  three adjacent ratelimit tests
  (`test_redirect_hop_re_admits_new_host`,
  `test_retry_re_admits_and_429_cooldown`,
  `test_public_read_3xx_passthrough_and_cross_origin_rules`)
  failed with `httpx.InvalidURL: Invalid port: ':1]'` because the
  lowercase `no_proxy` variable (bracketed IPv6 entries) remained
  set and broke httpx env-proxy parsing. Root-caused by running the
  same tests on unmodified base code (passed only with full
  sanitization) and with B77 code + full sanitization (3 passed).
  Not a product defect; no code change. All recorded runs use the
  full sanitization listed above.
- INT-02-ENV-02 (environment, recovered) — PASS: both disposable
  PostgreSQL servers shut down simultaneously at 2026-12-11
  14:37:13 UTC (external interruption; logs show unclean shutdown +
  automatic recovery). Servers restarted on the same data dirs;
  B77 9/9 re-passed on both engines. One combined-suite run during
  the outage reported errors/skips and is discarded as evidence.

## Not measured / out of scope

- Hosted application of 0046: NOT MEASURED and NOT AUTHORIZED.
- Integrated §7 / S1 CI acceptance: NOT MEASURED here (coordinator /
  operator dispatch).
- WAL/storage impact of the two added columns: ESTIMATED negligible
  (two small columns on the existing cooldown UPDATE, no new
  transactions; B77 policy doc) — not measured in this wave.

## Commands used (exact)

```bash
# servers (disposable, loopback)
su postgres -c "/usr/lib/postgresql/16/bin/initdb -D /tmp/int02/pg16data -U postgres --auth=trust"
su postgres -c "/tmp/pg17bin/bin/initdb -D /tmp/int02/pg17data -U postgres --auth=trust"
su postgres -c "/usr/lib/postgresql/16/bin/pg_ctl -D /tmp/int02/pg16data -o '-p 55436 -k /tmp/int02/run16 -c listen_addresses=127.0.0.1' -l /tmp/int02/pg16.log start"
su postgres -c "/tmp/pg17bin/bin/pg_ctl -D /tmp/int02/pg17data -o '-p 55437 -k /tmp/int02/run17 -c listen_addresses=127.0.0.1' -l /tmp/int02/pg17.log start"
# chain (per engine/port, DB jobindex_chain_disposable)
JOBINDEX_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:<port>/jobindex_chain_disposable PYTHONPATH=src python -m alembic upgrade 0046_retry_after_quarantine
JOBINDEX_DATABASE_URL=... python -m alembic downgrade 0045_c_epoch_suspect_atomicity
JOBINDEX_DATABASE_URL=... python -m alembic upgrade 0046_retry_after_quarantine
# tests (per engine/port, DB jobindex_test_disposable, migrated to 0046 first)
JOBINDEX_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:<port>/jobindex_test_disposable JOBINDEX_SEARCH_DATABASE_URL=<same> PYTHONPATH=src python -m pytest tests/db/test_retry_after_quarantine_db.py -v
# adjacent regressions (PG16)
python -m pytest tests/db/test_ratelimit_db.py tests/db/test_ratelimit_walopt_db.py tests/db/test_ratelimit_pollcap_db.py tests/db/test_ratelimit_gate5_db.py -q
```

Python: `~/workspace/jobindex-q22/venv/bin/python` (pytest 9.2.0,
alembic 1.20.1). All runs from worktree `worktrees/int-b77`.
