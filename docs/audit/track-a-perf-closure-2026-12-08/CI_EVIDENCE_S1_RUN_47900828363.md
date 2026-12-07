# S1 CI Evidence — Run 47900828363 (JI-PROMPT-2026-12-07-06)

Preserved 2026-12-08 for Track A final acceptance. Provenance is labelled
per item; nothing below upgrades a reported result into a Muse-measured
one.

## Run identity

- Workflow: S1 PostgreSQL verification (`s1-postgresql-verification.yml`),
  workflow run #65
- Run ID: 47900828363
- Run URL: https://github.com/khanuzair-f15/ATS/actions/runs/47900828363
- Tested commit: `e17b5633cc5d720f7e91a4737274c40c62271520`
  (branch `final-backend-integration`; branch HEAD re-confirmed at this
  SHA by Muse via GitHub `list_commits`, 2026-12-07T19:51:58Z)
- Overall conclusion: success (user-reported 2026-12-08 01:21 IST;
  independent Muse read-back of the run page in progress — see
  verification addendum below when landed)

## Results (user-reported; independently verified by ChatGPT from raw CI logs)

Provenance for every figure in this section: reported by Uzair
2026-12-08 01:21 IST, stating ChatGPT independently verified GitHub
workflow conclusions, both matrix jobs and raw CI logs. Muse did not
re-measure raw logs for these figures at preservation time.

- PostgreSQL 16.16 leg: 247/247 DB tests passed, twice — pass
- PostgreSQL 17.12 leg: 247/247 DB tests passed, twice — pass
- Total DB executions: 988 passed; 0 skipped, 0 failures, 0 errors
- Offline tests: 1412 passed per matrix leg
- Ruff: PASS
- Mypy: PASS, 59 source files
- Figma persistence benchmark: PASS on PG16
- Durable isolation: PASS
- Migration upgrade / downgrade / re-upgrade (target 0024): PASS
- Permissions / role restrictions: PASS
- API readiness: PASS
- Phase 0 verification: PASS

## CI warnings

Recorded without treating them as failures and without assuming they
are harmless. This run: **2 Node.js 20 deprecation annotations**, one
per job — `actions/checkout@v4` and `actions/setup-python@v5` (Node 20
actions) forced onto Node 24. Provenance: sibling-track Muse browser
read-backs (Tracks B/C/D, 2026-12-08; Track C read-back: run success,
PG16 job 146914029370 in 11m 42s, PG17 job 146914029174 in 11m 50s,
16m 22s total) and Track E coordination (dispositioned non-blocking).
Disposition: infrastructure notices; no test/migration/guard assertion
affected; longer term they force an actions-version update. Verbatim
annotation text from this chat's own read-back: verification addendum
below when landed.

## Acceptance chain

1. Preservation gate PASS at `e715be2cf74bd828061a1073a35eb505b3441fe6`
   (32/32 blobs; PRESERVATION_VERIFICATION_2026-12-08.md).
2. Operator gate PASS at `e17b5633…` (single workflow file, S1 blob
   `3351624a…`, guard 247, main untouched, zero Vercel deployments;
   OPERATOR_VERIFICATION_2026-12-08.md).
3. S1 run 47900828363 success at `e17b5633…` (this file).
4. Track A final acceptance approved by Uzair 2026-12-08 01:21 IST.
   Accepted baseline: `e17b5633cc5d720f7e91a4737274c40c62271520`.

## Limits

Disposable-CI evidence only. Hosted Supabase remains revision 0021 with
extraction off and zero publication approvals (not re-measured here);
hosted p95 and 500K acceptance remain not measured. The three
unresolved architectural issues remain open under Track B (see closure
report).

## Verification addendum — Muse read-back (2026-12-08, 01:22–01:39 IST)

Read-only browser read-back of the run summary, usage page and both
job logs (device browser, signed-in session). Nothing was rerun,
cancelled or modified. This upgrades the run-identity and headline
results above from user-reported to Muse-measured; figures match the
user-reported/ChatGPT-verified values exactly.

- Run: "S1 PostgreSQL Verification #65", workflow
  `s1-postgresql-verification.yml`, event workflow_dispatch
  ("Manually triggered" by khanuzair-f15, Dec 8, 2026 1:00 AM IST),
  branch `final-backend-integration`, conclusion **Success**, total
  duration 16m 22s (total run time 23m 32s).
- Head SHA `e17b5633cc5d720f7e91a4737274c40c62271520` confirmed from
  the checkout log (`git log -1 --format=%H`).
- PG16 job 146914029370: succeeded, 11m 42s. PG17 job 146914029174:
  succeeded, 11m 50s. Both headers: succeeded Dec 8, 2026 1:16 AM IST.
- Versions: PG16 `psql (PostgreSQL) 16.16`, server_version_num=160016;
  PG17 `psql (PostgreSQL) 17.12`, server_version_num=170012.
- DB tests (each leg, each pass): "247 passed, 1 warning";
  "DB tests: total=247 skipped=0 failures=0 errors=0" (PG16 passes
  241.95s/242.88s; PG17 246.14s/245.63s). Durable-isolation snapshot
  diffs empty (no diff output lines).
- Offline: "collected 1659 items / 247 deselected / 1412 selected";
  PG16 "1412 passed, 247 deselected, 49 warnings"; PG17 "1412 passed,
  247 deselected, 50 warnings".
- Ruff: "All checks passed!"; Mypy: "Success: no issues found in 59
  source files" (both legs).
- Migration chain 0001→0024_s7_coverage, downgrade to base (clean:
  table_count=1, view_count=0, enum_count=0, function_count=74),
  re-upgrade to 0024 (13 tables; count=78). Extensions pgcrypto,
  pg_trgm, unaccent. Index inventory: partial 16, full 38, total 54.
- Search-role restrictions: all 14 "…: OK" lines per leg (INSERT/
  UPDATE/DELETE/TRUNCATE/DDL denied; SELECT allowed only on job and
  platform).
- Readiness: DB available → "API is ready", GET /readyz 200; DB
  unavailable → readiness probe failed (ConnectionRefusedError),
  GET /readyz 503 — both legs.
- Phase 0: "PASS: inventory is brief-exact, waves and classes sum to
  78, no EX rows" (coverage outstanding 67, implemented 10,
  verified 1).
- Figma benchmark (PG16 only; step skipped on PG17 — PG17 benchmark
  **not measured**): 1 passed in 17.51s. Metrics (140 jobs):
  persistence-initial total_s=0.248334 (persist_s=0.156856);
  persistence-identical total_s=0.149205 (persist_s=0.077080);
  enrichment-initial total_s=8.094036 (detail_attempted=4,
  detail_succeeded=4, detail_deadline_deferred=136);
  enrichment-identical total_s=8.081105 (deferred 136).

### Warnings — verbatim record (not failures; not assumed harmless)

Run annotations (2, one per job, identical):
"S1 PostgreSQL Verification (PostgreSQL 16) — Node.js 20 is
deprecated. The following actions target Node.js 20 but are being
forced to run on Node.js 24: actions/checkout@v4,
actions/setup-python@v5." (PG17 annotation identical with its job
name.) Disposition: infrastructure notice; forces a future
actions-version update; no assertion affected.

Log warnings:
- DB passes (both legs, both passes):
  `tests/db/test_search.py:871: SADeprecationWarning: The
  Result.tuples() method is deprecated… (deprecated since: 2.1.0)` in
  test_source_key_uniqueness_no_collisions. Disposition: test-code
  deprecation; will break when SQLAlchemy removes the method — a
  small test fix, not a product defect; recorded, not fixed under
  closure.
- Offline suite: StarletteDeprecationWarning (httpx with
  starlette.testclient deprecated; install httpx2) — dependency
  notice in test tooling. `src/jobindex/connectors/context.py:678:
  DeprecationWarning: The 'initial' parameter is deprecated, use
  'multiplier' instead` (wait_exponential_jitter) — product-code
  deprecation; eventual removal would break retry wait construction;
  recorded for a future maintenance fix, not a -06 regression.
  Per-file connector-test warning counts total 49 (PG16) / 50 (PG17;
  test_deadline.py 8 vs 9).
- Runner tooling: node DEP0040 (punycode) and DEP0169 (url.parse)
  deprecations in Set up Python; PG17 apt "rehash: warning: skipping
  ca-certificates.crt…" — runner infrastructure only.
- Expected negative-path log: readiness "WARNING:…readiness probe
  failed: ConnectionRefusedError" in the DB-unavailable step — the
  asserted 503 behavior, not a defect.

Not measured in this read-back: PG17 Figma benchmark (step skipped);
individual per-test names; run creation time to the second (minute
precision shown).
