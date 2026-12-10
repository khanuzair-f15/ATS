# Track C final regression baseline — 69585f4 (Workstream F, 2026-12-10)

Baseline commit: `69585f4` on `track-c/overnight-final` (Track C
Gate 3a M24 reconciliation). Environment: cloud VM, venv
`~/workspace/jobindex-q22/venv` (pytest 9.2.0, ruff 0.17.6, mypy
2.4.1), disposable PostgreSQL 16.16 (port 55571) and 17.12 (port
55572), loopback only. Sibling workstreams ran concurrently on the
same host (load average 10–16 during several runs); timing-sensitive
results are labelled as such. Hosted/production: not measured, not
touched.

Mandatory skills read at task start: ponytail, karpathy_guidelines,
supabase, supabase_postgres_best_practices (all four available).

Reproduction environment note (load-bearing): test commands must run
with proxy variables neutralized — unset `http_proxy`, `https_proxy`,
`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `all_proxy`, and set both
`NO_PROXY` and `no_proxy` to `localhost,127.0.0.1`. The host default
`no_proxy` contains bracketed IPv6 entries (`[::1]`) that httpx
rejects (`InvalidURL: Invalid port: ':1]'`), which fails 33
connector tests spuriously (§1.3).

## 1. Offline suite

### 1.1 Collection

`pytest --collect-only -q`: **1,976 tests collected**, 0 collection
errors.

### 1.2 Canonical offline run (`-m "not db"`, proxies neutralized)

**1,709 passed, 1 failed, 1 skipped, 265 deselected** (1,976 total;
23m23s wall under sibling contention).

- The 1 failure: `tests/test_search_routes.py::
  test_company_fallback_shares_deadline` — wall-clock bound
  (`elapsed < 0.85`). Measured 2.41 s isolated at load average
  10–15 and 1.10 s isolated at load average 1.4 on this VM (1.5
  shared CPUs): the bound is not met on this host even at low
  load, while the semantic assertions (503 status,
  `modes == ["exact", "fuzzy"]` — shared deadline cuts the fuzzy
  leg) pass in every run. Label: **host-timing failure, not a
  semantics regression**; the coordinator verifies this test on
  CI (the reference environment) before treating it as a
  regression. The other two deadline tests
  (`test_zero_retry_search_bounded_by_deadline`,
  `test_job_detail_bounded_by_deadline`) passed in the canonical
  run and isolated.
- The 1 skip: `tests/skills/artifacts/test_stop_rulings.py:236` —
  `S11_PG16_SMOKE_DSN not set (disposable PG16 smoke only)`.
- 265 deselected = db-marked tests (247 under `tests/db`, 15
  `tests/skills/s11_m24/test_m24_pg.py`, 3
  `tests/skills/matching/test_db_pg.py`).

### 1.3 First (non-canonical) run — for the record

Initial full run without proxy neutralization and without `-m`:
1,678 passed, 51 failed, 247 skipped. Triage: 33 connector failures
= `no_proxy` `[::1]` httpx parse error (environment; verified fixed
by neutralization — `tests/connectors/test_context.py` 24/24 after
the fix); 12 db failures = db-marked tests executing without a
database (some db files attempt connections instead of skipping
when the settings default endpoint refuses); 3 search-route
deadline failures = load; remainder overlap. This run is superseded
by §1.2 + §2 and is recorded only so the coordinator does not
mistake its counts for a baseline.

### 1.4 Collection reconciliation vs recorded counts

Measured collection at three commits (same venv, `--collect-only`):

| Scope | Gate 2 `b022773` | C7+S11 `8652548` | Baseline `69585f4` |
|---|---|---|---|
| Total collected | 1,828 | — | 1,976 |
| `tests/skills` | 169 | 282 | 313 |
| `tests/skills/artifacts` | 0 | 87 | 87 |
| `tests/db` | 247 | 247 | 247 |
| All other dirs | 1,412 | — | 1,416 |

Set-difference Gate 2 → baseline: **0 removed, 148 added** (144 in
`tests/skills`, 4 in `tests/test_publication_recording.py`). No
test disappeared or was renamed away; every Gate 2 test ID exists
at baseline. Added skills files: artifacts suite (87: canonical_v1
3, loader 10, manifest 18, pinned_counts 17, retention 11,
stop_rulings 8, transitions 9, weights 11), `s11_m24` (23),
`test_approval_fold.py` (18), `test_occurrence_codec.py` (12),
`test_va_ranking_parity.py` (1), `dictionary/test_build_determinism.py`
(3). C7 → baseline: +31 (approval_fold 18, occurrence_codec 12,
va_ranking_parity 1); artifacts unchanged at 87.

Recorded figures given to Workstream F (Gate 2: 1,578; skills
suite 263; artifacts 86) reconcile as follows:

- **1,578 = Gate 2 non-db collection exactly**: 1,828 total − 247
  `tests/db` − 3 db-marked `tests/skills/matching/test_db_pg.py`
  = 1,578. Reproduced.
- **263 (skills)**: not reproduced at any in-tree commit checked
  (Gate 2: 169; C7: 282 total / 264 non-db). Closest: C7 non-db
  skills = 264 (282 − 18 db-marked), off by one from 263. Label:
  recorded figure is consistent with a C7-era non-db skills count
  ±1; no disappearance is implied — the set-difference above is
  the authority.
- **86 (artifacts)**: measured 87 at both C7 and baseline, with no
  artifacts test change between them (`git diff 8652548..69585f4
  -- tests/skills/` touches no artifacts file). The recorded 86 is
  off by one against both measured points; no test is missing.

## 2. DB suites (db-marked, PG16 + PG17)

Database shape: assembled integrated tree migrated to
`0034_c_skill_evidence` (E 0025 → B 0026…0033 → F chain → C
0033/0034; §5), CI-shaped grants applied (§7), `jit=off` on both
clusters (the pg16root build lacks `libLLVM.so.19.1`; without this,
one statement-timeout test fails on library load, not on behaviour).
Command: `pytest -m db` with `JOBINDEX_DATABASE_URL` /
`JOBINDEX_SEARCH_DATABASE_URL` / `JOBINDEX_SEARCH_CURSOR_SECRET`
set, proxies neutralized. 265 db-marked tests selected.

PG16: **246 passed, 19 failed, 0 skipped** (265 selected; 28m02s).
PG17: **246 passed, 19 failed, 0 skipped** (265 selected; 27m37s).
The failure sets are **identical across engines** (19/19 same test
IDs; verified by junit set comparison).

Failure triage (both engines):

1. **Cross-track ON CONFLICT drift — 8 failures**
   (`test_perf_deadline` ×3, `test_scheduler_fencing` ×5):
   `INSERT INTO serverless_task_queue ... ON CONFLICT (source_id)
   WHERE state IN ('pending','running')` raises `ProgrammingError:
   there is no unique or exclusion constraint matching the ON
   CONFLICT specification`. Root cause measured: migration 0004's
   partial unique `(source_id) WHERE state IN ('pending','running')`
   was replaced by B 0027 with
   `serverless_task_one_live_refresh_per_source` (predicate adds
   `AND task_kind='refresh'`). C's dispatcher SQL at 69585f4 still
   targets the 0004 predicate. **Genuine integration defect for
   Gate 6**: the integrated dispatcher must add
   `task_kind='refresh'` to the ON CONFLICT predicate (B-owned
   schema change; coordinator assigns the fix).
2. **Index-parity expectations — 3 failures**
   (`test_index_parity_db` ×3): lineage-head hard-codes
   `0024_s7_coverage` (fails by design at 0034) and
   `job.job_dedup_prefix_gin` (B 0031) missing from C ORM.
   Operator-patch + integrated-ORM items (see below).
3. **s11_m24 spec-schema fixtures — 4 failures**: fixtures insert
   `platform` without `class` (NOT NULL in migrated schema) and
   insert weights epochs directly as `suspect` (0034 guard requires
   insert-as-`building`, publish is an UPDATE flip). The Gate 3b
   re-proof harness is the migrated-schema authority (259/259);
   coordinator dispositions s11_m24.
4. **Test-order pollution — 3 failures** (`test_platform_seed` ×2,
   `test_due_sources_filters_and_orders_by_tier`): pass isolated
   on a fresh 0034 database (5/5, measured); in the full run,
   committed rows from earlier files leak (platform count 79 vs
   78, due-source count 5 vs 2). Committed-fixture cleanup
   robustness item for the coordinator; not a schema defect.
5. **Timing — 1 failure** (`test_greenhouse_scale`): first ingest
   150.5 s vs 60 s bound under host load 10–18. Load-sensitive;
   re-verify on CI.

No other db failures. In particular the skills db tests
(`test_db_pg`, 3) pass, and all search/ingestion/invariants/
coverage/publication db files pass at 0034.

Baseline expectations the coordinator must carry into Gate 6:

- `tests/db/test_index_parity_db.py::test_database_at_lineage_head`
  hard-codes lineage head `0024_s7_coverage`; against a
  0034-migrated database it fails by design. The integrated tree
  must move this expectation to the renumbered head (operator
  patch, GATE6_HANDOFF_PREP.md §4).
- `job.job_dedup_prefix_gin` (B `0031_partitioned_dedup_proto`)
  exists in the catalog but not in C's ORM metadata — cross-track
  index drift that the integrated ORM must absorb (B-owned index;
  C's schema parity for 0033/0034 is clean, §4).
- `tests/skills/s11_m24/test_m24_pg.py` was written against the S11
  spec schema (`s11/design/s11_schema.sql`); against migrated 0034
  its fixtures hit production guards (e.g. weights epochs must be
  inserted as `building`). The Gate 3b re-proof harness
  (`run_reproof.py`, 259/259) is the migrated-schema authority;
  coordinator dispositions s11_m24 (update fixtures to migrated
  guards or retire in favour of the re-proof harness).

## 3. Ruff + Mypy strict

- `ruff check src/jobindex/skills api`: **all checks passed**
  (ruff 0.17.6, project config).
- `mypy src/jobindex/skills` (strict, project config): **success,
  no issues in 25 source files**.
- `mypy src/jobindex/api` (the match-adjacent API modules live
  here; `api/` at repo root contains only `extract.py`):
  **success, no issues in 8 source files**.
- No trivial fixes were needed; nothing was changed for lint/type
  reasons in this workstream.

## 4. Schema parity (ORM vs migrations 0033/0034)

Script: `gate6-prep/run_schema_parity.py`; results:
`gate6-prep/schema_parity_results.json`. Definition-level
comparison (columns, compiled types, nullability, PK, uniques,
indexes, checks) between `jobindex.db.Base` metadata and the live
0034 catalog, for the four 0033 tables plus skill columns on
`job` / `job_occurrence` / `source` and
`publication_approval_record.record_seq`.

**Verdict: PASS — 0 diffs.** Six notes, all expected: two partial
unique indexes (`uq_skill_dictionary_version_one_active`,
`uq_skill_weights_epoch_one_current` — present in ORM as partial
`Index` objects, classified by the inspector as DB uniques), the
`recorded_seq` unique (ORM `UniqueConstraint`, DB index-backed),
and three identity/generated columns (`skill_approval_record.
recorded_seq`, `job.job_skill_count`,
`publication_approval_record.record_seq`).

## 5. Migration lifecycle

Script: `gate6-prep/run_lifecycle.py`; results:
`gate6-prep/lifecycle_results_pg16.json`,
`gate6-prep/lifecycle_results_pg17.json`. Assembled integrated tree
(C 0001…0024 + 0033/0034 from this worktree; E 0025 from
repo-ji02-storage @ `13f9360`; B 0026…`0033_lone_reservation_token`
from track-b-gate5 @ `0bb8496`, 0026 relinked 0024→0025; F mf2→mf4→
scheduler_secret→mf1 from wt-f06-wse @ `db97c62`, mf2 relinked
0024→`0033_lone_reservation_token`). Explicit-revision upgrades
only; `0018` excluded from the assembled tree and asserted never
applied. Data-preservation probe: platform/source/job/occurrence
rows seeded at 0024, SHA-256 over core columns
(`f787ea3bcf650f42…`, identical on both engines).

**PG16: 15/15 checks PASS. PG17: 15/15 checks PASS.** Per engine:
upgrade to 0024; 0018 never applied; upgrade to 0034; probe rows
preserved 0024→0034; skill rows seeded at 0034; downgrade R-b
(columns dropped, R-a tables survive, probe preserved); downgrade
R-a (skill tables dropped, probe preserved); re-upgrade to 0034
(probe preserved; skill evidence discarded by downgrade, by
design — pre-activation schema).

Incident note: the first PG17 attempt failed mid-chain with
`No space left on device` (the 512 MiB `/tmp` tmpfs filled); both
clusters were moved to the home filesystem and PG17 re-ran clean.
No result from the failed attempt is used.

## 6. Secret + restricted-data scan

Scope: all 727 git-tracked files at 69585f4.

- Credential-pattern scan (AWS/GitHub/Slack key shapes, private-key
  blocks): **no hits**.
- `password|secret|token|api_key` assignment scan over
  `src tests migrations scripts api`: **no hits** after excluding
  test/env/settings references.
- Connection-string scan: hits only in
  `.github/workflows/s1-postgresql-verification.yml` and
  `s4-search-benchmark.yml` — CI-local disposable credentials
  (`jobindex:jobindex@localhost`, `search_reader:search_reader`)
  for ephemeral runner services. Triaged: expected, not secrets.
- Supabase/JWT scan: hits are documentation mentions
  (`service_role` role name in checkpoint text) and base64 false
  positives inside `data/skill_dictionary/preserved/*.b64`.
  No hosted credentials, no JWTs.
- Restricted-data scan (SSN/phone-shaped patterns): hits are float
  literals in measurement JSON. No personal data; no resume data
  anywhere in the tree (Track C has no resume parsing).
- `.env.example` contains only commented placeholders and the local
  docker-compose default DSN. Triaged: clean.

## 7. DB test grant script (reference for the operator patch)

Applied to the 0034-migrated disposable DBs for §2 (adapted from
the S1 workflow's 0024-shaped step; mf2 already created the roles
NOLOGIN):

```sql
ALTER ROLE search_reader LOGIN PASSWORD 'search_reader';
ALTER ROLE search_limiter LOGIN PASSWORD 'search_limiter';
REVOKE ALL ON SCHEMA public FROM search_reader;
GRANT USAGE ON SCHEMA public TO search_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM search_reader;
GRANT SELECT (key, display_name) ON platform TO search_reader;
GRANT SELECT (id, platform_key, tenant_key, display_name, entry_url)
  ON source TO search_reader;
GRANT USAGE ON SCHEMA public TO search_limiter;
GRANT SELECT, INSERT, UPDATE, DELETE ON search_rate_limit_bucket
  TO search_limiter;
GRANT SELECT (id, title, company, company_normalized, city_raw,
  region_raw, country_code, location_raw, remote_status,
  employment_type, salary_min, salary_max, salary_currency,
  salary_period, salary_is_estimated, posted_at, first_seen_at,
  sort_at, origin_source_id, cluster_id, is_canonical, status,
  search_tsv_approved) ON job TO search_reader;
GRANT SELECT (id, job_id, source_id, source_url, apply_urls,
  title_as_posted, location_as_posted, first_seen_at, last_seen_at,
  is_live) ON job_occurrence TO search_reader;
ALTER ROLE search_reader SET statement_timeout = '10s';
ALTER ROLE search_reader SET idle_in_transaction_session_timeout = '60s';
```

## 8. README audit

Scope: every folder under `src/jobindex/skills` and
`plans/track-c-resume-matching` (38 folders incl. roots, excluding
`__pycache__`). Required sections: purpose/responsibilities, files,
subdirectories, interfaces, configuration, operation, testing,
dependencies, limitations, change history.

Findings at 69585f4: 8 READMEs already compliant; 1 folder missing
a README (`c7-gate3-entry/s11/`); 29 READMEs present but missing
the standard sections (including `src/jobindex/skills/artifacts/`,
whose content was complete but unstructured, and the plans root).

Fixes applied in this worktree (commit with this baseline): created
`s11/README.md`; appended a dated "Directory record" addendum with
all ten sections to the 29 incomplete READMEs, preserving existing
content byte-for-byte above the addendum marker
(`<!-- workstream-f-readme-audit 2026-12-10 -->`). Evidence folders'
original records are untouched; the addendum is additive and
dated. Post-fix: 38/38 folders have a README with all ten sections.

## 9. Fresh-checkout reproduction

Method: `git clone` from the local repository into `/tmp/wsf/fresh`,
`git checkout 69585f4`, same venv.

- **Preserved artefacts verify:** decoded
  `data/skill_dictionary/preserved/*.b64` and checked SHA-256
  against `SHA256SUMS.txt`: `dictionary_v1.json.gz`
  `5045ede0…`, decompressed `dictionary_v1.json` `3b9f3598…`,
  `esco_skills_v1.2.1.jsonl.gz` `6f9d18df…`,
  `esco_concepts_v1.2.1.jsonl.gz` `cae8ccb6…`,
  `build/id_registry.json` `dabc0546…` — all match.
- **Offline subset:** `pytest tests/skills -m "not db"` in the
  fresh checkout: **294 passed, 1 skipped, 18 deselected** —
  identical to the worktree result for that subset. (A first fresh
  run showed 8 failures + 2 errors; root cause was F's own v2
  dictionary build overwriting `data/skill_dictionary/build/` in
  the clone before the test run. After `git checkout -- data/`,
  the subset is clean. Recorded so the coordinator does not chase
  it: dictionary builds must not run in a tree whose tests are
  about to execute against v1 artefacts.)
- **Dictionary rebuild determinism:** `build_dictionary.py
  --dict-version 2` from the preserved upstream inputs under
  `PYTHONHASHSEED` 0, 1, 42: `dictionary_v2.json` byte-identical
  across all three seeds (SHA-256 `f491ecea…`, 22,195,586 bytes;
  6,426 skills, 33,437 aliases, gates Q1–Q6 pass, activation
  verdict DO NOT ACTIVATE with 33,222 pending-review aliases).
  `build_manifest.json` differs only in `built_utc`. The v2
  candidate differs from canonical v1 by design (fixed build code;
  v1 remains the preserved artefact). Label: **determinism PASS**.

## 10. Problem register

Consolidated register: `gate6-prep/PROBLEM_REGISTER_CONSOLIDATED.md`
(RM-01…RM-19 + F-3B-1…6 + F-S11-2/3 + F-C7-1 + F-SEAM-1/2, each
with disposition and source; F-S11-1 is not referenced in-tree and
no disposition was invented for it). RM-19 verified closed in code
(`_event(pending, ...)` signature + callers in
`src/jobindex/db/ingestion.py`).

## 11. Not run / labelled limitations

- Hosted Supabase/Vercel: not measured, not touched (by rule).
- S1 CI: not dispatched (Uzair's manual step; instructions in
  GATE6_HANDOFF_PREP.md §3).
- S4 benchmarks: not run (separate approval; diagnostic-10000
  only when approved).
- Live connector verification: not run (offline baseline only;
  connector tests here are the offline fixture suite).
- `test_company_fallback_shares_deadline` wall-clock bound: fails
  on this VM at both high and low load (§1.2); semantics passed.
  Verify on CI before treating as regression.
- DB suites ran against the assembled integrated schema (§5), not
  against a C-only 0024 schema — by design, since the ORM at
  69585f4 carries the 0034 skill columns. The S1 workflow's 0024
  target is stale relative to this baseline (operator patch item).

## 12. Harness inventory (coordinator re-run set)

| Harness | Location | Re-run |
|---|---|---|
| Offline suite | `pytest -m "not db"` | §1.2 command + env note |
| DB suites | `pytest -m db` | §2 setup (migrate + §7 grants + jit=off) |
| Lifecycle | `gate6-prep/run_lifecycle.py` | `--engine both` |
| Schema parity | `gate6-prep/run_schema_parity.py` | `--port <p> --db <db>` |
| Ruff / Mypy | §3 commands | as recorded |
| Secret scan | §6 patterns | `git grep` over tracked files |
| Fresh checkout | §9 method | clone + checkout + subset + rebuild |

## 13. Remediation addendum (2026-12-10, overnight directive)

Scope: fix the 19 DB failures triaged in §2 by fixing
evidence-supported defects; never weaken tests, never loosen
bounds. Register: RM-C-F-01…06 in PROBLEM_REGISTER_CONSOLIDATED.md.
Environment: same as §2 (assembled integrated tree at
`0034_c_skill_evidence`, §7 grants, `jit=off`, proxies neutralized,
fresh disposable DB per run; sibling workstreams concurrent, host
load 1.6–14.5 across runs). All 19 failures reproduced before
fixing (18 non-timing in the affected files, 37 tests: 18 failed /
19 passed).

### Before / after counts (exact)

| Suite | Before (§1.2/§2) | After |
|---|---|---|
| DB PG16 (`-m db`, 265 selected) | 246 passed, 19 failed | **264 passed, 1 failed** (23m33s) |
| DB PG17 run 1 | 246 passed, 19 failed | 263 passed, 2 failed (21m39s) |
| DB PG17 run 2 | — | 263 passed, 2 failed (24m47s) |
| DB PG17 run 3 | — | **264 passed, 1 failed** (17m53s) |
| Offline canonical (`-m "not db"`) | 1,709 / 1 / 1 / 265 | **1,709 / 1 / 1 / 265** (10m51s; same single host-timing failure, elapsed 1.20 s vs 0.85 bound, semantics pass) |

The only remaining DB failure in the clean runs is the documented
load-timing test (§2.5): `test_greenhouse_scale` parse 21.7 s
(PG16), 18.1 s / 10.8 s (PG17 runs 1–2, bound 10 s), ingest
109.1 s (PG17 run 3, bound 60 s); its semantic assertions
(posting counts, ingest outcomes) pass in every run. PG17 runs
1–2 additionally failed
`test_strategy_worker::test_interrupted_claim_recovery_and_stale_owner`
(`abandoned=1, succeeded=0`): the strategy dispatch path enforces
production wall-clock windows (`lock_timeout 500ms`,
`statement_timeout 2500ms`, extraction deadline = lease TTL/2),
which host load can exceed mid-execution. It passes PG16 full,
PG17 isolated file (23/23), PG17 prefix subset (73/73), PG17 full
run 3, and both §2 canonical runs — labelled load-timing
(RM-C-F-06), bound not loosened, CI re-verification retained.

### Per-failure disposition

1. **ON CONFLICT drift ×8 → FIXED (RM-C-F-01).** B 0027's
   `serverless_task_one_live_refresh_per_source` predicate is
   `state IN ('pending','running') AND task_kind='refresh'`. Both
   C dispatcher inserts (`cloud/queue.py`
   `INSERT_PENDING_TASK_IDEMPOTENT_SQL`, `scheduler/__init__.py`
   `_INSERT_TASK_SQL`) now carry that predicate exactly; docstrings
   and scheduler README updated (a pending enrichment follow-up no
   longer blocks a refresh enqueue — B 0027's design). No test
   changed. All 8 pass on both engines.
2. **Index parity ×3 → FIXED (RM-C-F-02).** `_lineage_chain` now
   bridges the external integrated link
   (`f06_mf1_publication_policy` → `0024_s7_coverage`; assembled
   chain E 0025 → B 0026…0033 → F mf2/mf4/secret/mf1 → C
   0033/0034 per run_lifecycle.py), so the lineage head is the
   integrated `0034_c_skill_evidence` and 0034's job indexes are
   comparator-checked (the stale PENDING exemption for them was
   removed). The ORM absorbs B 0031's `dedup_prefix` /
   `dedup_token_count` columns and `job_dedup_prefix_gin` index
   (documented in docs/schema.md citing B 0031); the lineage-DDL
   comparator exempts only that external-DDL index, while the
   catalog DB test checks it with no exemption. Offline parity
   suite: 16/16. Assertions retained throughout.
3. **s11_m24 fixtures ×4 → FIXED (RM-C-F-03).** Fixtures now build
   valid state under the migrated 0033/0034 guards, keeping every
   assertion: platform inserts carry `class`/`wave` +
   outstanding-reason; source inserts carry
   `entry_url`/`transport_class`/`connector`; the suspect epoch is
   reached by building→superseded→suspect UPDATE flips (0033
   insert-as-building guard); the publication fold uses the
   migrated `(decided_at, recorded_at, record_seq)` ordering and
   `record_seq` column name; proof3 builds its serving state the
   production way on a distinct tenant (permitted basis + both
   approval keys, job + live occurrence in one statement for the
   deferred liveness guard, `skill_recompute_write`
   materialization with the Gate 3b reproof fingerprint formula);
   proof5's job fixture is self-sufficient. s11 file: 15/15 both
   engines (full order). Note: s11 commits its `s11plat` platform
   (append-only approvals make it undeletable); full-suite order
   runs it after `test_platform_seed`, which the full runs verify.
4. **Test-order pollution ×3 → FIXED (RM-C-F-04).** Root cause:
   `test_perf_deadline._due_source_commit` committed a due source
   (and, via `make_source`, the test-owned `fakeats` platform)
   before `enqueue_due`; when enqueue raised (item 1), setup
   raised before the tests' `finally` cleanup existed, leaking 3
   due sources + the platform into `test_platform_seed` (79 vs
   78) and `test_due_sources_filters_and_orders_by_tier` (5 vs
   2). `_due_source_commit` is now failure-atomic (rollback +
   `_cleanup_source` + re-raise). Proven in full-suite order on
   fresh DBs, both engines (all 3 pass in every full run above).
5. **Load timing ×1 → LEFT AS-IS (RM-C-F-05).** Bound not
   loosened; semantics pass; per-run measurements above. CI
   remains the reference environment for this bound.

### No-regression evidence

- Offline canonical run reproduces §1.2 exactly (1,709/1/1/265,
  same failure ID). Ruff on touched files: no new findings (one
  pre-existing I001 in `test_m24_pg.py` imports, untouched);
  mypy strict on `src/jobindex/skills`: clean (25 files).
- The §2 baseline expectations for Gate 6 are superseded by this
  addendum: lineage head is now `0034_c_skill_evidence` in-tree,
  `job_dedup_prefix_gin` is in the ORM, and s11_m24 runs against
  migrated guards (the Gate 3b re-proof harness remains the
  migrated-schema authority for its 259 checks).
- Two runtime restarts interrupted PG17 attempts mid-run; those
  attempts produced no counts and are not used above. All counts
  are from completed runs on fresh databases.
