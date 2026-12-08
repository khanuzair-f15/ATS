# Gate 0 Verdict — Track C (JI-PROMPT-2026-12-08-05), Workstream T1

Measured 2026-12-07T19:47Z (2026-12-08 01:17 IST), GitHub read-back
via connector read tools, repo `khanuzair-f15/ATS`. No repo code
executed; no pushes, dispatch, branches, or hosted access.

## Verdict: PARTIAL

Gate 0 requires (M1/§7): (1) fresh S1 PG16 **and** PG17 fully green
at `e17b5633…`; (2) RM-19 regression green at the pin; (3) pin
recorded with hosted state carried. Item (2) is proven by
byte-identity (§3). Item (1) is **not measured green** — no S1 run
for `e17b5633…` is on record (§2). Item (3) cannot complete until
(1) passes. **Single remaining action: Uzair dispatches fresh S1**
(§5 dispatch pack); on both-legs-green evidence the coordinator
records pin `e17b5633cc5d720f7e91a4737274c40c62271520` and Gate 0
passes. No branch creation or implementation code before then;
schema-free Gate-1-input workstreams may proceed in parallel.

## 1. Spot re-verification — PASS, no drift (measured, GitHub read-back)

| Check | Expected | Measured 2026-12-07T19:47Z | Result |
|---|---|---|---|
| `final-backend-integration` HEAD | `e17b5633cc5d720f7e91a4737274c40c62271520` | `e17b5633cc5d720f7e91a4737274c40c62271520` ("S1 guard: EXPECTED_DB_TEST_COUNT 239 -> 247 (JI-PROMPT-2026-12-07-06)", 2026-12-07T19:29:21Z) | pass |
| Ancestry chain | `e17b5633→e715be2→c9fe125→fb0bc62` | `list_commits` newest-first: `e17b5633`, `e715be2cf74bd828061a1073a35eb505b3441fe6`, `c9fe125aec96f4378d0b1a54555d7cb46de0e384`, `fb0bc62ffba175e0b937628856c396c28546e447` | pass |
| S1 workflow blob @ `e17b5633` | `3351624a7dd94eb98603381e59da7aa613d6896f` | `3351624a7dd94eb98603381e59da7aa613d6896f` | pass |
| S1 guard line | `EXPECTED_DB_TEST_COUNT: "247"` | exact line present in remote S1 content; `workflow_dispatch` trigger present; migration target `0024_s7_coverage` present | pass |
| `main` HEAD | `58ba693e…` | `58ba693eab9ca00247d7d00be57c3cf749f409ac` | pass |
| Open pull requests | 0 | 0 (`list_pull_requests` state=open → `[]`) | pass |
| Drift since Track A verification | none | none — every value identical to `OPERATOR_VERIFICATION_2026-12-08.md` | pass |

Evidence: `raw/01_list_commits_final_backend_integration.json`,
`raw/02_list_commits_main.json`, `raw/03_list_pull_requests_open.json`,
`raw/04_get_s1_workflow_e17b5633.json`,
`raw/04_s1_workflow_content_e17b5633.yml`,
`raw/09_list_commits_at_e17b5633_full.json`.

Honest limits: the `list_commits` projection exposes no `parents`
field, so direct parent equality `e17b5633→e715be2` rests on the
measured newest-first chain above plus Track A's `get_commit` parent
proof (measured there: parent exactly `e715be2…`, 0 intermediates).
No drift was detected, so per tasking the full-tree compare was not
redone; Track A's full-tree compare (386→386 files, exactly 1 changed
path) stands as the measured tree evidence.

## 2. S1 workflow runs — NOT_DISPATCHED (not measured green)

- The GitHub connector's live tool catalog (46 tools, measured
  `raw/10_connector_tool_catalog.txt`) contains **no Actions /
  workflow-runs read tool**; run existence therefore cannot be
  measured directly through the connector in this session. This is
  recorded as a measurement-route limit, not as run evidence.
- Corroborating record: Track A operator verification (measured
  2026-12-07T19:31–19:36Z) closed with "S1 execution is not measured
  yet — next gate: fresh S1 dispatch (Uzair)"; the
  operator-s1-guard-watch state carried in project memory is
  `verified_awaiting_s1_run` with S1 verification not yet measured.
  No run ID/URL for `e17b5633…` exists in any evidence available to
  T1.
- **Status recorded: NOT_DISPATCHED.** If Uzair has dispatched since
  the watch state was recorded, the run ID/URL is the missing input;
  acceptance still requires measured both-legs-green at tested SHA
  `e17b5633…` (collection-247 assertion + migration head 0024) —
  dispatch alone is not acceptance. The §5 pack covers both cases.
- Collection 247 confirmed (measured): S1 guard line `"247"` at the
  pin (§1) + fresh-checkout DB collection re-measured 247 at
  `e715be2` (`preservation_result.json`, cited §3).

## 3. RM-19 regression at the pin — PASS by byte-identity (measured)

No repo code was executed. Identity proof, three legs:

**(a) Changed-set (cited, measured by Track A).** Full-tree compare
`e715be2→e17b5633`: 386→386 files, changed paths exactly 1
(`.github/workflows/s1-postgresql-verification.yml`, modified);
added 0, deleted 0. (`OPERATOR_VERIFICATION_2026-12-08.md`.)

**(b) Blob identity at both SHAs (measured, GitHub read-back).**

| Path | Blob @ `e715be2` | Blob @ `e17b5633` | Identical |
|---|---|---|---|
| `src/jobindex/db/ingestion.py` | `0be3b8be2e60303717c4fd5e71c93d6827d5ca7d` | `0be3b8be2e60303717c4fd5e71c93d6827d5ca7d` | yes |
| `tests/db/test_ingestion_generic.py` | `1a256c4aed67df484539fb940f4391521441ac37` | `1a256c4aed67df484539fb940f4391521441ac37` | yes |

Evidence: `raw/05_get_ingestion_e715be2.json`,
`raw/06_get_ingestion_e17b5633.json`,
`raw/07_get_rm19test_e715be2.json`,
`raw/08_get_rm19test_e17b5633.json`. The `ingestion.py` blob also
equals the preservation manifest value at `e715be2` (32/32 table,
`PRESERVATION_VERIFICATION_2026-12-08.md` §4 row 11).

**(c) Measured regression at those bytes (cited disposable evidence).**

- RM-19 ≡ CI-2026-12-07-09, fixed by `f5531e5` (both `_event(session,…)`
  sites → `pending_events`: `description_hash` branch line 513 and
  `apply_urls` branch). Red/green measured on disposable PG16 @0024:
  pre-fix crash `AttributeError: 'AsyncSession' object has no
  attribute 'append'` at `ingestion.py:513`; post-fix clean —
  changed-description and changed-apply_urls re-ingests both pass
  with correct change events; regression test
  `tests/db/test_ingestion_generic.py::test_full_run_persists_normalized_jobs_and_evidence`
  fails pre-fix / passes post-fix (13/13 file green).
  (`track-e/RM19_VERDICT.md`.)
- Preservation fresh-checkout targeted suites at `e715be2` bytes:
  **730 passed**, imports OK; DB collection re-measured **247**;
  pre-push full suite 1659/0 on disposable PG16 at the preserved
  candidate. (`preservation_result.json` postpush;
  `PRESERVATION_VERIFICATION_2026-12-08.md` §2.)

**Conclusion (explicit): RM-19 is green at the pin bytes** — measured
green at `e715be2`, and byte-identity of both the fix file and the
regression test file to `e17b5633` is proven by blob SHA. The S1 DB
tests at the pin (which include `tests/db/test_ingestion_generic.py`
in the 247 collection) will supersede this identity proof with a
direct at-pin execution measurement once dispatched; no duplicate
RM-19 fix is needed or authorized (D-7).

## 4. Hosted state — carried, not re-measured

Hosted remains revision **0021**, 152 jobs, extraction **off**, zero
publication approvals — carried from Phase H / Track A evidence
labelled **not re-measured** in this workstream. Live Supabase was
not accessed. Zero Vercel deployments for `e17b5633…` stands as
proven from Vercel's own records by Track A (exact-SHA filter 0,
since-commit window 0; literal `commandForIgnoringBuildStep` field
value not measured — no connector read route).

## 5. Dispatch pack for Uzair (single remaining Gate 0 action)

1. Open GitHub → `khanuzair-f15/ATS` → **Actions** →
   **S1 PostgreSQL Verification** (`s1-postgresql-verification.yml`).
2. **Run workflow** → Branch: **`final-backend-integration`** →
   Run. (Workflow trigger is `workflow_dispatch`; no inputs needed.)
3. Expected tested HEAD: **`e17b5633cc5d720f7e91a4737274c40c62271520`**.
   If the branch HEAD shown differs, stop and report — do not accept
   a run at any other SHA as the Gate 0 run.
4. Acceptance = **both legs fully green at that SHA**: PG16 leg and
   PG17 leg pass, DB collection guard asserts **247**, migration
   head **`0024_s7_coverage`**. Dispatch alone ≠ acceptance; a red
   or partial leg stops Gate 0 and reports with logs.
5. Send back the **run ID/URL**. T1/coordinator then verifies:
   tested SHA = `e17b5633…`, both job verdicts, collection-247
   assertion result, migration-0024 evidence — and records the pin.
6. One S1 run pins the shared baseline for Tracks B/C/E; no separate
   per-track dispatch is needed. If a run at `e17b5633…` already
   exists, send its ID/URL instead of dispatching again.

## 6. Gate 0 checklist (M1)

| # | Item | Status |
|---|---|---|
| 1 | Preservation PASS at `e715be2` (32/32 blobs) | pass (Track A, spot-confirmed no drift) |
| 2 | Operator commit PASS at `e17b5633` (1 file, guard 247, main untouched, 0 deployments) | pass (Track A, spot-confirmed §1) |
| 3 | Fresh S1 PG16+PG17 green at `e17b5633` | **not measured — NOT_DISPATCHED (§2)** |
| 4 | RM-19 regression green at pin | pass by byte-identity (§3); S1 execution will supersede |
| 5 | Pin recorded = `e17b5633…`, hosted 0021/off/zero approvals carried | ready to record on item 3 pass; hosted carried not re-measured (§4) |

**Gate 0: PARTIAL.** Blocker: item 3 only. Unresolved preserved
(not Gate 0 items): PERF-2026-12-07-06 distributed-limiter blocker,
large-board mandatory-persistence deadline risk, deferred-enrichment
convergence/starvation — all remain open under Track B.
