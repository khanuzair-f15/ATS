# Gate 0 pin record — Track E (JI-PROMPT-2026-12-08-02)

**Incorporation item 8** (register 06 §5). Recorded by the Track E Gate 0 closeout coordinator, 2026-12-08.
**Status words:** pass / fail / partial / estimated / not measured / blocked.

## Pin

| Field | Value | Label |
|---|---|---|
| Shared baseline pin | `e17b5633cc5d720f7e91a4737274c40c62271520` (`final-backend-integration` HEAD) | **pass** |
| `main` | `58ba693eab9ca00247d7d00be57c3cf749f409ac` (untouched) | **pass** |
| Migration head at pin | `0024_s7_coverage` | **pass** |
| S1 guard | `EXPECTED_DB_TEST_COUNT = 247` (S1 blob `3351624a7dd94eb98603381e59da7aa613d6896f`) | **pass** |

## Gate 0 checklist (register 06 §4.1 blockers 1–5)

| # | Item | Evidence | Verdict |
|---|---|---|---|
| 1 | Fresh S1 dispatched at `e17b5633…` | Run **47900828363** (workflow #65, `workflow_dispatch` by khanuzair-f15, 2026-12-07T19:30:06Z); evidence `hidden_files/operator-s1-guard-watch-2026-12-08/evidence-s1-run.json` | **pass** |
| 2 | S1 PG16 leg | Job 146914029370 success (11m42s): 247/247 DB tests twice, 0 skipped/failures/errors; Alembic → `0024_s7_coverage`; log-level read-back (Track C browser verification): "Expected DB test count: 247" → "247 passed" → "total=247 skipped=0 failures=0 errors=0" both passes | **pass** |
| 3 | S1 PG17 leg | Job 146914029174 success (11m50s): 247/247 twice, 0 skipped/failures/errors; Alembic → `0024_s7_coverage`; same log-level read-back | **pass** |
| 4 | RM-19 regression green at the pin | Three layers: (a) suite coverage — the regression node is inside the 247 collection that passed twice per leg (988 DB executions, 0 failures/skips/errors); (b) Track E by-name read-back (this closeout): `tests/db/test_ingestion_generic.py::test_full_run_persists_normalized_jobs_and_evidence` — **1 passed** (5.83s) on disposable PG16.15 harness (port 55436, fresh DB `jobindex_retention_gate0_rm19`, explicit-revision upgrade to `0024_s7_coverage`, PYTHONPATH pinned, proxies unset); node confirmed present exactly once in the 247 collection; (c) Track C's individual by-name run of the same node — **forwarded and cross-checked, MATCH**: node `tests/db/test_ingestion_generic.py::test_full_run_persists_normalized_jobs_and_evidence`, collected 1, **passed 1** (3.52s), 0 skipped/failures/errors; collection check 247; disposable PG 16.15 @ `0024_s7_coverage`, port 55433; pin-content byte-identity proven (ingestion.py blob `0be3b8be…`, test blob `1a256c4a…` identical at `15754f5` and `e17b5633`). Evidence: `hidden_files/track-c-gate0-gate1inputs-2026-12-08/t1-gate0/GATE0_PASS_RECORD.md` SHA-256 `3c193fce…`, raw log `389240c8…`, manifest `e76e324d…` (hashes verified by lead). Cross-check vs (b): same node, same counts (1/1), same PG version and revision — **no discrepancy** | **pass** (cross-checked E+C) |
| 5 | Pin record with HEAD re-checked | HEAD re-check by this coordinator via GitHub connector `list_commits` read-back: `final-backend-integration` HEAD = `e17b5633…` (chain e17b5633 → e715be2 → c9fe125), `main` = `58ba693e…`. No unexpected remote change | **pass** |

## S1 run results incorporated (Uzair-verified; not re-verified by E, no re-dispatch)

- Run 47900828363: PG16 **PASS**, PG17 **PASS**, overall Success, 16m22s, attempt 1.
- 247 DB tests twice per runner = **988 executions, zero failures/skips/errors**; **1,412 offline tests passed per runner**.
- Migration upgrade/downgrade/re-upgrade **PASS**; index parity / security / readiness / linting **PASS**; Figma persistence benchmark PG16 **PASS**.
- Annotations: exactly 2 Node.js 20 deprecation warnings (actions/checkout@v4, actions/setup-python@v5 forced to Node 24) — dispositioned **non-blocking** (Track A maintenance item). One SQLAlchemy deprecation warning per DB pass (`test_source_key_uniqueness_no_collisions`) — non-blocking maintenance note.

## Cross-track pin confirmations

- Track D pin packet: pin `e17b5633…` established; storage `EXECUTION_CHECKPOINT.md` SHA `a20db532…` records Gate 0 PASS.
- Register 06 Q4 now **pass** (RM-19 pass by collection coverage; this record's by-name run is the confirmatory closeout).
- Sibling tracks A/B/D/F notified to record the pin in their registers.

## Consequences

- Gate 0 is **passed** for Track E; this record is **final** — Track C's forwarded RM-19 evidence cross-checked against E's by-name run with no discrepancy (item 4c). Track C pinned on the same evidence; branch `track-c/resume-matching-05` created. Implementation under approved JI-PROMPT-2026-12-08-02 begins with Phase 0.
- Worktree: `~/workspace/jobindex-q22/repo-ji02-storage/`, branch `ji-2026-12-08-02-storage-retention`, off pin content (local `42d1d16` = pin content + checkpoint §36, guard aligned to 247).
- 0025 authoring remains Phase 2, `down_revision="0024_s7_coverage"`, explicit-revision verification (two-terminal-revision lineage fact stands).
- Preserved unresolved (not resolved by this pin): PERF-2026-12-07-06 distributed-limiter activation blocker (Gate C dependency), large-board mandatory-persistence deadline risk, deferred-enrichment convergence/starvation.
- Literal Vercel guard field value: **not measured** (zero deployments for `e17b5633…` is the measured outcome).
- Hosted state unchanged by this record: revision 0021, extraction off, zero publication approvals (**not measured** anew here; no hosted access made).

## Mandatory skills

Read before execution: `@ponytail`, `@karpathy-guidelines`, `@supabase`, `@supabase_postgres_best_practices` — all available, all read. Supabase skill rule honored: no live Supabase access; disposable loopback clusters only, results labelled by environment.
