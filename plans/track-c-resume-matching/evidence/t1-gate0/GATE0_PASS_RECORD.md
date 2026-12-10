# Gate 0 PASS record — Track C (JI-PROMPT-2026-12-08-05)

**Verdict: PASS.** Final shared baseline pin recorded: **`e17b5633cc5d720f7e91a4737274c40c62271520`** on `final-backend-integration`. Recorded 2026-12-08 (IST) by the Track C coordinator after S1 completion, RM-19 named-test green, and collection verification. This record supersedes the PARTIAL verdict in `GATE0_VERDICT.md` (which remains as the pre-S1 evidence snapshot).

## Gate 0 checklist

| Item | Result | Evidence |
|---|---|---|
| Preservation PASS at `e715be2…` | PASS (measured) | 32/32 blobs, ancestry, main untouched, 0 deployments — Track A preservation verification |
| Operator gate PASS at `e17b5633…` | PASS (measured) | Ancestry `e17b5633→e715be2→c9fe125→fb0bc62`, exactly 1 file (S1 guard 239→247, blob `3351624a7dd94eb98603381e59da7aa613d6896f`), main `58ba693e` untouched, 0 PRs, zero Vercel deployments from Vercel records — Track A operator verification; T1 spot re-verification 2026-12-07T19:47Z + coordinator re-check 2026-12-08 (HEAD still `e17b5633…`, no drift) |
| Fresh S1 both legs green at pin | PASS (measured) | Run **47900828363** (#65), https://github.com/khanuzair-f15/ATS/actions/runs/47900828363 — Success, 16m22s, head `e17b5633…`, workflow_dispatch by khanuzair-f15, attempt 1. PG16 job 146914029370 success 11m42s; PG17 job 146914029174 success 11m50s. Parent device-browser log verification (read-only): guard lines both jobs/both passes "Expected DB test count: 247" → "247 passed, 1 warning" → "DB tests: total=247 skipped=0 failures=0 errors=0" (PG16 241.95s/242.88s; PG17 246.14s/245.63s); migration line "Running upgrade 0023_greenhouse_coverage -> 0024_s7_coverage" both jobs; "PASS: Phase 0 gate clear" both jobs. Checkpoint §37 log-derived results concur (247/247 twice per leg, 988 executions, offline 1412/leg, Ruff/Mypy PASS) |
| Guard 247 asserted | PASS (measured) | S1 guard lines above; local collection re-measured **247 tests collected** on pin content (disposable env, coordinator) |
| Migration head 0024 | PASS (measured) | S1 migration log line both jobs; local disposable `alembic_version = 0024_s7_coverage` |
| Annotations dispositioned | PASS (non-blocking) | Exactly 2 warnings: Node.js 20 deprecation (actions/checkout@v4 + actions/setup-python@v5 forced to Node 24) — infra maintenance note for Track A, no test/migration/guard failure. 1 pytest warning per pass: `tests/db/test_search.py::test_source_key_uniqueness_no_collisions` SADeprecationWarning (`Result.tuples()`) — non-blocking maintenance note. Verbatim closure record: `workspace/jobindex-q22/integration/evidence/perf-repair-2026-12-07/ci-acceptance-2026-12-08/CI_EVIDENCE_S1_RUN_47900828363.md` (SHA-256 `f18d1e2a0b5193d4e67665e5e42131dbd1b6c955dd69aba43b71a567ed09607b`, Track A verification addendum; Track A concurs Gate 0 PASS 2026-12-08) — additionally records `context.py:678` DeprecationWarning ('initial'→'multiplier'), Starlette httpx notice, runner DEP0040/DEP0169, PG17 apt rehash warning; all CI maintenance notes, cited not duplicated |
| RM-19 regression green at pin | PASS (measured) | S1 collected-set pass (all 247 twice per leg; node IDs not listed in quiet logs) **plus** named local pass: `tests/db/test_ingestion_generic.py::test_full_run_persists_normalized_jobs_and_evidence` **PASSED** on disposable PG16.15 @0024 at pin code content (15754f5 scratch; byte-identity to `e17b5633` proven — ingestion.py blob `0be3b8be…` + test blob `1a256c4a…` identical at both SHAs; e17b5633 differs only in workflow YAML). Raw log: `raw/12_rm19_named_test.log`. Fix `f5531e5` present (`pending_events`); no duplicate fix (D-7) |
| Hosted unchanged | Carried (not re-measured) | Revision 0021, 152 jobs, extraction off, zero publication approvals — existing Phase H/Track A evidence; live Supabase not accessed |
| Pin recorded | PASS | This record + review doc status + cross-track register (DEP-C-01/25, DEP-A-01) |

## Pin

- **Shared baseline pin (Tracks B/C/E): `e17b5633cc5d720f7e91a4737274c40c62271520`**
- S1 run: 47900828363 (#65), PG16 job 146914029370, PG17 job 146914029174
- Code content = `15754f5` tree; pin tree = 386 files incl. S1 guard blob `3351624a…`
- Local branch base: see branch record in coordinator report (local object store lacks remote snapshot commits; branch base tree-equal to pin, alignment recorded honestly)

## Consequences

Gate 0 PASS authorizes: Track C branch/worktree creation (`track-c/resume-matching-05` from pin tree) and Gate 1 architecture-freeze execution. Named boundaries ahead: V1 threshold acceptance + D-2 band acceptance (Gate 3 waits for bands), Gate 6a push approval. V1/V6 launch gates intact. No hosted changes authorized.
