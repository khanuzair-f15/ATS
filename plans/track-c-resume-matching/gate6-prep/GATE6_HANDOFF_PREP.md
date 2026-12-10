# Gate 6 handoff prep — Track C integration landing (Workstream F, 2026-12-10)

Baseline: `track-c/overnight-final` @ `69585f4`. This document is the
coordinator's landing packet for Track C's migrations and code. It
authorizes nothing by itself: preservation pushes keep their
fresh-consent cards, hosted application keeps its separate approval,
and S1 dispatch remains Uzair's manual step.

## 1. Integration landing sequence

Reserved order (0033 docstring, gate3a-authoring REGISTER_DELTA),
with Workstream F's assembled-tree verification at run time:

1. **E `0025_storage_retention`** (repo-ji02-storage @ `13f9360` at
   F run time; down_revision `0024_s7_coverage` — lands directly).
2. **B chain `0026`…`0033`** (track-b-gate5 @ `0bb8496` at F run
   time): `0026_limiter` (relink down_revision
   `0024_s7_coverage` → `0025_storage_retention`),
   `0027_enrichment`, `0028_cluster_canonical_fix`,
   `0029_limiter_wal_opt`, `0030_staged_ingestion`,
   `0031_partitioned_dedup_proto`, `0032_staging_bound`,
   `0033_lone_reservation_token`.
3. **F chain** (wt-f06-wse @ `db97c62` at F run time):
   `f06_mf2_privilege_hardening` (relink down_revision
   `0024_s7_coverage` → `0033_lone_reservation_token`),
   `f06_mf4_operational_roles`, `0026_scheduler_secret`,
   `f06_mf1_publication_policy`.
4. **C R-a/R-b renumbered** (this worktree @ `69585f4`):
   `0033_c_skill_dictionary` (down_revision
   `f06_mf1_publication_policy` — already correct; only the numeric
   prefix changes, §2), then `0034_c_skill_evidence`.
5. **D coverage** migration (Track D; after C per reservation order).

Preconditions recorded in the register (PROBLEM_REGISTER_CONSOLIDATED.md):

- **B 0027 unguarded role REVOKE — CLOSED B-side:** at Gate 3a
  authoring, `0027_enrichment` revoked from `anon, authenticated,
  search_reader, search_limiter` unguarded (measured failure on a
  fresh cluster, since F mf2 creates the search roles but lands
  after B). At F run time B's `0026_limiter` and `0027_enrichment`
  wrap every role REVOKE in `IF EXISTS (SELECT 1 FROM pg_roles
  ...)` guards, and F's lifecycle run on fresh initdb clusters
  passed B 0027 with no pre-created roles (15/15 checks, both
  engines). Coordinator re-verifies the guards are still present
  in the B tree that lands; no role pre-creation step is needed
  while they are.
- **B 0033/0034 vs E 0025 duplication:** B's
  `0033_storage_footprint`/`0034_e_s1_contract` (older B numbering)
  create E's S-1 tables that E 0025 also creates. At F run time B's
  head is `0033_lone_reservation_token` and those two revisions are
  not in B's versions directory listing used by F; coordinator
  re-verifies at landing that no B revision duplicates E 0025
  objects.
- **0018 stays retired:** never applied; explicit-revision upgrades
  only, never bare `alembic upgrade head`.

## 2. Renumber procedure for C 0033/0034

Collision: B head is `0033_lone_reservation_token`; C R-a is
provisionally `0033_c_skill_dictionary`. Alembic revision IDs are
distinct strings, so the chain runs, but the numeric prefixes must
be unique and ordered for the permanent registry.

Procedure (coordinator, at landing):

1. Freeze the landing order (§1) and count the F chain's permanent
   numbers first: F revisions `f06_mf2`, `f06_mf4`,
   `0026_scheduler_secret`, `f06_mf1` take the four numbers after
   B's head (e.g. 0034–0037 if B head stays 0033).
2. Assign C R-a the next number after F mf1, R-b the one after that
   (e.g. `0038_c_skill_dictionary`, `0039_c_skill_evidence` — final
   numbers are the central registry's to assign; do not hard-code
   from this draft).
3. Rename the two files and edit `revision =` strings; R-b's
   `down_revision` follows R-a's new ID. R-a's `down_revision`
   (`f06_mf1_publication_policy`) changes only if F mf1's ID changes
   in step 1.
4. Grep the tree for the old IDs (`0033_c_skill_dictionary`,
   `0034_c_skill_evidence`) and update: migration docstrings, ORM
   comments, `docs/schema.md`, tests, gate6-prep scripts
   (`run_lifecycle.py` CHAIN_REST + downgrade targets,
   `run_schema_parity.py` docstring), and any checkpoint/register
   text that names them as current (historical records keep the
   provisional IDs with a supersession note).
5. Re-run lineage verification on disposable PG16+PG17:
   `run_lifecycle.py` (upgrade explicit-revision chain, downgrade
   R-b/R-a, re-upgrade, probe-hash preservation, 0018 never
   applied), then `run_schema_parity.py`, then the db-marked suite
   (§4). All three must pass on the renumbered tree before the
   preservation push.
6. Record the permanent IDs in the checkpoint and the cross-track
   register (coordinator single-writer).

## 3. CI dispatch instructions (S1 is Uzair's manual step)

S1 (`.github/workflows/s1-postgresql-verification.yml`) dispatch is
Uzair's manual action; Muse does not dispatch it. Exact steps for
Uzair after the Gate 6 preservation push lands:

1. **Operator patch first.** The S1 workflow in this tree still
   migrates to `0024_s7_coverage` (lines 105/110, 607/612) and its
   grant script is 0024-shaped. Before dispatch, the operator patch
   (§4) must update the workflow: migration target → integrated
   head (renumbered R-b), grant script → post-F shape (roles exist
   from mf2 as NOLOGIN; tests need LOGIN — see F's
   `/tmp/wsf/grants.sql` adaptation, preserved in
   FINAL_REGRESSION_BASELINE.md §7), applied-set assertion → new
   head. The GitHub App cannot write under `.github/workflows/`;
   this patch is pushed by Uzair manually (established operator
   route, checkpoint §29/§30).
2. Push the operator patch to the integration branch (not main).
3. GitHub → Actions → "S1 PostgreSQL verification" → Run workflow →
   branch: the integration branch. (If `workflow_dispatch` is not
   available on that branch's workflow file, stop and report — do
   not change main or repository defaults to force it; the tag
   route would run unauthorized S4 modes and is prohibited.)
4. Expected jobs: PG16 + PG17 matrix, offline suite, db-marked
   suite, migration downgrade/re-upgrade verification. Record the
   run ID and per-job results in the checkpoint; a green S1 is the
   Gate 6 CI acceptance evidence. Local F-baseline numbers
   (FINAL_REGRESSION_BASELINE.md) are the comparison point: any
   count delta must be reconciled test-by-test, not waved through.
5. S4 remains diagnostic-10000 only, separately approved; never
   S4 full or diagnostic-50000 without separate approval.

## 4. Operator patch notes

Contents the operator patch must carry (from F's baseline work):

- **Workflow migration target:** `alembic upgrade 0024_s7_coverage`
  → integrated head (renumbered R-b ID), in both the upgrade and
  re-upgrade steps; applied-set assertion `test "$applied" = ...`
  updated to the same ID. Keep explicit-revision form; never
  `upgrade head`.
- **Role guards:** B `0026`/`0027` carry `IF EXISTS` role guards
  at F run time (§1); the operator patch needs no role
  pre-creation step while those guards land with B.
- **Grant script:** after F mf2/mf4 the roles exist; the CI step
  must `ALTER ROLE ... LOGIN PASSWORD ...` (test-only passwords,
  as today) and re-apply the column-grant shape. F's adapted
  script (FINAL_REGRESSION_BASELINE.md §7) is the reference; the
  0022/0021 privilege assertions in the current workflow should be
  retained and extended with: `search_reader` has no SELECT on
  `skill_*` tables or skill columns (0034 reader-surface
  re-assertion), `skill_worker` has UPDATE only on occurrence
  extraction columns.
- **Test guard count:** the DB collection guard (operator patch,
  checkpoint §29: guard 239 at 0024) must be recomputed from the
  integrated collection (F baseline: 265 db-marked deselected in
  the offline run; 247 under `tests/db` + 18 in `tests/skills`).
  Coordinator recomputes from `pytest --collect-only -m db` on the
  integrated tree and pins the new guard value.
- **Environment:** CI must unset/neutralize proxy variables for the
  test steps (`http_proxy` etc. and both `NO_PROXY`/`no_proxy`
  without bracketed IPv6 entries) — F measured 33 connector-test
  failures from a `no_proxy` value containing `[::1]` (httpx
  `InvalidURL: Invalid port: ':1]'`). GitHub-hosted runners do not
  set these today; the note guards self-hosted/local reproduction.
- **Deadline timing tests:** `tests/test_search_routes.py` deadline
  tests assert wall-clock bounds and fail under heavy host load
  (F measured 2.41 s vs 0.85 s bound at load average 10–16, with
  semantics assertions passing). CI runners are the reference
  environment; a local failure of only the elapsed assertion under
  load is not a regression signal — re-run isolated before
  escalating.

## 5. Open items for the coordinator

1. Re-run `run_lifecycle.py` on the merged tree (F proved the
   chain on fresh clusters at sibling HEADs E `13f9360`, B
   `0bb8496`, F `db97c62`; sibling landings after those HEADs
   re-open the proof).
2. M24 overall: PASS 24 / PARTIAL 9 / NOT-RUN 8 at 69585f4 (P4 held
   PARTIAL) — full 41-ID matrix remains a Gate 3b-before-3c duty;
   Gate 6 landing does not close it.
3. Publication fold ordering divergence (F-C7-1 vs F D3) — Gate 3b
   coordinator/F confirmation retained.
4. Sibling workstreams (3b/3c/Gate 4/perf/security) land their own
   changes after this baseline; the coordinator re-runs F's harness
   set (offline suite, db suites PG16+PG17, lifecycle, parity,
   secret scan) on the merged tree and reconciles every count delta
   against FINAL_REGRESSION_BASELINE.md.
5. Dictionary remains DO NOT ACTIVATE (33,222 pending-review
   aliases in the v2 candidate build; v1 canonical preserved,
   SHA-256 `3b9f3598…`). Activation is a separate Uzair decision
   after reviewer confirmation.
6. Hosted application of 0025…R-b remains separately approved work;
   nothing in this packet authorizes hosted migrations, extraction
   activation, or publication.
