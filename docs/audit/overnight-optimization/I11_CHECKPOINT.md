# Stage I.11 checkpoint
## Preflight
The active worktree is on s4-search-website. Local Alembic heads returned 0017_search_performance_indexes. The pre-existing PG_VERSION contains 16 and postmaster.pid names port 55432. These are on-disk observations only.

The local psql SELECT of current_database() and version() failed before authentication with "Permission denied (0x0000271D/10013)" on 127.0.0.1:55432. No database operations succeeded. The applied revision, role, row counts and disposable target identity require a working connection. The historical physical_reclamation.py creates jobindex_vacuum_test from jobindex_benchmark_disposable and later drops the copy. The script and old size report cannot establish a currently available compacted database.

The old backup lacked 47 scoped source/evidence paths and differed on three. The replacement backup_I11_20261202_214540/manifest.json records 100 byte-verified SHA-256 entries plus 55 conservative credential-pattern exclusions. Both search.py and search_routes.py are covered. Cache, dependency and database directories were excluded. Old snapshots and migration files were preserved.

## Task A inspection
- V01. In search_canonical_jobs, the batch hydration call omits approved_source_ids. The callee resolves them again when passed None. Both the route and the callee already support the request-scoped list. Each nonempty hydration batch can repeat this lookup. Actual database query counts remain unmeasured.
- V02. resolve_approved_source_ids selects all source IDs, platform keys and tenant keys before mapping in Python. The existing _source_key_expr escapes percent before hyphen just as source_key_for does. Compare a parameterized allowlist predicate with an indexed platform/tenant lookup on the real distribution. Include malformed, escaped and empty allowlists in equivalence checks.
- V03. No production or test caller of count_live_occurrences_for_sources was found. Its count already restricts to the intersection of requested and approved keys. Adding an unused argument has no established benefit.
- V06. The keyset predicate repeats rank comparisons. Actual evaluation cost is unknown.
- V07. _is_visibility_condition stringifies SQL and has no tracked code caller.
- V08. Hydration includes inactive occurrences. The API represents their activity explicitly and suppresses their application URLs. Filtering them from hydration could change detail attribution.

## Other bounded findings
EXPLAIN_RESULTS.json reports relevance_ranking at 2000.248 ms with 20 rows and two workers launched. relevance_pagination took 1873.627 ms with two workers. selective_keyword and cluster_only each returned zero rows. These single plans do not establish the requested nonempty, zero-worker API baseline.

Migration 0017 defines a downgrade list in executable order but iterates over reversed(DOWNGRADE). With its upgraded indexes present, the second emitted statement attempts to create job_open_liveness while that name is still present. Static finding pending disposable downgrade verification. No migration or index changes were made.

## Resume
First enable the Work process to connect to the existing local PG16 listener on port 55432. Verify current_database(), server_version, applied Alembic revision and dataset counts on the disposable target. Capture baseline request statement counts before the V01/V02 edit. No performance measurements, refresh cycles or architectural experiments were accepted. B/C evidence gates D, and the original G acceptance run follows H and a credible targeted latency result. The 400 MiB sustainable capacity remains open.

## Regression evidence before implementation
- Collection with PYTHONPATH=src: 780 collected; 586 selected by not db, 194 deselected. I11_COLLECTION.json reconciles the saved 565-node offline inventory; all 565 are present. The exact historical 732-node full inventory was not verified.
- tests/test_url_security.py: 13 passed. tests/test_publication_policy.py and tests/test_search_cursor.py: 18 passed. These are separate focused invocations with no overlap.
- The full offline invocation was interrupted without a final pytest summary. A bounded standalone asyncio.new_event_loop() probe timed out after four seconds in socket.accept, called by _fallback_socketpair and ProactorEventLoop._make_self_pipe. Windows asyncio requires a working local socket pair even for offline tests in this runtime.
- Two clean database runs, snapshot equality, full regression acceptance, network timing, refresh overhead and sustainable capacity remain unverified.

## Files written
docs/README.md; docs/audit/overnight-optimization/{README.md,TASK_STATUS.json,PROGRESS.md,BLOCKERS.md,FINAL_REPORT.md,I11_CHECKPOINT.md,I11_COLLECTION.json}; backup_I11_20261202_214540/ and manifest. No source files or historical migrations were edited.
